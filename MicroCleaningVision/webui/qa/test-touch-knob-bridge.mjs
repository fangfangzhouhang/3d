import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import { once } from 'node:events';
import { mkdir, mkdtemp } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createInterface } from 'node:readline';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const project = fileURLToPath(new URL('../../', import.meta.url));
const evidence = join(project, 'output', 'touch-knob-qa');
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.MCV_PLAYWRIGHT_PATH || join(tmpdir(), 'mcv-delta5-tools/node_modules/playwright'));
const python = process.env.MCV_QA_PYTHON || 'python';
const executablePath = process.env.MCV_QA_BROWSER || (process.platform === 'win32'
  ? 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
  : undefined);

const fixture = String.raw`
from pathlib import Path
import json
import sys
import threading
from unittest.mock import patch

sys.path.insert(0, str(Path.cwd() / 'test'))
root, mode = Path(sys.argv[1]), sys.argv[2]
wire = root / 'wire.jsonl'

def record(value):
    with wire.open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(value) + '\n')

def fake_port(**settings):
    from fake_f407 import PoweredF407

    assert mode == 'real' and settings['port'] == 'COM987', settings
    record({'event': 'open'})

    class Port(PoweredF407):
        def write(self, payload):
            command = payload.decode('ascii').strip()
            record({'event': 'write', 'command': command})
            return super().write(payload)

    return Port()

with patch('serial.Serial', side_effect=fake_port):
    from demo.web_bridge import Bridge, Server

    bridge = Bridge(root / 'bridge', mode=mode, serial_port='COM987' if mode == 'real' else None,
                    config_path=root / 'kiosk.json', timeout=12, tick=.01)
    server = Server(('127.0.0.1', 0), bridge)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print('READY http://127.0.0.1:' + str(server.server_port), flush=True)
    try:
        sys.stdin.buffer.read(1)
    finally:
        bridge.close()
        server.shutdown()
        server.server_close()
        thread.join()
`;

async function start(t, mode, viewport = { width: 1280, height: 800 }) {
  await mkdir(evidence, { recursive: true });
  const root = await mkdtemp(join(evidence, mode + '-'));
  const proc = spawn(python, ['-B', '-u', '-c', fixture, root, mode], {
    cwd: project,
    windowsHide: true,
    env: { ...process.env, PYTHONUTF8: '1', MCV_DATA_DIR: join(root, 'dataset') },
  });
  let stderr = '';
  let browser;
  proc.stderr.setEncoding('utf8');
  proc.stderr.on('data', chunk => { stderr += chunk; });
  const closed = once(proc, 'close');
  closed.catch(() => {});
  t.after(async () => {
    // End the bridge's event stream before closing the browser transport.
    if (proc.exitCode === null && proc.stdin.writable) proc.stdin.end();
    const timer = setTimeout(() => proc.kill(), 5000);
    let result;
    try {
      result = await closed;
    } finally {
      clearTimeout(timer);
      await browser?.close();
    }
    assert.equal(result[0], 0, stderr || 'bridge fixture failed');
  });

  const lines = createInterface({ input: proc.stdout });
  let url;
  for await (const line of lines) {
    if (line.startsWith('READY ')) {
      url = line.slice(6);
      break;
    }
  }
  assert.ok(url, stderr || 'bridge did not report URL');
  browser = await chromium.launch({ headless: true, executablePath });
  const page = await browser.newPage({ viewport });
  const posts = [];
  const errors = [];
  page.on('pageerror', err => errors.push(err.message));
  page.on('request', req => {
    if (req.method() === 'POST') {
      posts.push({ path: new URL(req.url()).pathname, ...req.postDataJSON() });
    }
  });

  await page.goto(url + '/knob-test.html');
  await page.waitForFunction(() => window.knobTestApp?.state?.mode !== undefined);
  return { root, page, posts, errors };
}

