(() => {
  const forms = [...document.querySelectorAll('form[data-preparation-submit]')];
  const buttons = forms.flatMap(form => [...form.querySelectorAll('button[type="submit"]')]);
  let active = null;
  let disabled = [];
  for (const form of forms) {
    const status = form.querySelector('[data-submit-status]');
    const input = form.querySelector('#answer');
    const send = form.querySelector('button[value="answer"]');
    if (input && send) input.addEventListener('keydown', event => {
      if (event.key !== 'Enter' || event.shiftKey || event.altKey || event.ctrlKey || event.metaKey || event.isComposing || event.keyCode === 229) return;
      event.preventDefault();
      if (!active && !event.repeat && input.value.trim()) form.requestSubmit(send);
    });
    form.addEventListener('submit', event => {
      if (event.defaultPrevented) return;
      if (active || (input && event.submitter === send && !input.value.trim())) return event.preventDefault();
      active = form;
      status.querySelector('span').textContent = event.submitter?.dataset.waitLabel || form.dataset.preparationSubmit;
      status.hidden = false;
      status.scrollIntoView({block:'nearest'});
    });
    // Disable after the browser has captured the submitter's name and value.
    form.addEventListener('formdata', () => {
      if (active !== form || disabled.length) return;
      disabled = buttons.filter(button => !button.disabled);
      disabled.forEach(button => { button.disabled = true; });
    });
  }
  window.addEventListener('pageshow', () => {
    if (!active) return;
    active.querySelector('[data-submit-status]').hidden = true;
    disabled.forEach(button => { button.disabled = false; });
    disabled = [];
    active = null;
  });
  const interview = document.getElementById('interview');
  if (interview && document.querySelector('.interview-chat .chat-message--user')) interview.scrollIntoView({block:'end'});
  if (document.querySelector('[data-running-interview]')) {
    let checks = 0;
    const check = async () => {
      if (++checks > 100) return;
      if (!document.hidden) {
        try {
          const response = await fetch(location.pathname + 'status/', {cache:'no-store'});
          if (response.ok && !(await response.json()).running) return location.reload();
        } catch (_) {}
      }
      setTimeout(check, 3000);
    };
    setTimeout(check, 3000);
    return;
  }
  const filters = document.querySelector('form.lesson-filters');
  if (filters) {
    filters.addEventListener('change', event => {
      if (event.target.matches('select')) filters.requestSubmit();
    });
    return;
  }
  const source = document.getElementById('lesson-suggestions');
  if (!source) return;
  const pairs = JSON.parse(source.textContent);
  ['location', 'class_name'].forEach((name, col) => {
    const field = document.getElementById('id_' + name);
    const values = [...new Set(pairs.map(pair => pair[col]).filter(Boolean))];
    if (!field || !values.length) return;
    const wrap = document.createElement('div');
    wrap.className = 'suggest-wrap';
    field.before(wrap);
    const list = document.createElement('div');
    list.id = name + '-choices';
    list.className = 'suggest-list';
    list.hidden = true;
    list.setAttribute('role', 'listbox');
    list.setAttribute('aria-label', col ? '최근 반' : '최근 장소');
    wrap.append(field, list);
    field.autocomplete = 'off';
    field.setAttribute('role','combobox');
    field.setAttribute('aria-autocomplete','list');
    field.setAttribute('aria-controls',list.id);
    let index = -1;
    function close() {
      index = -1;
      list.hidden = true;
      field.setAttribute('aria-expanded','false');
      field.removeAttribute('aria-activedescendant');
    }
    close();
    function choose(value) {
      field.value = value;
      close();
    }
    function show(query = '') {
      close();
      list.replaceChildren();
      for (const value of values) {
        if (!value.toLowerCase().includes(query.trim().toLowerCase())) continue;
        const item = document.createElement('div');
        item.id = list.id + '-' + list.childElementCount;
        item.setAttribute('role','option');
        item.textContent = value;
        item.addEventListener('click', () => choose(value));
        list.append(item);
      }
      if (list.childElementCount) {
        list.hidden = false;
        list.scrollTop = 0;
        field.setAttribute('aria-expanded','true');
      }
    }
    list.addEventListener('mousedown', e => e.preventDefault());
    field.addEventListener('focus', () => show());
    field.addEventListener('click', () => show());
    field.addEventListener('input', () => show(field.value));
    field.addEventListener('blur', close);
    field.addEventListener('keydown', e => {
      if (e.isComposing || e.keyCode === 229) return;
      if (e.key === 'Escape') return close();
      if (e.key === 'Enter' && !list.hidden) {
        e.preventDefault();
        if (index >= 0) choose(list.children[index].textContent);
        else close();
        return;
      }
      if (!['ArrowDown','ArrowUp'].includes(e.key)) return;
      e.preventDefault();
      if (list.hidden) show();
      const n = list.childElementCount;
      if (index >= 0) list.children[index].setAttribute('aria-selected','false');
      index = e.key === 'ArrowDown' ? (index + 1) % n : (index <= 0 ? n - 1 : index - 1);
      const active = list.children[index];
      active.setAttribute('aria-selected','true');
      field.setAttribute('aria-activedescendant',active.id);
      active.scrollIntoView({block:'nearest'});
    });
  });
})();

