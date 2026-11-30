import test from 'node:test';
import assert from 'node:assert/strict';

// Minimal DOM shim for testing <mcv-touch-knob> without browser dependencies.
class MiniNode extends EventTarget {
  constructor(tagName = 'div') {
    super();
    this.tagName = tagName.toUpperCase();
    this.children = [];
    this.attributes = new Map();
    this.dataset = {};
    this.style = {};
    this.hidden = false;
    this.textContent = '';
    this._classSet = new Set();
    this.classList = {
      add: (...names) => names.forEach(n => this._classSet.add(n)),
      remove: (...names) => names.forEach(n => this._classSet.delete(n)),
      toggle: (n, force) => {
        if (force === undefined) {
          if (this._classSet.has(n)) this._classSet.delete(n);
          else this._classSet.add(n);
        } else if (force) this._classSet.add(n);
        else this._classSet.delete(n);
      },
      contains: n => this._classSet.has(n),
    };
  }
  set className(val) {
    this._classSet = new Set(String(val || '').split(/\s+/).filter(Boolean));
  }
  get className() {
    return [...this._classSet].join(' ');
  }
  setAttribute(k, v) {
    this.attributes.set(k, String(v));
  }
  getAttribute(k) {
    return this.attributes.has(k) ? this.attributes.get(k) : null;
  }
  hasAttribute(k) {
    return this.attributes.has(k);
  }
  removeAttribute(k) {
    this.attributes.delete(k);
  }
  getBoundingClientRect() {
    return { left: 0, top: 0, width: 240, height: 240 };
  }
  focus() {}
  setPointerCapture() {}
  releasePointerCapture() {}
}

class MiniHTMLElement extends MiniNode {
  constructor() {
    super('mcv-touch-knob');
    this._innerHTML = '';
    this._nodesBySelector = new Map();
  }
  set innerHTML(html) {
    this._innerHTML = html;
    const dial = new MiniNode('div');
    dial.className = 'knob-dial';
    const rotor = new MiniNode('div');
    const axisBadge = new MiniNode('span');
    const gearBadge = new MiniNode('span');
    const boostBadge = new MiniNode('span');
    const capAxis = new MiniNode('strong');
    const capStep = new MiniNode('small');
    const dirHint = new MiniNode('div');
    const queueBar = new MiniNode('div');
    const reasonBanner = new MiniNode('div');
    this._nodesBySelector = new Map([
      ['.knob-dial', dial],
      ['[data-knob-rotor]', rotor],
      ['[data-knob-axis]', axisBadge],
      ['[data-knob-gear]', gearBadge],
      ['[data-knob-boost]', boostBadge],
      ['[data-knob-cap-axis]', capAxis],
      ['[data-knob-cap-step]', capStep],
      ['[data-knob-dir-hint]', dirHint],
      ['[data-knob-queue]', queueBar],
      ['[data-knob-reason]', reasonBanner],
    ]);
  }
  get innerHTML() {
    return this._innerHTML;
  }
  querySelector(selector) {
    return this._nodesBySelector.get(selector) || null;
  }
}

const registry = new Map();
globalThis.HTMLElement = MiniHTMLElement;
globalThis.customElements = {
  define: (name, ctor) => registry.set(name, ctor),
  get: name => registry.get(name),
};
if (!globalThis.CustomEvent) {
  globalThis.CustomEvent = class CustomEvent extends Event {
    constructor(type, init = {}) {
      super(type, init);
      this.detail = init.detail;
    }
  };
}

const { TOUCH_KNOB_CONFIG, TouchKnobController, TouchKnobElement } = await import('../touch-knob.js');

function readyState(overrides = {}) {
  return {
    axis: 'X',
    gearIndex: 2, // 1 mm · 320 步
    armed: true,
    mode: 'real',
    positionKnown: true,
    estop: false,
    busy: false,
    ...overrides,
  };
}

function makePointerEvent(type, x, y, pointerId = 1) {
  const ev = new Event(type);
  ev.button = 0;
  ev.pointerType = 'touch';
  ev.pointerId = pointerId;
  ev.clientX = x;
  ev.clientY = y;
  ev.preventDefault = () => {};
  return ev;
}

