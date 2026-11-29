// A publication check reads only the current revision. Load the report once it changes.
(() => {
  'use strict';
  const original = document.querySelector('meta[name="mmg-report-version"]')?.content;
  const params = new URLSearchParams(location.search);
  if (!original || location.pathname !== '/' || params.has('static') || params.has('ohreport')) return;

  const interval = 15000;
  let delay = interval;
  let timer, pending = false, loading = false, printing = false, busy = false;
  let requestAgain = false, channel, notice, message, refreshButton;
  let lastInteraction = 0;
  const filteredViews = new WeakSet();
  const activeView = () => document.querySelector('main .view.on');

  function schedule(ms) {
    clearTimeout(timer);
    if (!document.hidden && !loading) timer = setTimeout(check, ms);
  }

  function draftOpen() {
    return printing || document.querySelector('dialog[open], #qrbig.on, #paperwrap.on, #drawer.on, [data-report-draft], #gs-r:not([hidden])')
      || document.activeElement?.matches('input:not([type="button"]), select:not(#section-picker), textarea, [contenteditable="true"]')
      || document.querySelector('#swms-review-form:not([hidden]) #swms-confirm:checked')
      || (document.querySelector('#cs-check-amount')?.value && !document.querySelector('#cs-check-result')?.dataset.state);
  }

  function showNotice(text, canRefresh) {
    if (!notice) {
      notice = document.createElement('aside');
      notice.className = 'report-update-notice noprint';
      message = document.createElement('span');
      message.setAttribute('role', 'status');
      refreshButton = document.createElement('button');
      refreshButton.type = 'button';
      refreshButton.textContent = 'Refresh this view';
      refreshButton.addEventListener('click', () => updateView(true));
      notice.append(message, refreshButton);
      document.body.append(notice);
    }
    if (message.textContent !== text) message.textContent = text;
    refreshButton.hidden = !canRefresh;
  }

  function updateView(explicit = false) {
    if (loading || document.hidden) return;
    if (draftOpen()) {
      showNotice('New report ready. Your current entry or open report will stay here until you finish.', false);
    } else if (!explicit && (filteredViews.has(activeView()) || activeView()?.querySelector('#oh-context[data-filtered="true"], #cs-check-result[data-state]'))) {
      showNotice('New report ready. Refresh to reopen this section with its default filters.', true);
    } else if (explicit || Date.now() - lastInteraction > 900) {
      loading = true;
      location.reload();
      return;
    }
    schedule(1200);
  }

  async function check() {
    if (document.hidden || loading) return;
    if (pending) return updateView();
    if (busy) return;
    busy = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 8000);
    try {
      const result = await fetch('/report-revision', {
        headers: {'X-Portal': '1'}, credentials: 'same-origin', cache: 'no-store',
        redirect: 'error', signal: controller.signal
      });
      if (!result.ok) throw new Error('Revision check failed');
      const {revision} = await result.json();
      pending = typeof revision === 'string' && revision.length > 0 && revision !== original;
      delay = interval;
    } catch {
      delay = Math.min(delay * 2, 120000);
    } finally {
      clearTimeout(timeout);
      busy = false;
      if (pending) updateView();
      else schedule(requestAgain ? 0 : delay);
      requestAgain = false;
    }
  }

  function wake() {
    if (!document.hidden) schedule(80);
  }
  function published() {
    if (busy) requestAgain = true;
    wake();
  }

  // A selection can carry the name of a worker. Keep this state in the open page only.
  function trackFilter(event) {
    const view = event.target.closest('.view');
    if (view && !event.target.closest('form, #v-upload, dialog')) filteredViews.add(view);
  }
  document.addEventListener('input', trackFilter, true);
  document.addEventListener('change', trackFilter, true);
  document.addEventListener('click', event => {
    if (event.target.closest('[data-hire-holder], [data-hire-company]')) {
      const view = activeView();
      if (view) filteredViews.add(view);
    }
    if (event.target.closest('#oh-reset')) filteredViews.delete(activeView());
  });
  for (const type of ['scroll', 'pointerdown', 'keydown']) {
    document.addEventListener(type, () => { lastInteraction = Date.now(); }, {capture: true, passive: true});
  }
  window.addEventListener('beforeprint', () => { printing = true; });
  window.addEventListener('afterprint', () => { printing = false; if (pending) wake(); });
  document.addEventListener('visibilitychange', () => document.hidden ? clearTimeout(timer) : wake());
  window.addEventListener('focus', wake);
  window.addEventListener('online', wake);
  window.addEventListener('pageshow', event => { if (event.persisted) wake(); });
  try {
    channel = new BroadcastChannel('mmg-report-publication');
    channel.onmessage = event => { if (event.data === 'published') published(); };
  } catch { /* Polling also works with cross-tab messaging disabled. */ }
  window.addEventListener('mmg:report-published', () => {
    try { channel?.postMessage('published'); } catch { /* Polling remains available. */ }
    published();
  });
  schedule(interval);
})();
