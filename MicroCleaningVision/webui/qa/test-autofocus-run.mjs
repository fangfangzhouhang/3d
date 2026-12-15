import {layoutAssets,layoutShot,layoutEnabled} from './layout-audit.mjs';
// Intercept every request. This exercises the UI contract, not the board or a real bridge.
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {mkdir, mkdtemp, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {dirname, join, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import test from 'node:test';
import {DEFAULT_XY_STEPS_PER_MM,Z_STEPS_PER_MM} from '../xy-scale-constants.js';

const ui=resolve(dirname(fileURLToPath(import.meta.url)),'..');
const {chromium}=createRequire(import.meta.url)(process.env.MCV_PLAYWRIGHT_PATH||'playwright');
const origin='http://127.0.0.1:18765';
const output=process.env.MCV_FOCUS_SCREEN_DIR||await mkdtemp(join(tmpdir(),'mcv-focus-ui-'));
const sizes=[{width:800,height:480},{width:1920,height:1080}];
const samples=[236,254,281,310,350,410,494,527,443,366,285].map((score,i)=>({score,z_um:400+i*20,phase:'coarse'}));
const fine=[509,534,569,575,559,536].map((score,i)=>({score,z_um:530+i*3,phase:'fine'}));
function request(id,offset=20){
  return {id,kind:'motion',scope:'autofocus',expires_at:Date.now()/1000+offset,
    lines:['实机 · 仅授权本次自动对焦','扫描起点 XY 不动，再粗扫、精扫并返回最佳焦点。',
      '起始 Z 500 µm，搜索范围 ±100 µm。','确认后连续移动，每段仍检查安全条件。可随时停止。']};
}
async function exercise(browser,viewport){
  const context=await browser.newContext({viewport,hasTouch:true,locale:'zh-CN',serviceWorkers:'block'});
  const page=await context.newPage();
  page.setDefaultTimeout(5000);
  const errors=[],actions=[],shots=[];
  let failStop=false;
  page.on('pageerror',e=>errors.push(e.message));
  const position={known:true,reference_epoch:'sample',x_steps:0,y_steps:0,z_steps:500,z_mm:0.5};
  const prepared={armed:true,arm_scope:'workflow',arm_mode:'session',busy:false,stopped:false,confirmation:null,
    scan_focus:null,motor_power:true,position,phase:'live',focus_requirements:{armed_session:true,down_ready:true,z_window_ready:true}};
  const state={...prepared,session:'offline',csrf_token:'mock-local',revision:1,mode:'real',camera:true,frame:null,evidence:'camera',panorama:null,
    logs:[],targets:[],motor_power_required:true,z_limit_fitted:{up:true,down:false},z_limits:{up:false}};
  const active={scope:'autofocus',status:'focusing',current_z_um:539,stage:'fine',segment:6,total_segments:10,
    best_z_um:539,samples:[...samples,...fine]};
  await context.addInitScript(()=>{
    window.EventSource=class extends EventTarget{close(){}};
  });
  await context.route('**/*',async route=>{
    const req=route.request(),url=new URL(req.url()),path=url.pathname;
    if(url.origin===origin&&req.method()==='GET'){
      if(path==='/api/state')return route.fulfill({json:state});
      if(path==='/favicon.ico')return route.fulfill({status:204});
      if(path==='/xy-scale-constants.js')return route.fulfill({contentType:'text/javascript',
        body:'export const DEFAULT_XY_STEPS_PER_MM='+DEFAULT_XY_STEPS_PER_MM+';export const Z_STEPS_PER_MM='+Z_STEPS_PER_MM+';'});
      const asset=path==='/'?'index.html':path.slice(1);
      if(/^(?:index\.html|[\w-]+\.(?:js|css)|assets\/(?:icons\/)?[\w.-]+\.(?:svg|webp))$/.test(asset))
        return route.fulfill({path:join(ui,asset)});
    }
    if(url.origin===origin&&req.method()==='POST'&&path==='/api/intents'){
      const {intent,args}=req.postDataJSON();
      if(intent==='workflow.activity')return route.fulfill({json:{accepted:true}});
      actions.push({intent,args});
      if(intent==='stop'){
        assert.equal(req.headers()['x-mcv-token'],state.csrf_token);
        if(failStop)return route.fulfill({status:503,json:{error:'OFFLINE'}});
      }
      if(intent==='scan.focus')Object.assign(state,{busy:true,confirmation:request('one')});
      else if(intent==='confirm')Object.assign(state,{confirmation:null,busy:args.answer,scan_focus:args.answer?active:null});
      else if(intent==='stop')Object.assign(state,{armed:false,arm_scope:null,busy:false,stopped:true,phase:'stopped',
        confirmation:null,scan_focus:{status:'cancelled',message:'已停止对焦，请核对位置。'}});
      else errors.push('unexpected '+intent);
      state.revision++;
      return route.fulfill({json:{accepted:true}});
    }
    errors.push(req.method()+' '+path);
    return route.abort('blockedbyclient');
  });
  const dispatch=async patch=>{
    Object.assign(state,patch);
    state.revision++;
    await page.evaluate(s=>document.querySelector('mcv-shell').events.dispatchEvent(
      new MessageEvent('state',{data:JSON.stringify(s)})),state);
  };
  const shot=async label=>{
    const file=viewport.width+'x'+viewport.height+'-'+label+'.png';
    await page.screenshot({path:join(output,file),animations:'disabled'});
    shots.push(file);
  };
  const visible=async locator=>{
    await locator.waitFor({state:'visible'});
    const bad=await locator.evaluate(n=>{
      const b=n.getBoundingClientRect(),hit=document.elementFromPoint(b.left+b.width/2,b.top+b.height/2);
      return b.left<-1||b.top<-1||b.right>innerWidth+1||b.bottom>innerHeight+1||
        n.scrollWidth>n.clientWidth+1||n.scrollHeight>n.clientHeight+1||!n.contains(hit);
    });
    assert.equal(bad,false,'outside viewport or covered: '+locator);
  };
  try{
    await layoutAssets(page);
    await page.goto(origin+'/#work');
    // The real-mode layout is intentional. Label all captures as fixtures.
    await page.addStyleTag({content:'#header .logo::after{content:"离线";display:block;font-size:12px;color:#bbb;line-height:1.2}'});

    if(layoutEnabled){
      const frame=await page.evaluate(()=>{
        const c=document.createElement('canvas');c.width=900;c.height=600;
        const ctx=c.getContext('2d');ctx.fillStyle='#333';ctx.fillRect(0,0,900,600);
        ctx.strokeStyle='#777';ctx.lineWidth=1;
        for(let x=0;x<=900;x+=60){ctx.beginPath();ctx.moveTo(x,0);ctx.lineTo(x,600);ctx.stroke()}
        for(let y=0;y<=600;y+=60){ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(900,y);ctx.stroke()}
        ctx.strokeStyle='#fff';ctx.lineWidth=5;ctx.strokeRect(3,3,894,594);ctx.beginPath();ctx.arc(450,300,168,0,2*Math.PI);ctx.stroke();
        ctx.fillStyle='#fff';ctx.textAlign='center';ctx.font='32px serif';ctx.fillText('离线测试图',450,310);
        return c.toDataURL();
      });
      await dispatch({frame,light:{available:true,enabled:true,percent:60}});
      await page.locator('.work img[data-camera-frame]').waitFor();
      await layoutShot(page,'01b-ready',false);
      await page.locator('.work img[data-camera-frame]').dblclick();
      await page.locator('[data-live-image]').waitFor();
      await layoutShot(page,'07b-fullscreen',false);
      await page.locator('[data-live-exit]').click();
      const adjustment={active:true,step:'align',target_id:'T1',base_position:position,provisional_position:{...position,x_steps:32},
        delta_steps:{x:32,y:0,z:0},delta_mm:{x:.1,y:0,z:0}};
      await dispatch({adjustment,workflow:{order:'focus_first',page:4,visits:[]},steps_per_mm:320,z_steps_per_mm:1000});
      await layoutShot(page,'04d-real-adjust',false);
      if(process.env.MCV_LAYOUT_BASELINE!=='1'){
        const jogs=page.locator('.adjust-axis-panel [data-action="jog"]');
        assert.equal(await jogs.count(),6);
        for(const button of await jogs.all())await visible(button);
      }
      await dispatch({adjustment:{...adjustment,step:'confirm'}});
      await layoutShot(page,'04e-real-confirm',false);
      await dispatch({adjustment:null,workflow:null});
    }
    const focus=page.locator('[data-action="scan.focus"]');
    const dialog=page.getByRole('dialog',{name:'授权本次自动对焦？'});
    const approve=dialog.getByRole('button',{name:'确认本次对焦'});
    const cancel=dialog.getByRole('button',{name:'取消'});
    const dialogStop=dialog.getByRole('button',{name:'停止'});
    await focus.tap();
    await dialog.waitFor();
    await shot('confirm');
    await layoutShot(page,'01c-confirm',false);
    for(const locator of [approve,cancel,dialogStop])await visible(locator);
    await approve.tap();
    await dialog.waitFor({state:'hidden'});
    const progress=page.getByRole('region',{name:'自动对焦进度'});
    await progress.waitFor();
    const stop=page.locator('#header [data-action="stop"]');
    await shot('progress');
    await layoutShot(page,'01d-progress',false);
    await visible(stop);
    await visible(progress);
    await visible(progress.locator('svg'));
    assert.match(await progress.innerText(),/精扫\s*第 6 \/ 10 段/);
    assert.match(await progress.innerText(),/当前高度\s*539 µm/);
    assert.match(await progress.innerText(),/峰值采样\s*539 µm/);
    assert.equal(await progress.locator('circle').count(),samples.length+fine.length);
    assert.equal(await progress.locator('[data-focus-peak]').count(),1);
    assert.match(await progress.innerText(),/峰值 575/);
    await dispatch({scan_focus:{...active,best_z_um:544,samples:[...active.samples,{phase:'fine',score:615,z_um:544}]}});
    assert.match(await progress.innerText(),/清晰度 615/);
    assert.match(await progress.innerText(),/峰值 615/);
    assert.equal(await progress.locator('circle').count(),samples.length+fine.length+1);
    assert.equal(await focus.isDisabled(),true);
    await dispatch({scan_focus:{...active,stage:'return',segment:1,total_segments:2,best_z_um:542}});
    assert.match(await progress.innerText(),/回到最佳焦点\s*第 1 \/ 2 段/);
    assert.match(await progress.innerText(),/回焦目标\s*542 µm/);
    assert.deepEqual(actions,[{intent:'scan.focus',args:{}},{intent:'confirm',args:{id:'one',answer:true}}]);
    if(process.env.MCV_LAYOUT_BASELINE!=='1'){
      const robust={...active,stage:'coarse',activity:'reverse',current_z_um:486,peak_z_um:500,best_z_um:512,
        samples:[500,512,524,512,500,486].map((z_um,i)=>({z_um,phase:'coarse',score:[984522.23,863429.5,754932.3,851528.8,969164.2,829122.8][i]}))};
      await dispatch({scan_focus:robust});
      await visible(progress);
      await visible(progress.locator('svg'));
      assert.match(await progress.innerText(),/折返搜索/);
      assert.match(await progress.innerText(),/峰值采样\s*500 µm/);
      assert.match(await progress.innerText(),/最近清晰度 829100/);
      assert.equal(await progress.locator('polyline').count(),2);
      assert.equal(await progress.locator('circle').count(),6);
      assert.match(await progress.locator('.focus-scale').innerText(),/纵轴范围/);
      await layoutShot(page,'09a-reverse',false);
      await dispatch({scan_focus:{...robust,peak_z_um:486,samples:robust.samples.map((r,i)=>({...r,score:100000+i*.01}))}});
      assert.equal(await progress.locator('.focus-scale').count(),0,'Do not magnify near-flat noise');
      await layoutShot(page,'09e-flat',false);
      await dispatch({scan_focus:{...robust,stage:'return',activity:'recover',recovery_target:'origin',recovery_z_um:480}});
      await visible(progress);
      assert.match(await progress.innerText(),/返回起点/);
      await layoutShot(page,'09b-recover',false);
      await dispatch({scan_focus:{...robust,stage:'return',activity:'verify',current_z_um:500}});
      await visible(progress);
      assert.match(await progress.innerText(),/回焦复核/);
      await layoutShot(page,'09c-verify',false);
      const message='清晰度在多个高度接近，无法确认唯一峰值。已返回起点并完成复核，请调整照明或选择纹理清晰的区域后重试。';
      await dispatch({busy:false,position:{...position,z_steps:480},scan_focus:{...robust,status:'low_confidence',activity:'verify',Z_focus:null,
        current_z_um:480,recovery_target:'origin',recovery_z_um:480,recovery_verified:true,message}});
      const notice=page.locator('.work .audit [role="status"]').first();
      await visible(notice);
      assert.equal(await notice.innerText(),message);
      assert.doesNotMatch(await page.locator('.work .audit').innerText(),/已对焦|最佳焦点/);
      await layoutShot(page,'09d-low-confidence',false);
      await page.locator('.work .focus-result summary').tap();
      assert.match(await page.locator('.work .focus-result').innerText(),/低置信.*未确认焦点/);
      assert.match(await page.locator('.work .focus-result').innerText(),/起点 · 已复核/);
      await visible(stop);
      await dispatch({busy:true,scan_focus:active});
    }
    await page.evaluate(()=>document.querySelector('mcv-shell').events.onerror());
    failStop=true;
    await stop.tap();
    await page.getByText('停止未确认，请立即核对现场并重试停止',{exact:true}).waitFor();
    assert.equal(actions.at(-1).intent,'stop');
    assert.ok(await stop.isEnabled());
    failStop=false;
    await stop.tap();
    await page.locator('.work [data-action="reset"]').waitFor();
    assert.equal(actions.at(-1).intent,'stop');
    await visible(page.locator('.work [data-action="reset"]'));
    assert.equal(await page.locator('[data-stop-unconfirmed]').count(),0);
    await shot('stopped');
    await layoutShot(page,'01h-stop',false);
    await dispatch({...prepared,busy:true,confirmation:request('two')});
    await dispatch({motor_power:false});
    assert.ok(await approve.isDisabled());
    assert.ok(await dialogStop.isEnabled());
    await dialogStop.tap();
    await dialog.waitFor({state:'hidden'});
    assert.equal(actions.filter(a=>a.intent==='stop').length,3);
    await dispatch({...prepared,busy:true,confirmation:request('expired',-1)});
    assert.ok(await approve.isDisabled());
    assert.ok(await cancel.isEnabled());
    assert.ok(await dialogStop.isEnabled());
    await cancel.tap();
    await dialog.waitFor({state:'hidden'});
    assert.deepEqual(actions.at(-1).args,{id:'expired',answer:false});
    await dispatch({...prepared,z_limits:{up:true},scan_focus:{...active,status:'failed',best_z_um:null,message:'上限位已触发，本次对焦已中止。'},
      focus_requirements:{armed_session:false,preflight_reason:'请核对上限位'},armed:false});
    await shot('failed');
    assert.match(await page.locator('.audit').innerText(),/上限位已触发/);
    await visible(page.locator('[data-action="scan.skipFocus"]'));
    assert.equal(await page.locator('.focus-result[open]').count(),0);
    await dispatch({...prepared,z_limits:{up:false},position:{...position,z_steps:539},scan_focus:{...active,status:'focused',Z_focus:539,
      z_steps:539,xy_target_steps:[0,0],reference_epoch:position.reference_epoch}});
    await layoutShot(page,'01e-finished',false);
    assert.match(await page.locator('.focus-result summary').innerText(),/最佳焦点 539 µm/);
    assert.ok(await page.locator('.focus-result[open] [data-focus-latest]').isVisible());
    const src=await page.evaluate(()=>document.createElement('canvas').toDataURL());
    await dispatch({phase:'scanning',busy:true,scan:{done:8,successful:7,missing:1,total:35,rows:5,columns:7},
      frame:src,scan_preview:{source:'mock',src}});
    assert.equal(await page.locator('.work img[data-camera-frame]').count(),0);
    await dispatch({scan_preview:{source:'camera',src}});
    await visible(page.locator('.work img[data-camera-source="camera"]'));
    await visible(page.locator('.scan-grid'));
    await visible(page.locator('.work-scanning-controls [data-action="stop"]'));
    assert.equal(await page.locator('.scan-grid .visited').count(),8);
    assert.equal(await page.locator('.scan-grid i').nth(12).getAttribute('class'),'current');
    await page.evaluate(()=>document.querySelector('mcv-shell').events.onerror());
    assert.equal(await page.locator('.work img[data-camera-frame]').count(),0);
    assert.match(await page.locator('.work .stage-caption').innerText(),/连接中断/);
    await dispatch({...prepared,busy:true,scan_focus:active,scan:null,scan_preview:null,frame:null});
    await page.locator('#header [data-logo]').tap();
    await page.locator('mcv-home').waitFor();
    assert.equal(actions.filter(a=>a.intent==='stop').length,4);
    assert.equal(actions.filter(a=>a.intent==='confirm'&&a.args.answer).length,1);
    assert.deepEqual(errors,[]);
    return {viewport,actions,shots,errors};
  }finally{await context.close()}
}
test('整次对焦的确认、曲线、停止、取消与离页（全请求拦截）',async t=>{
  await mkdir(output,{recursive:true});
  const browser=await chromium.launch({headless:true,executablePath:process.env.MCV_QA_BROWSER,
    args:['--disable-background-networking','--disable-gpu','--host-resolver-rules=MAP * ~NOTFOUND']});
  const report={scope:'全拦截页面状态与交互模拟，无设备、无实机桥',runs:[]};
  try{
    for(const viewport of sizes)await t.test(viewport.width+'x'+viewport.height,async ()=>{
      report.runs.push(await exercise(browser,viewport));
    });
    if(report.runs.length===sizes.length)await writeFile(join(output,'browser.json'),JSON.stringify(report,null,2)+'\n');
  }finally{await browser.close()}
});