function makeWheelEvent(deltaY, deltaX = 0, deltaMode = 0) {
  const ev = new Event('wheel');
  ev.deltaX = deltaX;
  ev.deltaY = deltaY;
  ev.deltaMode = deltaMode;
  ev.preventDefault = () => {};
  return ev;
}

function makeKeyEvent(key) {
  const ev = new Event('keydown');
  ev.key = key;
  ev.preventDefault = () => {};
  return ev;
}

test('6.1.1 格 → 意图映射：顺/逆时针与三种输入（拖动/滚轮/方向键）一致，且覆盖 X/Y/Z 与 invert 开关', () => {
  const KnobEl = registry.get('mcv-touch-knob');
  assert.ok(KnobEl, 'mcv-touch-knob must be registered');

  const knob = new KnobEl();
  const emitted = [];
  knob.addEventListener('knob-jog', e => emitted.push(e.detail));
  knob.connectedCallback();
  knob.data = readyState({ axis: 'X', gearIndex: 2 }); // 320 步

  const dial = knob.querySelector('.knob-dial');

  // 1) 触摸拖动旋转：从 12 点 (120, 40) 顺时针拖到 +20° (约 147.36, 44.82)，跨过 1 格 (15°)
  const r = 80;
  const cx = 120;
  const cy = 120;
  const ptAtDeg = deg => {
    const rad = (deg * Math.PI) / 180;
    return [cx + r * Math.cos(rad), cy + r * Math.sin(rad)];
  };
  const [sx, sy] = ptAtDeg(-90);
  const [mx1, my1] = ptAtDeg(-70); // +20° 顺时针
  dial.dispatchEvent(makePointerEvent('pointerdown', sx, sy));
  dial.dispatchEvent(makePointerEvent('pointermove', mx1, my1));
  dial.dispatchEvent(makePointerEvent('pointerup', mx1, my1));

  assert.equal(emitted.length, 1);
  assert.deepEqual(emitted[0].bridgeArgs, { dx: 1, dy: 0, steps: 320 });
  assert.equal(emitted[0].source, 'drag');

  // 拖动逆时针一格 (-20°)
  const [mx2, my2] = ptAtDeg(-110);
  dial.dispatchEvent(makePointerEvent('pointerdown', sx, sy));
  dial.dispatchEvent(makePointerEvent('pointermove', mx2, my2));
  dial.dispatchEvent(makePointerEvent('pointerup', mx2, my2));

  assert.equal(emitted.length, 2);
  assert.deepEqual(emitted[1].bridgeArgs, { dx: -1, dy: 0, steps: 320 });
  assert.equal(emitted[1].source, 'drag');

  // 2) 鼠标滚轮：向上 (-100) 为顺时针正向，向下 (+100) 为逆时针负向
  dial.dispatchEvent(makeWheelEvent(-100));
  dial.dispatchEvent(makeWheelEvent(100));
  assert.equal(emitted.length, 4);
  assert.deepEqual(emitted[2].bridgeArgs, { dx: 1, dy: 0, steps: 320 });
  assert.equal(emitted[2].source, 'wheel');
  assert.deepEqual(emitted[3].bridgeArgs, { dx: -1, dy: 0, steps: 320 });
  assert.equal(emitted[3].source, 'wheel');

  // 3) 键盘方向键：ArrowRight/ArrowUp 顺时针正向，ArrowLeft/ArrowDown 逆时针负向
  dial.dispatchEvent(makeKeyEvent('ArrowRight'));
  dial.dispatchEvent(makeKeyEvent('ArrowLeft'));
  assert.equal(emitted.length, 6);
  assert.deepEqual(emitted[4].bridgeArgs, { dx: 1, dy: 0, steps: 320 });
  assert.equal(emitted[4].source, 'keyboard');
  assert.deepEqual(emitted[5].bridgeArgs, { dx: -1, dy: 0, steps: 320 });
  assert.equal(emitted[5].source, 'keyboard');

  // 4) Y 轴与 Z 轴映射验证
  knob.data = { axis: 'Y', gearIndex: 1 }; // 160 步
  dial.dispatchEvent(makeKeyEvent('ArrowUp'));
  dial.dispatchEvent(makeKeyEvent('ArrowDown'));
  assert.deepEqual(emitted[6].bridgeArgs, { dx: 0, dy: 1, steps: 160 });
  assert.deepEqual(emitted[7].bridgeArgs, { dx: 0, dy: -1, steps: 160 });

  knob.data = { axis: 'Z', gearIndex: 0 }; // 10 步
  dial.dispatchEvent(makeWheelEvent(-100));
  dial.dispatchEvent(makeWheelEvent(100));
  assert.deepEqual(emitted[8].bridgeArgs, { direction: 'UP', steps: 10 });
  assert.deepEqual(emitted[9].bridgeArgs, { direction: 'DOWN', steps: 10 });

  // 5) invert 配置开关反转方向
  knob.data = { axis: 'X', gearIndex: 2, invert: true };
  dial.dispatchEvent(makeKeyEvent('ArrowRight')); // 顺时针在 invert=true 下变负向
  dial.dispatchEvent(makeKeyEvent('ArrowLeft'));  // 逆时针在 invert=true 下变正向
  assert.deepEqual(emitted[10].bridgeArgs, { dx: -1, dy: 0, steps: 320 });
  assert.deepEqual(emitted[11].bridgeArgs, { dx: 1, dy: 0, steps: 320 });
  assert.equal(knob.dataset.invert, 'true');

  knob.disconnectedCallback();
});

