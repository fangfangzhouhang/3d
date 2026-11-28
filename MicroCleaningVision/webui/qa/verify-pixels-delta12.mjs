// Fixed 8c1c1e0/current assets, one Mock bridge and zero RGB channel tolerance.
// This script writes only new Delta 12 evidence outside the repository.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {mkdir,readFile,readdir,writeFile} from 'node:fs/promises';
import {join,resolve} from 'node:path';
import {startQA,pause,sha,project,evidenceState,verifyPNG} from './qa-delta12.mjs';

const BASE='8c1c1e09f883fba4aed7699760655c838ea0076c';
const FIXED_DATE='2026-11-14T04:00:00Z';
const PIXEL_BROWSER_ARGS=['--disable-skia-runtime-opts','--disable-partial-raster','--num-raster-threads=1'];
const external=resolve(project,'../../delta12-evidence');
const runDirectory=join(external,'pixels-delta12-'+new Date().toISOString().replace(/[:.]/g,'-'));
await mkdir(runDirectory,{recursive:true});
const assetPaths=execFileSync('git',['ls-tree','-r','--name-only',BASE,'--','MicroCleaningVision/webui'],{cwd:resolve(project,'..'),encoding:'utf8'})
 .trim().split(/\r?\n/).filter(path=>/^MicroCleaningVision\/webui\/[^/]+\.(?:js|css|html)$/.test(path));
assert.ok(assetPaths.some(path=>path.endsWith('/treatment.js')));
assert.ok(assetPaths.some(path=>path.endsWith('/flow.js')));
assert.ok(assetPaths.some(path=>path.endsWith('/target-shapes.js')));
const bodies=new Map(assetPaths.map(path=>['/'+path.split('/').at(-1),execFileSync('git',['show',BASE+':'+path],{cwd:project})]));
const currentFiles=['demo/web_bridge.py','demo/run_package.py','tools/dataset_pull.py','demo/jog_panel.py','demo/manual_jog.py',...(await readdir(join(project,'webui'))).filter(name=>/\.(?:js|css|html)$/.test(name)).map(name=>'webui/'+name)];
async function sourceHashes(){return Object.fromEntries(await Promise.all(currentFiles.map(async path=>[path,sha(await readFile(join(project,path)))])))}
const currentBodies=new Map(await Promise.all((await readdir(join(project,'webui'))).filter(name=>/\.(?:js|css|html)$/.test(name)).map(async name=>['/'+name,await readFile(join(project,'webui',name))])));
const sourcesBefore=await sourceHashes();
const qa=await startQA('delta12-pixels',{launchArgs:PIXEL_BROWSER_ARGS}),{base}=qa,pairs=[],context=qa.page.context();
let page=qa.page;const captureReadiness=[],captureValidations=[],captureStability=[];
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

