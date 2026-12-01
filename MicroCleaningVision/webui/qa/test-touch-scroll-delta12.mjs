// Real headless Edge audit. Business state comes only from existing Mock intents.
import test from 'node:test';
import {execFile} from 'node:child_process';
import assert from 'node:assert/strict';
import {mkdir,readFile,writeFile} from 'node:fs/promises';
import {join,resolve} from 'node:path';
import {startQA,pause,project,sha,evidenceState} from './qa-delta12.mjs';

// Only intentional JS interaction surfaces and the modal scrim are exempt.
// Dialogs and ordinary scroll containers inside or beside them are not exempt.
export const touchAuditExemptions=[
 {id:'annotation-canvas',selector:'mcv-annotation .annotation-viewport',descendants:true,
  reason:'The annotation canvas surface deliberately delegates drawing, panning and zooming to JavaScript.'},
 {id:'panorama-plane',selector:'.panorama-plane',descendants:true,
  reason:'The panorama image plane and its shape/marker layer are an intentionally clipped JS interaction surface, not native scroll content.'},
 {id:'slide-axis',selector:'mcv-slide-align .slide-axis-track[data-axis]',descendants:true,
  reason:'The X/Y tracks capture Pointer Events and convert dragging into a local alignment preview.'},
 {id:'modal-scrim',selector:'#modal > .overlay',descendants:false,
  reason:'The modal scrim blocks the background and has no native scroll function; its dialog is audited separately.'},
];

// This function runs inside Edge. Keep it self-contained so the collected
// computed values, rather than a source-code CSS search, determine the result.
export function scrollAuditSnapshot(exemptions){
 const scrollable=value=>value==='auto'||value==='scroll';
 const permits=(touch,axis)=>{
  const words=touch.split(/\s+/);
  return words.includes('auto')||words.includes('manipulation')||words.includes('pan-'+axis)||
   (axis==='x'?words.includes('pan-left')&&words.includes('pan-right'):words.includes('pan-up')&&words.includes('pan-down'));
 };
 const selector=el=>{
  const parts=[];
  for(let node=el;node&&node.nodeType===1;node=node.parentElement){
   if(node.id){parts.unshift('#'+CSS.escape(node.id));break}
   let part=node.localName;
   const classes=[...node.classList].filter(value=>!value.startsWith('d6-'));
   if(classes.length)part+='.'+classes.map(value=>CSS.escape(value)).join('.');
   if(node.parentElement&&[...node.parentElement.children].filter(other=>other.localName===node.localName).length>1){
    part+=':nth-of-type('+([...node.parentElement.children].filter(other=>other.localName===node.localName).indexOf(node)+1)+')';
   }
   parts.unshift(part);
  }
  return parts.join(' > ');
 };
 const entries=[];
 for(const el of document.querySelectorAll('*')){
  const rect=el.getBoundingClientRect(),style=getComputedStyle(el);
  if(!rect.width||!rect.height||style.display==='none'||style.visibility==='hidden')continue;
  const width=Number(el.clientWidth),height=Number(el.clientHeight),scrollWidth=Number(el.scrollWidth),scrollHeight=Number(el.scrollHeight);
  if(!Number.isFinite(scrollWidth)||!Number.isFinite(scrollHeight))continue;
  const x=scrollWidth>width,y=scrollHeight>height,declaredX=scrollable(style.overflowX),declaredY=scrollable(style.overflowY);
  if(!x&&!y&&!declaredX&&!declaredY)continue;
  // overflow-x:auto can make overflow-y compute to auto as well. Enforce
  // actual overflowing axes; a currently non-overflowing declared container
  // must still permit at least one native pan, without inventing its axis.
  const required=[...(x?['x']:[]),...(y?['y']:[])];
  const exemption=exemptions.find(item=>item.descendants?!!el.closest(item.selector):el.matches(item.selector));
  const ancestors=[];
  for(let node=el;node;node=node.parentElement){
   const css=getComputedStyle(node);
   ancestors.push({selector:selector(node),touchAction:css.touchAction,overflowX:css.overflowX,overflowY:css.overflowY});
   // Touch-action intersection ends at the nearest scroll container. A shell
   // outside that container must not negate an explicit local pan opt-in.
   if(['auto','scroll','hidden'].includes(css.overflowX)||['auto','scroll','hidden'].includes(css.overflowY))break;
  }
  entries.push({selector:selector(el),overflowX:style.overflowX,overflowY:style.overflowY,
   clientWidth:width,clientHeight:height,scrollWidth,scrollHeight,actualOverflow:{x,y},
   touchAction:style.touchAction,requiredAxes:required,
   exemption:exemption?{id:exemption.id,selector:exemption.selector,reason:exemption.reason}:null,
   violations:exemption?[]:required.length?required.filter(axis=>!permits(style.touchAction,axis)):
    permits(style.touchAction,'x')||permits(style.touchAction,'y')?[]:['pan'],ancestors});
 }
 return {viewport:[innerWidth,innerHeight],entries,violations:entries.filter(entry=>entry.violations.length)};
}

