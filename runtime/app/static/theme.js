/* Browser appearance only: never writes polling, workers, or server settings. */
(() => {
  const key = 'rooftop.theme';
  const normalize = value => value === 'dark' ? 'dark' : 'light';
  const stored = () => { try { return normalize(localStorage.getItem(key)); } catch { return 'light'; } };
  let current = stored();
  const frames = new WeakSet();
  function paint(doc) {
    doc.documentElement.dataset.theme = current;
    try { doc.documentElement.dataset.gainColor = localStorage.getItem('argus-color-convention') === 'greenUp' ? 'green' : 'red'; } catch { doc.documentElement.dataset.gainColor = 'red'; }
    doc.documentElement.style.colorScheme = current;
    const meta = doc.querySelector('meta[name="color-scheme"]');
    if (meta) meta.content = current;
  }
  function paintFrame(frame) {
    try {
      const doc = frame.contentDocument;
      if (!doc?.head) return;
      if (!doc.getElementById('rooftopSharedTheme')) {
        const link = doc.createElement('link');
        link.id = 'rooftopSharedTheme'; link.rel = 'stylesheet';
        link.href = typeof window.__rooftopUrl === 'function' ? window.__rooftopUrl('/theme.css') : (location.origin + '/theme.css'); doc.head.append(link);
      }
      paint(doc);
    } catch { /* External frames are not part of the workspace theme. */ }
  }
  function bindFrames() {
    document.querySelectorAll('iframe.workbench-frame').forEach(frame => {
      if (!frames.has(frame)) { frames.add(frame); frame.addEventListener('load', () => paintFrame(frame)); }
      paintFrame(frame);
    });
  }
  function apply(value, persist = false) {
    current = normalize(value); paint(document);
    if (persist) { try { localStorage.setItem(key, current); } catch {} }
    const select = document.getElementById('themeSelect'); if (select) select.value = current;
    document.querySelectorAll('[data-theme-choice]').forEach(button => {
      button.setAttribute('aria-pressed', String(button.dataset.themeChoice === current));
    });
    bindFrames();
    window.dispatchEvent(new CustomEvent('rooftop:theme-changed', {detail: {theme: current}}));
  }
  paint(document);
  window.RooftopTheme = {get: () => current, set: value => apply(value, true)};
  window.addEventListener('storage', event => { if (event.key === key) apply(event.newValue); });
  document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('themeSelect')?.addEventListener('change', event => apply(event.target.value, true));
    document.getElementById('colorConvention')?.addEventListener('change', () => { paint(document); bindFrames(); });
    document.querySelectorAll('[data-theme-choice]').forEach(button => {
      button.addEventListener('click', () => apply(button.dataset.themeChoice, true));
    });
    apply(current);
    new MutationObserver(records => {
      if (records.some(record => [...record.addedNodes].some(node => node.nodeType === 1 && (node.matches?.('iframe') || node.querySelector?.('iframe'))))) bindFrames();
    }).observe(document.body, {childList: true, subtree: true});
  });
})();
