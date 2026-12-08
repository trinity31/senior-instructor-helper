/* Read-only result polling. No submit, reload, key access or model dispatch. */
(() => {
  'use strict';
  const root = document.getElementById('preparation-turns');
  const notice = document.getElementById('response-status');
  const retry = document.getElementById('response-check');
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
