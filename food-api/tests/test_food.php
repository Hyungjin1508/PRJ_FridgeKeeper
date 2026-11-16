<?php
declare(strict_types=1);

// API 함수 정의만 로드한다. fk_run/DB/Redis 연결은 호출하지 않는다.
require_once dirname(__DIR__) . '/api.php';

$count = 0;
function check(bool $condition, string $label): void
{
    global $count;
    if (!$condition) {
        throw new RuntimeException('검사 실패: ' . $label);
    }
    $count++;
}
function rejects(callable $work, int $status, string $label): void
{
    try {
        $work();
    } catch (FoodApiError $error) {
        check($error->status === $status, $label);
        return;
    }
    throw new RuntimeException('거부하지 않은 입력: ' . $label);
}

$valid = ['food_name' => ' 우유 ', 'quantity' => '1.5', 'unit' => 'L',
          'storage_location' => '냉장', 'expiration_date' => '2026-11-18'];
$parsed = fk_food_input($valid);
check($parsed['food_name'] === '우유' && $parsed['quantity'] === '1.500', '이름·소수 정규화');
check(fk_text_length('한글😀') === 3, 'Unicode 문자 수');
check(fk_trim("\u{3000}우유\u{00A0}") === '우유', 'Unicode 앞뒤 공백');
foreach (['0', '0.000', '-1', '1e3', '1.0000', '01', '10000000', 1.5, 1, null, ' 1'] as $invalid) {
    rejects(fn() => fk_food_input([...$valid, 'quantity' => $invalid]), 422, '잘못된 수량');
}
check(fk_quantity('0.001') === '0.001' && fk_quantity('9999999.999') === '9999999.999', '수량 경계');
foreach (['', str_repeat('가', 101), null] as $invalid) {
    rejects(fn() => fk_food_input([...$valid, 'food_name' => $invalid]), 422, '식재료명');
}
foreach (['2025-02-29', '2026-02-30', '2026-13-01', '0000-01-01', '2026-1-01', '2026-11-18junk'] as $invalid) {
    rejects(fn() => fk_food_input([...$valid, 'expiration_date' => $invalid]), 422, '잘못된 날짜');
}
check(fk_date('2024-02-29') !== null, '윤년');
check(fk_date('1000-01-01') !== null && fk_date('9999-12-31') !== null, '날짜 경계');
rejects(fn() => fk_food_input([...$valid, 'unit' => 'l']), 422, '단위 대소문자');
rejects(fn() => fk_food_input([...$valid, 'storage_location' => '기타']), 422, '보관 위치');
rejects(fn() => fk_food_input([...$valid, 'email' => 'member@example.com']), 422, '클라이언트 소유자 입력');
rejects(fn() => fk_food_input([...$valid, 'created_at' => '2026-11-15']), 422, '서버 관리 필드');
rejects(fn() => fk_food_input(['food_name' => '우유']), 422, '필수 입력 누락');
rejects(fn() => fk_food_input($valid, true), 422, '수정 idx 필수');
check(fk_food_input([...$valid, 'idx' => 1], true)['idx'] === 1, '수정 입력');

check(fk_query_integer('0001', 1000000, 'page') === 1, '쿼리 정수 정규화');
check(fk_query_integer('4294967295', 4294967295, 'idx') === 4294967295, 'idx 최댓값');
foreach (['0', '-1', '1.0', '1e2', '1 ', '4294967296', ['1']] as $invalid) {
    rejects(fn() => fk_query_integer($invalid, 4294967295, 'idx'), 422, '쿼리 정수 검증');
}
foreach (['1', 1.0, true, null, 0, 4294967296] as $invalid) {
    rejects(fn() => fk_json_idx($invalid), 422, 'JSON 정수 검증');
}
check(fk_json_idx(1) === 1, 'JSON 정수');
foreach (['page=1&page=2', 'page=1&%70age=2', 'page[]=1', 'email=member', 'page=%ZZ'] as $invalid) {
    rejects(fn() => fk_query_input($invalid, ['page']), 422, '중복·배열·허용 목록');
}
check(fk_query_input('q=%EB%8B%AC&page=2', ['q', 'page']) === ['q' => '달', 'page' => '2'], '검색 쿼리 디코딩');
check(fk_search_prefix('우유%_!') === '우유!%!_!!%', 'LIKE 리터럴 이스케이프');

$today = new DateTimeImmutable('2026-11-15', new DateTimeZone('Asia/Seoul'));
$row = ['idx' => '1', 'email' => 'member@example.com', 'food_name' => '우유', 'quantity' => '1.500',
        'unit' => 'L', 'storage_location' => '냉장', 'created_at' => '2026-11-15 00:00:00',
        'updated_at' => '2026-11-15 01:00:00'];
foreach (['2026-11-14' => [-1, 'expired'], '2026-11-15' => [0, 'soon'],
          '2026-11-18' => [3, 'soon'], '2026-11-19' => [4, 'normal']] as $expiration => $expected) {
    $resource = fk_food_resource([...$row, 'expiration_date' => $expiration], $today);
    check([$resource['d_day'], $resource['expiration_status']] === $expected, 'D-Day 상태 경계');
    check(!array_key_exists('email', $resource), '이메일 응답 제외');
    check($resource['created_at'] === '2026-11-15T00:00:00Z', 'UTC 응답');
}

$session = 'username|s:6:"한글";useremail|s:18:"member@example.com";';
check(fk_decode_session_strings($session) === ['username' => '한글', 'useremail' => 'member@example.com'], 'Python/PHP 문자열 세션');
$value = '이름";|😀';
check(fk_decode_session_strings('username|s:' . strlen($value) . ':"' . $value . '";')['username'] === $value, '세션 내부 구분자·UTF-8');
foreach (['username|s:2:"한글";', 'username|i:1;', 'x|O:1:"A":0:{}',
          'x|s:1:"a";x|s:1:"b";', 'x|s:1:"a";bad', str_repeat('a', 8193)] as $invalid) {
    rejects(fn() => fk_decode_session_strings($invalid), 401, '손상·중복·객체 세션 거부');
}
check(fk_origin('https://example.com') === fk_origin('https://EXAMPLE.com:443/path'), '출처 기본 포트');
check(fk_origin('https://example.com:444') !== fk_origin('https://example.com'), '출처 포트 구분');
check(fk_origin('https://user@example.com') === null && fk_origin('null') === null, '잘못된 출처');
$error = fk_error_payload(new FoodApiError(404, 'FOOD_NOT_FOUND', '식재료를 찾을 수 없습니다.'));
check(array_keys($error) === ['result', 'msg', 'data', 'error'] && $error['data'] === null, '오류 봉투');
check(json_decode(json_encode($error))->error->fields instanceof stdClass, '빈 오류 필드는 객체');
echo '오프라인 검사 ' . $count . "개 통과 (DB/Redis 접속 없음)\n";
