import { button, escape as e, mount } from './components.js';
import { KNOB_AXES, TOUCH_KNOB_CONFIG, TouchKnobElement, gearsForAxis } from './touch-knob.js';

const STEPS_PER_MM_XY = 320;
const STEPS_PER_MM_Z = 1000;

function formatJog(job) {
  const sign = job.axis === 'Z' ? job.direction === 'UP' : (job.dx || job.dy) > 0;
  const gear = job.gearLabel.replace(/\s+/g, '');
  const detents = job.wholeDetents ? [job.wholeDetents + ' 格 × ' + gear] : [];
  if (job.partialDetentSteps) detents.push('1 格按 ' + job.partialDetentSteps + ' 步');
  const mm = (job.steps / (job.axis === 'Z' ? STEPS_PER_MM_Z : STEPS_PER_MM_XY)).toFixed(2);
  return job.axis + (sign ? '+' : '-') + ' · ' + detents.join(' + ') + ' = ' + job.steps + ' 步（' + mm + ' mm）';
}

class KnobTestPage {
  constructor(root) {
    this.root = root;
    this.modal = document.querySelector('#modal');
    this.toast = document.querySelector('#toast');

    this.state = null;
    this.online = false;
    this.axis = 'X';
    this.gearIndexByAxis = { X: 2, Y: 2, Z: 0 };
    this.confirmId = null;
    this.inFlightRequests = 0;
    this.jogSendPaused = false;
    this.declinedInFlight = false;
    this.intentLog = [];
    this.droppedDetents = 0;
    this.zReferenceKnown = false;
    this.knobJogReceipts = new Map();

    this._renderLayout();
    this.knob = this.root.querySelector('mcv-touch-knob');
    this._bindEvents();
    this._startConnection();
    this.clockTimer = setInterval(() => this._updateDeadlines(), 250);
  }