async function readPageState(page) {
  return page.evaluate(() => {
    const app = window.knobTestApp;
    const knob = document.querySelector('mcv-touch-knob');
    return {
      mode: app.state?.mode,
      armed: app.state?.armed,
      armMode: app.state?.arm_mode,
      armIdleRemaining: app.state?.arm_idle_remaining_s,
      busy: app.state?.busy,
      stopped: app.state?.stopped,
      pos: app.state?.position,
      knobDisabled: knob.dataset.disabled === 'true',
      knobReason: knob.dataset.disabledReason,
      axis: knob.dataset.axis,
      effectiveSteps: Number(knob.dataset.effectiveSteps),
      boosted: knob.dataset.boosted === 'true',
      pendingCount: Number(knob.dataset.pendingCount),
      pendingDirection: knob.data.pendingDirection,
      paused: app.jogSendPaused,
      reasonText: knob.querySelector('[data-knob-reason]')?.textContent,
    };
  });
}

async function confirmDialog(page) {
  await page.locator('mcv-confirm').waitFor();
  const id = await page.evaluate(() => window.knobTestApp.state.confirmation.id);
  await page.locator('mcv-confirm').getByRole('button', { name: '确认', exact: true }).click();
  await page.waitForFunction(previous => window.knobTestApp.state.confirmation?.id !== previous, id);
  await page.waitForFunction(() => !window.knobTestApp.state.busy && !window.knobTestApp.state.confirmation && !window.knobTestApp.sending);
}

