import { DEFAULT_XY_STEPS_PER_MM, Z_STEPS_PER_MM, validStepsPerMm, xyKnobGears } from './xy-scale.js';

export const TOUCH_KNOB_CONFIG = {
  // 方向映射配置开关：false 表示顺时针 = 当前所选轴正向，逆时针 = 负向；
  // 实机手感测试若需反转，仅将此处改为 true，无需改动任何逻辑代码。
  invert: false,
  // 每转过 15° 产生一格（detent），一圈 24 格。
  degreesPerDetent: 15,
  // 快转加速可调参数：
  // 连续同向转动时，若相邻两格时间间隔 <= fastIntervalMs（220 ms，约 >= 4.55 格/秒），
  // 且连续快转格数达到 fastStreakThreshold（第 2 格起），有效步长自动升一档（封顶最大档）；
  // 若转速回落（间隔 > fastIntervalMs）或停顿超过 slowResetMs、反向、切轴，则回落到用户所选档。
  fastIntervalMs: 220,
  fastStreakThreshold: 2,
  slowResetMs: 320, // ms idle dwell timeout (UI debounce timing, not XY steps/mm)
  // 鼠标滚轮累计阈值（像素等效值）：每累计 100 触发 1 格。
  wheelThreshold: 100,
  // 组件默认仅放行 real 模式；测试页在桥处于 mock 模式时显式传 allowMock: true。
  allowMock: false,
};

export const KNOB_AXES = ['X', 'Y', 'Z'];

const Z_MIN_STEPS = 0;
const Z_MAX_STEPS = 20000;

export const XY_GEARS = xyKnobGears(DEFAULT_XY_STEPS_PER_MM);

export const Z_GEARS = [
  { value: 10, label: '10 μm', detail: '10 步' },
  { value: 100, label: '100 μm', detail: '100 步' },
  { value: 1000, label: '1 mm', detail: '1000 步' },
  { value: 5000, label: '5 mm', detail: '5000 步' },
];

export function gearsForAxis(axis, stepsPerMmXY = DEFAULT_XY_STEPS_PER_MM) {
  return axis === 'Z' ? Z_GEARS : xyKnobGears(stepsPerMmXY);
}

function normalizeAngleDeltaDeg(deltaRad) {
  let deg = (deltaRad * 180) / Math.PI;
  while (deg > 180) deg -= 360;
  while (deg <= -180) deg += 360;
  return deg;
}

function cappedJogSteps(axis, gearValue, mergedDetents) {
  const axisCap = axis === 'Z' ? 10000 : 6400;
  return Math.min(gearValue * mergedDetents, 4 * gearValue, axisCap);
}

function buildJogPayload({ axis, logicalSign, steps, gear, gearIndex, selectedGearIndex, boosted, mergedDetents, source, invert }) {
  const wholeDetents = Math.floor(steps / gear.value);
  const partialDetentSteps = steps % gear.value;
  const accounting = {
    wholeDetents,
    partialDetentSteps,
    droppedDetents: mergedDetents - wholeDetents - Number(partialDetentSteps > 0),
    gearLabel: gear.label,
  };
  if (axis === 'Z') {
    const direction = logicalSign > 0 ? 'UP' : 'DOWN';
    return Object.freeze({
      axis,
      dx: 0,
      dy: 0,
      direction,
      steps,
      gearIndex,
      selectedGearIndex,
      boosted,
      mergedDetents,
      ...accounting,
      source,
      invert,
      bridgeIntent: 'jog',
      bridgeArgs: Object.freeze({ direction, steps }),
    });
  }
  const dx = axis === 'X' ? logicalSign : 0;
  const dy = axis === 'Y' ? logicalSign : 0;
  return Object.freeze({
    axis,
    dx,
    dy,
    direction: null,
    steps,
    gearIndex,
    selectedGearIndex,
    boosted,
    mergedDetents,
    ...accounting,
    source,
    invert,
    bridgeIntent: 'jog',
    bridgeArgs: Object.freeze({ dx, dy, steps }),
  });
}