test('6.1.2 队列封顶：运动忙时合并为最多 1 笔，封顶为 4 倍有效档位并服从轴上限', () => {
  let now = 1000;
  const emitted = [];
  const ctrl = new TouchKnobController({
    now: () => now,
    onJog: j => emitted.push(j),
  });
  ctrl.setState(readyState({ axis: 'X', gearIndex: 2, busy: false })); // 320 步

  // 先发出一笔在途
  ctrl.stepDetent(1, now, 'drag');
  assert.equal(emitted.length, 1);

  // 运动进入忙状态（模拟桥消费了单次 arm 并置 busy=true）
  ctrl.setState({ busy: true, armed: false });

  // 慢速连转 5 格（间隔 > fastIntervalMs，不触发快转升档）
  for (let i = 1; i <= 5; i++) {
    now += 400;
    ctrl.stepDetent(1, now, i % 2 === 0 ? 'wheel' : 'drag');
  }
  assert.equal(emitted.length, 1, '运动忙时不许并发发出');
  const snap = ctrl.getSnapshot();
  assert.equal(snap.pendingJobs, 1, '待发最多攒 1 笔');
  assert.equal(snap.pendingCount, 5);
  assert.equal(snap.pendingCappedSteps, 1280);

  // 当前笔落定（busy: false 且 armed: true）
  now += 400;
  ctrl.setState({ busy: false, armed: true });
  assert.equal(emitted.length, 2, '落定后只合并发出 1 笔');
  assert.deepEqual(emitted[1].bridgeArgs, { dx: 1, dy: 0, steps: 1280 });
  assert.equal(emitted[1].mergedDetents, 5);
  assert.equal(ctrl.getSnapshot().pendingCount, 0);
});

test('6.1.3 反向清队列：正向攒量后反向转，未发量立即清零，落定不发出旧方向', () => {
  let now = 1000;
  const emitted = [];
  const ctrl = new TouchKnobController({
    now: () => now,
    onJog: j => emitted.push(j),
  });
  ctrl.setState(readyState({ axis: 'Y', gearIndex: 2, busy: true }));

  ctrl.stepDetent(1, now, 'drag');
  now += 400;
  ctrl.stepDetent(1, now, 'drag');
  now += 400;
  ctrl.stepDetent(1, now, 'drag');
  assert.equal(ctrl.getSnapshot().pendingCount, 3);
  assert.equal(ctrl.getSnapshot().pendingDirection, 1);

  // 反向转一格：立即清掉未发队列，不抵扣
  now += 400;
  ctrl.stepDetent(-1, now, 'drag');
  assert.equal(ctrl.getSnapshot().pendingCount, 0);
  assert.equal(ctrl.getSnapshot().pendingJobs, 0);

  // 运动落定后，不得发出任何旧方向（+Y）或未授权新方向笔
  now += 400;
  ctrl.setState({ busy: false, armed: true });
  assert.equal(emitted.length, 0);
});

