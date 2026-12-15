import {layoutAssets,layoutShot,layoutEnabled} from './layout-audit.mjs';
// Run from MicroCleaningVision with node webui/qa/six-step.mjs.
// This fixture never receives a bridge URL. All intents target its own loopback Mock.
import assert from 'node:assert/strict';
import { once } from 'node:events';
import { createHash, randomInt } from 'node:crypto';
import { mkdir, mkdtemp, readFile, writeFile } from 'node:fs/promises';
import { spawn } from 'node:child_process';
import { createInterface } from 'node:readline';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const legacy=process.argv.includes('--legacy');
const project = dirname(dirname(dirname(fileURLToPath(import.meta.url))));
const pw = process.env.MCV_PLAYWRIGHT_PATH || join(project, 'node_modules', 'playwright');
const { chromium } = await import(pathToFileURL(join(pw, 'index.mjs')).href);
const root = await mkdtemp(join(tmpdir(), 'mcv-six-'));
const screens = resolve(process.env.MCV_SIX_SCREENS || join(root, 'screens'));
const pin = String(randomInt(100000, 1000000));
await mkdir(screens, {recursive:true});
await writeFile(join(root, 'kiosk.local.json'), JSON.stringify({pin,port:0}));
console.log('MOCK · temporary evidence', root, 'screens', screens);