test('Mock 持续武装全流程：XY/Z 连续点动、忙时合并不补 arm、切轴清队列与急停', { timeout: 90000 }, async t => {
  const { page, posts, errors } = await start(t, 'mock');
  const dial = page.locator('.knob-dial');
  const trace = [];
  const snap = async step => {
    const s = await readPageState(page);
    trace.push({ step, ...s });
    return s;
  };

  // 1) 初始状态：位置未知 + 未 arm -> 禁用态，转动零发出
  let s = await snap('1-初始态(位置未知+未arm)');
  assert.equal(s.mode, 'mock');
  assert.equal(s.knobDisabled, true);
  assert.ok(s.knobReason.includes('POSITION_UNKNOWN'));
  assert.ok(s.knobReason.includes('NOT_ARMED'));
  await dial.focus();
  await page.keyboard.press('ArrowRight');
  assert.equal(posts.length, 0);

  // 2) 人工归零：位置已知，但仍未 arm -> 禁用态仅剩 NOT_ARMED
  await page.getByRole('button', { name: '人工归零', exact: true }).click();
  await confirmDialog(page);
  await page.waitForFunction(() => window.knobTestApp.state.position?.known === true);
  s = await snap('2-归零后(未arm)');
  assert.equal(s.pos.known, true);
  assert.equal(s.pos.x_steps, 0);
  assert.equal(s.knobDisabled, true);
  assert.equal(s.knobReason, 'NOT_ARMED');

  // 3) 持续武装：一份会话覆盖后续所有 XY / Z 点动。
  await page.getByRole('button', { name: '武装（持续）', exact: true }).click();
  await page.waitForFunction(() => window.knobTestApp.state.armed === true && !window.knobTestApp.sending);
  s = await snap('3-武装后(X轴就绪)');
  assert.equal(s.knobDisabled, false);
  assert.equal(s.armMode, 'session');
  assert.equal(Number.isInteger(s.armIdleRemaining), true);
  assert.match(await page.locator('[data-status-grid]').textContent(), /持续武装 · 空闲剩余 \d+s/);

  const box = await dial.boundingBox();
  const cx = box.x + box.width / 2;
  const cy = box.y + box.height / 2;
  const r = box.width * 0.35;
  await page.mouse.move(cx, cy - r);
  await page.mouse.down();
  await page.mouse.move(cx + r * Math.sin(0.45), cy - r * Math.cos(0.45), { steps: 4 });
  await page.mouse.up();
  await settledJog(page, 'x_steps', 320);
  s = await snap('4-X轴顺时针拖动1格');
  assert.equal(s.pos.x_steps, 320);
  assert.equal(s.armed, true);
  assert.equal(s.armMode, 'session');

  // 4) 无需再次武装，逆时针滚轮 1 格 -> X- 320 步回到 0。
  await dial.hover();
  await page.mouse.wheel(0, 100);
  await settledJog(page, 'x_steps', 0);
  s = await snap('5-X轴滚轮逆时针1格');
  assert.equal(s.pos.x_steps, 0);
  assert.equal(s.armed, true);

  // 5) 快转升档：第一笔 320，忙时两格合并升档为 3200，不发任何补 arm。
  await page.getByRole('button', { name: 'Y 轴', exact: true }).click();
  const merge = await holdFirstJog(page);
  try {
    await emitThreeWhileSending(page);
    await merge.ready;
    s = await snap('6-Y轴快转升档排队中');
    assert.equal(s.effectiveSteps, 1600);
    assert.equal(s.boosted, true);
    assert.equal(s.pendingCount, 2);
  } finally {
    merge.release();
  }
  await settledJog(page, 'y_steps', 320 + 3200);
  await page.unroute('**/api/intents', merge.handler);
  s = await snap('7-Y轴快转合并笔落定');
  assert.equal(s.pos.y_steps, 320 + 3200);
  assert.equal(s.armed, true);

  // 6) 切轴清队列：用路由短暂延迟 jog 提交，稳定模拟运动忙且尚未弹出确认框的窗口，再切到 Z 轴
  let releaseDelayedJog;
  const delayedJogDone = new Promise(resolve => { releaseDelayedJog = resolve; });
  let jogDispatchedResolve;
  const jogDispatched = new Promise(resolve => { jogDispatchedResolve = resolve; });
  await page.route('**/api/intents', async route => {
    if (route.request().postDataJSON()?.intent === 'jog') {
      await delayedJogDone;
      await route.continue();
      jogDispatchedResolve();
      return;
    }
    await route.continue();
  });
  await page.waitForFunction(() => !document.querySelector('mcv-touch-knob').data.boosted);
  await dial.focus();
  await page.keyboard.press('ArrowRight');
  await page.keyboard.press('ArrowRight');
  await page.waitForFunction(() => Number(document.querySelector('mcv-touch-knob').dataset.pendingCount) === 1);
  await page.getByRole('button', { name: 'Z 轴', exact: true }).click();
  s = await snap('8-切轴Z清队列');
  assert.equal(s.axis, 'Z');
  assert.equal(s.pendingCount, 0);
  releaseDelayedJog();
  await jogDispatched;
  await page.unroute('**/api/intents');
  await settledJog(page, 'y_steps', 3520 + 320);
  assert.equal((await readPageState(page)).pos.y_steps, 3520 + 320);

  // 7) Z 轴两次正向单格。指定格间时间，避免浏览器速度偶然触发升档。
  for (const [index, expected] of [10, 20].entries()) {
    await page.evaluate(time => {
      document.querySelector('mcv-touch-knob').controller.stepDetent(1, time, 'qa-z');
    }, 1000 + 400 * index);
    await settledJog(page, 'z_steps', expected);
    s = await snap('9-Z轴同会话上行至' + expected + '步');
    assert.equal(s.pos.z_steps, expected);
    assert.equal(s.armed, true);
    assert.equal(s.armMode, 'session');
  }
  assert.deepEqual(posts.filter(p => p.intent === 'arm').map(p => p.args), [{ mode: 'session' }]);
  assert.equal(posts.filter(p => p.intent === 'confirm').length, 1, '旋钮会话点动无需确认，只保留人工归零确认');

  // 8) 停止 / 急停触发中禁用态
  await page.getByRole('button', { name: '停止 / 急停', exact: true }).click();
  await page.waitForFunction(() => window.knobTestApp.state.stopped === true);
  s = await snap('10-急停触发中(禁用态)');
  assert.equal(s.stopped, true);
  assert.equal(s.armMode, null);
  assert.equal(s.pos.known, false);
  assert.equal(s.knobDisabled, true);
  assert.ok(s.knobReason.includes('ESTOP'));

  const postBefore = posts.length;
  await dial.focus();
  await page.keyboard.press('ArrowRight');
  assert.equal(posts.length, postBefore, '急停后按键不得发请求');
  assert.ok(posts.every(p => p.path === '/api/intents'), '所有控制请求只能走 /api/intents');
  assert.deepEqual(errors, []);

  console.log('MOCK_SELF_TEST_TRACE=' + JSON.stringify(trace));
});

