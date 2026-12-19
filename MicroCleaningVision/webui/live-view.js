import {button, View} from './components.js';
import {cameraPreview, updateCameraView} from './camera-view.js';
import {captureStatus, makeLightQueue} from './light-controls.js';
import './dataset-capture-panel.js';

// Use the shell's existing tap thresholds. Commit on click, after pointerup,
// so closing a modal cannot retarget a touch click to the motion pad behind it.
export function bindCameraTaps(shell, interval, distance, duration, movement) {
  // Use the same coalescing queue as manual and fullscreen views. The shell
  // survives frame renders, so an event cannot land on a prior bridge session.
  shell.addEventListener('pointerdown', event => {
    const slider = event.target;
    if (!slider.matches('[data-work-light]') || slider.disabled || !event.isPrimary) return;
    const control = new AbortController();
    slider.dataset.dragging = 'true';
    const release = () => {
      control.abort();
      delete slider.dataset.dragging;
      requestAnimationFrame(() => {
        if (slider.isConnected && shell.route === 'work' && !slider.dataset.dragging) shell.renderPage();
      });
    };
    for (const name of ['pointerup', 'pointercancel', 'blur']) {
      window.addEventListener(name, release, {capture:true, signal:control.signal});
    }
  });
  shell.addEventListener('input', event => {
    const range = event.target;
    if (!range.matches('[data-work-light]') || range.disabled) return;
    const s = shell.state;
    if (!shell.online || !s?.session || !s.light?.available || s.busy || s.stopped || s.confirmation) return;
    const percent = Number(range.value);
    range.nextElementSibling.textContent = percent + '%';
    shellLighting(shell, s.session).offer(percent);
  });
  let down, previous;
  const reset = () => { down = previous = null; };
  function surface(target) {
    if (target.closest('button,input,label,select,textarea,a,[data-action],[data-live-bar]')) return;
    const dialog = target.closest('[data-live-dialog]');
    if (dialog) return dialog;
    const frame = target.closest('mcv-live-view .live-frame');
    if (frame) return frame;
    // Never bind panorama, annotation, target-selection or adjustment surfaces.
    if (shell.route === 'work' && shell.state?.phase === 'live' && !shell.state.panorama &&
        !shell.state.workflow && target.matches('mcv-work img[data-camera-frame][data-camera-source="camera"]')) {
      return shell;
    }
  }
  shell.addEventListener('pointerdown', event => {
    const area = surface(event.target);
    if (!area || !event.isPrimary || event.button !== 0) { reset(); return; }
    down = {area, type:event.pointerType, id:event.pointerId, x:event.clientX, y:event.clientY, time:performance.now()};
  });
  shell.addEventListener('pointercancel', reset);
  shell.addEventListener('pointermove', event => {
    if (down && event.pointerId === down.id && Math.hypot(event.clientX-down.x,event.clientY-down.y) > movement) reset();
  });
  // A fresh SSE frame can replace the workbench image between down and up.
  // Its mouse click can then be lost or land on #content. Check both hits
  // against the camera surface; dialog exit still waits for the final click.
  shell.addEventListener('pointerup', event => {
    if (down?.area !== shell || event.pointerType !== 'mouse') return;
    const hit = document.elementFromPoint(event.clientX,event.clientY);
    if (down.id !== event.pointerId || !hit || surface(hit) !== shell) return reset();
    finish(event,shell);
  });
  shell.addEventListener('click', event => {
    if (down) finish(event,surface(event.target));
  });
  function finish(event,area) {
    const tap = down, now = performance.now();
    down = null;
    if (!tap || area !== tap.area || now-tap.time > duration ||
        Math.hypot(event.clientX-tap.x,event.clientY-tap.y) > movement) { reset(); return; }
    const first = previous;
    previous = tap;
    if (!first || first.area !== area || first.type !== tap.type || tap.time-first.time > interval ||
        Math.hypot(tap.x-first.x,tap.y-first.y) > distance) return;
    reset();
    if (area.matches('[data-live-dialog]')) area.closest('mcv-live-view').closeFullscreen();
    else if (area !== shell) area.closest('mcv-live-view').openFullscreen();
    else {
      const viewer = document.createElement('mcv-live-view');
      viewer.setAttribute('compact','');
      viewer.setAttribute('floating','');
      shell.append(viewer);
      updateCameraOverlay(shell);
      viewer.openFullscreen();
      if (!viewer.full) viewer.remove();
    }
  }
}

