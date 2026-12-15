import {layoutAssets,layoutShot} from './layout-audit.mjs';
// Verify UI-only transitions that a synthetic calibration must never perform in a real bridge.
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {dirname,join} from 'node:path';
import {fileURLToPath} from 'node:url';
import test from 'node:test';
import {DEFAULT_XY_STEPS_PER_MM,Z_STEPS_PER_MM} from '../xy-scale-constants.js';
const ui=dirname(dirname(fileURLToPath(import.meta.url)));
const {chromium}=createRequire(import.meta.url)(process.env.MCV_PLAYWRIGHT_PATH||'playwright');
const host='http://127.0.0.1:18765';
for(const managed of [false,true])
for(const [width,height] of [[800,480],[1920,1080]])test('模拟页面 · 版本应用、恢复与'+(managed?'受管':'独立')+'退出 '+width+'×'+height,async()=>{
  const browser=await chromium.launch({headless:true,executablePath:process.env.MCV_QA_BROWSER,
    args:['--disable-background-networking','--disable-gpu','--host-resolver-rules=MAP * ~NOTFOUND']});
  const context=await browser.newContext({viewport:{width,height},hasTouch:true,serviceWorkers:'block'});
  const page=await context.newPage();
  page.setDefaultTimeout(6000);
  const faults=[],actions=[];
  page.on('pageerror',err=>faults.push(err.message));
  const axes={x:{steps_per_mm:321,um_per_pixel:.2854,steps_cv:.002},y:{steps_per_mm:312,um_per_pixel:.2854,steps_cv:.004}};
  const candidate={axes,version:'example',hardware:'FIXTURE',source:'bench'};
  const state={session:'offline',revision:1,mode:'real',phase:'live',csrf_token:'offline',kiosk_managed:managed,
    camera:true,motor_power:true,armed:false,maintenance:true,logs:[],targets:[],position:{known:true},calibration:{
      wizard:{status:'verified',verification:{x:{relative_error:.001},y:{relative_error:.002}}},
      candidate,old:axes,status:'candidate'}};
  await page.addInitScript(()=>window.EventSource=class extends EventTarget{close(){window.streamClosed=true}});
  await context.route('**/*',async route=>{
    const url=new URL(route.request().url()),path=url.pathname;
    if(url.origin!==host){faults.push('external request');return route.abort()}
    if(path==='/xy-scale-constants.js')return route.fulfill({contentType:'text/javascript',
      body:'export const DEFAULT_XY_STEPS_PER_MM='+DEFAULT_XY_STEPS_PER_MM+';export const Z_STEPS_PER_MM='+Z_STEPS_PER_MM+';'});
    if(path==='/api/state')return route.fulfill({json:state});
    if(path==='/api/intents'){
      const {intent,args}=route.request().postDataJSON();
      if(intent==='workflow.activity')return route.fulfill({json:{accepted:true}});
      actions.push(intent);
      if(intent==='calibration.approve'){
        assert.deepEqual(args,{version:'example',operator:'QA',confirm:true});
        Object.assign(state.calibration,{status:'approved',active:{version:args.version,operator:args.operator}});
      }else if(intent==='calibration.apply'){
        assert.deepEqual(args,{hardware:'FIXTURE',version:'example',operator:'QA',confirm:true});
        Object.assign(state,{calibration:{},position:{known:false},xy_profile:{version:'example',hardware:'FIXTURE',x_steps_per_mm:321,y_steps_per_mm:312,can_rollback:true}});
      }else if(intent==='calibration.rollback'){
        assert.deepEqual(args,{version:'example',operator:'QA',confirm:true});
        state.xy_profile=null;
      }else if(intent==='maintenance.action'){
        assert.deepEqual(args,{command:'exit'});
      }else faults.push(intent);
      state.revision++;
      return route.fulfill({json:{accepted:true}});
    }
    if(path==='/favicon.ico')return route.fulfill({status:204});
    const file=path==='/'?'index.html':path.slice(1);
    if(/^(?:index\.html|[\w-]+\.(?:js|css)|assets\/(?:icons\/)?[\w.-]+\.(?:svg|webp))$/.test(file))
      return route.fulfill({path:join(ui,file)});
    faults.push(path);return route.abort();
  });
  const tap=name=>page.getByRole('button',{name,exact:true}).tap();
  const open=async()=>{
    await page.evaluate(()=>document.querySelector('mcv-shell').maintenance());
    assert.equal(await page.getByRole('button',{name:'重启电脑'}).count(),managed?1:0);
  };
  try{
    await layoutAssets(page);
    await page.goto(host+'/#work');
    await page.waitForFunction(()=>document.querySelector('mcv-shell')?.state?.maintenance);
    await open();await tap('XY 标定');
    await page.locator('[data-action="cal.edit"]').tap();
    await tap('Q');await tap('A');await tap('确定');
    await tap('确认量测');await tap('核对应用');
    assert.deepEqual(actions,['calibration.approve']);
    if(!managed)await layoutShot(page,'08f-apply',false);
    await tap('核对并应用');await tap('取消');
    assert.deepEqual(actions,['calibration.approve']);
    await tap('核对并应用');await tap('确认应用');
    if(!managed)await layoutShot(page,'08g-applied',false);
    await tap('恢复上一版');await tap('确认恢复');
    await page.getByText('当前使用原始定位配置。',{exact:true}).waitFor();
    await tap('完成');
    await page.locator('.cal-work').waitFor({state:'hidden'});
    await open();await tap('退出到桌面');
    await page.getByText('已请求退出',{exact:true}).waitFor();
    await page.getByText(managed?/专属窗口仍在，请手动关闭本窗口/:/浏览器仍在，请手动关闭此窗口/).waitFor();
    if(!managed)await layoutShot(page,'08h-exit',false);
    assert.ok(await page.evaluate(()=>window.streamClosed));
    assert.deepEqual(actions,['calibration.approve','calibration.apply','calibration.rollback','maintenance.action']);
    assert.deepEqual(faults,[]);
  }finally{await browser.close()}
});
