import {button, View} from './components.js';
import {cameraPreview, updateCameraView} from './camera-view.js';
import {captureStatus, makeLightQueue} from './light-controls.js';

class LiveView extends View {
  setOffline() {
    this.data = {...this.data, online: false};
  }

  disconnectedCallback() {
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
      </section>`;
      this.bindLightControls();
    }
    updateCameraView(this.querySelector('.live-frame'), state, {online});
    const photo = this.querySelector('[data-action="camera.capture"]');
    photo.title = !online ? '桥未连接' : !cameraPreview(state) ? '暂无实时帧' : '';
    const disabled = Boolean(photo.title);
    const pending = photo.getAttribute('aria-busy') === 'true';
    if (pending) photo.dataset.d6WasDisabled = String(disabled);
    photo.disabled = disabled || pending;
    const note = this.querySelector('.capture-status'), text = captureStatus(state.capture);
    if (note.textContent !== text) note.textContent = text;
    this.updateLightSession(state);
    this.renderLight();
    this.probeLight(state, online);
  }

  bindLightControls() {
    const range = this.querySelector('.live-light input');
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
    this.querySelector('.light-switch').addEventListener('click', () => {
      const light = this.data.state?.light;
      const proposed = this.lightQueue?.value;
      const on = proposed == null ? light?.enabled === true : proposed > 0;
      this.requestLight(on ? 0 : light?.restore_percent ?? 50);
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
