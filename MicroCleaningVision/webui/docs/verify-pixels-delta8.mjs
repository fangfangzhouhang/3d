// Paired f85ab04/current Mock screenshots; zero channel tolerance.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {mkdir,readFile,writeFile} from 'node:fs/promises';
import {join,resolve} from 'node:path';
import {startQA,pause,sha,docs,project,evidenceState} from './qa-delta7.mjs';
const BASE='f85ab0486dca49a973fa8edccd30c0000528f224';
const external=resolve(project,'../../delta8-evidence');await mkdir(external,{recursive:true});
const assets=['index.html','tokens.css','styles.css','app.js','components.js','pages.js','adjust.js','loop.js','motion.js','annotation.js','annotation.css','shape-geometry.js'];
const bodies=new Map(assets.map(file=>['/'+file,execFileSync('git',['show',BASE+':MicroCleaningVision/webui/'+file],{cwd:project})]));
const qa=await startQA('delta8-pixels'),{page,base}=qa,pairs=[];let baseline=false;
const probeCode=[
'import json,sys,math','from PIL import Image,ImageChops,ImageDraw',
"a,b=[Image.open(p).convert('RGB') for p in sys.argv[1:3]]",
"d=ImageChops.difference(a,b);mask=Image.new('1',a.size);draw=ImageDraw.Draw(mask)",
'for x,y,w,h in json.loads(sys.argv[3]):',
' if w>0 and h>0: draw.rectangle((math.floor(x),math.floor(y),math.ceil(x+w)-1,math.ceil(y+h)-1),fill=1)',
'raw=list(d.get_flattened_data());out=[p for p,m in zip(raw,mask.get_flattened_data()) if not m]',
'print(json.dumps(dict(changedPixels=sum(p!=(0,0,0) for p in raw),maximumChannelDelta=max((max(p) for p in raw),default=0),boundingBox=d.getbbox(),outsideApprovedPixels=sum(p!=(0,0,0) for p in out),outsideMaximumDelta=max((max(p) for p in out),default=0))))'
].join('\n');
const flow=['.d8-flow','New common five-step navigation row'];
const policies={
'work-empty':[flow,['.work .rail','Existing rail flex height changes below flow'],['.work .stage','Image plane resizes below flow'],['.work .deck','Existing controls reflow with resized work grid']],
'work-targets':[flow,['.work .rail','Existing rail flex height changes below flow'],['.work .stage','Recorded contours and resized image plane'],['.work .deck','Existing target list reflows with resized work grid']],
'review-shapes':[flow,['.loop-modebar','Old indicator replaced by common flow above modebar'],['.loop-main','Panorama/ledger resize below flow; recorded T6 contour replaces dot'],['.loop-actionbar','Existing actions move with flow layout']],
recheck:[flow,['.loop-modebar','Back exit and common flow replace old indicator'],['.loop-main','Panorama resizes; treatment links increase verdict rail row height']],
'done-review':[flow,['.loop-modebar','Completed review explanation and common flow'],['.loop-main','Read-only inclusion list plus active detail links and recorded contours'],['.loop-actionbar','Immutable-round explanation replaces disabled controls']],
'report-empty':[flow,['.page-head','Existing report heading moves below flow'],['.empty','Existing empty report message moves below flow']],
report:[flow,['.page-head','Report heading moves below flow'],['.report-page>.card','Existing report cards shift below flow; target card adds latest sources and detail links'],['.report-metrics','Existing count metrics move below workflow row'],['.report-page>.row','Existing actions shift below preceding content'],['.d8-report-actions','New residual treatment action area']],
adjust:[flow,['.adjust-view','Existing adjustment view shrinks below common flow; original controls retained']]
};
async function regions(label){return page.evaluate(policy=>policy.flatMap(([selector,reason])=>[...document.querySelectorAll(selector)].map(node=>{const r=node.getBoundingClientRect();return {selector,reason,rect:[r.x,r.y,r.width,r.height]}})),policies[label]||[])}
async function state(){return evidenceState(await qa.state())}
async function render(mode,route){
 baseline=mode==='baseline';await page.goto(base+'/?d8pixel='+mode+'#home');await qa.sync();
 await page.locator('mcv-shell').evaluate((shell,id)=>shell.navigate(id==='annotation'?'review':id),route);
 await page.waitForFunction(id=>document.querySelector('mcv-shell').route===id,route==='annotation'?'review':route);
 if(route==='annotation'){await page.locator('mcv-shell').evaluate(shell=>shell.openAnnotation());await page.locator('mcv-annotation canvas[data-editor-canvas]').waitFor()}
 await page.evaluate(async()=>{await document.fonts.ready;await Promise.all([...document.images].map(i=>i.decode().catch(()=>{})))});await pause(1100);
 await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
}
async function pair(label,route){
 const beforeState=await state();await render('baseline',route);assert.deepEqual(await state(),beforeState);
 const oldRegions=await regions(label),before=join(external,'pixel-'+label+'-f85ab04.png');await page.screenshot({path:before,animations:'disabled'});
 await render('current',route);assert.deepEqual(await state(),beforeState);
 const newRegions=await regions(label),after=join(docs,'qa-delta8-pixel-'+label+'.png');await page.screenshot({path:after,animations:'disabled'});
 const approved=[...oldRegions.map(r=>({...r,side:'baseline'})),...newRegions.map(r=>({...r,side:'current'}))];
 const stats=JSON.parse(execFileSync(qa.python,['-B','-c',probeCode,before,after,JSON.stringify(approved.map(x=>x.rect))],{encoding:'utf8'}));
 const item={label,route,stateEqual:true,stateSha256:sha(Buffer.from(JSON.stringify(beforeState))),baseline:before,current:after,approvedRegions:approved,...stats,status:stats.outsideApprovedPixels?'REVIEW_REQUIRED':stats.changedPixels?'APPROVED_CHANGE':'PIXEL_IDENTICAL',sha256:{baseline:sha(await readFile(before)),current:sha(await readFile(after))}};
 pairs.push(item);console.log(label+': '+item.status+' raw='+stats.changedPixels+' outside='+stats.outsideApprovedPixels);
}
try{
 await page.addInitScript(()=>{const install=()=>{if(!document.head||document.getElementById('d8-pixel-static'))return;const style=document.createElement('style');style.id='d8-pixel-static';style.textContent='*,*::before,*::after{animation:none!important;transition:none!important;scroll-behavior:auto!important;caret-color:transparent!important}';document.head.append(style)};new MutationObserver(install).observe(document,{subtree:true,childList:true});install()});
 await page.clock.install();await page.clock.setFixedTime(new Date('2026-11-13T04:00:00Z'));
 await page.route('**/*',async route=>{const u=new URL(route.request().url()),path=u.pathname==='/'?'/index.html':u.pathname,body=baseline?bodies.get(path):null;if(body)await route.fulfill({status:200,body,contentType:path.endsWith('.css')?'text/css':path.endsWith('.html')?'text/html':'text/javascript',headers:{'cache-control':'no-store'}});else await route.continue()});
 await pair('home','home');await pair('work-empty','work');await pair('report-empty','report');
 await qa.intent('zero');await qa.wait(s=>s.confirmation);await qa.intent('confirm',{id:(await qa.state()).confirmation.id,answer:true});await qa.wait(s=>!s.busy&&!s.confirmation&&s.position.known);await pair('jog','jog');
 await qa.intent('camera.open');await qa.intent('detect');await qa.wait(s=>s.phase==='review'&&!s.busy);
 await qa.intent('target.annotate',{geometry:{shape:'polygon',points:[[675,460],[720,460],[720,490],[675,490]]}});await qa.intent('target.select',{id:'T6'});
 await pair('review-shapes','review');await pair('work-targets','work');await pair('annotation','annotation');
 await render('current','work');await qa.intent('adjust.enter');await qa.wait(s=>s.adjustment?.active);await pair('adjust','work');await qa.intent('adjust.exit');await qa.wait(s=>!s.adjustment);
 await qa.intent('clean');await qa.wait(s=>s.confirmation);await qa.intent('confirm',{id:(await qa.state()).confirmation.id,answer:true});await qa.wait(s=>s.phase==='recheck_decision'&&!s.busy);await pair('recheck','review');await qa.intent('recheck.finish');await qa.wait(s=>s.phase==='done');await pair('report','report');await pair('done-review','review');
 assert.deepEqual(qa.pageErrors,[]);
 const result={baseCommit:BASE,viewport:[1920,1080],channelTolerance:0,evidence:'synthetic_ui_scenario',physical_effect_verified:false,sameMockBridge:true,staticAnimationsDisabled:true,fixedDate:'2026-11-13T04:00:00Z',baselineAssetHashes:Object.fromEntries([...bodies].map(([p,b])=>[p,sha(b)])),pairs,pageErrors:qa.pageErrors};
 await writeFile(join(external,'pixel-comparison-delta8.json'),JSON.stringify(result,null,2)+'\n');
}finally{await qa.close()}
