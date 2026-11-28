// Real headless Edge input against the local Mock bridge. No injected business state.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile,readdir,copyFile} from 'node:fs/promises';
import {join} from 'node:path';
import {startQA,save,evidenceState,pause,sha,docs} from './qa-delta7.mjs';

const near=(a,b,epsilon=1e-7)=>assert.ok(Math.abs(a-b)<epsilon,`${a} != ${b}`);
const legacyT6Before=150,legacyT6After=[98,0];
const expectedMeans=[74.61661129568105,98.0952380952381];
function verifyScriptRound(round,index,t6Before){
 const ids=index===0?['T1','T2','T3','T5','T6']:['T3','T6'];
 assert.deepEqual(round.included_ids,ids);assert.equal(round.pass_rate,90);
 assert.equal(round.mean_rate_display,[75,98][index]);near(round.mean_rate,expectedMeans[index],1e-12);
 assert.deepEqual(round.below_ids,index===0?['T3','T6']:[]);
 const target=round.per_target.find(t=>t.id==='T6'),ratio=legacyT6After[index]/legacyT6Before;
 near(target.area_before,t6Before,1e-10);near(target.area_after,t6Before*ratio,1e-10);
 near(target.area_after/target.area_before,ratio,1e-14);
 near(target.rate,(1-ratio)*100,1e-12);assert.equal(target.rate_display,[35,100][index]);
 assert.equal(target.passed,index===1);
 return {round:index+1,legacy:{area_before:legacyT6Before,area_after:legacyT6After[index],residual_ratio:ratio,rate:(1-ratio)*100,rate_display:[35,100][index]},
  geometry:{...target,residual_ratio:target.area_after/target.area_before},mean_rate:round.mean_rate,mean_rate_display:round.mean_rate_display};
}
function oracle(geometry){
 if(!geometry)return 0;
 if(geometry.shape==='circle')return Math.PI*geometry.r**2;
 const p=geometry.points;
 if(geometry.shape==='polygon'){
  let sum=0;for(let i=0;i<p.length;i++){const next=p[(i+1)%p.length];sum+=p[i][0]*next[1]-next[0]*p[i][1]}return Math.abs(sum)/2;
 }
 const width=Math.max(...p.map(x=>x[0]))-Math.min(...p.map(x=>x[0]));
 const height=Math.max(...p.map(x=>x[1]))-Math.min(...p.map(x=>x[1]));
 return width*height*(geometry.shape==='ellipse'?Math.PI/4:1);
}