test('6.1.4 快转升档与回落：同向快转升一档（封顶最大档）、慢转回落、已发出笔不变', () => {
  let now = 1000;
  const emitted = [];
  const ctrl = new TouchKnobController({
    now: () => now,
    onJog: j => emitted.push(j),
  });
  ctrl.setState(readyState({ axis: 'X', gearIndex: 2 })); // 所选档 320 步，上一档最大档 1600 步

  // 第 1 格（起始格）：使用所选档 320 步
  ctrl.stepDetent(1, now, 'drag');
  assert.equal(emitted[0].steps, 320);
  assert.equal(emitted[0].boosted, false);

  // 第 2 格（间隔 120ms <= fastIntervalMs=220ms）：触发升档 -> 1600 步
  now += 120;
  ctrl.stepDetent(1, now, 'drag');
  assert.equal(emitted[1].steps, 1600);
  assert.equal(emitted[1].boosted, true);
  // 已发出的第 0 笔步数不得被改变
  assert.equal(emitted[0].steps, 320);

  // 继续快转：仍封顶在最大档 1600 步，不会越过档位表
  now += 100;
  ctrl.stepDetent(1, now, 'drag');
  assert.equal(emitted[2].steps, 1600);

  // 慢转（间隔 350ms > fastIntervalMs）：回落到用户所选档 320 步
  now += 350;
  ctrl.stepDetent(1, now, 'drag');
  assert.equal(emitted[3].steps, 320);
  assert.equal(emitted[3].boosted, false);

  // 验证用户本身已选最大档（index 3 = 1600）时快转仍封顶在最大档 1600
  ctrl.setState({ gearIndex: 3 });
  now += 80;
  ctrl.stepDetent(1, now, 'drag');
  now += 80;
  ctrl.stepDetent(1, now, 'drag');
  assert.equal(emitted[4].steps, 1600);
  assert.equal(emitted[5].steps, 1600);

  // 忙时快转 3 格合并为 3 × 升档后档位（1600），在 6400 步上限内
  ctrl.setState({ gearIndex: 2, busy: true });
  now += 80;
  ctrl.stepDetent(1, now, 'wheel');
  now += 80;
  ctrl.stepDetent(1, now, 'wheel');
  now += 80;
  ctrl.stepDetent(1, now, 'wheel');
  ctrl.setState({ busy: false, armed: true });
  assert.equal(emitted[6].steps, 4800);
  assert.equal(emitted[6].mergedDetents, 3);
});

