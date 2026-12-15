import {layoutAssets,layoutShot} from './layout-audit.mjs';
// Browser/UI contract only. No bridge, SDK, camera, actuator or network server.
// Static modules are fulfilled from this checkout. Every write is intercepted
// and checked against an allowlist. The marked 1024x684 chart follows the
// nominal 3088x2064 -> 1024x684 preview in test/test_mv_camera.py, not a photo.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdir, mkdtemp, readFile, writeFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {tmpdir} from 'node:os';
import {dirname, join, resolve} from 'node:path';
import test from 'node:test';
import {fileURLToPath} from 'node:url';
import {DEFAULT_XY_STEPS_PER_MM, Z_STEPS_PER_MM} from '../xy-scale-constants.js';

const here = dirname(fileURLToPath(import.meta.url)), ui = resolve(here, '..');
const {chromium} = createRequire(import.meta.url)(process.env.MCV_PLAYWRIGHT_PATH || 'playwright');
const origin = 'http://127.0.0.1:18081'; // Virtual origin, no socket is opened.
const outputs = resolve(process.env.MCV_LIVE_QA_OUTPUT || tmpdir());
const sha = data => createHash('sha256').update(data).digest('hex');
const group = {group_id:'offline-group-1', category:'未固化', design_id:'test', batch_id:'B', resin_batch:'R'};