export class TouchKnobController {
  constructor({ config = {}, now = () => performance.now(), onJog = null, onStateChange = null } = {}) {
    this.config = { ...TOUCH_KNOB_CONFIG, ...config };
    this._now = now;
    this._onJog = onJog;
    this._onStateChange = onStateChange;

    this._axis = 'X';
    this._stepsPerMmXY = DEFAULT_XY_STEPS_PER_MM;
    this._gears = gearsForAxis(this._axis, this._stepsPerMmXY);
    this._customGears = false;
    this._gearIndex = 2; // 默认第 3 档（1 mm）
    this._armed = false;
    this._armMode = null;
    this._paused = false;
    this._mode = '';
    this._allowMock = Boolean(this.config.allowMock);
    this._positionKnown = false;
    this._zSteps = null;
    this._queueWhilePositionPending = false;
    this._swallowedDetents = { lower: 0, upper: 0 };
    this._estop = false;
    this._busy = false;
    this._invert = Boolean(this.config.invert);

    // 仅当由已武装会话进入 busy 时，允许在 busy 期间计数排队；
    // 未 arm 直接进入 busy:true 仍视为未 arm 禁用。
    this._armedSessionActive = false;

    this._pending = null; // { direction: +1|-1, count: number, source: string }
    this._fastStreak = 0;
    this._boosted = false;
    this._lastDetentDir = 0;
    this._lastDetentTimeMs = null;

    this._dialAngleDeg = 0;
    this._dragResidualDeg = 0;
    this._wheelResidual = 0;
    this._lastEmitted = null;
    this._restorableEmission = null;
  }

  _isModeAllowed() {
    return this._mode === 'real' || (this._allowMock && this._mode === 'mock');
  }

  getDisabledReasons() {
    const reasons = [];
    if (this._estop) {
      reasons.push({ code: 'ESTOP', label: '急停触发中' });
    }
    const mayQueueWithoutReadback = this._axis === 'Z' && this._busy
      && this._armMode === 'session' && this._queueWhilePositionPending;
    if (!this._positionKnown && !mayQueueWithoutReadback) {
      reasons.push({ code: 'POSITION_UNKNOWN', label: '位置未知' });
    }
    if (!this._isModeAllowed()) {
      const modeText = this._mode === 'mock'
        ? '非 real 模式（Mock 未放行）'
        : `非 real 模式（${this._mode || '未知'}）`;
      reasons.push({ code: 'MODE_DISABLED', label: modeText });
    }
    if (this._paused) {
      reasons.push({ code: 'SEND_PAUSED', label: '发送失败，待人工重新武装' });
    }
    if (!this._armed && !(this._busy && this._armedSessionActive)) {
      reasons.push({ code: 'NOT_ARMED', label: '未 arm（未武装）' });
    }
    return reasons;
  }

  isDisabled() {
    return this.getDisabledReasons().length > 0;
  }

  hasHardSafetyBlock() {
    return this._estop || !this._positionKnown || !this._isModeAllowed();
  }

  _gearIndexForBoost(useBoosted) {
    const base = Math.max(0, Math.min(this._gearIndex, this._gears.length - 1));
    if (!useBoosted) return base;
    return Math.min(base + 1, this._gears.length - 1);
  }

  effectiveGearIndex() {
    return this._gearIndexForBoost(this._boosted);
  }

  effectiveGear() {
    return this._gears[this.effectiveGearIndex()];
  }

  selectedGear() {
    const idx = Math.max(0, Math.min(this._gearIndex, this._gears.length - 1));
    return this._gears[idx];
  }

  hasPending() {
    return Boolean(this._pending && this._pending.count > 0);
  }

  clearQueue({ resetVelocity = true, discardLastEmitted = true } = {}) {
    this._pending = null;
    if (discardLastEmitted) this._restorableEmission = null;
    this._dragResidualDeg = 0;
    this._wheelResidual = 0;
    if (resetVelocity) {
      this._fastStreak = 0;
      this._boosted = false;
      this._lastDetentDir = 0;
      this._lastDetentTimeMs = null;
    }
    this._emitChange();
  }

  restoreLastEmitted() {
    const emitted = this._restorableEmission;
    this._restorableEmission = null;
    if (!emitted || emitted.axis !== this._axis) return false;
    if (this.hasPending() && this._pending.direction !== emitted.direction) return false;

    if (this.hasPending()) {
      this._pending.count += emitted.count;
    } else {
      const { direction, count, source, boosted } = emitted;
      this._pending = { direction, count, source, boosted };
    }
    // 恢复只放回待发，不在错误回调内自行重试；上层可暂停并等待人工武装。
    this._emitChange();
    return true;
  }

