// Fixed d832b26/current assets, one Mock bridge and zero RGB channel tolerance.
// This script writes only new Delta 9 evidence outside the repository.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {mkdir,readFile,readdir,writeFile} from 'node:fs/promises';
import {join,resolve} from 'node:path';
import {startQA,pause,sha,project,evidenceState} from './qa-delta7.mjs';

const BASE='d832b26ac79076797d9b5dfbc610ce86906887ed';
const FIXED_DATE='2026-11-13T04:00:00Z';
const external=resolve(project,'../../delta9-evidence');
const runDirectory=join(external,'pixels-delta9-'+new Date().toISOString().replace(/[:.]/g,'-'));
await mkdir(runDirectory,{recursive:true});
const assetPaths=execFileSync('git',['ls-tree','-r','--name-only',BASE,'--','MicroCleaningVision/webui'],{cwd:resolve(project,'..'),encoding:'utf8'})
 .trim().split(/\r?\n/).filter(path=>/^MicroCleaningVision\/webui\/[^/]+\.(?:js|css|html)$/.test(path));
assert.ok(assetPaths.some(path=>path.endsWith('/treatment.js')));
assert.ok(assetPaths.some(path=>path.endsWith('/flow.js')));
assert.ok(assetPaths.some(path=>path.endsWith('/target-shapes.js')));
const bodies=new Map(assetPaths.map(path=>['/'+path.split('/').at(-1),execFileSync('git',['show',BASE+':'+path],{cwd:project})]));
const currentFiles=['demo/web_bridge.py',...(await readdir(join(project,'webui'))).filter(name=>/\.(?:js|css|html)$/.test(name)).map(name=>'webui/'+name)];
async function sourceHashes(){return Object.fromEntries(await Promise.all(currentFiles.map(async path=>[path,sha(await readFile(join(project,path)))])))}
const sourcesBefore=await sourceHashes();
const qa=await startQA('delta9-pixels'),{page,base}=qa,pairs=[];
let baseline=false;
const baselineRequests=new Map(),currentRequests=new Map(),unexpectedBaselineAssets=[];

const probeCode=[
 'import json,sys,math',
 'import numpy as np',
 'from PIL import Image',
 'a,b=[np.asarray(Image.open(p).convert("RGB"),dtype=np.int16) for p in sys.argv[1:3]]',
 'd=np.abs(a-b); changed=np.any(d!=0,axis=2); approved=np.zeros(changed.shape,dtype=bool)',
 'for x,y,w,h in json.loads(sys.argv[3]):',
 ' if w>0 and h>0:',
 '  left=max(0,math.floor(x));top=max(0,math.floor(y));right=min(changed.shape[1],math.ceil(x+w));bottom=min(changed.shape[0],math.ceil(y+h));approved[top:bottom,left:right]=True',
 'outside=changed & ~approved',
 'def box(mask):',
 ' ys,xs=np.nonzero(mask)',
 ' return [int(xs.min()),int(ys.min()),int(xs.max()+1),int(ys.max()+1)] if len(xs) else None',
 'Image.fromarray(np.where(changed[:,:,None],np.minimum(d*8,255),0).astype("uint8")).save(sys.argv[4])',
 'print(json.dumps(dict(changedPixels=int(changed.sum()),maximumChannelDelta=int(d.max()),boundingBox=box(changed),outsideApprovedPixels=int(outside.sum()),outsideMaximumDelta=int(d[outside].max()) if outside.any() else 0,outsideBoundingBox=box(outside),outsideRows=[dict(y=int(y),pixels=int(outside[y].sum())) for y in np.nonzero(outside.any(axis=1))[0]],outsideColumns=[dict(x=int(x),pixels=int(outside[:,x].sum())) for x in np.nonzero(outside.any(axis=0))[0]])))'
].join('\n');

