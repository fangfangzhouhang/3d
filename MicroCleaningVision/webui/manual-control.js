import { button, escape as e, motorPower } from './components.js';
import { KnobControls } from './knob-controls.js';
import { DEFAULT_XY_STEPS_PER_MM, Z_STEPS_PER_MM, validStepsPerMm } from './xy-scale.js';
import './live-view.js';

// The existing jog intent, confirmation, cancellation and receipt handling are shared
// with the standalone knob tester. This page has no dial, buffered moves or repeats.
const presets = [1, 10, 100, 1000, 6400];
const directions = [
  ['Y', 1, 'up'], ['X', -1, 'left'], ['X', 1, 'right'], ['Y', -1, 'down'],
  ['Z', 1, 'raise'], ['Z', -1, 'lower'],
];

// Distances are pulse equivalents, never a measurement of stage travel.
// Older snapshots may omit a scale. An explicit invalid reading must stay unknown.
function axisScale(state, axis) {
  if (axis !== 'Z' && state.xy_scale_warning) return null;
  const value = axis === 'Z' ? state.z_steps_per_mm
    : axis === 'Y' && state.y_steps_per_mm !== undefined ? state.y_steps_per_mm : state.steps_per_mm;
  if (value === undefined) return axis === 'Z' ? Z_STEPS_PER_MM : DEFAULT_XY_STEPS_PER_MM;
  return validStepsPerMm(value, null);
}

function distance(steps, scale) {
  if (!scale) return '—';
  const mm = steps / scale;
  const value = mm < 1 ? mm * 1000 : mm;
  if (!Number.isFinite(value) || value <= 0) return '—';
  return '≈ ' + Number(value.toPrecision(6)) + (mm < 1 ? ' μm' : ' mm');
}

function sensor(s, key, online) {
  const fitted = s.z_limit_fitted?.[key] ?? Object.hasOwn(s.z_limits || {}, key);
  if (!fitted) return { value: 'unfitted', text: '未装' };
  const reading = online ? s.z_limits?.[key] : null;
  return reading === true ? { value: 'triggered', text: '已触发' }
    : reading === false ? { value: 'clear', text: '未触发' }
    : { value: 'unknown', text: '未知' };
}

function sensorText(key, label, sensor, suffix = '') {
  const fitted = sensor.value !== 'unfitted';
  return '<span class="' + (fitted ? 'jog-console-z-limit ' + sensor.value : 'manual-unfitted') + '"' +
    (fitted ? ' data-limit-axis="' + key + '" data-limit-state="' + sensor.value + '"' : '') + '>' +
    label + '：' + sensor.text + e(suffix) + '</span>';
}

function zGuard(s, online, steps) {
  const upper = sensor(s, 'up', online), lower = sensor(s, 'down', online);
  const soft = s.z_soft_limit;
  const needsSoft = s.mode === 'real' && lower.value === 'unfitted';
  const known = online && s.position?.known && Number.isInteger(s.position.z_steps);
  const remaining = known && Number.isInteger(soft?.remaining_steps) ? soft.remaining_steps : null;
  const cap = soft?.max_down_steps;
  let reason = '';
  if (needsSoft) {
    if (soft?.enabled !== true) reason = soft?.reason || '软件限位未启用';
    else if (upper.value !== 'clear') reason = '请检查上限位';
    else if (!known || remaining === null) reason = '位置未知，请人工归零';
    else if (soft.ready !== true) reason = soft.reason || '软件限位尚未就绪';
    else if (!Number.isInteger(cap) || cap <= 0) reason = '单次上限未配置';
    else if (steps > cap) reason = '单次最多 ' + cap + ' 步';
    else if (steps > remaining) reason = '步长超出余量';
  }
  const active = soft?.ready === true && known && upper.value === 'clear' && remaining > 0
    && Number.isInteger(cap) && cap > 0 && !motorPower(s, online).blocked;
  const suffix = !needsSoft ? '' : soft?.enabled !== true ? '（软件限位未启用）'
    : active ? '（软件限位保护中）' : '（软件限位待机）';
  const margin = remaining === null ? '下行余量未知' : '下行余量 ' + remaining + ' 步';
  // The two switch readings below the pad already name the failed sensor.
  // Keep the independent budget or shorter remedy above the controls.
  const summary = !needsSoft ? '' : !reason ? margin
    : upper.value !== 'clear' ? margin
    : soft?.enabled === false && reason.includes('未启用') ? margin
    : reason === '步长超出余量' ? margin + ' · 请减小步长'
    : /余量\s*(?:\d+|未知)/.test(reason) ? reason : margin + ' · ' + reason;
  return {upper, lower, reason, suffix, detail:summary};
}

