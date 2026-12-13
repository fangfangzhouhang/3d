import {button, View} from './components.js';
import {cameraPreview, updateCameraView} from './camera-view.js';
import {captureStatus, makeLightQueue} from './light-controls.js';
import './dataset-capture-panel.js';

class LiveView extends View {
  setOffline() {
    this.data = {...this.data, online: false};
  }

  disconnectedCallback() {
    this.closeFullscreen();
    this.lightQueue?.dispose();
    this.lightSession = undefined;
    this.probedSession = undefined;
    this.probingSession = undefined;
  }

  render() {
    const {state = {}, online = false} = this.data;
    if (!this.querySelector('.live-frame')) {
      this.innerHTML = `<section class="page live-view">
        <div class="page-head">
          ${button('← 返回流程', 'tool.back', {}, 'text-button')}
          <h1>实时画面</h1>
          <button type="button" class="btn live-dataset-toggle" data-dataset-toggle
            aria-controls="live-dataset-panel" aria-expanded="false">数据采集</button>
          <button type="button" class="btn" data-live-fullscreen lang="en" aria-haspopup="dialog">FULLSCREEN</button>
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
            ${button('拍照存证', 'camera.capture')}
            ${button('去手动控制', 'tool.nav', {id: 'jog'})}
            ${button('开始扫描', 'flow.nav', {id: 'work', step: 1}, 'primary')}
          </div>
        </div>
        <mcv-dataset-capture-panel id="live-dataset-panel" hidden></mcv-dataset-capture-panel>
      </section>`;
      this.bindLightControls();
      this.querySelector('[data-live-fullscreen]').addEventListener('click', () => this.openFullscreen());
      this.querySelector('[data-dataset-toggle]').addEventListener('click', () => {
        const panel = this.querySelector('mcv-dataset-capture-panel');
        this.datasetPanelOpen = panel.hidden;
        this.renderDataset();
        if (!panel.hidden) panel.scrollIntoView({block: 'nearest', inline: 'nearest'});
      });
    }
    updateCameraView(this.querySelector('.live-frame'), state, {online});
    const photo = this.querySelector('[data-action="camera.capture"]');
    const fallback = cameraPreview(state)?.source === 'fallback';
    photo.title = !online ? '桥未连接' : fallback ? '替代画面不能存证，请重连相机' : !cameraPreview(state) ? '暂无实时帧' : '';
    const restart = this.querySelector('[data-action="camera.restart"]');
    if (fallback && state.phase === 'live') {
      if (!restart) photo.insertAdjacentHTML('beforebegin',button('重新连接相机','camera.restart'));
      this.querySelector('[data-action="camera.restart"]').disabled = !online || state.busy || state.stopped;
    } else restart?.remove();
    const disabled = Boolean(photo.title);
    const pending = photo.getAttribute('aria-busy') === 'true';
    if (pending) photo.dataset.d6WasDisabled = String(disabled);
    photo.disabled = disabled || pending;
    const note = this.querySelector('.capture-status'), text = fallback ? photo.title : captureStatus(state.capture);
    if (note.textContent !== text) note.textContent = text;
    this.renderDataset();
    this.updateLightSession(state);
    this.renderFullscreen();
    this.renderLight();
    this.probeLight(state, online);
  }

  fullscreenBlocked() {
    const {state = {}} = this.data;
    return Boolean(state.busy || state.confirmation || state.stopped || state.pump ||
      state.adjustment?.active || ['stopped', 'scanning', 'cleaning', 'rechecking'].includes(state.phase));
  }