  setAxis(axis) {
    if (!KNOB_AXES.includes(axis)) {
      throw new Error(`Unsupported axis: ${axis}`);
    }
    if (axis === this._axis) return;
    this._axis = axis;
    if (!this._customGears) {
      this._gears = gearsForAxis(axis, this._stepsPerMmXY);
      this._gearIndex = axis === 'Z' ? 0 : Math.min(2, this._gears.length - 1);
    } else {
      this._gearIndex = Math.max(0, Math.min(this._gearIndex, this._gears.length - 1));
    }
    this.clearQueue({ resetVelocity: true });
  }

  setState(partial = {}) {
    const prevBusy = this._busy;

    if (Object.hasOwn(partial, 'config') && partial.config) {
      this.config = { ...this.config, ...partial.config };
      if (!Object.hasOwn(partial, 'invert') && Object.hasOwn(partial.config, 'invert')) {
        this._invert = Boolean(partial.config.invert);
      }
      if (!Object.hasOwn(partial, 'allowMock') && Object.hasOwn(partial.config, 'allowMock')) {
        this._allowMock = Boolean(partial.config.allowMock);
      }
    }
    if (Object.hasOwn(partial, 'invert')) this._invert = Boolean(partial.invert);
    if (Object.hasOwn(partial, 'allowMock')) this._allowMock = Boolean(partial.allowMock);

    const scaleInput = Object.hasOwn(partial, 'stepsPerMm') ? partial.stepsPerMm : partial.steps_per_mm;
    const nextScale = validStepsPerMm(scaleInput, this._stepsPerMmXY);
    const scaleChanged = nextScale !== this._stepsPerMmXY;
    this._stepsPerMmXY = nextScale;

    if (Object.hasOwn(partial, 'gears')) {
      if (Array.isArray(partial.gears) && partial.gears.length > 0) {
        this._gears = partial.gears.map(g => (typeof g === 'number' ? { value: g, label: `${g} 步`, detail: `${g} 步` } : { ...g }));
        this._customGears = true;
      } else {
        this._customGears = false;
        this._gears = gearsForAxis(this._axis, this._stepsPerMmXY);
      }
    } else if (scaleChanged && !this._customGears && this._axis !== 'Z') {
      this._gears = gearsForAxis(this._axis, this._stepsPerMmXY);
      this._gearIndex = Math.max(0, Math.min(this._gearIndex, this._gears.length - 1));
    }

    if (Object.hasOwn(partial, 'axis') && partial.axis !== this._axis) {
      this.setAxis(partial.axis);
    }

    if (Object.hasOwn(partial, 'gearIndex')) {
      this._gearIndex = Math.max(0, Math.min(Number(partial.gearIndex) || 0, this._gears.length - 1));
    } else if (Object.hasOwn(partial, 'gearValue')) {
      const idx = this._gears.findIndex(g => g.value === partial.gearValue);
      if (idx >= 0) this._gearIndex = idx;
    }

    if (Object.hasOwn(partial, 'armed')) this._armed = Boolean(partial.armed);
    if (Object.hasOwn(partial, 'arm_mode')) this._armMode = partial.arm_mode || null;
    if (Object.hasOwn(partial, 'paused')) this._paused = Boolean(partial.paused);
    if (Object.hasOwn(partial, 'mode')) this._mode = String(partial.mode ?? '');
    if (Object.hasOwn(partial, 'positionKnown')) this._positionKnown = Boolean(partial.positionKnown);
    if (Object.hasOwn(partial, 'zSteps')) this._zSteps = partial.zSteps;
    if (Object.hasOwn(partial, 'queueWhilePositionPending')) {
      this._queueWhilePositionPending = Boolean(partial.queueWhilePositionPending);
    }
    if (Object.hasOwn(partial, 'estop')) this._estop = Boolean(partial.estop);
    if (Object.hasOwn(partial, 'busy')) this._busy = Boolean(partial.busy);

    if (this._armed) {
      this._armedSessionActive = true;
    } else if (!this._busy && !prevBusy) {
      this._armedSessionActive = false;
    } else if (!this._busy && prevBusy) {
      this._armedSessionActive = false;
    }

    // 仅明确解除武装后的稳定空闲才清待发；busy 落定窗口保留 awaitingReArm。
    // 发送失败暂停时保留恢复量，由上层要求人工重新武装或明确取消。
    if (!this._paused && !this._busy && !prevBusy && !this._armed && !this._armMode && this.hasPending()) {
      this.clearQueue({ resetVelocity: true, discardLastEmitted: false });
      return;
    }

    if (this.hasHardSafetyBlock()) {
      this._armedSessionActive = false;
      this._emitChange();
      return;
    }

    // 当前笔落定后（busy: true -> false），且满足已 arm 且未禁用，合并发出一笔
    if (!this._busy && this._armed && !this.isDisabled() && this.hasPending()) {
      this._flushPending();
    } else {
      this._emitChange();
    }
  }