export class ManualControlPage extends KnobControls {
  constructor(root, bridge) {
    super(root, { ...bridge, embedded: true });
    this.abort = new AbortController();
    this.steps = 100;
    this._renderLayout();
    this.root.addEventListener('click', event => this._click(event), { signal: this.abort.signal });
    this.root.addEventListener('keydown', event => {
      if (event.key === 'Escape' && this.menu.open) {
        event.stopPropagation();
        this.menu.open = false;
        this.menu.querySelector('summary').focus();
      }
    }, {signal: this.abort.signal});
  }

  _renderLayout() {
    this.root.innerHTML = `
      <section class="page jog-console manual-control">
        <header class="manual-control-heading">
          <div><h1>手动控制</h1><span data-bridge-mode></span></div>
          <strong data-arm-status role="status"></strong>
          <div data-readings aria-label="三轴位置（步）"></div>
          <span class="manual-sensors" data-motor-power role="status"></span>
          ${button('停止', 'stop', {}, 'danger global-stop')}
          ${button('退出', 'tool.back', {}, 'manual-exit')}
        </header>
        <div class="manual-control-grid">
          <section class="manual-preview" aria-label="相机画面"><mcv-live-view compact></mcv-live-view></section>
          <section class="manual-axes" aria-label="三轴控制">
            <div class="manual-axis-heading">
              <span role="status" data-manual-reason></span>
              <details class="manual-menu">
                <summary>更多</summary>
                <div class="manual-popover">
                  <p>人工归零前，确认 Z 已在最低点。计数零点不代表物理限位。</p>
                  <div data-bridge-actions></div>
                  <details data-receipt-fold><summary>点动回执</summary><div data-intent-log></div></details>
                </div>
              </details>
            </div>
            <div class="manual-direction-grid">
              <div class="jog-console-pad" data-xy-directions role="group" aria-label="XY 点动方向">
                <span aria-hidden="true">XY</span>
              </div>
              <div class="manual-z-pad" data-z-directions role="group" aria-label="Z 轴点动方向">
                <span aria-hidden="true">Z</span>
              </div>
            </div>
            <div class="manual-limits">
              <div class="jog-console-z-limits" data-z-limit-indicators role="group" aria-label="Z 轴限位状态"></div>
            </div>
          </section>
        </div>
        <footer class="manual-foot">
          <div class="manual-distances" aria-live="polite" aria-atomic="true">
            <span>单次预估 <b data-distance-xy></b><b data-distance-z></b></span>
            <span data-distance-receipt></span>
          </div>
          <div class="manual-presets"><div data-gears role="group" aria-label="步长档位"></div></div>
          ${button('自动对焦', 'open-prefocus', {}, 'manual-focus')}
          <div data-arm-action></div>
        </footer>
      </section>`;
    this.menu = this.root.querySelector('.manual-menu');
    this.root.querySelector('[data-gears]').innerHTML = presets.map(steps =>
      button(steps + ' 步', 'gear', {steps})).join('');
    this.directions = directions.map(([axis, sign, placement]) => {
      const host = this.root.querySelector(axis === 'Z' ? '[data-z-directions]' : '[data-xy-directions]');
      host.insertAdjacentHTML('beforeend', button(axis + (sign > 0 ? '+' : '−'), 'jog.direction',
        { axis, sign }, 'jog-console-direction jog-console-' + placement, true));
      return {node: host.lastElementChild, axis, sign};
    });
  }

  updateState(state, online) {
    const newlyStopped = state?.stopped && !this.state?.stopped;
    if (state && !this._accept(state, online)) return;
    if (!state) this._renderControls();
    const viewer = this.root.querySelector('mcv-live-view');
    const shell = this.root.closest('mcv-shell');
    viewer.data = {state: state || {}, online, send: (intent, args) => shell.send(intent, args)};
    if (state?.confirmation || newlyStopped || !online) this.menu.open = false;
  }