async function exercise(browser, viewport, output, result) {
  const context = await browser.newContext({viewport, hasTouch:true, deviceScaleFactor:1,
    locale:'zh-CN', serviceWorkers:'block'});
  const page = await context.newPage();
  page.setDefaultTimeout(6000);
  const {requests, rejected, errors, screenshots} = result;
  page.on('pageerror', e => errors.push(e.message));
  const state = {mode:'mock', camera:false, evidence:'mock', frame:null, phase:'idle',
    panorama:null, revision:1, session:'ui-fixture', busy:false, stopped:false, armed:false,
    light:{available:true, enabled:true, percent:40, restore_percent:40},
    capture:{archive_enabled:false}, dataset:{group:null, focus_threshold:10}, logs:[], targets:[]};
  let rejectGroup = false;
  const posted = new Set();
  await context.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url()), path = url.pathname;
    if (url.origin === origin && req.method() === 'GET') {
      if (path === '/api/state') return route.fulfill({json:state});
      if (path === '/favicon.ico') return route.fulfill({status:204});
      if (path === '/xy-scale-constants.js') {
        // The running bridge normally serves a generated ES module here.
        // Read the same constants through the project's Node test adapter.
        const body = 'export const DEFAULT_XY_STEPS_PER_MM = ' + DEFAULT_XY_STEPS_PER_MM +
          ';\nexport const Z_STEPS_PER_MM = ' + Z_STEPS_PER_MM + ';\n';
        result.inputs['generated/xy-scale-constants.js'] = sha(body);
        return route.fulfill({contentType:'text/javascript', body});
      }
      const asset = path === '/' ? 'index.html' : path.slice(1);
      if (/^(?:index\.html|[\w-]+\.(?:js|css)|assets\/(?:icons\/)?[\w.-]+\.(?:svg|webp))$/.test(asset)) {
        const bytes = await readFile(join(ui, asset));
        result.inputs[asset] = sha(bytes);
        return route.fulfill({path:join(ui, asset)});
      }
    }
    if (url.origin === origin && req.method() === 'POST' && path === '/api/intents') {
      const {intent, args, request_id:id, protocol} = req.postDataJSON();
      const real = state.mode === 'real';
      const valid = real && (
        (intent === 'light.set' && state.light.available && Object.keys(args).length === 1 &&
         Number.isInteger(args.percent) && args.percent >= 0 && args.percent <= 100) ||
        (intent === 'light.probe' && !state.light.available && !Object.keys(args).length) ||
        (state.camera && state.evidence === 'camera' && state.frame && !state.panorama &&
          ((intent === 'camera.capture' && !Object.keys(args).length) ||
           (intent === 'dataset.capture' && args.group_id === state.dataset.group?.group_id &&
            args.role === 'pre_develop' && Object.keys(args).length === 2))));
      if (valid && protocol === 'mcv-web-v1' && id && !posted.has(id)) {
        posted.add(id);
        const fail = intent === 'dataset.capture' && rejectGroup;
        requests.push({intent, args, status:fail ? 503 : 200});
        if (fail) return route.fulfill({status:503, json:{error:'PHOTO_SAVE_FAILED', message:'采集保存失败'}});
        if (intent === 'light.set') Object.assign(state.light, {percent:args.percent, enabled:args.percent > 0});
        state.revision++;
        return route.fulfill({json:{accepted:true, duplicate:false}});
      }
      rejected.push(intent);
    } else rejected.push(req.method() + ' ' + path);
    return route.abort('blockedbyclient');
  });
  // Drive the app's own SSE, network-error and HTTP handlers without a live server.
  await context.addInitScript(() => {
    window.EventSource = class extends EventTarget {
      constructor(path) {super(); if (path !== '/api/events') throw Error('unexpected stream');}
      close() {}
    };
  });
  const [first, second] = await page.evaluate(() => [1, 2].map(number => {
    const canvas = document.createElement('canvas');
    canvas.width = 1024; canvas.height = 684;
    const g = canvas.getContext('2d');
    g.fillStyle = '#333'; g.fillRect(0, 0, 1024, 684);
    g.strokeStyle = '#aaa'; g.lineWidth = 2;
    for (let y = 42; y <= 642; y += 50) for (let x = 12; x < 1012; x += 50) g.strokeRect(x, y, 50, 50);
    g.fillStyle = '#fff';
    for (const x of [0, 984]) for (const y of [0, 644]) g.fillRect(x, y, 40, 40);
    g.strokeStyle = '#fff'; g.lineWidth = 6;
    g.beginPath(); g.arc(512, 342, 265, 0, Math.PI * 2); g.stroke();
    g.fillStyle = '#111'; g.fillRect(120, 290, 784, 104);
    g.fillStyle = '#fff'; g.font = 'bold 32px sans-serif'; g.textAlign = 'center';
    g.fillText('OFFLINE TEST CHART  ·  1024 × 684  ·  ' + number, 512, 335);
    g.font = '24px sans-serif'; g.fillText('离线尺寸夹具 · 非相机实拍', 512, 373);
    return canvas.toDataURL('image/png');
  }));
  const get = name => page.locator('[data-live-' + name + ']');
  const dialog = get('dialog'), photo = get('capture'), level = get('brightness'), image = get('image');
  const signal = get('signal');
  const send = async patch => {
    Object.assign(state, patch); state.revision++;
    await page.evaluate(snapshot => {
      document.querySelector('mcv-shell').events.dispatchEvent(new MessageEvent('state', {data:JSON.stringify(snapshot)}));
    }, state);
  };
  const snap = async name => {
    const filename = viewport.width + 'x' + viewport.height + '-' + name + '.png';
    const png = await page.screenshot({path:join(output, filename), animations:'disabled'});
    screenshots[filename] = sha(png);
    return png;
  };
  const checkLabel = async (locator, expected) => {
    await locator.waitFor({state:'visible'});
    const measurement = await locator.evaluate(node => {
      const range = document.createRange();
      range.selectNodeContents(node);
      const r = node.getBoundingClientRect(), text = range.getBoundingClientRect();
      const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      return {text:node.innerText.trim(), width:r.width, height:r.height, textWidth:text.width,
        singleLine:range.getClientRects().length === 1,
        fits:text.width > 0 && text.left >= r.left-1 && text.right <= r.right+1 &&
          text.top >= r.top-1 && text.bottom <= r.bottom+1 &&
          node.scrollWidth <= node.clientWidth+1 && node.scrollHeight <= node.clientHeight+1,
        onScreen:r.left >= -0.5 && r.top >= -0.5 && r.right <= innerWidth+0.5 && r.bottom <= innerHeight+0.5,
        accessible:!node.matches('button') || (!node.disabled && node.contains(hit))};
    });
    assert.equal(measurement.text, expected);
    assert.ok(measurement.singleLine && measurement.fits && measurement.onScreen && measurement.accessible,
      JSON.stringify(measurement));
    return measurement;
  };
  const enter = async () => {
    await get('fullscreen').tap();
    await dialog.waitFor({state:'visible'});
    const modal = await dialog.evaluate(el => {
      const box = el.getBoundingClientRect();
      const controls = [...el.querySelectorAll('input,button,a[href],select,textarea,[role="button"],[role="slider"]')]
        .filter(node => node.getClientRects().length);
      const fit = node => {
        const r = node.getBoundingClientRect();
        const hit = document.elementFromPoint(r.left + r.width/2, r.top + r.height/2);
        return r.left >= -0.5 && r.right <= innerWidth + 0.5 && r.top >= -0.5 && r.bottom <= innerHeight + 0.5 &&
          r.width >= 44 && r.height >= 44 && (node.disabled ? el.contains(hit) : node.contains(hit));
      };
      return {modal:el.matches(':modal'), complete:Math.abs(box.width-innerWidth) <= 1 && Math.abs(box.height-innerHeight) <= 1,
        controls:controls.length, allReachable:controls.every(fit),
        onlyExpected:controls.every(node => node.matches('[data-live-exit],[data-live-brightness],[data-live-capture]')),
        headerBlocked:[...document.querySelectorAll('#header button')].every(node => {
          const r = node.getBoundingClientRect();
          return !r.width || !node.contains(document.elementFromPoint(r.left + r.width/2, r.top + r.height/2));
        })};
    });
    assert.deepEqual(modal, {modal:true,complete:true,controls:3,allReachable:true,onlyExpected:true,headerBlocked:true});
    assert.doesNotMatch(await dialog.innerText(), /急停|停止|武装|回主页|手动控制|开始扫描|数据采集/);
    assert.ok(await get('bar').isVisible() && await get('percent').isVisible());
    result.controls = modal;
  };
  const leave = async (esc=false) => {
    if (esc) await page.keyboard.press('Escape'); else await get('exit').tap();
    await dialog.waitFor({state:'detached'});
    assert.ok(await get('fullscreen').isVisible());
    assert.ok(await page.evaluate(() => document.querySelector('mcv-live-view') === window.originalLive &&
      location.hash === '#detect' && document.querySelector('#header .global-stop').getBoundingClientRect().height > 0));
  };
  const blank = async name => {
    await signal.waitFor({state:'visible'});
    assert.equal((await signal.innerText()).trim(), '无信号');
    assert.ok(await photo.isDisabled() && !await image.isVisible(), name);
    assert.equal(await dialog.locator('img:visible,canvas:visible,video:visible').count(), 0);
    const r = await photo.boundingBox(), before = requests.length;
    await page.touchscreen.tap(r.x + r.width/2,r.y + r.height/2);
    assert.equal(requests.length, before);
    result.noSignal.push(name);
  };
  const decoded = async expected => {
    await page.waitForFunction(src => {
      const img = document.querySelector('[data-live-image]');
      return img?.complete && img.naturalWidth === 1024 && img.naturalHeight === 684 &&
        img.getAttribute('src') === src && img.getBoundingClientRect().width > 0 &&
        !document.querySelector('[data-live-capture]').disabled;
    }, expected);
    assert.equal(await signal.isVisible(), false);
  };
  const capture = async (intent, status, label) => {
    const before = requests.length;
    const response = page.waitForResponse(res => res.url().endsWith('/api/intents') &&
      res.request().postDataJSON().intent === intent);
    await photo.tap();
    assert.equal((await response).status(), status);
    await page.waitForFunction(text => document.querySelector('[data-live-feedback]')?.innerText.trim() === text, label);
    assert.ok(await get('feedback').isVisible());
    assert.deepEqual(requests.slice(before), [{intent,status,
      args:intent === 'dataset.capture' ? {group_id:group.group_id,role:'pre_develop'} : {}}]);
    result.capture.push({intent,status,feedback:await get('feedback').innerText()});
  };
  try {
    await layoutAssets(page);
    await page.goto(origin + '/#detect');
    assert.deepEqual(errors, []);
    await page.waitForFunction(() => document.querySelector('mcv-shell')?.state?.revision === 1);
    await page.evaluate(() => {window.originalLive = document.querySelector('mcv-live-view');});
    await page.evaluate(() => document.fonts.ready.then(() => true));
    await page.waitForFunction(() => !document.querySelector('mcv-live-view.d6-view-enter'));
    const dataToggle = page.locator('[data-dataset-toggle]');
    result.entryLabels = [
      await checkLabel(get('fullscreen'), '全屏'),
      await checkLabel(dataToggle, '数据采集'),
    ];
    await snap('entry');
    await enter();
    await blank('camera-closed');
    await snap('no-signal');
    await leave();
    await send({camera:true, phase:'live', frame:first});
    await enter();
    await blank('ordinary-mock');
    assert.ok(await level.isDisabled());
    await send({mode:'real', motor_power:true, motor_power_required:true, evidence:'mock'});
    await blank('real-mode-fallback');
    await send({mode:'mock', evidence:'camera'});
    await blank('mock-with-wrong-evidence');
    await send({mode:'real', evidence:'camera', frame:null});
    await blank('missing-frame');
    assert.deepEqual(requests, []);
    await send({frame:first});
    await decoded(first);
    result.fullscreenLabels = [
      await checkLabel(get('exit'), '退出'),
      await checkLabel(get('bar').locator('label'), '亮度'),
      await checkLabel(photo, '拍照'),
    ];
    await get('exit').focus();
    for (const next of [level, photo]) {
      await page.keyboard.press('Tab');
      assert.ok(await next.evaluate(node => node === document.activeElement));
    }
    await page.keyboard.press('Tab');
    assert.ok(await dialog.evaluate(el => document.activeElement === document.body || el.contains(document.activeElement)));
    result.tabInModal = true;
    const box = await image.evaluate(img => {
      const r = img.getBoundingClientRect(), style = getComputedStyle(img);
      const scale = Math.min(r.width/img.naturalWidth, r.height/img.naturalHeight);
      const width = scale*img.naturalWidth, height = scale*img.naturalHeight;
      return {fit:style.objectFit, opacity:style.opacity, width, height,
        x:r.x+(r.width-width)/2, y:r.y+(r.height-height)/2, scale};
    });
    assert.equal(box.fit, 'contain');
    assert.equal(box.opacity, '1');
    assert.ok(box.x >= -0.5 && box.y >= -0.5 && box.x+box.width <= viewport.width+0.5 &&
      box.y+box.height <= viewport.height+0.5);
    const png = await snap('offline-chart-fixture');
    // Measure the four white fiducials in actual compositor output, rather
    // than accepting an image box whose pixels are covered by another layer.
    box.corners = await page.evaluate(async ({url, box}) => {
      const image = new Image(); image.src = url; await image.decode();
      const c = document.createElement('canvas'); c.width = image.width; c.height = image.height;
      const g = c.getContext('2d'); g.drawImage(image, 0, 0);
      const samples = [];
      for (const u of [16, 1008]) for (const v of [16, 668]) {
        const pos = [Math.round(box.x + u*box.scale), Math.round(box.y + v*box.scale)];
        samples.push([...g.getImageData(...pos, 1, 1).data].slice(0,3));
      }
      return samples;
    }, {url:'data:image/png;base64,' + png.toString('base64'),box});
    assert.ok(box.corners.flat().every(channel => channel > 240), JSON.stringify(box));
    result.chart = box;
    await send({frame:second});
    await decoded(second);
    assert.ok(await level.isEnabled());
    const bar = await level.boundingBox();
    assert.ok(bar.width > bar.height);
    const touch = await context.newCDPSession(page);
    for (const [type, ratio] of [['touchStart',.4],['touchMove',.55],['touchMove',.71],['touchEnd',null]]) {
      const touchPoints = ratio ? [{x:bar.x+bar.width*ratio,y:bar.y+bar.height/2}] : [];
      await touch.send('Input.dispatchTouchEvent', {type,touchPoints});
    }
    await touch.detach();
    await page.waitForFunction(() => {
      const value = document.querySelector('mcv-shell').state.light.percent;
      return value >= 68 && value <= 78 &&
        document.querySelector('[data-live-percent]').innerText.includes(value + '%') &&
        Number(document.querySelector('[data-live-brightness]').value) === value;
    });
    result.lightTail = state.light.percent;
    assert.ok(requests.length && requests.every(r => r.intent === 'light.set'));
    assert.equal(requests.at(-1).args.percent, result.lightTail);
    await capture('camera.capture', 200, '已保存 · 仅照片');
    await leave(true);
    assert.equal(await page.locator('.live-light input').inputValue(), String(result.lightTail));
    await send({dataset:{...state.dataset,group}});
    await enter();
    await decoded(second);
    await capture('camera.capture', 200, '已保存 · 仅照片');
    await leave();
    const select = page.locator('mcv-dataset-capture-panel select[name="role"]');
    await dataToggle.tap();
    assert.equal(await select.isVisible(), false);
    await dataToggle.tap();
    assert.equal(await select.isVisible(), true);
    result.datasetToggleReachable = true;
    await select.selectOption('pre_develop');
    await enter();
    await decoded(second);
    await capture('dataset.capture', 200, '已保存 · 照片和 JSON');
    rejectGroup = true;
    await capture('dataset.capture', 503, '保存失败');
    const atLoss = requests.length;
    await send({evidence:'mock', frame:first});
    await blank('stream-replaced');
    await snap('no-signal-after-loss');
    await send({evidence:'camera', frame:second});
    await decoded(second);
    await send({frame:'data:image/png;base64,iVBORw0KGgo='});
    await blank('undecodable-png');
    await send({frame:second});
    await decoded(second);
    await page.evaluate(() => document.querySelector('mcv-shell').events.onerror());
    await blank('bridge-offline');
    assert.ok(await level.isDisabled());
    await send({frame:first});
    await decoded(first);
    await leave();
    assert.equal(await select.inputValue(), 'pre_develop');
    const doubleTap = async element => {
      const r = await element.boundingBox();
      assert.ok(r?.width && r.height, 'tap surface needs a visible area');
      const cx = r.x+r.width/2, cy = r.y+r.height/2;
      await page.touchscreen.tap(cx,cy);
      await page.touchscreen.tap(cx+9,cy+4);
    };
    // A single tap or two taps far apart must preserve the current view.
    const liveSurface = page.locator('.live-frame');
    await liveSurface.scrollIntoViewIfNeeded();
    const framed = await liveSurface.boundingBox();
    const x = framed.x+framed.width/2, y = framed.y+framed.height/2;
    await page.touchscreen.tap(x,y);
    assert.equal(await dialog.count(),0);
    await page.touchscreen.tap(x+56,y);
    assert.equal(await dialog.count(),0);
    await page.waitForTimeout(410);
    await doubleTap(liveSurface);
    await decoded(first);
    await doubleTap(dialog);
    await dialog.waitFor({state:'detached'});
    assert.equal(await select.inputValue(),'pre_develop');
    assert.equal(requests.length,atLoss);
    result.touchEntryExit = true;

    await send({armed:true, arm_mode:'once', z_limits:{up:false},
      position:{known:true,x_steps:3,y_steps:4,z_steps:35}});
    await enter();
    await send({armed:false});
    await dialog.waitFor({state:'detached'});
    assert.match(await page.locator('#toast').innerText(),/武装已解除/);
    await enter();
    await send({z_limits:{up:true}});
    await dialog.waitFor({state:'detached'});
    assert.match(await page.locator('#toast').innerText(),/上限位已触发/);
    await send({z_limits:{up:false}});
    await enter();
    await send({busy:true});
    await dialog.waitFor({state:'detached'});
    await send({busy:false});
    for(const motor_power of [false,null]){
      await enter();
      await send({motor_power});
      await dialog.waitFor({state:'detached'});
      assert.match(await page.locator('#toast').innerText(),/电机电源/);
      await send({motor_power:true});
    }
    result.stateChangeReturns = ['disarmed','upperLimit','busy','powerLost','powerUnknown'];

    // Move through the real manual page, using the same intercepted SSE source.
    const navigate = route => page.evaluate(id => document.querySelector('mcv-shell').navigate(id),route);
    const savedState = () => page.evaluate(() => {
      const shell = document.querySelector('mcv-shell');
      return {route:shell.route,step:shell.currentFlowStep(),origin:shell.toolOrigin,armed:shell.state.armed,
        position:shell.state.position,light:shell.state.light.percent,gear:shell.querySelector('mcv-jog')?.view.steps};
    });
    await navigate('work');
    const workspaceCamera = page.locator('mcv-work img[data-camera-source="camera"]');
    await workspaceCamera.waitFor({state:'visible'});
    await page.waitForFunction(() => !document.querySelector('mcv-work.d6-view-enter'));
    await workspaceCamera.scrollIntoViewIfNeeded();
    const checkpoint = await savedState();
    await doubleTap(workspaceCamera);
    await decoded(first);
    await send({frame:second});
    await decoded(second);
    await doubleTap(dialog);
    await dialog.waitFor({state:'detached'});
    assert.deepEqual(await savedState(),checkpoint);
    assert.equal(await page.locator('mcv-live-view[floating]').count(),0);
    result.workflowReturn = checkpoint;
    const hit=await workspaceCamera.boundingBox();
    await page.mouse.move(hit.x+hit.width/2,hit.y+hit.height/2);
    for(const frame of [second,first]){
      await page.mouse.down();
      await send({frame});
      await page.mouse.up();
    }
    await decoded(first);
    await get('exit').click();
    await dialog.waitFor({state:'detached'});
    assert.deepEqual(await savedState(),checkpoint);
    result.mouseDuringFrames = true;
    // No alert may obscure the manual-page evidence.
    await page.locator('#toast mcv-toast').waitFor({state:'detached'});
    await send({armed:true,frame:first,z_limit_fitted:{up:true,down:false},
      z_soft_limit:{enabled:true,ready:true,remaining_steps:35,floor_steps:0,max_down_steps:100,reason:''}});
    await navigate('jog');
    const manual = page.locator('mcv-jog [data-manual-camera]');
    await manual.waitFor({state:'visible'});
    await page.waitForFunction(() => document.querySelector('[data-manual-camera] img')?.naturalWidth > 0);
    await page.waitForFunction(() => !document.querySelector('mcv-jog.d6-view-enter'));
    await snap('manual-chart-fixture');
    await layoutShot(page,'07c-manual-live',false);
    const light = page.locator('[data-manual-light] input');
    assert.equal(await light.inputValue(),String(result.lightTail));
    await light.focus();
    await page.keyboard.press('ArrowRight');
    await page.waitForFunction(percent => document.querySelector('mcv-shell').state.light.percent === percent, result.lightTail+1);
    const before = await savedState();
    await doubleTap(manual);
    await decoded(first);
    assert.equal(await level.inputValue(),String(before.light));
    rejectGroup = false;
    await capture('dataset.capture', 200, '已保存 · 照片和 JSON');
    await doubleTap(dialog);
    await dialog.waitFor({state:'detached'});
    assert.deepEqual(await savedState(),before);
    await doubleTap(manual);
    await decoded(first);
    await page.evaluate(() => document.querySelector('mcv-shell').events.onerror());
    await blank('manual-bridge-offline');
    await send({frame:second});
    await decoded(second);
    await get('exit').tap();
    await dialog.waitFor({state:'detached'});
    assert.deepEqual(await savedState(),before);
    result.manualReturn = before;
    await send({frame:'data:image/png;base64,iVBORw0KGgo='});
    await manual.locator('[data-no-signal]').waitFor();
    assert.equal(await manual.locator('img').count(),0);
    await send({frame:first});
    await page.waitForFunction(()=>document.querySelector('[data-manual-camera] img')?.naturalWidth>0);
    // Leave in the same task as the release, well inside the 200 ms throttle.
    await light.evaluate(async input => {
      const shell = input.closest('mcv-shell');
      for(const value of [42,81]){
        input.value=String(value);
        input.dispatchEvent(new Event('input',{bubbles:true}));
      }
      input.dispatchEvent(new Event('change',{bubbles:true}));
      await shell.navigate('work');
      await shell.navigate('jog');
    });
    await page.waitForFunction(()=>document.querySelector('mcv-shell').state.light.percent===81);
    assert.equal(await light.inputValue(),'81');
    result.rapidExitLight = 81;
    result.brokenFrameCleared = true;
    await send({armed:false,scan_focus:null,focus_requirements:{
      preflight_reason:'Z 下限位未装，下行尚未放行。可人工跳过对焦'
    }});
    const atFocus = requests.length;
    await page.locator('.manual-focus').tap();
    await page.locator('mcv-work [data-action="scan.focus"]').waitFor();
    assert.match(await page.locator('.work .audit').innerText(),/下行尚未放行/);
    assert.ok(await page.locator('[data-action="scan.focus"]').isDisabled());
    assert.equal(requests.length,atFocus);
    result.manualFocusEntry = true;
    await navigate('detect');
    await page.evaluate(() => {window.originalLive = document.querySelector('mcv-live-view');});
    assert.equal(await select.inputValue(),'pre_develop');
    assert.equal(await page.locator('.live-light input').inputValue(),'81');
    await send({frame:first});
    const afterManual = requests.length;
    await send({busy:true});
    assert.ok(await get('fullscreen').isDisabled());
    await send({busy:false});
    await enter();
    await decoded(first);
    await send({confirmation:{kind:'motion',id:'offline-check',expires_at:Date.now()/1000+20}});
    await dialog.waitFor({state:'detached'});
    assert.ok(await get('fullscreen').isDisabled());
    assert.ok(await page.locator('#modal mcv-confirm').isVisible());
    result.busyBlocked = result.confirmationRestored = true;
    assert.equal(requests.length, afterManual);
    assert.deepEqual(requests.filter(r => r.intent !== 'light.set').map(r => r.intent),
      ['camera.capture','camera.capture','dataset.capture','dataset.capture','dataset.capture']);
    assert.deepEqual(rejected, []);
    assert.deepEqual(errors, []);
    result.status = 'passed';
  } catch (error) {
    result.failure = error.message.slice(0,400);
    await snap('failure-offline-fixture').catch(() => {});
    throw error;
  } finally {
    await context.close();
  }
}