async function capturePNG(path){
 const session=await context.newCDPSession(page);
 const reads=[];
 try{
  // A fixed protocol, never retry-until-equal: discard two raw readbacks,
  // measure the third, and require the independently saved fourth to match.
  for(let index=1;index<=4;index++){
   await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
   const file=index===3?path:path.replace(/\.png$/,index<3?'.warmup-'+index+'.png':'.control-4.png');
   const result=await session.send('Page.captureScreenshot',{format:'png',fromSurface:true,captureBeyondViewport:false}),bytes=Buffer.from(result.data,'base64');
   await writeFile(file,bytes);const validation=await verifyPNG(file,qa.python),record={path:file,readback:index,role:index<3?'warmup':index===3?'measurement':'post-measure-control',sha256:sha(bytes),...validation};reads.push(record);captureValidations.push(record);
  }
 }finally{await session.detach()}
 const difference=path.replace(/\.png$/,'.post-measure-difference.png'),stats=JSON.parse(execFileSync(qa.python,['-B','-c',probeCode,reads[2].path,reads[3].path,'[]',difference],{encoding:'utf8',env:{...process.env,PYTHONUTF8:'1'}}));
 captureStability.push({measurement:path,warmups:reads.slice(0,2),measurementReadback:reads[2],postMeasureReadback:reads[3],difference,...stats});
 assert.equal(stats.changedPixels,0,'Fixed third/fourth readbacks are unstable: '+path+' '+JSON.stringify(stats));
}
async function state(){return evidenceState(await qa.state())}
async function render(mode,route){
 baseline=mode==='baseline';await freshCapturePage();
 await page.goto(base+'/?d12pixel='+mode+'#home');const currentState=await qa.state();await page.waitForFunction(revision=>document.querySelector('mcv-shell')?.state?.revision>=revision,currentState.revision);await page.waitForFunction(()=>window.__pixelAccepts?.length>=2);
 const id=route==='annotation'?'review':route;
 await page.locator('mcv-shell').evaluate((shell,id)=>shell.navigate(id),id);
 await page.waitForFunction(id=>document.querySelector('mcv-shell').route===id,id);
 if(route==='annotation'){
  await page.locator('mcv-shell').evaluate(shell=>shell.openAnnotation());
  await page.locator('mcv-annotation canvas[data-editor-canvas]').waitFor();
 }
 await page.evaluate(async()=>{await document.fonts.ready;await Promise.all([...document.images].map(image=>image.decode().catch(()=>{})))});
 await pause(1100);await page.waitForFunction(()=>!document.querySelector('.d6-rolling'));
 await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
 assert.deepEqual(await page.evaluate(()=>[innerWidth,innerHeight,devicePixelRatio]),[1920,1080,1]);
 captureReadiness.push({mode,route,...await page.evaluate(()=>({initialAccepts:window.__pixelAccepts,fonts:document.fonts.status,rolling:document.querySelectorAll('.d6-rolling').length,activeAnimations:document.getAnimations().filter(a=>a.playState==='running').map(a=>({type:a.constructor.name,currentTime:a.currentTime})),scroll:[scrollX,scrollY],captureTime:performance.now()}))});
}
// Delta 12 pages must match the fixed 8c1c1e0 frontend outside the report upload component.
async function regions(label){
 if(!label.startsWith('report-complete-'))return [];
 const widget=page.locator('mcv-dataset-upload').first(),rect=await widget.boundingBox();
 assert.ok(rect,'Missing mcv-dataset-upload report widget');
 return [{rect,selector:'mcv-dataset-upload'}];
}
async function position(label){
 if(!label.startsWith('report-complete-'))return null;
 const bottom=label.endsWith('-bottom');
 await page.evaluate(bottom=>{const el=document.querySelector('.report-page');if(!el)throw Error('Missing .report-page');el.scrollTop=bottom?el.scrollHeight:0},bottom);
 await page.waitForFunction(()=>{const widget=document.querySelector('mcv-dataset-upload');return widget?.dataset.state==='local'&&widget.querySelector('[data-dataset-upload]')?.disabled===false});
 await pause(1100);await page.waitForFunction(()=>!document.querySelector('.d6-rolling'));
 await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
 const measured=await page.evaluate(()=>{const page=document.querySelector('.report-page'),widget=document.querySelector('mcv-dataset-upload'),r=widget.getBoundingClientRect();return {scrollTop:page.scrollTop,clientHeight:page.clientHeight,scrollHeight:page.scrollHeight,componentRect:{x:r.x,y:r.y,width:r.width,height:r.height},viewport:[innerWidth,innerHeight],state:widget.dataset.state,uploadEnabled:!widget.querySelector('[data-dataset-upload]').disabled}});
 if(bottom)assert.ok(measured.componentRect.y<measured.viewport[1]&&measured.componentRect.y+measured.componentRect.height>0,'Bottom upload widget must be visible in viewport');
 return measured;
}
async function dom(){
 return page.evaluate(()=>[...document.querySelectorAll('#content *')].filter(node=>node instanceof HTMLElement&&node.getClientRects().length).map(node=>{
  const r=node.getBoundingClientRect(),style=getComputedStyle(node);
  return {tag:node.tagName,id:node.id,className:node.className,action:node.dataset.action||null,rect:[r.x,r.y,r.width,r.height],font:style.font,fontFamily:style.fontFamily,color:style.color,background:style.backgroundColor,border:style.border,overflow:[style.overflowX,style.overflowY],touchAction:style.touchAction,paint:{opacity:style.opacity,transform:style.transform,borderRadius:style.borderRadius,filter:style.filter,clipPath:style.clipPath,boxShadow:style.boxShadow,willChange:style.willChange},text:node.childElementCount?null:node.textContent};
 }));
}
async function baselineControl(label,route,expectedState,mode='baseline'){
 // Diagnostic repeatability only. Its result never changes a main-pair verdict.
 const images=[];
 for(let index=1;index<=2;index++){
  await render(mode,route);
  assert.deepEqual(await state(),expectedState,'baseline control changed bridge state: '+label);
  const path=join(runDirectory,'control-'+label+'-'+mode+'-'+index+'.png');
  await capturePNG(path);images.push(path);
 }
 const difference=join(runDirectory,'control-'+label+'-'+mode+'-difference.png');
 const stats=JSON.parse(execFileSync(qa.python,['-B','-c',probeCode,...images,'[]',difference],{encoding:'utf8',env:{...process.env,PYTHONUTF8:'1'}}));
 const result={kind:mode+'-to-'+mode+' diagnostic',changesMainVerdict:false,baseline:images[0],repeatedBaseline:images[1],difference,...stats,sha256:{baseline:sha(await readFile(images[0])),repeatedBaseline:sha(await readFile(images[1])),difference:sha(await readFile(difference))}};
 console.log(label+' '+mode+'-control: raw='+stats.changedPixels+' max='+stats.maximumChannelDelta);
 return result;
}
async function pair(label,route){
 const beforeState=await state();
 await render('baseline',route);assert.deepEqual(await state(),beforeState,'baseline render changed bridge state: '+label);
 const oldPosition=await position(label),oldRegions=await regions(label),oldDom=await dom();
 const before=join(runDirectory,'pixel-'+label+'-8c1c1e0.png');
 await capturePNG(before);
 await render('current',route);assert.deepEqual(await state(),beforeState,'current render changed bridge state: '+label);
 const newPosition=await position(label),newRegions=await regions(label),newDom=await dom();
 if(oldPosition&&newPosition)assert.deepEqual([newPosition.scrollTop,newPosition.clientHeight,newPosition.scrollHeight],[oldPosition.scrollTop,oldPosition.clientHeight,oldPosition.scrollHeight],'report scroll geometry changed: '+label);
 const after=join(runDirectory,'qa-delta12-pixel-'+label+'.png');
 await capturePNG(after);
 const approved=[...oldRegions.map(region=>({...region,side:'baseline'})),...newRegions.map(region=>({...region,side:'current'}))];
 const difference=join(runDirectory,'difference-'+label+'.png');
 const stats=JSON.parse(execFileSync(qa.python,['-B','-c',probeCode,before,after,JSON.stringify(approved.map(region=>[region.rect.x,region.rect.y,region.rect.width,region.rect.height])),difference],{encoding:'utf8',env:{...process.env,PYTHONUTF8:'1'}}));
 const domFile=join(runDirectory,'dom-'+label+'.json');
 await writeFile(domFile,JSON.stringify({baseline:oldDom,current:newDom},null,2)+'\n');
 for(const file of [before,after]){
  const bytes=await readFile(file);assert.deepEqual([bytes.readUInt32BE(16),bytes.readUInt32BE(20)],[1920,1080]);
 }
 const control=['detect','review-shapes','recheck','report'].includes(label)?{baseline:await baselineControl(label,route,beforeState),current:await baselineControl(label,route,beforeState,'current')}:null;
 const item={label,route,stateEqual:true,reportPosition:oldPosition?{baseline:oldPosition,current:newPosition}:null,stateSha256:sha(Buffer.from(JSON.stringify(beforeState))),baseline:before,current:after,difference,dom:domFile,approvedRegions:approved,...stats,status:stats.outsideApprovedPixels?'REVIEW_REQUIRED':stats.changedPixels?'APPROVED_CHANGE':'PIXEL_IDENTICAL',control,sha256:{baseline:sha(await readFile(before)),current:sha(await readFile(after)),difference:sha(await readFile(difference)),dom:sha(await readFile(domFile))}};
 pairs.push(item);
 console.log(label+': '+item.status+' raw='+stats.changedPixels+' outside='+stats.outsideApprovedPixels+' max='+stats.outsideMaximumDelta);
}
async function answer(){
 await qa.wait(s=>s.confirmation);
 await qa.intent('confirm',{id:(await qa.state()).confirmation.id,answer:true});
 await qa.wait(s=>!s.busy&&!s.confirmation);
}