  dispose() {
    this.abort.abort();
    super.dispose();
  }

  cancelPending({ pause = false } = {}) {
    this.cancelVersion += 1;
    this.declinedInFlight = true;
    this.jogSendPaused = pause;
    this._syncKnobState();
  }

  _syncKnobState() {
    if (!this.disposed) this._renderControls();
  }

  _click(event) {
    const target = event.target.closest('button[data-action]');
    if (this.menu.open && !this.menu.contains(event.target)) {
      this.menu.open = false;
      if (target?.dataset.action === 'jog.direction') {
        event.stopPropagation();
        return;
      }
    }
    if (!target || target.disabled) return;
    const { action, args } = target.dataset;
    if (action === 'jog.direction') {
      event.stopPropagation();
      this._sendDirection(JSON.parse(args));
    } else if (action === 'gear') {
      event.stopPropagation();
      const {steps} = JSON.parse(args);
      if (presets.includes(steps)) this.steps = steps;
      this._renderControls();
    } else if (['zero', 'arm', 'disarm', 'reset'].includes(action)) {
      event.stopPropagation();
      this.menu.open = false;
      this._handleAction(action, JSON.parse(args || '{}'));
    } else if (action === 'slide.open') {
      this.menu.open = false;
    }
  }

  _directionReason({ axis, sign }, guard) {
    const reason = this.jogBlockedReason(axis);
    if (reason) return reason;
    if (axis !== 'Z') return '';
    const z = this.state.position.z_steps;
    if (guard.upper.value === 'triggered') return 'Z 上限位已触发';
    if (guard.upper.value === 'unknown') return 'Z 上限位状态未知';
    if (sign < 0) {
      if (guard.lower.value === 'triggered') return 'Z 下限位已触发';
      if (guard.lower.value === 'unknown') return 'Z 下限位状态未知';
      if (guard.reason) return guard.reason;
      if (z <= 0) return 'Z 已到下界';
    }
    if (sign > 0 && z >= (this.state.max_steps ?? 20000)) return 'Z 已到上界';
    return '';
  }

  _sendDirection({ axis, sign }) {
    const direction = this.directions.find(item => item.axis === axis && item.sign === sign);
    if (!direction || this._directionReason(direction, zGuard(this.state, this.online, this.steps))) return;
    const steps = this.steps;
    const args = axis === 'Z' ? { direction: sign > 0 ? 'UP' : 'DOWN', steps }
      : { dx: axis === 'X' ? sign : 0, dy: axis === 'Y' ? sign : 0, steps };
    const row = this._recordLog(axis + (sign > 0 ? '+' : '−') + ' · ' + steps + ' 步', '方向');
    const label = axis + (sign > 0 ? '+' : '−');
    const scale = axisScale(this.state, axis);
    this.lastMove = row;
    row.session = this.state.session;
    row.reference = this.state.position.reference_epoch;
    row.summary = label + ' · 等待回执';
    // This callback runs once for the matching request, even if events and HTTP race.
    row.onReceipt = result => {
      const count = result.actual_steps;
      const complete = Number.isSafeInteger(count) && count > 0 && result.requested_steps === steps
        && ((result.outcome === 'full' && count === steps) || (result.outcome === 'clipped' && count < steps));
      if (complete) {
        const amount = distance(count, scale);
        row.text += scale ? ' · 折算 ' + amount : ' · 距离未知';
        row.summary = '上次 ' + label + ' · ' + (count < steps ? '削边 ' : '') + count + ' 步 ' + (scale ? amount : '距离未知');
      } else {
        row.summary = label + (result.outcome === 'at_boundary' ? ' · 已到边，未执行' : ' · 距离未确认');
      }
    };
    this.submitJog(args, {
      jogRow: row,
      onFailure: () => {
        row.summary = label + ' · 距离未确认';
        this.cancelPending({ pause: true });
      },
    });
  }