test('Real 模式独立测试页保留归零确认及急停，持续武装旋钮逐笔免确认', { timeout: 90000 }, async t => {
  const { page, posts, errors } = await start(t, 'real');
  const dial = page.locator('.knob-dial');

  let s = await readPageState(page);
  assert.equal(s.mode, 'real');
  assert.equal(await page.evaluate(() => window.knobTestApp.state.motor_power), true);
  assert.equal(s.knobDisabled, true);
  assert.ok(s.knobReason.includes('POSITION_UNKNOWN'));
  assert.ok(s.knobReason.includes('NOT_ARMED'));

  await page.getByRole('button', { name: '人工归零', exact: true }).click();
  await confirmDialog(page);
  await page.getByRole('button', { name: '武装（持续）', exact: true }).click();
  await page.waitForFunction(() => window.knobTestApp.state.armed === true && !window.knobTestApp.sending);

  s = await readPageState(page);
  assert.equal(s.knobDisabled, false);

  await dial.focus();
  await page.keyboard.press('ArrowRight');
  await settledJog(page, 'x_steps', 320);
  s = await readPageState(page);
  assert.equal(s.pos.x_steps, 320);
  assert.equal(s.armMode, 'session');
  await dial.focus();
  await page.keyboard.press('ArrowLeft');
  await settledJog(page, 'x_steps', 0);
  s = await readPageState(page);
  assert.equal(s.pos.x_steps, 0);
  assert.equal(s.armed, true);
  assert.deepEqual(posts.filter(p => p.intent === 'arm').map(p => p.args), [{ mode: 'session' }]);
  assert.equal(posts.filter(p => p.intent === 'confirm').length, 1, '真实分支替身只确认归零');

  await page.getByRole('button', { name: '停止 / 急停', exact: true }).click();
  await page.waitForFunction(() => window.knobTestApp.state.stopped === true);
  s = await readPageState(page);
  assert.equal(s.knobDisabled, true);
  assert.ok(s.knobReason.includes('ESTOP'));
  assert.ok(posts.every(p => p.path === '/api/intents'));
  assert.deepEqual(errors, []);
});

async function zeroAndArm(page, label = '武装（持续）') {
  await page.getByRole('button', { name: '人工归零', exact: true }).click();
  await confirmDialog(page);
  await page.getByRole('button', { name: label, exact: true }).click();
  await page.waitForFunction(() => window.knobTestApp.state.armed && !window.knobTestApp.sending);
}

test('一次性武装消费后禁用旋钮；未武装 Z 请求记录 JOG_NOT_ARMED 原码和原文', { timeout: 60000 }, async t => {
  const { page, posts, errors } = await start(t, 'mock');
  await zeroAndArm(page, '一次性武装');
  assert.equal((await readPageState(page)).armMode, 'once');
  await page.locator('.knob-dial').focus();
  await page.keyboard.press('ArrowRight');
  await confirmDialog(page);
  let s = await readPageState(page);
  assert.equal(s.pos.x_steps, 320);
  assert.equal(s.armed, false);
  assert.equal(s.armMode, null);
  assert.equal(s.armIdleRemaining, null);
  const before = posts.length;
  await page.locator('.knob-dial').focus();
  await page.keyboard.press('ArrowRight');
  assert.equal(posts.length, before, '未武装旋钮不得发出下一笔');
  assert.equal(await page.evaluate(() => window.knobTestApp.send('jog', { direction: 'UP', steps: 10 })), false);
  assert.match(await page.locator('[data-intent-log]').textContent(), /JOG_NOT_ARMED.*请先武装一次，再申请 Z 点动/);
  assert.deepEqual(posts.filter(p => p.intent === 'arm').map(p => p.args), [{}]);
  assert.deepEqual(errors, []);
});