  openFullscreen() {
    if (this.full || this.fullscreenBlocked() || this.closest('mcv-shell')?.querySelector('#modal .overlay')) return;
    const dialog = document.createElement('dialog');
    dialog.setAttribute('data-live-dialog', '');
    dialog.lang = 'en';
    dialog.setAttribute('aria-label', 'Fullscreen live view');
    dialog.innerHTML = `
      <p data-live-signal role="status">NO SIGNAL</p>
      <button type="button" data-live-exit autofocus>EXIT</button>
      <div data-live-bar>
        <label for="live-full-brightness">BRIGHTNESS</label>
        <input type="range" id="live-full-brightness" data-live-brightness min="0" max="100" step="1" disabled>
        <span data-live-percent>—</span>
        <button type="button" data-live-capture disabled>CAPTURE</button>
      </div>
      <p data-live-feedback role="status" hidden></p>`;
    const find = name => dialog.querySelector('[data-live-' + name + ']');
    this.full = {dialog, session:this.data.state?.session, signal:find('signal'), range:find('brightness'),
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
    if (this.isConnected) this.renderLight();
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
    this.querySelector('[data-live-fullscreen]').disabled = blocked;
    const full = this.full;
    if (!full) return;
    if (blocked || full.session !== this.data.state?.session) {
      this.lightQueue?.clearPending();
      this.closeFullscreen();
      return;
    }
    const src = this.liveSource();
    if (full.src !== src) {
      full.src = src;
      // Never reuse the normal page's image: it can contain a labelled fallback.
      // Only the latest request may publish pixels, even after a rapid reconnect.
      const image = full.loading = src ? new Image() : null;
      if (!image) this.clearFullscreenImage(full);
      else {
        image.alt = 'Live camera feed';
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
    if (panel.pending) { this.fullscreenFeedback('Capture in progress. Please wait.'); return; }
    const groupId = this.data.state.dataset?.group?.group_id;
    const role = groupId && panel.groupId === groupId && panel.roleSelect?.value;
    this.savingPhoto = full.photo.disabled = true;
    let saved = false;
    try {
      saved = role ? await this.data.send('dataset.capture', {group_id:groupId, role})
        : await this.data.send('camera.capture', {});
    } catch { /* A failed dataset capture must not silently become a plain photo. */ }
    finally {
      this.savingPhoto = false;
      if (this.full === full) this.fullscreenFeedback(!saved ? 'Save failed'
        : role ? 'Saved · Photo + JSON' : 'Saved · Photo only');
      if (this.full) this.renderFullscreen();
    }
  }

  renderDataset() {
    const {state, online, send} = this.data;
    const active = Boolean(state?.dataset?.group);
    const toggle = this.querySelector('[data-dataset-toggle]');
    const panel = this.querySelector('mcv-dataset-capture-panel');
    const shown = Boolean(state?.dataset && (this.datasetPanelOpen ?? active));
    panel.hidden = !shown;
    toggle.hidden = !state?.dataset;
    toggle.setAttribute('aria-expanded', String(shown));
    const label = active ? '数据采集 · 已开组' : '数据采集';
    if (toggle.textContent !== label) toggle.textContent = label;
    if (shown) panel.data = {state, online, send, preview: cameraPreview(state)};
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
    if (state.session === this.lightSession) return;
    this.lightQueue?.dispose();
    this.lightSession = state.session;
    this.lightError = false;
    this.draggingLight = false;
    this.lastRangeInput = undefined;
    this.lightQueue = makeLightQueue(percent => {
      if (!this.isConnected || !this.data.online || !this.data.state?.light?.available) return false;
      return this.data.send?.('light.set', {percent});
    }, accepted => {
      if (accepted !== undefined) this.lightError = !accepted;
      if (accepted === false) this.fullscreenFeedback('Brightness update failed');
      this.renderLight();
    });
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
        !state.light || state.light.available || this.probedSession === state.session) return;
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
    const available = online && light?.available === true;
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
    power.disabled = range.disabled = !available;
    power.setAttribute('aria-checked', String(enabled));
    power.textContent = enabled ? '关闭' : '开启';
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
      : !available ? (this.probingSession === state?.session && !!state?.session ? '正在检查灯光连接' : '灯光不可用')
      : pending ? '正在发送亮度'
      : light.enabled === null || (light.enabled === false && percent > 0) ? '预设亮度 · 尚未发送'
      : enabled ? '已发送亮度' : '已发送关闭';
    if (status.textContent !== text) status.textContent = text;
  }
}

customElements.define('mcv-live-view', LiveView);
