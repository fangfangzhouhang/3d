// Offline browser contract: arm, sensors and positions below are fixtures only.
// No bridge is started. All URLs are intercepted, including the one forced rejection.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdir, mkdtemp, readFile, writeFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {tmpdir} from 'node:os';
import {dirname, join, resolve} from 'node:path';
import test from 'node:test';
import {fileURLToPath} from 'node:url';
import {DEFAULT_XY_STEPS_PER_MM, Z_STEPS_PER_MM} from '../xy-scale-constants.js';

const ui = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const {chromium} = createRequire(import.meta.url)(process.env.MCV_PLAYWRIGHT_PATH || 'playwright');
const origin = 'http://127.0.0.1:18081';
const sha = bytes => createHash('sha256').update(bytes).digest('hex');

async function exercise(browser, viewport, output, result) {
  const context = await browser.newContext({viewport, hasTouch:true, deviceScaleFactor:1,
    locale:'zh-CN', serviceWorkers:'block'});
  const page = await context.newPage();
  page.setDefaultTimeout(6000);
  page.on('pageerror', error => result.errors.push(error.message));
  const position = {known:true,x_steps:0,y_steps:0,z_steps:350,z_mm:0.35};
  const soft = {enabled:true,ready:true,remaining_steps:300,floor_steps:50,max_down_steps:100,reason:''};
  const state = {session:'offline-screen',revision:1,mode:'real',phase:'idle',camera:false,
    frame:null,panorama:null,busy:false,armed:false,stopped:false,logs:[],targets:[],position,
    motor_power:true,motor_power_required:true,z_limit_fitted:{up:true,down:false},z_limits:{up:false},z_soft_limit:soft};
  const refusal = '请求下行 10 步，单次最多 5 步；下行余量300 步';
  let expectRefusal = false, expectClipped = false;
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url()), path = url.pathname;
    if (url.origin === origin && request.method() === 'GET') {
      if (path === '/api/state') return route.fulfill({json:state});
      if (path === '/favicon.ico') return route.fulfill({status:204});
      if (path === '/xy-scale-constants.js') {
        const body = 'export const DEFAULT_XY_STEPS_PER_MM = '+DEFAULT_XY_STEPS_PER_MM+
          ';\nexport const Z_STEPS_PER_MM = '+Z_STEPS_PER_MM+';\n';
        return route.fulfill({contentType:'text/javascript',body});
      }
      const asset = path === '/' ? 'index.html' : path.slice(1);
      if (/^(?:index\.html|[\w-]+\.(?:js|css)|assets\/(?:icons\/)?[\w.-]+\.(?:svg|webp))$/.test(asset)) {
        const bytes = await readFile(join(ui, asset));
        result.inputs[asset] = sha(bytes);
        return route.fulfill({path:join(ui,asset)});
      }
    }
    if (url.origin === origin && path === '/api/intents' && request.method() === 'POST') {
      const {intent,args} = request.postDataJSON();
      if (intent==='workflow.activity' && Object.keys(args).length===0 && state.arm_scope==='workflow') {
        result.activity=(result.activity||0)+1;
        return route.fulfill({json:{accepted:true}});
      }
      if (expectClipped && intent==='jog' && args.direction==='UP' && args.steps===6400 && args.source==='knob') {
        expectClipped=false;
        const {request_id}=request.postDataJSON();
        state.logs=[{knob_jog:{request_id,outcome:'clipped',requested_steps:6400,actual_steps:790}}];
        state.revision++;
        state.position={...position,z_steps:20000,z_mm:20};
        state.z_soft_limit={...soft,remaining_steps:19950};
        return route.fulfill({json:{accepted:true}});
      }
      if (expectRefusal && intent==='jog' && args.direction==='DOWN' && args.steps===10 && args.source==='knob') {
        expectRefusal = false;
        result.intercepted.push({intent,args,status:409});
        return route.fulfill({status:409,json:{error:'Z_SOFT_CAP',message:refusal}});
      }
    }
    result.unexpected.push(request.method()+' '+path+(request.method()==='POST'?' '+request.postDataJSON().intent:''));
    return route.abort('blockedbyclient');
  });
  await context.addInitScript(() => {
    window.EventSource = class extends EventTarget {
      constructor(path) {super(); if(path!=='/api/events')throw Error('Unexpected event stream');}
      close() {}
    };
  });
  const send = async patch => {
    Object.assign(state,patch);
    state.revision++;
    await page.evaluate(snapshot => document.querySelector('mcv-shell').events.dispatchEvent(
      new MessageEvent('state',{data:JSON.stringify(snapshot)})), state);
  };
  const snap = async label => {
    const name = viewport.width+'x'+viewport.height+'-'+label+'.png';
    const png = await page.screenshot({path:join(output,name),animations:'disabled'});
    result.screenshots[name] = sha(png);
  };
  const panel = page.locator('[data-z-limit-indicators]'), up = panel.locator('[data-limit-axis="up"]');
  try {
    await page.goto(origin+'/#jog');
    await up.waitFor();
    await page.waitForFunction(()=>!document.querySelector('mcv-jog.d6-view-enter'));
    const manual=page.locator('mcv-jog'), heading=manual.locator('.manual-control-heading');
    const power=heading.locator('[data-motor-power]'), grant=heading.locator('[data-arm-status]');
    const down=manual.locator('.jog-console-lower'), message=manual.locator('[data-manual-reason]');
    const arm=manual.locator('.manual-arm');
    const checkLayout=async label=>{
      const visibleText=await manual.innerText();
      assert.doesNotMatch(visibleText,/[XY] 限位|占位|三轴控制|请核对供电|禁止武装/);
      for(const name of ['Z 上限位','Z 下限位','电机电源']){
        assert.equal(visibleText.split(name).length-1,1,name+' should appear once');
      }
      assert.ok(visibleText.split('余量').length<=2);
      const bad=await manual.evaluate(host=>{
        const body=host.querySelector('.manual-control'), bad=[];
        for(const n of body.querySelectorAll('.manual-control-heading > *, [data-motor-power], .manual-axes, .manual-axes span, [data-manual-reason], .manual-foot, button')){
          if(!n.getClientRects().length||n.matches('.global-stop'))continue;
          const style=getComputedStyle(n);
          for(const key of ['color','backgroundColor','borderTopColor']){
            const rgb=style[key].match(/[0-9]+/g)?.slice(0,3);
            if(rgb&&new Set(rgb).size!==1)bad.push([n.tagName,n.className,key,style[key]]);
          }
        }
        const boxes=[...body.querySelectorAll('.manual-control-heading > *, .jog-console-direction, .manual-foot > *, .manual-axis-heading > *, .manual-limits span')]
          .map(n=>({r:n.getBoundingClientRect(),name:n.textContent.slice(0,18),cw:n.clientWidth,sw:n.scrollWidth,sh:n.scrollHeight,ch:n.clientHeight}));
        for(const [i,{r,name,cw,sw,sh,ch}] of boxes.entries()){
          if(r.left<0||r.right>innerWidth+.5||r.top<0||r.bottom>innerHeight+.5||
            (cw&&sw>cw+1)||(ch&&sh>ch+1))bad.push([name,'bounds',cw,sw,ch,sh]);
          for(const b of boxes.slice(i+1)){
            const q=b.r;
            if(Math.min(r.right,q.right)-Math.max(r.left,q.left)>1&&
               Math.min(r.bottom,q.bottom)-Math.max(r.top,q.top)>1) bad.push([name,b.name]);
          }
        }
        for(const item of [body,document.documentElement]){
          if(item.scrollHeight>item.clientHeight+1||item.scrollWidth>item.clientWidth+1)bad.push(['scroll']);
        }
        return bad;
      });
      result.panels[label]={bad,power:await power.innerText(),arm:await grant.innerText(),reason:await message.innerText()};
      await snap(label);
      assert.deepEqual(bad,[],label);
    };
    for(const motor_power of [false,null,true]){
      await send({motor_power});
      assert.equal(await power.innerText(),motor_power===true?'电机电源已接通':motor_power===false?'电机电源未接通':'电机电源未知');
      assert.equal(await arm.isEnabled(),motor_power===true);
      if(motor_power!==true)assert.equal(await message.innerText(),'');
      assert.equal(await down.isEnabled(),false);
      assert.ok(await manual.locator('.global-stop').isEnabled());
      assert.ok(await manual.locator('.manual-exit').isEnabled());
      await checkLayout(motor_power===true?'restored-disarmed':motor_power===false?'power-off':'power-unknown');
    }
    await send({armed:true,arm_mode:'session'});
    assert.ok(await down.isEnabled());
    assert.match(await panel.innerText(),/未装（软件限位保护中）/);
    assert.match(await message.innerText(),/余量 300 步/);
    const xy=manual.locator('[data-distance-xy]'), z=manual.locator('[data-distance-z]');
    result.distances=[];
    for (const [steps,x,d] of [[1,'3.125 μm','1 μm'],[10,'31.25 μm','10 μm'],[1000,'3.125 mm','1 mm'],
      [6400,'20 mm','6.4 mm'],[100,'312.5 μm','100 μm']]) {
      await manual.getByRole('button',{name:steps+' 步',exact:true}).tap();
      const shown=[await xy.innerText(),await z.innerText()];
      assert.deepEqual(shown,['XY ≈ '+x,'Z ≈ '+d]);
      result.distances.push({steps,shown});
    }
    await send({steps_per_mm:0,z_steps_per_mm:null});
    assert.deepEqual([await xy.innerText(),await z.innerText()],['XY —','Z —']);
    await send({steps_per_mm:DEFAULT_XY_STEPS_PER_MM,z_steps_per_mm:Z_STEPS_PER_MM});
    await send({xy_scale_warning:'XY 配置无效，毫米估算退回名义值'});
    assert.deepEqual([await xy.innerText(),await z.innerText()],['XY 配置无效','Z ≈ 100 μm']);
    await checkLayout('invalid-scale');
    await send({xy_scale_warning:null});
    await checkLayout('soft-ready');
    await send({position:{...position,z_steps:19210,z_mm:19.21},z_soft_limit:{...soft,remaining_steps:19160}});
    await manual.getByRole('button',{name:'6400 步',exact:true}).tap();
    expectClipped=true;
    await manual.locator('.jog-console-raise').tap();
    const last=manual.locator('[data-distance-receipt]');
    await last.filter({hasText:'上次 Z+ · 削边 790 步 ≈ 790 μm'}).waitFor();
    assert.equal(expectClipped,false);
    result.clipped=await last.innerText();
    await checkLayout('distance-clipped');
    await send({motor_power:false,position:{known:false},logs:[]});
    assert.equal(await last.innerText(),'');
    await send({motor_power:true,position,z_soft_limit:soft});
    await checkLayout('distance-reset');
    await manual.getByRole('button',{name:'1000 步',exact:true}).tap();
    assert.ok(await down.isDisabled());
    assert.match(await message.innerText(),/余量 300 步.*最多 100 步/);
    await checkLayout('over-cap');
    await manual.getByRole('button',{name:'100 步',exact:true}).tap();
    await send({z_soft_limit:{...soft,remaining_steps:40}});
    assert.ok(await down.isDisabled());
    assert.match(await message.innerText(),/余量.*40 步/);
    await checkLayout('over-floor');
    await send({z_limits:{up:true},z_soft_limit:{...soft,ready:false}});
    assert.ok(await down.isDisabled());
    assert.equal(await up.getAttribute('data-limit-state'),'triggered');
    await checkLayout('upper-hit');
    await send({z_limits:{up:false},motor_power:false,position:{known:false},
      z_soft_limit:{...soft,ready:false,remaining_steps:null}});
    assert.equal(await manual.locator('.jog-console-direction:enabled').count(),0);
    assert.equal(await grant.innerText(),'武装已失效');
    await send({armed:false,arm_mode:null,motor_power:true});
    assert.ok(await arm.isDisabled());
    assert.match(await message.innerText(),/重新归零/);
    await checkLayout('lost-reference');
    await send({position,armed:true,arm_mode:'session',z_soft_limit:soft});
    await page.evaluate(()=>document.querySelector('mcv-shell').events.onerror());
    assert.equal(await power.innerText(),'电机电源未知');
    assert.equal(await manual.locator('.jog-console-direction:enabled').count(),0);
    await send({});
    const pending={id:'pending-power',kind:'motion',expires_at:Date.now()/1000+20};
    await send({confirmation:pending});
    await send({motor_power:false});
    assert.ok(await page.locator('mcv-confirm button.primary').isDisabled());
    assert.ok(await page.locator('mcv-confirm button:not(.primary)').isEnabled());
    await send({motor_power:true,armed:false});
    assert.ok(await page.locator('mcv-confirm button.primary').isDisabled());
    await send({confirmation:null,armed:true,arm_mode:'session'});
    await page.locator('#modal .overlay').waitFor({state:'hidden'});
    await manual.getByRole('button',{name:'10 步',exact:true}).tap();
    expectRefusal=true;
    await down.tap();
    await page.locator('#toast .toast').filter({hasText:refusal}).waitFor();
    assert.equal(expectRefusal,false);
    assert.doesNotMatch(await page.locator('#toast').innerText(),/Z_SOFT_CAP/);
    assert.equal(await manual.locator('[data-distance-receipt]').innerText(),'Z− · 距离未确认');
    await snap('rejected');
    await page.locator('#toast mcv-toast').waitFor({state:'detached'});
    await send({phase:'live',camera:true,evidence:'camera',scan_focus:null,arm_scope:'workflow',
      focus_requirements:{armed_session:true,preflight_reason:'',down_ready:true,z_window_ready:true}});
    await manual.locator('.manual-focus').tap();
    const firstFocus=page.locator('mcv-work [data-action="scan.focus"]');
    await firstFocus.waitFor();
    assert.ok(await firstFocus.isEnabled());
    const header=page.locator('#header');
    assert.equal(await header.locator('[data-motor-power]').innerText(),'电机电源已接通');
    assert.match(await header.locator('[data-header-upper]').innerText(),/未触发/);
    await page.waitForFunction(()=>!document.querySelector('mcv-work.d6-view-enter'));
    await snap('focus-first');
    const headerBounds=await header.evaluate(h=>[...h.querySelectorAll('.logo,.step-menu summary,.header-drive,.header-safety strong,.safety-pill,.mode-menu summary,.tools-menu summary,.global-stop')].map(n=>{
      const r=n.getBoundingClientRect();return {x:r.x,right:r.right,top:r.top,bottom:r.bottom,name:n.innerText};
    }));
    for(const [i,r] of headerBounds.entries()){
      assert.ok(r.x>=0&&r.right<=viewport.width+.5,JSON.stringify(r));
      for(const q of headerBounds.slice(i+1))assert.ok(Math.min(q.right,r.right)-Math.max(q.x,r.x)<=1||
        Math.min(q.bottom,r.bottom)-Math.max(q.top,r.top)<=1,JSON.stringify([q,r]));
    }
    result.header=headerBounds;
    await send({focus_requirements:{...state.focus_requirements,down_ready:false,down_reason:'下行余量 20 步，无法完成对焦'}});
    assert.ok(await firstFocus.isDisabled());
    assert.match(await page.locator('.work .audit').innerText(),/下行余量 20 步/);
    assert.ok(await page.locator('[data-action="scan.skipFocus"]').isEnabled());
    await send({motor_power:false,armed:false,arm_mode:null,arm_scope:null});
    assert.ok(await page.locator('mcv-work [data-action="arm"]').isDisabled());
    assert.ok(await firstFocus.isDisabled());
    assert.equal(await header.locator('[data-motor-power]').innerText(),'电机电源未接通');
    await snap('focus-power-off');
    await send({motor_power:true,armed:true,arm_mode:'session'});
    const req = {scan_ready:true,camera_ready:true,armed_session:true,lower_limit_fitted:false,down_ready:true,
      down_reason:'',z_window_ready:true,score:'离线',half:100,coarse:10,fine:1};
    await send({phase:'review',selected:'T1',targets:[{id:'T1',included:true,gx:0,gy:0,x:0,y:0}],
      panorama:{width_px:100,height_px:100,frame:'',range_mm:{width:1,height:1}},
      scan:{artifact_id:'offline'},workflow:{page:3,stage:'ready',visits:[]},z_soft_limit:soft,focus_requirements:req});
    const focus=page.locator('[data-action="target.focus"]');
    await focus.waitFor();
    assert.ok(await focus.isEnabled());
    await snap('focus-ready');
    const reason='对焦至少需向下 100 步，当前余量 20 步，请核对最低点和高度';
    await send({focus_requirements:{...req,down_ready:false,down_reason:reason},
      z_soft_limit:{...soft,remaining_steps:20}});
    assert.ok(await focus.isDisabled());
    assert.match(await page.locator('.target-focus').innerText(),/对焦至少需向下 100 步，当前余量 20 步，请核对最低点和高度/);
    await snap('focus-blocked');
    for(const key of ['scan_ready','camera_ready','armed_session','z_window_ready']){
      await send({focus_requirements:{...req,[key]:false}});
      assert.ok(await focus.isDisabled(),key);
    }
    await send({focus_requirements:{...req,down_ready:false,down_reason:reason,z_window_ready:false,min_z_um:150,max_z_um:19900},
      position:{...position,z_steps:70,z_mm:0.07}});
    assert.ok(await page.getByRole('button',{name:'Z+100',exact:true}).isEnabled());
    assert.ok(await page.getByRole('button',{name:'Z−100',exact:true}).isDisabled());
    const legacy={...req};delete legacy.down_ready;
    await send({focus_requirements:legacy});
    assert.ok(await focus.isDisabled());
    await send({focus_requirements:{...legacy,lower_limit_fitted:true}});
    assert.ok(await focus.isEnabled());
    assert.deepEqual(result.errors,[]);
    assert.deepEqual(result.unexpected,[]);
    assert.equal(result.intercepted.length,1);
    result.passed=true;
  } finally {
    await context.close();
  }
}

