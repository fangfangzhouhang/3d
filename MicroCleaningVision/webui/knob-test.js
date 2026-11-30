import { button, mount } from './components.js';
import { TOUCH_KNOB_CONFIG } from './touch-knob.js';
import { KnobControls } from './knob-controls.js';

class KnobTestPage extends KnobControls {
  constructor(root) {
    super(root);
    this.modal = document.querySelector('#modal');
    this.toast = document.querySelector('#toast');
    this._renderLayout();
    this.bindKnob();
    this._bindEvents();
    this._startConnection();
    this.clockTimer = setInterval(() => this._updateDeadlines(), 250);
  }

  _renderLayout() {
    this.root.innerHTML = `
      <header class="knob-test-topbar">
        <h1>虚拟旋钮独立测试页 · V1</h1>
        <span class="tag" data-mode-tag>连接中...</span>
        <span class="tag" data-conn-tag>离线</span>
        <span class="tag" data-invert-tag>invert=${TOUCH_KNOB_CONFIG.invert}</span>
        ${button('停止 / 急停', 'stop', {}, 'danger knob-test-stop')}
      </header>

      <div class="knob-test-grid">
        <section class="stack">
          <div class="card stack">
            <h2>轴选择（单轴 · 切轴立即清队列）</h2>
            <div class="knob-test-axes" data-axes role="group" aria-label="轴选择"></div>

            <h2>步长档位</h2>
            <div class="knob-test-gears" data-gears role="group" aria-label="步长档位"></div>

            <h2>桥控制（走现有意图通道）</h2>
            <div class="row" data-bridge-actions></div>
          </div>

          <div class="card stack">
            <h2>位置与桥状态（账本实时回读）</h2>
            <div class="knob-test-readings" data-readings></div>
            <p class="muted">计数零点（人工）· 行程按计数判定，非物理限位</p>
            <div class="knob-test-status-grid" data-status-grid></div>
          </div>
        </section>

        <section class="stack">
          <mcv-touch-knob></mcv-touch-knob>

          <div class="card stack">
            <h2>点动意图与桥回执记录</h2>
            <div class="knob-test-log-list" data-intent-log></div>
          </div>
        </section>
      </div>
    `;
  }

  _bindEvents() {
    this.root.addEventListener('click', async event => {
      const btn = event.target.closest('[data-action]');
      if (!btn || btn.disabled) return;
      const action = btn.dataset.action;
      const args = JSON.parse(btn.dataset.args || '{}');
      await this._handleAction(action, args);
    });

    this.modal.addEventListener('click', async event => {
      const btn = event.target.closest('[data-action]');
      if (!btn || btn.disabled) return;
      const action = btn.dataset.action;
      const args = JSON.parse(btn.dataset.args || '{}');
      await this._handleAction(action, args);
    });

    document.addEventListener('keydown', event => {
      if (event.key === 'Escape' && this.confirmId) {
        this._handleAction('confirm', { id: this.confirmId, answer: false });
      }
    });

  }

  _startConnection() {
    this.load();
    this.events = new EventSource('/api/events');
    this.events.addEventListener('state', event => {
      try {
        this._accept(JSON.parse(event.data));
      } catch {
        this._notify('桥状态解析失败');
      }
    });
    this.events.onopen = () => {
      this.online = true;
      this._syncKnobState();
      this._renderControls();
    };
    this.events.onerror = () => {
      this.online = false;
      this._syncKnobState();
      this._renderControls();
    };
  }

  async load() {
    try {
      const response = await fetch('/api/state');
      if (!response.ok) throw new Error('state fetch failed');
      this._accept(await response.json());
    } catch {
      this.online = false;
      this._syncKnobState();
      this._renderControls();
    }
  }

  _accept(nextState) {
    if (super._accept(nextState)) this._renderConfirmation();
  }

  _renderConfirmation() {
    const pending = this.state?.confirmation;
    if (pending?.id === this.confirmId) return;
    this.confirmId = pending?.id || null;
    if (pending) {
      this.modal.innerHTML = '<div class="overlay"><mcv-confirm></mcv-confirm></div>';
      this.modal.querySelector('mcv-confirm').data = pending;
      this.modal.querySelector('button')?.focus();
    } else {
      this.modal.replaceChildren();
    }
  }

  _updateDeadlines() {
    this.modal.querySelectorAll('[data-deadline]').forEach(node => {
      const remaining = Math.max(0, Math.ceil(Number(node.dataset.deadline) - Date.now() / 1000));
      node.textContent = String(remaining);
      if (!remaining) {
        node.closest('mcv-confirm')?.querySelectorAll('button').forEach(b => { b.disabled = true; });
      }
    });
  }

  _notify(message) {
    clearTimeout(this.toastTimer);
    this.toast.replaceChildren();
    mount(this.toast, 'mcv-toast', { message });
    this.toastTimer = setTimeout(() => this.toast.replaceChildren(), 4000);
  }
}

window.knobTestApp = new KnobTestPage(document.querySelector('#knob-test-app'));