// Keep a workspace overlay outside #content, which is rebuilt as frames arrive.
export function updateCameraOverlay(shell) {
  const viewer = shell.querySelector('mcv-live-view[floating]');
  if (!viewer) return;
  if (shell.route !== 'work') { viewer.remove(); return; }
  viewer.data = {state:shell.state, online:shell.online, send:(...args) => shell.send(...args)};
}

// The dataset role lives in the operator's form, not in the bridge. Never reuse
// it for another shell, connection or group, even on the same physical screen.
const selection = new WeakMap();
export function clearCaptureRole(shell) { selection.delete(shell); }

// A drag can end immediately before a page change. Keep its final level in
// the current shell session, with the same throttle and no automatic retries.
const lighting = new WeakMap();
function shellLighting(shell, session) {
  const previous = lighting.get(shell);
  if (previous && previous.session === session) return previous.queue;
  previous?.queue.dispose();
  const queue = makeLightQueue(percent => {
    const s = shell.state;
    if (!shell.isConnected || !shell.online || !s || s.session !== session ||
        !s.light?.available || s.stopped || s.busy || s.confirmation) return false;
    return shell.send('light.set', {percent});
  }, accepted => {
    if (shell.state?.session !== session) return;
    const slider = shell.querySelector('[data-work-light]');
    if (slider && !slider.dataset.dragging && queue.value === null) {
      const actual = shell.state.light;
      slider.value = actual?.enabled ? actual.percent : 0;
      slider.nextElementSibling.textContent = slider.value + '%';
    }
    for (const viewer of shell.querySelectorAll('mcv-live-view')) {
      if (viewer.lightQueue !== queue) continue;
      if (accepted !== undefined) viewer.lightError = !accepted;
      if (accepted === false) viewer.fullscreenFeedback('亮度发送失败，请重试');
      viewer.renderLight();
    }
  });
  lighting.set(shell, {session, queue});
  return queue;
}

export function cancelPendingLight(shell) {
  lighting.get(shell)?.queue.clearPending();
}

function selectedRole(viewer) {
  const shell = viewer.closest('mcv-shell'), state = viewer.data.state;
  const saved = selection.get(shell);
  return saved && saved.session === state?.session && saved.group === state?.dataset?.group?.group_id ? saved.role : '';
}

class LiveView extends View {
  setOffline() {
    this.data = {...this.data, online: false};
  }

  disconnectedCallback() {
    this.closeFullscreen();
    this.lightQueue = null;
    this.lightSession = undefined;
    this.probedSession = undefined;
    this.probingSession = undefined;
  }