test('Delta 12 every registered page and manual mode has explicit computed scroll permission',{timeout:300000},async()=>{
 const qa=await startQA('touch-scroll'),{page,choose,wait,sync}=qa;
 const external=resolve(project,'../../delta12-evidence'),views=[],checks={};
 const sourcePaths=[...Object.keys(qa.metadata.sourceFiles),'webui/qa/test-touch-scroll-delta12.mjs'];
 const hashes=async()=>Object.fromEntries(await Promise.all(sourcePaths.map(async path=>[path,sha(await readFile(join(project,path)))])));
 const before=await hashes();
 async function audit(name,root){for(const viewport of [{width:1920,height:1080},{width:1024,height:600},{width:1280,height:720}]){await page.setViewportSize(viewport);await sync();await page.locator(root).filter({visible:true}).first().waitFor();await page.evaluate(()=>document.fonts.ready);await pause(350);const retiredControlCount=await page.evaluate(()=>document.querySelectorAll('mcv-jog-pad,button[data-action="jog"],#adjust-pad,#treatment-pad,.slide-knob,[data-slide-axis]').length);assert.equal(retiredControlCount,0,'retired controls remain, including hidden/disabled nodes, in '+name);views.push({name,root,retiredControlCount,route:await page.evaluate(()=>document.querySelector('mcv-shell').route),...await page.evaluate(scrollAuditSnapshot,touchAuditExemptions)})}await page.setViewportSize({width:1920,height:1080});await pause(80)}
 async function result(status,error=null){const after=await hashes();const value={status,...qa.metadata,checks,exemptions:touchAuditExemptions,views,violations:views.flatMap(v=>v.violations.map(e=>({view:v.name,viewport:v.viewport,...e}))),sourceIntegrity:{before,after,unchanged:JSON.stringify(before)===JSON.stringify(after)},pageErrors:qa.pageErrors,error};await writeFile(join(external,'touch-scroll-audit-delta12.json'),JSON.stringify(value,null,2)+'\n');await writeFile(join(qa.output,'touch-scroll-audit-delta12.json'),JSON.stringify(value,null,2)+'\n');return value}
 async function preview(){await page.locator('mcv-slide-align [data-action="arm"]').click();await wait(s=>s.armed&&!s.busy);await sync();const box=await page.locator('mcv-slide-align [data-marker="x"]').boundingBox();await page.mouse.move(box.x+box.width/2,box.y+box.height/2);await page.mouse.down();await page.mouse.move(box.x+box.width/2+36,box.y+box.height/2,{steps:8});await page.mouse.up();await page.waitForFunction(()=>document.querySelector('mcv-slide-align')?.hasPreview)}
 try{
  await qa.navigate('home');await audit('home','mcv-home');
  await page.evaluate(()=>{const p=document.createElement('div');p.id='delta12-negative';p.style.cssText='position:fixed;z-index:999;width:120px;height:80px;left:0;top:0;overflow:auto;touch-action:none';p.innerHTML='<div style="width:240px;height:160px"></div>';document.body.append(p);const empty=p.cloneNode(false);empty.id='delta12-empty-negative';document.body.append(empty);const horizontal=p.cloneNode(false);horizontal.id='delta12-pan-x-positive';horizontal.style.touchAction='pan-x';document.body.append(horizontal)});
  const control=await page.evaluate(scrollAuditSnapshot,touchAuditExemptions);assert.deepEqual(control.violations.find(x=>x.selector==='#delta12-negative')?.violations,['x','y']);assert.deepEqual(control.violations.find(x=>x.selector==='#delta12-empty-negative')?.violations,['pan']);assert.deepEqual(control.entries.find(x=>x.selector==='#delta12-pan-x-positive')?.violations,[]);checks.controls={negativeBothAxesDetected:true,negativeEmptyDetected:true,positivePanXAccepted:true};await page.locator('[id^="delta12-"]').evaluateAll(nodes=>nodes.forEach(node=>node.remove()));
  for(const [id,root] of [['work','mcv-work'],['detect','mcv-live-view'],['monitor','mcv-empty'],['report','mcv-report'],['jog','mcv-jog']]){await qa.navigate(id);await audit(id,root)}
  await qa.unlockGallery();await sync();await qa.navigate('gallery');await audit('gallery','mcv-gallery');assert.equal(await page.locator('mcv-jog-pad,[data-action="jog"]').count(),0,'gallery must contain no live, hidden or disabled jog pad');
  await qa.navigate('jog');await choose('zero');await wait(s=>!!s.confirmation);await sync();await audit('confirmation','#modal .dialog');await qa.answer();
  await choose('slide.open',{id:null});await audit('slide-platform','mcv-slide-align');assert.equal(await page.locator('mcv-slide-align .slide-knob,mcv-slide-align [data-slide-axis]').count(),0);assert.equal(await page.locator('mcv-slide-align [data-action="target.spray"],mcv-slide-align [data-action="target.recheck"]').count(),0);await choose('slide.close');
  await qa.navigate('work');await choose('logs');await audit('logs','.drawer');await choose('logs');
  await choose('adjust.enter');await wait(s=>s.adjustment?.active);await sync();await audit('manual-adjust','.adjust-view');await choose('slide.open',{id:null});await preview();await audit('slide-preview-pending','mcv-slide-align');await page.locator('mcv-slide-align [data-slide-local="submit"]').click();await wait(s=>!!s.confirmation);await sync();await audit('slide-confirmation-pending','mcv-slide-align');await qa.answer();await page.waitForFunction(()=>!document.querySelector('mcv-slide-align')?.hasPending);await choose('slide.close');await choose('adjust.next');await wait(s=>s.adjustment?.step==='confirm');await sync();await audit('manual-adjust-confirm','.adjust-confirm-wrap');await choose('adjust.commit');await wait(s=>!s.adjustment&&!s.busy);await sync();
  await choose('camera.open');await choose('detect');await wait(s=>s.phase==='review'&&!s.busy);await sync();await audit('review','mcv-panorama-review');
  await choose('panorama.mark-toggle');await page.waitForFunction(()=>document.querySelector('mcv-shell').route==='annotation');await page.waitForFunction(()=>{const e=document.querySelector('mcv-annotation');return e?.image?.complete&&e.image.naturalWidth});await audit('annotation','mcv-annotation');await page.locator('mcv-annotation [data-editor-action="cancel"]').last().click();
  await choose('clean');await qa.answer();await wait(s=>s.phase==='recheck_decision'&&!s.busy);await sync();await audit('recheck','.recheck-view');await choose('recheck.finish');await wait(s=>s.phase==='done'&&!s.busy);await sync();await audit('report-complete','mcv-report');assert.equal(await page.locator('[data-dataset-upload]').count(),1);checks.datasetUploadIncluded=true;
  await page.waitForFunction(()=>document.querySelector('mcv-dataset-upload')?.dataset.state==='local');
  await page.locator('[data-dataset-upload]').click();await audit('dataset-upload-confirm','[data-dataset-dialog="confirm"]');
  checks.datasetSlipAuditSelectors=['[data-dataset-confirm]','[data-dataset-cancel]','[data-dataset-done]'];
  checks.datasetButtons=[];
  for(const selector of checks.datasetSlipAuditSelectors.slice(0,2)){const node=page.locator(selector);checks.datasetButtons.push({selector,...await node.evaluate(n=>{const b=n.getBoundingClientRect();return {width:b.width,height:b.height,touchAction:getComputedStyle(n).touchAction}})});}
  await page.locator('[data-dataset-confirm]').click();await page.waitForFunction(()=>document.querySelector('mcv-dataset-upload')?.dataset.state==='queued');
  const dest=join(qa.output,'touch-dataset-destination');await mkdir(dest,{recursive:true});
  await new Promise((resolve,reject)=>execFile(qa.python,['-B',join(project,'tools/dataset_pull.py'),'--bridge',qa.base,'--dest',dest,'--once'],{cwd:project,env:{...process.env,PYTHONUTF8:'1'},windowsHide:true},(error,stdout,stderr)=>error?reject(Error(stdout+stderr)):resolve()));
  await page.locator('[data-dataset-dialog="success"]').waitFor({state:'visible'});await audit('dataset-upload-success','[data-dataset-dialog="success"]');
  checks.datasetButtons.push({selector:'[data-dataset-done]',...await page.locator('[data-dataset-done]').evaluate(n=>{const b=n.getBoundingClientRect();return {width:b.width,height:b.height,touchAction:getComputedStyle(n).touchAction}})});
  assert.ok(checks.datasetButtons.every(n=>n.width>=44&&n.height>=44&&n.touchAction!=='none'));
  await page.locator('[data-dataset-done]').click();
  await choose('treatment.open',{id:'T3'});await audit('treatment','mcv-treatment');await choose('slide.open',{id:'T3'});await audit('slide-target','mcv-slide-align');
  checks.registeredPages=await page.evaluate(async()=>[...(await import('/pages.js')).pages.keys()]);checks.coveredRoutes=[...new Set(views.map(view=>view.route))];assert.ok(checks.registeredPages.every(id=>checks.coveredRoutes.includes(id)),JSON.stringify(checks));
  checks.viewports=[[1920,1080],[1024,600],[1280,720]];assert.deepEqual(qa.pageErrors,[]);const value=await result('PASS');assert.equal(value.sourceIntegrity.unchanged,true);assert.deepEqual(value.violations,[],JSON.stringify(value.violations,null,2));console.log('Delta 12 touch audit PASS: '+views.length+' checks / '+views.reduce((n,v)=>n+v.entries.length,0)+' candidate elements');
 }catch(error){await result('FAIL',{message:error.message,stack:error.stack,state:evidenceState(await qa.state().catch(()=>({})))});throw error}finally{await qa.close()}
});