  get sending() {
    return this.inFlightRequests > 0;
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

    this.knob.addEventListener('knob-jog', async event => {
      const job = event.detail;
      const row = this._recordLog(formatJog(job));
      if (job.droppedDetents > 0) {
        this.droppedDetents += job.droppedDetents;
        this._recordLog('本轮共 ' + job.mergedDetents + ' 格，超封顶 ' + job.droppedDetents + ' 格未执行');
      }
      this.declinedInFlight = false;
      await this.send(job.bridgeIntent, { ...job.bridgeArgs, source: 'knob' }, {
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

    if (action === 'stop') {
      this.declinedInFlight = true;
      this.jogSendPaused = false;
      this.knob.clearQueue();
      await this.send('stop', {});
      return;
    }

    if (action === 'reset') {
      this.declinedInFlight = true;
      this.jogSendPaused = false;
      this.knob.clearQueue();
      await this.send('reset', {});
      return;
    }

    if (action === 'disarm') {
      this.declinedInFlight = true;
      this.jogSendPaused = false;
      this.knob.clearQueue();
      await this.send('disarm', {});
      return;
    }

    if (action === 'confirm') {
      if (args.answer === false) {
        this.declinedInFlight = true;
        this.jogSendPaused = false;
        this.knob.clearQueue();
      }
      await this.send('confirm', args);
      return;
    }

    await this.send(action, args);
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
    const previous = this.state;
    if (previous?.session === nextState.session && previous.revision > nextState.revision) {
      return;
    }
    if (previous && previous.session !== nextState.session) {
      this.declinedInFlight = true;
      this.jogSendPaused = false;
      this.knob.clearQueue();
      this.knobJogReceipts.clear();
      this.zReferenceKnown = false;
    }
    this.zReferenceKnown = Boolean(nextState.position?.known && (Number.isInteger(nextState.position.z_steps)
      || (nextState.busy && this.zReferenceKnown)));
    this._applyKnobReceipts(nextState.logs || []);
    this.state = nextState;
    this.online = true;

    this._syncKnobState();
    this._renderControls();
    this._renderConfirmation();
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
    }
  }

  _positionKnownForAxis(s) {
    if (!s?.position?.known) return false;
    if (this.axis === 'Z') {
      return Number.isInteger(s.position.z_steps);
    }
    return true;
  }

  _syncKnobState() {
    const s = this.state;
    const online = this.online && Boolean(s);
    const mode = online ? s.mode : 'offline';
    const allowMock = online && s.mode === 'mock';
    this.knob.data = {
      axis: this.axis,
      gearIndex: this.gearIndexByAxis[this.axis] ?? 0,
      armed: online ? Boolean(s.armed) : false,
      arm_mode: online ? s.arm_mode ?? null : null,
      paused: this.jogSendPaused,
      mode,
      allowMock,
      positionKnown: online ? this._positionKnownForAxis(s) : false,
      zSteps: online ? s.position?.z_steps ?? null : null,
      // During a session Z readback is hidden until the worker settles. Only buffer detents.
      queueWhilePositionPending: online && s.busy && s.armed && s.arm_mode === 'session'
        && s.position?.known && this.zReferenceKnown,
      estop: online ? Boolean(s.stopped) : false,
      busy: online ? Boolean(s.busy || this.sending) : false,
    };
  }

  async send(intent, args = {}, { onFailure = null, jogRow = null } = {}) {
    if (!this.online || !this.state) {
      this._notify('桥未连接，未发送操作');
      onFailure?.();
      this._syncKnobState();
      return false;
    }
    const session = this.state.session;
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
        throw new Error([result.error, result.message].filter(Boolean).join(' · ') || '请求失败');
      }
      if (intent === 'arm' && this.state.session === session) {
        this.jogSendPaused = false;
        this.declinedInFlight = false;
      }
      await this.load();
      return true;
    } catch (error) {
      if (jogRequest?.settled) return true;
      this.knobJogReceipts.delete(requestId);
      this._notify(error.message || '请求未完成');
      this._recordLog(`桥拒绝 (${intent})：${error.message || '未知错误'}`);
      // Restore before clearing sending, so settlement cannot flush another job
      // and replace the failed job's recovery identity.
      if (this.state?.session === session) onFailure?.();
      await this.load();
      return false;
    } finally {
      this.inFlightRequests -= 1;
      this._syncKnobState();
    }
  }

  _renderControls() {
    const s = this.state || {};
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
      axesHost.innerHTML = KNOB_AXES.map(axis => {
        const selected = axis === this.axis;
        return button(`${axis} 轴`, 'axis', { axis }, selected ? 'selected' : '', false)
          .replace(' type="button"', ` type="button" aria-pressed="${selected}"`);
      }).join('');
    }

    const gearsHost = this.root.querySelector('[data-gears]');
    if (gearsHost) {
      const gears = gearsForAxis(this.axis);
      const selectedIdx = this.gearIndexByAxis[this.axis] ?? 0;
      gearsHost.innerHTML = gears.map((g, index) => {
        const selected = index === selectedIdx;
        return button(`${g.label} · ${g.detail}`, 'gear', { index }, selected ? 'selected' : '', false)
          .replace(' type="button"', ` type="button" aria-pressed="${selected}"`);
      }).join('');
    }

    const actionsHost = this.root.querySelector('[data-bridge-actions]');
    if (actionsHost) {
      const offline = !this.online || !this.state;
      const busy = Boolean(s.busy);
      const stopped = Boolean(s.stopped);
      const posKnown = Boolean(s.position?.known);
      actionsHost.innerHTML = [
        button('人工归零', 'zero', {}, '', offline || busy),
        button('武装（持续）', 'arm', { mode: 'session' }, s.arm_mode === 'session' ? 'selected' : 'primary', offline || busy || stopped || !posKnown || s.armed),
        button('一次性武装', 'arm', {}, s.arm_mode === 'once' ? 'selected' : '', offline || busy || stopped || !posKnown || s.armed),
        button('解除武装', 'disarm', {}, '', offline || busy || !s.armed),
        button('复位', 'reset', {}, '', offline || busy || !stopped),
      ].join('');
    }

    const readingsHost = this.root.querySelector('[data-readings]');
    if (readingsHost) {
      const p = s.position || {};
      const xyKnown = Boolean(p.known);
      const zKnown = xyKnown && Number.isInteger(p.z_steps) && Number.isFinite(p.z_mm);
      const cards = [
        {
          axis: 'X',
          mm: xyKnown ? `${(p.x_steps / STEPS_PER_MM_XY).toFixed(2)} mm` : '位置未知',
          steps: xyKnown ? `${p.x_steps} 步` : '—',
        },
        {
          axis: 'Y',
          mm: xyKnown ? `${(p.y_steps / STEPS_PER_MM_XY).toFixed(2)} mm` : '位置未知',
          steps: xyKnown ? `${p.y_steps} 步` : '—',
        },
        {
          axis: 'Z',
          mm: zKnown ? `${p.z_mm.toFixed(3)} mm` : '位置未知',
          steps: zKnown ? `${p.z_steps} 步 (0–20.00mm)` : '—',
        },
      ];
      readingsHost.innerHTML = cards.map(c => `
        <div class="knob-test-reading ${c.axis === this.axis ? 'is-selected' : ''}" data-axis-reading="${c.axis}">
          <span class="muted">${c.axis} 轴</span>
          <strong>${e(c.mm)}</strong>
          <small class="muted">${e(c.steps)}</small>
        </div>
      `).join('');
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
      statusGrid.innerHTML = items.map(([k, v]) => `
        <div class="knob-test-status-item">
          <span class="muted">${e(k)}</span>
          <strong>${e(v)}</strong>
        </div>
      `).join('');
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

  _recordLog(text) {
    const time = new Date().toLocaleTimeString('zh-CN', { hour12: false });
    const row = { kind: '旋钮', time, text };
    this.intentLog.unshift(row);
    this.intentLog = this.intentLog.slice(0, 20);
    this._renderLogs();
    return row;
  }

  _notify(message) {
    clearTimeout(this.toastTimer);
    this.toast.replaceChildren();
    mount(this.toast, 'mcv-toast', { message });
    this.toastTimer = setTimeout(() => this.toast.replaceChildren(), 4000);
  }
}

window.knobTestApp = new KnobTestPage(document.querySelector('#knob-test-app'));