  render() {
    const {state = {}, online = false} = this.data;
    if (this.hasAttribute('compact')) {
      if (!this.querySelector('.live-frame')) {
        this.innerHTML = `<div class="live-frame" data-manual-camera aria-label="实时画面，双击全屏"></div>
          <div class="live-light" data-manual-light>
            <label for="manual-light-range">亮度</label>
            <input type="range" id="manual-light-range" min="0" max="100" step="1" disabled>
            <span class="light-percent">—</span>
            <span class="light-status" role="status" hidden></span>
          </div>`;
        this.bindLightRange(this.querySelector('.live-light input'));
      }
      if (!this.hasAttribute('floating')) {
        const frame = this.querySelector('.live-frame');
        const src = this.liveSource();
        if (src && src !== this.badFrame) {
          this.badFrame = null;
          updateCameraView(frame, state, {online});
          const image = frame.querySelector('img');
          image.onerror = () => {
            if (!image.isConnected || this.liveSource() !== src || !image.complete || image.naturalWidth) return;
            this.badFrame = src;
            this.noSignal(frame);
          };
        } else this.noSignal(frame);
      }
      this.updateLightSession(state);
      this.renderFullscreen();
      this.renderLight();
      this.probeLight(state, online);
      return;
    }
    if (!this.querySelector('.live-frame')) {
      const capturePage = this.data.id === 'capture';
      this.datasetPanelOpen = capturePage ? true : undefined;
      this.innerHTML = `<section class="page live-view${capturePage?' capture-view':''}">
        <div class="page-head">
          ${button(capturePage?'← 首页':'← 返回流程', 'tool.back', {}, 'text-button')}
          <h1>${capturePage?'采集预览':'实时画面'}</h1>
          ${capturePage?button('打开相机','camera.open',{},'primary capture-connect')+button('手动粗调','tool.nav',{id:'jog'},'capture-jog'):''}
          <button type="button" class="btn live-dataset-toggle" data-dataset-toggle
            aria-controls="live-dataset-panel" aria-expanded="false">数据采集</button>
          <button type="button" class="btn" data-live-fullscreen aria-haspopup="dialog">全屏</button>
        </div>
        <div class="stage live-frame"></div>
        <div class="live-controls">
          <section class="live-light card" aria-labelledby="live-light-title">
            <div class="live-light-controls">
              <h2 id="live-light-title">照明</h2>
              <button type="button" class="btn light-switch" role="switch" aria-label="照明电源"
                aria-checked="false" aria-describedby="live-light-status" disabled>开启</button>
              <input type="range" min="0" max="100" step="1" aria-label="照明亮度"
                aria-describedby="live-light-status" disabled>
              <span class="light-percent">—</span>
            </div>
            <p id="live-light-status" class="light-status" role="status"></p>
          </section>
          <div class="row live-actions">
            <small class="capture-status" role="status"></small>
            ${button(capturePage?'仅拍单图':'拍照存证', 'camera.capture')}
            ${capturePage?'':button('去手动控制', 'tool.nav', {id: 'jog'})+button('去自动对焦', 'open-prefocus', {}, 'primary')}
          </div>
        </div>
        <mcv-dataset-capture-panel id="live-dataset-panel" hidden></mcv-dataset-capture-panel>
      </section>`;
      this.bindLightControls();
      this.addEventListener('change', event => {
        const shell = this.closest('mcv-shell'), {state} = this.data;
        const group = state?.dataset?.group?.group_id;
        if (shell && group && event.target.matches('mcv-dataset-capture-panel select[name="role"]')) {
          selection.set(shell, {session:state.session, group, role:event.target.value});
        }
      });
      this.querySelector('[data-live-fullscreen]').addEventListener('click', () => this.openFullscreen());
      this.querySelector('[data-dataset-toggle]').addEventListener('click', () => {
        const panel = this.querySelector('mcv-dataset-capture-panel');
        this.datasetPanelOpen = panel.hidden;
        this.renderDataset();
        if (!panel.hidden) panel.scrollIntoView({block: 'nearest', inline: 'nearest'});
      });
    }
    const stage = this.querySelector('.live-frame');
    const capture = this.data.id === 'capture' && state.mode === 'real';
    const src = this.liveSource();
    const missing = capture && (state.stopped || !src || this.badFrame === src);
    if (missing) {
      const note = !online ? '设备桥未连接' : state.stopped ? '已停止 · 请核对现场' : !state.camera ? '请先打开相机' :
        state.panorama ? '流程预览暂停' : '相机无信号 · 等待实时画面';
      if (stage.querySelector('[data-camera-empty] strong')?.textContent !== note) {
        stage.innerHTML = '<div class="scene-empty" data-camera-empty role="status"><strong>' + note + '</strong></div>';
      }
    } else {
      updateCameraView(stage, state, {online});
      const image = capture && stage.querySelector('img');
      if (image) {
        this.badFrame = null;
        image.onerror = () => {
          if (!image.isConnected || this.liveSource() !== src || !image.complete || image.naturalWidth) return;
          this.badFrame = src;
          this.render();
        };
      }
    }
    const photo = this.querySelector('[data-action="camera.capture"]');
    const fallback = capture ? missing && state.camera : cameraPreview(state)?.source === 'fallback';
    photo.title = !online ? '桥未连接' : fallback ? '相机无信号，无法拍照' : !cameraPreview(state) ? '暂无实时帧' : '';
    const restart = this.querySelector('[data-action="camera.restart"]');
    if (fallback && online && !state.stopped && state.phase === 'live' && !state.panorama) {
      if (!restart) photo.insertAdjacentHTML('beforebegin',button('重新连接相机','camera.restart'));
      this.querySelector('[data-action="camera.restart"]').disabled = !online || state.busy || state.stopped;
    } else restart?.remove();
    const disabled = Boolean(photo.title) || this.fullscreenBlocked();
    const connect = this.querySelector('.capture-connect');
    if (connect) {
      connect.hidden = Boolean(state.camera);
      connect.disabled = !online || state.busy || state.confirmation || state.stopped || !!state.panorama || !['idle','live'].includes(state.phase);
      const jog = this.querySelector('.capture-jog');
      jog.disabled = !online || this.fullscreenBlocked() || !!state.panorama;
    }
    const pending = photo.getAttribute('aria-busy') === 'true';
    if (pending) photo.dataset.d6WasDisabled = String(disabled);
    photo.disabled = disabled || pending;
    const note = this.querySelector('.capture-status');
    const text = capture && missing ? '' : fallback ? photo.title : captureStatus(state.capture);
    if (note.textContent !== text) note.textContent = text;
    this.renderDataset();
    this.updateLightSession(state);
    this.renderFullscreen();
    this.renderLight();
    this.probeLight(state, online);
  }