test('6.1.5 四种禁用态：未 arm / 非 real / 位置未知 / 急停触发中，零发出且视觉态明确', () => {
  const KnobEl = registry.get('mcv-touch-knob');
  const cases = [
    { name: '未 arm', state: readyState({ armed: false }), expectedCode: 'NOT_ARMED' },
    { name: '非 real 模式 (mock 未放行)', state: readyState({ mode: 'mock' }), expectedCode: 'MODE_DISABLED' },
    { name: '非 real 模式 (connect_only)', state: readyState({ mode: 'connect_only' }), expectedCode: 'MODE_DISABLED' },
    { name: '位置未知', state: readyState({ positionKnown: false }), expectedCode: 'POSITION_UNKNOWN' },
    { name: '急停触发中', state: readyState({ estop: true }), expectedCode: 'ESTOP' },
  ];

  for (const item of cases) {
    const knob = new KnobEl();
    const emitted = [];
    knob.addEventListener('knob-jog', e => emitted.push(e.detail));
    knob.connectedCallback();
    knob.data = item.state;

    const dial = knob.querySelector('.knob-dial');
    // 三种输入全部尝试一遍
    dial.dispatchEvent(makePointerEvent('pointerdown', 120, 40));
    dial.dispatchEvent(makePointerEvent('pointermove', 200, 120));
    dial.dispatchEvent(makePointerEvent('pointerup', 200, 120));
    dial.dispatchEvent(makeWheelEvent(-200));
    dial.dispatchEvent(makeKeyEvent('ArrowRight'));

    assert.equal(emitted.length, 0, `${item.name} 必须零发出`);
    assert.equal(knob.hasPending(), false, `${item.name} 不得排队`);
    assert.equal(knob.classList.contains('is-disabled'), true, `${item.name} 必须含 is-disabled 类`);
    assert.equal(knob.hasAttribute('disabled'), true, `${item.name} 必须有 disabled 属性`);
    assert.equal(knob.dataset.disabled, 'true');
    assert.equal(dial.getAttribute('aria-disabled'), 'true');
    assert.ok(
      knob.dataset.disabledReason.includes(item.expectedCode),
      `${item.name} 禁用原因应包含 ${item.expectedCode}，实际为 ${knob.dataset.disabledReason}`,
    );
    knob.disconnectedCallback();
  }

  // 额外验证：未 arm 且 busy=true 依然视为未 arm 禁用
  const ctrl = new TouchKnobController({ onJog: () => assert.fail('must not emit') });
  ctrl.setState(readyState({ armed: false, busy: true }));
  assert.equal(ctrl.isDisabled(), true);
  assert.equal(ctrl.stepDetent(1, 1000, 'drag'), null);
  assert.equal(ctrl.hasPending(), false);
});

test('6.1.6 切轴清队列：攒量后切轴，未发量立即清零，新轴从零计数', () => {
  let now = 1000;
  const emitted = [];
  const ctrl = new TouchKnobController({
    now: () => now,
    onJog: j => emitted.push(j),
  });
  ctrl.setState(readyState({ axis: 'X', gearIndex: 2, busy: true }));

  ctrl.stepDetent(1, now, 'drag');
  now += 400;
  ctrl.stepDetent(1, now, 'drag');
  assert.equal(ctrl.getSnapshot().pendingCount, 2);

  // 切换到 Z 轴：队列必须立即清零
  ctrl.setAxis('Z');
  assert.equal(ctrl.getSnapshot().axis, 'Z');
  assert.equal(ctrl.getSnapshot().pendingCount, 0);
  assert.equal(ctrl.getSnapshot().pendingJobs, 0);

  // 落定后不得发出旧轴 X 的任何笔
  now += 400;
  ctrl.setState({ busy: false, armed: true });
  assert.equal(emitted.length, 0);

  // 新轴 Z 从零计数并正常发出 Z 意图
  now += 400;
  ctrl.stepDetent(1, now, 'wheel');
  assert.equal(emitted.length, 1);
  assert.deepEqual(emitted[0].bridgeArgs, { direction: 'UP', steps: 10 });
});

test('默认配置检查：invert 默认 false，快转阈值暴露在 TOUCH_KNOB_CONFIG', () => {
  assert.equal(TOUCH_KNOB_CONFIG.invert, false);
  assert.equal(typeof TOUCH_KNOB_CONFIG.fastIntervalMs, 'number');
  assert.equal(typeof TOUCH_KNOB_CONFIG.fastStreakThreshold, 'number');
  assert.equal(TOUCH_KNOB_CONFIG.allowMock, false);
});