  _updateVelocity(rawDirection, nowMs) {
    if (this._lastDetentDir !== 0 && rawDirection !== this._lastDetentDir) {
      this._fastStreak = 1;
      this._boosted = false;
    } else if (
      this._lastDetentTimeMs !== null
      && (nowMs - this._lastDetentTimeMs) >= 0
      && (nowMs - this._lastDetentTimeMs) <= this.config.fastIntervalMs
    ) {
      this._fastStreak += 1;
      if (this._fastStreak >= this.config.fastStreakThreshold) {
        this._boosted = true;
      }
    } else {
      this._fastStreak = 1;
      this._boosted = false;
    }
    this._lastDetentDir = rawDirection;
    this._lastDetentTimeMs = nowMs;
  }

  _zBoundary() {
    if (this._axis !== 'Z' || !this._positionKnown) return null;
    if (this._zSteps === Z_MIN_STEPS) return 'lower';
    if (this._zSteps === Z_MAX_STEPS) return 'upper';
    return null;
  }

  _swallowAtBoundary(rawDirection, count) {
    const boundary = this._zBoundary();
    const logicalSign = this._invert ? -rawDirection : rawDirection;
    if ((boundary === 'lower' && logicalSign < 0) || (boundary === 'upper' && logicalSign > 0)) {
      this._swallowedDetents[boundary] += count;
      this._emitChange();
      return true;
    }
    return false;
  }

  stepDetent(rawDirection, nowMs = this._now(), source = 'program') {
    const dir = rawDirection >= 0 ? 1 : -1;
    if (this.isDisabled()) {
      this._dragResidualDeg = 0;
      this._wheelResidual = 0;
      this._emitChange();
      return null;
    }

    // 反向清队列：运动忙且存在未发排队量时，旋转反向立即清零排队，不抵扣、不发旧方向
    if (this._pending && this._pending.count > 0 && dir !== this._pending.direction) {
      this.clearQueue({ resetVelocity: true });
      return null;
    }

    this._updateVelocity(dir, nowMs);

    if (this._busy) {
      if (!this._pending) {
        this._pending = { direction: dir, count: 1, source, boosted: this._boosted };
      } else {
        this._pending.count += 1;
        this._pending.source = source;
        this._pending.boosted = this._boosted;
      }
      this._emitChange();
      return null;
    }

    // 空闲且已 arm：直接发出一笔
    return this._emitJog(dir, 1, source, this._boosted);
  }

  _flushPending() {
    if (!this._pending || this._pending.count <= 0) return null;
    if (this._busy || !this._armed || this.isDisabled()) return null;

    const { direction, count, source, boosted } = this._pending;
    this._pending = null;
    return this._emitJog(direction, count, source, boosted);
  }