  noSignal(frame) {
    const {state:s, online} = this.data;
    const canConnect = online && s?.mode === 'real' && !s.panorama && !s.busy &&
      !s.confirmation && !s.stopped && ['idle','live'].includes(s.phase);
    const action = canConnect ? s.camera ? 'camera.restart' : 'camera.open' : '';
    if (frame.querySelector('[data-no-signal]')?.dataset.noSignal === action) return;
    frame.innerHTML = '<div data-no-signal="' + action + '" role="status">无信号' +
      (action ? button(s.camera ? '重新连接相机' : '打开相机',action) : '') + '</div>';
  }

  fullscreenBlocked() {
    const {state = {}} = this.data;
    return Boolean(state.busy || state.confirmation || state.stopped || state.pump ||
      state.adjustment?.active || ['stopped', 'scanning', 'cleaning', 'rechecking'].includes(state.phase));
  }

  openFullscreen() {
    if (this.full || this.fullscreenBlocked() || this.closest('mcv-shell')?.querySelector('#modal .overlay, [data-picker-open]')) return;
    const dialog = document.createElement('dialog');
    dialog.setAttribute('data-live-dialog', '');
    dialog.lang = 'zh-CN';
    dialog.setAttribute('aria-label', '全屏实时画面');
    dialog.innerHTML = `
      <p data-live-signal role="status">无信号</p>
      <button type="button" data-live-exit autofocus>退出</button>
      <div data-live-bar>
        <div><label for="live-full-brightness">亮度</label><span class="live-locked">点动已锁定</span></div>
        <input type="range" id="live-full-brightness" data-live-brightness min="0" max="100" step="1" disabled>
        <span data-live-percent>—</span>
        <button type="button" data-live-capture disabled>拍照</button>
      </div>
      <p data-live-feedback role="status" hidden></p>`;
    const find = name => dialog.querySelector('[data-live-' + name + ']');
    const state = this.data.state;
    this.full = {dialog, session:state?.session, armed:state?.armed, up:state?.z_limits?.up,
      down:state?.z_limits?.down, power:state?.motor_power, signal:find('signal'), range:find('brightness'),
      percent:find('percent'), photo:find('capture'), feedback:find('feedback')};
    this.bindLightRange(this.full.range);
    find('exit').addEventListener('click', () => this.closeFullscreen());
    this.full.photo.addEventListener('click', () => this.captureFullscreen());
    dialog.addEventListener('cancel', event => { event.preventDefault(); this.closeFullscreen(); });
    this.append(dialog);
    dialog.showModal();
    this.renderFullscreen();
    this.renderLight();
  }

  closeFullscreen() {
    const full = this.full;
    if (!full) return;
    this.full = null;
    clearTimeout(full.feedbackTimer);
    this.draggingLight = false;
    this.lastRangeInput = undefined;
    full.dialog.close();
    full.dialog.remove();
    if (this.hasAttribute('floating')) this.remove();
    else if (this.isConnected) this.renderLight();
  }

  liveSource() {
    const {state, online} = this.data;
    const preview = online && state?.mode === 'real' && cameraPreview(state);
    // The bridge publishes PNG bytes inline. Reject URLs and other image formats,
    // including a still image or a labelled placeholder with a mismatched MIME.
    return preview?.source === 'camera' && typeof preview.src === 'string' &&
      preview.src.startsWith('data:image/png;base64,iVBORw0KGgo') ? preview.src : null;
  }