  _renderControls() {
    const s = this.state || {};
    const get = selector => this.root.querySelector(selector);
    const text = (sel, value) => {
      const node = get(sel);
      if (node.textContent !== value) node.textContent = value;
    };
    const guard = zGuard(s, this.online, this.steps);
    const offline = !this.online || !this.state;
    const locked = offline || s.busy || s.confirmation || this.sending;
    const blocked = locked || this.contextBlocked;
    const power = motorPower(s, this.online);
    const canArm = !blocked && !s.stopped && s.position?.known && !power.blocked;
    text('[data-bridge-mode]', s.mode === 'real' ? '实机 · 急停待验' : s.mode === 'mock' ? '模拟' : '离线');
    text('[data-arm-status]', offline ? '武装未知' : s.stopped ? '已停止' : !s.armed ? '未武装' : power.blocked ? '武装已失效'
      : s.arm_scope === 'workflow' ? '流程已武装' : s.arm_mode === 'session' ? '持续已武装' : '单次已武装');
    get('[data-arm-status]').classList.toggle('is-armed', !!(!offline && !power.blocked && s.armed));
    const p = s.position || {};
    if (offline || power.blocked || s.stopped || !p.known || this.lastMove?.session !== s.session
        || this.lastMove?.reference !== p.reference_epoch) {
      this.lastMove = null;
    }
    const x=axisScale(s,'X'),y=axisScale(s,'Y');
    text('[data-distance-xy]', s.xy_scale_warning ? 'XY 配置无效' : x===y ? 'XY ' + distance(this.steps,x)
      : 'X ' + distance(this.steps,x) + '　Y ' + distance(this.steps,y));
    text('[data-distance-z]', 'Z ' + distance(this.steps, axisScale(s, 'Z')));
    text('[data-distance-receipt]', this.lastMove?.summary || '');
    this._setMarkup(get('[data-readings]'), ['X','Y','Z'].map(axis => {
      const value = p[axis.toLowerCase() + '_steps'];
      const reading = !offline && p.known && Number.isInteger(value) ? value : '—';
      return '<span data-axis-reading="' + axis + '">' + axis + ' ' + reading + '</span>';
    }).join('') + ' 步');
    text('[data-motor-power]', power.label);
    get('[data-motor-power]').classList.toggle('power-fault', power.blocked);
    this._setMarkup(get('[data-z-limit-indicators]'), sensorText('up','Z 上限位',guard.upper)
      + sensorText('down','Z 下限位',guard.lower,guard.suffix));
    this._setMarkup(get('[data-bridge-actions]'), [
      button('人工归零','zero',{},'',blocked || power.blocked),
      button('持续武装','arm',{mode:'session'},'',!canArm || s.armed),
      button('复位','reset',{},'',locked || !s.stopped),
      s.mode === 'mock' ? button('滑动微调','slide.open',{id:null},'',blocked || s.stopped) : '',
    ].join(''));
    this._setMarkup(get('[data-arm-action]'), s.armed
      ? button('解除武装','disarm',{},'manual-disarm',!!locked)
      : button('武装','arm',{},'manual-arm',!canArm,'单次武装，点动前仍需确认'));
    const focus = get('.manual-focus');
    const scanned = s.panorama || !['idle','live'].includes(s.phase);
    focus.disabled = !!(blocked || s.stopped || scanned);
    focus.title = scanned ? '请先结束当前轮次，再从扫描起点对焦' : '前往对焦设置，不会自动运动';
    for (const {node, axis, sign} of this.directions) {
      node.title = this._directionReason({axis, sign}, guard);
      node.disabled = !!node.title;
    }
    for (const node of this.root.querySelectorAll('[data-gears] button')) {
      const selected = this.steps === JSON.parse(node.dataset.args).steps;
      node.classList.toggle('selected', selected);
      node.setAttribute('aria-pressed', String(selected));
      node.disabled = !!(s.busy || s.confirmation || this.sending);
    }
    const reason = offline || power.blocked ? '' : s.stopped ? '更多 → 复位'
      : this.contextBlocked ? '请先结束微调' : !p.known ? '位置未知 · 请重新归零'
      : this.jogSendPaused && s.armed ? '请先解除武装' : guard.detail || (scanned ? '本轮已扫描' : '');
    text('[data-manual-reason]', reason);
    this._renderLogs();
  }
}