async function freshCapturePage(){
 await page.close();page=await context.newPage();page.on('pageerror',error=>qa.pageErrors.push(error.message));
 await page.addInitScript(()=>{
  window.__pixelAccepts=[];const define=customElements.define.bind(customElements);
  customElements.define=(name,constructor,...options)=>{if(name==='mcv-shell'){const accept=constructor.prototype.accept;constructor.prototype.accept=function(...args){const result=accept.apply(this,args);window.__pixelAccepts.push({revision:args[0]?.revision,route:this.route,time:performance.now()});return result}}return define(name,constructor,...options)};
  const install=()=>{
   if(!document.head||document.getElementById('d91-pixel-static'))return;
   const style=document.createElement('style');style.id='d91-pixel-static';
   style.textContent='*,*::before,*::after{animation:none!important;transition:none!important;scroll-behavior:auto!important;caret-color:transparent!important}';
   document.head.append(style);
  };
  new MutationObserver(install).observe(document,{subtree:true,childList:true});install();
 });
 await page.clock.install();await page.clock.setFixedTime(new Date(FIXED_DATE));
 await page.route('**/*',async requestRoute=>{
  const path=new URL(requestRoute.request().url()).pathname;
  const asset=path==='/'?'/index.html':path;
  const selected=baseline?bodies:currentBodies;
  if(selected.has(asset)){
   const body=selected.get(asset);(baseline?baselineRequests:currentRequests).set(asset,sha(body));
   return requestRoute.fulfill({status:200,body,contentType:asset.endsWith('.css')?'text/css':asset.endsWith('.html')?'text/html':'text/javascript',headers:{'cache-control':'no-store'}});
  }
  if(baseline&&/^\/[^/]+\.(?:js|css|html)$/.test(asset))unexpectedBaselineAssets.push(asset);
  return requestRoute.continue();
 });
}