  renderFullscreen() {
    const blocked = this.fullscreenBlocked();
    const entry = this.querySelector('[data-live-fullscreen]');
    if (entry) entry.disabled = blocked || (this.data.id === 'capture' && !this.data.online);
    const full = this.full;
    if (!full) return;
    const state = this.data.state;
    const warning = full.session !== state?.session ? '连接已切换，请核对状态'
      : !full.up && state?.z_limits?.up === true ? 'Z 上限位已触发'
      : !full.down && state?.z_limits?.down === true ? 'Z 下限位已触发'
      : full.power === true && state?.motor_power !== true ? '电机电源未接通或信号中断'
      : full.armed && !state?.armed ? '武装已解除' : '';
    if (blocked || warning) {
      const shell = this.closest('mcv-shell');
      this.lightQueue?.clearPending();
      this.closeFullscreen();
      if (warning) shell?.notify(warning);
      return;
    }
    full.armed = state?.armed;
    full.up = state?.z_limits?.up;
    full.down = state?.z_limits?.down;
    full.power = state?.motor_power;
    const src = this.liveSource();
    if (full.src !== src) {
      full.src = src;
      // Never reuse the normal page's image: it can contain a labelled fallback.
      // Only the latest request may publish pixels, even after a rapid reconnect.
      const image = full.loading = src ? new Image() : null;
      if (!image) this.clearFullscreenImage(full);
      else {
        image.alt = '相机实时画面';
        image.setAttribute('data-live-image', '');
        image.onload = () => {
          if (this.full !== full || image !== full.loading || this.liveSource() !== src) return;
          full.image?.remove();
          full.image = image;
          full.dialog.prepend(image);
          full.signal.hidden = true;
          full.photo.disabled = Boolean(this.savingPhoto);
        };
        image.onerror = () => {
          if (this.full === full && image === full.loading) this.clearFullscreenImage(full);
        };
        image.src = src;
      }
    }
    full.photo.disabled = !full.image || Boolean(this.savingPhoto);
  }

  clearFullscreenImage(full) {
    full.image?.remove();
    full.image = null;
    full.loading = null;
    full.signal.hidden = false;
    full.photo.disabled = true;
  }

  fullscreenFeedback(text) {
    const full = this.full;
    if (!full) return;
    clearTimeout(full.feedbackTimer);
    full.feedback.textContent = text;
    full.feedback.hidden = false;
    full.feedbackTimer = setTimeout(() => { full.feedback.hidden = true; }, 2400);
  }

  async captureFullscreen() {
    const full = this.full;
    if (!full?.image || !this.liveSource() || this.fullscreenBlocked() || this.savingPhoto) return;
    const panel = this.querySelector('mcv-dataset-capture-panel');
    if (panel?.pending) { this.fullscreenFeedback('正在拍照，请稍候'); return; }
    const groupId = this.data.state.dataset?.group?.group_id;
    const role = groupId && selectedRole(this);
    this.savingPhoto = full.photo.disabled = true;
    let saved = false;
    try {
      saved = role ? await this.data.send('dataset.capture', {group_id:groupId, role})
        : await this.data.send('camera.capture', {});
    } catch { /* A failed dataset capture must not silently become a plain photo. */ }
    finally {
      this.savingPhoto = false;
      if (this.full === full) this.fullscreenFeedback(!saved ? '保存失败'
        : role ? '已保存 · 照片和 JSON' : '已保存 · 仅照片');
      if (this.full) this.renderFullscreen();
    }
  }

  renderDataset() {
    const {state, online, send} = this.data;
    const active = Boolean(state?.dataset?.group);
    const toggle = this.querySelector('[data-dataset-toggle]');
    const panel = this.querySelector('mcv-dataset-capture-panel');
    const shown = Boolean(state?.dataset && (panel.querySelector('[data-picker-open]') || (this.datasetPanelOpen ?? active)));
    panel.hidden = !shown;
    toggle.hidden = !state?.dataset;
    toggle.setAttribute('aria-expanded', String(shown));
    const label = this.data.id === 'capture' ? (shown ? '收起选片' : active ? '当前采集组' : '开组与选片')
      : active ? '数据采集 · 已开组' : '数据采集';
    if (toggle.textContent !== label) toggle.textContent = label;
    if (shown) {
      const valid = state.mode !== 'real' || (this.liveSource() && state.frame !== this.badFrame);
      panel.data = {state, online, send, preview: online && valid && !this.fullscreenBlocked() ? cameraPreview(state) : null};
      const role = selectedRole(this);
      if (role && panel.roleSelect.value !== role) {
        panel.roleSelect.value = role;
        panel.render();
      }
    }
  }

  bindLightControls() {
    this.bindLightRange(this.querySelector('.live-light input'));
    this.querySelector('.light-switch').addEventListener('click', () => {
      const light = this.data.state?.light;
      const proposed = this.lightQueue?.value;
      const on = proposed == null ? light?.enabled === true : proposed > 0;
      this.requestLight(on ? 0 : light?.restore_percent ?? 50);
    });
  }