function delayNextJog(page, { networkFailure = false } = {}) {
  let release;
  let entered;
  const ready = new Promise(resolve => { entered = resolve; });
  const released = new Promise(resolve => { release = resolve; });
  const handler = async route => {
    if (route.request().postDataJSON()?.intent !== 'jog') return route.continue();
    entered();
    await released;
    if (networkFailure) return route.abort('failed');
    return route.fulfill({
      status: 409,
      contentType: 'application/json',
      body: JSON.stringify({ error: 'JOG_TEST_REJECTED', message: '保留原文：测试拒绝，不许清整队列' }),
    });
  };
  return { handler, ready, release };
}

async function emitThreeWhileSending(page) {
  await page.evaluate(() => {
    const controller = document.querySelector('mcv-touch-knob').controller;
    const start = performance.now();
    for (let i = 0; i < 3; i += 1) controller.stepDetent(1, start + 100 * i, 'qa-fast');
  });
  await page.waitForFunction(() => document.querySelector('mcv-touch-knob').data.pendingCount === 2);
}

test('发送拒绝和网络失败恢复原笔并与同向 pending 叠加，暂停后不自动重试，disarm 明确取消', { timeout: 90000 }, async t => {
  const { page, posts, errors } = await start(t, 'mock');
  await zeroAndArm(page);
  for (const networkFailure of [false, true]) {
    const delayed = delayNextJog(page, { networkFailure });
    await page.route('**/api/intents', delayed.handler);
    const jogsBefore = posts.filter(p => p.intent === 'jog').length;
    await emitThreeWhileSending(page);
    await delayed.ready;
    delayed.release();
    await page.waitForFunction(() => window.knobTestApp.jogSendPaused && !window.knobTestApp.sending);
    const s = await readPageState(page);
    assert.equal(s.armed, true, '替身拒绝/网络中断未改变桥会话');
    assert.equal(s.pendingCount, 3, '发出的1格与忙时待发2格均保留');
    assert.equal(s.pendingDirection, 1);
    assert.equal(s.paused, true);
    assert.ok(s.knobReason.includes('SEND_PAUSED'));
    if (!networkFailure) {
      const log = await page.locator('[data-intent-log]').textContent();
      assert.ok(log.includes('JOG_TEST_REJECTED'));
      assert.ok(log.includes('保留原文：测试拒绝，不许清整队列'));
    }
    await page.waitForTimeout(400);
    assert.equal(posts.filter(p => p.intent === 'jog').length, jogsBefore + 1, '失败恢复不产生循环发送');
    assert.equal(await page.getByRole('button', { name: '武装（持续）', exact: true }).isDisabled(), true);
    assert.equal(await page.getByRole('button', { name: '一次性武装', exact: true }).isDisabled(), true);
    await page.unroute('**/api/intents', delayed.handler);
    await page.getByRole('button', { name: '解除武装', exact: true }).click();
    await page.waitForFunction(() => !window.knobTestApp.state.armed && !window.knobTestApp.sending);
    assert.equal((await readPageState(page)).pendingCount, 0);
    assert.equal((await readPageState(page)).paused, false);
    await page.getByRole('button', { name: '武装（持续）', exact: true }).click();
    await page.waitForFunction(() => window.knobTestApp.state.armed && !window.knobTestApp.sending);
  }
  await page.locator('.knob-dial').focus();
  await page.keyboard.press('ArrowRight');
  await settledJog(page, 'x_steps', 320);
  assert.equal((await readPageState(page)).pos.x_steps, 320, '重新武装后只执行新的人工输入');
  assert.deepEqual(errors, []);
});