async function choose(action,values={}){for(const button of await page.locator('button[data-action="'+action+'"]').filter({visible:true}).all()){const args=JSON.parse(await button.getAttribute('data-args')||'{}');if(Object.entries(values).every(([key,value])=>args[key]===value)){await button.click();return}}throw Error('Visible action missing: '+action+' '+JSON.stringify(values))}
try{
 // These pages are outside the approved visual changes. RGB tolerance is zero.
 await pair('home','home');await pair('report-empty','report');await pair('detect','detect');await pair('monitor','monitor');await pair('review-empty','review');
 await pair('work-empty','work');await pair('jog','jog');
 await qa.unlockGallery();await pair('gallery','gallery');
 // The gallery requires maintenance access; end its 120 s session before the
 // longer fixed-readback comparison so expiry cannot mutate an otherwise idle fixture.
 await qa.intent('maintenance.action',{command:'continue'});await qa.wait(s=>!s.maintenance);
 await qa.intent('zero');await answer();await qa.treatment('enter',{id:null});await pair('slide-platform','slide-align');
 await qa.intent('target.leave');await qa.intent('adjust.enter');await qa.wait(s=>s.adjustment?.active);await pair('main-adjust-align','work');
 await qa.intent('arm');await qa.intent('jog',{dx:1,dy:0,steps:16});await answer();await qa.intent('adjust.next');await qa.wait(s=>s.adjustment?.step==='confirm');await pair('main-adjust-confirm','work');await qa.intent('adjust.commit');await qa.wait(s=>!s.adjustment&&!s.busy);
 await qa.intent('camera.open');await qa.intent('detect');await qa.wait(s=>s.phase==='review'&&!s.busy);await qa.intent('target.review',{id:'T4',included:false});await qa.intent('target.annotate',{geometry:{shape:'polygon',points:[[675,460],[720,460],[720,490],[675,490]]}});await qa.intent('target.select',{id:'T6'});
 await pair('review-shapes','review');await pair('annotation','annotation');await pair('work-targets','work');
 await qa.intent('clean');await answer();await qa.wait(s=>s.phase==='recheck_decision'&&!s.busy);await pair('recheck','review');await qa.intent('recheck.finish');await qa.wait(s=>s.phase==='done'&&!s.busy);await pair('report-complete-top','report');await pair('report-complete-bottom','report');await pair('done-review','review');
 await qa.treatment('enter',{id:'T3'});await pair('treatment','treatment');await pair('slide-target','slide-align');
 assert.deepEqual(qa.pageErrors,[]);assert.deepEqual(unexpectedBaselineAssets,[]);assert.deepEqual(await sourceHashes(),sourcesBefore,'Product sources changed during screenshot evidence');
 assert.deepEqual(pairs.map(pair=>pair.label),['home','report-empty','detect','monitor','review-empty','work-empty','jog','gallery','slide-platform','main-adjust-align','main-adjust-confirm','review-shapes','annotation','work-targets','recheck','report-complete-top','report-complete-bottom','done-review','treatment','slide-target']);
 const reviewRequired=pairs.filter(pair=>pair.outsideApprovedPixels!==0).map(pair=>pair.label);
 const unstableControls=pairs.flatMap(pair=>pair.control?Object.entries(pair.control).filter(([,control])=>control.changedPixels!==0).map(([mode,control])=>({label:pair.label,mode,changedPixels:control.changedPixels})):[]);
 const result={baseCommit:BASE,runDirectory,viewport:[1920,1080],channelTolerance:0,status:reviewRequired.length||unstableControls.length?'REVIEW_REQUIRED':'PASS',reviewRequired,unstableControls,evidence:'synthetic_ui_scenario',physical_effect_verified:false,sameMockBridge:true,captureMethod:'CDP Page.captureScreenshot fromSurface=true; raw viewport PNG, no resampling',browserLaunchArgs:qa.metadata.launchArgs,fixedCaptureProtocol:{readbacksPerCapture:4,discardedWarmups:2,measurementReadback:3,postMeasureControlReadback:4,fixedNotAdaptive:true,explicitClip:false,viewportRepaint:false},captureStability,captureValidation:{minimumUniqueRGB:32,minimumNonGrayPixels:100,captures:captureValidations},assetDelivery:'Each paired page loads exact fixed-commit/current bytes with identical delivery headers',captureReadiness,initialStateChannelsSettled:true,numberAnimationsSettled:true,staticAnimationsDisabled:true,fixedDate:FIXED_DATE,browser:qa.metadata.browser,headless:true,deviceScaleFactor:1,qaSourceFiles:qa.metadata.qaSourceFiles,baselineAssetHashes:Object.fromEntries([...bodies].map(([path,body])=>[path,sha(body)])),baselineServedAssets:Object.fromEntries(baselineRequests),currentServedAssets:Object.fromEntries(currentRequests),sourcesBefore,sourcesAfter:await sourceHashes(),pairs,pageErrors:qa.pageErrors};
 await writeFile(join(runDirectory,'pixel-comparison-delta12.json'),JSON.stringify(result,null,2)+'\n');await writeFile(join(external,'pixel-comparison-delta12.json'),JSON.stringify(result,null,2)+'\n');console.log('Delta 12 pixel evidence: '+runDirectory);if(reviewRequired.length||unstableControls.length)process.exitCode=1;
}catch(error){await writeFile(join(runDirectory,'failed-attempt.json'),JSON.stringify({message:error.message,stack:error.stack,pairs,captureStability,captureValidations,browserLaunchArgs:qa.metadata.launchArgs,baseline,unexpectedBaselineAssets,pageErrors:qa.pageErrors},null,2)+'\n');throw error}finally{await qa.close()}