test('Z protection display and focus conditions in an isolated touchscreen', {timeout:90000}, async t => {
  const root = resolve(process.env.MCV_Z_UI_OUTPUT || tmpdir());
  await mkdir(root,{recursive:true});
  const output = await mkdtemp(join(root,'z-ui-'));
  console.log(output);
  const browser = await chromium.launch({headless:true,executablePath:process.env.MCV_QA_BROWSER,
    args:['--disable-background-networking','--disable-gpu','--host-resolver-rules=MAP * ~NOTFOUND']});
  const report = {scope:'Fully intercepted offline data. No physical device, real bridge, or actual motions.',cases:[]};
  try {
    for (const viewport of [{width:800,height:480},{width:1920,height:1080}]) {
      await t.test(viewport.width+'x'+viewport.height, async () => {
        const result = {viewport,passed:false,panels:{},errors:[],unexpected:[],intercepted:[],inputs:{},screenshots:{}};
        report.cases.push(result);
        await exercise(browser, viewport, output, result);
      });
    }
  } finally {
    await browser.close();
    report.test=sha(await readFile(fileURLToPath(import.meta.url)));
    report.passed=report.cases.length===2&&report.cases.every(row=>row.passed);
    await writeFile(join(output,'summary.json'),JSON.stringify(report,null,2)+'\n');
  }
});