for (const action of ['stop', 'reset', 'disarm', 'confirm']) {
  test(`${action} 在途取消后，迟到失败不得复活待发队列`, { timeout: 60000 }, async t => {
    const { page, posts, errors } = await start(t, 'mock');
    await zeroAndArm(page);
    const delayed = delayNextJog(page);
    await page.route('**/api/intents', delayed.handler);
    await emitThreeWhileSending(page);
    await delayed.ready;
    await page.evaluate(async action => {
      // A stale confirmation is intentionally rejected by the bridge, while
      // the page must still honour the explicit local cancellation first.
      await window.knobTestApp._handleAction(action,
        action === 'confirm' ? { id: 'expired-confirmation', answer: false } : {});
    }, action);
    const busyWhileJogStillInFlight = await page.evaluate(() => document.querySelector('mcv-touch-knob').data.busy);
    assert.equal((await readPageState(page)).pendingCount, 0);
    delayed.release();
    await page.waitForFunction(() => !window.knobTestApp.sending && window.knobTestApp.intentLog.some(item => item.text.includes('JOG_TEST_REJECTED')));
    assert.equal(busyWhileJogStillInFlight, true, '取消请求返回后，旧 jog 仍在途，旋钮必须维持发送忙态');
    const s = await readPageState(page);
    assert.equal(s.pendingCount, 0);
    assert.equal(s.paused, false);
    assert.equal(posts.filter(p => p.intent === 'jog').length, 1);
    assert.deepEqual(errors, []);
  });
}

async function replaceBridgeSession(page) {
  const next = await page.evaluate(() => {
    const app = window.knobTestApp;
    app.events.close();
    return {
      ...app.state,
      session: 'qa-new-bridge-session',
      revision: 0,
      armed: false,
      arm_mode: null,
      arm_idle_remaining_s: null,
      busy: false,
      position: { ...app.state.position, known: false, x_steps: null, y_steps: null, z_steps: null },
    };
  });
  await page.route('**/api/state', route => route.fulfill({ json: next }));
  await page.evaluate(() => window.knobTestApp.load());
  assert.equal(await page.evaluate(() => window.knobTestApp.state.session), next.session);
}

test('桥会话切换清掉之前已恢复的发送失败笔和暂停状态', { timeout: 60000 }, async t => {
  const { page, posts } = await start(t, 'mock');
  await zeroAndArm(page);
  const delayed = delayNextJog(page);
  await page.route('**/api/intents', delayed.handler);
  await emitThreeWhileSending(page);
  await delayed.ready;
  delayed.release();
  await page.waitForFunction(() => window.knobTestApp.jogSendPaused && !window.knobTestApp.sending);
  assert.equal((await readPageState(page)).pendingCount, 3);

  await replaceBridgeSession(page);
  const state = await readPageState(page);
  assert.equal(state.pendingCount, 0);
  assert.equal(state.paused, false);
  assert.equal(posts.filter(p => p.intent === 'jog').length, 1);
});

test('桥会话切换后，迟到的旧会话失败不能恢复点动', { timeout: 60000 }, async t => {
  const { page, posts } = await start(t, 'mock');
  await zeroAndArm(page);
  const delayed = delayNextJog(page);
  await page.route('**/api/intents', delayed.handler);
  await emitThreeWhileSending(page);
  await delayed.ready;

  let switched;
  try {
    await replaceBridgeSession(page);
    switched = await readPageState(page);
  } finally {
    delayed.release();
  }

  await page.waitForFunction(() => !window.knobTestApp.sending &&
    window.knobTestApp.intentLog.some(item => item.text.includes('JOG_TEST_REJECTED')));
  const state = await readPageState(page);
  assert.equal(switched.pendingCount, 0, '会话切换时立即清队列');
  assert.equal(state.pendingCount, 0, '迟到失败不能恢复旧会话点动');
  assert.equal(state.paused, false);
  assert.equal(posts.filter(p => p.intent === 'jog').length, 1);
});

async function settledJog(page, axis, steps) {
  await page.waitForFunction(({ axis, steps }) => {
    const app = window.knobTestApp;
    return !app.sending && !app.state.busy && !app.state.confirmation && app.state.position?.[axis] === steps;
  }, { axis, steps });
}

async function holdFirstJog(page) {
  let release;
  let entered;
  const ready = new Promise(resolve => { entered = resolve; });
  const released = new Promise(resolve => { release = resolve; });
  let held = false;
  const handler = async route => {
    if (!held && route.request().postDataJSON()?.intent === 'jog') {
      held = true;
      entered();
      await released;
    }
    await route.continue();
  };
  await page.route('**/api/intents', handler);
  return { ready, release, handler };
}

