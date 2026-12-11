/* 공통 API/검증 모듈. 세션 쿠키는 브라우저만 다루며 JS 저장소에는 인증정보를 남기지 않는다. */
(() => {
  'use strict';
  const UNITS = Object.freeze(['개', 'g', 'kg', 'ml', 'L']);
  const LOCATIONS = Object.freeze(['냉장', '냉동', '실온']);
  const STATUSES = Object.freeze({
    normal: { label: '여유', className: 'normal' },
    soon: { label: '임박', className: 'soon' },
    expired: { label: '만료', className: 'expired' }
  });
  const length = value => Array.from(value).length;
  const hasControls = value => /[\p{Cc}\p{Cs}]/u.test(value);
  const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
  const integer = value => Number.isSafeInteger(value) && value >= 0;
  const validId = value => Number.isInteger(value) && value >= 1 && value <= 4294967295;

  class ApiError extends Error {
    constructor(message, status = 0, code = '', fields = {}, uncertain = false) {
      super(message);
      this.name = 'ApiError';
      Object.assign(this, { status, code, fields, uncertain });
    }
  }

  function validDate(value) {
    if (typeof value !== 'string' || !/^[1-9][0-9]{3}-[0-9]{2}-[0-9]{2}$/.test(value)) return false;
    const [year, month, day] = value.split('-').map(Number);
    const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
    const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
    return month >= 1 && month <= 12 && day >= 1 && day <= days[month - 1];
  }

  function validQuantity(value) {
    return typeof value === 'string' && /^(0|[1-9][0-9]{0,6})(\.[0-9]{1,3})?$/.test(value)
      && !/^0(?:\.0{1,3})?$/.test(value);
  }

  function validateFood(values) {
    const fields = {};
    if (typeof values.food_name !== 'string' || !values.food_name.trim()
      || length(values.food_name.trim()) > 100 || hasControls(values.food_name)) {
      fields.food_name = '식재료명은 제어문자 없이 1~100자로 입력해 주세요.';
    }
    if (!validQuantity(values.quantity)) fields.quantity = '0.001~9999999.999 사이의 숫자를 소수점 3자리 이내로 입력해 주세요.';
    if (!UNITS.includes(values.unit)) fields.unit = '단위를 선택해 주세요.';
    if (!LOCATIONS.includes(values.storage_location)) fields.storage_location = '보관 위치를 선택해 주세요.';
    if (!validDate(values.expiration_date)) fields.expiration_date = '실제로 존재하는 소비기한 날짜를 입력해 주세요.';
    return fields;
  }

  function validateAuth(values, registering) {
    const fields = {};
    if (registering && (typeof values.name !== 'string' || !values.name.trim()
      || length(values.name.trim()) > 100 || hasControls(values.name))) {
      fields.name = '이름은 제어문자 없이 1~100자로 입력해 주세요.';
    }
    if (typeof values.email !== 'string' || values.email.length > 254 || hasControls(values.email)
      || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(values.email.trim())) fields.email = '올바른 이메일 주소를 입력해 주세요.';
    const minimum = registering ? 8 : 1;
    if (typeof values.password !== 'string' || length(values.password) < minimum
      || length(values.password) > 128 || !values.password.trim() || /\p{Cs}/u.test(values.password)) {
      fields.password = `비밀번호는 공백만으로 구성되지 않은 ${minimum}~128자로 입력해 주세요.`;
    }
    return fields;
  }

  const invalidResponse = () => new ApiError('응답을 확인하지 못했어요. 잠시 후 다시 불러와 주세요.', 0, 'INVALID_RESPONSE');

  function validateFoodResource(food) {
    if (!object(food) || !validId(food.idx) || typeof food.food_name !== 'string'
      || !food.food_name.trim() || length(food.food_name) > 100 || hasControls(food.food_name)
      || !validQuantity(food.quantity) || !/\.[0-9]{3}$/.test(food.quantity)
      || !UNITS.includes(food.unit) || !LOCATIONS.includes(food.storage_location)
      || !validDate(food.expiration_date) || !Number.isInteger(food.d_day)
      || !Object.hasOwn(STATUSES, food.expiration_status)
      || typeof food.created_at !== 'string' || typeof food.updated_at !== 'string') throw invalidResponse();
    const expected = food.d_day < 0 ? 'expired' : food.d_day <= 3 ? 'soon' : 'normal';
    if (expected !== food.expiration_status) throw invalidResponse();
    return food;
  }

  function validateCollection(data, requestedPage, size) {
    const p = data?.pagination;
    if (!object(data) || !Array.isArray(data.foods) || !object(p) || !validDate(data.as_of_date)
      || !integer(p.page) || !integer(p.page_size) || !integer(p.total) || !integer(p.total_pages)
      || p.page !== requestedPage || p.page_size !== size
      || p.total_pages !== Math.ceil(p.total / size)
      || data.foods.length !== Math.min(size, Math.max(0, p.total - (requestedPage - 1) * size))) throw invalidResponse();
    data.foods.forEach(validateFoodResource);
    return data;
  }

  function userIdentity(data) {
    if (typeof data.email !== 'string' || !data.email || typeof data.username !== 'string' || !data.username) throw invalidResponse();
    return { email: data.email, name: data.username };
  }

  async function request(path, { method = 'GET', body, signal, expected = 200 } = {}) {
    if (!/^\/(?:user|food)\//.test(path)) throw invalidResponse();
    const controller = new AbortController();
    const abort = () => controller.abort();
    if (signal?.aborted) controller.abort();
    signal?.addEventListener('abort', abort, { once: true });
    let timedOut = false;
    const timeout = setTimeout(() => { timedOut = true; controller.abort(); }, 15000);
    try {
      const response = await fetch(path, {
        method, credentials: 'same-origin', mode: 'same-origin', cache: 'no-store', redirect: 'error',
        headers: body === undefined ? { Accept: 'application/json' }
          : { Accept: 'application/json', 'Content-Type': 'application/json; charset=utf-8' },
        ...(body === undefined ? {} : { body: JSON.stringify(body) }), signal: controller.signal
        // Origin은 브라우저가 실제 출처로 보낸다. 직접 만들거나 덮어쓰지 않는다.
      });
      if (!(response.headers.get('content-type') || '').toLowerCase().includes('application/json')) {
        if (response.status === 401) throw new ApiError('로그인이 필요해요. 다시 로그인해 주세요.', 401, 'AUTH_REQUIRED');
        throw new ApiError('서비스 응답을 확인하지 못했어요. 잠시 후 다시 시도해 주세요.', response.status, 'INVALID_RESPONSE', {}, method !== 'GET');
      }
      let data;
      try { data = await response.json(); } catch { throw invalidResponse(); }
      if (!object(data)) throw invalidResponse();
      if (!response.ok || data.result !== 'ok') {
        const code = object(data.error) && typeof data.error.code === 'string' ? data.error.code : '';
        let message = typeof data.msg === 'string' && data.msg.trim() ? data.msg.slice(0, 300) : '요청을 처리하지 못했어요. 다시 시도해 주세요.';
        if (response.status >= 500) message = '서비스 연결이 원활하지 않아요. 잠시 후 다시 시도해 주세요.';
        if (code === 'ORIGIN_FORBIDDEN') message = '현재 접속 주소에서는 요청을 처리할 수 없어요. 서비스 주소를 확인해 주세요.';
        const fields = object(data.error?.fields) ? data.error.fields : {};
        throw new ApiError(message, response.status, code, fields);
      }
      if (response.status !== expected) throw invalidResponse();
      if (path.startsWith('/food/') && (!object(data.data) || data.error !== null || typeof data.msg !== 'string')) throw invalidResponse();
      return data;
    } catch (error) {
      if (signal?.aborted) throw new DOMException('요청 취소', 'AbortError');
      if (error instanceof ApiError) {
        if (method !== 'GET' && error.code === 'INVALID_RESPONSE') error.uncertain = true;
        throw error;
      }
      const uncertain = method !== 'GET';
      const message = timedOut ? '응답이 늦어지고 있어요. 잠시 후 다시 확인해 주세요.' : '연결을 확인해 주세요. 요청을 완료하지 못했어요.';
      throw new ApiError(message, 0, timedOut ? 'TIMEOUT' : 'NETWORK_ERROR', {}, uncertain);
    } finally {
      clearTimeout(timeout);
      signal?.removeEventListener('abort', abort);
    }
  }

  // [REPORT-CAPTURE-06 START] 동일 출처 인증 API 및 식재료 API 호출
  // 공통 request()가 fetch와 credentials: 'same-origin'을 사용해 쿠키를 자동 전달한다.
  // /user/는 프록시가 제거하고 /food/는 유지한다. 쿠키 값은 JS에서 읽지 않는다.
  const api = {
    async check(options) { return userIdentity(await request('/user/check', options)); },
    async login(values) { return userIdentity(await request('/user/login', { method: 'POST', body: values })); },
    async register(values) { return userIdentity(await request('/user/register', { method: 'POST', body: values, expected: 201 })); },
    logout() { return request('/user/logout', { method: 'POST', body: {} }); },
    async single(idx) {
      if (!validId(idx)) throw invalidResponse();
      const response = await request('/food/food-single.php?' + new URLSearchParams({ idx: String(idx) }));
      if (!validDate(response.data.as_of_date)) throw invalidResponse();
      const food = validateFoodResource(response.data.food);
      if (food.idx !== idx) throw invalidResponse();
      return food;
    },
    async save(values, idx = null) {
      // 수량을 포함한 식재료 입력을 JSON으로 보내며 idx 유무로 등록/수정을 구분한다.
      const path = idx === null ? '/food/food-add.php' : '/food/food-edit.php';
      const body = idx === null ? values : { ...values, idx };
      const response = await request(path, { method: 'POST', body, expected: idx === null ? 201 : 200 });
      const food = validateFoodResource(response.data.food);
      if (!validDate(response.data.as_of_date) || (idx !== null && food.idx !== idx)) throw invalidResponse();
      return food;
    },
    async remove(idx) {
      const response = await request('/food/food-delete.php', { method: 'POST', body: { idx } });
      if (response.data.idx !== idx) throw invalidResponse();
    },
    async all(query = '', { signal, onProgress = () => {} } = {}) {
      // 검색어가 있으면 검색 API, 없으면 목록 API를 호출하고 실제 응답을 검증한다.
      const size = 100;
      const endpoint = query ? '/food/food-search.php' : '/food/foods-list.php';
      const pageRequest = async page => {
        const params = new URLSearchParams({ page: String(page), page_size: String(size) });
        if (query) params.set('q', query);
        const response = await request(endpoint + '?' + params, { signal });
        return validateCollection(response.data, page, size);
      };
      // 첫 페이지 개수만으로 현황을 계산하지 않는다. 모든 페이지를 완료한 뒤
      // 검색과 무관한 전체 집계를 반영한다. 일부만 받은 상태는 숫자로 표시하지 않는다.
      const first = await pageRequest(1);
      const foods = [...first.foods];
      const seen = new Set(foods.map(food => food.idx));
      onProgress(foods.length, first.pagination.total);
      for (let page = 2; page <= first.pagination.total_pages; page += 1) {
        const next = await pageRequest(page);
        if (next.as_of_date !== first.as_of_date || next.pagination.total !== first.pagination.total
          || next.foods.some(food => seen.has(food.idx))) {
          throw new ApiError('불러오는 동안 식재료가 변경됐어요. 새로고침해 주세요.', 0, 'INVENTORY_CHANGED');
        }
        next.foods.forEach(food => { seen.add(food.idx); foods.push(food); });
        onProgress(foods.length, first.pagination.total);
      }
      if (seen.size !== foods.length || foods.length !== first.pagination.total) throw invalidResponse();
      return { foods, asOf: first.as_of_date };
    }
  };
  // [REPORT-CAPTURE-06 END]

  function showMessage(element, message, info = false) {
    element.textContent = message;
    element.hidden = !message;
    element.classList.toggle('info', info);
  }

  function showFields(form, errors = {}) {
    form.querySelectorAll('[data-error]').forEach(element => {
      const key = element.dataset.error;
      const raw = errors[key];
      const message = typeof raw === 'string' ? raw : Array.isArray(raw) ? raw.find(item => typeof item === 'string') || '' : '';
      element.textContent = message.slice(0, 250);
      const input = form.elements.namedItem(key);
      if (input) input.setAttribute('aria-invalid', message ? 'true' : 'false');
    });
  }

  const dDay = value => value > 0 ? `D-${value}` : value < 0 ? `D+${Math.abs(value)}` : 'D-Day';
  const quantityLabel = value => value.includes('.') ? value.replace(/0+$/, '').replace(/\.$/, '') : value;
  const dateLabel = value => value.replaceAll('-', '.');
  function seoulDate() {
    const parts = new Intl.DateTimeFormat('en', { timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(new Date());
    const get = name => parts.find(part => part.type === name).value;
    return `${get('year')}-${get('month')}-${get('day')}`;
  }
  window.FridgeKeeper = Object.freeze({
    api, ApiError, UNITS, LOCATIONS, STATUSES, validDate, validQuantity, validateFood, validateAuth,
    validateFoodResource, validateCollection, userIdentity, showMessage, showFields,
    dDay, quantityLabel, dateLabel, seoulDate, length
  });
})();
