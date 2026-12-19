// Real product shell, intercepted HTTP + injected EventSource. No device server.
import assert from 'node:assert/strict';
import {mkdir, mkdtemp, writeFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {tmpdir} from 'node:os';
import {dirname,join,resolve} from 'node:path';
import test from 'node:test';
import {fileURLToPath} from 'node:url';
import {DEFAULT_XY_STEPS_PER_MM,Z_STEPS_PER_MM} from '../xy-scale-constants.js';

const ui=resolve(dirname(fileURLToPath(import.meta.url)),'..');
const {chromium}=createRequire(import.meta.url)(process.env.MCV_PLAYWRIGHT_PATH || 'playwright');
const origin='http://127.0.0.1:18081';

async function exercise(browser,viewport,out,evidence){
  const ctx=await browser.newContext({viewport,hasTouch:true,locale:'zh-CN',serviceWorkers:'block'});
  const page=await ctx.newPage(),loc=selector=>page.locator(selector);
  const state={mode:'real',session:'test-only',csrf_token:'temporary',revision:1,camera:false,phase:'idle',
    frame:null,evidence:'mock',busy:false,stopped:false,armed:false,panorama:null,workflow:null,scan_focus:null,logs:[],targets:[],
    position:{known:true,x_steps:0,y_steps:0,z_steps:350,z_mm:.35},motor_power:true,motor_power_required:true,
    z_limit_fitted:{up:true,down:false},z_limits:{up:false},z_soft_limit:{enabled:true,ready:true,
      remaining_steps:300,floor_steps:50,max_down_steps:100,reason:''},
    light:{available:true,enabled:true,percent:45,restore_percent:45},dataset:{group:null,archive_enabled:true},
    capture:{archive_enabled:true},focus_requirements:{camera_ready:false,armed_session:false,lower_limit_fitted:false}};
  let refuseSnapshot=false;
  page.setDefaultTimeout(5000);
  page.on('pageerror',e=>evidence.errors.push(e.message));
  await ctx.route('**/*',async route=>{
    const req=route.request(),url=new URL(req.url()),path=url.pathname;
    if(url.origin===origin&&req.method()==='GET'){
      if(path==='/api/state')return refuseSnapshot?route.fulfill({status:503,json:{}}):route.fulfill({json:state});
      if(path==='/api/capture/groups')return route.fulfill({json:{groups:[],archive_enabled:true}});
      if(path==='/favicon.ico')return route.fulfill({status:204});
      if(path==='/xy-scale-constants.js')return route.fulfill({contentType:'text/javascript',
        body:'export const DEFAULT_XY_STEPS_PER_MM = '+DEFAULT_XY_STEPS_PER_MM+';\nexport const Z_STEPS_PER_MM = '+Z_STEPS_PER_MM+';\n'});
      const asset=path==='/'?'index.html':path.slice(1);
      if(/^(?:index\.html|[\w-]+\.(?:js|css)|assets\/(?:icons\/)?[\w.-]+\.(?:svg|webp))$/.test(asset)){
        return route.fulfill({path:join(ui,asset)});
      }
    }
    if(path==='/api/intents'&&req.method()==='POST'){
      const {intent,args}=req.postDataJSON();
      if(intent==='light.set'&&evidence.dragging){
        evidence.brightness.push(args.percent);
        state.light.percent=args.percent;
        state.revision++;
        return route.fulfill({json:{accepted:true}});
      }
      evidence.intents.push(intent);
      if(intent==='stop')return route.fulfill({status:503,json:{error:'TEST_ONLY',message:'未收到停止回执'}});
    }
    evidence.unexpected.push([req.method(),path]);
    return route.abort('blockedbyclient');
  });
  await ctx.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}}});
  const stream=(type,value)=>page.evaluate(({type,value})=>document.querySelector('mcv-shell').events.dispatchEvent(
    new MessageEvent(type,{data:JSON.stringify(value)})),{type,value});
  const send=async patch=>{Object.assign(state,patch);state.revision++;await stream('state',state)};
  const snap=async label=>{
    const name=viewport.width+'x'+viewport.height+'-'+label+'.png';
    await page.evaluate(async()=>{await document.fonts.ready;await Promise.allSettled(
      document.getAnimations().filter(a=>a.effect?.getTiming().iterations!==Infinity).map(a=>a.finished))});
    await page.waitForTimeout(200);
    await page.screenshot({path:join(out,name),animations:'disabled'});
    evidence.shots.push(name);
  };
  const fitted=async selector=>{
    const target=loc(selector);
    const b=await target.boundingBox();
    assert.ok(b&&b.y>=0&&b.x>=0&&b.width>=44&&b.height>=43.9&&b.x+b.width<=viewport.width+1&&
      b.y+b.height<=viewport.height+1,selector+JSON.stringify(b));
    await target.tap({trial:true});
  };
  const frame=loc('.capture-view .live-frame img');
  const photo=loc('.capture-view [data-action="camera.capture"]');
  const header=loc('#header');
  const offline=()=>page.evaluate(()=>document.querySelector('mcv-shell').events.onerror());
  const locked=async()=>{
    assert.equal(await frame.count(),0);
    assert.ok(await photo.isDisabled());
    assert.ok(await loc('.capture-jog').isDisabled());
    assert.match(await header.locator('[data-arm-status]').innerText(),/未知/);
    assert.match(await header.locator('[data-motor-power]').innerText(),/未知/);
    assert.ok(await header.locator('.global-stop').isEnabled());
  };
  try{
    await page.goto(origin+'/#home');
    await page.waitForFunction(()=>document.querySelector('mcv-shell')?.online);
    await fitted('.home-start');await fitted('.home-capture');
    await snap('home');
    await loc('.home-start').tap();
    await loc('mcv-work').waitFor();
    assert.equal(await loc('mcv-dataset-capture-panel').count(),0);
    assert.match(await header.innerText(),/1\s*\/\s*6/);
    await header.locator('[data-logo]').tap();
    await loc('.home-capture').tap();
    await loc('.capture-view').waitFor();
    for(const sel of ['.capture-connect','.capture-jog','[data-open-picker]','[data-dataset-open]',
                       '[data-live-fullscreen]','#header .global-stop'])await fitted(sel);
    assert.ok(await photo.isDisabled());
    assert.equal(await loc('mcv-work').count(),0);
    await snap('camera-closed');
    const png=await page.evaluate(()=>{
      const c=document.createElement('canvas');c.width=480;c.height=270;
      const g=c.getContext('2d');g.fillStyle='#222';g.fillRect(0,0,480,270);g.strokeStyle='#aaa';g.lineWidth=2;
      for(let i=0;i<9;i++){g.beginPath();g.arc(240,122,18+i*10,0,2*Math.PI);g.stroke()}
      g.fillStyle='#ddd';g.font='16px serif';g.fillText('离线演练 · 相机替身',165,254);return c.toDataURL();
    });
    await send({camera:true,phase:'live',frame:png,evidence:'mock'});
    assert.equal(await frame.count(),0);
    assert.ok(await photo.isDisabled());
    assert.match(await loc('.capture-view .live-frame').innerText(),/无信号/);
    await fitted('.capture-view [data-action="camera.restart"]');
    await snap('no-signal');
    await send({evidence:'camera'});
    await frame.waitFor();
    assert.ok(await photo.isEnabled());
    await header.locator('[data-logo]').tap();
    await loc('.home-start').tap();
    const brightness=loc('[data-work-light]');
    await brightness.waitFor();
    await page.waitForFunction(()=>!document.querySelector('mcv-work.d6-view-enter'));
    const b=await brightness.boundingBox();
    evidence.dragging=true;
    evidence.brightness=[];
    await brightness.evaluate(n=>{window.originalSlider=n});
    await page.mouse.move(b.x+b.width*.27,b.y+b.height/2);
    await page.mouse.down();
    await send({focus:41});
    assert.ok(await brightness.evaluate(n=>n===window.originalSlider));
    await page.mouse.move(b.x+b.width*.75,b.y+b.height/2,{steps:4});
    await send({focus:49});
    assert.ok(await brightness.evaluate(n=>n===window.originalSlider));
    await page.mouse.up();
    await page.waitForFunction(()=>document.querySelector('mcv-shell').state.light.percent>=70);
    assert.ok(evidence.brightness.at(-1)>=70);
    evidence.dragging=false;
    await header.locator('[data-logo]').tap();
    await loc('.home-capture').tap();
    await frame.waitFor();
    await send({armed:true,arm_mode:'session'});
    assert.match(await header.locator('[data-arm-status]').innerText(),/持续武装/);
    await send({motor_power:false,z_limits:{up:true}});
    assert.match(await header.locator('[data-arm-status]').innerText(),/禁止武装/);
    assert.match(await header.locator('[data-header-upper]').innerText(),/已触发/);
    await snap('power-off');
    await send({motor_power:null,z_limits:{up:null}});
    assert.match(await header.locator('[data-motor-power]').innerText(),/未知/);
    assert.match(await header.locator('[data-header-upper]').innerText(),/未知/);
    await send({motor_power:true,z_limits:{up:false},armed:false});
    await loc('.capture-jog').tap();
    await loc('mcv-jog .manual-exit').waitFor();
    assert.ok(await loc('mcv-jog .global-stop').isVisible());
    assert.equal(await loc('mcv-jog .jog-console-direction:enabled').count(),0);
    await loc('.manual-exit').tap();
    await loc('.capture-view').waitFor();
    await send({capture_frame_stale:true});
    assert.equal(await frame.count(),0);
    assert.ok(await photo.isDisabled());
    await send({capture_frame_stale:false});
    await frame.waitFor();
    await send({busy:true});
    for(const el of [photo,loc('.capture-jog'),loc('[data-live-fullscreen]')])assert.ok(await el.isDisabled());
    await send({busy:false,stopped:true,phase:'stopped'});
    assert.ok(await photo.isDisabled());
    assert.ok(await loc('.capture-jog').isDisabled());
    assert.ok(await loc('[data-live-fullscreen]').isDisabled());
    assert.match(await header.locator('[data-arm-status]').innerText(),/已停止/);
    assert.ok(await loc('.live-light input').isDisabled());
    assert.equal(await frame.count(),0);
    await snap('stopped');
    await send({phase:'live',stopped:false});
    await offline();await locked();
    await send({});await frame.waitFor();
    await stream('state',{...state,revision:state.revision-1,armed:true});
    assert.match(await header.locator('[data-arm-status]').innerText(),/未武装/);
    await stream('heartbeat',{session:state.session,revision:state.revision});
    await page.evaluate(()=>{const shell=document.querySelector('mcv-shell');shell.lastStreamAt-=5100;shell.clock()});
    await locked();await snap('stream-lost');
    refuseSnapshot=true;
    await stream('heartbeat',{session:'different',revision:1});
    await page.waitForFunction(()=>!document.querySelector('mcv-shell').refreshing);
    await locked();
    refuseSnapshot=false;
    Object.assign(state,{session:'second-session',revision:1,armed:false,motor_power:false});
    await stream('heartbeat',{session:state.session,revision:1});
    await page.waitForFunction(()=>document.querySelector('mcv-shell').state.session==='second-session');
    assert.match(await header.locator('[data-arm-status]').innerText(),/禁止武装/);
    await stream('state',{session:null});await locked();
    assert.deepEqual(evidence.intents,[]);
    await header.locator('.global-stop').tap();
    await page.waitForFunction(()=>document.querySelector('[data-stop-unconfirmed]'));
    assert.deepEqual(evidence.intents,['stop']);
    const alert=await loc('#toast .toast').boundingBox(),network=await loc('#network .offline').boundingBox();
    assert.ok(alert.y+alert.height<=network.y);
    await snap('stop-unconfirmed');
    assert.deepEqual(evidence.unexpected,[]);assert.deepEqual(evidence.errors,[]);
    evidence.passed=true;
  }finally{await ctx.close()}
}

test('双入口与设备状态联动（全请求截获，无实机）',async t=>{
  const output=resolve(process.env.MCV_ENTRY_OUTPUT||tmpdir());
  await mkdir(output,{recursive:true});
  const out=await mkdtemp(join(output,'entry-'));
  console.log('entry evidence',out);
  const result={scope:'UI fixtures only; no devices, no server',cases:[]};
  const browser=await chromium.launch({headless:true,executablePath:process.env.MCV_QA_BROWSER,
    args:['--disable-background-networking','--disable-gpu','--host-resolver-rules=MAP * ~NOTFOUND']});
  try{
    for(const viewport of [{width:800,height:480},{width:1920,height:1080}]){
      await t.test(viewport.width+' x '+viewport.height,async()=>{
        const evidence={viewport,shots:[],errors:[],intents:[],unexpected:[],passed:false};
        result.cases.push(evidence);
        await exercise(browser,viewport,out,evidence);
      });
    }
  }finally{
    await browser.close();
    await writeFile(join(out,'summary.json'),JSON.stringify(result,null,2));
  }
});
