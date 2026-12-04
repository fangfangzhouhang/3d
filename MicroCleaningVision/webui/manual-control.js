import { button, escape as e } from './components.js';
import { gearsForAxis } from './touch-knob.js';
import { KnobControls } from './knob-controls.js';
import { updateCameraView } from './camera-view.js';

const directions = [
  { label: '↑ Y− 后', axis: 'Y', sign: -1, placement: 'up' },
  { label: '← X− 左', axis: 'X', sign: -1, placement: 'left' },
  { label: '→ X+ 右', axis: 'X', sign: 1, placement: 'right' },
  { label: '↓ Y+ 前', axis: 'Y', sign: 1, placement: 'down' },
  { label: 'Z+ 上', axis: 'Z', sign: 1 },
  { label: 'Z− 下', axis: 'Z', sign: -1 },
];

function limitIndicator(key, label, tripped) {
  const dot = tripped === true ? 'near' : tripped === false ? 'ok' : '';
  const state = tripped === true ? 'triggered' : tripped === false ? 'clear' : 'unknown';
  const status = tripped === true ? '已触发' : tripped === false ? '未触发' : '未知';
  return '<div class="jog-console-z-limit' + (tripped === true ? ' triggered' : '') +
    '" data-limit-axis="' + key + '" data-limit-state="' + state + '"><mcv-dot state="' + dot +
    '" label="' + e(label + ' · ' + status) + '"></mcv-dot><span>' + e(label) +
    '</span><small>' + e(status) + '</small></div>';
}

export class ManualControlPage extends KnobControls {
  constructor(root, bridge) {
    super(root, { ...bridge, embedded: true });
    this.abort = new AbortController();
    this.renderedSections = new Map();
    this._renderLayout();
    this.bindKnob();
    this.root.addEventListener('click', event => this._click(event), { signal: this.abort.signal });
  }

  _renderLayout() {
    this.root.innerHTML = `
      <section class="page jog-console manual-control">
        <div class="page-head manual-control-heading">
          ${button('← 返回流程', 'tool.back', {}, 'text-button')}
          <h1>手动控制</h1>
        </div>
        <div class="manual-control-grid">
          <section class="manual-preview" aria-label="相机画面" data-manual-camera></section>
          <div class="manual-rotary stack">
            <section class="card stack" aria-label="旋钮控制">
              <div class="knob-test-axes" data-axes role="group" aria-label="轴选择"></div>
              <div class="knob-test-gears" data-gears role="group" aria-label="步长档位"></div>
              <div class="row manual-bridge-actions" data-bridge-actions></div>
            </section>
            <mcv-touch-knob></mcv-touch-knob>
            <section class="card stack" aria-label="计数位置">
              <div class="knob-test-readings jog-console-readings" data-readings></div>
              <p class="muted">计数零点（人工）· 非物理限位</p>
              <p class="muted">人工归零前，确认 Z 已在最低点。</p>
              <section aria-label="Z 轴点动" data-z-limit-indicators></section>
              <div class="knob-test-status-grid" data-status-grid></div>
            </section>
          </div>
        </div>
        <div class="manual-lower-controls">
          <details class="card manual-directions" data-direction-fold>
            <summary>方向按钮点动</summary>
            <div class="manual-direction-grid">
              <div class="jog-console-pad" data-xy-directions role="group" aria-label="XY 点动方向"></div>
              <div class="jog-console-z-directions" data-z-directions role="group" aria-label="Z 轴点动方向"></div>
            </div>
          </details>
          <div data-mock-slide></div>
        </div>
        <p class="muted jog-console-reason" role="status" data-manual-reason></p>
        <details class="card manual-receipts" data-receipt-fold>
          <summary>点动回执</summary>
          <div class="knob-test-log-list" data-intent-log></div>
        </details>
      </section>
    `;
  }

  updateState(state, online) {
    if (state) this._accept(state, online);
    else this._syncKnobState();
    updateCameraView(this.root.querySelector('[data-manual-camera]'), state || {}, { online });
  }

  dispose() {
    this.abort.abort();
    super.dispose();
  }

  _click(event) {
    const target = event.target.closest('button[data-action]');
    if (!target || target.disabled) return;
    const { action, args } = target.dataset;
    if (action === 'jog.direction') {
      event.stopPropagation();
      this._sendDirection(JSON.parse(args));
    } else if (['axis', 'gear', 'zero', 'arm', 'disarm', 'reset'].includes(action)) {
      event.stopPropagation();
      this._handleAction(action, JSON.parse(args || '{}'));
    }
  }

  _directionReason({ axis, sign }) {
    const reason = this.jogBlockedReason(axis);
    if (reason || axis !== 'Z') return reason;
    const z = this.state.position.z_steps;
    const upper = this.state.max_steps ?? 20000;
    if (sign < 0 && z <= 0) return 'Z 已到下界';
    if (sign > 0 && z >= upper) return 'Z 已到上界';
    return '';
  }

  _sendDirection({ axis, sign }) {
    const direction = directions.find(item => item.axis === axis && item.sign === sign);
    if (!direction || this._directionReason(direction)) return;
    const steps = gearsForAxis(axis, this._stepsPerMmXY)[this.gearIndexByAxis[axis]].value;
    const args = axis === 'Z' ? { direction: sign > 0 ? 'UP' : 'DOWN', steps }
      : { dx: axis === 'X' ? sign : 0, dy: axis === 'Y' ? sign : 0, steps };
    const row = this._recordLog(axis + (sign > 0 ? '+' : '−') + ' · ' + steps + ' 步', '方向');
    this.submitJog(args, {
      jogRow: row,
      onFailure: () => this.cancelPending({ pause: true }),
    });
  }

  _renderDirection(direction) {
    const { label, axis, sign, placement } = direction;
    const reason = this._directionReason(direction);
    return button(label, 'jog.direction', { axis, sign },
      'jog-console-direction' + (placement ? ' jog-console-' + placement : ''), Boolean(reason), reason);
  }

  _updateSection(selector, html) {
    if (this.renderedSections.get(selector) === html) return;
    this.root.querySelector(selector).innerHTML = html;
    this.renderedSections.set(selector, html);
  }

  _renderControls() {
    super._renderControls();
    const s = this.state || {};
    this._updateSection('[data-xy-directions]', directions.filter(d => d.axis !== 'Z').map(d => this._renderDirection(d)).join(''));
    this._updateSection('[data-z-directions]', directions.filter(d => d.axis === 'Z').map(d => this._renderDirection(d)).join(''));
    const limits = [['up', '上限位'], ['down', '下限位']].filter(([key]) => Object.hasOwn(s.z_limits || {}, key));
    this._updateSection('[data-z-limit-indicators]', limits.length
      ? '<div class="jog-console-z-limits" role="group" aria-label="Z 轴限位状态">' +
        limits.map(([key, label]) => limitIndicator(key, label, s.z_limits[key])).join('') + '</div>'
      : '');
    this._updateSection('[data-mock-slide]', s.mode === 'mock'
      ? button('无目标滑动微调 →', 'slide.open', { id: null }, '', !this.online || s.busy || s.stopped || this.sending)
      : '');
    const reason = this.jogBlockedReason(this.axis);
    const boundary = this.knob.data.zBoundary;
    const zReason = boundary === 'lower' ? 'Z 已到下界' : boundary === 'upper' ? 'Z 已到上界' : '';
    const label = reason || zReason;
    const status = this.root.querySelector('[data-manual-reason]');
    if (status.textContent !== label) status.textContent = label;
  }
}
