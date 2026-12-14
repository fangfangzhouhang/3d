import { button, escape as e, motorPower } from './components.js';
import { KNOB_AXES, gearsForAxis } from './touch-knob.js';
import { DEFAULT_XY_STEPS_PER_MM, Z_STEPS_PER_MM, validStepsPerMm } from './xy-scale.js';

function formatJog(job, xyStepsPerMm = DEFAULT_XY_STEPS_PER_MM) {
  const sign = job.axis === 'Z' ? job.direction === 'UP' : (job.dx || job.dy) > 0;
  const gear = job.gearLabel.replace(/\s+/g, '');
  const detents = job.wholeDetents ? [job.wholeDetents + ' 格 × ' + gear] : [];
  if (job.partialDetentSteps) detents.push('1 格按 ' + job.partialDetentSteps + ' 步');
  const mm = (job.steps / (job.axis === 'Z' ? Z_STEPS_PER_MM : xyStepsPerMm)).toFixed(2);
  return job.axis + (sign ? '+' : '-') + ' · ' + detents.join(' + ') + ' = ' + job.steps + ' 步（' + mm + ' mm）';
}

export class KnobControls {
  constructor(root, { embedded = false, reload = null, notify = null } = {}) {
    this.root = root;
    this.embedded = embedded;
    this.reload = reload;
    this.notify = notify;
    this.state = null;
    this.online = false;
    this.axis = 'X';
    this._stepsPerMmXY = DEFAULT_XY_STEPS_PER_MM;
    this.gearIndexByAxis = { X: 2, Y: 2, Z: 0 };
    this.inFlightRequests = 0;
    this.jogSendPaused = false;
    this.declinedInFlight = false;
    this.cancelVersion = 0;
    this.intentLog = [];
    this.droppedDetents = 0;
    this.zReferenceKnown = false;
    this.knobJogReceipts = new Map();
    this.renderedSlots = new WeakMap();
  }

  get sending() {
    return this.inFlightRequests > 0;
  }

  get contextBlocked() {
    return this.embedded && Boolean(this.state?.adjustment || this.state?.treatment?.active);
  }

  bindKnob() {
    this.knob = this.root.querySelector('mcv-touch-knob');
    this.knob.addEventListener('knob-jog', async event => {
      const job = event.detail;
      if (this.jogBlockedReason(job.axis)) return;
      const row = this._recordLog(formatJog(job, this._stepsPerMmXY));
      if (job.droppedDetents > 0) {
        this.droppedDetents += job.droppedDetents;
        this._recordLog('本轮共 ' + job.mergedDetents + ' 格，超封顶 ' + job.droppedDetents + ' 格未执行');
      }
      await this.submitJog(job.bridgeArgs, {
        jogRow: row,
        onFailure: () => {
          // A late rejection must not resurrect a cancelled job or a different axis/job.
          if (this.declinedInFlight || this.knob.data.lastEmitted !== job) return;
          this.jogSendPaused = true;
          this._syncKnobState();
          if (this.knob.restoreLastEmitted()) {
            this._recordLog('发送失败，待发已暂停；如仍武装，请先解除武装（取消待发）后重新武装');
          } else {
            this.jogSendPaused = false;
          }
        },
      });
    });

    this.knob.addEventListener('knob-change', () => {
      this._renderControls();
    });
  }

  async _handleAction(action, args) {
    if (action === 'axis') {
      if (args.axis && args.axis !== this.axis) {
        this.axis = args.axis;
        this.knob.setAxis(this.axis);
        this._recordLog(`切换轴 → ${this.axis}（队列已清空）`);
        this._syncKnobState();
        this._renderControls();
      }
      return;
    }

    if (action === 'gear') {
      this.gearIndexByAxis[this.axis] = Number(args.index) || 0;
      this._syncKnobState();
      this._renderControls();
      return;
    }

    if (this.contextBlocked && (action === 'zero' || action === 'arm')) return;
    if (['stop', 'reset', 'disarm'].includes(action) || (action === 'confirm' && args.answer === false)
        || (this.embedded && action === 'zero')) {
      this.cancelPending();
    }
    await this.send(action, args);
  }

  cancelPending({ pause = false } = {}) {
    this.cancelVersion += 1;
    this.declinedInFlight = true;
    this.jogSendPaused = pause;
    this.knob.clearQueue();
    this._syncKnobState();
  }

  dispose() {
    this.disposed = true;
    this.cancelPending({ pause: true });
  }

