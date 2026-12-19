// Full production shell. Every URL is intercepted, including /api/state and
// registered-visit reads. No bridge, camera, port or shared directory is opened.
import assert from 'node:assert/strict';
import {mkdir,mkdtemp,readFile,writeFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {tmpdir} from 'node:os';
import {dirname,join,resolve} from 'node:path';
import test from 'node:test';
import {fileURLToPath} from 'node:url';
import {DEFAULT_XY_STEPS_PER_MM,Z_STEPS_PER_MM} from '../xy-scale-constants.js';

const ui=resolve(dirname(fileURLToPath(import.meta.url)),'..');
const {chromium}=createRequire(import.meta.url)(process.env.MCV_PLAYWRIGHT_PATH||'playwright');
const origin='http://127.0.0.1:18081',run='a'.repeat(24),visitId='b'.repeat(24),attempt='c'.repeat(24);
const position={known:true,x_steps:0,y_steps:0,z_steps:350,z_mm:.35,reference_epoch:1};
const base={session:'offline-screen',revision:1,mode:'real',phase:'live',camera:true,evidence:'camera',frame:null,
  panorama:null,busy:false,armed:false,stopped:false,logs:[],targets:[],position,csrf_token:'offline-only',
  motor_power:true,motor_power_required:true,z_limit_fitted:{up:true,down:false},z_limits:{up:false},
  z_soft_limit:{enabled:true,ready:true,remaining_steps:300,floor_steps:50,max_down_steps:100,reason:''},
  light:{available:true,percent:45,enabled:true},scan_focus:null,
  focus_requirements:{camera_ready:true,armed_session:false,lower_limit_fitted:false,down_ready:true,z_window_ready:true}};
const target={id:'T1',included:true,shape:'circle',source:'manual',cx:160,cy:120,r:36,gx:2,gy:2,x:0,y:0,
  focus:{source:'scan_origin',attempt_id:attempt,xy_target_steps:[0,0],status:'focused',z_steps:350},
  manual_adjustments:[{focus_attempt:attempt,base_position:position,position}]};
const visit={id:'T1',visit_id:visitId,attempt_id:attempt,round:2,arrived:true,destination:position,source:'real',
  pump_connected:false,sha256:'a'.repeat(64),result:{decision:'review',reasons:['missing_gold']}};

async function runCase(browser,viewport,dir){
  const ctx=await browser.newContext({viewport,hasTouch:true,locale:'zh-CN',serviceWorkers:'block'});
  const page=await ctx.newPage(),unexpected=[],errors=[],reads=[],shots=[],state=structuredClone(base);
  page.setDefaultTimeout(4200);
  let preview;
  page.on('pageerror',error=>errors.push(error.message));
  await ctx.route('**/*',async route=>{
    const req=route.request(),url=new URL(req.url()),path=url.pathname;
    if(url.origin===origin&&req.method()==='GET'){
      if(path==='/api/state')return route.fulfill({json:state});
      if(path==='/favicon.ico')return route.fulfill({status:204});
      if(path==='/api/recheck-preview/'+visitId&&url.search===''&&req.headers()['x-mcv-token']===state.csrf_token){
        reads.push(path);
        return route.fulfill({json:preview});
      }
      if(path==='/xy-scale-constants.js')return route.fulfill({contentType:'text/javascript',
        body:'export const DEFAULT_XY_STEPS_PER_MM = '+DEFAULT_XY_STEPS_PER_MM+';\nexport const Z_STEPS_PER_MM = '+Z_STEPS_PER_MM+';\n'});
      const asset=path==='/'?'index.html':path.slice(1);
      if(/^(?:index\.html|[\w-]+\.(?:js|css)|assets\/(?:icons\/)?[\w.-]+\.(?:svg|webp))$/.test(asset)){
        return route.fulfill({path:join(ui,asset)});
      }
    }
    unexpected.push(req.method()+' '+path);
    return route.abort('blockedbyclient');
  });
  await ctx.addInitScript(()=>{
    window.EventSource=class extends EventTarget {
      constructor(path){super();if(path!=='/api/events')throw Error('Unexpected event stream')}
      close(){}
    };
  });
  const send=async patch=>{
    Object.assign(state,patch);state.revision++;
    await page.evaluate(s=>document.querySelector('mcv-shell').events.dispatchEvent(
      new MessageEvent('state',{data:JSON.stringify(s)})),state);
  };
  const snap=async label=>{
    const name=viewport.width+'x'+viewport.height+'-'+label+'.png';
    shots.push(name);
    await page.evaluate(async()=>{
      const finite=document.getAnimations().filter(a=>a.effect?.getComputedTiming().endTime<1000);
      await Promise.allSettled(finite.map(a=>a.finished));
      await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    });
    await page.screenshot({path:join(dir,name),animations:'disabled'});
  };
  const available=async locator=>{
    const result=await locator.evaluate(el=>{
      const r=el.getBoundingClientRect(),hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
      return {height:r.height,top:r.top,bottom:r.bottom,left:r.left,right:r.right,visible:el.contains(hit),text:el.innerText};
    });
    assert.ok(result.height>=43.5&&result.top>=0&&result.bottom<=viewport.height+.5&&result.left>=0&&
      result.right<=viewport.width+.5&&result.visible,JSON.stringify(result));
  };
  const button=kind=>page.locator('mcv-work-guide[data-kind="'+kind+'"] button');
  const panel=page.locator('.wg-panel'),stop=page.locator('#header .global-stop');
  const open=async kind=>{
    await button(kind).waitFor();await available(button(kind));
    await button(kind).tap();await panel.waitFor();
    await available(stop);await available(panel.locator('[data-wg-close]'));
    assert.ok(await page.locator('#content').evaluate(n=>n.inert));
  };
  const close=async()=>{
    await panel.locator('[data-wg-close]').tap();await panel.waitFor({state:'detached'});
    assert.ok(await page.locator('#content').evaluate(n=>!n.inert));
  };
  try{
    await page.goto(origin+'/#work');
    await button('ability').waitFor();
    await page.waitForFunction(()=>!document.querySelector('mcv-work.d6-view-enter'));
    await snap('focus');
    const manual=page.locator('.wg-actions [data-action="tool.nav"]');
    await available(manual);
    await available(page.locator('.work-brightness input'));
    assert.match(await page.locator('.work-brightness').innerText(),/45%/);
    assert.deepEqual(JSON.parse(await manual.getAttribute('data-args')),{id:'jog'});
    assert.ok(await page.locator('mcv-work [data-action="scan.focus"]').isDisabled());
    await open('ability');
    assert.match(await panel.innerText(),/未安装/);
    assert.match(await panel.innerText(),/未武装/);
    assert.match(await panel.innerText(),/等待首帧/);
    await snap('ability');
    await send({capture_frame_stale:true});
    await panel.waitFor({state:'detached'});
    await open('ability');
    assert.match(await panel.innerText(),/无信号/);
    await send({capture_frame_stale:false,motor_power:false});
    await panel.waitFor({state:'detached'});
    assert.ok(await page.locator('mcv-work [data-action="scan.focus"]').isDisabled());
    await send({motor_power:true});
    await manual.tap();
    await page.locator('mcv-jog .manual-focus').tap();
    await button('ability').waitFor();
    const images=await page.evaluate(()=>[0,1,2].map(i=>{
      const canvas=document.createElement('canvas'),c=canvas.getContext('2d');
      canvas.width=480;canvas.height=320;
      c.fillStyle='#555';c.fillRect(0,0,480,320);
      c.fillStyle=['#222','#333','#444'][i];c.fillRect(144,84,48,72);
      c.fillStyle='white';c.font='18px serif';c.fillText('OFFLINE '+i,20,296);
      return canvas.toDataURL('image/png');
    }));
    const panorama={width_px:480,height_px:320,frame:images[0],frame_count:1,evidence:'real_scan',range_mm:{width:6,height:4}};
    const workflow={page:3,stage:'ready',visits:[],run_id:run,session:state.session,reference_epoch:1,order:'focus_first',
      ready:true,scan_focus:{status:'focused',z_steps:350},alignment:{preview:images[1]}};
    await send({phase:'review',selected:'T1',targets:[target],panorama,scan:{artifact_id:run},workflow});
    await button('range').waitFor();
    await snap('mark');
    await open('range');
    const svg=panel.locator('.wg-range svg');
    assert.equal(await svg.locator('image').getAttribute('href'),images[0]);
    const point=async (x,y)=>svg.evaluate((svg,p)=>{
      const q=new DOMPoint(...p).matrixTransform(svg.getScreenCTM());
      return [q.x,q.y];
    },[x,y]);
    await page.mouse.move(...await point(270,76));await page.mouse.down();
    await page.mouse.move(...await point(345,166));await page.mouse.up();
    const status=panel.locator('[role="status"]');
    assert.match(await status.innerText(),/图上间距/);
    const dim=panel.locator('[data-dim="radius"]');
    await dim.fill('96');
    await panel.locator('[data-dim="error"]').fill('30');
    assert.match(await status.innerText(),/触及保护框/);
    await available(panel.locator('[data-clear]'));
    await snap('range');
    await panel.locator('[data-clear]').tap();
    assert.match(await status.innerText(),/尚未/);
    await close();
    assert.deepEqual(await page.evaluate(()=>document.querySelector('mcv-shell').state.targets),[target]);
    await send({workflow:{...workflow,page:5}});
    await open('compare');
    assert.match(await panel.innerText(),/缺少完整/);
    assert.equal(reads.length,0);
    await close();
    preview={run_id:run,visit_id:visitId,target_id:'T1',round:2,evidence:'unverified',before:images[0],after:images[1],gold:null};
    await send({workflow:{...workflow,page:5,visits:[visit]}});
    assert.match(await page.locator('.six-summary').innerText(),/回位回执\s+1 \/ 1/);
    assert.match(await page.locator('.six-summary').innerText(),/未核验实际位置/);
    assert.match(await page.locator('.six-targets').innerText(),/T1 · 已收回执/);
    if(viewport.width===800){
      const gap=await page.locator('.six-return').evaluate(el=>{
        const r=document.createRange();r.selectNodeContents(el.querySelector('h3'));
        return el.querySelector('.six-guide summary').getBoundingClientRect().left-r.getBoundingClientRect().right;
      });
      assert.ok(gap>=8,'heading gap '+gap);
    }
    await snap('recheck');
    await open('compare');
    await panel.locator('[data-view]').waitFor();
    assert.equal(await panel.locator('figure').count(),2);
    assert.ok(await panel.locator('[data-ref]').isDisabled());
    await snap('compare');
    await panel.locator('[data-view]').tap();
    await panel.locator('input').fill('72');
    assert.equal(await panel.locator('.wg-slide').evaluate(el=>el.style.getPropertyValue('--wg-split')),'72%');
    const box=await panel.locator('.wg-pair').boundingBox();
    assert.ok(box.height>120&&Math.abs(box.width/box.height-1.5)<.01);
    const slider=await panel.locator('input').boundingBox();
    const thumb=await panel.locator('input').evaluate(n=>parseFloat(getComputedStyle(n).getPropertyValue('--wg-thumb')));
    assert.ok(Math.abs((slider.x+thumb/2+(slider.width-thumb)*.72)-(box.x+box.width*.72))<1);
    await snap('split');
    await close();
    preview.gold=images[2];
    await open('compare');
    await panel.locator('[data-ref]').tap();
    assert.equal(await panel.locator('figure img').first().getAttribute('src'),images[2]);
    await close();
    preview.target_id='T2';
    await open('compare');
    await panel.getByText(/无法核对/).waitFor();
    assert.equal(await panel.locator('img').count(),0);
    await close();
    await send({workflow:{...workflow,page:5,visits:[{...visit,source:'mock'}]}});
    await open('compare');
    assert.match(await panel.innerText(),/缺少完整/);
    await send({stopped:true});
    await panel.waitFor({state:'detached'});
    assert.ok(await button('compare').isDisabled());
    assert.equal(reads.length,3);
    assert.deepEqual(errors,[]);
    assert.deepEqual(unexpected,[]);
    return {viewport,shots,reads,unexpected,errors};
  }catch(err){
    await snap('failed');
    throw new Error([String(err),err.stack,JSON.stringify({errors,unexpected,shots})].join('\n'));
  }finally{await ctx.close()}
}

test('Work guidance keeps STOP reachable and never submits a device intent',{timeout:60000},async t=>{
  const root=resolve(process.env.MCV_GUIDANCE_OUTPUT||tmpdir());
  await mkdir(root,{recursive:true});
  const dir=await mkdtemp(join(root,'guidance-')),results=[];
  console.log(dir);
  const browser=await chromium.launch({headless:true,executablePath:process.env.MCV_QA_BROWSER,
    args:['--disable-background-networking','--disable-gpu','--host-resolver-rules=MAP * ~NOTFOUND']});
  try{
    for(const viewport of [{width:800,height:480},{width:1920,height:1080}]){
      await t.test(viewport.width+'x'+viewport.height,async()=>results.push(await runCase(browser,viewport,dir)));
    }
  }finally{
    await browser.close();
    await writeFile(join(dir,'summary.json'),JSON.stringify({simulationOnly:true,passed:results.length===2,results},null,2)+'\n');
  }
});
