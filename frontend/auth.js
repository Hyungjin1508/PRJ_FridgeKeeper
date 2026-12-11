(() => {
  'use strict';
  const { api, validateAuth, showMessage, showFields } = window.FridgeKeeper;
  const registering = document.body.dataset.page === 'register';
  const form = document.querySelector('#auth-form');
  const fields = document.querySelector('#auth-fields');
  const submit = document.querySelector('#auth-submit');
  const message = document.querySelector('#auth-message');
  const password = document.querySelector('#auth-password');
  const toggle = document.querySelector('#password-toggle');
  let busy = false;
  let interacted = false;
  let sessionCheck;

  form.addEventListener('input', () => { interacted = true; });
  toggle.addEventListener('click', () => {
    const visible = password.type === 'password';
    password.type = visible ? 'text' : 'password';
    toggle.textContent = visible ? '숨기기' : '보기';
    toggle.setAttribute('aria-label', visible ? '비밀번호 숨기기' : '비밀번호 표시');
    toggle.setAttribute('aria-pressed', String(visible));
  });

  async function checkSession() {
    sessionCheck?.abort();
    const controller = new AbortController();
    sessionCheck = controller;
    try {
      await api.check({ signal: controller.signal });
      if (!busy && !interacted) window.location.replace('/');
    } catch (error) {
      if (controller.signal.aborted || busy || interacted) return;
      if (error.status !== 401) showMessage(message, error.message);
      else if (new URLSearchParams(window.location.search).get('reason') === 'session') {
        showMessage(message, '로그인 시간이 만료됐어요. 다시 로그인해 주세요.', true);
      }
    }
  }

  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (busy) return;
    sessionCheck?.abort();
    const values = { email: form.elements.email.value.trim(), password: password.value };
    if (registering) values.name = form.elements.name.value.trim();
    const errors = validateAuth(values, registering);
    if (!errors.email && !form.elements.email.validity.valid) errors.email = '올바른 이메일 주소를 입력해 주세요.';
    showFields(form, errors);
    showMessage(message, '');
    if (Object.keys(errors).length) {
      form.querySelector('[aria-invalid="true"]')?.focus();
      return;
    }
    busy = true;
    fields.disabled = true;
    submit.disabled = true;
    form.setAttribute('aria-busy', 'true');
    submit.firstChild.textContent = registering ? '가입하는 중…' : '로그인하는 중…';
    try {
      if (registering) {
        await api.register(values);
        form.reset();
        form.hidden = true;
        document.querySelector('#register-success').hidden = false;
        document.querySelector('#register-success a').focus();
      } else {
        await api.login(values);
        password.value = '';
        window.location.replace('/');
      }
    } catch (error) {
      showFields(form, error.fields);
      let text = error.message;
      if (registering && (error.uncertain || error.code === 'INVALID_RESPONSE')) text += ' 가입됐을 수 있으니 로그인 화면에서 먼저 확인해 주세요.';
      showMessage(message, text);
      password.value = '';
    } finally {
      // 화면을 떠날 때까지도 비밀번호를 별도 저장소나 로그에 남기지 않는다.
      values.password = '';
      busy = false;
      fields.disabled = false;
      submit.disabled = false;
      form.setAttribute('aria-busy', 'false');
      submit.firstChild.textContent = registering ? '회원가입' : '로그인';
      password.type = 'password';
      toggle.textContent = '보기';
      toggle.setAttribute('aria-label', '비밀번호 표시');
      toggle.setAttribute('aria-pressed', 'false');
    }
  });

  window.addEventListener('pagehide', () => { sessionCheck?.abort(); password.value = ''; });
  window.addEventListener('pageshow', event => { if (event.persisted) checkSession(); });
  checkSession();
})();