// Keep tile count / motion protocol intact, only downsample the Mock sensor.
// The browser approves the whole focus run. The fixture answers unrelated movement prompts.
const fixture = `
import json, sys, threading
from pathlib import Path
import cv2, numpy as np
from demo.web_bridge import Bridge, Server
from demo import xy_scan
sys.path.insert(0,'test')
from test_scan_workflow import send
from vision.test_xy_registration import sweeps

root = Path(sys.argv[1])
# The fake COM name is shared across test runners. Keep all leases inside this Mock process's sandbox.
from microcleaning.control_system.serial import resource_lease
resource_lease.DEFAULT_LOCK_DIR = root / 'hardware_locks'
plan = xy_scan.plan_scan
xy_scan.plan_scan = lambda width,height,**kwargs: plan(width,height,frame_width_px=64,frame_height_px=43,pixel_pitch_mm=.01375)
original = xy_scan.execute_scan
def scan(*args, **kwargs):
    if (root/'fail').exists():
        raise OSError("模拟写盘失败，请检查存储")
    return original(*args, **kwargs)
xy_scan.execute_scan = scan
bridge = Bridge(root/'bridge',mode='mock',config_path=root/'kiosk.json',timeout=12,tick=.01)
assert bridge.mode == "mock"
frames = type(bridge.frames)
preview = frames.preview
def focus_sample(self):
    if (root/'flat').exists():
        return np.full((100,100,3),112,np.uint8)
    return preview(self)
frames.preview = focus_sample
inbox = bridge.root/'calibration'/'inbox'
inbox.mkdir(parents=True,exist_ok=True)
def ruler(faint):
    data = dict(source='synthetic', ruler_id='MOCK', method='ruler', pitch_um=100)
    for axis in ('x','y'):
        data[axis]=[]
        for i,sweep in enumerate(sweeps(axis,faint=faint)):
            batch=[]
            for pulse,image in sweep:
                name=f'{axis}-{i}-{pulse}.png'
                (inbox/name).write_bytes(cv2.imencode('.png',image)[1].tobytes())
                batch.append([pulse,name])
            data[axis].append(batch)
    (inbox/'hardware.txt').write_text("MOCK")
    (inbox/'batch.json').write_text(json.dumps(data))
def reply():
    seen=set()
    with bridge.changed:
        while not bridge.closed.is_set():
            request=bridge.confirm.poll_request()
            active = any((bridge.state.get(key) or {}).get('scope') == 'autofocus'
                         and bridge.state[key].get('status') in ('positioning','focusing')
                         for key in ('scan_focus', 'target_focus'))
            if request and request['kind']=='motion' and not active and request.get('scope') not in ('autofocus','scan','calibration') and bridge.state['phase']!='scanning' and request['id'] not in seen:
                seen.add(request['id'])
                send(bridge,'confirm',{'id':request['id'],'answer':True})
            bridge.changed.wait(.01)
server = Server(('127.0.0.1',0),bridge)
threading.Thread(target=reply, daemon=True).start()
threading.Thread(target=server.serve_forever, daemon=True).start()
print('http://127.0.0.1:'+str(server.server_port),flush=True)
try:
    for cmd in sys.stdin:
        ruler(cmd.strip()=='faint')
        print('imported',flush=True)
finally:
    bridge.close()
    server.shutdown()
    server.server_close()
    assert not any(b'PUMP' in line for line in bridge.serial.writes)
`;
const browser = await chromium.launch({headless:true, executablePath:process.env.MCV_QA_BROWSER||undefined});
const errors = [];
const failedScanViews = [];
let page, child, output, closed;
const click = name=>page.getByRole('button',{name,exact:true}).click();
const field = name=>page.locator('[data-action="'+name+'"]');
const state = ()=>page.evaluate(()=>document.querySelector('mcv-shell').state);
async function wait(fn) {
  await page.waitForFunction(fn,null,{timeout:55000});
}
async function stop() {
  await page?.close();
  if (!child) return;
  child.stdin.end();
  const [exitCode] = await closed;
  assert.equal(exitCode,0);
}
async function start() {
  await stop();
  child = spawn(process.env.MCV_QA_PYTHON || 'python',['-B','-u','-c',fixture,root],{
    cwd:project,windowsHide:true,stdio:['pipe','pipe','inherit'],
    env:{...process.env,PYTHONUTF8:'1',TMPDIR:root,TEMP:root,TMP:root,MCV_DATA_DIR:join(root,'dataset')},
  });
  closed=once(child,'close');
  output=createInterface({input:child.stdout})[Symbol.asyncIterator]();
  const {value:url}=await output.next();
  assert.match(url,/^http:\/\/127\.0\.0\.1:\d+$/);
  page=await browser.newPage({viewport:{width:1280,height:800},locale:'zh-CN',hasTouch:process.argv.includes('--calibration')});
  page.setDefaultTimeout(5500);
  page.on('pageerror',error=>{console.error('pageerror',error.message);errors.push(error.message)});
  page.on('response',async r=>{
    // A restart deliberately closes the page while the Mock may still be
    // replying. Log status synchronously without reading a discarded body.
    if (!r.ok() && r.request().method()==='POST') console.log('HTTP',r.status(),r.request().url());
  });
  await layoutAssets(page);
  await page.goto(url+'/#work');
  await wait(()=>document.querySelector('mcv-shell')?.state?.mode==='mock');
}
async function shot(label) {
  assert.deepEqual(errors,[]);
  await page.evaluate(()=>document.fonts.ready);
  await page.screenshot({path:join(screens,label+'.png'), animations:'disabled'});
  const alias={'01-origin-normal':'01a-origin','01-low-confidence':'01f-low','01-compare':'02c-compare','02-draw':'03b-editor',
    '02-targets':'03c-marks','04-adjust':'04b-adjust','04-checked':'04c-checked','05-review':'05b-review','06-force':'06a-report',
    '01-restart-after-restore':'01g-restart','01-scan-failed':'02d-failed'};
  if(alias[label]&&!(label==='02-draw'&&await state().then(s=>s.scan_focus?.status==='skipped')))await layoutShot(page,alias[label]);
  console.log('OK',label);
}
async function checkFailure(label) {
  await wait(()=>!document.querySelector('mcv-shell').state.busy);
  await shot(label);
  failedScanViews.push(await page.locator('.work').evaluate(work=>{
    const controls=work.querySelector('.work-scanning-controls');
    const stop=controls.querySelector('[data-action="stop"]').getBoundingClientRect();
    const card=controls.getBoundingClientRect();
    const notice=work.querySelector('.audit [role="alert"]');
    const label=notice.innerText;
    const caption=work.querySelector('.stage-caption').innerText;
    return {
      failedStatus:notice.getBoundingClientRect().height>0&&label.includes('扫描失败')&&!label.includes('待扫描'),
      failedCaption:caption.includes('扫描失败')&&!caption.includes('待扫描'),
      stopFullyVisible:stop.top>=card.top&&stop.bottom<=Math.min(card.bottom,innerHeight)
    };
  }));
}
async function step(n) {
  await page.locator('.six[data-step="'+n+'"]').waitFor();
  const menu=page.locator('#header .step-menu');
  const summary=menu.locator('summary');
  assert.equal(await summary.isVisible(),true);
  assert.equal(await summary.locator('.step-count').innerText(),n+' / 6');
  await summary.click();
  await menu.locator('.workflow-steps').waitFor({state:'visible'});
  assert.equal(await page.locator('.workflow-steps li').count(),6);
  assert.match(await page.locator('.workflow-steps [aria-current]').innerText(),new RegExp('^'+n));
  assert.equal(await menu.locator('.workflow-steps [aria-current]').innerText(),
    n+' '+await summary.locator('strong').innerText());
  await summary.click();
  await menu.locator('.workflow-steps').waitFor({state:'hidden'});
  assert.equal(await page.locator('.six-guide details[open]').count(),0);
}
async function arm() {
  if (!(await state()).focus_requirements.armed_session) {
    await click('持续武装');
    await wait(()=>document.querySelector('mcv-shell').state.focus_requirements.armed_session);
  }
}
async function authorizeFocus(){
  const modal=page.getByRole('dialog',{name:'授权本次自动对焦？'});
  await modal.waitFor();
  const pending=(await state()).confirmation;
  assert.equal(pending.scope,'autofocus');
  assert.ok(await modal.getByRole('button',{name:'停止',exact:true}).isEnabled());
  await modal.getByRole('button',{name:'确认本次对焦',exact:true}).click();
  await modal.waitFor({state:'hidden'});
  console.log('OK one operator confirmation for autofocus');
}
async function originFocus(low) {
  const menu=page.locator('#header .step-menu summary');
  assert.match(await menu.innerText(),/自动对焦/);
  assert.equal(await field('detect').count(),0);
  // Set up Z through the bridge's normal, guarded jog. No direct ledger edits.
  assert.ok(await page.evaluate(()=>document.querySelector('mcv-shell').send('jog',{direction:'UP',steps:500})));
  await wait(()=>{const s=document.querySelector('mcv-shell').state;return !s.busy&&s.focus_requirements.z_window_ready});
  if(low)await writeFile(join(root,'flat'),'yes');
  await shot('01-origin-'+(low?'flat':'normal'));
  await field('scan.focus').click();
  await authorizeFocus();
  await wait(()=>{const s=document.querySelector('mcv-shell').state;return !s.busy&&s.scan_focus&&s.scan_focus.status!=='focusing'});
  const f=(await state()).scan_focus;
  assert.equal(f.status,low?'low_confidence':'focused',JSON.stringify([f.message,f.reason]));
  if(low){
    await shot('01-low-confidence');
    assert.equal(f.Z_focus,null);
    await click('跳过并留痕');
    await wait(()=>document.querySelector('mcv-shell').state.scan_focus.status==='skipped');
    assert.equal((await state()).scan_focus.previous.attempt_id,f.attempt_id);
  }
  await page.locator('[data-fixed-height]').waitFor();
  assert.match(await menu.innerText(),/扫描全图/);
}

