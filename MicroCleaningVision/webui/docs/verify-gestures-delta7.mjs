// Headless browser + local Mock bridge only. Stop at the PIN keypad; never unlock it.
import assert from 'node:assert/strict';
import {startQA,save,pause,sha,docs} from './qa-delta7.mjs';
import {readFile} from 'node:fs/promises';
import {join} from 'node:path';

const qa=await startQA('gesture-guards');
const {page,click,wait,sync,answer,capture}=qa;
const checks={history:[],scrolling:[]};
const cdp=await page.context().newCDPSession(page);
async function snapshot(){return page.evaluate(()=>({route:document.querySelector('mcv-shell').route,hash:location.hash,url:location.href,length:history.length}))}
async function nav(id){
 const node=page.locator('button[data-action="nav"]').filter({visible:true});
 const buttons=await node.all();
 const selected=[];
 for(const button of buttons)if(JSON.parse(await button.getAttribute('data-args')).id===id)selected.push(button);
 assert.ok(selected.length,`visible navigation to ${id}`);await selected[0].click();
 await page.waitForFunction(id=>document.querySelector('mcv-shell').route===id,id);
}
async function backGuard(label,count=3){
 const before=await snapshot();
 for(let i=0;i<count;i++){
  // Install the observer before traversal; a timeout must fail, not masquerade as a pass.
  await page.evaluate(()=>{window.delta7Pops=0;window.addEventListener('popstate',()=>window.delta7Pops++,{once:true});history.back()});
  await page.waitForFunction(()=>window.delta7Pops===1);
  await pause(80);const after=await snapshot();
  assert.deepEqual(after,before,`${label}: real history.back must retain URL/view/history depth`);
 }
 const after=await snapshot();assert.equal(after.route,before.route);assert.equal(after.url,before.url);
 checks.history.push({label,realBackCount:count,popstateObserved:true,before,after});
}
async function touchScroll(selector,label){
 await cdp.send('Emulation.setTouchEmulationEnabled',{enabled:true});
 const el=page.locator(selector).first();await el.waitFor();
 await el.evaluate(node=>node.scrollTop=0);
 const before=await el.evaluate(node=>{const s=getComputedStyle(node);return {scrollTop:node.scrollTop,clientHeight:node.clientHeight,scrollHeight:node.scrollHeight,touchAction:s.touchAction,overscroll:s.overscrollBehavior}});
 assert.equal(before.touchAction,'pan-y');assert.equal(before.overscroll,'none');
 console.log(JSON.stringify({scrollProbe:label,...before}));
 assert.ok(before.scrollHeight>before.clientHeight+50,`${label}: real content must overflow`);
 const box=await el.boundingBox();
 const x=box.x+box.width*.6,y=box.y+Math.min(box.height-25,360),distance=Math.min(220,box.height-70);
 await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x,y}]});
 for(let i=1;i<=12;i++){
  await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x,y:y-distance*i/12}]});await pause(20);
 }
 await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await pause(250);
 const after=await el.evaluate(node=>node.scrollTop);
 assert.ok(after>before.scrollTop+20,`${label}: native touch drag must scroll content`);
 checks.scrolling.push({label,selector,before,afterScrollTop:after,input:'CDP Input.dispatchTouchEvent',physicalTouchscreen:false});
}

try{
 // Real user interaction enables history traversal in Chromium.
 await page.locator('.topbar time').click();
 const initial=await snapshot();
 assert.equal(initial.route,'work');
 await backGuard('work');
 await nav('report');assert.equal((await snapshot()).length,initial.length);
 await backGuard('empty report');
 await nav('home');assert.equal((await snapshot()).length,initial.length);
 await backGuard('home');
 await page.locator('.home').click({position:{x:30,y:30}});
 await page.waitForFunction(()=>document.querySelector('mcv-shell').route==='work');
 assert.equal((await snapshot()).length,initial.length);
 checks.internalNavigation={routes:['work','report','home','work'],historyDepth:initial.length,unchanged:true};
 checks.css=await page.evaluate(()=>({html:getComputedStyle(document.documentElement).overscrollBehavior,body:getComputedStyle(document.body).overscrollBehavior,root:getComputedStyle(document.querySelector('mcv-shell')).touchAction}));
 assert.deepEqual(checks.css,{html:'none',body:'none',root:'none'});
 checks.contextMenu=await page.locator('.topbar [data-logo]').evaluate(node=>{const e=new MouseEvent('contextmenu',{bubbles:true,cancelable:true});node.dispatchEvent(e);return {defaultPrevented:e.defaultPrevented}});
 assert.equal(checks.contextMenu.defaultPrevented,true);
 await capture('.work',1920,1080,'gesture-work-1920x1080-delta7.png');

 await page.setViewportSize({width:1024,height:600});
 await touchScroll('.rail','work left rail');
 await click('camera.open');await click('detect');
 await wait(s=>s.phase==='review'&&!s.busy);await sync();
 assert.equal((await snapshot()).route,'review');
 await backGuard('automatic panorama review');
 await page.setViewportSize({width:1024,height:480});
 await touchScroll('.panorama-rail','panorama left rail');
 await click('clean');await answer();await wait(s=>s.phase==='recheck_decision'&&!s.busy);await sync();
 await backGuard('automatic recheck decision');
 await click('logs');await touchScroll('.drawer','log drawer');await click('logs');
 await click('recheck.finish');await wait(s=>s.phase==='done'&&!s.busy);await sync();
 await nav('report');await page.locator('.report-page').waitFor();
 await touchScroll('.report-page','completed report');
 await backGuard('completed report');

 await page.setViewportSize({width:1920,height:1080});await nav('work');
 // Fake only the clock. Existing pointer handlers and the 4000ms timer execute unchanged.
 await page.clock.install();
 await page.clock.pauseAt(new Date(Date.now()+10000));
 const logo=await page.locator('.topbar [data-logo]').boundingBox();
 await page.mouse.move(logo.x+logo.width/2,logo.y+logo.height/2);await page.mouse.down();
 await page.clock.runFor(3999);assert.equal(await page.locator('#modal mcv-pin').count(),0);
 await page.clock.runFor(1);await page.locator('#modal mcv-pin .pin-keys').waitFor();await page.mouse.up();
 assert.equal(await page.locator('#modal input').getAttribute('type'),'password');
 assert.equal(await page.locator('#modal input').inputValue(),'');
 checks.longPress={at3999ms:'no keypad',at4000ms:'PIN keypad visible',buttons:await page.locator('#modal .pin-keys button').count(),pinSubmitted:false,maintenanceMenuOpened:false};
 assert.equal(checks.longPress.buttons,12);
 assert.deepEqual(qa.pageErrors,[]);
 assert.ok(!qa.intents.some(i=>i.name.startsWith('maintenance.')),'QA must stop before PIN validation/maintenance');
 const screenshot=qa.captures[0];assert.equal(screenshot.sha256,sha(await readFile(join(docs,screenshot.file))));
 const output={...qa.metadata,checks,captures:qa.captures,pageErrors:qa.pageErrors,intents:qa.intents};
 await save('lifecycle-delta7.json',output);
 console.log(JSON.stringify({result:'PASS',evidence:output.evidence,physical_effect_verified:false,headless:true,browser:output.browser,checks,captures:qa.captures,pageErrors:qa.pageErrors},null,2));
}finally{await qa.close()}