test('合并封顶三例：1000×8→4000、Z5000×3→10000、XY1600×8→6400，展示与发出一致', () => {
  for (const { axis, gearValue, count, expected } of [
    { axis: 'Z', gearValue: 1000, count: 8, expected: 4000 },
    { axis: 'Z', gearValue: 5000, count: 3, expected: 10000 },
    { axis: 'X', gearValue: 1600, count: 8, expected: 6400 },
  ]) {
    const emitted = [];
    const knob = new TouchKnobElement();
    knob.addEventListener('knob-jog', event => emitted.push(event.detail));
    knob.connectedCallback();
    knob.data = readyState({ axis, gearIndex: gearValue === 1000 ? 2 : 3, busy: true, arm_mode: 'session' });
    // 400ms 间隔避免快转，严格检查所选有效档位与合并格数。
    for (let i = 0; i < count; i++) knob.controller.stepDetent(1, 1000 + i * 400, 'wheel');
    assert.equal(knob.data.pendingCount, count);
    assert.equal(knob.data.pendingCappedSteps, expected);
    assert.match(knob.querySelector('[data-knob-queue]').textContent, new RegExp(`封顶 ${expected} 步`));
    knob.data = { busy: false };
    assert.equal(emitted.length, 1);
    assert.equal(emitted[0].steps, expected);
    assert.equal(emitted[0].mergedDetents, count);
    assert.equal(knob.data.pendingCount, 0);
    knob.disconnectedCallback();
  }
});

test('restoreLastEmitted 恢复方向与完整格数且仅恢复一次；同向待发叠加', () => {
  const emitted = [];
  const ctrl = new TouchKnobController({ onJog: job => emitted.push(job) });
  assert.equal(ctrl.restoreLastEmitted(), false);
  ctrl.setState(readyState({ axis: 'Y', gearIndex: 3, arm_mode: 'session', busy: true }));
  for (let i = 0; i < 8; i++) ctrl.stepDetent(-1, 1000 + i * 400, 'drag');
  ctrl.setState({ busy: false });
  assert.equal(emitted[0].steps, 6400);
  assert.equal(emitted[0].mergedDetents, 8);
  ctrl.setState({ busy: true });
  ctrl.stepDetent(-1, 5000, 'wheel');
  ctrl.stepDetent(-1, 5400, 'wheel');
  assert.equal(ctrl.restoreLastEmitted(), true);
  assert.equal(ctrl.getSnapshot().pendingCount, 10);
  assert.equal(ctrl.getSnapshot().pendingDirection, -1);
  assert.equal(emitted.length, 1, '恢复只放回待发，不能在错误回调内发送');
  assert.equal(ctrl.restoreLastEmitted(), false, '不能重复恢复同一笔');
});

test('restoreLastEmitted 遇反向已有待发返回 false；显式取消和切轴使旧笔不可恢复', () => {
  const ctrl = new TouchKnobController();
  ctrl.setState(readyState({ arm_mode: 'session' }));
  ctrl.stepDetent(1, 1000, 'drag');
  ctrl.setState({ busy: true });
  ctrl.stepDetent(-1, 1400, 'wheel');
  assert.equal(ctrl.restoreLastEmitted(), false);
  assert.equal(ctrl.getSnapshot().pendingCount, 1);
  assert.equal(ctrl.getSnapshot().pendingDirection, -1);

  ctrl.clearQueue();
  ctrl.setState({ busy: false });
  ctrl.stepDetent(1, 1800, 'drag');
  ctrl.clearQueue();
  assert.equal(ctrl.restoreLastEmitted(), false, '取消后晚到的失败不能复活旧笔');
  ctrl.stepDetent(1, 2200, 'drag');
  ctrl.setAxis('Z');
  assert.equal(ctrl.restoreLastEmitted(), false, '切轴后不能恢复旧轴意图');
});

test('桥失败状态先到仍可恢复最近发出笔，并保持该笔快转档位的待发显示', () => {
  const emitted = [];
  const ctrl = new TouchKnobController({ onJog: job => emitted.push(job) });
  ctrl.setState(readyState({ arm_mode: 'session' }));
  ctrl.stepDetent(1, 1000, 'drag');
  ctrl.stepDetent(1, 1100, 'drag');
  assert.equal(emitted[1].steps, 1600);
  ctrl.setState({ busy: true });
  ctrl.stepDetent(1, 1200, 'drag');
  ctrl.setState({ busy: false, armed: false, arm_mode: null, positionKnown: false });
  ctrl.setState({ busy: false, armed: false, arm_mode: null });
  assert.equal(ctrl.getSnapshot().pendingCount, 0);
  assert.equal(ctrl.getSnapshot().boosted, false);
  assert.equal(ctrl.restoreLastEmitted(), true, '自动清待发不能先销毁上层尚未处理的失败笔');
  assert.equal(ctrl.getSnapshot().pendingCount, 1);
  assert.equal(ctrl.getSnapshot().pendingCappedSteps, 1600, '恢复笔采用保留的 boosted，与实际重发一致');
  ctrl.setState({ armed: true, arm_mode: 'session', positionKnown: true });
  assert.equal(emitted[2].steps, 1600);
});

