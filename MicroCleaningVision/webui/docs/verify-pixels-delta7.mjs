// Paired, static-screen pixel QA. Baseline UI assets come from the immutable
// 64e0283 Git tree; all API/state traffic uses the same local Mock bridge.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {readFile,writeFile,access,stat} from 'node:fs/promises';
import {join} from 'node:path';
import {startQA,pause,sha,docs,project,evidenceState} from './qa-delta7.mjs';

const BASE='64e0283',BASE_FULL='64e028395e8047c1822466b90899e7f7ae42862f';
const ASSETS=['index.html','tokens.css','styles.css','app.js','components.js','pages.js','adjust.js','loop.js','motion.js'];
const attempt=(process.env.MCV_PIXEL_ATTEMPT||'').trim();
const at=path=>join(project,path);
const assetBodies=new Map();
const assetHashes={};
for(const file of ASSETS){
 const body=execFileSync('git',['show',`${BASE}:MicroCleaningVision/webui/${file}`],{cwd:project});
 assetBodies.set('/'+file,body);assetHashes[file]=sha(body);
}
const mime=path=>path.endsWith('.html')?'text/html; charset=utf-8':path.endsWith('.css')?'text/css; charset=utf-8':'text/javascript; charset=utf-8';
const currentEntryPath=join(project,'webui/index.html');
const entryBefore={sha256:sha(await readFile(currentEntryPath)),readAtUtc:new Date().toISOString(),mtimeMs:(await stat(currentEntryPath)).mtimeMs};
const qa=await startQA('pixels');
const {page,base}=qa;
let assetMode='baseline';
const pairs=[],routeResponses=[],renderingControls=[];
let pageClock='2026-11-11T04:00:00.000Z';