  _emitJog(rawDirection, mergedDetents, source, useBoosted = this._boosted) {
    const base = Math.max(0, Math.min(this._gearIndex, this._gears.length - 1));
    const gearIdx = this._gearIndexForBoost(useBoosted);
    if (this._swallowAtBoundary(rawDirection, mergedDetents)) return null;
    const gear = this._gears[gearIdx];
    // 合并量最多为 4 个有效档位步长，同时服从每轴绝对单笔上限。
    const steps = cappedJogSteps(this._axis, gear.value, mergedDetents);
    const logicalSign = this._invert ? -rawDirection : rawDirection;
    const payload = buildJogPayload({
      axis: this._axis,
      logicalSign,
      steps,
      gear,
      gearIndex: gearIdx,
      selectedGearIndex: this._gearIndex,
      boosted: Boolean(useBoosted && gearIdx > base),
      mergedDetents,
      source,
      invert: this._invert,
    });
    this._lastEmitted = payload;
    this._restorableEmission = {
      axis: this._axis, direction: rawDirection, count: mergedDetents, source, boosted: useBoosted,
    };
    this._emitChange();
    if (typeof this._onJog === 'function') {
      this._onJog(payload);
    }
    return payload;
  }

  handleAngleDelta(deltaDeg, nowMs = this._now(), source = 'drag') {
    if (this.isDisabled()) {
      this._dragResidualDeg = 0;
      return [];
    }
    this._dialAngleDeg += deltaDeg;
    // 若反向拖动，立即清除未跨格的残留角度，避免反向阻力感或抵扣错觉
    if (this._dragResidualDeg !== 0 && Math.sign(deltaDeg) !== 0 && Math.sign(deltaDeg) !== Math.sign(this._dragResidualDeg)) {
      this._dragResidualDeg = 0;
    }
    this._dragResidualDeg += deltaDeg;
    const emitted = [];
    const stepDeg = this.config.degreesPerDetent;
    while (Math.abs(this._dragResidualDeg) >= stepDeg) {
      const dir = this._dragResidualDeg > 0 ? 1 : -1;
      this._dragResidualDeg -= dir * stepDeg;
      const job = this.stepDetent(dir, nowMs, source);
      if (job) emitted.push(job);
    }
    this._emitChange();
    return emitted;
  }

  handleWheelDelta(deltaX, deltaY, deltaMode = 0, nowMs = this._now()) {
    if (this.isDisabled()) {
      this._wheelResidual = 0;
      return [];
    }
    const scale = deltaMode === 1 ? 40 : deltaMode === 2 ? 100 : 1;
    const dx = (deltaX || 0) * scale;
    const dy = (deltaY || 0) * scale;
    const raw = Math.abs(dx) > Math.abs(dy) ? dx : -dy;
    if (!Number.isFinite(raw) || raw === 0) return [];

    if (this._wheelResidual !== 0 && Math.sign(raw) !== Math.sign(this._wheelResidual)) {
      this._wheelResidual = 0;
    }
    this._wheelResidual += raw;
    const emitted = [];
    const threshold = this.config.wheelThreshold;
    while (Math.abs(this._wheelResidual) >= threshold) {
      const dir = this._wheelResidual > 0 ? 1 : -1;
      this._wheelResidual -= dir * threshold;
      this._dialAngleDeg += dir * this.config.degreesPerDetent;
      const job = this.stepDetent(dir, nowMs, 'wheel');
      if (job) emitted.push(job);
    }
    this._emitChange();
    return emitted;
  }

  handleKey(key, nowMs = this._now()) {
    let dir = 0;
    if (key === 'ArrowRight' || key === 'ArrowUp') dir = 1;
    else if (key === 'ArrowLeft' || key === 'ArrowDown') dir = -1;
    else return null;

    if (this.isDisabled()) return null;
    this._dialAngleDeg += dir * this.config.degreesPerDetent;
    const job = this.stepDetent(dir, nowMs, 'keyboard');
    this._emitChange();
    return job;
  }

  decayVelocityIfIdle(nowMs = this._now()) {
    if (
      !this.hasPending()
      && this._boosted
      && this._lastDetentTimeMs !== null
      && (nowMs - this._lastDetentTimeMs) > this.config.slowResetMs
    ) {
      this._boosted = false;
      this._fastStreak = 0;
      this._emitChange();
      return true;
    }
    return false;
  }