test('full-screen live view: offline camera contract, controls and loss of signal', {timeout:90000}, async t => {
  await mkdir(outputs,{recursive:true});
  const output = await mkdtemp(join(outputs, 'fullscreen-'));
  const evidence = {scope:'Isolated browser UI contract with intercepted requests and a labelled resolution chart. No physical camera, hardware, bridge or file-saving backend.', cases:[]};
  console.log('Full-screen UI evidence:', output);
  const browser = await chromium.launch({headless:true, executablePath:process.env.MCV_QA_BROWSER,
    args:['--disable-background-networking','--disable-gpu','--host-resolver-rules=MAP * ~NOTFOUND']});
  try {
    for (const viewport of [{width:800,height:480},{width:1920,height:1080}]) {
      await t.test(viewport.width + ' x ' + viewport.height, async () => {
        const result = {viewport,deviceScaleFactor:1, status:'failed', noSignal:[], inputs:{},
          errors:[], rejected:[], requests:[], screenshots:{}, capture:[]};
        evidence.cases.push(result);
        await exercise(browser,viewport,output,result);
      });
    }
  } finally {
    await browser.close();
    evidence.test = sha(await readFile(fileURLToPath(import.meta.url)));
    evidence.status = evidence.cases.length === 2 && evidence.cases.every(c => c.status === 'passed') ? 'passed' : 'failed';
    await writeFile(join(output, 'summary.json'), JSON.stringify(evidence, null, 2)+'\n');
  }
});