function safeName(value){return value.replace(/[^a-z0-9-]/gi,'-').toLowerCase()}
const rgbStatsCode=[
 'import json,sys',
 'from PIL import Image,ImageChops',
 'a,b=[Image.open(p).convert("RGB") for p in sys.argv[1:]]',
 'd=ImageChops.difference(a,b)',
 'pixels=d.get_flattened_data()',
 'print(json.dumps({"changedPixels":sum(p!=(0,0,0) for p in pixels),"maximumChannelDelta":max((max(p) for p in pixels),default=0),"boundingBox":d.getbbox()}))',
].join('\n');
function rgbStats(before,after){
 return JSON.parse(execFileSync(qa.python,['-B','-c',rgbStatsCode,join(docs,before),join(docs,after)],{encoding:'utf8',env:{...process.env,PYTHONUTF8:'1'}}));
}
async function waitReady(route){
 await page.waitForFunction(id=>document.querySelector('mcv-shell')?.route===id,route);
 await page.waitForFunction(()=>document.querySelector('mcv-shell')?.state?.phase!==undefined);
 await page.evaluate(async()=>{
  window.scrollTo(0,0);
  await document.fonts.ready;
  await Promise.all([...document.images].map(img=>img.complete?Promise.resolve():img.decode().catch(()=>{})));
 });
 // Delta 6 view transitions are allowed to settle; the QA clock is fixed and
 // only visual motion is disabled. Real timers, SSE and Mock requests keep running.
 await pause(1000);
 await page.waitForFunction(()=>document.getAnimations().every(animation=>animation.playState!=='running'));
 await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
}
async function stableState(){return evidenceState(await qa.state())}
async function domSnapshot(){
 return page.evaluate(()=>{
  const round=n=>Math.round(n*1000)/1000;
  const text=el=>(el.textContent||'').replace(/\s+/g,' ').trim();
  const props=['color','backgroundColor','fontFamily','fontSize','fontWeight','lineHeight','letterSpacing',
   'borderTopColor','borderTopWidth','borderTopStyle','borderRadius','opacity','display','visibility'];
  const nodes=[document.body,...document.body.querySelectorAll('*')];
  return nodes.map(el=>{
   const parent=el.parentElement, sibling=parent?[...parent.children].indexOf(el):0;
   const path=el===document.body?'body':(el.parentElement===document.body?'body/'+el.tagName.toLowerCase()+`[${sibling}]`:
    null);
   const r=el.getBoundingClientRect(),style=getComputedStyle(el);
   return {tag:el.tagName.toLowerCase(),class:typeof el.className==='string'?el.className:'',
    role:el.getAttribute('role'),ariaLabel:el.getAttribute('aria-label'),disabled:!!el.disabled,
    text:text(el),rect:[r.x,r.y,r.width,r.height].map(round),
    style:Object.fromEntries(props.map(key=>[key,style[key]])),
    parent:el.parentElement?el.parentElement.tagName.toLowerCase():'',index:sibling,path};
  });
 });
}
function layoutDiff(a,b){
 const count=Math.max(a.length,b.length),differences=[];
 for(let i=0;i<count;i++){
  if(JSON.stringify(a[i])!==JSON.stringify(b[i]))differences.push({index:i,baseline:a[i]??null,current:b[i]??null});
 }
 return differences;
}
async function manualReviewRegions(){
 return page.evaluate(()=>{
  const record=(selector,all=false)=>{
   const nodes=all?[...document.querySelectorAll(selector)]:[document.querySelector(selector)].filter(Boolean);
   return nodes.map(node=>{const r=node.getBoundingClientRect(),style=getComputedStyle(node);return {selector,text:node.textContent.trim(),rect:[r.x,r.y,r.width,r.height],bottomRadius:parseFloat(style.borderBottomLeftRadius)||0}});
  };
  return {list:record('.review-target-list'),detail:record('.review-target-detail'),
   entries:record('[data-manual-entry="T6"]',true),
   editButtons:record('[data-manual-entry="T6"] [data-action="annotation.edit"]',true),
   areas:record('[data-manual-entry="T6"] [data-target-area]',true)};
 });
}
function approvedManualChanges(before,after){
 const regions=[];
 for(const entry of after.entries)regions.push({kind:'new-manual-entry',reason:'Approved manual-target edit-shape button and geometry area row',...entry});
 const oldDetail=before.detail[0],newDetail=after.detail[0];
 if(oldDetail&&newDetail&&!assertRectsEqual(oldDetail.rect,newDetail.rect)){
  const [a,b]=[oldDetail.rect,newDetail.rect],x=Math.min(a[0],b[0]),y=Math.min(a[1],b[1]);
  regions.push({kind:'manual-detail-reflow',reason:'The approved detail entry increases this card height and moves its existing content; both exact card bounds are retained',
   selector:'.review-target-detail',beforeRect:a,afterRect:b,rect:[x,y,Math.max(a[0]+a[2],b[0]+b[2])-x,Math.max(a[1]+a[3],b[1]+b[3])-y]});
 }
 // The detail entry consumes height from the flexing ledger card. Record only
 // its old/new rounded bottom borders, not the whole sidebar or panorama.
 if(before.list[0]&&after.list[0]&&!assertRectsEqual(before.list[0].rect,after.list[0].rect)){
  for(const [mode,card] of [['baseline',before.list[0]],['current',after.list[0]]]){
   const [x,y,w,h]=card.rect,band=Math.max(1,Math.min(h,card.bottomRadius));
   regions.push({kind:'manual-ledger-border-reflow',reason:'Ledger card rounded bottom border moves as the approved detail entry consumes flex height',mode,
    selector:'.review-target-list',cardRect:card.rect,rect:[x,y+h-band,w,band]});
  }
  const [x,y,w,h]=after.list[0].rect,gap=after.detail[0].rect[1]-y-h;
  if(gap>0)regions.push({kind:'manual-card-gap-reflow',reason:'Existing inter-card gap moves with the approved detail-entry layout reflow',rect:[x,y+h,w,gap]});
 }
 return regions;
}
const assertRectsEqual=(a,b)=>a.every((value,index)=>value===b[index]);
async function navigate(mode,route){
 assetMode=mode;
 const flag=mode==='baseline'?'true':'false';
 await page.goto(`${base}/?baselineMode=${flag}#${route}`);
 await waitReady(route);
}
async function baselineRenderingControl(label,route,state,mainPixelProbe){
 const files={},hashes={},snapshots=[];
 for(const side of ['a','b']){
  await navigate('baseline',route);
  assert.deepEqual(await stableState(),state,`${label}: control navigation changed Mock state`);
  const prefix=attempt?`pixel-${safeName(attempt)}-control-${safeName(label)}`:`pixel-control-${safeName(label)}`;
  const file=`${prefix}-${side}-delta7.png`;
  try{await access(join(docs,file));throw Error(`Refusing to overwrite control evidence ${file}`)}catch(error){if(error.code!=='ENOENT')throw error}
  snapshots.push(await domSnapshot());await page.screenshot({path:join(docs,file),animations:'disabled'});
  files[side]=file;hashes[side]=sha(await readFile(join(docs,file)));
 }
 const probe=rgbStats(files.a,files.b),differences=layoutDiff(snapshots[0],snapshots[1]);
 renderingControls.push({label,route,kind:'independent fresh 64e0283 assets versus fresh 64e0283 assets',
  stateEqual:true,stateSha256:sha(Buffer.from(JSON.stringify(state))),files,screenshotSha256:hashes,
  mainPairProbe:mainPixelProbe,...probe,layoutEqual:differences.length===0,layoutDifferences:differences.slice(0,10)});
 console.log(`control ${label}: ${probe.changedPixels} changed pixels, max channel delta ${probe.maximumChannelDelta}`);
}
async function capturePair(label,route,expectedState,{approvedManual=false}={}){
 const start=await stableState();
 if(expectedState)assert.deepEqual(start,expectedState,`${label}: state changed before baseline capture`);
 await navigate('baseline',route);
 const baseState=await stableState();assert.deepEqual(baseState,start,`${label}: baseline navigation changed Mock state`);
 const baseDom=await domSnapshot();
 const baselineRegions=approvedManual?await manualReviewRegions():null;
 const name=safeName(label),prefix=attempt?`pixel-${safeName(attempt)}-${name}`:`pixel-${name}`;
 const before=`${prefix}-baseline-delta7.png`,after=`${prefix}-delta7.png`;
 for(const file of [before,after]){
  try{await access(join(docs,file));throw Error(`Refusing to overwrite existing evidence ${file}`)}catch(error){if(error.code!=='ENOENT')throw error}
 }
 await page.screenshot({path:join(docs,before),animations:'disabled'});
 const baseBytes=await readFile(join(docs,before));
 assert.deepEqual([baseBytes.readUInt32BE(16),baseBytes.readUInt32BE(20)],[1920,1080],`${before}: expected 1920x1080`);
 await navigate('current',route);
 const currentState=await stableState();assert.deepEqual(currentState,start,`${label}: current navigation changed Mock state`);
 const currentDom=await domSnapshot(),differences=layoutDiff(baseDom,currentDom);
 const currentRegions=approvedManual?await manualReviewRegions():null;
 if(approvedManual){assert.equal(baselineRegions.entries.length,0);assert.equal(currentRegions.entries.length,2);assert.equal(currentRegions.editButtons.length,2);assert.equal(currentRegions.areas.length,2)}
 await page.screenshot({path:join(docs,after),animations:'disabled'});
 const currentBytes=await readFile(join(docs,after));
 assert.deepEqual([currentBytes.readUInt32BE(16),currentBytes.readUInt32BE(20)],[1920,1080],`${after}: expected 1920x1080`);
 const rawPixelProbe=rgbStats(before,after);
 const record={label,route,baselineMode:true,currentMode:false,stateEqual:true,stateSha256:sha(Buffer.from(JSON.stringify(start))),rawPixelProbe,
  layoutEqual:differences.length===0,baselineLayoutSha256:sha(Buffer.from(JSON.stringify(baseDom))),
  currentLayoutSha256:sha(Buffer.from(JSON.stringify(currentDom))),baselineElementCount:baseDom.length,currentElementCount:currentDom.length,
  differingElementCount:differences.length,layoutDifferences:differences.slice(0,30),
  changePolicy:approvedManual?'approved manual-target edit entry and geometry area':'unchanged screen',
  manualReviewRegions:approvedManual?{baseline:baselineRegions,current:currentRegions}:null,
  approvedChangeRegions:approvedManual?approvedManualChanges(baselineRegions,currentRegions):[],
  files:{before,after},screenshotSha256:{before:sha(baseBytes),after:sha(currentBytes)}};
 pairs.push(record);
 console.log(`captured ${label}: ${record.layoutEqual?'DOM/layout equal':differences.length+' differing DOM entries'}`);
 if(!approvedManual&&rawPixelProbe.changedPixels>0)await baselineRenderingControl(label,route,start,rawPixelProbe);
 return start;
}
async function shellNavigate(route){
 await page.locator('mcv-shell').evaluate((shell,id)=>shell.navigate(id),route);
 await page.waitForFunction(id=>document.querySelector('mcv-shell')?.route===id,route);
}
async function click(action){await qa.sync();await qa.click(action)}
async function fixedAnimations(){
 await page.addInitScript(()=>{
  const install=()=>{
   if(!document.head||document.getElementById('delta7-pixel-qa-static'))return;
   const style=document.createElement('style');style.id='delta7-pixel-qa-static';
   style.textContent='*,*::before,*::after{animation:none!important;transition:none!important;scroll-behavior:auto!important;caret-color:transparent!important}';
   document.head.append(style);
  };
  new MutationObserver(install).observe(document,{subtree:true,childList:true});install();
 });
 await page.clock.install();await page.clock.setFixedTime(new Date(pageClock));
}

