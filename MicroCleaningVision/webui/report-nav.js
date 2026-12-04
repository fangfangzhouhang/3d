// Enable workbench navigation only when report.html is served via the live bridge HTTP origin.
(() => {
  if (!['http:', 'https:'].includes(window.location.protocol)) return;
  const link = document.getElementById('workbench-back-link');
  const offline = document.getElementById('workbench-offline-note');
  if (!link) return;
  link.hidden = false;
  if (offline) offline.hidden = true;
  link.addEventListener('click', event => {
    try {
      if (document.referrer) {
        const ref = new URL(document.referrer);
        if (ref.origin === window.location.origin
            && !ref.pathname.startsWith('/workflow-runs/')
            && window.history.length > 1) {
          event.preventDefault();
          window.history.back();
        }
      }
    } catch {
      // Fall back to default <a href="/"> link navigation.
    }
  });
})();
