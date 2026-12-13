// Reproducible touch run against an isolated loopback Bridge, never an operator endpoint.
// MCV_SIX_SCREENS, MCV_QA_BROWSER, MCV_PLAYWRIGHT_PATH and MCV_QA_PYTHON match six-step.mjs.
import assert from 'node:assert/strict';
import {once} from 'node:events';
import {randomInt} from 'node:crypto';
import {spawn} from 'node:child_process';
import {mkdir, mkdtemp, writeFile} from 'node:fs/promises';
import {createInterface} from 'node:readline';
import {tmpdir} from 'node:os';
import {dirname, join, resolve} from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';

const project = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const pw = process.env.MCV_PLAYWRIGHT_PATH || join(project, 'node_modules/playwright');
const {chromium} = await import(pathToFileURL(join(pw,'index.mjs')).href);
const root = await mkdtemp(join(tmpdir(), 'mcv-six-touch-'));
const screens = process.env.MCV_SIX_SCREENS || join(root,'screens');
await mkdir(screens,{recursive:true});
const pin = String(randomInt(100000,1000000));
await writeFile(join(root,'kiosk.local.json'),JSON.stringify({pin, port:0}));
const fixture = [
  'import sys,threading',
  'from pathlib import Path',
  'from demo.web_bridge import Bridge, Server',
  'from demo import xy_scan',
  'root = Path(sys.argv[1])',
  'plan = xy_scan.plan_scan',
  'xy_scan.plan_scan = lambda width,height,**kw: plan(width,height,frame_width_px=64,frame_height_px=43,pixel_pitch_mm=.01375)',
  'bridge = Bridge(root/"bridge",mode="mock",config_path=root/"kiosk.json",timeout=20,tick=.01)',
  'assert bridge.mode=="mock"',
  'server = Server(("127.0.0.1",0),bridge)',
  'threading.Thread(target=server.serve_forever,daemon=True).start()',
  'print("http://127.0.0.1:"+str(server.server_port),flush=True)',
  'try: sys.stdin.buffer.read(1)',
  'finally:',
  '    bridge.close()',
  '    server.shutdown()',
  '    server.server_close()',
  '    assert not any(b"PUMP" in line for line in bridge.serial.writes)',
].join('\n');
const child = spawn(process.env.MCV_QA_PYTHON||'python',['-B','-u','-c',fixture,root],{
  cwd:project, windowsHide:true, stdio:['pipe','pipe','inherit'],
  env:{...process.env,PYTHONUTF8:'1',MCV_DATA_DIR:join(root,'dataset')},
});
const closed=once(child,'close');
let browser,page,cdp;
const events=[],errors=[];
const save = (name, info) => {
  events.push({name,...info});
  console.log(name, JSON.stringify(info));
};
const snap = async name=>{
  await page.evaluate(()=>document.fonts.ready);
  await page.screenshot({path:join(screens,name+'.png'),animations:'disabled'});
  const sizes=await page.evaluate(()=>{
    const root=document.querySelector('#modal .dialog')||document.querySelector('#content');
    const hscroll=[root,...root.querySelectorAll('*')].filter(el=>el.clientWidth>0 &&
      el.scrollWidth>el.clientWidth+2 && ['auto','scroll'].includes(getComputedStyle(el).overflowX));
    const stop=document.querySelector('.global-stop').getBoundingClientRect();
    return {
      width:innerWidth,height:innerHeight,
      horizontal:hscroll.map(el=>el.className),
      stop:stop.left>=0&&stop.right<=innerWidth&&stop.top>=0&&stop.bottom<=innerHeight,
    };
  });
  save(name,sizes);
  assert.deepEqual(sizes.horizontal,[]);
  assert.equal(sizes.stop,true);
};
const button=name=>page.getByRole('button',{name,exact:true});
const tap=name=>button(name).tap();
const wait=fn=>page.waitForFunction(fn,null,{timeout:30000});
const gesture=async(x,y,dx,dy)=>{
  const point=i=>({x:Math.round(x+dx*i/12),y:Math.round(y+dy*i/12)});
  const fire=(type,points)=>cdp.send('Input.dispatchTouchEvent',{type,touchPoints:points});
  await fire('touchStart',[point(0)]);
  for(let i=1;i<=12;i++){
    await fire('touchMove',[point(i)]);
    await page.waitForTimeout(17);
  }
  await fire('touchEnd',[]);
  await page.waitForTimeout(300);
};
async function scrollDown(selector) {
  const area=page.locator(selector);
  const before=await area.evaluate(el=>[el.scrollTop,el.scrollHeight-el.clientHeight]);
  if(before[1]<=before[0]+2)return;
  const b=await area.boundingBox();
  await gesture(b.x+b.width*.43,b.y+b.height*.85,0,-b.height*.61);
  const after=await area.evaluate(el=>el.scrollTop);
  save(selector,{before:before[0],limit:before[1],after});
  assert.ok(after>before[0],'touch swipe failed in '+selector);
}
async function unlock(){
  const logo=page.locator('[data-logo]');
  const b=await logo.boundingBox();
  await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:b.x+b.width/2,y:b.y+b.height/2}]});
  await page.locator('#modal input').waitFor();
  await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
  await page.waitForTimeout(450);
  await page.locator('#modal input').waitFor();
}
async function maintenance(){
  await unlock();
  await page.locator('#modal input').fill(pin);
  await page.locator('#modal [data-action="pin.submit"]').tap();
  await tap('XY 标定');
}
async function cameraFit(selector,name){
  await page.waitForFunction(q=>document.querySelector(q)?.naturalWidth>0,selector);
  const reading=await page.locator(selector).evaluate(image=>{
    const r=image.getBoundingClientRect(),css=getComputedStyle(image);
    const stage=image.closest('.stage'),box=stage.getBoundingClientRect();
    const source=stage.querySelector('.stage-caption').getBoundingClientRect();
    const factor=Math.min(r.width/image.naturalWidth,r.height/image.naturalHeight);
    return {fit:css.objectFit,position:css.objectPosition,natural:[image.naturalWidth,image.naturalHeight],
      shown:[image.naturalWidth*factor,image.naturalHeight*factor],
      clear:r.left>=box.left&&r.right<=box.right&&r.top>=box.top&&r.bottom<=source.top&&box.bottom<=innerHeight};
  });
  save(name,reading);
  await snap(name);
  assert.equal(reading.fit,'contain');
  assert.equal(reading.position,'50% 50%');
  assert.ok(reading.clear);
  if(name==='00-compact-live')assert.ok(reading.shown[1]>=280);
}
async function scan(){
  await snap('00-entry');
  await page.setViewportSize({width:800,height:480});
  await tap('MOCK 全流程');
  await snap('00-compact-entry');
  const entry=await page.evaluate(()=>{
    const box=q=>document.querySelector(q).getBoundingClientRect();
    const stage=box('.work .stage');
    const open=document.querySelector('.work .stage .primary[data-action="camera.open"]');
    const button=open.getBoundingClientRect();
    const badge=box('#header .safety-pill');
    if(badge.height<=0||badge.bottom>stage.top||badge.top<0)throw Error('safety must remain clear of the camera image');
    return {height:stage.height,fullButton:button.top>=stage.top&&button.bottom<=stage.bottom&&button.bottom<=innerHeight&&
      button.top>=badge.bottom&&button.height>=44&&open.contains(document.elementFromPoint(button.left+button.width/2,button.top+button.height/2))};
  });
  assert.equal(await page.locator('[data-action="camera.open"]:visible').count(),1);
  assert.equal(await page.locator('button[data-action="stop"]:visible').count(),2);
  await unlock();
  await snap('00-compact-pin');
  const pinFits=await page.locator('#modal .dialog').evaluate(el=>{
    const controls=[...el.querySelectorAll('#pin-mount button')],box=el.getBoundingClientRect();
    return el.scrollHeight<=el.clientHeight+1&&controls.length===14&&controls.every(button=>{
      const r=button.getBoundingClientRect();
      return r.top>=box.top&&r.bottom<=box.bottom&&r.bottom<=innerHeight&&r.height>=44&&
        button.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));
    });
  });
  assert.ok(pinFits,'all 12 keypad keys, cancel and confirm must be fully usable at 800x480');
  await page.locator('#pin-mount [data-action="overlay.close"]').tap();
  await page.locator('#modal input').waitFor({state:'detached'});
  await page.locator('.work .stage .primary[data-action="camera.open"]').tap();
  await wait(()=>document.querySelector('mcv-shell').state.camera);
  await cameraFit('.work .stage [data-camera-frame]','00-compact-preview');
  await page.locator('.tools-menu summary').tap();
  await tap('实时画面');
  await cameraFit('.live-frame [data-camera-frame]','00-compact-live');
  await tap('← 返回流程');
  await page.locator('.work-mock-scan').waitFor();
  await tap('人工归零');
  await page.locator('#modal mcv-confirm button',{hasText:'确认'}).tap();
  await wait(()=>document.querySelector('mcv-shell').state.position.known&&!document.querySelector('mcv-shell').state.busy);
  await tap('持续武装');
  await wait(()=>document.querySelector('mcv-shell').state.armed);
  if(await page.locator('[data-action="scan.skipFocus"]').count())await tap('跳过并留痕');
  await tap('扫描 3×3 mm');
  await wait(()=>document.querySelector('mcv-shell').state.confirmation?.kind==='motion'&&
    document.querySelector('#modal mcv-confirm .dialog')?.innerText.includes('不向真机发送指令'));
  await page.locator('#modal mcv-confirm button',{hasText:'取消'}).waitFor();
  await snap('00-compact-motion');
  const motion=await page.evaluate(()=>{
    const dialog=document.querySelector('#modal mcv-confirm .dialog');
    const text=dialog.innerText;
    const badge=dialog.querySelector('.safety-pill')?.getBoundingClientRect();
    const number=dialog.querySelector('p').getBoundingClientRect();
    const stop=document.querySelector('.global-stop'), box=stop.getBoundingClientRect();
    return {honest:text.includes('模拟')&&!text.includes('打开串口发送'),
      readable:Boolean(badge&&badge.bottom<=number.top&&dialog.scrollHeight<=dialog.clientHeight+2),
      stopHit:stop.contains(document.elementFromPoint(box.left+box.width/2,box.top+box.height/2))};
  });
  await page.locator('#modal mcv-confirm button',{hasText:'取消'}).tap();
  await wait(()=>{const s=document.querySelector('mcv-shell').state;return s.phase==='live'&&!s.confirmation&&!s.busy});
  await page.locator('#modal mcv-confirm').waitFor({state:'detached'});
  await snap('00-compact-cancel');
  const cancelled=await page.evaluate(()=>{
    const progress=document.querySelector('[aria-current="step"]')?.textContent;
    const frame=document.querySelector('.stage .stage-caption')?.textContent;
    const area=document.querySelector('.work-scanning-controls');
    const stop=area.querySelector('[data-action="stop"]').getBoundingClientRect();
    return {progress,frame,stopVisible:stop.bottom<=area.getBoundingClientRect().bottom};
  });
  save('compact',{entry,motion,cancelled});
  assert.ok(entry.height>=145&&entry.fullButton,'camera action must be fully visible');
  assert.deepEqual(motion,{honest:true,readable:true,stopHit:true});
  assert.match(cancelled.progress,/^2 /);
  assert.match(cancelled.frame,/中断|未完成/);
  assert.doesNotMatch(cancelled.frame,/拼接全图/);
  assert.equal(cancelled.stopVisible,true);
  await page.setViewportSize({width:1024,height:600});
  if(!await page.evaluate(()=>document.querySelector('mcv-shell').state.armed))await tap('持续武装');
  await wait(()=>document.querySelector('mcv-shell').state.armed);
  await snap('01-short-scan');
  await page.locator('.work .audit details summary').tap();
  await scrollDown('.work .rail');
  await page.locator('.work .audit details summary').tap();
  if(await page.locator('[data-action="scan.skipFocus"]').count())await tap('跳过并留痕');
  await tap('扫描 3×3 mm');
  // Stay inside the mock page. Exercise every confirmation as a touchscreen operator.
  const t0=Date.now();
  let count=0;
  while(Date.now()-t0<90000) {
    const s=await page.evaluate(()=>{const s=document.querySelector('mcv-shell').state;
      return {step:s.phase,kind:s.confirmation?.kind,id:s.confirmation?.id,mode:s.mode};
    });
    assert.equal(s.mode,'mock');
    if(s.step==='review')break;
    if(s.kind==='motion'){
      await page.locator('#modal mcv-confirm button',{hasText:'确认'}).tap();
      await page.waitForFunction(id=>document.querySelector('mcv-shell').state.confirmation?.id!==id,s.id);
      count++;
    }else await page.waitForTimeout(40);
  }
  await page.locator('.six[data-step="3"]').waitFor();
  save('scan-confirmations',{count});
}
async function draw(x,y,compact=false){
  await tap('＋ 添加人工形状');
  if(compact){
    await page.setViewportSize({width:800,height:480});
    await page.locator('[data-editor-canvas]').waitFor();
    await snap('02-compact-draw');
    const bottom=await page.locator('[data-editor-empty]').evaluate(el=>el.getBoundingClientRect().bottom);
    const top=await page.locator('[data-editor-canvas]').evaluate(el=>el.getBoundingClientRect().top);
    assert.ok(bottom<=top,'annotation hint must not overlap the canvas');
    await page.setViewportSize({width:1024,height:600});
  }
  await tap('矩形');
  const b=await page.locator('[data-editor-canvas]').boundingBox();
  await gesture(b.x+x*b.width,b.y+y*b.height,40,35);
  await tap('完成 → 全图审核');
  await page.locator('.six[data-step="3"]').waitFor();
}
try{
  const {value:base}=await createInterface({input:child.stdout})[Symbol.asyncIterator]().next();
  assert.match(base,/^http:\/\/127\.0\.0\.1:\d+$/);
  browser=await chromium.launch({headless:true,executablePath:process.env.MCV_QA_BROWSER||undefined});
  const context=await browser.newContext({hasTouch:true,viewport:{width:1024,height:600},locale:'zh-CN'});
  page=await context.newPage();
  page.on('pageerror',err=>errors.push(err.message));
  page.setDefaultTimeout(8000);
  cdp=await context.newCDPSession(page);
  await page.goto(base+'/#work');
  await wait(()=>document.querySelector('mcv-shell')?.state?.mode==='mock');
  await scan();
  await draw(.3,.3,true);
  await draw(.5,.5);
  await draw(.65,.65);
  await snap('02-short-targets');
  await scrollDown('.six .panorama-rail');
  await page.locator('[data-action="target.select"]').filter({hasText:'T3'}).first().tap();
  await wait(()=>document.querySelector('mcv-shell').state.selected==='T3');
  await tap('去微调 →');
  await page.locator('.six[data-step="4"]').waitFor();
  await snap('03-short-focus');
  await scrollDown('.six .panorama-rail');
  await tap('提前结束并保存');
  await wait(()=>document.querySelector('mcv-shell').state.workflow?.stage==='done'&&!document.querySelector('mcv-shell').state.busy);
  await snap('06-short-skip');
  await scrollDown('.six-history');
  await unlock();
  await page.touchscreen.tap(15,200);
  await page.locator('#modal input').waitFor({state:'detached'});
  await unlock();
  await page.keyboard.press('Escape');
  await page.locator('#modal input').waitFor({state:'detached'});
  save('fresh-dismissals',{scrim:true,escape:true});
  await maintenance();
  await snap('07-short-tutorial');
  await tap('下一步');
  await snap('07a-short-prepare');
  await tap('下一步');
  await snap('08-short-measure');
  await tap('上一步');
  await tap('暂时收起');
  await page.locator('.six-cal [data-action="overlay.close"]').tap();
  await maintenance();
  assert.equal(await button('下一步').count(),1);
  await tap('不再提示');
  await tap('量测已导入图像');
  await page.locator('.six-cal [role="alert"]').waitFor();
  await snap('09-short-missing');
  await page.reload();
  await wait(()=>document.querySelector('mcv-shell')?.state?.mode==='mock');
  await maintenance();
  assert.equal(await button('下一步').count(),0);
  await tap('查看教程');
  await tap('下一步');
  await tap('暂时收起');
  await page.locator('.six-cal [data-action="overlay.close"]').tap();
  await page.reload();
  await wait(()=>document.querySelector('mcv-shell')?.state?.mode==='mock');
  await maintenance();
  assert.equal(await button('下一步').count(),0);
  await snap('10-short-hidden');
  await page.locator('.six-cal [data-action="overlay.close"]').tap();
  await tap('新一轮');
  await wait(()=>!document.querySelector('mcv-shell').state.workflow);
  assert.deepEqual(errors,[]);
  save('touch',{status:'passed'});
}catch(err){
  if(page&&!page.isClosed())await page.screenshot({path:join(screens,'failure.png'),mask:[page.locator('#modal input')]});
  throw err;
}finally{
  await writeFile(join(screens,'touch.json'),JSON.stringify({events,errors},null,2));
  await browser?.close();
  child.stdin.end();
  assert.equal((await closed)[0],0);
}