  bindLightRange(range) {
    range.addEventListener('pointerdown', () => { this.draggingLight = true; });
    for (const event of ['pointerup', 'pointercancel', 'lostpointercapture', 'blur']) {
      range.addEventListener(event, () => { this.draggingLight = false; });
    }
    range.addEventListener('input', () => {
      this.lastRangeInput = Number(range.value);
      this.requestLight(this.lastRangeInput);
    });
    range.addEventListener('change', () => {
      const value = Number(range.value);
      // A native range commits the last input again on release.
      if (value !== this.lastRangeInput) this.requestLight(value);
      this.lastRangeInput = undefined;
      this.draggingLight = false;
      this.renderLight();
    });
  }

  updateLightSession(state) {
    const shell = this.closest('mcv-shell');
    // A newly mounted preview renders once before it receives the bridge
    // snapshot. It must not replace the shell's active queue with an empty one.
    if (!shell || !state.session || (this.lightQueue && state.session === this.lightSession)) return;
    this.lightSession = state.session;
    this.lightError = false;
    this.draggingLight = false;
    this.lastRangeInput = undefined;
    this.lightQueue = shellLighting(shell, state.session);
  }

  requestLight(percent) {
    const light = this.data.state?.light;
    if (!this.data.online || !light?.available || !this.lightQueue) return;
    if (this.lightQueue.value === null && light.percent === percent && light.enabled === (percent > 0)) return;
    this.lightError = false;
    this.lightQueue.offer(percent);
  }

  probeLight(state, online) {
    const {send} = this.data;
    if (!this.isConnected || !online || !send || state.mode !== 'real' || !state.session ||
        state.busy || state.stopped || state.confirmation || !state.light || state.light.available ||
        this.probedSession === state.session) return;
    this.probedSession = state.session;
    this.probingSession = state.session;
    this.renderLight();
    // The probe only opens/handshakes with the board; it never sends a level.
    const finish = () => {
      if (!this.isConnected || this.probingSession !== state.session) return;
      this.probingSession = undefined;
      this.renderLight();
    };
    void Promise.resolve().then(() => {
      if (this.isConnected && this.data.state?.session === state.session) return send('light.probe', {});
    }).then(finish, finish);
  }

  renderLight() {
    const {state, online} = this.data;
    const light = state?.light;
    const locked = !!(state?.stopped || state?.busy || state?.confirmation);
    const available = online && !locked && light?.available === true;
    if (!available) {
      this.lightQueue?.clearPending();
      this.draggingLight = false;
    }
    const card = this.querySelector('.live-light');
    const power = card.querySelector('.light-switch'), range = card.querySelector('input');
    const proposed = this.lightQueue?.value;
    const pending = proposed != null;
    const percent = pending ? proposed : (light?.percent ?? 50);
    const enabled = pending ? proposed > 0 : light?.enabled === true;
    card.setAttribute('aria-disabled', String(!available));
    card.dataset.lightError = String(Boolean(this.lightError));
    range.disabled = !available;
    if (power) {
      power.disabled = !available;
      power.setAttribute('aria-checked', String(enabled));
      power.textContent = enabled ? '关闭' : '开启';
    }
    if (!this.draggingLight || !available) range.value = String(percent);
    card.querySelector('.light-percent').textContent = available ? percent + '%' : '—';
    if (this.full) {
      const controllable = available && state.mode === 'real';
      this.full.range.disabled = !controllable;
      if (!this.draggingLight || !controllable) this.full.range.value = String(percent);
      this.full.range.style.setProperty('--light-fill', this.full.range.value + '%');
      this.full.percent.textContent = controllable ? percent + '%' : '—';
    }
    const status = card.querySelector('.light-status');
    const text = this.lightError ? (available ? '亮度发送失败，请重试' : '灯光不可用 · 亮度发送失败')
      : !online ? '灯光不可用 · 桥未连接'
      : locked ? '调光已锁定'
      : !available ? (this.probingSession === state?.session && !!state?.session ? '正在检查灯光连接' : '灯光不可用')
      : pending ? '正在发送亮度'
      : light.enabled === null || (light.enabled === false && percent > 0) ? '预设亮度 · 尚未发送'
      : enabled ? '已发送亮度' : '已发送关闭';
    if (status.textContent !== text) status.textContent = text;
    if (this.hasAttribute('compact')) {
      status.hidden = available && !this.lightError;
      range.title = text;
    }
  }
}

customElements.define('mcv-live-view', LiveView);