  _accept(nextState, online = true) {
    const previous = this.state;
    if (this.disposed || (previous?.session === nextState.session && previous.revision > nextState.revision)) {
      return false;
    }
    this.state = nextState;
    this._stepsPerMmXY = validStepsPerMm(nextState?.steps_per_mm, DEFAULT_XY_STEPS_PER_MM);
    const wentOffline = this.online && !online;
    this.online = online;
    if (previous && previous.session !== nextState.session) {
      this.cancelPending();
      this.knobJogReceipts.clear();
      this.zReferenceKnown = false;
    } else if (this.embedded && (wentOffline || this.contextBlocked || motorPower(nextState).blocked)) {
      this.cancelPending({ pause: this.jogSendPaused });
    }
    this.zReferenceKnown = Boolean(nextState.position?.known && (Number.isInteger(nextState.position.z_steps)
      || (nextState.busy && this.zReferenceKnown)));
    this._applyKnobReceipts(nextState.logs || []);

    this._syncKnobState();
    this._renderControls();
    return true;
  }

  _applyKnobReceipts(logs) {
    for (const { knob_jog: result } of logs) {
      const request = this.knobJogReceipts.get(result?.request_id);
      if (!request) continue;
      request.settled = true;
      this.knobJogReceipts.delete(result.request_id);
      if (result.outcome === 'clipped') {
        request.row.text += ' · 削边：请求 ' + result.requested_steps + ' 步，实际 ' + result.actual_steps + ' 步';
      } else if (result.outcome === 'at_boundary') {
        request.row.text += ' · 已到边，未执行';
      } else if (result.outcome === 'rejected') {
        request.row.text += ' · 未完成';
      }
      request.row.onReceipt?.(result);
    }
  }

  _positionKnownForAxis(s, axis = this.axis) {
    return Boolean(s?.position?.known && (axis !== 'Z' || Number.isInteger(s.position.z_steps)));
  }

  jogBlockedReason(axis) {
    const s = this.state;
    if (!this.online || !s || this.disposed || !['real', 'mock'].includes(s.mode)) return '桥未连接';
    if (s.stopped) return '已停止：请先复位或人工归零';
    if (this.contextBlocked) return '请先结束微调或退出处理台';
    const power = motorPower(s);
    if (power.blocked) return power.label;
    if (s.busy || s.confirmation || this.sending) return '正在执行操作，请稍候';
    if (!this._positionKnownForAxis(s, axis)) return axis === 'Z'
      ? 'Z 位置未知：请在最低点人工归零' : '位置未知：请先人工归零';
    if (this.jogSendPaused) return '发送已暂停，请解除武装后重新武装';
    if (!s.armed) return '请先武装';
    return '';
  }

  submitJog(args, options) {
    this.declinedInFlight = false;
    return this.send('jog', { ...args, source: 'knob' }, options);
  }

  _syncKnobState() {
    const s = this.state;
    const online = this.online && Boolean(s) && !this.disposed;
    const enabled = online && !this.contextBlocked && !motorPower(s).blocked;
    const mode = online ? s.mode : 'offline';
    const allowMock = online && s.mode === 'mock';
    this.knob.data = {
      axis: this.axis,
      stepsPerMm: this._stepsPerMmXY,
      gearIndex: this.gearIndexByAxis[this.axis] ?? 0,
      armed: enabled ? Boolean(s.armed) : false,
      arm_mode: enabled ? s.arm_mode ?? null : null,
      paused: this.jogSendPaused,
      mode,
      allowMock,
      positionKnown: online ? this._positionKnownForAxis(s) : false,
      zSteps: online ? s.position?.z_steps ?? null : null,
      // During a session Z readback is hidden until the worker settles. Only buffer detents.
      queueWhilePositionPending: enabled && s.busy && s.armed && s.arm_mode === 'session'
        && s.position?.known && this.zReferenceKnown,
      estop: online ? Boolean(s.stopped) : false,
      busy: online ? Boolean(s.busy || this.sending) : false,
    };
  }