/* Read-only result polling. No submit, reload, key access or model dispatch. */
(() => {
  'use strict';
  const root = document.getElementById('preparation-turns');
  const notice = document.getElementById('response-status');
  const retry = document.getElementById('response-check');
  document.addEventListener('click', (event) => {
    if (!event.target.closest('a.manual-edit-link')) return;
    const draft = document.querySelector('[name=message]');
    if (draft && draft.value.trim()) {
      event.preventDefault();
      notice.textContent = '미전송 요청이 있습니다. 내용을 복사한 뒤 입력창을 비우고 직접 편집을 열어 주세요.';
      draft.focus();
    }
  });
  const editor = document.querySelector('textarea[name=body]');
  if (editor) {
    const expand = () => {
      editor.style.height = 'auto'; editor.style.height = `${editor.scrollHeight + 4}px`;
      // Native multipart form encoding canonicalizes textarea newlines to CRLF.
      const bytes = new TextEncoder().encode(editor.value.replace(/\r?\n/g, '\r\n')).length;
      const invalid = !editor.value.trim() || bytes > 120000;
      editor.form.querySelector('button[type=submit]').disabled = invalid;
      editor.setCustomValidity(invalid ? '강의안 내용을 입력해 주세요. 최대 UTF-8 120,000바이트까지 저장할 수 있습니다.' : '');
      document.getElementById('manual-length').textContent = `${bytes.toLocaleString('ko-KR')} / 120,000바이트${invalid ? ' · 내용을 입력하거나 줄여 주세요.' : ''}`;
    };
    editor.addEventListener('input', expand);
    window.addEventListener('resize', expand);
    expand();
  }
  document.addEventListener('submit', (event) => {
    if (!event.target.matches('.approval-form')) return;
    const draft = document.querySelector('[name=message]');
    if (draft && draft.value.trim()) {
      event.preventDefault();
      notice.textContent = '미전송 수정 내용이 있습니다. 먼저 보내서 답변을 검토하거나, 내용을 복사한 뒤 입력창을 비우고 승인해 주세요.';
      draft.focus();
    }
  });
  if (!root || !notice || !retry || root.dataset.running !== 'true') return;
  const url = new URL(root.dataset.statusUrl, window.location.href);
  if (url.origin !== window.location.origin) return;
  let timer, inFlight = false, stopped = false, failures = 0;
  let deadline = Date.now() + 180000;
  function pause(message) {
    stopped = true;
    clearTimeout(timer);
    notice.textContent = message;
    retry.hidden = false;
  }
  function schedule(delay = 2000) {
    clearTimeout(timer);
    if (!stopped && !document.hidden && root.dataset.running === 'true') {
      timer = setTimeout(check, delay);
    }
  }
  async function check() {
    if (inFlight || stopped || document.hidden || root.dataset.running !== 'true') return;
    if (Date.now() > deadline) {
      pause('응답 확인이 지연되고 있습니다. 아래 버튼으로 결과만 다시 확인할 수 있습니다.');
      return;
    }
    inFlight = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    try {
      const response = await fetch(url, {method: 'GET', credentials: 'same-origin',
        cache: 'no-store', redirect: 'error', headers: {'Accept': 'application/json'},
        signal: controller.signal});
      if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) {
        throw new Error('Result unavailable');
      }
      const data = await response.json();
      if (typeof data.html !== 'string' || typeof data.running !== 'boolean' || typeof data.failed !== 'boolean') {
        throw new Error('Invalid result');
      }
      // Trusted same-origin Django fragment; all model/user text is HTML-escaped.
      // Replace only conversation output, never the form or its unsent draft.
      if (root.innerHTML !== data.html) root.innerHTML = data.html;
      root.dataset.running = String(data.running);
      root.setAttribute('aria-busy', String(data.running));
      failures = 0;
      notice.textContent = data.running ? '' : (data.failed
        ? '응답을 완료하지 못했습니다. 오류 안내를 확인해 주세요.' : '완료된 답변을 표시했습니다.');
      if (!data.running) { stopped = true; retry.hidden = true; }
    } catch (_) {
      failures += 1;
      if (failures >= 3) pause('응답 상태를 확인하지 못했습니다. 로그인·연결 상태를 확인한 뒤 결과만 다시 조회해 주세요.');
    } finally {
      clearTimeout(timeout);
      inFlight = false;
      schedule();
    }
  }
  retry.addEventListener('click', () => {
    stopped = false; failures = 0; deadline = Date.now() + 180000;
    retry.hidden = true; notice.textContent = '응답 상태를 확인하고 있습니다.';
    schedule(0);
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) clearTimeout(timer);
    else if (!stopped) { deadline = Date.now() + 180000; schedule(0); }
  });
  schedule(0);
})();