async function state(){return evidenceState(await qa.state())}
async function render(mode,route){
 baseline=mode==='baseline';
 await page.goto(base+'/?d9pixel='+mode+'#home');await qa.sync();
 const id=route==='annotation'?'review':route;
 await page.locator('mcv-shell').evaluate((shell,id)=>shell.navigate(id),id);
 await page.waitForFunction(id=>document.querySelector('mcv-shell').route===id,id);
 if(route==='annotation'){
  await page.locator('mcv-shell').evaluate(shell=>shell.openAnnotation());
  await page.locator('mcv-annotation canvas[data-editor-canvas]').waitFor();
 }
 await page.evaluate(async()=>{await document.fonts.ready;await Promise.all([...document.images].map(image=>image.decode().catch(()=>{})))});
 await pause(1100);
 await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
 assert.deepEqual(await page.evaluate(()=>[innerWidth,innerHeight,devicePixelRatio]),[1920,1080,1]);
}
async function regions(label){
 if(label!=='treatment')return [];
 return page.locator('mcv-treatment button[data-action="slide.open"]').evaluateAll(nodes=>nodes.map(node=>{
  const rect=node.getBoundingClientRect();
  return {selector:'mcv-treatment button[data-action="slide.open"]',reason:'Delta 9 entry button only; existing treatment layout has no approval to move',rect:[rect.x,rect.y,rect.width,rect.height]};
 }));
}
async function dom(){
 return page.evaluate(()=>[...document.querySelectorAll('#content *')].filter(node=>node instanceof HTMLElement&&node.getClientRects().length).map(node=>{
  const r=node.getBoundingClientRect(),style=getComputedStyle(node);
  return {tag:node.tagName,id:node.id,className:node.className,action:node.dataset.action||null,rect:[r.x,r.y,r.width,r.height],font:style.font,fontFamily:style.fontFamily,color:style.color,background:style.backgroundColor,border:style.border,overflow:[style.overflowX,style.overflowY],touchAction:style.touchAction,text:node.childElementCount?null:node.textContent};
 }));
}
async function baselineControl(label,route,expectedState){
 // Diagnostic repeatability only. Its result never changes a main-pair verdict.
 const images=[];
 for(let index=1;index<=2;index++){
  await render('baseline',route);
  assert.deepEqual(await state(),expectedState,'baseline control changed bridge state: '+label);
  const path=join(runDirectory,'control-'+label+'-baseline-'+index+'.png');
  await page.screenshot({path,animations:'disabled'});images.push(path);
 }
 const difference=join(runDirectory,'control-'+label+'-difference.png');
 const stats=JSON.parse(execFileSync(qa.python,['-B','-c',probeCode,...images,'[]',difference],{encoding:'utf8',env:{...process.env,PYTHONUTF8:'1'}}));
 const result={kind:'baseline-to-baseline diagnostic',changesMainVerdict:false,baseline:images[0],repeatedBaseline:images[1],difference,...stats,sha256:{baseline:sha(await readFile(images[0])),repeatedBaseline:sha(await readFile(images[1])),difference:sha(await readFile(difference))}};
 console.log(label+' baseline-control: raw='+stats.changedPixels+' max='+stats.maximumChannelDelta);
 return result;
}
async function pair(label,route){
 const beforeState=await state();
 await render('baseline',route);assert.deepEqual(await state(),beforeState,'baseline render changed bridge state: '+label);
 const oldRegions=await regions(label),oldDom=await dom();
 assert.deepEqual(oldRegions,[],'fixed baseline unexpectedly contains the new entry');
 const before=join(runDirectory,'pixel-'+label+'-d832b26.png');
 await page.screenshot({path:before,animations:'disabled'});
 await render('current',route);assert.deepEqual(await state(),beforeState,'current render changed bridge state: '+label);
 const newRegions=await regions(label),newDom=await dom();
 if(label==='treatment'){
  assert.equal(newRegions.length,1,'one Delta 9 entry button must be rendered');
  const [x,y,w,h]=newRegions[0].rect;
  assert.ok(w>0&&h>=44&&x>=0&&y>=0&&x+w<=1920&&y+h<=1080,'entry must be visible in the formal treatment screenshot');
 }
 const after=join(runDirectory,'qa-delta9-pixel-'+label+'.png');
 await page.screenshot({path:after,animations:'disabled'});
 const approved=newRegions.map(region=>({...region,side:'current'}));
 const difference=join(runDirectory,'difference-'+label+'.png');
 const stats=JSON.parse(execFileSync(qa.python,['-B','-c',probeCode,before,after,JSON.stringify(approved.map(region=>region.rect)),difference],{encoding:'utf8',env:{...process.env,PYTHONUTF8:'1'}}));
 const domFile=join(runDirectory,'dom-'+label+'.json');
 await writeFile(domFile,JSON.stringify({baseline:oldDom,current:newDom},null,2)+'\n');
 for(const file of [before,after]){
  const bytes=await readFile(file);assert.deepEqual([bytes.readUInt32BE(16),bytes.readUInt32BE(20)],[1920,1080]);
 }
 const control=['adjust-align','report'].includes(label)?await baselineControl(label,route,beforeState):null;
 const item={label,route,stateEqual:true,stateSha256:sha(Buffer.from(JSON.stringify(beforeState))),baseline:before,current:after,difference,dom:domFile,approvedRegions:approved,...stats,status:stats.outsideApprovedPixels?'REVIEW_REQUIRED':stats.changedPixels?'APPROVED_CHANGE':'PIXEL_IDENTICAL',control,sha256:{baseline:sha(await readFile(before)),current:sha(await readFile(after)),difference:sha(await readFile(difference)),dom:sha(await readFile(domFile))}};
 pairs.push(item);
 console.log(label+': '+item.status+' raw='+stats.changedPixels+' outside='+stats.outsideApprovedPixels+' max='+stats.outsideMaximumDelta);
}
async function answer(){
 await qa.wait(s=>s.confirmation);
 await qa.intent('confirm',{id:(await qa.state()).confirmation.id,answer:true});
 await qa.wait(s=>!s.busy&&!s.confirmation);
}