  async send(intent, args = {}, { onFailure = null, jogRow = null } = {}) {
    if (this.disposed) return false;
    const power = motorPower(this.state, this.online);
    const blocked = power.blocked && (intent === 'arm' || intent === 'jog');
    if (!this.online || !this.state || blocked) {
      this._notify((this.online && blocked ? power.label : '桥未连接') + '，未发送操作');
      onFailure?.();
      this._syncKnobState();
      return false;
    }
    const session = this.state.session;
    const cancelVersion = this.cancelVersion;
    const requestId = crypto.randomUUID();
    const jogRequest = jogRow ? { row: jogRow, settled: false } : null;
    if (jogRequest) {
      this.knobJogReceipts.set(requestId, jogRequest);
      if (this.knobJogReceipts.size > 20) this.knobJogReceipts.delete(this.knobJogReceipts.keys().next().value);
    }
    this.inFlightRequests += 1;
    try {
      this._syncKnobState();
      const response = await fetch('/api/intents', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-MCV-Token': this.state.csrf_token,
        },
        body: JSON.stringify({
          protocol: 'mcv-web-v1',
          request_id: requestId,
          intent,
          args,
        }),
      });
      const result = await response.json();
      if (!response.ok) {
        const error = new Error([result.error, result.message].filter(Boolean).join(' · ') || '请求失败');
        if (intent === 'jog' && args.direction === 'DOWN' && result.message) error.operatorMessage = result.message;
        throw error;
      }
      if (intent === 'arm' && this.state?.session === session && this.cancelVersion === cancelVersion) {
        this.jogSendPaused = false;
        this.declinedInFlight = false;
      }
      if (!this.disposed) await this.load();
      return true;
    } catch (error) {
      if (jogRequest?.settled) return true;
      this.knobJogReceipts.delete(requestId);
      this._notify(error.operatorMessage || error.message || '请求未完成');
      this._recordLog(`桥拒绝 (${intent})：${error.message || '未知错误'}`);
      // Restore before clearing sending, so settlement cannot flush another job
      // and replace the failed job's recovery identity.
      if (this.state?.session === session && this.cancelVersion === cancelVersion) onFailure?.();
      if (!this.disposed) await this.load();
      return false;
    } finally {
      this.inFlightRequests -= 1;
      this._syncKnobState();
    }
  }

  _setMarkup(host, html) {
    if (this.renderedSlots.get(host) === html) return;
    host.innerHTML = html;
    this.renderedSlots.set(host, html);
  }

  _renderControls() {
    const s = this.state || {};
    const power = motorPower(s, this.online);
    const snap = this.knob.data;
    const modeTag = this.root.querySelector('[data-mode-tag]');
    const connTag = this.root.querySelector('[data-conn-tag]');
    const invertTag = this.root.querySelector('[data-invert-tag]');

    if (modeTag) {
      modeTag.textContent = !this.state
        ? '未连接'
        : s.mode === 'real'
          ? 'REAL · 实机点动'
          : 'MOCK · 仿真模式 (测试页 allowMock=true)';
    }
    if (connTag) {
      connTag.textContent = this.online ? '本机在线' : '桥未连接';
    }
    if (invertTag) {
      invertTag.textContent = `invert=${snap.invert} (${snap.invert ? '顺时针=负向' : '顺时针=正向'})`;
    }

    const axesHost = this.root.querySelector('[data-axes]');
    if (axesHost) {
      this._setMarkup(axesHost, KNOB_AXES.map(axis => {
        const selected = axis === this.axis;
        return button(`${axis} 轴`, 'axis', { axis }, selected ? 'selected' : '', false)
          .replace(' type="button"', ` type="button" aria-pressed="${selected}"`);
      }).join(''));
    }

    const gearsHost = this.root.querySelector('[data-gears]');
    if (gearsHost) {
      const gears = gearsForAxis(this.axis, this._stepsPerMmXY);
      const selectedIdx = this.gearIndexByAxis[this.axis] ?? 0;
      this._setMarkup(gearsHost, gears.map((g, index) => {
        const selected = index === selectedIdx;
        return button(`${g.label} · ${g.detail}`, 'gear', { index }, selected ? 'selected' : '', false)
          .replace(' type="button"', ` type="button" aria-pressed="${selected}"`);
      }).join(''));
    }

    const actionsHost = this.root.querySelector('[data-bridge-actions]');
    if (actionsHost) {
      const offline = !this.online || !this.state;
      const busy = Boolean(s.busy || (this.embedded && this.sending));
      const blocked = offline || busy || this.contextBlocked;
      const stopped = Boolean(s.stopped);
      const posKnown = Boolean(s.position?.known);
      this._setMarkup(actionsHost, [
        button('人工归零', 'zero', {}, '', blocked),
        button('武装（持续）', 'arm', { mode: 'session' }, s.arm_mode === 'session' ? 'selected' : 'primary', blocked || stopped || !posKnown || s.armed || power.blocked, power.blocked ? power.label : ''),
        button('一次性武装', 'arm', {}, s.arm_mode === 'once' ? 'selected' : '', blocked || stopped || !posKnown || s.armed || power.blocked, power.blocked ? power.label : ''),
        button('解除武装', 'disarm', {}, '', offline || busy || !s.armed),
        button('复位', 'reset', {}, '', offline || busy || !stopped),
      ].join(''));
    }

    const readingsHost = this.root.querySelector('[data-readings]');
    if (readingsHost) {
      const p = s.position || {};
      const xyKnown = Boolean(p.known);
      const zKnown = xyKnown && Number.isInteger(p.z_steps) && Number.isFinite(p.z_mm);
      const cards = [
        {
          axis: 'X',
          mm: xyKnown ? `${(p.x_steps / this._stepsPerMmXY).toFixed(2)} mm` : '位置未知',
          steps: xyKnown ? `${p.x_steps} 步` : '—',
        },
        {
          axis: 'Y',
          mm: xyKnown ? `${(p.y_steps / this._stepsPerMmXY).toFixed(2)} mm` : '位置未知',
          steps: xyKnown ? `${p.y_steps} 步` : '—',
        },
        {
          axis: 'Z',
          mm: zKnown ? `${p.z_mm.toFixed(3)} mm` : '位置未知',
          steps: zKnown ? `${p.z_steps} 步 (0–20.00mm)` : '—',
        },
      ];
      this._setMarkup(readingsHost, cards.map(c => `
        <div class="knob-test-reading ${c.axis === this.axis ? 'is-selected' : ''}${this.embedded ? ' jog-console-reading' + (c.axis === 'Z' ? ' jog-console-z-reading' : '') : ''}" data-axis-reading="${c.axis}">
          <span class="muted">${c.axis} 轴</span>
          <strong>${e(c.mm)}</strong>
          <small class="muted">${e(c.steps)}</small>
        </div>
      `).join(''));
    }

    const statusGrid = this.root.querySelector('[data-status-grid]');
    if (statusGrid) {
      const { lower, upper } = snap.swallowedDetents;
      const boundary = snap.zBoundary === 'lower' ? '下限边 · 已吞 ' + lower + ' 格'
        : snap.zBoundary === 'upper' ? '上限边 · 已吞 ' + upper + ' 格'
          : '下限 ' + lower + ' 格 / 上限 ' + upper + ' 格';
      const items = [
        ['桥模式 (mode)', s.mode || '—'],
        ['武装 (armed)', s.armed ? 'true · 已武装' : 'false · 未 arm'],
        ['武装模式 (arm_mode)', s.arm_mode ?? 'null'],
        ['会话剩余 (arm_idle_remaining_s)', s.arm_mode === 'session' ? `持续武装 · 空闲剩余 ${s.arm_idle_remaining_s}s` : 'null'],
        ['待发状态', this.jogSendPaused ? '发送失败 · 待发已暂停' : '正常'],
        ['累计丢格', this.droppedDetents + ' 格'],
        ['计数边界 / 吞格', boundary],
        ['位置参考 (known)', s.position?.known ? 'true · 已知' : 'false · 未知'],
        ['急停/停止 (stopped)', s.stopped ? 'true · 急停触发中' : 'false · 正常'],
        ['忙状态 (busy)', s.busy ? 'true · 运动/确认中' : 'false · 空闲'],
        ['旋钮禁用态', snap.disabled ? snap.disabledReasonText : '可用 (就绪)'],
      ];
      const shown = this.embedded ? [
        ['武装状态', power.blocked ? '禁止武装' : s.armed ? (s.arm_mode === 'session' ? '持续武装' : '一次性武装') : '未武装'],
        ...(!power.blocked && s.arm_mode === 'session' ? [['空闲剩余', s.arm_idle_remaining_s + ' 秒']] : []),
        ['累计丢格', this.droppedDetents + ' 格'],
        ['计数边界 / 吞格', boundary],
      ] : items;
      this._setMarkup(statusGrid, shown.map(([k, v]) => `
        <div class="knob-test-status-item">
          <span class="muted">${e(k)}</span>
          <strong>${e(v)}</strong>
        </div>
      `).join(''));
    }

    this._renderLogs();
  }

  _renderLogs() {
    const host = this.root.querySelector('[data-intent-log]');
    if (!host) return;
    const bridgeLogs = (this.state?.logs || []).slice(-6).reverse().map(l => ({
      time: new Date((l.time || Date.now() / 1000) * 1000).toLocaleTimeString('zh-CN', { hour12: false }),
      text: l.operator_message || l.message,
      kind: '桥',
    }));
    const combined = [
      ...this.intentLog.slice(0, 8),
      ...bridgeLogs,
    ];
    host.innerHTML = combined.length
      ? combined.map(item => `<div class="knob-test-log-item"><strong>[${e(item.kind)}]</strong> ${e(item.time)} · ${e(item.text)}</div>`).join('')
      : '<p class="muted">暂无记录</p>';
  }

  _recordLog(text, kind = '旋钮') {
    const time = new Date().toLocaleTimeString('zh-CN', { hour12: false });
    const row = { kind, time, text };
    this.intentLog.unshift(row);
    this.intentLog = this.intentLog.slice(0, 20);
    this._renderLogs();
    return row;
  }

  _notify(message) {
    if (!this.disposed) this.notify?.(message);
  }

  load() {
    return this.reload?.();
  }
}
