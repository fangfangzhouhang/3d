// Actual Edge, actual Mock bridge and the standard-library pull client.
// Failed attempts and raw runtime files stay outside the repository.
import test from 'node:test';
import assert from 'node:assert/strict';
import {execFile} from 'node:child_process';
import {readFile,writeFile,mkdir} from 'node:fs/promises';
import {join} from 'node:path';
import {startQA,pause,project,external,sha,productSources} from './qa-delta11.mjs';

test('Delta 11 report upload follows persisted local / queued / uploaded states',{timeout:180000},async()=>{
 const qa=await startQA('dataset-upload'),{page}=qa,checks={},requests=[];
 const log=[],results=join(external,'dataset-upload-ui-delta11.json');
 page.on('request',request=>{if(new URL(request.url()).pathname==='/api/dataset/request-upload')requests.push(request.method())});
 const control=()=>page.locator('mcv-dataset-upload');
 const button=()=>control().getByRole('button',{name:'上传到云',exact:true});
 async function expectState(state,label,disabled){
  await page.waitForFunction(state=>document.querySelector('mcv-dataset-upload')?.dataset.state===state,state);
  assert.equal(await button().isDisabled(),disabled);assert.equal(await control().locator('[role="status"]').innerText(),label);
 }
 async function status(){const r=await fetch(qa.base+'/api/dataset/status?run_id='+encodeURIComponent(checks.runId));assert.equal(r.status,200);return r.json()}
 async function capture(state){
  await control().scrollIntoViewIfNeeded();await page.locator('.report-page').evaluate(node=>node.scrollTop=node.scrollHeight);await pause(500);
  const statusBox=await control().locator('[role="status"]').boundingBox();assert.ok(statusBox&&statusBox.y>=0&&statusBox.y+statusBox.height<=1080,'formal capture must include the status line');
  const file=await qa.capture('report-upload-'+state+'-1920x1080-delta11.png',{formal:true});
  return {state,file,sha256:sha(await readFile(file)),status:await status()};
 }
 async function nativePan(){
  await button().scrollIntoViewIfNeeded();await pause(100);
  const box=await button().boundingBox(),before=await page.locator('.report-page').evaluate(node=>node.scrollTop);
  const x=box.x+box.width/2,y=box.y+box.height/2,endY=Math.min(1060,y+85),count=requests.length;
  assert.ok(endY-y>20,'upload button needs enough visible room for the native pan');
  const cdp=await qa.context.newCDPSession(page);
  try{
   await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x,y,id:1,radiusX:5,radiusY:5}]});
   for(let i=1;i<=8;i++){await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x,y:y+(endY-y)*i/8,id:1,radiusX:5,radiusY:5}]});await pause(25)}
   await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await pause(400);
  }finally{await cdp.detach()}
  const after=await page.locator('.report-page').evaluate(node=>node.scrollTop);
  assert.ok(before-after>10,JSON.stringify({before,after}));assert.equal(requests.length,count);assert.equal((await status()).state,'local');
  return {before,after,requestCountBefore:count,requestCountAfter:requests.length,nativeScroll:true};
 }
 try{
  await qa.intent('camera.open');await qa.intent('detect');await qa.wait(s=>s.phase==='review'&&!s.busy);
  await qa.intent('clean');await qa.answer();await qa.wait(s=>s.phase==='recheck_decision'&&!s.busy);
  await qa.intent('recheck.finish');const done=await qa.wait(s=>s.phase==='done'&&!s.busy);
  checks.runId=done.report.run_id;assert.ok(checks.runId);await qa.navigate('report');
  await expectState('local','未上传',false);checks.captures=[await capture('local')];
  assert.equal(await control().locator('button').count(),1);assert.equal(await control().locator('[role="status"]').count(),1);
  assert.equal(await control().locator('[data-action]').count(),0,'dataset upload must never route to a treatment or engine intent');
  checks.nativePan=await nativePan();
  await button().scrollIntoViewIfNeeded();const before=requests.length;
  await button().dispatchEvent('pointerdown',{pointerId:71,clientX:200,clientY:200,button:0});
  await button().dispatchEvent('pointermove',{pointerId:71,clientX:220,clientY:200});
  await button().dispatchEvent('click',{detail:1});
  await button().dispatchEvent('pointerdown',{pointerId:72,clientX:200,clientY:200,button:0});
  await button().dispatchEvent('pointercancel',{pointerId:72});await button().dispatchEvent('click',{detail:1});
  await pause(100);assert.equal(requests.length,before);checks.movedAndCancelledClicksSuppressed=true;
  // A rejected request cannot optimistically mark the package queued.
  await page.route('**/api/dataset/request-upload',route=>route.fulfill({status:409,contentType:'application/json',body:JSON.stringify({error:'QA_REJECTED',message:'本次上传请求被拒绝'})}));
  await button().click();await page.getByRole('status').filter({hasText:'本次上传请求被拒绝'}).waitFor();
  assert.equal((await status()).state,'local');await page.unroute('**/api/dataset/request-upload');
  await expectState('local','未上传',false);checks.rejectionNotQueued=true;
  await pause(4200);await button().scrollIntoViewIfNeeded();
  // Keyboard activation follows the same endpoint and survives a preceding pan.
  await button().focus();await page.keyboard.press('Enter');await expectState('queued','等待上传',true);
  checks.captures.push(await capture('queued'));
  await qa.navigate('work');await qa.navigate('report');await expectState('queued','等待上传',true);
  await page.reload();await page.waitForFunction(()=>document.querySelector('mcv-shell')?.state?.report?.run_id);await expectState('queued','等待上传',true);
  checks.queuedRecoveredAfterReentryAndReload=true;
  const dest=join(qa.output,'dataset-destination');await mkdir(dest,{recursive:true});
  const pull=await new Promise((resolve,reject)=>execFile(qa.python,['-B',join(project,'tools/dataset_pull.py'),'--bridge',qa.base,'--dest',dest,'--once'],{cwd:project,env:{...process.env,PYTHONUTF8:'1'},windowsHide:true},(error,stdout,stderr)=>{
   log.push(stdout,stderr);if(error)reject(Error('dataset_pull failed: '+stdout+stderr));else resolve({exitCode:0,stdout,stderr});
  }));
  checks.pull={...pull,dest};await expectState('uploaded','已上传到云',true);checks.captures.push(await capture('uploaded'));
  await page.reload();await expectState('uploaded','已上传到云',true);checks.uploadedRecoveredAfterReload=true;
  const final=await status();assert.equal(final.state,'uploaded');assert.equal(final.remote_path,join(dest,checks.runId));
  checks.noExtraPermanentCopy=await control().innerText();assert.equal(checks.noExtraPermanentCopy,'上传到云\n\n已上传到云');
  assert.deepEqual(qa.pageErrors,[]);const sourcesAfter=await productSources();assert.deepEqual(sourcesAfter,qa.metadata.sourceFiles,'Product sources changed during UI evidence');
  await writeFile(results,JSON.stringify({status:'PASS',...qa.metadata,checks,sourceIntegrity:{before:qa.metadata.sourceFiles,after:sourcesAfter,unchanged:true},uploadRequests:requests.length,pageErrors:qa.pageErrors},null,2)+'\n');
  console.log('Delta 11 report upload PASS: three persisted states, native pan, cancelled drag, request rejection, keyboard activation, real pull and refresh recovery');
 }catch(error){
  await writeFile(results,JSON.stringify({status:'FAIL',checks,uploadRequests:requests.length,error:{message:error.message,stack:error.stack},pageErrors:qa.pageErrors},null,2)+'\n');throw error;
 }finally{await writeFile(join(qa.output,'dataset-pull-ui.log'),log.join(''));await qa.close()}
});