test('一次性武装 busy 落定保留 awaitingReArm；明确 false/null 稳定空闲才清队列', () => {
  const emitted = [];
  const ctrl = new TouchKnobController({ onJog: job => emitted.push(job) });
  ctrl.setState(readyState({ arm_mode: 'once', busy: true }));
  ctrl.stepDetent(1, 1000, 'drag');
  ctrl.setState({ busy: false, armed: false, arm_mode: null });
  assert.equal(ctrl.getSnapshot().pendingCount, 1);
  assert.equal(ctrl.getSnapshot().awaitingReArm, true);
  assert.equal(emitted.length, 0);
  ctrl.setState({ busy: false, armed: false, arm_mode: 'session' });
  assert.equal(ctrl.getSnapshot().pendingCount, 1, '非空 arm_mode 不能被当作明确解除武装');
  ctrl.setState({ busy: false, armed: false, arm_mode: null });
  assert.equal(ctrl.getSnapshot().pendingCount, 0);
});

test('hard safety block 在已武装或 busy 落定窗口保留待发但零发出', () => {
  for (const block of [{ estop: true }, { positionKnown: false }, { mode: 'offline' }]) {
    const emitted = [];
    const ctrl = new TouchKnobController({ onJog: job => emitted.push(job) });
    ctrl.setState(readyState({ arm_mode: 'session', busy: true }));
    ctrl.stepDetent(1, 1000, 'wheel');
    ctrl.setState({ busy: false, ...block });
    assert.equal(ctrl.getSnapshot().pendingCount, 1);
    assert.equal(ctrl.isDisabled(), true);
    assert.equal(ctrl.stepDetent(1, 1400, 'wheel'), null);
    assert.equal(emitted.length, 0);
    ctrl.setState({ busy: false, armed: false, arm_mode: null });
    assert.equal(ctrl.getSnapshot().pendingCount, 0);
  }
});

test('发送失败暂停保留恢复量与真实武装状态；人工重新武装解除暂停后才发出', () => {
  const emitted = [];
  const knob = new TouchKnobElement();
  knob.addEventListener('knob-jog', event => emitted.push(event.detail));
  knob.connectedCallback();
  knob.data = readyState({ arm_mode: 'session' });
  knob.controller.stepDetent(-1, 1000, 'keyboard');
  knob.data = { busy: true, paused: true };
  assert.equal(knob.restoreLastEmitted(), true);
  knob.data = { busy: false };
  assert.equal(knob.data.armed, true, '暂停不伪造桥的 armed');
  assert.equal(knob.data.busy, false, '暂停不伪造桥的 busy');
  assert.equal(knob.data.pendingCount, 1);
  assert.ok(knob.data.disabledReasons.some(reason => reason.code === 'SEND_PAUSED'));
  knob.data = { armed: false, arm_mode: null };
  knob.data = { armed: false, arm_mode: null };
  assert.equal(knob.data.pendingCount, 1, '失败暂停时轮询不能清掉恢复量');
  assert.equal(emitted.length, 1);
  knob.data = { armed: true, arm_mode: 'session', paused: false };
  assert.equal(emitted.length, 2);
  assert.deepEqual(emitted[1].bridgeArgs, { dx: -1, dy: 0, steps: 320 });
  assert.equal(knob.data.pendingCount, 0);
  knob.disconnectedCallback();
});