  getSnapshot() {
    const reasons = this.getDisabledReasons();
    const disabled = reasons.length > 0;
    const selGear = this.selectedGear();
    const effGear = this.effectiveGear();
    const pendingGear = this._gears[this._gearIndexForBoost(this._pending?.boosted)];
    return {
      axis: this._axis,
      gears: this._gears,
      selectedGearIndex: this._gearIndex,
      selectedGear: selGear,
      effectiveGearIndex: this.effectiveGearIndex(),
      effectiveGear: effGear,
      boosted: this._boosted && effGear.value > selGear.value,
      armed: this._armed,
      arm_mode: this._armMode,
      paused: this._paused,
      mode: this._mode,
      allowMock: this._allowMock,
      positionKnown: this._positionKnown,
      zBoundary: this._zBoundary(),
      swallowedDetents: { ...this._swallowedDetents },
      estop: this._estop,
      busy: this._busy,
      invert: this._invert,
      disabled,
      disabledReasons: reasons,
      disabledReasonText: reasons.map(r => r.label).join(' · '),
      pendingCount: this._pending ? this._pending.count : 0,
      pendingDirection: this._pending ? this._pending.direction : 0,
      pendingJobs: this.hasPending() ? 1 : 0,
      pendingCappedSteps: this.hasPending() ? cappedJogSteps(this._axis, pendingGear.value, this._pending.count) : 0,
      awaitingReArm: !this._busy && !this._armed && !this.hasHardSafetyBlock() && this.hasPending(),
      dialAngleDeg: this._dialAngleDeg,
      lastEmitted: this._lastEmitted,
    };
  }

  _emitChange() {
    if (typeof this._onStateChange === 'function') {
      this._onStateChange(this.getSnapshot());
    }
  }
}

export class TouchKnobElement extends (globalThis.HTMLElement || class {}) {
  constructor() {
    super();
    this._pointerDrag = null;
    this._decayTimer = null;
    this.controller = new TouchKnobController({
      onJog: payload => {
        this.dispatchEvent(new CustomEvent('knob-jog', { detail: payload, bubbles: true }));
      },
      onStateChange: snapshot => {
        this._syncView(snapshot);
        this.dispatchEvent(new CustomEvent('knob-change', { detail: snapshot, bubbles: true }));
      },
    });
  }

  set data(value) {
    this.controller.setState(value || {});
  }

  get data() {
    return this.controller.getSnapshot();
  }

  setAxis(axis) {
    this.controller.setAxis(axis);
  }

  clearQueue() {
    this.controller.clearQueue();
  }

  restoreLastEmitted() {
    return this.controller.restoreLastEmitted();
  }

  hasPending() {
    return this.controller.hasPending();
  }

  connectedCallback() {
    this._renderSkeleton();
    this._bindEvents();
    this._syncView(this.controller.getSnapshot());
    this._decayTimer = setInterval(() => {
      this.controller.decayVelocityIfIdle();
    }, 80);
  }

  disconnectedCallback() {
    clearInterval(this._decayTimer);
    this._decayTimer = null;
    this._unbindEvents();
  }

  _renderSkeleton() {
    const ticks = Array.from({ length: 24 }, (_, i) => {
      const deg = i * 15;
      const major = i % 6 === 0 ? ' major' : '';
      return `<span class="knob-tick${major}" style="transform:rotate(${deg}deg)"></span>`;
    }).join('');

    const initialSnap = this.controller.getSnapshot();
    this.innerHTML = `
      <section class="knob-shell" aria-label="虚拟旋钮点动控制">
        <div class="knob-header">
          <span class="knob-axis-badge" data-knob-axis>${initialSnap.axis} 轴</span>
          <span class="knob-gear-badge" data-knob-gear>${initialSnap.effectiveGear.label} · ${initialSnap.effectiveGear.value} 步</span>
          <span class="knob-boost-badge" data-knob-boost hidden>⚡ 快转升档</span>
        </div>
        <div class="knob-dial-stage">
          <div class="knob-dial" role="slider" tabindex="0"
               aria-label="虚拟旋钮" aria-valuemin="-1" aria-valuemax="1" aria-valuenow="0">
            <div class="knob-ticks" aria-hidden="true">${ticks}</div>
            <div class="knob-rotor" data-knob-rotor>
              <span class="knob-pointer" aria-hidden="true"></span>
              <div class="knob-cap">
                <strong data-knob-cap-axis>${initialSnap.axis}</strong>
                <small data-knob-cap-step>${initialSnap.effectiveGear.value} 步</small>
              </div>
            </div>
          </div>
        </div>
        <div class="knob-direction-hint" data-knob-dir-hint>顺时针 → 正向（+） · 逆时针 → 负向（−）</div>
        <div class="knob-queue-bar" data-knob-queue role="status">队列空闲 · 在途/待发上限 1 笔</div>
        <div class="knob-reason-banner" data-knob-reason role="status" aria-live="polite"></div>
      </section>
    `;
  }