try{
 await page.addInitScript(()=>{
  const install=()=>{
   if(!document.head||document.getElementById('d9-pixel-static'))return;
   const style=document.createElement('style');style.id='d9-pixel-static';
   style.textContent='*,*::before,*::after{animation:none!important;transition:none!important;scroll-behavior:auto!important;caret-color:transparent!important}';
   document.head.append(style);
  };
  new MutationObserver(install).observe(document,{subtree:true,childList:true});install();
 });
 await page.clock.install();await page.clock.setFixedTime(new Date(FIXED_DATE));
 await page.route('**/*',async requestRoute=>{
  const path=new URL(requestRoute.request().url()).pathname;
  const asset=path==='/'?'/index.html':path;
  if(baseline&&bodies.has(asset)){
   const body=bodies.get(asset);baselineRequests.set(asset,sha(body));
   return requestRoute.fulfill({status:200,body,contentType:asset.endsWith('.css')?'text/css':asset.endsWith('.html')?'text/html':'text/javascript',headers:{'cache-control':'no-store'}});
  }
  if(baseline&&/^\/[^/]+\.(?:js|css|html)$/.test(asset))unexpectedBaselineAssets.push(asset);
  if(!baseline&&/^\/[^/]+\.(?:js|css|html)$/.test(asset))currentRequests.set(asset,true);
  return requestRoute.continue();
 });
 await pair('home','home');await pair('work-empty','work');await pair('report-empty','report');
 await qa.intent('zero');await answer();assert.equal((await qa.state()).position.known,true);await pair('jog','jog');
 await qa.intent('camera.open');await qa.intent('detect');await qa.wait(s=>s.phase==='review'&&!s.busy);
 await qa.intent('target.annotate',{geometry:{shape:'polygon',points:[[675,460],[720,460],[720,490],[675,490]]}});
 await qa.intent('target.select',{id:'T6'});
 await pair('review-shapes','review');await pair('work-targets','work');await pair('annotation','annotation');
 await render('current','work');await qa.intent('adjust.enter');await qa.wait(s=>s.adjustment?.active);
 await pair('adjust-align','work');
 await qa.intent('arm');await qa.intent('jog',{dx:1,dy:0,steps:16});await answer();
 await qa.intent('adjust.next');await qa.wait(s=>s.adjustment?.step==='confirm');
 await pair('adjust-confirm','work');
 await qa.intent('adjust.commit');await qa.wait(s=>!s.adjustment&&!s.busy);
 await qa.intent('clean');await answer();await qa.wait(s=>s.phase==='recheck_decision'&&!s.busy);
 await pair('recheck','review');
 await qa.intent('recheck.finish');await qa.wait(s=>s.phase==='done'&&!s.busy);
 await pair('report','report');await pair('done-review','review');
 await qa.intent('target.enter',{id:'T3'});await qa.wait(s=>s.treatment?.active);
 await pair('treatment','treatment');
 assert.deepEqual(qa.pageErrors,[]);assert.deepEqual(unexpectedBaselineAssets,[],'baseline loaded an asset absent from the fixed commit');
 const sourcesAfter=await sourceHashes();assert.deepEqual(sourcesAfter,sourcesBefore,'product source changed during paired captures');
 const required=['home','work-empty','report-empty','jog','review-shapes','work-targets','annotation','adjust-align','adjust-confirm','recheck','report','done-review','treatment'];
 assert.deepEqual(pairs.map(pair=>pair.label),required);
 const reviewRequired=pairs.filter(pair=>pair.status==='REVIEW_REQUIRED').map(pair=>pair.label);
 const result={baseCommit:BASE,runDirectory,viewport:[1920,1080],channelTolerance:0,status:reviewRequired.length?'REVIEW_REQUIRED':'PASS',reviewRequired,evidence:'synthetic_ui_scenario',physical_effect_verified:false,sameMockBridge:true,staticAnimationsDisabled:true,fixedDate:FIXED_DATE,browser:qa.metadata.browser,headless:true,deviceScaleFactor:1,baselineAssetHashes:Object.fromEntries([...bodies].map(([path,body])=>[path,sha(body)])),baselineServedAssets:Object.fromEntries(baselineRequests),currentRequestedAssets:[...currentRequests.keys()],sourcesBefore,sourcesAfter,pairs,pageErrors:qa.pageErrors};
 await writeFile(join(runDirectory,'pixel-comparison-delta9.json'),JSON.stringify(result,null,2)+'\n');
 await writeFile(join(external,'pixel-comparison-delta9.json'),JSON.stringify(result,null,2)+'\n');
 console.log('Delta 9 pixel evidence: '+runDirectory);
 if(reviewRequired.length)process.exitCode=1;
}catch(error){
 await writeFile(join(runDirectory,'failed-attempt.json'),JSON.stringify({message:error.message,pairs,baseline,unexpectedBaselineAssets,pageErrors:qa.pageErrors},null,2)+'\n');
 throw error;
}finally{await qa.close()}