test('Delta 7 real Edge drawing, editing, history, viewport transforms, ledger and archive', {timeout:240000},async()=>{
 const qa=await startQA('annotation-editor'),{page,click,wait,sync,answer}=qa;
 const checks={},integrated=process.env.MCV_EDITOR_ONLY!=='1';
 const component=()=>page.locator('mcv-annotation');
 const geometry=()=>component().evaluate(el=>el.getGeometry());
 const draftGeometry=()=>component().evaluate(el=>el.getDraftGeometry());
 const handles=()=>component().evaluate(el=>el.getHandles());
 const screen=p=>component().evaluate((el,p)=>el.imageToClient(p),p);
 const action=name=>component().locator('[data-editor-action="'+name+'"]').last().click();
 async function tool(name){
  const buttons=component().locator('[data-editor-action="tool"]'),all=await buttons.all();
  for(const b of all)if(JSON.parse(await b.getAttribute('data-args')).tool===name){await b.click();return}
  throw Error('Tool missing: '+name);
 }
 async function point(p){const c=await screen(p);await page.mouse.click(c.x,c.y);await pause(35)}
 async function drag(a,b,{held=false}={}){
  const from=await screen(a),to=await screen(b);await page.mouse.move(from.x,from.y);await page.mouse.down();
  await page.mouse.move(to.x,to.y,{steps:12});await pause(35);if(!held)await page.mouse.up();
 }
 async function open(){
  await click('panorama.mark-toggle');await page.waitForFunction(()=>document.querySelector('mcv-shell').route==='annotation');
  await page.waitForFunction(()=>{const e=document.querySelector('mcv-annotation');return e?.image?.complete&&e.image.naturalWidth&&e.canvas?.dataset.scale});
  await pause(450);
 }
 async function discard(){
  await action('cancel');await page.getByRole('button',{name:'放弃更改',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('mcv-shell').route==='review');await pause(300);
 }
 async function area(geometryValue=undefined){
  const g=geometryValue||await geometry(),s=await qa.state(),p=s.panorama;
  const expectedPx=oracle(g),expectedMm=expectedPx*(p.range_mm.width/p.width_px)*(p.range_mm.height/p.height_px);
  const displayed=await component().locator('[data-editor-area]').evaluate(el=>({mm:Number(el.dataset.areaMm),px:Number(el.dataset.areaPx),text:el.textContent}));
  near(displayed.px,expectedPx);near(displayed.mm,expectedMm);
  return {geometry:g,expectedPx,expectedMm,displayed};
 }
 async function screenshot(file){await qa.capture('mcv-annotation',1920,1080,file)}
 async function backGuard(){
  const before=await page.evaluate(()=>({route:document.querySelector('mcv-shell').route,url:location.href,length:history.length})),g=await geometry();
  for(let i=0;i<3;i++){
   await page.evaluate(()=>{window.delta7ObservedPop=false;addEventListener('popstate',()=>window.delta7ObservedPop=true,{once:true});history.back()});
   await page.waitForFunction(()=>window.delta7ObservedPop);await pause(60);
   assert.deepEqual(await page.evaluate(()=>({route:document.querySelector('mcv-shell').route,url:location.href,length:history.length})),before);
   assert.deepEqual(await geometry(),g);
  }
  (checks.editorHistory||=[]).push({realBackCount:3,popstateObserved:true,...before});
 }
 try{
  await click('camera.open');await click('detect');await wait(s=>s.phase==='review'&&!s.busy);await sync();
  const initial=evidenceState(await qa.state()),initialAnnotations=qa.intents.filter(i=>i.name==='target.annotate').length;
  await open();assert.equal(await geometry(),null);
  const controls=await component().locator('[data-editor-action]').evaluateAll(nodes=>nodes.map(n=>({action:n.dataset.editorAction,label:n.textContent,width:n.getBoundingClientRect().width,height:n.getBoundingClientRect().height})));
  assert.ok(controls.filter(c=>c.action==='tool').length===6);
  for(const c of controls.filter(c=>['tool','undo','redo','close','zoom-in','zoom-out','fit'].includes(c.action)))assert.ok(c.width>=55.9&&c.height>=55.9,JSON.stringify(c));
  const background=await component().evaluate(el=>({src:el.image.src,touchAction:getComputedStyle(el.canvas).touchAction,overscroll:getComputedStyle(el.canvas).overscrollBehavior}));
  assert.equal(background.src,(await qa.state()).panorama.frame);assert.equal(background.touchAction,'none');assert.equal(background.overscroll,'none');
  checks.controls={controls,samePanoramaImage:true,touchAction:'none',overscroll:'none'};
  await screenshot('annotation-empty-1920x1080-delta7.png');await backGuard();
  // A clean cancel leaves immediately and does not consume a target ID.
  await action('cancel');await page.waitForFunction(()=>document.querySelector('mcv-shell').route==='review');
  assert.equal(await page.getByRole('button',{name:'放弃更改',exact:true}).count(),0);
  assert.deepEqual((await qa.state()).targets,initial.targets);checks.emptyCancel=true;

  await open();await tool('circle');await drag([500,350],[580,350]);let g=await geometry();
  assert.equal(g.shape,'circle');near(g.r,80,.1);const circleArea=await area(g);
  let h=(await handles()).find(h=>h.kind==='center');await drag([h.x,h.y],[h.x+25,h.y+20]);
  let next=await geometry();near(next.r,g.r);near(next.cx-g.cx,25,.1);near(next.cy-g.cy,20,.1);
  h=(await handles()).find(h=>h.kind==='radius');await drag([h.x,h.y],[h.x+20,h.y]);
  assert.ok((await geometry()).r>g.r+19);checks.circle={initial:circleArea,changed:await area()};await discard();
  assert.deepEqual((await qa.state()).targets,initial.targets);

  for(const shape of ['rect','ellipse']){
   await open();await tool(shape);await drag([210,190],[510,370]);g=await geometry();assert.equal(g.shape,shape);
   const before=await area(g),corners=(await handles()).filter(h=>h.kind==='corner');assert.equal(corners.length,4);
   h=corners[0];await drag([h.x,h.y],[h.x-35,h.y-25]);const after=await area();
   assert.ok(after.expectedPx>before.expectedPx);checks[shape]={before,after};await discard();
  }

  await open();await tool('freehand');const freehand=[];
  for(let i=0;i<=180;i++){const t=2*Math.PI*i/180;freehand.push([580+190*Math.cos(t),370+125*Math.sin(t)])}
  let p=await screen(freehand[0]);await page.mouse.move(p.x,p.y);await page.mouse.down();
  for(const q of freehand.slice(1)){p=await screen(q);await page.mouse.move(p.x,p.y)}
  assert.equal(await component().locator('[data-editor-lens]').isVisible(),true);await page.mouse.up();
  g=await geometry();assert.equal(g.shape,'polygon');assert.ok(g.points.length>=3&&g.points.length<=48);
  assert.equal(await component().locator('[data-editor-lens]').isVisible(),false);checks.freehand={vertices:g.points.length,...await area(g)};await discard();

  // Escape can arrive before pointerup. The in-progress stroke is still an
  // unsaved contour and must survive "continue editing" after confirmation.
  await open();await tool('freehand');
  const activeStroke=[[350,250],[500,250],[500,400],[350,400]];
  p=await screen(activeStroke[0]);await page.mouse.move(p.x,p.y);await page.mouse.down();
  for(const q of activeStroke.slice(1)){p=await screen(q);await page.mouse.move(p.x,p.y,{steps:6})}
  assert.ok((await draftGeometry()).points.length>=3);
  assert.equal(await component().locator('[data-editor-lens]').isVisible(),true);
  await page.keyboard.press('Escape');await page.getByRole('button',{name:'继续编辑',exact:true}).waitFor();
  const preservedStroke=await geometry();assert.equal(preservedStroke.shape,'polygon');assert.ok(oracle(preservedStroke)>0);
  await page.mouse.up();await page.getByRole('button',{name:'继续编辑',exact:true}).click();await pause(300);
  assert.deepEqual(await geometry(),preservedStroke,'continuing editing preserves the active stroke stabilized at Escape');
  checks.activeStrokeCancel={confirmationShownBeforePointerUp:true,preserved:await area(preservedStroke)};
  await discard();assert.deepEqual((await qa.state()).targets,initial.targets);

  await open();await tool('polygon');
  for(const q of [[300,200],[380,260],[300,260],[420,200]])await point(q);
  await action('close');assert.equal(await geometry(),null,'nonzero-area self-intersection must not be saved');
  assert.equal(await component().locator('[data-editor-action="save"]').isDisabled(),true);
  assert.ok((await component().locator('[data-editor-status]').textContent()).includes('交叉'));
  const crossing=await draftGeometry();near(oracle(crossing),1200,.1);
  h=(await handles()).find(h=>h.kind==='vertex'&&h.index===1);await drag([h.x,h.y],[270,230]);
  assert.ok(await geometry(),'moving the crossing vertex repairs the same draft');
  assert.equal(await component().locator('[data-editor-action="save"]').isDisabled(),false);
  checks.selfIntersection={invalidDraft:crossing,repair:await area(),rejectedBeforeSave:true};await discard();

  await open();await tool('polygon');
  const polygon=[[210,180],[540,180],[540,430],[210,430]];
  for(const q of polygon.slice(0,3))await point(q);
  p=await screen(polygon[3]);await page.mouse.move(p.x,p.y);await page.mouse.down();
  assert.equal(await component().locator('[data-editor-lens]').isVisible(),true);
  assert.equal((await draftGeometry()).points.length,4);
  await area(await draftGeometry());await screenshot('annotation-polygon-drawing-1920x1080-delta7.png');await page.mouse.up();
  await point(polygon[0]);g=await geometry();assert.equal(g.shape,'polygon');assert.equal(g.points.length,4);
  checks.polygonClosed=await area(g);near(oracle(g),330*250,1);
  h=(await handles()).find(h=>h.kind==='vertex'&&h.index===1);const preDrag=await geometry();
  await drag([h.x,h.y],[h.x+45,h.y+25],{held:true});
  assert.equal(await component().locator('[data-editor-lens]').isVisible(),true);
  const changed=await area();assert.notEqual(changed.expectedPx,oracle(preDrag));
  await page.mouse.up();assert.equal(await component().locator('[data-editor-lens]').isVisible(),false);
  checks.vertexDrag={before:preDrag,after:changed};await screenshot('annotation-edit-1920x1080-delta7.png');
  await action('undo');assert.deepEqual(await geometry(),preDrag);await action('redo');assert.deepEqual(await geometry(),changed.geometry);
  checks.undoRedoVertex=true;

  h=(await handles()).find(h=>h.kind==='midpoint');await point([h.x,h.y]);assert.equal((await geometry()).points.length,5);
  const inserted=await geometry();h=(await handles()).find(h=>h.kind==='vertex'&&h.index===1);p=await screen([h.x,h.y]);
  await page.mouse.move(p.x,p.y);await page.mouse.down();await pause(700);await page.mouse.up();
  assert.equal((await geometry()).points.length,4);await action('undo');assert.deepEqual(await geometry(),inserted);await action('redo');
  checks.midpointAndLongPress={insertedCount:5,afterDeleteCount:4,heldMilliseconds:700,undoRestored:true};
  // A moved pointer must not turn into a delayed delete while held.
  h=(await handles()).find(h=>h.kind==='vertex');g=await geometry();
  await drag([h.x,h.y],[h.x-18,h.y+16],{held:true});await pause(700);await page.mouse.up();
  assert.equal((await geometry()).points.length,g.points.length);checks.movementCancelsLongPress=true;
  for(let deletion=0;deletion<2;deletion++){
   h=(await handles()).find(h=>h.kind==='vertex');p=await screen([h.x,h.y]);await page.mouse.move(p.x,p.y);await page.mouse.down();await pause(700);await page.mouse.up();
   assert.equal((await geometry()).points.length,3);
  }
  checks.minimumPolygonVertices=3;
  g=await geometry();const center=[g.points.reduce((s,p)=>s+p[0],0)/3,g.points.reduce((s,p)=>s+p[1],0)/3];
  await drag(center,[center[0]+24,center[1]+18]);next=await geometry();
  next.points.forEach((p,i)=>{near(p[0]-g.points[i][0],24,.1);near(p[1]-g.points[i][1],18,.1)});near(oracle(next),oracle(g));checks.wholeShapeTranslation=true;
  await backGuard();g=await geometry();
  const viewBefore=await component().locator('canvas[data-editor-canvas]').evaluate(c=>({...c.dataset}));
  await action('zoom-in');await action('zoom-out');assert.deepEqual(await geometry(),g);
  p=await screen(center);await page.mouse.move(p.x,p.y);await page.mouse.wheel(0,-400);await pause(100);
  const scaleAfterWheel=await component().locator('[data-editor-canvas]').getAttribute('data-scale');assert.ok(Number(scaleAfterWheel)>Number(viewBefore.scale));
  const cdp=await page.context().newCDPSession(page);await cdp.send('Emulation.setTouchEmulationEnabled',{enabled:true});
  const canvas=await component().locator('[data-editor-canvas]').boundingBox(),cx=canvas.x+canvas.width*.55,cy=canvas.y+canvas.height*.55;
  await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{id:0,x:cx-60,y:cy},{id:1,x:cx+60,y:cy}]});
  for(let i=1;i<=8;i++){await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{id:0,x:cx-60-i*5,y:cy+10},{id:1,x:cx+60+i*5,y:cy+10}]});await pause(15)}
  await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
  const scaleAfterPinch=Number(await component().locator('[data-editor-canvas]').getAttribute('data-scale'));
  assert.ok(scaleAfterPinch>Number(scaleAfterWheel));assert.deepEqual(await geometry(),g);await cdp.detach();
  await action('fit');assert.deepEqual(await geometry(),g);
  checks.zoom={before:Number(viewBefore.scale),afterWheel:Number(scaleAfterWheel),afterPinch:scaleAfterPinch,geometryUnchanged:true,input:'mouse wheel and CDP two-point touch'};
  const finalArea=await area();checks.finalDraft=finalArea;
  assert.equal(qa.intents.filter(i=>i.name==='target.annotate').length,initialAnnotations,'drawing/cancel/undo/zoom never writes target data');
  assert.deepEqual(qa.pageErrors,[]);
  // Optional local debugging stops here honestly. The delivery run must omit this flag.
  if(!integrated){checks.integration='NOT_RUN: MCV_EDITOR_ONLY=1';await discard();return}

  await action('save');await page.waitForFunction(()=>document.querySelector('mcv-shell').route==='review');
  let s=await wait(s=>s.targets.length===6&&!s.busy);await sync();
  let target=s.targets.find(t=>t.id==='T6');assert.equal(target.source,'manual');assert.equal(target.shape,'polygon');
  assert.deepEqual(target.points,finalArea.geometry.points);near(target.area_before,finalArea.expectedMm);
  for(const field of ['cx','cy','r'])assert.equal(Object.hasOwn(target,field),false);
  assert.equal(s.manual_count,1);assert.equal(s.target_count,6);
  await pause(600);assert.ok((await page.locator('.review-count').textContent()).includes('6 / 6'));
  const ledgerAreas=await page.locator('[data-manual-entry="T6"] [data-target-area]').evaluateAll(nodes=>nodes.map(n=>({raw:Number(n.dataset.targetArea),text:n.textContent})));
  assert.equal(ledgerAreas.length,2,'ledger and selected target detail both show geometry area');
  ledgerAreas.forEach(a=>{near(a.raw,finalArea.expectedMm,1e-10);assert.equal(a.text,finalArea.expectedMm.toFixed(3)+' mm²')});checks.savedLedgerAreas=ledgerAreas;
  await qa.capture('.panorama-review-view',1920,1080,'annotation-completed-review-1920x1080-delta7.png');
  checks.savedTarget=target;
  // The original ID and ledger slot survive editing. Cancel still preserves its stored geometry.
  await click('annotation.edit');await page.waitForFunction(()=>document.querySelector('mcv-shell').route==='annotation');await pause(450);
  assert.deepEqual(await geometry(),finalArea.geometry);h=(await handles()).find(h=>h.kind==='vertex');
  await drag([h.x,h.y],[h.x+25,h.y+20]);await discard();assert.deepEqual((await qa.state()).targets,s.targets);
  await click('annotation.edit');await page.waitForFunction(()=>document.querySelector('mcv-shell').route==='annotation');await pause(450);
  h=(await handles()).find(h=>h.kind==='vertex');await drag([h.x,h.y],[h.x+32,h.y+10]);const edited=await area();
  await action('save');await page.waitForFunction(()=>document.querySelector('mcv-shell').route==='review');
  s=await qa.state();target=s.targets.find(t=>t.id==='T6');assert.equal(s.targets.length,6);assert.equal(s.targets[5].id,'T6');
  assert.deepEqual(target.points,edited.geometry.points);near(target.area_before,edited.expectedMm);checks.editedTarget=target;
  await pause(500);checks.editedLedgerAreas=await page.locator('[data-manual-entry="T6"] [data-target-area]').evaluateAll(nodes=>nodes.map(n=>({raw:Number(n.dataset.targetArea),text:n.textContent})));
  checks.editedLedgerAreas.forEach(a=>{near(a.raw,edited.expectedMm,1e-10);assert.equal(a.text,edited.expectedMm.toFixed(3)+' mm²')});
  await page.locator('.review-target[data-target-id="T4"]').click();await wait(s=>!s.targets.find(t=>t.id==='T4').included);await sync();
  await click('clean');await answer();s=await wait(s=>s.phase==='recheck_decision'&&!s.busy);await sync();
  for(const value of s.recheck.per_target){near(value.rate,(1-value.area_after/value.area_before)*100);assert.equal(value.passed,value.rate>=90)}
  checks.firstRound=evidenceState(s).recheck;
  checks.t6AreaComparison=[verifyScriptRound(s.recheck,0,edited.expectedMm)];
  await click('recheck.rewash');await answer();s=await wait(s=>s.phase==='recheck_decision'&&s.rounds.length===2&&!s.busy);await sync();checks.secondRound=evidenceState(s).recheck;
  checks.t6AreaComparison.push(verifyScriptRound(s.recheck,1,edited.expectedMm));
  await click('recheck.finish');s=await wait(s=>s.phase==='done'&&!s.busy);await sync();
  assert.deepEqual([s.report.before,s.report.processed,s.report.residual],[5,5,0]);
  const archived=s.report.targets.find(t=>t.id==='T6');assert.deepEqual(archived,s.targets.find(t=>t.id==='T6'));assert.equal(archived.shape,'polygon');
  await page.locator('.report-targets [data-report-area]').waitFor();
  const reportArea=await page.locator('.report-targets [data-report-area]').evaluate(n=>({raw:Number(n.dataset.reportArea),text:n.textContent}));
  near(reportArea.raw,edited.expectedMm,1e-10);assert.equal(reportArea.text,edited.expectedMm.toFixed(3)+' mm²');checks.reportArea=reportArea;
  let archiveName,archiveBytes;
  for(const file of await readdir(qa.output))if(/^report_.*\.json$/.test(file)){const bytes=await readFile(join(qa.output,file));if(JSON.parse(bytes).time===s.report.time){archiveName=file;archiveBytes=bytes;break}}
  assert.ok(archiveName);assert.deepEqual(JSON.parse(archiveBytes),s.report);
  const artifact='annotation-report-delta7.json';await copyFile(join(qa.output,archiveName),join(docs,artifact));
  checks.archive={file:artifact,sha256:sha(archiveBytes),allFieldsMatch:true,target:archived};
  for(const field of ['cx','cy','r'])assert.equal(Object.hasOwn(archived,field),false);
  await save('t6-area-comparison-delta7.json',{evidence:'synthetic_ui_scenario',physical_effect_verified:false,
   policy:'T6 residual ratio is the unchanged script AFTER / script BEFORE; only manual geometry supplies the new before area',
   unit:'mm2 for new geometry; legacy script areas retain their historical synthetic scale',rounds:checks.t6AreaComparison,
   savedAreaBefore:checks.savedTarget.area_before,editedAreaBefore:edited.expectedMm,ledger:checks.editedLedgerAreas,report:reportArea,archive:artifact});
  assert.equal(qa.intents.filter(i=>i.name==='target.annotate').length,2);assert.deepEqual(qa.pageErrors,[]);
 }finally{
  await save('editor-lifecycle-delta7.json',{...qa.metadata,result:checks.archive?'PASS':integrated?'INCOMPLETE':'EDITOR_ONLY',integration:checks.archive?'PASS':'NOT_RUN',checks,captures:qa.captures,intents:qa.intents,pageErrors:qa.pageErrors});
  await qa.close();
 }
});
