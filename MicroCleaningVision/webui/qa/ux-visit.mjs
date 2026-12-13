// Reuse the product's isolated mock scan and focus fixture. From step 4 on,
// every movement follows the touchscreen UI's own arming/confirmation rules.
import assert from 'node:assert/strict';
import {once} from 'node:events';
import {spawn} from 'node:child_process';
import {mkdir,mkdtemp} from 'node:fs/promises';
import {createInterface} from 'node:readline';
import {tmpdir} from 'node:os';
import {dirname,join,resolve} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
const project=resolve(dirname(fileURLToPath(import.meta.url)),'../..');
const pw=process.env.MCV_PLAYWRIGHT_PATH||join(project,'node_modules/playwright');
const {chromium}=await import(pathToFileURL(join(pw,'index.mjs')).href);
const root=await mkdtemp(join(tmpdir(),'mcv-touch-visit-'));
const screens=process.env.MCV_SIX_SCREENS||join(root,'screens');
await mkdir(screens,{recursive:true});
const fixture=`
import sys,threading,pytest
from pathlib import Path
sys.path.insert(0,'test')
from test_kiosk_six import send,answer_until_idle,START_Z,fixture_scan_plan,_scan_and_annotate
from test_web_bridge_arm_session import FakeClock
from demo.web_bridge import Bridge,Server
clock=FakeClock()
b=Bridge(Path(sys.argv[1])/'bridge',mode='mock',tick=.01,arm_clock=clock)
targets,_,_=_scan_and_annotate(b,fixture_scan_plan(pytest.MonkeyPatch()))
key=targets[0]['id']
assert b.mode=='mock'
h=b.snapshot()['panorama']['height_px']
send(b,'target.annotate',{'geometry':{'shape':'rect','points':[[24,h-32],[48,h-32],[48,h-8],[24,h-8]]}})
send(b,'target.review',{'id':b.snapshot()['targets'][-1]['id'],'included':False})
send(b,'target.select',{'id':key})
send(b,'workflow.step',{'step':3})
send(b,'workflow.adaptive',{'enabled':True})
send(b,'arm',{'mode':'session'})
send(b,'jog',{'direction':'UP','steps':START_Z})
answer_until_idle(b)
send(b,'target.focus',{'id':key})
state,_=answer_until_idle(b,timeout=45)
assert state['target_focus']['status']=='focused'
send(b,'workflow.step',{'step':2})
assert b.confirm.timeout==20
server=Server(('127.0.0.1',0),b)
threading.Thread(target=server.serve_forever,daemon=True).start()
print('http://127.0.0.1:'+str(server.server_port),flush=True)
try:
    # Advance only the injected idle clock. Keep the real confirmation
    # deadline, HTTP dispatch and all worker/serial behavior intact.
    while signal:=sys.stdin.buffer.read(1):
        clock.advance({b'I':600,b'L':17}[signal])
finally:
    b.close()
    server.shutdown()
    server.server_close()
    assert not any(b'PUMP' in line for line in b.serial.writes)
`;
const child=spawn(process.env.MCV_QA_PYTHON||'python',['-B','-u','-c',fixture,root],{
  cwd:project,windowsHide:true,stdio:['pipe','pipe','inherit'],
  env:{...process.env,PYTHONUTF8:'1',MCV_DATA_DIR:join(root,'dataset')},
});
const closed=once(child,'close');
let browser,page;
const state=()=>page.evaluate(()=>document.querySelector('mcv-shell').state);
const wait=fn=>page.waitForFunction(fn,null,{timeout:15000});
const snap=name=>page.screenshot({path:join(screens,name+'.png'),animations:'disabled'});
const tap=name=>page.getByRole('button',{name,exact:true}).tap();
const confirm=()=>page.locator('#modal mcv-confirm').getByRole('button',{name:'确认',exact:true}).tap();
// Measure Chrome's actual glyph sources, painted palette and animation frames.
// Looking at a CSS rule alone would miss font substitution and a skipped transition.
async function appearance(stage,selectors=[]){
  const client=await page.context().newCDPSession(page);
  await client.send('DOM.enable');
  await client.send('CSS.enable');
  const {root}=await client.send('DOM.getDocument');
  const fonts={};
  for(const selector of selectors){
    const {nodeId}=await client.send('DOM.querySelector',{nodeId:root.nodeId,selector});
    const {fonts:used}=await client.send('CSS.getPlatformFontsForNode',{nodeId});
    fonts[selector]=used.filter(f=>f.glyphCount>0).map(f=>f.familyName);
  }
  await client.detach();
  const color=await page.evaluate(()=>{
    const tones=new Set(),other=new Set(),red=[];
    for(const el of document.querySelectorAll('#header *,#content *,#modal *')){
      if(!el.getClientRects().length||el.matches('img,canvas'))continue;
      const style=getComputedStyle(el);
      for(const key of ['backgroundColor','color','borderTopColor',...(el instanceof SVGElement?['fill','stroke']:[])]){
        const v=style[key],match=v.match(/^rgba?\((\d+), (\d+), (\d+)/);
        if(!match||v.endsWith(', 0)'))continue;
        const [,r,g,b]=match.map(Number),delta=Math.max(r,g,b)-Math.min(r,g,b);
        if(delta<=18)tones.add(r>=210?'white':'ink');
        else if(r>g&&r>b&&Math.abs(g-b)<=24&&
            el.closest('[data-action="stop"],.safety-pill .dot.near,.stop-status,.jog-console-z-limit.triggered')){
          tones.add('emergency');
          if(key==='backgroundColor'&&el.matches('[data-action="stop"]'))red.push(el.textContent);
        }
        else other.add(v);
      }
    }
    return {tones:[...tones].sort(),other:[...other],red};
  });
  console.log('appearance',stage,JSON.stringify({fonts,color}));
  assert.deepEqual(color.other,[]);
  assert.deepEqual(color.tones,['emergency','ink','white']);
  assert.ok(color.red.includes('停止'));
  for(const names of Object.values(fonts))assert.ok(names.some(name=>/Serif|Georgia|Times|Song|宋|明體/i.test(name)),JSON.stringify(fonts));
}
async function markLayoutAndMotion(){
  await appearance('marks',['.step-menu summary strong','.mark-id strong','.mark-edit','.six .d8-shape-label']);
  const markContrast=await page.evaluate(()=>{
    const style=selector=>getComputedStyle(document.querySelector(selector));
    const selected='.d8-target-shape.selected ',button='.mark-row[aria-current="true"] .mark-id';
    return {button:style(button).backgroundColor,label:style(button+' strong').color,
      edge:style(selected+'.d8-contour').stroke,outline:style(selected+'.d8-underlay').stroke,
      pointer:style(selected+'.d8-underlay').pointerEvents,
      excluded:style('.d8-target-shape.excluded .d8-contour').strokeDasharray,
      included:style('.d8-target-shape:not(.excluded) .d8-contour').strokeDasharray};
  });
  assert.equal(markContrast.button,'rgb(255, 255, 255)');
  assert.equal(markContrast.label,'rgb(6, 6, 7)');
  assert.equal(markContrast.edge,markContrast.button);
  assert.equal(markContrast.outline,markContrast.label);
  assert.equal(markContrast.pointer,'none');
  assert.notEqual(markContrast.excluded,'none');
  assert.equal(markContrast.included,'none');
  for(const [width,height] of [[1440,900],[1024,600],[800,480]]){
    await page.setViewportSize({width,height});
    await snap('02-layout-'+width);
    const result=await page.evaluate(()=>{
      const buttons=[...document.querySelectorAll('.mark-row button')];
      const rail=document.querySelector('.panorama-rail').getBoundingClientRect();
      const image=document.querySelector('.panorama-image'),r=image.getBoundingClientRect();
      const ratio=document.querySelector('mcv-shell').state.panorama;
      return {width:innerWidth,height:r.height,count:buttons.length,
        ratioError:Math.abs(r.width/r.height-ratio.width_px/ratio.height_px),
        usable:buttons.every(el=>{
          const b=el.getBoundingClientRect();
          return b.height>=44&&b.width>=44&&b.top>=rail.top&&b.bottom<=rail.bottom+1&&el.scrollWidth<=el.clientWidth+1&&
            el.contains(document.elementFromPoint(b.left+b.width/2,b.top+b.height/2));
        })};
    });
    console.log('mark layout',JSON.stringify(result));
    assert.ok(result.usable&&result.count===9&&result.ratioError<.001);
    if(width===800)assert.ok(result.height>=340);
  }
  const key='.mark-row[data-review-target="T3"] .mark-id';
  const hit=await page.locator(key).boundingBox();
  await page.mouse.move(hit.x+hit.width/2,hit.y+hit.height/2);
  await page.mouse.down();
  await page.waitForTimeout(75);
  const pressed=await page.locator(key).evaluate(el=>getComputedStyle(el).boxShadow);
  const held=await page.locator(key).elementHandle();
  await page.evaluate(()=>document.querySelector('mcv-shell').load());
  await page.waitForTimeout(280);
  assert.equal(await held.evaluate(node=>node.isConnected),true,'a refresh detached a held target');
  await page.mouse.up();
  await held.dispose();
  await wait(()=>document.querySelector('mcv-shell').state.selected==='T3');
  await page.waitForTimeout(450);
  await snap('02-selected');
  const contrast=await page.locator(key).evaluate(button=>{
    const rgb=css=>css.match(/[\d.]+/g).map(Number);
    const over=([r,g,b,a=1],base)=>[r,g,b].map((c,i)=>c*a+base[i]*(1-a));
    const luminance=channels=>channels.reduce((sum,c,i)=>{
      const v=c/255;
      return sum+[.2126,.7152,.0722][i]*(v<=.04045?v/12.92:((v+.055)/1.055)**2.4);
    },0);
    const ratios=[...button.querySelectorAll('strong,span')].map(text=>{
      // A translucent hover color must be measured over its actual row.
      const layers=[];
      for(let n=text;n;n=n.parentElement)layers.push(rgb(getComputedStyle(n).backgroundColor));
      const bg=layers.reduceRight((base,layer)=>over(layer,base),[255,255,255]);
      const fg=over(rgb(getComputedStyle(text).color),bg);
      const a=luminance(fg),b=luminance(bg);
      return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
    });
    return {hovered:button.matches(':hover'),ratios};
  });
  console.log('selected hover contrast',JSON.stringify(contrast));
  assert.ok(contrast.hovered&&contrast.ratios.length===2&&contrast.ratios.every(value=>value>=7));
  const guide=page.locator('.six-guide summary');
  await guide.tap();
  await page.waitForTimeout(265);
  await snap('02-guide-open');
  await guide.tap();
  await page.emulateMedia({reducedMotion:'reduce'});
  await guide.tap();
  const reduced=await page.locator('.guide-explanation').evaluate(el=>
    ({animation:getComputedStyle(el).animationName,active:matchMedia('(prefers-reduced-motion: reduce)').matches}));
  await guide.tap();
  await page.emulateMedia({reducedMotion:'no-preference'});
  console.log('press and reduced',JSON.stringify({pressed,reduced}));
  assert.notEqual(pressed,'none');
  assert.deepEqual(reduced,{animation:'none',active:true});
}
// Keep a genuine press across an authorization change. No synthetic clicks
// or retries: the browser has to generate one target.select on pointerup.
async function checkHeldTarget(id,natural){
  const mockCommand=(action)=>page.evaluate(intent=>{
    const shell=document.querySelector('mcv-shell');
    if(shell.state.mode!=='mock')throw Error('Mock fixture required');
    return shell.send(intent,intent==='arm'?{mode:'session'}:{});
  },action);
  assert.ok(await mockCommand('arm'));
  const prior=await state(),requests=[];
  assert.ok(prior.armed&&prior.focus_requirements.armed_session&&prior.selected!==id);
  assert.equal(prior.arm_scope,'workflow');
  const record=r=>{
    if(r.method()==='POST'&&new URL(r.url()).pathname==='/api/intents'){
      const body=r.postDataJSON();
      if(body.intent==='target.select')requests.push(body.args.id);
    }
  };
  page.on('request',record);
  const held=await page.locator('.mark-row[data-review-target="'+id+'"] .mark-id').elementHandle();
  const b=await held.boundingBox();
  await page.mouse.move(b.x+b.width/2,b.y+b.height/2);
  await page.mouse.down();
  const start=Date.now();
  if(natural)child.stdin.write('I');
  else assert.ok(await mockCommand('disarm'));
  await page.waitForTimeout(natural?950:420);
  await page.evaluate(()=>document.querySelector('mcv-shell').load());
  const beforeUp=await held.evaluate(el=>{
    const s=document.querySelector('mcv-shell').state,work=document.querySelector('mcv-work').data.state;
    return {mounted:el.isConnected,revision:s.revision,selected:s.selected,
      shellArmed:s.armed,workArmed:work.armed,mode:s.arm_mode,authorized:s.focus_requirements.armed_session};
  });
  await page.mouse.up();
  await held.dispose();
  console.log('held target',JSON.stringify({id,natural,ms:Date.now()-start,from:prior.revision,beforeUp}));
  assert.ok(beforeUp.mounted&&beforeUp.revision>prior.revision&&beforeUp.selected===prior.selected);
  assert.deepEqual([beforeUp.shellArmed,beforeUp.workArmed,beforeUp.mode,beforeUp.authorized],[false,false,null,false]);
  await page.waitForFunction(id=>document.querySelector('mcv-shell').state.selected===id,id);
  await page.waitForTimeout(200);
  page.off('request',record);
  assert.deepEqual(requests,[id]);
  assert.equal((await state()).armed,false);
}
async function checkHeader(){
  const top=page.locator('.kiosk-header');
  assert.ok((await top.boundingBox()).height<=68);
  const stop=async()=>assert.ok(await top.locator('.global-stop').evaluate(el=>{
    const r=el.getBoundingClientRect();
    return !el.disabled&&r.right<=innerWidth&&r.height>=44&&el.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));
  }));
  await stop();
  for(const section of ['step','mode','tools']){
    const menu=top.locator('.'+section+'-menu'),panel=menu.locator('.menu-panel');
    assert.equal(await panel.isVisible(),false);
    await menu.locator('summary').tap();
    await panel.waitFor();
    await stop();
    const notice=top.locator('.safety-pill');
    assert.match(await notice.innerText(),/物理急停未验收.*实机禁用/);
    const warning=await notice.boundingBox(),shown=await panel.boundingBox();
    assert.ok(warning.y>=0&&warning.y+warning.height<=shown.y&&warning.x+warning.width<=page.viewportSize().width);
    if(section==='step')assert.equal(await panel.locator('li:visible').count(),6);
    if(section==='mode')assert.match(await panel.innerText(),/相机/);
    if(section==='tools')assert.equal(await panel.locator('button:visible').count(),3);
    await snap('02-menu-'+section);
    if(section==='step')await page.keyboard.press('Escape');
    else if(section==='mode')await page.touchscreen.tap(8,80);
    else await menu.locator('summary').tap();
    assert.equal(await panel.isVisible(),false);
  }
  await top.locator('.tools-menu summary').tap();
  await tap('日志');
  await page.locator('#drawer .drawer').waitFor();
  await stop();
  await page.locator('#drawer .drawer button').first().tap();
  assert.equal(await top.locator('.kiosk-menu[open]').count(),0);
}
async function checkEditorCorners(width,height){
  await page.setViewportSize({width,height});
  await tap('＋ 添加人工形状');
  const canvas=page.locator('[data-editor-canvas][aria-disabled=false]');
  await canvas.waitFor();
  await page.evaluate(()=>document.fonts.ready);
  await tap('全图');
  const tools=await page.locator('.annotation-toolbar [data-editor-action="tool"]').evaluateAll(nodes=>{
    const clip=nodes[0].parentElement.getBoundingClientRect();
    return nodes.slice(0,4).filter(el=>{
      const b=el.getBoundingClientRect();
      return b.height>=44&&b.top>=clip.top&&b.bottom<=clip.bottom&&
        el.contains(document.elementFromPoint(b.x+b.width/2,b.y+b.height/2));
    }).map(el=>el.textContent);
  });
  assert.deepEqual(tools,['点选圆','矩形','椭圆','多边形']);
  const layout=await canvas.evaluate(el=>{
    const r=el.getBoundingClientRect(),d=el.dataset,s=Number(d.scale);
    const l=r.left+Number(d.offsetX),t=r.top+Number(d.offsetY);
    const right=l+s*Number(d.widthPx),bottom=t+s*Number(d.heightPx);
    const corners=[[right-7,t+10],[right-7,bottom-7],[l+7,bottom-7],[l+7,t+7]].map(([x,y])=>{
      x=Math.round(x); y=Math.round(y);
      const hit=document.elementFromPoint(x,y);
      return {x,y,hit:hit===el?true:hit?.closest('button')?.dataset.editorAction||false};
    });
    const outside=['.annotation-zoom','.annotation-canvas-caption'].every(selector=>{
      const box=document.querySelector(selector).getBoundingClientRect();
      return box.width>0&&box.height>0&&box.left>=0&&box.right<=innerWidth&&box.top>=0&&box.bottom<=innerHeight&&
        (box.right<=r.left||box.left>=r.right||box.bottom<=r.top||box.top>=r.bottom);
    });
    const touch=[...document.querySelectorAll('.annotation-zoom button')].every(btn=>{
      const b=btn.getBoundingClientRect();
      return b.width>=56&&b.height>=56&&btn.contains(document.elementFromPoint(b.left+b.width/2,b.top+b.height/2));
    });
    return {s,l,t,corners,outside,touch,height:r.height};
  });
  console.log('editor',width,JSON.stringify(layout));
  await snap('02-editor-'+width);
  const scale=()=>canvas.evaluate(el=>Number(el.dataset.scale));
  const vertices=()=>canvas.evaluate(el=>JSON.parse(el.dataset.points));
  for(const [i,p] of layout.corners.entries()){
    await page.touchscreen.tap(p.x,p.y);
    const points=await vertices();
    assert.equal(points.length,i+1,'each corner must add one point, including the upper right');
    assert.ok(Math.hypot(layout.l+points[i][0]*layout.s-p.x,layout.t+points[i][1]*layout.s-p.y)<1);
    assert.equal(await scale(),layout.s);
  }
  assert.ok(layout.corners.every(p=>p.hit===true)&&layout.outside&&layout.touch);
  if(width===800)assert.ok(layout.height>=227,'preserve short-screen canvas height');
  const first=layout.corners[0];
  await page.touchscreen.tap(first.x,first.y);
  await page.locator('[data-editor-action="save"]:enabled').waitFor();
  await snap('02-corners-'+width);
  if(width===800){
    // Sample overlay paint calls on a detached canvas. Never sample or
    // recolor pixels in the source camera image.
    const strokes=await page.locator('mcv-annotation').evaluate(editor=>{
      const ctx=document.createElement('canvas').getContext('2d'),colors=new Set();
      const stroke=ctx.stroke.bind(ctx);
      ctx.stroke=()=>{colors.add(ctx.strokeStyle);stroke()};
      editor.paintScene(ctx,editor.editor.view,true);
      return [...colors].sort();
    });
    assert.deepEqual(strokes,['#060607','#f2f3f5']);
  }
  const points=await vertices();
  if(width===1280){
    await page.setViewportSize({width:800,height:480});
    await page.waitForFunction(()=>{
      const c=document.querySelector('[data-editor-canvas]'),d=c.dataset,b=c.getBoundingClientRect();
      const x=Number(d.offsetX),y=Number(d.offsetY),ratio=Number(d.scale);
      return x>=0&&y>=0&&Math.abs(2*x+ratio*Number(d.widthPx)-b.width)<=3&&
        Math.abs(2*y+ratio*Number(d.heightPx)-b.height)<=3;
    });
    assert.deepEqual(await vertices(),points);
    await snap('02-editor-resized-800');
    await page.setViewportSize({width,height});
    await page.waitForFunction(scale=>Math.abs(Number(document.querySelector('[data-editor-canvas]').dataset.scale)-scale)<1e-6,layout.s);
  }
  for(const [action,factor] of [['zoom-out',1/1.3],['zoom-in',1],['zoom-in',1.3],['fit',1]]){
    await page.locator('[data-editor-action="'+action+'"]').tap();
    assert.ok(Math.abs(await scale()-layout.s*factor)<1e-6);
    assert.deepEqual(await vertices(),points);
  }
  if(width===800){
    for(let i=0;i<12;i++)await page.locator('[data-editor-action="zoom-in"]').tap();
    assert.ok(Math.abs(await scale()-layout.s*20)<1e-6);
    assert.equal((await canvas.boundingBox()).height,layout.height,'four-digit zoom must not wrap the toolbar');
    await snap('02-max-zoom-800');
    await tap('全图');
    assert.equal(await scale(),layout.s);
    assert.deepEqual(await vertices(),points);
  }
  await tap('取消');
  if(width===800)await appearance('dialog',['#annotation-discard-title','#modal .dialog button[data-action="annotation.discard"]']);
  await tap('放弃更改');
  await page.locator('.six[data-step="2"]').waitFor();
}
async function checkEdges(adjust=false){
  const measured=await page.evaluate(adjust=>{
    const root=document.querySelector(adjust?'.adjust-main':'.six .panorama-main');
    const image=root.querySelector(adjust?'.adjust-frame':'.panorama-image').getBoundingClientRect();
    const labels=[document.querySelector('#header .safety-pill'),root.querySelector(adjust?'.loop-caption':'.workflow-image-source')];
    const outside=labels.every(el=>{
      const r=el.getBoundingClientRect();
      return r.height>0&&r.top>=0&&r.bottom<=innerHeight&&
        (r.bottom<=image.top||r.top>=image.bottom||r.right<=image.left||r.left>=image.right);
    });
    const s=document.querySelector('mcv-shell').state;
    const points=['T1','T3'].map(id=>{
      const target=s.targets.find(t=>t.id===id);
      const node=adjust?[...root.querySelectorAll('.loop-ring:not(.ghost-ring)')].find(e=>e.textContent===id)
        :root.querySelector('[data-target-id="'+id+'"] .d8-contour');
      const r=node.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2;
      const xPct=adjust?target.x:(id==='T1'?30:36)/s.panorama.width_px*100;
      const yPct=adjust?target.y:(id==='T1'?30:s.panorama.height_px-20)/s.panorama.height_px*100;
      const hit=document.elementFromPoint(x,y);
      return {id,hit:adjust?hit===node:hit?.closest('[data-target-id]')?.dataset.targetId===id,
        error:Math.max(Math.abs(x-image.left-image.width*xPct/100), Math.abs(y-image.top-image.height*yPct/100))};
    });
    return {adjust,outside,points};
  },adjust);
  console.log('edge checks',JSON.stringify(measured));
  assert.ok(measured.outside&&measured.points.every(p=>p.hit&&p.error<1));
}
try{
  const {value:base}=await createInterface({input:child.stdout})[Symbol.asyncIterator]().next();
  assert.match(base,/^http:\/\/127\.0\.0\.1:\d+$/);
  browser=await chromium.launch({headless:true,executablePath:process.env.MCV_QA_BROWSER||undefined});
  page=await browser.newPage({viewport:{width:800,height:480},hasTouch:true,locale:'zh-CN'});
  const errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  const treatmentActions=[];
  page.on('request',r=>{
    if(r.method()==='POST'&&new URL(r.url()).pathname==='/api/treatment')treatmentActions.push(r.postDataJSON().action);
  });
  page.setDefaultTimeout(8000);
  await page.addInitScript(()=>{
    window.motionSamples=[];
    document.addEventListener('animationstart',e=>{
      const el=e.target;
      const kind=el.matches('.mark-row.mark-chosen')?'selection':el.matches('.step-enter .panorama-rail')?'step':
        el.matches('.guide-explanation')?'guide':el.matches('.menu-panel')?'menu':null;
      if(!kind)return;
      const item={kind,name:e.animationName,samples:[]};
      window.motionSamples.push(item);
      const start=performance.now();
      const sample=t=>{
        if(!el.isConnected)return;
        const css=getComputedStyle(el);
        item.samples.push([Math.round(t-start),kind==='selection'?css.backgroundColor:css.opacity]);
        if(t-start<450)requestAnimationFrame(sample);
      };
      requestAnimationFrame(sample);
    });
  });
  await page.goto(base+'/#work');
  await page.locator('.six[data-step="2"] .d8-contour').first().waitFor();
  await snap('02-edges');
  await checkEdges();
  await checkHeader();
  await markLayoutAndMotion();
  await checkHeldTarget('T2',true);
  await checkHeldTarget('T1',false);
  await page.locator('.mark-row[data-review-target="T3"] .mark-id').tap();
  await wait(()=>document.querySelector('mcv-shell').state.selected==='T3');
  for(const size of [[800,480],[1024,600],[1280,800],[1440,900]])await checkEditorCorners(...size);
  await page.setViewportSize({width:800,height:480});
  await page.locator('.panorama-plane [data-target-id="T1"] .d8-contour').tap();
  await wait(()=>document.querySelector('mcv-shell').state.selected==='T1');
  await tap('去对焦 →');
  await page.locator('.six[data-step="3"]').waitFor();
  await tap('持续武装');
  await wait(()=>document.querySelector('mcv-shell').state.arm_scope==='workflow');
  assert.equal(await page.locator('[data-arm-status]').innerText(),'流程已武装');
  await page.waitForTimeout(300);
  await appearance('focus',['.six-chart h2']);
  await snap('03-curve');
  const motion=await page.evaluate(()=>motionSamples.map(({kind,name,samples})=>({
    kind,name,frames:samples.length,values:new Set(samples.map(s=>s[1])).size,first:samples.at(0),last:samples.at(-1)})));
  console.log('motion frames',JSON.stringify(motion));
  for(const kind of ['menu','selection','guide','step'])assert.ok(motion.some(m=>m.kind===kind&&m.values>=2),kind+' must visibly animate');
  await tap('检查微调 →');
  await page.locator('.six[data-step="4"]').waitFor();
  await snap('04-edges');
  await checkEdges();
  await tap('微调当前目标');
  await page.locator('[data-action="slide.open"]').waitFor();
  await snap('04-entry');
  await page.setViewportSize({width:1280,height:800});
  await snap('04-entry-wide');
  assert.ok((await page.locator('.adjust-reference').boundingBox()).height<190);
  await page.setViewportSize({width:800,height:480});
  await appearance('adjustment');
  await checkEdges(true);
  const entrance=await page.locator('[data-action="slide.open"]').evaluate(el=>{
    const r=el.getBoundingClientRect(), parent=el.closest('.adjust-console').getBoundingClientRect();
    return r.top>=parent.top&&r.bottom<=parent.bottom&&el.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));
  });
  await tap('滑动微调 →');
  await page.locator('.slide-axis-y').waitFor();
  const matrix=[];
  for(const [width,height] of [[1440,900],[1280,800],[1024,600],[800,480]]){
    await page.setViewportSize({width,height});
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
    await snap('04-scale-'+width);
    matrix.push(await page.evaluate(()=>{
      const stage=document.querySelector('.slide-stage').getBoundingClientRect();
      const caption=document.querySelector('.slide-stage-label').getBoundingClientRect();
      const body=document.querySelector('.slide-body'),axes=document.querySelector('.slide-stage-corner').getBoundingClientRect();
      const result={width:innerWidth,clearTarget:caption.bottom<=stage.top||caption.top>=stage.bottom,
        fitted:axes.top>=body.getBoundingClientRect().top&&axes.bottom<=innerHeight&&body.scrollHeight<=body.clientHeight+1};
      for(const axis of ['x','y']){
        const root=document.querySelector('.slide-axis-'+axis);
        const title=root.querySelector('.slide-axis-name').getBoundingClientRect();
        const labels=[...root.querySelectorAll('small')].map(el=>el.getBoundingClientRect()).filter(r=>r.width>0);
        const minGap=Math.min(...labels.slice(1).map((r,i)=>axis==='x'?r.left-labels[i].right:r.top-labels[i].bottom));
        const titleGap=Math.min(...labels.map(r=>axis==='x'?title.top-r.bottom:title.left-r.right));
        const lines=[...root.querySelectorAll('.slide-tick i')].filter(el=>el.getBoundingClientRect().width>0);
        result[axis]={ticks:lines.length,labels:labels.length,minGap,titleGap};
      }
      return result;
    }));
  }
  console.log(JSON.stringify({entrance,matrix}));
  assert.ok(entrance,'slide entry must be in the first viewport');
  for(const item of matrix){
    assert.ok(item.clearTarget);
    assert.ok(item.fitted,'both axes must fit without scrolling the diagram');
    for(const d of [item.x,item.y])assert.ok(d.ticks===13&&d.labels>=7&&d.minGap>=3&&d.titleGap>=5,JSON.stringify(item));
  }
  assert.equal((await state()).arm_scope,'workflow');
  assert.equal(await page.locator('[data-arm-status]').innerText(),'流程已武装');
  const marker=page.locator('mcv-slide-align [data-marker="x"]');
  await marker.scrollIntoViewIfNeeded();
  const b=await marker.boundingBox(),cdp=await page.context().newCDPSession(page);
  const finger=(type,dx)=>cdp.send('Input.dispatchTouchEvent',{type,touchPoints:dx===null?[]:[{x:b.x+b.width/2+dx,y:b.y+b.height/2}]});
  await finger('touchStart',0);
  for(let i=1;i<=12;i++){await finger('touchMove',i*1.5);await page.waitForTimeout(18)}
  await finger('touchEnd',null);
  await wait(()=>document.querySelector('mcv-slide-align').hasPreview);
  await tap('确认移动');
  await confirm();
  await wait(()=>!document.querySelector('mcv-slide-align').hasPending);
  await page.locator('.slide-actions').scrollIntoViewIfNeeded();
  await snap('04-slide-applied');
  await appearance('sliders');
  assert.ok(await page.locator('.slide-body').evaluate(el=>el.scrollTop===0&&el.querySelector('.slide-sidebar').scrollTop>0));
  const oldControls='[data-action="target.spray"],[data-action="target.recheck"],.slide-result,.slide-verdict';
  assert.equal(await page.locator('.slide-actions').locator(oldControls).count(),0);
  assert.doesNotMatch(await page.locator('.slide-actions').innerText(),/清洗率|脚本轮次|当前目标仍残留/);
  assert.match(await page.locator('.slide-actions').innerText(),/第 5 步.*模拟复检/);
  const independent=await page.evaluate(async selector=>{
    const {slideHTML}=await import('/slide-align.js');
    const state=document.querySelector('mcv-shell').state;
    const template=document.createElement('template');
    template.innerHTML=slideHTML({...state,workflow:null,adjustment:null});
    return template.content.querySelectorAll(selector).length;
  },oldControls);
  assert.equal(independent,4,'independent treatment tools must remain available');
  await tap('完成 · 返回来源页');
  await tap('下一步：确认修正 →');
  await tap('确认修正');
  await page.locator('.six[data-step="4"]').waitFor();
  await snap('04-committed');
  assert.equal(await page.getByRole('button',{name:'微调当前目标'}).count(),0);
  assert.match(await page.locator('.six .panorama-rail').innerText(),/重做微调.*返回对焦/);
  const s=await state(),record=s.targets.find(t=>t.included).manual_adjustments.at(-1);
  assert.notEqual(record.delta_steps.x,0);
  await tap('去复检 →');
  await page.locator('.six[data-step="5"]').waitFor();
  await snap('05-first');
  await appearance('recheck');
  const view=await page.evaluate(()=>{
    const rail=document.querySelector('.six .panorama-rail').getBoundingClientRect();
    const jog=document.querySelector('.six [data-action="nav"]').getBoundingClientRect();
    return {jogVisible:jog.top>=rail.top&&jog.bottom<=rail.bottom,skipSecondary:!document.querySelector('.six [data-action="workflow.finish"]').classList.contains('primary')};
  });
  console.log(JSON.stringify({deltaX:record.delta_steps.x,activeTreatment:!!s.treatment?.active,...view}));
  assert.equal((await state()).arm_scope,'workflow');
  assert.equal(await page.locator('[data-arm-status]').innerText(),'流程已武装');
  await tap('手动点动');
  const jump=page.locator('[data-xy-directions]');
  await jump.waitFor();
  assert.ok((await jump.boundingBox()).y<430);
  await snap('05-jog-entry');
  await page.locator('[data-gears] button').first().tap();
  const beforeJump=await state();
  assert.ok(await jump.isVisible());
  assert.deepEqual((await state()).position,beforeJump.position);
  assert.equal((await state()).armed,beforeJump.armed);
  const move=page.getByRole('button',{name:'X+',exact:true});
  const bounds=await move.boundingBox();
  assert.ok(bounds.y>=0&&bounds.y+bounds.height<=480);
  await snap('05-jog');
  assert.equal(await move.isEnabled(),true);
  assert.equal(Boolean(s.treatment?.active),false);
  assert.deepEqual(view,{jogVisible:true,skipSecondary:true});
  await move.tap();
  // In sustained-arm mode the direction control submits immediately. The
  // subsequent workflow return still asks for its own motion confirmation.
  await page.waitForFunction(x=>{const s=document.querySelector('mcv-shell').state;return !s.busy&&s.position.x_steps!==x},record.position.x_steps);
  await page.locator('.manual-exit').tap();
  await page.locator('.six[data-step="5"]').waitFor();
  const beforeReturn=await state();
  assert.equal(beforeReturn.arm_scope,'workflow');
  await tap('确认回位并复检');
  await page.locator('#modal mcv-confirm').waitFor();
  const stale=(await state()).confirmation.id;
  child.stdin.write('I');
  await page.waitForFunction(()=>!document.querySelector('mcv-shell').state.armed,null,{timeout:5000});
  const rejectStale=async()=>{
    const result=await page.evaluate(async id=>{
      const s=document.querySelector('mcv-shell').state;
      if(s.mode!=='mock')throw Error('Mock fixture required');
      const res=await fetch('/api/intents',{method:'POST',headers:{'Content-Type':'application/json','X-MCV-Token':s.csrf_token},
        body:JSON.stringify({protocol:'mcv-web-v1',request_id:crypto.randomUUID(),intent:'confirm',args:{id,answer:true}})});
      return [res.ok,(await res.json()).error];
    },stale);
    assert.deepEqual(result,[false,'CONFIRM_EXPIRED']);
  };
  await rejectStale();
  await wait(()=>{const s=document.querySelector('mcv-shell').state;return !s.busy&&s.workflow.visits.length===1});
  assert.deepEqual((await state()).position,beforeReturn.position);
  assert.equal(await page.locator('[data-arm-status]').innerText(),'未武装');
  const failed=(await state()).workflow.visits[0];
  assert.equal(failed.arrived,false);
  assert.match(failed.error,/位置或授权变化，已中止本团走位/);
  const warning=page.locator('.six [role="alert"]').filter({hasText:failed.error});
  assert.ok(await warning.count()>0);
  await snap('05-expired');
  await tap('持续武装');
  await wait(()=>document.querySelector('mcv-shell').state.focus_requirements.armed_session);
  await tap('确认回位并复检');
  await page.locator('#modal mcv-confirm').waitFor();
  const retry=(await state()).confirmation.id;
  assert.notEqual(retry,stale);
  await rejectStale();
  assert.equal((await state()).confirmation.id,retry);
  child.stdin.write('L');
  await wait(()=>document.querySelector('mcv-shell').state.arm_idle_remaining_s===583);
  assert.equal((await state()).arm_scope,'workflow');
  await confirm();
  await wait(()=>{const s=document.querySelector('mcv-shell').state;return !s.busy&&s.workflow.visits.length===2});
  const [old,visit]=(await state()).workflow.visits;
  assert.equal(old.visit_id,failed.visit_id);
  assert.equal(old.error,failed.error);
  assert.notEqual(visit.visit_id,old.visit_id);
  assert.ok(visit.arrived);
  assert.equal(visit.destination.x_steps,record.position.x_steps);
  assert.equal(await warning.count(),0);
  assert.match(await page.locator('[data-previous-visit]').innerText(),/已中止本团走位.*回位回执/);
  const safeguards=await page.evaluate(async()=>{
    const {sixHTML}=await import('/loop.js');
    const s=structuredClone(document.querySelector('mcv-shell').state);
    const [failed,ok]=s.workflow.visits;
    const render=(visits,overrides={})=>{
      const temp=document.createElement('template');
      temp.innerHTML=sixHTML({...s,...overrides,workflow:{...s.workflow,visits}},true,'');
      return [...temp.content.querySelectorAll('[role="alert"]')].map(el=>el.textContent);
    };
    return {later:render([failed,ok,{...failed,visit_id:'later'}]),
      different:render([failed,{...ok,id:'other'}]),
      reference:render([failed,{...ok,destination:{...ok.destination,reference_epoch:'other'}}]),
      stopped:render([failed,ok],{stopped:true}),other:render([failed,ok],{error:'新的存储错误'})};
  });
  for(const key of ['later','different','reference','stopped'])assert.ok(safeguards[key].includes(failed.error),key);
  assert.ok(safeguards.stopped.some(text=>text.includes('已停止')));
  assert.ok(safeguards.other.includes('新的存储错误'));
  await snap('05-arrived');
  const notice=await page.locator('.six-finish-note').boundingBox();
  assert.ok(notice.y>=0&&notice.y+notice.height<=480);
  assert.match(await page.locator('.six-finish-note').innerText(),/自动跳过.*回位.*保留/);
  assert.match(await page.locator('.six-finish-note').innerText(),/保存将结束本轮并解除武装/);
  await tap('登记补喷');
  await wait(()=>document.querySelector('mcv-shell').state.workflow.decisions.length===1);
  await snap('05-suggestion');
  assert.match(await page.locator('.six-finish-note').innerText(),/自动跳过/);
  assert.match(await page.locator('.six .panorama-rail').innerText(),/补喷.*建议.*最终决定/);
  assert.equal(treatmentActions.some(action=>action==='spray'||action==='recheck'),false);
  await tap('保存报告 →');
  await wait(()=>document.querySelector('mcv-shell').state.workflow?.stage==='done');
  await wait(()=>!document.querySelector('mcv-shell').state.busy);
  await snap('06-complete');
  assert.equal((await state()).armed,false);
  assert.equal(await page.locator('[data-arm-status]').innerText(),'未武装');
  assert.equal(await page.locator('[data-run-ended]').innerText(),'本轮已结束 · 武装已解除');
  assert.equal(await page.locator('[data-previous-warning]').innerText(),'此前尝试 · T1 复检未完成');
  assert.equal(await page.locator('.six-history [role="alert"]').filter({hasText:'T1 复检未完成'}).count(),0);
  assert.deepEqual(await page.evaluate(async()=>{
    const {sixHTML}=await import('/loop.js');
    const s=structuredClone(document.querySelector('mcv-shell').state),v=s.workflow.visits.at(-1);
    const current=change=>{
      const snap=structuredClone(s);
      Object.assign(snap.workflow.visits.at(-1),change);
      const tmp=document.createElement('template');
      tmp.innerHTML=sixHTML(snap,true,'');
      return [...tmp.content.querySelectorAll('.six-history [role="alert"]')].some(el=>el.textContent==='T1 复检未完成');
    };
    return [current({sha256:null}),current({record_error:'本轮记录损坏'}),current({id:'T2'}),
      current({destination:{...v.destination,reference_epoch:'changed'}}),current({attempt_id:'changed'})];
  }),[true,true,true,true,true]);
  const map=await page.locator('.six-overview>figure').elementHandle();
  await page.setViewportSize({width:1280,height:800});
  await page.locator('.six .panorama-rail>figure').waitFor();
  await snap('06-complete-wide');
  assert.equal(await page.locator('.six figure').count(),1);
  assert.ok(await map.evaluate(el=>{
    const b=el.querySelector('.panorama-image').getBoundingClientRect();
    return el.isConnected&&el.parentElement.matches('.panorama-rail')&&b.height>240&&b.bottom<innerHeight;
  }));
  await page.setViewportSize({width:800,height:480});
  await page.locator('.six-overview>figure').waitFor();
  assert.ok(await map.evaluate(el=>el.isConnected&&el.parentElement.matches('.six-overview')));
  await map.dispose();
  await appearance('report');
  const archive=page.locator('.workflow-report details[data-remember="archive"]');
  assert.equal(await archive.locator('summary').innerText(),'归档与同步');
  assert.equal(await archive.locator('.workflow-archive').isVisible(),false);
  await archive.locator('summary').tap();
  await archive.locator('.workflow-archive').waitFor();
  await archive.locator('summary').tap();
  const reason=page.locator('.six-history details[data-remember^="reasons-"]').first();
  assert.equal(await reason.locator('p').isVisible(),false);
  await reason.locator('summary').tap();
  assert.match(await reason.locator('p').innerText(),/可比性|无金标准/);
  await reason.locator('summary').tap();
  const summary=await page.locator('.six-summary').innerText();
  assert.match(summary,/1 次人工决定/);
  assert.match(summary,/自动跳过 1 团/);
  await tap('打开 JSON');
  await page.locator('#modal [data-report-json]').waitFor();
  await wait(()=>document.querySelector('#modal [data-report-json]')?.textContent?.trim().startsWith('{'));
  await snap('06-json');
  const raw=JSON.parse(await page.locator('#modal [data-report-json]').textContent());
  assert.ok(raw.warnings.includes('T1 复检未完成'),'the archive must retain the original warning');
  assert.equal(raw.recheck.decisions.length,2);
  assert.equal(raw.recheck.decisions[1].early_finish,true);
  await page.locator('#modal [data-action="overlay.close"]').tap();
  await page.locator('#modal .dialog').waitFor({state:'detached'});
  const [report]=await Promise.all([page.context().waitForEvent('page'),page.getByRole('link',{name:'打开 HTML'}).tap()]);
  await report.locator('#workbench-back-link').waitFor();
  await report.screenshot({path:join(screens,'06-html.png')});
  const result=await report.getByText('需复核',{exact:true}).first().boundingBox();
  assert.ok(result.y>=0&&result.y+result.height<480);
  assert.equal(await report.locator('pre:visible').count(),0);
  assert.match(await report.locator('body').innerText(),/结束时自动跳过/);
  await report.locator('#workbench-back-link').tap();
  await report.waitForURL(url=>url.pathname==='/');
  await report.close();
  assert.deepEqual(errors,[]);
  console.log('touch visit and report passed');
}catch(error){
  if(page)await snap('failure');
  throw error;
}finally{
  await browser?.close();
  child.stdin.end();
  assert.equal((await closed)[0],0);
}
