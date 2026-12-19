// Keep only the newest unsent value. A final change uses the same slot as a drag.
export function makeLightQueue(send, changed, {
  now = () => performance.now(), setTimer = setTimeout, clearTimer = clearTimeout,
} = {}) {
  let queued = null, active = null, timer = null, nextTime = 0, closed = false;

  function clearPending() {
    queued = null;
    if (timer !== null) clearTimer(timer);
    timer = null;
  }

  async function dispatch(value) {
    active = value;
    nextTime = now() + 200;
    let accepted = false;
    try { accepted = await send(value) === true; }
    catch { /* The card reports both rejected requests and transport failures. */ }
    active = null;
    if (closed) return;
    changed(accepted);
    pump();
  }

  function pump() {
    if (closed || active !== null || queued === null || timer !== null) return;
    const delay = nextTime - now();
    if (delay > 0) {
      timer = setTimer(() => { timer = null; pump(); }, delay);
      return;
    }
    const value = queued;
    queued = null;
    void dispatch(value);
  }

  return {
    get value() { return queued ?? active; },
    offer(value) {
      if (closed || queued === value || (queued === null && active === value)) return;
      queued = value === active ? null : value;
      pump();
      changed();
    },
    clearPending,
    dispose() {
      closed = true;
      clearPending();
    },
  };
}

export function captureStatus() {
  // Ordinary single shots are local. Only the picker can attest to a group receipt.
  return '照片存本机';
}