try{
 assert.equal(qa.metadata.executable,'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe');
 await fixedAnimations();
 await page.route('**/*',async route=>{
  const url=new URL(route.request().url()),path=url.pathname==='/'?'/index.html':url.pathname;
  const body=assetMode==='baseline'?assetBodies.get(path):null;
  if(body){routeResponses.push({mode:assetMode,path,sha256:assetHashes[path.slice(1)]});
   await route.fulfill({status:200,body,contentType:mime(path),headers:{'cache-control':'no-store'}});return}
  await route.continue();
 });

 const initial=await stableState();assert.equal(initial.phase,'idle');
 await capturePair('home','home',initial);
 await capturePair('work-empty','work',initial);
 await capturePair('report-empty','report',initial);
 // Capture the maintenance-only jog page before the workflow leaves idle;
 // loopRoute intentionally returns completed scans to review on a fresh page.
 await qa.intent('zero');await qa.wait(s=>!!s.confirmation);await qa.answer(true);
 await qa.wait(s=>s.position?.known===true&&!s.confirmation&&!s.busy);await qa.sync();
 const positionKnown=await stableState();
 await shellNavigate('jog');await capturePair('jog','jog',positionKnown);
 await shellNavigate('work');await click('camera.open');await qa.wait(s=>s.phase==='live');
 await click('detect');await qa.wait(s=>s.phase==='review'&&!s.busy);await qa.sync();
 let reviewState=await stableState();
 assert.deepEqual(reviewState.targets.map(t=>t.id),['T1','T2','T3','T4','T5']);
 assert.ok(reviewState.targets.every(t=>t.source!=='manual'));
 await capturePair('review-t1-t5','review',reviewState);

 // The same Mock position ledger then feeds the existing adjustment workflow.
 await shellNavigate('work');await click('adjust.enter');await qa.wait(s=>!!s.adjustment?.active);await qa.sync();
 await click('arm');await qa.wait(s=>s.armed&&!s.busy);await qa.sync();
 const direction=page.locator('#adjust-pad [data-action="jog"]').filter({has:page.locator('strong',{hasText:'X＋'})});
 await direction.waitFor();await direction.hover();await page.mouse.down();await pause(120);await page.mouse.up();
 await qa.wait(s=>!!s.confirmation);await qa.answer(true);await qa.settle();await qa.sync();
 let adjustState=await stableState();
 assert.equal(adjustState.adjustment.delta_steps.x,160);assert.equal(adjustState.adjustment.delta_steps.y,0);
 await capturePair('adjust-align-nonzero','work',adjustState);
 await click('adjust.next');await qa.wait(s=>s.adjustment?.step==='confirm');await qa.sync();
 const confirmState=await stableState();await capturePair('adjust-confirm','work',confirmState);
 await click('adjust.commit');await qa.wait(s=>!s.adjustment&&!s.busy);await qa.sync();
 await shellNavigate('review');await click('clean');await qa.wait(s=>!!s.confirmation);await qa.answer(true);
 await qa.wait(s=>s.phase==='recheck_decision'&&!s.busy);await qa.sync();
 const recheckState=await stableState();await capturePair('recheck','review',recheckState);
 await click('recheck.finish');await qa.wait(s=>s.phase==='done'&&!!s.report&&!s.busy);await qa.sync();
 const reportState=await stableState();await capturePair('report-complete','report',reportState);

 // Keep the nine unchanged-screen checkpoints independent of new geometry.
 // This final legal HTTP scenario creates a real bridge target, never a page
 // state injection, then renders the same target through 64e0283/current UIs.
 await qa.intent('reset');await qa.wait(s=>s.phase==='idle'&&!s.busy);await qa.sync();
 await qa.intent('camera.open');await qa.wait(s=>s.phase==='live');
 await qa.intent('detect');await qa.wait(s=>s.phase==='review'&&!s.busy);await qa.sync();
 await qa.intent('target.annotate',{geometry:{shape:'polygon',points:[[675,460],[720,460],[720,490],[675,490]]}});
 await qa.intent('target.select',{id:'T6'});await qa.sync();
 const manualState=await stableState(),manualTarget=manualState.targets.find(t=>t.id==='T6');
 assert.equal(manualState.selected,'T6');assert.equal(manualTarget.source,'manual');assert.equal(manualTarget.shape,'polygon');
 assert.equal(manualTarget.area_before,.84375);assert.equal(manualState.target_count,6);
 await capturePair('manual-review-t6','review',manualState,{approvedManual:true});

 assert.deepEqual(qa.pageErrors,[]);
 assert.ok(!qa.intents.some(i=>i.name.startsWith('maintenance.')),'QA must not enter maintenance or PIN flow');
 const entryAfter={sha256:sha(await readFile(currentEntryPath)),readAtUtc:new Date().toISOString(),mtimeMs:(await stat(currentEntryPath)).mtimeMs};
 assert.deepEqual([entryAfter.sha256,entryAfter.mtimeMs],[entryBefore.sha256,entryBefore.mtimeMs],'entry source changed during captures');
 assert.equal(qa.metadata.sourceFiles['webui/index.html'],entryBefore.sha256,'QA helper must bind the actual current entry before captures');
 const result={baseCommit:BASE,baseCommitFull:BASE_FULL,attempt:attempt||null,evidence:'synthetic_ui_scenario',physical_effect_verified:false,
  browser:qa.metadata.browser,browserExecutable:qa.executable,headless:true,viewport:[1920,1080],deviceScaleFactor:1,
  samePageAndContext:true,bridgeRevision:'same live Mock bridge process across baseline/current captures',
  baselineAssets:assetHashes,baselineAssetPaths:ASSETS,baselineIndexContainsAnnotationEditor:false,
  staticAnimationsDisabled:true,waitAfterNavigationMs:1000,fixedDate:pageClock,
  captures:pairs,renderingControls,assetResponses:routeResponses,pageErrors:qa.pageErrors,intents:qa.intents,
  strictPixelPolicy:'RGB channel tolerance remains exactly zero; approved manual-entry rectangles are separately accounted for and raw differences are never subtracted from changedPixels',
  sourceFiles:qa.metadata.sourceFiles,entrySourceCheck:{path:'webui/index.html',before:entryBefore,after:entryAfter,
   beforeAfterEqual:true,method:'Actual current entry reads before browser startup and after all captures; helper start manifest agrees'}};
 const evidenceFile=attempt?`pixel-pairs-${safeName(attempt)}-delta7.json`:'pixel-pairs-delta7.json';
 await writeFile(join(docs,evidenceFile),JSON.stringify(result,null,2)+'\n','utf8');
 console.log(JSON.stringify({result:'CAPTURES_COMPLETE',captures:pairs.length,layoutEqual:pairs.every(p=>p.layoutEqual),
  unequalLayouts:pairs.filter(p=>!p.layoutEqual).map(p=>({label:p.label,count:p.differingElementCount})),
  pageErrors:qa.pageErrors,outputs:evidenceFile},null,2));
}finally{await qa.close()}