async function scan(fail=false,low=false) {
  if (!await page.locator('.work-mock-scan').count()) await click('MOCK 全流程');
  if (!(await state()).camera) {
    await page.locator('.work .stage .primary[data-action="camera.open"]').click();
    await wait(()=>document.querySelector('mcv-shell').state.camera);
  }
  await click('人工归零');
  await page.locator('#modal mcv-confirm button',{hasText:'确认'}).click();
  await wait(()=>!document.querySelector('mcv-shell').state.busy);
  const zeroed=await state();
  assert.equal(zeroed.position.known,true,JSON.stringify([zeroed.error,zeroed.position.status,zeroed.logs.slice(-2)]));
  await arm();
  if(legacy){
    // An existing direct-scan client intentionally has no focus_first field.
    assert.ok(await page.evaluate(()=>document.querySelector('mcv-shell').send('detect',{size_mm:3})));
  }else{
    if(fail)await click('跳过并留痕');
    else await originFocus(low);
    await field('detect').first().waitFor();
    assert.ok(await page.locator('.work .audit [data-scan-footprint]').count());
    if(!fail&&!low)await layoutShot(page,'02a-plan');
    await click('扫描 3×3 mm');
  }
  if(!fail){
    const modal=page.getByRole('dialog',{name:'授权本次扫描？'});
    await modal.waitFor();
    assert.equal((await state()).confirmation.scope,'scan');
    assert.ok(await modal.getByRole('button',{name:'停止',exact:true}).isEnabled());
    await modal.getByRole('button',{name:'确认本次扫描',exact:true}).click();
    await modal.waitFor({state:'hidden'});
    console.log('OK one operator confirmation for scan');
    await page.locator('.scan-route').waitFor();
    const stream=page.locator('img[data-camera-source="mock"]');
    await stream.waitFor();
    const first=await stream.getAttribute('src');
    assert.match(first,/^data:image\/jpeg/);
    await page.waitForFunction(initial=>{
      const next=document.querySelector('.work img[data-camera-source="mock"]')?.getAttribute('src');
      return next&&next!==initial;
    },first);
    assert.equal(await page.locator('.scan-route .scan-grid').count(),1);
    if(!low && !legacy){
      for(const [width,height] of [[800,480],[1920,1080]]){
        await page.setViewportSize({width,height});
        await shot(width+'x'+height+'-scan-live');
        await layoutShot(page,'02b-scan',false);
        assert.ok(await page.locator('.scan-grid').isVisible());
        assert.ok(await stream.isVisible());
      }
      await page.setViewportSize({width:1280,height:800});
    }else await shot('scan-live');
    console.log('OK distinct scan preview frames');
  }
  if (fail) {
    await wait(()=>document.querySelector('mcv-shell').state.scan?.status==='failed');
    assert.match(await page.locator('#content').innerText(),/扫描失败|写盘失败/);
    await checkFailure('01-scan-failed');
    return;
  }
  await wait(()=>{const s=document.querySelector('mcv-shell').state;return s.phase==='review'||s.error});
  assert.equal((await state()).panorama.frame_count,35);
  await step(legacy?2:3);
}
async function draw(x,y) {
  const before=(await state()).targets.length;
  await click('＋ 添加人工形状');
  await click('矩形');
  const box=await page.locator('[data-editor-canvas]').boundingBox();
  let left=box.x+box.width*x,top=box.y+box.height*y,dx=47,dy=36;
  if(layoutEnabled){
    // Use the same source pixels at both UI revisions, independently of zoom.
    const origin=await page.locator('mcv-annotation').evaluate((view,[x,y])=>{
      const {width,height}=view.dimensions();
      return {...view.imageToClient([width*x,height*y]),scale:view.editor.view.scale};
    },[x,y]);
    left=origin.x;top=origin.y;dx=20*origin.scale;dy=16*origin.scale;
  }
  await page.mouse.move(left,top);
  await page.mouse.down();
  await page.mouse.move(left+dx,top+dy,{steps:6});
  await page.mouse.up();
  if (!before) await shot('02-draw');
  await click('完成 → 全图审核');
  await step(legacy?2:3);
  const targets=(await state()).targets;
  assert.equal(targets.length,before+1);
  return targets.at(-1).id;
}
async function focus(low=false) {
  await click('去对焦 →');
  await step(3);
  assert.equal((await state()).mode,'mock');
  assert.equal(await field('workflow.adaptive').count(),1);
  // Render a copy of the old workflow in isolation. Never change the Mock bridge mode.
  const variants=await page.evaluate(async()=>{
    const {workspace}=await import('./six-step.js');
    const state=document.querySelector('mcv-shell').state;
    return ['real',undefined].map(mode=>{
      const root=document.createElement('template');
      root.innerHTML=workspace({...state,mode},{online:true,deviceControls:'',views:{focus:''}});
      return {label:root.content.querySelector('.six-strategy strong')?.textContent,
        switch:!!root.content.querySelector('[data-action="workflow.adaptive"]')};
    });
  });
  for(const variant of variants)assert.deepEqual(variant,{label:'稳健对焦',switch:false});
  if ((await state()).focus_requirements.strategy!=='adaptive') await click('旧版自适应对照');
  await wait(()=>document.querySelector('mcv-shell').state.focus_requirements.strategy==='adaptive');
  assert.equal(await field('workflow.adaptive').innerText(),'旧版自适应对照 · 切回稳健');
  console.log('OK legacy strategy · Mock only, real and unknown modes have no switch');
  await arm();
  if (!(await state()).focus_requirements.z_window_ready) {
    await click('Z+500');
    await wait(()=>{const s=document.querySelector('mcv-shell').state;return !s.busy&&s.focus_requirements.z_window_ready});
  }
  if (low) await writeFile(join(root,'flat'),'yes');
  await click('移到目标并对焦');
  await authorizeFocus();
  await wait(()=>{const s=document.querySelector('mcv-shell').state;return !s.busy&&s.target_focus});
  const f=(await state()).target_focus;
  assert.equal(f.status,low?'low_confidence':'focused',JSON.stringify([f.reason,f.message]));
  assert.equal(f.settings.search_mode,'adaptive');
  if (!low) {
    assert.equal(f.samples.at(-1).phase,'verify');
    assert.ok(await page.locator('.six-chart circle').count()>10);
    assert.match(await page.locator('.six-chart svg').textContent(),/µm/);
  }
  await shot(low?'03-low-confidence':'03-adaptive');
}
async function locateAtScanZ(){
  const before=await state();
  assert.equal(before.workflow.order,'focus_first');
  assert.equal(before.scan.fixed_z_steps,before.scan_focus.z_steps);
  assert.equal(before.position.z_steps,before.scan_focus.z_steps);
  await click('去微调 →');
  await step(4);
  await arm();
  await click('移到目标');
  await wait(()=>{const s=document.querySelector('mcv-shell').state;return !s.busy&&s.target_focus?.source==='scan_origin'});
  const s=await state();
  assert.equal(s.position.z_steps,before.scan_focus.z_steps);
  assert.equal(s.target_focus.scan_focus_id,before.scan_focus.attempt_id);
  if(before.scan_focus.status==='skipped')assert.equal(s.target_focus.Z_focus,null);
}
async function finish(choice) {
  await click(legacy&&choice==='skip'?'提前结束并保存':'保存报告 →');
  await wait(()=>document.querySelector('mcv-shell').state.workflow.stage==='done');
  await wait(()=>!document.querySelector('mcv-shell').state.busy);
  await step(6);
  const w=(await state()).workflow;
  const dir=join(root,'bridge','workflow-runs',w.run_id);
  const manifest=JSON.parse(await readFile(join(dir,'sha256.json')));
  for (const [name,hash] of Object.entries(manifest)) {
    assert.equal(createHash('sha256').update(await readFile(join(dir,name))).digest('hex'),hash);
  }
  const report=JSON.parse(await readFile(join(dir,'report.json')));
  assert.equal(report.spray.pump_connected,false);
  if(!legacy){
    assert.equal(report.order,'focus_first');
    assert.equal(report.scan_focus.status,choice==='skip'?'skipped':'focused');
    assert.equal(report.scan_focus.z_steps,w.scan_focus.z_steps);
    if(choice==='skip'){
      assert.equal(report.scan_focus.Z_focus,null);
      assert.equal(report.scan_focus.previous.status,'low_confidence');
    }
    await writeFile(join(screens,'focus-'+choice+'.json'),JSON.stringify({
      status:report.scan_focus.status,order:report.order,z_steps:report.scan_focus.z_steps,
      prior:report.scan_focus.previous?.status,reportSha256:manifest['report.json'],
      checkedFiles:Object.keys(manifest).length
    },null,2));
  }
  assert.equal(report.recheck.decisions.at(-1).choice,choice);
  assert.deepEqual(report.recheck.visits,w.visits);
  assert.match(await page.locator('.workflow-report').innerText(),/已保存到本机/);
  await shot('06-'+choice);
  const [html]=await Promise.all([
    page.context().waitForEvent('page'),
    page.getByRole('link',{name:'打开 HTML'}).click(),
  ]);
  await html.waitForLoadState('domcontentloaded');
  const text=await html.locator('body').innerText();
  assert.match(text,choice==='force'?/强制继续/:/跳过/);
  if (choice==='force') {
    assert.match(text,/需复核/);
    await html.screenshot({path:join(screens,'06-html.png'),animations:'disabled'});
  }
  await html.close();
}
async function maintenance() {
  await page.locator('[data-logo]').hover();
  await page.mouse.down();
  await page.locator('#modal input').waitFor();
  await page.mouse.up();
  await page.locator('#modal input').fill(pin);
  await field('pin.submit').click();
  await click('XY 标定');
  await click('离线导入');
  for (const cmd of ['faint','normal']) {
    child.stdin.write(cmd+'\n');
    assert.equal((await output.next()).value,'imported');
    await click('量测已导入图像');
    if (cmd==='faint') {
      await page.locator('.six-cal [role="alert"]').waitFor();
      assert.match(await page.locator('.six-cal').innerText(),/漏检/);
    } else {
      await page.locator('.six-cal table').waitFor();
      assert.equal(await field('calibration.approve').count(),0);
      assert.match(await page.locator('.six-cal').innerText(),/合成候选，不可生效/);
    }
    await shot('maintenance-'+cmd);
  }
  await page.locator('.six-cal [data-action="overlay.close"]').click();
  await click('退出标定');
}
async function calibrationWizard(){
  // Real Bridge, Mock camera and board. Normal jog establishes the available Z window.
  if(!await page.locator('.work-mock-scan').count())await click('MOCK 全流程');
  await page.locator('.work .stage [data-action="camera.open"]').click();
  await wait(()=>document.querySelector('mcv-shell').state.camera);
  await click('人工归零');
  await page.locator('#modal mcv-confirm button.primary').click();
  await wait(()=>!document.querySelector('mcv-shell').state.busy);
  await arm();
  assert.ok(await page.evaluate(()=>document.querySelector('mcv-shell').send('jog',{direction:'UP',steps:500})));
  await wait(()=>{const s=document.querySelector('mcv-shell').state;return !s.busy&&s.focus_requirements.z_window_ready});
  await page.locator('[data-logo]').hover();
  await page.mouse.down();
  await page.locator('#modal input').waitFor();
  await page.mouse.up();
  await page.locator('#modal input').fill(pin);
  await field('pin.submit').click();
  await layoutShot(page,'08-menu');
  await click('XY 标定');
  const book=page.locator('.cal-work');
  const shotBoth=async label=>{
    for(const [width,height] of [[800,480],[1920,1080]]){
      await page.setViewportSize({width,height});
      await shot(width+'x'+height+'-'+label);
      await layoutShot(page,({'prepare':'08a','focus-ready':'08b','plan-X':'08c','plan-Y':'08d','verify':'08e'})[label]+'-'+label,false);
      assert.deepEqual(await book.evaluate(host=>[...host.querySelectorAll('header,footer,.cal-stage,.cal-controls,button:not(.text-button)')].flatMap(n=>{
        const r=n.getBoundingClientRect();
        return r.width>0&&(r.left<-1||r.right>innerWidth+1||r.bottom>innerHeight+1||r.top<0||n.scrollWidth>n.clientWidth+1||n.scrollHeight>n.clientHeight+2)?[[n.tagName,n.textContent.slice(0,18),n.scrollWidth,n.clientWidth,n.scrollHeight,n.clientHeight]]:[];
      })),[]);
    }
    await page.setViewportSize({width:800,height:480});
  };
  await page.setViewportSize({width:800,height:480});
  for(const [i,name] of ['MCV','M1'].entries()){
    await field('cal.edit').nth(i).tap();
    for(const k of name)await page.locator('#modal').getByRole('button',{name:k,exact:true}).tap();
    await click('确定');
  }
  await click('10 µm');
  await shotBoth('prepare');
  await click('去对焦');
  await shotBoth('focus-ready');
  await click('自动对焦');
  await authorizeFocus();
  await book.locator('[data-focus-latest]').waitFor();
  await page.waitForFunction(()=>document.querySelectorAll('.cal-work .focus-plot circle').length>=8);
  await shot('focus-live');
  await wait(()=>!document.querySelector('mcv-shell').state.busy);
  assert.equal((await state()).calibration_focus,true);
  assert.equal((await state()).scan_focus.status,'focused');
  await click('准备 X 轴');
  for(const axis of ['X','Y']){
    await page.getByRole('button',{name:'采集 '+axis+' 轴',exact:true}).waitFor();
    await shotBoth('plan-'+axis);
    await click('采集 '+axis+' 轴');
    const dialog=page.getByRole('dialog',{name:'授权本轴标定？'});
    await dialog.waitFor();
    assert.equal((await state()).confirmation.scope,'calibration');
    await shot('authorize-'+axis);
    await dialog.getByRole('button',{name:'确认本轴标定'}).tap();
    await dialog.waitFor({state:'hidden'});
    await wait(()=>!document.querySelector('mcv-shell').state.busy);
    const cal=(await state()).calibration;
    assert.equal(cal.wizard.status,axis==='X'?'x_done':'verified',JSON.stringify(cal.wizard));
    console.log('OK',axis,cal.wizard.status,'frames',cal.wizard.frames,'verification',cal.wizard.verification[axis.toLowerCase()].relative_error);
    await click(axis==='X'?'去 Y 轴':'复核结果');
  }
  await book.locator('.cal-comparison table').waitFor();
  await shotBoth('verify');
  assert.equal((await state()).armed,false);
  assert.equal((await state()).calibration.candidate.source,'synthetic');
  assert.equal(await field('calibration.approve').count(),0);
  await click('退出标定');
  await book.waitFor({state:'hidden'});
  const end=await state();
  assert.ok(!end.calibration?.wizard&&!end.scan_focus&&!end.calibration_focus&&!end.armed);
  assert.deepEqual(errors,[]);
  console.log('OK no calibration consent or focus after exit');
}
try {
  await start();
  if(process.argv.includes('--calibration'))await calibrationWizard();
  else {
  await layoutShot(page,'00a-entry');
  await scan();
  await click('← 扫描与对照');
  await step(legacy?1:2);
  await click('重建对照');
  await wait(()=>document.querySelector('mcv-shell').state.workflow.alignment);
  const aligned=(await state()).workflow.alignment;
  assert.equal(aligned.for_positioning,false);
  assert.ok(aligned.success||aligned.reason);
  await wait(()=>[...document.querySelectorAll('.six-compare img')].filter(i=>i.naturalWidth).length===2);
  assert.doesNotMatch(await page.locator('.six').innerText(),/rejected_edges|insufficient_overlap/);
  await shot('01-compare');
  await click('在原图标点 →');
  await layoutShot(page,'03a-start');
  const first=await draw(.43,.42);
  const second=await draw(.56,.59);
  await field('target.review').last().click();
  await wait(()=>!document.querySelector('mcv-shell').state.targets[1].included);
  await field('target.select').first().click();
  await page.waitForFunction(id=>document.querySelector('mcv-shell').state.selected===id,first);
  const area=Number(await page.locator('[data-shape-area]').getAttribute('data-shape-area'));
  assert.equal(await page.locator('[data-target-area]').first().innerText(),area.toFixed(3)+' mm²');
  await shot('02-targets');
  if(legacy){
    await focus();
    await click('检查微调 →');
  }else await locateAtScanZ();
  await step(4);
  await layoutShot(page,'04a-locate');
  await click('微调当前目标');
  await field('adjust.exit').waitFor();
  await shot('04-adjust');
  await click('退出微调');
  await step(4);
  await shot('04-checked');
  await click('去复检 →');
  await step(5);
  await arm();
  await layoutShot(page,'05a-ready');
  const initial=(await state()).position;
  await click('手动点动');
  await page.locator('[data-gears] button').first().click();
  await click('X+');
  await page.waitForFunction(x=>{const s=document.querySelector('mcv-shell').state;return !s.busy&&s.position.x_steps!==x},initial.x_steps);
  await layoutShot(page,'07a-manual');
  await page.locator('.manual-exit').click();
  await step(5);
  await arm();
  await click('确认回位并复检');
  await wait(()=>{const s=document.querySelector('mcv-shell').state;return !s.busy&&s.workflow.visits.length===1});
  const s=await state(), visit=s.workflow.visits[0];
  assert.equal(visit.id,first);
  assert.equal(visit.arrived,true);
  assert.equal(visit.result.decision,'review');
  assert.equal(visit.result.removal_rate,null);
  assert.equal(s.position.x_steps,initial.x_steps);
  assert.ok(visit.sha256);
  assert.match(await page.locator('.six-history').innerText(),/未核实实位|未核验实际位置/);
  await shot('05-review');
  await click('登记补喷');
  await wait(()=>document.querySelector('mcv-shell').state.workflow.decisions.length===1);
  await click('跳过');
  await wait(()=>document.querySelector('mcv-shell').state.workflow.decisions.at(-1).choice==='skip');
  await click('强制继续');
  await wait(()=>document.querySelector('mcv-shell').state.workflow.decisions.at(-1).choice==='force');
  assert.deepEqual((await state()).workflow.decisions.map(d=>d.choice),['respray','skip','force']);
  await finish('force');
  await start();
  await step(6);
  const reopened=await state();
  assert.equal(reopened.armed,false);
  assert.equal(reopened.targets.find(t=>t.id===second).included,false);
  assert.equal(reopened.workflow.decisions.at(-1).choice,'force');
  await shot('06-restored');
  await maintenance();
  await click('新一轮');
  await wait(()=>!document.querySelector('mcv-shell').state.workflow);
  await page.locator('.work-mock-scan').waitFor();
  await shot('01-restart-after-restore');
  await scan(false,true);
  await draw(.44,.43);
  if(legacy)await focus(true);
  else{
    await locateAtScanZ();
    await click('微调当前目标');
    await click('退出微调');
    await click('去复检 →');
    await step(5);
    assert.ok(await field('workflow.visit').isDisabled());
    await click('跳过');
    await wait(()=>document.querySelector('mcv-shell').state.workflow.decisions.at(-1)?.choice==='skip');
  }
  await finish('skip');
  await click('新一轮');
  await wait(()=>!document.querySelector('mcv-shell').state.workflow);
  await page.locator('.work-mock-scan').waitFor();
  await writeFile(join(root,'fail'),'yes');
  await scan(true);
  await start();
  assert.equal((await state()).panorama,null);
  assert.match(await page.locator('#content').innerText(),/扫描失败|写盘失败/);
  assert.equal(await field('zero').isEnabled(),true);
  await checkFailure('01-scan-failed-restored');
  assert.deepEqual(failedScanViews,[1,2].map(()=>({
    failedStatus:true,failedCaption:true,stopFullyVisible:true
  })));
  assert.deepEqual(errors,[]);
  }
} catch (error) {
  if (page&&!page.isClosed()) {
    console.error((await state()).logs.slice(-5));
    console.error((await page.locator('body').innerText()).slice(0,1350));
    await page.screenshot({path:join(root,'failure.png')});
  }
  throw error;
} finally {
  await stop();
  await browser.close();
}
