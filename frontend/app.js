/* 대시보드 상태는 메모리에만 유지한다. 서버의 사용자 범위·D-Day·상태가 기준이다. */
(() => {
  'use strict';
  const FK = window.FridgeKeeper;
  const { api, showMessage, showFields } = FK;
  const $ = selector => document.querySelector(selector);
  const PAGE_SIZE = 8;
  const state = {
    foods: null, results: null, query: '', filter: 'all', page: 1, asOf: '',
    loading: false, mutating: false, editId: null, deleteFood: null,
    uncertain: false, lastLoaded: 0
  };
  let inventoryController;
  let bootController;
  let dialogVersion = 0;
  let toastTimer;
  let stateAction = () => {};
  const shell = $('#app-shell');
  const form = $('#food-form');
  const foodDialog = $('#food-dialog');
  const deleteDialog = $('#delete-dialog');

  function element(tag, className = '', text = '') {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }
  function icon(name) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
    node.setAttribute('aria-hidden', 'true');
    use.setAttribute('href', `/assets/icons.svg#${name}`);
    node.append(use);
    return node;
  }
  function notice(text) {
    $('#page-notice-text').textContent = text;
    $('#page-notice').hidden = !text;
  }
  function toast(text) {
    clearTimeout(toastTimer);
    $('#toast-text').textContent = text;
    $('#toast').hidden = false;
    toastTimer = setTimeout(() => { $('#toast').hidden = true; }, 4500);
  }
  function authenticationRequired(error) {
    if (error.status !== 401) return false;
    const destination = shell.hidden ? '/login.html' : '/login.html?reason=session';
    inventoryController?.abort();
    state.foods = null;
    state.results = null;
    state.mutating = false;
    foodDialog.close();
    deleteDialog.close();
    form.reset();
    $('#food-rows').replaceChildren();
    shell.hidden = true;
    window.location.replace(destination);
    return true;
  }
  function controls() {
    $('#refresh-button').disabled = state.loading || state.mutating;
    $('#logout-button').disabled = state.mutating;
    document.querySelectorAll('[data-open-add], [data-filter]').forEach(button => {
      button.disabled = state.loading || state.mutating;
    });
    $('#search-form button').disabled = state.mutating;
    $('#search-input').disabled = state.mutating;
    document.querySelectorAll('[data-action]').forEach(button => { button.disabled = state.loading || state.mutating; });
  }
  function showState(title, description, actionLabel = '', action = () => {}, symbol = 'fridge') {
    $('#list-state').hidden = false;
    $('#food-table-wrap').hidden = true;
    $('#pagination').hidden = true;
    $('#state-title').textContent = title;
    $('#state-description').textContent = description;
    $('#state-icon').replaceChildren(icon(symbol));
    $('#state-action').textContent = actionLabel;
    $('#state-action').hidden = !actionLabel;
    stateAction = action;
  }
  function statistics(foods = null) {
    const ready = Array.isArray(foods);
    $('#total-count').textContent = ready ? String(foods.length) : '—';
    $('#soon-count').textContent = ready ? String(foods.filter(food => food.expiration_status === 'soon').length) : '—';
    $('#expired-count').textContent = ready ? String(foods.filter(food => food.expiration_status === 'expired').length) : '—';
    $('#stats-grid').setAttribute('aria-busy', String(!ready && state.loading));
    if (ready) {
      const soon = foods.filter(food => food.expiration_status === 'soon').length;
      $('#freshness-text').textContent = soon ? `소비기한이 임박한 식재료 ${soon}개, 먼저 챙겨 주세요.`
        : foods.length ? '오늘도 냉장고 속 신선함을 잘 챙겨 주세요.' : '첫 식재료를 기록하고, 신선한 일상을 시작해요.';
    } else $('#freshness-text').textContent = state.loading ? '식재료 현황을 확인하고 있어요.' : '식재료 현황을 불러오지 못했어요.';
  }
  function actionButton(action, food) {
    const label = action === 'edit' ? '수정' : '삭제';
    const button = element('button', `icon-button ${action === 'delete' ? 'delete-action' : ''}`);
    button.type = 'button';
    button.dataset.action = action;
    button.dataset.idx = String(food.idx);
    button.setAttribute('aria-label', `${food.food_name} ${label}`);
    button.title = label;
    button.append(icon(action === 'edit' ? 'edit' : 'trash'));
    return button;
  }
  function row(food) {
    const tr = element('tr');
    const nameCell = element('td');
    const identity = element('div', 'food-identity');
    const locationClass = food.storage_location === '냉동' ? 'frozen' : food.storage_location === '실온' ? 'room' : '';
    const symbol = food.storage_location === '실온' ? 'box' : 'snowflake';
    const mark = element('span', `food-icon ${locationClass}`);
    mark.append(icon(symbol));
    const name = element('div');
    name.append(element('p', 'food-name', food.food_name), element('p', 'food-subtitle', `${food.storage_location} 보관`));
    identity.append(mark, name);
    nameCell.append(identity);
    const quantity = element('td', '', `${FK.quantityLabel(food.quantity)} ${food.unit}`);
    const location = element('td');
    const locationLabel = element('span', 'storage-label');
    locationLabel.append(icon(symbol), document.createTextNode(food.storage_location));
    location.append(locationLabel);
    const expiration = element('td');
    const date = element('div', 'date-label', FK.dateLabel(food.expiration_date));
    date.append(element('span', `d-day ${food.expiration_status}`, FK.dDay(food.d_day)));
    expiration.append(date);
    const status = element('td');
    status.append(element('span', `status-badge ${food.expiration_status}`, FK.STATUSES[food.expiration_status].label));
    const actions = element('td');
    const actionGroup = element('div', 'row-actions');
    actionGroup.append(actionButton('edit', food), actionButton('delete', food));
    actions.append(actionGroup);
    tr.append(nameCell, quantity, location, expiration, status, actions);
    return tr;
  }
  function renderList() {
    if (!Array.isArray(state.results)) return;
    const foods = state.results.filter(food => state.filter === 'all' || food.expiration_status === state.filter);
    $('#list-count').textContent = String(foods.length);
    $('#search-summary').hidden = !state.query;
    $('#search-summary-text').textContent = state.query ? `“${state.query}” 검색 결과 ${state.results.length}개` : '';
    document.querySelectorAll('[data-filter]').forEach(button => {
      const active = button.dataset.filter === state.filter;
      button.classList.toggle('active', active);
      button.setAttribute('aria-pressed', String(active));
    });
    $('#food-rows').replaceChildren();
    if (!foods.length) {
      if (state.query && !state.results.length) showState('검색 결과가 없어요', '이름의 앞부분으로 검색해 보거나 다른 이름을 입력해 주세요.', '전체 식재료 보기', clearSearch, 'search');
      else if (state.filter !== 'all') showState('해당 상태의 식재료가 없어요', '다른 상태를 선택하면 보관 중인 식재료를 볼 수 있어요.', '전체 상태 보기', () => { state.filter = 'all'; state.page = 1; renderList(); }, 'leaf');
      else showState('아직 보관 중인 식재료가 없어요', '냉장고에 있는 첫 식재료를 등록해 볼까요?', '첫 식재료 등록', () => openFood(), 'fridge');
      return;
    }
    const pages = Math.ceil(foods.length / PAGE_SIZE);
    state.page = Math.max(1, Math.min(state.page, pages));
    const offset = (state.page - 1) * PAGE_SIZE;
    const fragment = document.createDocumentFragment();
    foods.slice(offset, offset + PAGE_SIZE).forEach(food => fragment.append(row(food)));
    $('#food-rows').replaceChildren(fragment);
    $('#list-state').hidden = true;
    $('#food-table-wrap').hidden = false;
    $('#pagination').hidden = false;
    $('#page-range').textContent = `전체 ${foods.length}개 중 ${offset + 1}–${Math.min(offset + PAGE_SIZE, foods.length)}개`;
    $('#page-number').textContent = `${state.page} / ${pages}`;
    $('#previous-page').disabled = state.page === 1;
    $('#next-page').disabled = state.page === pages;
    controls();
  }

  // [REPORT-CAPTURE-07 START] 식재료 API 응답으로 냉장고 현황 및 목록 화면 갱신
  // 검색과 전체 현황을 따로 관리한다. 검색 응답으로 전체 통계를 덮어쓰지 않고,
  // 새 요청이 시작되면 이전 조회를 취소해 늦게 도착한 결과가 화면을 바꾸지 않게 한다.
  async function loadInventory({ query = state.query, reuseAll = false } = {}) {
    inventoryController?.abort();
    const controller = new AbortController();
    inventoryController = controller;
    const canReuse = reuseAll && Boolean(query) && Array.isArray(state.foods);
    state.loading = true;
    state.query = query;
    state.results = null;
    state.page = 1;
    $('#list-count').textContent = '—';
    $('#search-summary').hidden = true;
    $('#food-rows').replaceChildren();
    $('#list-region').setAttribute('aria-busy', 'true');
    if (!canReuse) {
      state.foods = null;
      state.asOf = '';
      $('#as-of-date').textContent = '기준 날짜 확인 중';
      statistics();
    }
    showState(query ? '식재료를 검색하고 있어요' : '식재료를 불러오고 있어요', '잠시만 기다려 주세요.', '', undefined, 'clock');
    controls();
    const options = { signal: controller.signal, onProgress: (count, total) => {
      if (controller !== inventoryController) return;
      $('#state-description').textContent = total ? `${total}개 중 ${count}개를 확인했어요.` : '보관함을 확인하고 있어요.';
    } };
    try {
      // 06번 api.all()로 전체 목록과 검색 결과를 받아 화면 상태에 반영한다.
      const all = canReuse ? { foods: state.foods, asOf: state.asOf } : await api.all('', options);
      const result = query ? await api.all(query, options) : all;
      if (controller !== inventoryController) return;
      if (all.asOf !== result.asOf) throw new FK.ApiError('기준 날짜가 바뀌었어요. 새로고침해 주세요.');
      state.foods = all.foods;
      state.results = result.foods;
      state.asOf = all.asOf;
      state.lastLoaded = Date.now();
      // statistics()는 실제 건수를 textContent로, renderList()는 목록 DOM을 갱신한다.
      statistics(state.foods);
      $('#as-of-date').textContent = `${FK.dateLabel(state.asOf)} 기준 · 서울`;
      renderList();
    } catch (error) {
      if (controller.signal.aborted || controller !== inventoryController) return;
      if (authenticationRequired(error)) return;
      if (!canReuse) statistics();
      showState('식재료를 불러오지 못했어요', error.message, '다시 불러오기', () => loadInventory(), 'alert');
    } finally {
      if (controller === inventoryController) {
        state.loading = false;
        if (!Array.isArray(state.foods)) statistics();
        $('#list-region').setAttribute('aria-busy', 'false');
        $('#stats-grid').setAttribute('aria-busy', 'false');
        controls();
      }
    }
  }
  // [REPORT-CAPTURE-07 END]
  function clearSearch() {
    $('#search-input').value = '';
    $('#search-input').setAttribute('aria-invalid', 'false');
    state.filter = 'all';
    notice('');
    return loadInventory({ query: '', reuseAll: true });
  }
  function closeFood() {
    if (state.mutating) return;
    const reconcile = state.uncertain;
    dialogVersion += 1;
    foodDialog.close();
    state.editId = null;
    form.reset();
    if (reconcile) loadInventory();
  }
  async function openFood(idx = null) {
    if (state.loading || state.mutating) return;
    const version = ++dialogVersion;
    state.editId = idx;
    state.uncertain = false;
    form.reset();
    form.elements.quantity.value = '1';
    showFields(form);
    showMessage($('#food-form-message'), '');
    $('#food-reconcile').hidden = true;
    $('#food-dialog-title').textContent = idx === null ? '새 식재료 등록' : '식재료 수정';
    $('#food-dialog-description').textContent = idx === null ? '냉장고에 새로 들어온 식재료를 기록해 주세요.' : '현재 저장된 정보를 확인하고 수정해 주세요.';
    $('#save-food').textContent = idx === null ? '등록하기' : '수정하기';
    $('#save-food').disabled = idx !== null;
    $('#food-fields').disabled = idx !== null;
    foodDialog.showModal();
    if (idx === null) { $('#food-name').focus(); return; }
    showMessage($('#food-form-message'), '최신 식재료 정보를 불러오고 있어요.', true);
    // 수정은 목록에 남은 사본 대신 단건 API의 최신 값으로 시작한다.
    // 불러오는 동안 창을 닫았다면 해당 응답을 입력 폼에 반영하지 않는다.
    try {
      const food = await api.single(idx);
      if (version !== dialogVersion || !foodDialog.open) return;
      for (const key of ['food_name', 'quantity', 'unit', 'storage_location', 'expiration_date']) form.elements.namedItem(key).value = food[key];
      $('#food-fields').disabled = false;
      $('#save-food').disabled = false;
      showMessage($('#food-form-message'), '');
      $('#food-name').focus();
    } catch (error) {
      if (authenticationRequired(error) || version !== dialogVersion || !foodDialog.open) return;
      showMessage($('#food-form-message'), error.message);
    }
  }
  function openDelete(food) {
    if (state.loading || state.mutating) return;
    state.deleteFood = food;
    state.uncertain = false;
    $('#delete-food-name').textContent = `“${food.food_name}”`;
    showMessage($('#delete-message'), '');
    $('#delete-reconcile').hidden = true;
    $('#confirm-delete').disabled = false;
    $('#confirm-delete').textContent = '삭제하기';
    deleteDialog.showModal();
    $('#cancel-delete-dialog').focus();
  }
  function closeDelete() {
    if (state.mutating) return;
    const reconcile = state.uncertain;
    deleteDialog.close();
    state.deleteFood = null;
    if (reconcile) loadInventory();
  }
  function writeBusy(busy) {
    state.mutating = busy;
    $('#food-fields').disabled = busy || state.uncertain;
    $('#save-food').disabled = busy || state.uncertain;
    $('#confirm-delete').disabled = busy || state.uncertain;
    for (const id of ['close-food-dialog', 'cancel-food-dialog', 'close-delete-dialog', 'cancel-delete-dialog']) $(`#${id}`).disabled = busy;
    form.setAttribute('aria-busy', String(busy));
    controls();
  }

  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (state.mutating || state.uncertain || $('#food-fields').disabled) return;
    const values = {};
    for (const key of ['food_name', 'quantity', 'unit', 'storage_location', 'expiration_date']) values[key] = form.elements.namedItem(key).value;
    values.food_name = values.food_name.trim();
    const errors = FK.validateFood(values);
    showFields(form, errors);
    showMessage($('#food-form-message'), '');
    if (Object.keys(errors).length) { form.querySelector('[aria-invalid="true"]')?.focus(); return; }
    const editing = state.editId !== null;
    const idx = state.editId;
    writeBusy(true);
    $('#save-food').textContent = '저장하는 중…';
    let saved = false;
    try {
      await api.save(values, idx);
      saved = true;
      foodDialog.close();
      dialogVersion += 1;
      form.reset();
      toast(editing ? '식재료 정보를 수정했어요.' : '새 식재료를 등록했어요.');
    } catch (error) {
      if (authenticationRequired(error)) return;
      showFields(form, error.fields);
      // 응답이 유실되어도 서버 저장은 끝났을 수 있다. 같은 POST를 반복하지 않는다.
      state.uncertain = Boolean(error.uncertain || error.code === 'INVALID_RESPONSE');
      showMessage($('#food-form-message'), state.uncertain
        ? '저장 요청의 결과를 확인하지 못했어요. 중복 등록을 피하려면 먼저 목록에서 확인해 주세요.' : error.message);
      $('#food-reconcile').hidden = !state.uncertain;
    } finally {
      writeBusy(false);
      $('#save-food').textContent = editing ? '수정하기' : '등록하기';
    }
    if (saved) await loadInventory();
  });
  $('#confirm-delete').addEventListener('click', async () => {
    if (!state.deleteFood || state.mutating || state.uncertain) return;
    writeBusy(true);
    $('#confirm-delete').textContent = '삭제하는 중…';
    let deleted = false;
    try {
      await api.remove(state.deleteFood.idx);
      deleted = true;
      deleteDialog.close();
      state.deleteFood = null;
      toast('식재료를 삭제했어요.');
    } catch (error) {
      if (authenticationRequired(error)) return;
      if (error.status === 404) {
        deleted = true;
        deleteDialog.close();
        toast('이미 삭제됐거나 찾을 수 없는 식재료예요. 목록을 갱신합니다.');
      } else {
        state.uncertain = Boolean(error.uncertain || error.code === 'INVALID_RESPONSE');
        showMessage($('#delete-message'), state.uncertain
          ? '삭제 결과를 확인하지 못했어요. 목록에서 현재 상태를 먼저 확인해 주세요.' : error.message);
        $('#delete-reconcile').hidden = !state.uncertain;
      }
    } finally {
      writeBusy(false);
      $('#confirm-delete').textContent = '삭제하기';
    }
    if (deleted) await loadInventory();
  });
  $('#food-rows').addEventListener('click', event => {
    const button = event.target.closest('button[data-action]');
    if (!button || button.disabled || !state.results) return;
    const food = state.results.find(item => item.idx === Number(button.dataset.idx));
    if (!food) return;
    if (button.dataset.action === 'edit') openFood(food.idx);
    else openDelete(food);
  });
  document.querySelectorAll('[data-open-add]').forEach(button => button.addEventListener('click', () => openFood()));
  document.querySelectorAll('[data-filter]').forEach(button => button.addEventListener('click', () => {
    if (state.loading) return;
    state.filter = button.dataset.filter;
    state.page = 1;
    renderList();
  }));
  $('#search-form').addEventListener('submit', event => {
    event.preventDefault();
    if (state.mutating) return;
    const query = $('#search-input').value.trim();
    const invalid = FK.length(query) > 100 || /[\p{Cc}\p{Cs}]/u.test(query);
    $('#search-input').setAttribute('aria-invalid', String(invalid));
    if (invalid) { notice('검색어는 제어문자 없이 100자 이내로 입력해 주세요.'); return; }
    notice('');
    state.filter = 'all';
    loadInventory({ query, reuseAll: true });
  });
  $('#search-input').addEventListener('input', () => {
    if (!$('#search-input').value && state.query && !state.mutating) clearSearch();
  });
  $('#clear-search').addEventListener('click', clearSearch);
  $('#previous-page').addEventListener('click', () => { state.page -= 1; renderList(); });
  $('#next-page').addEventListener('click', () => { state.page += 1; renderList(); });
  $('#refresh-button').addEventListener('click', () => { notice(''); loadInventory(); });
  $('#notice-dismiss').addEventListener('click', () => notice(''));
  $('#state-action').addEventListener('click', () => stateAction());
  for (const id of ['close-food-dialog', 'cancel-food-dialog', 'food-reconcile']) $(`#${id}`).addEventListener('click', closeFood);
  for (const id of ['close-delete-dialog', 'cancel-delete-dialog', 'delete-reconcile']) $(`#${id}`).addEventListener('click', closeDelete);
  for (const dialog of [foodDialog, deleteDialog]) dialog.addEventListener('cancel', event => {
    event.preventDefault();
    if (dialog === foodDialog) closeFood(); else closeDelete();
  });
  $('#logout-button').addEventListener('click', async () => {
    if (state.mutating) return;
    inventoryController?.abort();
    writeBusy(true);
    try {
      await api.logout();
      form.reset();
      $('#food-rows').replaceChildren();
      shell.hidden = true;
      window.location.replace('/login.html');
    } catch (error) {
      if (!authenticationRequired(error)) notice('로그아웃 완료를 확인하지 못했어요. 잠시 후 다시 시도해 주세요.');
    } finally { writeBusy(false); }
  });

  async function boot() {
    bootController?.abort();
    const controller = new AbortController();
    bootController = controller;
    shell.hidden = true;
    $('#session-screen').hidden = false;
    $('#session-title').textContent = '냉장고를 준비하고 있어요';
    $('#session-description').textContent = '로그인 상태를 확인하고 있습니다.';
    $('#session-retry').hidden = true;
    $('#session-login').hidden = true;
    try {
      const user = await api.check({ signal: controller.signal });
      if (controller.signal.aborted) return;
      $('#user-name').textContent = `${user.name}님`;
      $('#user-name').title = `${user.name}님`;
      $('#user-avatar').textContent = Array.from(user.name.trim())[0] || 'F';
      $('#session-screen').hidden = true;
      shell.hidden = false;
      await loadInventory();
    } catch (error) {
      if (controller.signal.aborted || authenticationRequired(error)) return;
      $('#session-title').textContent = '연결을 확인해 주세요';
      $('#session-description').textContent = error.message;
      $('#session-retry').hidden = false;
      $('#session-login').hidden = false;
    }
  }
  $('#session-retry').addEventListener('click', boot);
  // 다른 탭 사용 후 돌아오거나 서울 날짜가 바뀌면 서버의 D-Day를 다시 받는다.
  function refreshIfStale() {
    if (shell.hidden || state.loading || state.mutating || foodDialog.open || deleteDialog.open) return;
    if (state.asOf && (state.asOf !== FK.seoulDate() || Date.now() - state.lastLoaded > 60000)) loadInventory();
  }
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshIfStale(); });
  setInterval(() => { if (!document.hidden && state.asOf && state.asOf !== FK.seoulDate()) refreshIfStale(); }, 60000);
  window.addEventListener('pagehide', () => {
    bootController?.abort();
    inventoryController?.abort();
    dialogVersion += 1;
    foodDialog.close();
    deleteDialog.close();
    state.editId = null;
    state.deleteFood = null;
    state.uncertain = false;
    shell.hidden = true;
    form.reset();
  });
  window.addEventListener('pageshow', event => { if (event.persisted) boot(); });
  boot();
})();
