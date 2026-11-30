import {button, View} from './components.js';
import {cameraPreview, updateCameraView} from './camera-view.js';

class LiveView extends View {
  setOffline() {
    this.data = {...this.data, online: false};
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
        <div class="row live-actions">
          ${button('拍照存证', 'camera.capture')}
          ${button('去手动控制', 'tool.nav', {id: 'jog'})}
          ${button('开始扫描', 'flow.nav', {id: 'work', step: 1}, 'primary')}
        </div>
      </section>`;
    }
    updateCameraView(this.querySelector('.live-frame'), state, {online});
    const photo = this.querySelector('[data-action="camera.capture"]');
    photo.title = !online ? '桥未连接' : !cameraPreview(state) ? '暂无实时帧' : '';
    const disabled = Boolean(photo.title);
    const pending = photo.getAttribute('aria-busy') === 'true';
    if (pending) photo.dataset.d6WasDisabled = String(disabled);
    photo.disabled = disabled || pending;
  }
}

customElements.define('mcv-live-view', LiveView);
