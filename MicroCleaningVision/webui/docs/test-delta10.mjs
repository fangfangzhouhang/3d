import test from 'node:test';
import assert from 'node:assert/strict';
import {writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {startQA,pause,external,evidenceState,productSources} from './qa-delta10.mjs';

const near=(a,b,tolerance=1e-8)=>assert.ok(Math.abs(a-b)<=tolerance,`${a} != ${b}`);
const stamp=s=>({position:s.position,ledger_sequence:s.ledger_sequence,targets:s.targets.map(t=>({id:t.id,history:t.history}))});

test('Delta 10 real Edge mouse/touch entry, preview, safe movement and persisted recovery',{timeout:300000},async()=>{
 const qa=await startQA('interaction'),{page,context,wait,sync,choose,intent}=qa,checks={};
 const expectRoute=id=>page.waitForFunction(id=>document.querySelector('mcv-shell')?.route===id,id);
 const slide=()=>page.locator('mcv-slide-align');
 const marker=id=>page.locator('#markers [data-target-id="'+id+'"]').filter({visible:true}).first();
 const projected=async id=>(await qa.treatment('state',{id})).data;
 async function leave(){await slide().locator('[data-action="slide.close"]').first().click();await slide().waitFor({state:'detached'});await sync()}
 async function assertTarget(id){await expectRoute('slide-align');await slide().waitFor();const active=await page.evaluate(()=>document.querySelector('mcv-slide-align').state.treatment.target_id);assert.equal(active,id);assert.equal(await slide().locator('.slide-knob,[data-slide-axis]').count(),0)}
 async function targetPoint(id){const r=await marker(id).locator('.d8-contour').boundingBox();assert.ok(r,'target contour '+id);return {x:r.x+r.width/2,y:r.y+r.height/2}}
 async function mouseDouble(id){const p=await targetPoint(id);await page.mouse.dblclick(p.x,p.y,{delay:120});await assertTarget(id)}
 async function touchDouble(id){const p=await targetPoint(id),cdp=await context.newCDPSession(page);try{await cdp.send('Emulation.setTouchEmulationEnabled',{enabled:true,maxTouchPoints:2});for(let index=0;index<2;index++){await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{id:21,x:p.x,y:p.y,radiusX:3,radiusY:3,force:1}]});await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});if(!index)await pause(110)}await assertTarget(id)}finally{await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]}).catch(()=>{});await cdp.send('Emulation.setTouchEmulationEnabled',{enabled:false});await cdp.detach()}}
 async function zero(){await choose('zero');await qa.answer();await wait(s=>s.position.known&&!s.busy);await sync()}
 async function dualPreview(){
  await slide().locator('[data-action="arm"]').click();await wait(s=>s.armed&&!s.busy);await sync();
  const before=await qa.state(),sentBefore=qa.requests.filter(x=>x.action==='move'&&x.args.phase==='submit').length;
  const rects=await slide().evaluate(el=>Object.fromEntries(['x','y'].map(axis=>{const track=el.querySelector('.slide-axis-track[data-axis="'+axis+'"]'),marker=el.querySelector('[data-marker="'+axis+'"]'),r=track.getBoundingClientRect(),m=marker.getBoundingClientRect();return [axis,{x:r.x,y:r.y,width:r.width,height:r.height,mx:m.x+m.width/2,my:m.y+m.height/2}]})));
  assert.ok(Math.abs(rects.x.width-rects.y.height)/Math.max(rects.x.width,rects.y.height)<=.1);
  const cdp=await context.newCDPSession(page),point=(axis,n)=>({id:axis==='x'?11:12,x:rects[axis].mx+(axis==='x'?n*36:0),y:rects[axis].my+(axis==='y'?n*24:0),radiusX:3,radiusY:3,force:1});
  const frames=[];
  try{
   await cdp.send('Emulation.setTouchEmulationEnabled',{enabled:true,maxTouchPoints:2});
   await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[point('x',0),point('y',0)]});await page.waitForFunction(()=>document.querySelector('mcv-slide-align').drags.size===2);
   for(let index=1;index<=6;index++){await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[point('x',index/6),point('y',index/6)]});await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(resolve)));frames.push(await slide().evaluate(el=>({preview:{...el.preview},pointers:[...el.drags].map(([id,d])=>({id,axis:d.axis}))})));}
   await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await page.waitForFunction(()=>document.querySelector('mcv-slide-align').drags.size===0);
  }finally{await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]}).catch(()=>{});await cdp.send('Emulation.setTouchEmulationEnabled',{enabled:false});await cdp.detach()}
  assert.equal(qa.requests.filter(x=>x.action==='move'&&x.args.phase==='submit').length,sentBefore);
  assert.deepEqual((await qa.state()).position,before.position);assert.equal((await qa.state()).confirmation,null);
  assert.ok(frames.every(frame=>frame.pointers.length===2));assert.ok(frames.at(-1).preview.x>frames[0].preview.x);assert.ok(frames.at(-1).preview.y>frames[0].preview.y);
  return {before:stamp(before),rects,frames,ledgerUnchangedOnRelease:true,noSubmissionOnRelease:true};
 }
 async function submit(){
  const before=await qa.state(),start=qa.requests.length;await slide().locator('[data-slide-local="submit"]').click();const waiting=await wait(s=>!!s.confirmation);await sync();assert.deepEqual(waiting.position,before.position,'human confirmation must precede ledger update');
  const confirmation=waiting.confirmation;await qa.answer();await page.waitForFunction(()=>!document.querySelector('mcv-slide-align')?.hasPending);const after=await qa.state();
  const submitted=qa.requests.slice(start).filter(x=>x.action==='move');assert.equal(submitted.filter(x=>x.args.phase==='submit').length,1);assert.equal(submitted.filter(x=>x.args.phase==='confirm').length,1);
  assert.equal(after.armed,false);assert.notDeepEqual(after.position,before.position);return {before:stamp(before),after:stamp(after),confirmation,requests:submitted};
 }
 async function writeResult(status,error=null){const after=await productSources();const result={status,...qa.metadata,checks,requests:qa.requests,intents:qa.intents,captures:qa.captures,pageErrors:qa.pageErrors,sourceIntegrity:{before:qa.metadata.sourceFiles,after,unchanged:JSON.stringify(after)===JSON.stringify(qa.metadata.sourceFiles)},error};await writeFile(join(qa.output,'interaction-delta10.json'),JSON.stringify(result,null,2)+'\n');await writeFile(join(external,'interaction-delta10.json'),JSON.stringify(result,null,2)+'\n');return result}
 try{
  // The no-target exception works before scan, with no fabricated stain fields.
  await qa.navigate('jog');await zero();await choose('slide.open',{id:null});await assertTarget(null);
  assert.equal(await slide().locator('[data-action="target.spray"],[data-action="target.recheck"]').count(),0);
  const platform=(await qa.treatment('state',{id:null})).data;assert.deepEqual(Object.keys(platform).sort(),['id','ledger_sequence','mode','position']);assert.equal(platform.id,null);assert.equal(platform.mode,'platform');checks.platform={state:platform,noSprayOrRecheck:true};
  await qa.capture('platform-initial.png');await leave();await qa.navigate('work');
  await choose('camera.open');await choose('detect');await wait(s=>s.phase==='review'&&!s.busy);await sync();
  await intent('target.review',{id:'T4',included:false});await intent('target.annotate',{geometry:{shape:'circle',cx:1000,cy:600,r:32}});await sync();
  const id=(await qa.state()).targets.at(-1).id;assert.ok(await page.locator('circle[data-shape="circle"]').count());
  await choose('clean');await qa.answer();await wait(s=>s.phase==='recheck_decision'&&!s.busy);await sync();await qa.navigate('work');
  await intent('target.close');await sync();const beforeSingle=stamp(await qa.state()),p=await targetPoint(id);
  await page.mouse.click(p.x,p.y);await pause(750);await sync();assert.equal(await page.evaluate(()=>document.querySelector('mcv-shell').route),'work');assert.equal((await qa.state()).selected,id);assert.deepEqual(stamp(await qa.state()),beforeSingle);checks.singleClick={id,selected:true,noNavigation:true,ledgerAndHistoryUnchanged:true};
  const beforeMouse=stamp(await qa.state());await mouseDouble(id);assert.deepEqual(stamp(await qa.state()),beforeMouse);checks.mouseDouble={id,route:'slide-align',ledgerAndHistoryUnchanged:true};await leave();await expectRoute('work');
  const beforeTouch=stamp(await qa.state());await touchDouble(id);assert.deepEqual(stamp(await qa.state()),beforeTouch);assert.equal(await page.evaluate(()=>visualViewport.scale),1);checks.touchDouble={id,route:'slide-align',ledgerAndHistoryUnchanged:true,browserScale:1};
  checks.dualPreview=await dualPreview();await qa.capture('target-preview.png');checks.move=await submit();await qa.capture('target-moved.png');
  const targetOf=s=>s.targets.find(target=>target.id===id);
  const beforeSpray=await qa.state(),beforeSprayProjection=await projected(id),sprayHistory=targetOf(beforeSpray).history.length,distance=beforeSpray.treatment.distance_mm,factor=distance<=.1+1e-12?.30:distance<=.3+1e-12?.60:.90;
  await slide().locator('[data-action="target.spray"]').click();await wait(s=>targetOf(s).history.length===sprayHistory+1);await sync();
  await page.waitForFunction(()=>document.querySelector('mcv-slide-align')?.querySelector('.slide-result')?.textContent.includes('处理台点喷'));await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(resolve)));
  const sprayed=await qa.state(),newShot=targetOf(sprayed).history.at(-1),visual=await slide().evaluate(el=>({ratio:Number(el.querySelector('.target-crop').dataset.residualRatio),result:el.querySelector('.slide-result').textContent,feedback:el.querySelector('.slide-feedback').textContent}));
  assert.equal(newShot.source,'处理台点喷');near(newShot.area_after,targetOf(beforeSpray).latest.area_after*factor);near(visual.ratio,newShot.area_after/targetOf(sprayed).area_before);assert.ok(visual.result.includes(newShot.area_after.toFixed(2)));assert.ok(visual.result.includes(newShot.rate.toFixed(2)));assert.match(visual.feedback,/点喷成功/);assert.deepEqual(sprayed.position,beforeSpray.position);assert.equal((await projected(id)).ledger_sequence,beforeSprayProjection.ledger_sequence);
  checks.spray={distance,factor,before:targetOf(beforeSpray).latest,after:newShot,visual,historyAdded:1,positionUnchanged:true,ledgerSequenceUnchanged:true};await qa.capture('target-sprayed.png');
  await slide().locator('[data-action="target.recheck"]').click();await wait(s=>targetOf(s).history.length===sprayHistory+2);await sync();await page.waitForFunction(()=>document.querySelector('mcv-slide-align')?.querySelector('.slide-result')?.textContent.includes('单目标复检'));
  const checked=await qa.state();assert.equal(targetOf(checked).history.at(-1).source,'单目标复检');near(targetOf(checked).latest.area_after,newShot.area_after);assert.deepEqual(checked.position,sprayed.position);checks.recheck={source:targetOf(checked).history.at(-1).source,historyAdded:1,residualUnchanged:true,positionUnchanged:true};
  const beforeReject=stamp(await qa.state()),wrongId=(await qa.state()).targets.find(target=>target.id!==id).id;
  assert.equal(await page.evaluate(id=>document.querySelector('mcv-shell').send('target.spray',{id}),wrongId),false);await page.waitForFunction(()=>{const t=document.querySelector('mcv-slide-align')?.querySelector('.slide-feedback')?.textContent||'';return !t.includes('成功')&&/目标|处理|编号/.test(t)});assert.deepEqual(stamp(await qa.state()),beforeReject);checks.rejectedSpray={wrongId,reason:await slide().locator('.slide-feedback').innerText(),ledgerAndAllTargetHistoryUnchanged:true};
  const stored=await projected(id);await leave();await expectRoute('work');await pause(750);await mouseDouble(id);assert.deepEqual(await projected(id),stored);checks.leaveReenter={id,fieldsEqual:['position','ledger_sequence','target.history','alignment'],before:stored,after:await projected(id)};
  await page.reload();await page.waitForFunction(()=>!!document.querySelector('mcv-shell')?.state);await sync();assert.deepEqual(await projected(id),stored);checks.refresh={sameState:true};
  checks.restart=await qa.restartBridge();await page.reload();await page.waitForFunction(()=>!!document.querySelector('mcv-shell')?.state);await sync();assert.deepEqual(await projected(id),stored);checks.restart.projectionUnchanged=true;checks.restart.verifiedFields=['position','ledger_sequence','target.history','alignment'];
  // True hardware/OS reboot remains a separate human operation, not inferred.
  checks.wholeMachineReboot='NOT_PERFORMED';
  await qa.capture('target-restored.png');assert.deepEqual(qa.pageErrors,[]);assert.deepEqual(await productSources(),qa.metadata.sourceFiles);
  const result=await writeResult('PASS');assert.equal(result.sourceIntegrity.unchanged,true);console.log('Delta 10 Edge interaction PASS: '+join(external,'interaction-delta10.json'));
 }catch(error){await writeResult('FAIL',{message:error.message,stack:error.stack,state:evidenceState(await qa.state().catch(()=>({})))});throw error}finally{await qa.close()}
});