  _bindEvents() {
    this._dial = this.querySelector('.knob-dial');
    if (!this._dial) return;

    this._onPointerDown = event => {
      if (event.button !== 0 && event.pointerType === 'mouse') return;
      if (this.controller.isDisabled()) return;
      event.preventDefault();
      this._dial.focus?.({ preventScroll: true });
      const rect = this._dial.getBoundingClientRect();
      const cx = rect.left + rect.width / 2;
      const cy = rect.top + rect.height / 2;
      const angle = Math.atan2(event.clientY - cy, event.clientX - cx);
      this._pointerDrag = { pointerId: event.pointerId, cx, cy, lastAngle: angle };
      this._dial.setPointerCapture?.(event.pointerId);
      this._dial.classList.add('is-dragging');
    };

    this._onPointerMove = event => {
      if (!this._pointerDrag || event.pointerId !== this._pointerDrag.pointerId) return;
      if (this.controller.isDisabled()) {
        this._endPointerDrag();
        return;
      }
      event.preventDefault();
      const dx = event.clientX - this._pointerDrag.cx;
      const dy = event.clientY - this._pointerDrag.cy;
      if (Math.hypot(dx, dy) < 8) return; // 防圆心死区角度跳变
      const angle = Math.atan2(dy, dx);
      const deltaDeg = normalizeAngleDeltaDeg(angle - this._pointerDrag.lastAngle);
      this._pointerDrag.lastAngle = angle;
      this.controller.handleAngleDelta(deltaDeg, performance.now(), 'drag');
    };

    this._onPointerUp = event => {
      if (!this._pointerDrag || event.pointerId !== this._pointerDrag.pointerId) return;
      this._endPointerDrag();
    };

    this._onWheel = event => {
      event.preventDefault();
      this.controller.handleWheelDelta(event.deltaX, event.deltaY, event.deltaMode, performance.now());
    };

    this._onKeyDown = event => {
      if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key)) {
        event.preventDefault();
        this.controller.handleKey(event.key, performance.now());
      }
    };

    this._onBlur = () => this._endPointerDrag();

    this._dial.addEventListener('pointerdown', this._onPointerDown);
    this._dial.addEventListener('pointermove', this._onPointerMove);
    this._dial.addEventListener('pointerup', this._onPointerUp);
    this._dial.addEventListener('pointercancel', this._onPointerUp);
    this._dial.addEventListener('lostpointercapture', this._onPointerUp);
    this._dial.addEventListener('wheel', this._onWheel, { passive: false });
    this._dial.addEventListener('keydown', this._onKeyDown);
    globalThis.window?.addEventListener('blur', this._onBlur);
  }

  _unbindEvents() {
    if (this._dial) {
      this._dial.removeEventListener('pointerdown', this._onPointerDown);
      this._dial.removeEventListener('pointermove', this._onPointerMove);
      this._dial.removeEventListener('pointerup', this._onPointerUp);
      this._dial.removeEventListener('pointercancel', this._onPointerUp);
      this._dial.removeEventListener('lostpointercapture', this._onPointerUp);
      this._dial.removeEventListener('wheel', this._onWheel);
      this._dial.removeEventListener('keydown', this._onKeyDown);
    }
    globalThis.window?.removeEventListener('blur', this._onBlur);
  }

  _endPointerDrag() {
    if (!this._pointerDrag) return;
    try {
      this._dial?.releasePointerCapture?.(this._pointerDrag.pointerId);
    } catch {}
    this._pointerDrag = null;
    this._dial?.classList.remove('is-dragging');
  }

  _syncView(snap) {
    if (snap.disabled && this._pointerDrag) {
      this._endPointerDrag();
    }

    this.classList.toggle('is-disabled', snap.disabled);
    this.classList.toggle('is-busy', snap.busy);
    this.classList.toggle('is-boosted', snap.boosted);
    this.dataset.disabled = String(snap.disabled);
    this.dataset.disabledReason = snap.disabledReasons.map(r => r.code).join(',');
    this.dataset.axis = snap.axis;
    this.dataset.effectiveSteps = String(snap.effectiveGear.value);
    this.dataset.selectedSteps = String(snap.selectedGear.value);
    this.dataset.boosted = String(snap.boosted);
    this.dataset.pendingCount = String(snap.pendingCount);
    this.dataset.invert = String(snap.invert);

    if (snap.disabled) this.setAttribute('disabled', '');
    else this.removeAttribute('disabled');

    const dial = this.querySelector('.knob-dial');
    if (dial) {
      dial.setAttribute('aria-disabled', String(snap.disabled));
      dial.setAttribute('aria-valuetext', `${snap.axis} 轴 ${snap.effectiveGear.label}（${snap.effectiveGear.value} 步）${snap.disabled ? '，已禁用：' + snap.disabledReasonText : ''}`);
    }

    const rotor = this.querySelector('[data-knob-rotor]');
    if (rotor) {
      rotor.style.transform = `rotate(${snap.dialAngleDeg.toFixed(1)}deg)`;
    }

    const axisBadge = this.querySelector('[data-knob-axis]');
    if (axisBadge) axisBadge.textContent = `${snap.axis} 轴`;

    const gearBadge = this.querySelector('[data-knob-gear]');
    if (gearBadge) {
      gearBadge.textContent = `${snap.effectiveGear.label} · ${snap.effectiveGear.value} 步`;
    }

    const boostBadge = this.querySelector('[data-knob-boost]');
    if (boostBadge) {
      boostBadge.hidden = !snap.boosted;
      boostBadge.textContent = `⚡ 快转升档（原 ${snap.selectedGear.label} → ${snap.effectiveGear.label}）`;
    }

    const capAxis = this.querySelector('[data-knob-cap-axis]');
    if (capAxis) capAxis.textContent = snap.axis;

    const capStep = this.querySelector('[data-knob-cap-step]');
    if (capStep) capStep.textContent = `${snap.effectiveGear.value} 步`;

    const dirHint = this.querySelector('[data-knob-dir-hint]');
    if (dirHint) {
      const cwSign = snap.invert ? '负向（−）' : '正向（+）';
      const ccwSign = snap.invert ? '正向（+）' : '负向（−）';
      dirHint.textContent = `顺时针 → ${cwSign} · 逆时针 → ${ccwSign}${snap.invert ? ' [invert=true]' : ''}`;
    }

    const queueBar = this.querySelector('[data-knob-queue]');
    if (queueBar) {
      if (snap.pendingCount > 0) {
        const dirText = (snap.invert ? -snap.pendingDirection : snap.pendingDirection) > 0 ? '正向' : '负向';
        queueBar.textContent = `队列待发 1 笔（${dirText} · 已计 ${snap.pendingCount} 格，封顶 ${snap.pendingCappedSteps} 步）`;
        queueBar.classList.add('has-pending');
      } else if (snap.busy) {
        queueBar.textContent = '运动忙 · 可继续转旋钮（最多合并攒 1 笔）';
        queueBar.classList.remove('has-pending');
      } else {
        queueBar.textContent = '队列空闲 · 在途/待发上限 1 笔';
        queueBar.classList.remove('has-pending');
      }
    }

    const reasonBanner = this.querySelector('[data-knob-reason]');
    if (reasonBanner) {
      if (snap.disabled) {
        reasonBanner.textContent = `旋钮已禁用：${snap.disabledReasonText}`;
        reasonBanner.className = 'knob-reason-banner is-blocked';
      } else if (snap.busy) {
        reasonBanner.textContent = '运动执行中 · 继续拧将计数并合并为下一笔';
        reasonBanner.className = 'knob-reason-banner is-busy';
      } else {
        reasonBanner.textContent = '已武装就绪 · 拖动 / 滚轮 / 方向键转一格动一笔';
        reasonBanner.className = 'knob-reason-banner is-ready';
      }
    }
  }
}

if (globalThis.customElements && !globalThis.customElements.get('mcv-touch-knob')) {
  globalThis.customElements.define('mcv-touch-knob', TouchKnobElement);
}