test('Z 到边只吞向外格，反向照发，重复到边按两端分别累计', () => {
  const emitted = [];
  const ctrl = new TouchKnobController({ onJog: job => emitted.push(job) });
  ctrl.setState(readyState({ axis: 'Z', gearIndex: 0, zSteps: 0, arm_mode: 'session' }));
  assert.equal(ctrl.getSnapshot().zBoundary, 'lower');
  ctrl.stepDetent(-1, 1000, 'keyboard');
  ctrl.stepDetent(-1, 1500, 'keyboard');
  assert.deepEqual(ctrl.getSnapshot().swallowedDetents, { lower: 2, upper: 0 });
  assert.equal(emitted.length, 0);
  ctrl.stepDetent(1, 2000, 'keyboard');
  assert.deepEqual(emitted[0].bridgeArgs, { direction: 'UP', steps: 10 });

  // Invert maps a positive raw detent to DOWN, so a negative raw detent is outward here.
  ctrl.setState({ zSteps: 20000, invert: true });
  assert.equal(ctrl.getSnapshot().zBoundary, 'upper');
  ctrl.stepDetent(-1, 2500, 'keyboard');
  assert.deepEqual(ctrl.getSnapshot().swallowedDetents, { lower: 2, upper: 1 });
  assert.equal(emitted.length, 1);
  ctrl.stepDetent(1, 3000, 'keyboard');
  assert.deepEqual(emitted[1].bridgeArgs, { direction: 'DOWN', steps: 10 });
  ctrl.setState({ positionKnown: false });
  assert.equal(ctrl.getSnapshot().zBoundary, null);
  ctrl.stepDetent(1, 3500, 'keyboard');
  assert.equal(emitted.length, 2, '未知位置继续禁动，不冒充吞格');
});

test('Z 忙时待发用落定后的账本重新判边，沿边吞完整待发方向的格数', () => {
  const emitted = [];
  const ctrl = new TouchKnobController({ onJog: job => emitted.push(job) });
  ctrl.setState(readyState({ axis: 'Z', zSteps: 50, arm_mode: 'session', busy: true }));
  ctrl.stepDetent(-1, 1000, 'wheel');
  ctrl.stepDetent(-1, 1500, 'wheel');
  ctrl.setState({ busy: false, zSteps: 0 });
  assert.equal(emitted.length, 0);
  assert.equal(ctrl.getSnapshot().pendingCount, 0);
  assert.deepEqual(ctrl.getSnapshot().swallowedDetents, { lower: 2, upper: 0 });
});

test('同会话 Z 暂缺运动中读回时只计待发，恢复已知位置后才允许实际发送', () => {
  const emitted = [];
  const ctrl = new TouchKnobController({ onJog: job => emitted.push(job) });
  ctrl.setState(readyState({ axis: 'Z', gearIndex: 0, zSteps: null, arm_mode: 'session', busy: true,
    positionKnown: false, queueWhilePositionPending: true }));
  ctrl.stepDetent(1, 1000, 'wheel');
  assert.equal(ctrl.getSnapshot().pendingCount, 1);
  ctrl.setState({ busy: false });
  assert.equal(emitted.length, 0, '位置尚未恢复，不能 flush');
  assert.equal(ctrl.isDisabled(), true);
  ctrl.setState({ positionKnown: true, zSteps: 50, queueWhilePositionPending: false });
  assert.deepEqual(emitted[0].bridgeArgs, { direction: 'UP', steps: 10 });
});

test('发出笔保留实际档位和已入笔、丢弃、部分入笔的格数分解', () => {
  const emitted = [];
  const ctrl = new TouchKnobController({ onJog: job => emitted.push(job) });
  ctrl.setState(readyState({ axis: 'X', gears: [{ value: 3000, label: '自定义档', detail: '3000 步' }],
    gearIndex: 0, arm_mode: 'session', busy: true }));
  for (let i = 0; i < 5; i++) ctrl.stepDetent(1, 1000 + i * 500, 'keyboard');
  ctrl.setState({ busy: false });
  assert.equal(emitted[0].steps, 6400);
  assert.equal(emitted[0].mergedDetents, 5);
  assert.equal(emitted[0].wholeDetents, 2);
  assert.equal(emitted[0].partialDetentSteps, 400);
  assert.equal(emitted[0].droppedDetents, 2);
  assert.equal(emitted[0].gearLabel, '自定义档');
});
