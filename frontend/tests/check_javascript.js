/* GJS의 SpiderMonkey로 구문과 경계 로직을 검사한다. 실제 API/DOM에 접속하지 않는다. */
'use strict';
const GLib = imports.gi.GLib;
const scriptDir = GLib.path_get_dirname(imports.system.programPath);
const root = GLib.build_filenamev([scriptDir, '..']);
const read = name => new TextDecoder().decode(GLib.file_get_contents(GLib.build_filenamev([root, name]))[1]);
let passed = 0;
function check(condition, label) {
  if (!condition) throw new Error(label);
  passed += 1;
}
for (const name of ['api.js', 'auth.js', 'app.js']) {
  new Function(read(name));
  print(`문법 통과: ${name}`);
}
const browserWindow = {};
new Function('window', read('api.js'))(browserWindow);
const FK = browserWindow.FridgeKeeper;
for (const value of ['0.001', '1', '1.5', '9999999.999']) check(FK.validQuantity(value), '허용 수량');
for (const value of ['0', '0.000', '-1', '01', '.5', '1.', '1e2', '1,000', ' 1', '1 ', '0.0001', '10000000', 1]) check(!FK.validQuantity(value), '거부 수량');
for (const value of ['2000-02-29', '2024-02-29', '1000-01-01', '9999-12-31']) check(FK.validDate(value), '허용 날짜');
for (const value of ['1900-02-29', '2025-02-29', '2026-04-31', '2026-00-01', '2026-1-01', '0999-01-01', '', null]) check(!FK.validDate(value), '거부 날짜');
check(FK.dDay(3) === 'D-3' && FK.dDay(0) === 'D-Day' && FK.dDay(-2) === 'D+2', 'D-Day 표시');
check(FK.quantityLabel('1.000') === '1' && FK.quantityLabel('0.010') === '0.01' && FK.quantityLabel('10.100') === '10.1', '수량 표시');
const fields = { food_name: '우유', quantity: '1.5', unit: 'L', storage_location: '냉장', expiration_date: '2028-02-29' };
check(Object.keys(FK.validateFood(fields)).length === 0, '식재료 정상 입력');
for (const unit of ['개', 'g', 'kg', 'ml', 'L']) check(!FK.validateFood({ ...fields, unit }).unit, 'DB 단위');
for (const storage_location of ['냉장', '냉동', '실온']) check(!FK.validateFood({ ...fields, storage_location }).storage_location, 'DB 위치');
check(Boolean(FK.validateFood({ ...fields, unit: 'l' }).unit), '단위 대소문자');
check(Boolean(FK.validateFood({ ...fields, storage_location: '기타' }).storage_location), '허용 외 위치');
check(Boolean(FK.validateFood({ ...fields, food_name: 'a'.repeat(101) }).food_name), '이름 상한');
check(!FK.validateFood({ ...fields, food_name: '🍊'.repeat(100) }).food_name, 'Unicode 문자 수');
check(Boolean(FK.validateFood({ ...fields, food_name: '우유\n' }).food_name), '제어문자');
const auth = { email: 'qa@example.com', password: 'NotARealPassword!', name: '검증 사용자' };
check(Object.keys(FK.validateAuth(auth, true)).length === 0, '가입 정상');
check(!FK.validateAuth({ ...auth, password: 'a' }, false).password, '로그인 기존 비밀번호 최소');
check(Boolean(FK.validateAuth({ ...auth, password: 'a' }, true).password), '가입 비밀번호 최소');
check(Boolean(FK.validateAuth({ ...auth, password: ' '.repeat(8) }, true).password), '공백 비밀번호');
check(Boolean(FK.validateAuth({ ...auth, email: 'invalid' }, true).email), '이메일');
check(!FK.validateAuth({ ...auth, password: '🟩'.repeat(128) }, true).password, 'Unicode 비밀번호 길이');
const resource = { idx: 1, food_name: '검사 항목', quantity: '1.000', unit: '개', storage_location: '냉장', expiration_date: '2028-02-29', created_at: '2028-01-01T00:00:00Z', updated_at: '2028-01-01T00:00:00Z', d_day: 3, expiration_status: 'soon' };
for (const [d_day, expiration_status] of [[-1, 'expired'], [0, 'soon'], [3, 'soon'], [4, 'normal']]) {
  check(FK.validateFoodResource({ ...resource, d_day, expiration_status }).idx === 1, '서버 D-Day 경계');
}
function rejects(callback, label) {
  let rejected = false;
  try { callback(); } catch (error) { rejected = error instanceof FK.ApiError; }
  check(rejected, label);
}
rejects(() => FK.validateFoodResource({ ...resource, d_day: 3, expiration_status: 'normal' }), '불일치 상태');
rejects(() => FK.validateFoodResource({ ...resource, quantity: 1 }), '응답 수량 문자열');
rejects(() => FK.validateFoodResource({ ...resource, idx: true }), '응답 정수 ID');
rejects(() => FK.validateFoodResource({ ...resource, unit: 'unknown' }), '응답 허용 단위');
const empty = { foods: [], pagination: { page: 1, page_size: 100, total: 0, total_pages: 0 }, as_of_date: '2028-02-26' };
check(FK.validateCollection(empty, 1, 100).foods.length === 0, '실제 빈 배열');
rejects(() => FK.validateCollection({ ...empty, foods: null }, 1, 100), 'null 목록');
rejects(() => FK.validateCollection({ ...empty, pagination: { ...empty.pagination, total: 101, total_pages: 2 } }, 1, 100), '부분 페이지 응답 거부');
rejects(() => FK.userIdentity({ username: '이름만' }), '사용자 응답 필수 필드');
print(`공통 로직 검사 ${passed}건 통과. 실제 백엔드 요청 없음.`);
