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

root, mode = Path(sys.argv[1]), sys.argv[2]
wire = root / 'wire.jsonl'

def record(value):
    with wire.open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(value) + '\n')

def fake_port(**settings):
    from demo.closed_loop_fixture import MockF103Serial

    assert mode == 'real' and settings['port'] == 'COM987', settings
    record({'event': 'open'})

    class Port(MockF103Serial):
        def write(self, payload):
            command = payload.decode('ascii').strip()
            record({'event': 'write', 'command': command})
            return super().write(payload)

    return Port(None)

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
    try {
      await browser?.close();
    } finally {
      if (proc.exitCode === null && proc.stdin.writable) proc.stdin.end();
      const timer = setTimeout(() => proc.kill(), 5000);
      let result;
      try {
        result = await closed;
      } finally {
        clearTimeout(timer);
      }
      assert.equal(result[0], 0, stderr || 'bridge fixture failed');
    }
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
      busy: app.state?.busy,
      stopped: app.state?.stopped,
      pos: app.state?.position,
      knobDisabled: knob.dataset.disabled === 'true',
      knobReason: knob.dataset.disabledReason,
      axis: knob.dataset.axis,
      effectiveSteps: Number(knob.dataset.effectiveSteps),
      boosted: knob.dataset.boosted === 'true',
      pendingCount: Number(knob.dataset.pendingCount),
      reasonText: knob.querySelector('[data-knob-reason]')?.textContent,
    };
  });
}

async function confirmDialog(page) {
  await page.locator('mcv-confirm').waitFor();
  await page.locator('mcv-confirm').getByRole('button', { name: '确认', exact: true }).click();
  await page.waitForFunction(() => !window.knobTestApp.state.busy && !window.knobTestApp.state.confirmation);
}

test('Mock 独立测试页全流程自测：禁用态、归零、武装、选轴、正反转、快转升档、切轴、急停', { timeout: 90000 }, async t => {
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
  s = await snap('2-归零后(未arm)');
  assert.equal(s.pos.known, true);
  assert.equal(s.pos.x_steps, 0);
  assert.equal(s.knobDisabled, true);
  assert.equal(s.knobReason, 'NOT_ARMED');

  // 3) 武装一次：旋钮可用，顺时针拖动一格 -> X+ 320 步
  await page.getByRole('button', { name: '武装一次', exact: true }).click();
  await page.waitForFunction(() => window.knobTestApp.state.armed === true);
  s = await snap('3-武装后(X轴就绪)');
  assert.equal(s.knobDisabled, false);

  const box = await dial.boundingBox();
  const cx = box.x + box.width / 2;
  const cy = box.y + box.height / 2;
  const r = box.width * 0.35;
  await page.mouse.move(cx, cy - r);
  await page.mouse.down();
  await page.mouse.move(cx + r * Math.sin(0.45), cy - r * Math.cos(0.45), { steps: 4 });
  await page.mouse.up();
  await confirmDialog(page);
  s = await snap('4-X轴顺时针拖动1格');
  assert.equal(s.pos.x_steps, 320);
  assert.equal(s.armed, false);

  // 4) 再次武装，逆时针滚轮 1 格 -> X- 320 步回到 0
  await page.getByRole('button', { name: '武装一次', exact: true }).click();
  await page.waitForFunction(() => window.knobTestApp.state.armed === true);
  await dial.hover();
  await page.mouse.wheel(0, 100);
  await confirmDialog(page);
  s = await snap('5-X轴滚轮逆时针1格');
  assert.equal(s.pos.x_steps, 0);

  // 5) 快转升档：先选 Y 轴，武装后连续两次快速按键（间隔 < 220ms），第一笔 320，排队合并笔升档为 1600
  await page.getByRole('button', { name: 'Y 轴', exact: true }).click();
  await page.getByRole('button', { name: '武装一次', exact: true }).click();
  await page.waitForFunction(() => window.knobTestApp.state.armed === true);
  await dial.focus();
  await page.keyboard.press('ArrowRight');
  await page.keyboard.press('ArrowRight');
  await page.waitForFunction(() => Number(document.querySelector('mcv-touch-knob').dataset.pendingCount) === 1);
  s = await snap('6-Y轴快转升档排队中');
  assert.equal(s.effectiveSteps, 1600);
  assert.equal(s.boosted, true);
  assert.equal(s.pendingCount, 1);

  await confirmDialog(page); // 确认第一笔 (320 步)
  await confirmDialog(page); // 自动重武装并弹出合并升档笔 (1600 步)
  s = await snap('7-Y轴快转合并笔落定');
  assert.equal(s.pos.y_steps, 320 + 1600);

  // 6) 切轴清队列：用路由短暂延迟 jog 提交，稳定模拟运动忙且尚未弹出确认框的窗口，再切到 Z 轴
  await page.getByRole('button', { name: '武装一次', exact: true }).click();
  await page.waitForFunction(() => window.knobTestApp.state.armed === true);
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
  await confirmDialog(page); // 确认在途的 Y 笔落定
  assert.equal((await readPageState(page)).pos.y_steps, 1920 + 320);

  // 7) Z 轴正向点动 1 格 (10 μm = 10 步)
  await page.getByRole('button', { name: '武装一次', exact: true }).click();
  await page.waitForFunction(() => window.knobTestApp.state.armed === true);
  await dial.focus();
  await page.keyboard.press('ArrowUp');
  await confirmDialog(page);
  s = await snap('9-Z轴上行1格(10步)');
  assert.equal(s.pos.z_steps, 10);

  // 8) 停止 / 急停触发中禁用态
  await page.getByRole('button', { name: '停止 / 急停', exact: true }).click();
  await page.waitForFunction(() => window.knobTestApp.state.stopped === true);
  s = await snap('10-急停触发中(禁用态)');
  assert.equal(s.stopped, true);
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

test('Real 模式独立测试页能打开并走桥原有归零/武装/确认/急停链', { timeout: 90000 }, async t => {
  const { page, posts, errors } = await start(t, 'real');
  const dial = page.locator('.knob-dial');

  let s = await readPageState(page);
  assert.equal(s.mode, 'real');
  assert.equal(s.knobDisabled, true);
  assert.ok(s.knobReason.includes('POSITION_UNKNOWN'));
  assert.ok(s.knobReason.includes('NOT_ARMED'));

  await page.getByRole('button', { name: '人工归零', exact: true }).click();
  await confirmDialog(page);
  await page.getByRole('button', { name: '武装一次', exact: true }).click();
  await page.waitForFunction(() => window.knobTestApp.state.armed === true);

  s = await readPageState(page);
  assert.equal(s.knobDisabled, false);

  await dial.focus();
  await page.keyboard.press('ArrowRight');
  await confirmDialog(page);
  s = await readPageState(page);
  assert.equal(s.pos.x_steps, 320);

  await page.getByRole('button', { name: '停止 / 急停', exact: true }).click();
  await page.waitForFunction(() => window.knobTestApp.state.stopped === true);
  s = await readPageState(page);
  assert.equal(s.knobDisabled, true);
  assert.ok(s.knobReason.includes('ESTOP'));
  assert.ok(posts.every(p => p.path === '/api/intents'));
  assert.deepEqual(errors, []);
});
