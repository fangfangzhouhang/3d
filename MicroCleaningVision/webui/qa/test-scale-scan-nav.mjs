import test from 'node:test';
import assert from 'node:assert/strict';
import { once } from 'node:events';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { spawn } from 'node:child_process';
import { createInterface } from 'node:readline';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const qaDir = dirname(fileURLToPath(import.meta.url));
const project = dirname(dirname(qaDir));
const executablePath = process.env.MCV_QA_BROWSER || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const python = process.env.MCV_QA_PYTHON || 'python';
const playwrightPath = process.env.MCV_PLAYWRIGHT_PATH || join(project, 'node_modules', 'playwright');
const { chromium } = await import(pathToFileURL(join(playwrightPath, 'index.mjs')).href);

const fixtureScript = `
import json, sys, threading
from pathlib import Path
from demo.web_bridge import Bridge, Server

root = Path(sys.argv[1])
bridge = Bridge(root / 'bridge', mode='mock', config_path=root / 'kiosk.json', timeout=10, tick=0.01)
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

async function startFixture(t, kioskConfig = {}, viewport = { width: 1280, height: 800 }) {
  const root = await mkdtemp(join(tmpdir(), 'mcv-s4-qa-'));
  await writeFile(join(root, 'kiosk.json'), JSON.stringify({ pin: null, port: 0, ...kioskConfig }), 'utf8');
  const child = spawn(python, ['-B', '-u', '-c', fixtureScript, root], {
    cwd: project,
    windowsHide: true,
    env: { ...process.env, PYTHONUTF8: '1', MCV_DATA_DIR: join(root, 'dataset') },
  });
  let stderr = '';
  child.stderr.setEncoding('utf8');
  child.stderr.on('data', chunk => { stderr += chunk; });
  const closed = once(child, 'close');
  closed.catch(() => {});
  let browser;
  t.after(async () => {
    if (child.exitCode === null && child.stdin.writable) child.stdin.end();
    const timer = setTimeout(() => child.kill(), 4000);
    try {
      await browser?.close();
      await closed;
    } finally {
      clearTimeout(timer);
      await rm(root, { recursive: true, force: true });
    }
  });
  let baseUrl;
  for await (const line of createInterface({ input: child.stdout })) {
    if (line.startsWith('READY ')) {
      baseUrl = line.slice(6).trim();
      break;
    }
  }
  assert.ok(baseUrl, stderr || 'bridge failed to report READY');
  browser = await chromium.launch({ headless: true, executablePath });
  const context = await browser.newContext({ viewport, locale: 'zh-CN' });
  const page = await context.newPage();
  const pageErrors = [];
  page.on('pageerror', err => pageErrors.push(err.message));

  async function intent(name, args = {}) {
    return page.evaluate(async ({ name, args }) => {
      const shell = document.querySelector('mcv-shell');
      const r = await fetch('/api/intents', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-MCV-Token': shell.state.csrf_token },
        body: JSON.stringify({ protocol: 'mcv-web-v1', request_id: crypto.randomUUID(), intent: name, args }),
      });
      return { ok: r.ok, status: r.status, body: await r.json() };
    }, { name, args });
  }

  async function waitIdle() {
    await page.waitForFunction(() => {
      const s = document.querySelector('mcv-shell')?.state;
      return Boolean(s && !s.busy && !s.confirmation);
    });
  }

  async function answerConfirm(confirm = true) {
    await page.waitForFunction(() => Boolean(document.querySelector('mcv-shell')?.state?.confirmation));
    const kind = await page.evaluate(() => document.querySelector('mcv-shell').state.confirmation.kind);
    await page.locator('#modal mcv-confirm button', { hasText: confirm ? '确认' : '取消' }).click();
    await waitIdle();
    return kind;
  }

  async function answerUntilIdle(timeoutMs = 25000) {
    const deadline = Date.now() + timeoutMs;
    const seen = new Set();
    while (Date.now() < deadline) {
      // A full snapshot includes the entire base64 preview. Only move the
      // status fields across the test runner boundary while polling for a reply.
      const snap = await page.evaluate(() => {
        const s = document.querySelector('mcv-shell')?.state;
        return s && {busy:s.busy, phase:s.phase, confirmation:s.confirmation};
      });
      if (snap && !snap.busy && !snap.confirmation) return snap;
      if (snap?.confirmation && !seen.has(snap.confirmation.id)) {
        seen.add(snap.confirmation.id);
        await intent('confirm', { id: snap.confirmation.id, answer: true });
      }
      await page.waitForTimeout(30);
    }
    throw new Error('Timed out waiting for bridge to settle');
  }

  return { root, baseUrl, browser, context, page, pageErrors, intent, waitIdle, answerConfirm, answerUntilIdle };
}

test('S1: calibrated XY scale drives scan previews while manual buttons send explicit pulses', async t => {
  const fx = await startFixture(t, { scan: { xy_steps_per_mm: 640 } });
  const { baseUrl, page, pageErrors, answerConfirm } = fx;
  const jogs = [];
  page.on('request', request => {
    if (request.method() !== 'POST' || new URL(request.url()).pathname !== '/api/intents') return;
    const body = request.postDataJSON();
    if (body.intent === 'jog') jogs.push(body.args);
  });
  await page.goto(baseUrl + '/#jog');
  await page.locator('mcv-jog [data-gears]').waitFor();
  assert.equal(await page.evaluate(() => document.querySelector('mcv-shell').state.steps_per_mm), 640);
  assert.deepEqual(await page.locator('[data-gears] button').allInnerTexts(),
    ['1 步', '10 步', '100 步', '1000 步', '6400 步']);
  await page.locator('.manual-menu > summary').click();
  await page.getByRole('button', { name: '人工归零', exact: true }).click();
  await answerConfirm(true);
  await page.getByRole('button', { name: '100 步', exact: true }).click();
  await page.getByRole('button', { name: '武装', exact: true }).click();
  await page.waitForFunction(() => document.querySelector('mcv-shell').state.armed);
  await page.getByRole('button', { name: 'X+', exact: true }).click();
  assert.equal(await answerConfirm(true), 'motion');
  assert.deepEqual(jogs, [{dx: 1, dy: 0, steps: 100, source: 'knob'}]);
  await page.waitForFunction(() => document.querySelector('mcv-shell').state.position?.x_steps === 100);
  assert.equal(await page.locator('[data-axis-reading="X"]').innerText(), 'X 100');
  assert.equal(await page.locator('[data-distance-xy]').innerText(), 'XY ≈ 156.25 μm');
  assert.equal(await page.locator('[data-distance-z]').innerText(), 'Z ≈ 100 μm');
  assert.equal(await page.locator('[data-distance-receipt]').innerText(), '上次 X+ · 100 步 ≈ 156.25 μm');
  const stepRatio = await page.evaluate(() => document.querySelector('mcv-shell').state.scan_previews['3'].x_offset_steps);
  assert.ok(stepRatio > 1300, 'expected 3x3 x steps at 640 steps/mm (>1300), got ' + stepRatio);
  assert.deepEqual(pageErrors, []);
});

test('S2: UI displays backend scan footprint disclosure and rejects out-of-range preset before serial writes', async t => {
  const fx = await startFixture(t, { scan: { xy_travel_box_steps: [-1000, 1000, -1000, 1000] } });
  const { baseUrl, page, pageErrors, intent, waitIdle, answerConfirm } = fx;
  await page.goto(baseUrl + '/#work');
  await page.waitForFunction(() => Boolean(document.querySelector('mcv-shell')?.state));
  await page.evaluate(() => {
    const shell = document.querySelector('mcv-shell');
    shell.mockWorkflowEntry = true;
    shell.renderPage();
  });
  assert.equal((await intent('camera.open')).ok, true);
  await page.waitForFunction(() => document.querySelector('mcv-shell')?.state?.camera === true);
  assert.equal((await intent('zero')).ok, true);
  await answerConfirm(true);
  assert.equal((await intent('arm', { mode:'session',scope:'workflow' })).ok,true);
  await page.waitForFunction(()=>document.querySelector('mcv-shell').state.arm_scope==='workflow');
  await page.getByRole('button',{name:'跳过并留痕'}).click();
  const footprint=page.locator('[data-scan-footprint]');
  assert.match(await footprint.innerText(), /请确认起点离行程边缘有足够余量/);
  assert.match(await footprint.innerText(), /超出行程范围/);
  assert.deepEqual(await footprint.locator('tbody tr').evaluateAll(rows=>rows.map(row=>[...row.cells].map(cell=>cell.innerText))),
    await page.evaluate(()=>[3,5].map(size=>{
      const p=document.querySelector('mcv-shell').state.scan_previews[size];
      return [size+'×'+size,p.x_dir_label+' '+p.x_span_mm.toFixed(2),p.y_dir_label+' '+p.y_span_mm.toFixed(2),String(p.tile_count)];
    })));
  await footprint.locator('details.scan-tools > summary').click();
  const disclosure = await footprint.innerText();
  assert.match(disclosure, /3×3 mm：将从起点往 \+X 约/);
  assert.match(disclosure, /5×5 mm：将从起点往 \+X 约/);
  assert.match(disclosure, /超出行程范围/);

  await page.getByRole('button', { name: '扫描 5×5 mm', exact: true }).click();
  await page.waitForFunction(() => (document.querySelector('#toast')?.textContent || '').includes('超出配置行程范围'));
  const phaseAfterReject = await page.evaluate(() => document.querySelector('mcv-shell').state.phase);
  assert.equal(phaseAfterReject, 'live');
  await waitIdle();
  assert.deepEqual(pageErrors, []);
});

test('S3: adjustment navigation interception, slide-align/report exit controls, modal scrim rules, and archive report back button', async t => {
  const fx = await startFixture(t);
  const { root, baseUrl, context, page, pageErrors, intent, waitIdle, answerConfirm, answerUntilIdle } = fx;
  await page.goto(baseUrl + '/#work');
  await page.waitForFunction(() => Boolean(document.querySelector('mcv-shell')?.state));

  // Complete a mock scan -> review -> adjustment workflow run to test the exact trap & recovery flow.
  await page.evaluate(() => {
    const shell = document.querySelector('mcv-shell');
    shell.mockWorkflowEntry = true;
    shell.renderPage();
  });
  assert.equal((await intent('camera.open')).ok, true);
  await page.waitForFunction(() => document.querySelector('mcv-shell')?.state?.camera === true);
  assert.equal((await intent('zero')).ok, true);
  await answerConfirm(true);
  assert.equal((await intent('arm', { mode: 'session' })).ok, true);
  await page.waitForFunction(() => {
    const s = document.querySelector('mcv-shell')?.state;
    return Boolean(s && s.armed && s.arm_mode === 'session' && !s.busy);
  });

  // Legacy direct scan still supports the original adjustment navigation.
  assert.equal((await intent('detect',{size_mm:3})).ok,true);
  await page.waitForFunction(() => {
    const s = document.querySelector('mcv-shell')?.state;
    return Boolean(s && s.phase !== 'live');
  });
  const afterScan = await answerUntilIdle();
  assert.equal(afterScan.phase, 'review');

  // Verify non-motion confirmation ('zero') scrim click closes/cancels it cleanly!
  await intent('zero');
  await page.waitForFunction(() => document.querySelector('mcv-shell').state?.confirmation?.kind === 'zero');
  await page.mouse.click(12, 120);
  await page.waitForFunction(() => document.querySelector('mcv-shell').state?.confirmation === null);

  // Add target + enter adjustment + open slide-align.
  assert.equal((await intent('target.add', { gx: 1.1, gy: 1.0 })).ok, true);
  await page.waitForFunction(() => (document.querySelector('mcv-shell').state?.targets || []).length > 0);
  assert.equal((await intent('adjust.enter')).ok, true);
  await page.waitForFunction(() => Boolean(document.querySelector('mcv-shell').state?.adjustment?.active));

  // Open slide-align during adjustment: verify persistent "退出微调" button exists.
  await page.getByRole('button', { name: '滑动微调 →' }).click();
  await page.waitForFunction(() => document.querySelector('mcv-shell').route === 'slide-align');
  const slideExitBtn = page.locator('mcv-slide-align [data-action="adjust.exit"]').first();
  assert.equal(await slideExitBtn.isVisible(), true);

  // Move non-zero adjustment step using one-shot arm -> motion confirmation dialog!
  assert.equal((await intent('arm')).ok, true);
  assert.equal((await intent('jog', { dx: 1, dy: 0, steps: 320 })).ok, true);
  await page.waitForFunction(() => document.querySelector('mcv-shell').state?.confirmation?.kind === 'motion');
  const cancelBtn = page.locator('#modal mcv-confirm button', { hasText: '取消' });
  const okBtn = page.locator('#modal mcv-confirm button', { hasText: '确认' });
  await cancelBtn.waitFor({ state: 'visible' });
  const confirmCancelBox = await cancelBtn.boundingBox();
  const confirmOkBox = await okBtn.boundingBox();
  assert.ok(confirmCancelBox && confirmCancelBox.width >= 44 && confirmCancelBox.height >= 44, `bad cancel box: ${JSON.stringify(confirmCancelBox)}`);
  assert.ok(confirmOkBox && confirmOkBox.width >= 44 && confirmOkBox.height >= 44, `bad ok box: ${JSON.stringify(confirmOkBox)}`);
  // Scrim click on motion confirmation must NOT dismiss!
  await page.mouse.click(12, 120);
  await page.waitForTimeout(80);
  assert.equal(await page.locator('#modal mcv-confirm').count(), 1, 'motion confirm scrim click must not dismiss');
  await page.locator('#modal mcv-confirm button', { hasText: '确认' }).click();
  await page.waitForFunction(() => document.querySelector('mcv-shell').state?.adjustment?.delta_steps?.x === 320);

  // Verify #report route with adjustment still active also shows explicit exit button.
  await page.evaluate(() => {
    const shell = document.querySelector('mcv-shell');
    shell.route = 'report';
    shell.renderPage();
  });
  assert.equal(await page.locator('.report-adjust-banner [data-action="adjust.exit"]').isVisible(), true);
  await page.evaluate(() => {
    const shell = document.querySelector('mcv-shell');
    shell.route = 'slide-align';
    shell.renderPage();
  });

  // Try navigating away to #jog while adjustment is active -> intercepted with visible prompt & "退出微调".
  await page.locator('#header .tools-menu summary').click();
  await page.getByRole('button', { name: '手动控制', exact: true }).click();
  await page.waitForSelector('#modal [aria-labelledby="adjust-nav-title"]');
  const dialogText = await page.locator('#modal .dialog').innerText();
  assert.match(dialogText, /正在人工微调，先退出微调才能离开本页/);
  assert.equal(await page.locator('#modal .dialog-close').isVisible(), true);

  // Scrim click closes non-motion dialog cleanly (= cancel)!
  await page.mouse.click(12, 120);
  await page.waitForFunction(() => !document.querySelector('#modal .overlay'));

  // Trigger navigation intercept again -> click "退出微调" -> confirm commit -> lands on #jog!
  await page.evaluate(() => document.querySelector('mcv-shell').navigate('jog'));
  await page.waitForSelector('#modal [data-action="adjust.navigation"]');
  await page.locator('#modal [data-action="adjust.navigation"]').click();
  await page.waitForFunction(() => document.querySelector('mcv-shell').state?.adjustment?.step === 'confirm');
  await page.getByRole('button', { name: '确认修正', exact: true }).click();
  await page.waitForFunction(() => document.querySelector('mcv-shell').route === 'jog');

  // Finish workflow -> archive HTML report -> open via HTTP -> scroll -> click "返回工作台" -> return to workbench!
  await page.evaluate(() => document.querySelector('mcv-shell').navigate('work'));
  await page.waitForFunction(() => document.querySelector('mcv-shell').route === 'work');
  assert.equal((await intent('workflow.finish')).ok, true);
  await page.waitForFunction(() => {
    const s = document.querySelector('mcv-shell').state;
    return s.workflow?.report?.links?.html || s.workflow?.error || s.error;
  });
  const reportStatus = await page.evaluate(() => {
    const s = document.querySelector('mcv-shell').state;
    return {html:s.workflow?.report?.links?.html,stage:s.workflow?.stage,error:s.workflow?.error || s.error};
  });
  assert.ok(reportStatus.html, JSON.stringify(reportStatus));

  const reportHref = await page.locator('a', { hasText: '打开 HTML' }).getAttribute('href');
  const [reportPage] = await Promise.all([
    context.waitForEvent('page'),
    page.locator('a', { hasText: '打开 HTML' }).click(),
  ]);
  await reportPage.waitForLoadState('domcontentloaded');
  const backLink = reportPage.locator('#workbench-back-link');
  await backLink.waitFor({ state: 'visible' });
  const boxInitial = await backLink.boundingBox();
  assert.ok(boxInitial.width >= 44 && boxInitial.height >= 44);
  const posType = await reportPage.locator('.workbench-bar').evaluate(el => getComputedStyle(el).position);
  assert.equal(posType, 'fixed');
  await reportPage.evaluate(() => window.scrollTo(0, 800));
  const boxAfterScroll = await backLink.boundingBox();
  assert.equal(Math.round(boxAfterScroll.y), Math.round(boxInitial.y));

  await Promise.all([
    reportPage.waitForURL(url => new URL(url).pathname === '/'),
    backLink.click(),
  ]);
  await reportPage.waitForFunction(() => Boolean(document.querySelector('mcv-shell')?.state?.session));

  // Verify opening the same archived report.html offline via file:// hides dead link & shows offline note!
  const runId = reportHref.split('/')[2];
  const fileUrl = pathToFileURL(join(root, 'bridge', 'workflow-runs', runId, 'report.html')).href;
  const offlinePage = await context.newPage();
  await offlinePage.goto(fileUrl);
  assert.equal(await offlinePage.locator('#workbench-back-link').isHidden(), true);
  assert.equal(await offlinePage.locator('#workbench-offline-note').isVisible(), true);
  await offlinePage.close();
  await reportPage.close();

  assert.deepEqual(pageErrors, []);
});
