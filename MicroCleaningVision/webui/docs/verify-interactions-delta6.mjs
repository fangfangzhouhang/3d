// Browser input against a local Mock bridge. Baseline assets come directly from ca67322.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {readFile,writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {startQA,save,evidenceState,docs,project,sha,pause} from './qa-delta6.mjs';

const qa=await startQA('interactions');
const {page,click,intent,wait,settle,sync,answer}=qa;
const checks={},comparisons=[],screenshots=[];
let baseline,clockPaused=false;
async function screenshot(name,p=page,settled=false){
 await p.bringToFront();
 if(!clockPaused)await p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
 const file=name+'-delta6.png';await p.screenshot({path:join(docs,file),animations:settled?'disabled':'allow'});
 screenshots.push({file,sha256:sha(await readFile(join(docs,file)))});return file;
}
async function idleVisual(p=page){
 await p.bringToFront();
 await p.waitForFunction(()=>[...document.querySelectorAll('img')].every(i=>i.complete));
 await p.evaluate(()=>document.fonts.ready);await pause(1100);
 await p.waitForFunction(()=>document.getAnimations().every(a=>a.playState!=='running'));
 await p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
}
async function layout(p){
 return p.evaluate(()=>{
  const selectors=['.home','.hero-copy','.topbar','.work','.rail','.stage','.deck','.position-card','.loop-view','.loop-modebar','.loop-main','.panorama-rail','.panorama-plane','.review-target','.panorama-target','.review-count','.loop-actionbar','.adjust-console','.adjust-frame','.adjust-comparison','.recheck-rate-card','.recheck-verdict','.report-page','.report-conclusion','.report-rounds','.report-log-section','.dialog'];
  const result={};
  for(const selector of selectors)result[selector]=[...document.querySelectorAll(selector)].map(el=>{
   const r=el.getBoundingClientRect(),s=getComputedStyle(el);
   return {rect:[r.x,r.y,r.width,r.height].map(v=>Math.round(v*1000)/1000),color:s.color,background:s.backgroundColor,font:s.font,border:s.border,text:el.textContent.replace(/\d{2}:\d{2}:\d{2}/g,'<clock>')};
  });
  return result;
 });
}
async function compare(label,rootSelector){
 await sync();const current=await qa.state();const route=await page.evaluate(()=>document.querySelector('mcv-shell').route);
 await baseline.goto(qa.base+'/?delta6Baseline='+label+'#'+route);
 await baseline.waitForFunction(revision=>document.querySelector('mcv-shell')?.state?.revision>=revision,current.revision);
 await baseline.locator('mcv-shell').evaluate((shell,id)=>shell.navigate(id),route);
 // Give both implementations the same fresh-document rasterization conditions.
 await page.goto(qa.base+'/?delta6Current='+label+'#'+route);
 await page.waitForFunction(revision=>document.querySelector('mcv-shell')?.state?.revision>=revision,current.revision);
 await page.locator('mcv-shell').evaluate((shell,id)=>shell.navigate(id),route);
 await baseline.locator(rootSelector).waitFor();await idleVisual();await idleVisual(baseline);
 const a=await layout(baseline),b=await layout(page);assert.deepEqual(b,a,label+' settled layout / styles / copy');
 const files={before:await screenshot(label+'-baseline',baseline,true),after:await screenshot(label,page,true)};
 const regions=p=>p.evaluate(()=>[...document.querySelectorAll('button:disabled,.topbar time,.topbar .connection')].map(el=>{const r=el.getBoundingClientRect();return {kind:el.matches('button')?'disabled-opacity-42-to-55':'live-clock-and-adjacent-auto-margin',rect:[r.x,r.y,r.width,r.height]}}));
 const exceptions=[...await regions(page),...await regions(baseline)];
 // Isolate the one approved static change, instead of masking arbitrary card edges.
 // The real after screenshot above always uses 55%. This diagnostic control uses 42%.
 files.opacityControl=files.after;
 const baseOpacities=await baseline.locator('button:disabled').evaluateAll(nodes=>nodes.map(el=>getComputedStyle(el).opacity));
 if(baseOpacities.length){
  assert.equal(await page.locator('button:disabled').count(),baseOpacities.length);
  const prior=await page.locator('button:disabled').evaluateAll((nodes,values)=>nodes.map((el,i)=>{const old=el.getAttribute('style');el.style.setProperty('opacity',values[i],'important');return old}),baseOpacities);
  await page.waitForFunction(values=>[...document.querySelectorAll('button:disabled')].every((el,i)=>getComputedStyle(el).opacity===values[i]),baseOpacities);
  files.opacityControl=await screenshot(label+'-opacity-control',page,true);
  exceptions.push(...await regions(page));
  await page.locator('button:disabled').evaluateAll((nodes,values)=>nodes.forEach((el,i)=>{if(values[i]===null)el.removeAttribute('style');else el.setAttribute('style',values[i])}),prior);
  await page.waitForFunction(()=>[...document.querySelectorAll('button:disabled')].every(el=>getComputedStyle(el).opacity==='0.55'));
 }
 comparisons.push({label,route,layoutEqual:true,layout:a,files,baselineDisabledOpacities:baseOpacities,allowedPixelRegions:exceptions});
 console.log('paired '+label);
}
async function nav(id){await page.locator('mcv-shell').evaluate((s,id)=>s.navigate(id),id);await page.waitForFunction(id=>document.querySelector('mcv-shell').route===id,id)}
try{
 const oldAssets=new Map();
 for(const file of ['index.html','tokens.css','styles.css','app.js','components.js','pages.js','adjust.js','loop.js'])oldAssets.set('/'+file,execFileSync('git',['show','ca67322:MicroCleaningVision/webui/'+file],{cwd:project}));
 baseline=await page.context().newPage();
 baseline.on('pageerror',e=>qa.pageErrors.push('baseline: '+e.message));
 await baseline.route('**/*',route=>{
  const path=new URL(route.request().url()).pathname,body=oldAssets.get(path);
  return body?route.fulfill({status:200,body,contentType:path.endsWith('.css')?'text/css':path.endsWith('.js')?'text/javascript':'text/html'}):route.continue();
 });
 await nav('home');await compare('cover-1920x1080','.home');
 // Visual-only 2s hold and full 4s PIN threshold, with a real mouse and fake clock.
 let box=await page.locator('.home [data-logo]').boundingBox();
 await page.mouse.move(box.x+box.width/2,box.y+box.height/2);await page.mouse.down();await pause(2000);
 checks.holdMid=await page.locator('.d6-hold-ring circle').evaluate(el=>({offset:getComputedStyle(el).strokeDashoffset,visible:getComputedStyle(el.parentElement).opacity}));
 assert.equal(checks.holdMid.visible,'1');assert.ok(parseFloat(checks.holdMid.offset)>0&&parseFloat(checks.holdMid.offset)<1,JSON.stringify(checks.holdMid));
 await screenshot('cover-hold-mid-1920x1080');await page.mouse.up();await pause(2700);
 assert.equal(await page.locator('mcv-pin').count(),0);
 await nav('work');await idleVisual();await page.clock.install();await page.clock.pauseAt(new Date(Date.now()+10000));clockPaused=true;
 box=await page.locator('.topbar [data-logo]').boundingBox();await page.mouse.move(box.x+box.width/2,box.y+box.height/2);await page.mouse.down();
 await page.clock.runFor(3999);assert.equal(await page.locator('mcv-pin').count(),0);await page.clock.runFor(1);
 await page.locator('mcv-pin').waitFor();await pause(100);await screenshot('pin-enter-1920x1080');
 checks.pinEntry=await page.locator('.dialog').evaluate(el=>({opacity:getComputedStyle(el).opacity,transform:getComputedStyle(el).transform}));
 await page.mouse.up();await page.clock.runFor(500);await page.clock.resume();clockPaused=false;
 await click('overlay.close');await pause(300);assert.equal(await page.locator('#modal .overlay').count(),0);
 await compare('work-rest-1920x1080','.work');
 // Delay only delivery of the real response: pending survives SSE-driven remounts.
 await page.route('**/api/intents',async route=>{if(route.request().postDataJSON().intent!=='camera.open')return route.continue();const response=await route.fetch();await pause(500);await route.fulfill({response})});
 await page.locator('.scene-empty [data-action="camera.open"]').click();
 await page.locator('[data-action="camera.open"][aria-busy="true"]').first().waitFor();
 checks.loading=await page.locator('[data-action="camera.open"][aria-busy="true"]').evaluateAll(nodes=>nodes.map(n=>({disabled:n.disabled,spinner:!!n.querySelector('.d6-spinner')})));
 assert.ok(checks.loading.every(n=>n.disabled&&n.spinner));await screenshot('button-pending-1920x1080');
 await page.waitForFunction(()=>!document.querySelector('[aria-busy="true"]'));await page.unroute('**/api/intents');
 await click('detect');await wait(s=>s.phase==='review'&&!s.busy);await sync();
 await page.locator('.review-target[data-target-id="T4"]').click();await wait(s=>!s.targets.find(t=>t.id==='T4').included);await sync();
 await idleVisual();checks.reviewCount=await page.locator('.review-count').innerText();assert.ok(checks.reviewCount.includes('4 / 5'));
 await compare('panorama-review-1920x1080','.panorama-review-view');
 await intent('zero');await answer();await settle();await nav('work');await click('adjust.enter');await wait(s=>s.adjustment?.active);await click('arm');await wait(s=>s.armed&&!s.busy);await sync();
 await page.locator('.adjust-view').waitFor();
 const direction=page.locator('#adjust-pad [data-action="jog"]').filter({has:page.locator('strong', {hasText:'X＋'})});
 await direction.waitFor();
 await direction.hover();await page.mouse.down();await pause(700);await page.mouse.up();
 await wait(s=>!!s.confirmation);await sync();
 // Holding cannot manufacture a second arm or bypass the existing motion confirmation.
 const jogBefore=qa.intents.filter(i=>i.name==='jog').length;
 assert.equal(jogBefore,1);await answer();let s=await settle();await sync();
 assert.equal(s.adjustment.delta_steps.x,160);assert.equal(s.armed,false);
 checks.repeatSafety={heldMs:700,jogIntents:jogBefore,deltaSteps:s.adjustment.delta_steps,armedAfter:s.armed,confirmationRequired:true,automaticRearm:false};
 await compare('adjust-align-1920x1080','.adjust-view');await click('adjust.next');await wait(s=>s.adjustment?.step==='confirm');await compare('adjust-confirm-1920x1080','.adjust-view');
 await click('adjust.commit');s=await wait(s=>!s.adjustment);assert.equal(s.position.x_steps,160);await nav('review');
 await click('clean');await answer();s=await wait(s=>s.phase==='recheck_decision'&&!s.busy);await sync();await idleVisual();
 checks.recheck=await page.locator('.recheck-view').evaluate(root=>({mean:root.querySelector('.recheck-rate').textContent,rows:[...root.querySelectorAll('.recheck-verdict')].map(el=>({id:el.dataset.targetId,text:el.textContent,opacity:getComputedStyle(el).opacity,transform:getComputedStyle(el).transform,delay:getComputedStyle(el).animationDelay,rate:Number(el.dataset.rate)}))}));
 assert.equal(checks.recheck.mean,s.recheck.mean_rate_display+'%');assert.deepEqual(checks.recheck.rows.map(r=>r.rate),s.recheck.per_target.map(t=>t.rate_display));
 assert.ok(checks.recheck.rows.every(r=>r.opacity==='1'&&['none','matrix(1, 0, 0, 1, 0, 0)'].includes(r.transform)),JSON.stringify(checks.recheck));
 await compare('recheck-1920x1080','.recheck-view');
 await click('recheck.finish');s=await wait(s=>s.phase==='done'&&!s.busy);await compare('report-1920x1080','.report-page');
 checks.reportFallback={collapsibleRounds:false,implementation:'220ms entry fade and landing on report rounds and log sections'};
 // Reduced motion uses an exact value immediately and opacity-only animations.
 await page.emulateMedia({reducedMotion:'reduce'});await nav('work');
 checks.reduced=await page.locator('#content > *').evaluate(el=>({duration:getComputedStyle(el).animationDuration,transform:getComputedStyle(el).transform}));
 assert.deepEqual(checks.reduced,{duration:'0.15s',transform:'none'});
 await pause(180);checks.reduced.settled=await page.locator('#content > *').evaluate(el=>({opacity:getComputedStyle(el).opacity,transform:getComputedStyle(el).transform}));
 assert.deepEqual(checks.reduced.settled,{opacity:'1',transform:'none'});
 assert.deepEqual(qa.pageErrors,[]);assert.ok(!qa.intents.some(i=>i.name.startsWith('maintenance.')));
 await save('interactions-delta6.json',{...qa.metadata,checks,comparisons,screenshots,pageErrors:qa.pageErrors,intents:qa.intents});
 console.log(JSON.stringify({result:'PASS',comparisons:comparisons.length,screenshots:screenshots.length,checks,pageErrors:qa.pageErrors},null,2));
}finally{await baseline?.close();await qa.close()}