test('Z 计数下限吞格、反向复跑，桥削边和 0 步回执更新原笔记录', { timeout: 60000 }, async t => {
  const { page, posts, errors } = await start(t, 'mock');
  await zeroAndArm(page);
  assert.equal(await page.getByText('计数零点（人工）· 行程按计数判定，非物理限位', { exact: true }).isVisible(), true);
  await page.getByRole('button', { name: 'Z 轴', exact: true }).click();
  await page.evaluate(() => window.knobTestApp.knob.controller.stepDetent(-1, 1000, 'qa-edge'));
  assert.equal(posts.filter(post => post.intent === 'jog').length, 0);
  assert.match(await page.locator('[data-status-grid]').textContent(), /下限边 · 已吞 1 格/);

  await page.evaluate(() => window.knobTestApp.knob.controller.stepDetent(1, 1500, 'qa-edge'));
  await settledJog(page, 'z_steps', 10);
  assert.match(await page.locator('[data-intent-log]').textContent(), /Z\+ · 1 格 × 10μm = 10 步（0\.01 mm）/);

  // Use the same tagged request to bring the simulated ledger to a known 50 steps.
  await page.evaluate(() => window.knobTestApp.send('jog', { direction: 'UP', steps: 40, source: 'knob' }));
  await settledJog(page, 'z_steps', 50);
  await page.getByRole('button', { name: '1 mm · 1000 步', exact: true }).click();
  await page.evaluate(() => window.knobTestApp.knob.controller.stepDetent(-1, 3000, 'qa-clip'));
  await settledJog(page, 'z_steps', 0);
  await page.waitForFunction(() => window.knobTestApp.intentLog.some(row => row.text.includes('实际 50 步')));
  assert.match(await page.locator('[data-intent-log]').textContent(),
    /Z- · 1 格 × 1mm = 1000 步（1\.00 mm） · 削边：请求 1000 步，实际 50 步/);
  assert.equal((await readPageState(page)).armMode, 'session');

  // A stale client view can still emit an outward jog. The authoritative receipt must record zero motion.
  await page.evaluate(() => {
    const knob = window.knobTestApp.knob;
    knob.data = { zSteps: 10 };
    knob.controller.stepDetent(-1, 3500, 'qa-stale-edge');
  });
  await page.waitForFunction(() => window.knobTestApp.intentLog.some(row => row.text.includes('已到边，未执行')));
  await settledJog(page, 'z_steps', 0);
  assert.equal((await readPageState(page)).armMode, 'session');
  assert.equal(posts.filter(post => post.intent === 'confirm').length, 1, '只确认归零');
  assert.ok(posts.filter(post => post.intent === 'jog').every(post => post.args.source === 'knob'));
  assert.deepEqual(errors, []);
});

test('旋钮合并日志明确显示已入笔格数、总格数与累计丢格', { timeout: 60000 }, async t => {
  const { page, posts, errors } = await start(t, 'mock');
  await zeroAndArm(page);
  await page.getByRole('button', { name: '5 mm · 1600 步', exact: true }).click();
  const held = await holdFirstJog(page);
  try {
    await page.evaluate(() => {
      const ctrl = window.knobTestApp.knob.controller;
      const now = performance.now();
      for (let i = 0; i < 9; i++) ctrl.stepDetent(1, now + 100 * i, 'qa-fast-cap');
    });
    await held.ready;
    assert.equal((await readPageState(page)).pendingCount, 8);
  } finally {
    held.release();
  }
  await settledJog(page, 'x_steps', 8000);
  await page.unroute('**/api/intents', held.handler);
  const log = await page.locator('[data-intent-log]').textContent();
  assert.match(log, /X\+ · 4 格 × 5mm = 6400 步（20\.00 mm）/);
  assert.match(log, /本轮共 8 格，超封顶 4 格未执行/);
  assert.match(await page.locator('[data-status-grid]').textContent(), /累计丢格\s*4 格/);
  assert.deepEqual(posts.filter(post => post.intent === 'jog').map(post => post.args.steps), [1600, 6400]);
  assert.equal(posts.filter(post => post.intent === 'confirm').length, 1);
  assert.deepEqual(errors, []);
});
