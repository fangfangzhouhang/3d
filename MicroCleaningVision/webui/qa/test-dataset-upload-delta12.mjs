// Actual Edge + Mock bridge receipts for formal evidence; explicit route/clock
// doubles below exercise time and transport errors without waiting 90 seconds.
import test from 'node:test';
import assert from 'node:assert/strict';
import {execFile} from 'node:child_process';
import {readFile,writeFile,mkdir} from 'node:fs/promises';
import {join} from 'node:path';
import {startQA,pause,project,external,sha,productSources} from './qa-delta12.mjs';

export const datasetSlipAuditSelectors=['[data-dataset-confirm]','[data-dataset-cancel]','[data-dataset-done]'];
const dest='D:\\ShareCache\\孙佳俊\\数据集\\触摸屏';

async function report(qa){
 await qa.intent('camera.open');await qa.intent('detect');await qa.wait(s=>s.phase==='review'&&!s.busy);
 await qa.intent('clean');await qa.answer();await qa.wait(s=>s.phase==='recheck_decision'&&!s.busy);
 await qa.intent('recheck.finish');const s=await qa.wait(s=>s.phase==='done'&&!s.busy);
 await qa.navigate('report');return s.report.run_id;
}
async function suppressPanClick(page,selector){
 const element=page.locator(selector).filter({visible:true});
 await element.dispatchEvent('pointerdown',{pointerId:71,clientX:200,clientY:200,button:0});
 await element.dispatchEvent('pointermove',{pointerId:71,clientX:230,clientY:200});
 await element.dispatchEvent('click',{detail:1});
 await element.dispatchEvent('pointerdown',{pointerId:72,clientX:200,clientY:200,button:0});
 await element.dispatchEvent('pointercancel',{pointerId:72});
 await element.dispatchEvent('click',{detail:1});
}
async function nativePan(qa,selector){
 const box=await qa.page.locator(selector).filter({visible:true}).boundingBox();assert.ok(box);
 const x=box.x+box.width/2,y=box.y+box.height/2,cdp=await qa.context.newCDPSession(qa.page);
 try{
  await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x,y,id:1,radiusX:5,radiusY:5}]});
  for(let i=1;i<=8;i++)await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x,y:y-70*i/8,id:1,radiusX:5,radiusY:5}]});
  await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
 }finally{await cdp.detach()}
 await pause(100);
}

test('Delta 12 real bridge: confirm/cancel, queued, actual pull receipt and four formal captures',{timeout:180000},async()=>{
 const qa=await startQA('dataset-upload-real'),{page}=qa,checks={},posts=[];let tokenStubPosts=0;
 const result=join(external,'dataset-upload-real-delta12.json');await mkdir(external,{recursive:true});
 const control=()=>page.locator('mcv-dataset-upload'),main=()=>control().locator('[data-dataset-upload]');
 const dialog=kind=>control().locator('[data-dataset-dialog="'+kind+'"]');
 page.on('request',r=>{if(new URL(r.url()).pathname==='/api/dataset/request-upload'){if(r.headers()['x-mcv-token']==='QA-rotated-token')tokenStubPosts++;else posts.push(r.postDataJSON())}});
 async function modalAndInert(kind){
  assert.equal(await dialog(kind).evaluate(n=>n.matches(':modal')),true,'SSE must retain the native modal top layer');
  const logs=await page.locator('#header [data-action="logs"]').boundingBox();assert.ok(logs);
  await page.mouse.click(logs.x+logs.width/2,logs.y+logs.height/2);
  assert.equal(await page.locator('.drawer').count(),0,'background controls must stay inert while an upload dialog is open');
  assert.equal(await dialog(kind).isVisible(),true);
 }
 async function status(){const r=await fetch(qa.base+'/api/dataset/status?run_id='+encodeURIComponent(checks.runId));assert.equal(r.status,200);return r.json()}
 async function expectState(state,label){
  await page.waitForFunction(state=>document.querySelector('mcv-dataset-upload')?.dataset.state===state,state);
  assert.equal(await main().innerText(),label);
 }
 async function capture(kind){
  if(kind==='local'||kind==='uploading'){
   await main().scrollIntoViewIfNeeded();await page.locator('.report-page').evaluate(n=>n.scrollTop=n.scrollHeight);await pause(200);
   const box=await control().locator('[role="status"]').boundingBox();assert.ok(box&&box.y>=0&&box.y+box.height<=1080);
  }
  const file=await qa.capture('report-upload-'+kind+'-1920x1080-delta12.png',{formal:true});
  return {kind,file,sha256:sha(await readFile(file)),bridgeStatus:await status()};
 }
 try{
  checks.runId=await report(qa);await expectState('local','上传到云');assert.equal(await main().isEnabled(),true);
  checks.captures=[await capture('local')];
  await suppressPanClick(page,'[data-dataset-upload]');assert.equal(await dialog('confirm').isVisible(),false);assert.equal(posts.length,0);
  await main().click();await dialog('confirm').waitFor({state:'visible'});
  await modalAndInert('confirm');
  const initial=await status();
  assert.equal(await control().locator('[data-dataset-destination]').innerText(),initial.dest_label.replace(/\\$/,'')+'\\'+checks.runId);
  assert.match(await control().locator('[data-dataset-package]').innerText(),new RegExp('共 '+initial.file_count+' 个文件'));
  checks.captures.push(await capture('confirm'));
  await qa.unlockGallery();await qa.sync();await modalAndInert('confirm');checks.confirmSurvivesSSE=true;
  for(const selector of datasetSlipAuditSelectors.slice(0,2)){
   const button=control().locator(selector),box=await button.boundingBox();assert.ok(box.width>=44&&box.height>=44);
   const touch=await button.evaluate(n=>getComputedStyle(n).touchAction);assert.notEqual(touch,'none');
   await suppressPanClick(page,selector);await nativePan(qa,selector);assert.equal(await dialog('confirm').isVisible(),true);assert.equal(posts.length,0);
  }
  await page.mouse.click(5,5);await page.keyboard.press('Escape');assert.equal(await dialog('confirm').isVisible(),true);
  await control().locator('[data-dataset-cancel]').click();await dialog('confirm').waitFor({state:'hidden'});
  assert.equal(posts.length,0);assert.equal((await status()).state,'local');checks.cancelSendsNoRequest=true;
  // Explicit frontend-only token rotation double. A real bridge restart resets
  // the runtime report, so do not describe this as a physical restart test.
  await main().click();
  await page.evaluate(()=>{const shell=document.querySelector('mcv-shell');window.__delta12OriginalState=shell.state;document.querySelector('mcv-dataset-upload').__delta12Retained=true;shell.accept({...shell.state,csrf_token:'QA-rotated-token'})});
  assert.equal(await control().evaluate(n=>n.__delta12Retained),true);await modalAndInert('confirm');
  await page.route('**/api/dataset/request-upload',route=>route.fulfill({status:409,contentType:'application/json',body:JSON.stringify({error:'QA_TOKEN_DOUBLE',message:'受控Token测试拒绝'})}));
  await control().locator('[data-dataset-confirm]').click();
  await control().locator('[role="status"]').filter({hasText:'受控Token测试拒绝'}).waitFor();assert.equal(tokenStubPosts,1);assert.equal(posts.length,0);
  await page.unroute('**/api/dataset/request-upload');
  await page.evaluate(()=>{document.querySelector('mcv-shell').accept(window.__delta12OriginalState);delete window.__delta12OriginalState});
  await page.waitForFunction(()=>document.querySelector('mcv-dataset-upload')?.requestError==='');
  checks.tokenRotationStub={evidence:'controlled_same_run_shell_state_and_rejected_post',retainedComponent:true,refreshedTokenSent:true,realUploadRequests:0};
  await main().click();await control().locator('[data-dataset-confirm]').click();
  await expectState('queued','上传中…');assert.equal(await main().isDisabled(),true);
  assert.equal(await control().locator('[role="status"]').innerText(),'正在上传到游戏本…');assert.equal(posts.length,1);
  assert.deepEqual(posts[0],{run_id:checks.runId});checks.captures.push(await capture('uploading'));
  // Re-entering queued is still an actual persisted bridge state.
  await qa.navigate('work');await qa.navigate('report');await expectState('queued','上传中…');
  const destination=join(qa.output,'dataset-destination');await mkdir(destination,{recursive:true});
  const pull=await new Promise((resolve,reject)=>execFile(qa.python,['-B',join(project,'tools/dataset_pull.py'),'--bridge',qa.base,'--dest',destination,'--once'],{cwd:project,env:{...process.env,PYTHONUTF8:'1'},windowsHide:true},(error,stdout,stderr)=>error?reject(Error(stdout+stderr)):resolve({stdout,stderr,exitCode:0})));
  await dialog('success').waitFor({state:'visible'});assert.match(await dialog('success').innerText(),/上传成功/);
  await modalAndInert('success');
  const final=await status();assert.equal(final.state,'uploaded');assert.equal(final.remote_path,join(destination,checks.runId));
  assert.equal(await control().locator('[data-dataset-remote-path]').innerText(),final.remote_path);
  checks.captures.push(await capture('success'));checks.pull={...pull,destination,remotePath:final.remote_path};
  await qa.unlockGallery();await qa.sync();await modalAndInert('success');checks.successSurvivesSSE=true;
  await suppressPanClick(page,'[data-dataset-done]');await nativePan(qa,'[data-dataset-done]');
  await page.mouse.click(5,5);await page.keyboard.press('Escape');assert.equal(await dialog('success').isVisible(),true);
  const doneBox=await control().locator('[data-dataset-done]').boundingBox();assert.ok(doneBox.width>=44&&doneBox.height>=44);
  await control().locator('[data-dataset-done]').click();await dialog('success').waitFor({state:'hidden'});
  await expectState('uploaded','已上传到云');assert.equal(await main().isDisabled(),true);checks.explicitDismissOnly=true;
  await page.reload();await expectState('uploaded','已上传到云');assert.equal(await dialog('success').isVisible(),false);checks.refreshRestoresTerminal=true;
  assert.deepEqual(qa.pageErrors,[]);assert.deepEqual(await productSources(),qa.metadata.sourceFiles);
  await writeFile(result,JSON.stringify({status:'PASS',...qa.metadata,checks,slipAuditSelectors:datasetSlipAuditSelectors,posts,pageErrors:qa.pageErrors},null,2)+'\n');
 }catch(error){await writeFile(result,JSON.stringify({status:'FAIL',checks,error:{message:error.message,stack:error.stack},posts,pageErrors:qa.pageErrors},null,2)+'\n');throw error}
 finally{await qa.close()}
});

test('Delta 12 controlled clock/transport: 2s then 5s, retries, status-only success and lifecycle isolation',{timeout:90000},async()=>{
 const qa=await startQA('dataset-upload-controlled'),{page}=qa,checks={},requests=[],posts=[];
 await mkdir(external,{recursive:true});const result=join(external,'dataset-upload-controlled-delta12.json');
 const runId='QA-delta12-controlled';
 let value={run_id:runId,state:'local',zip_bytes:266240,file_count:7,dest_label:dest,queued_at:null,remote_path:null};
 let mode='normal',postValue=null,holdPost=false;const heldPosts=[];
 const control=()=>page.locator('#qa-dataset'),main=()=>control().locator('[data-dataset-upload]');
 async function fixture(id=runId){
  await page.evaluate(({id})=>{document.querySelector('#qa-dataset')?.remove();const el=document.createElement('mcv-dataset-upload');el.id='qa-dataset';el.style.cssText='position:fixed;inset:120px 40px auto;z-index:500;background:white;padding:20px';el.data={runId:id,csrfToken:'qa-token'};document.body.append(el)},{id});
 }
 async function flush(){await page.evaluate(()=>Promise.resolve());await pause(60)}
 async function tick(ms){await page.clock.runFor(ms);await flush()}
 async function confirm(){await main().click();await control().locator('[data-dataset-confirm]').click();await flush()}
 try{
  await qa.navigate('home');
  await page.route('**/api/dataset/status?*',async route=>{
   requests.push({runId:new URL(route.request().url()).searchParams.get('run_id'),time:await page.evaluate(()=>Date.now()),mode});
   if(mode==='network')return route.abort('connectionrefused');
   return route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(mode==='wrong-id'?{...value,run_id:'other-run'}:value)});
  });
  await page.route('**/api/dataset/request-upload',route=>{
   posts.push(route.request().postDataJSON());
   if(holdPost){heldPosts.push(route);return}
   return route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(postValue||{run_id:runId,state:'queued',queued_at:value.queued_at})});
  });
  await page.clock.install({time:new Date('2026-11-14T00:00:00Z')});await page.clock.pauseAt(new Date('2026-11-14T00:00:00.100Z'));
  mode='network';await fixture();await flush();assert.equal(await main().isDisabled(),true);
  assert.equal(await control().locator('[role="status"]').innerText(),'连接中断，正在重试');assert.equal(await control().locator('[data-dataset-dialog="confirm"]').isVisible(),false);checks.unavailableStatusDisablesUpload=true;
  mode='normal';await tick(2100);assert.equal(await main().isEnabled(),true);
  await main().click();assert.equal(await control().locator('[data-dataset-destination]').innerText(),dest+'\\'+runId);
  assert.match(await control().locator('[data-dataset-package]').innerText(),/260 KB/);assert.match(await control().locator('[data-dataset-package]').innerText(),/共 7 个文件/);
  await control().locator('[data-dataset-cancel]').click();assert.equal(posts.length,0);
  value={...value,state:'queued',queued_at:new Date(await page.evaluate(()=>Date.now())).toISOString()};
  // The POST contract does not include status display fields. Only GET status
  // may supply a receipt path and open the success panel.
  await confirm();assert.equal(posts.length,1);assert.equal(await main().innerText(),'上传中…');
  const before=requests.length;await tick(1999);assert.equal(requests.length,before);await tick(1);assert.equal(requests.length,before+1);
  const t=requests.at(-1).time;await tick(2000);assert.equal(requests.at(-1).time-t,2000);checks.queuedPollMs=2000;
  // Finish each asynchronous fetch before advancing to the next timer.
  for(let i=0;i<43;i++)await tick(2000);
  assert.equal(await control().locator('[role="status"]').innerText(),'仍在等待游戏本接收');
  const slowBefore=requests.length;await tick(4999);assert.equal(requests.length,slowBefore);await tick(1);assert.equal(requests.length,slowBefore+1);checks.longWaitPollMs=5000;
  mode='network';await tick(5000);assert.equal(await control().locator('[role="status"]').innerText(),'连接中断，正在重试');assert.equal(await control().locator('[data-dataset-dialog="success"]').isVisible(),false);
  mode='normal';await tick(5000);assert.equal(await control().locator('[role="status"]').innerText(),'仍在等待游戏本接收');checks.retryRecoversToWaiting=true;
  value={...value,state:'uploaded',remote_path:'D:\\真实落盘\\'+runId};await tick(5000);
  assert.equal(await control().locator('[data-dataset-dialog="success"]').isVisible(),true);assert.equal(await control().locator('[data-dataset-remote-path]').innerText(),value.remote_path);
  await control().locator('[data-dataset-done]').click();const ended=requests.length;await tick(15000);assert.equal(requests.length,ended);checks.uploadedStopsPolling=true;
  mode='network';await control().evaluate(el=>el.refresh());await flush();
  assert.equal(await control().locator('[role="status"]').innerText(),'连接中断，正在重试');
  const terminalErrorCount=requests.length;mode='normal';await tick(1999);assert.equal(requests.length,terminalErrorCount);await tick(1);
  assert.equal(requests.length,terminalErrorCount+1);assert.equal(await main().innerText(),'已上传到云');
  assert.equal(await control().locator('[data-dataset-dialog="success"]').isVisible(),false);
  const recoveredTerminal=requests.length;await tick(10000);assert.equal(requests.length,recoveredTerminal);checks.terminalRefreshErrorRetriesThenStops=true;
  // A forged/mismatched run ID cannot enable an upload or show success.
  mode='wrong-id';value={...value,state:'local'};await fixture();await flush();assert.equal(await main().isDisabled(),true);assert.equal(await control().locator('[data-dataset-dialog="success"]').isVisible(),false);checks.wrongRunRejected=true;
  // A POST claiming uploaded cannot open a success panel. A subsequent GET
  // must confirm uploaded and provide the remote path itself.
  mode='normal';value={...value,state:'local',queued_at:null,remote_path:null};await fixture();await flush();
  postValue={run_id:runId,state:'uploaded',remote_path:'POST-MUST-NOT-BE-TRUSTED'};
  await confirm();assert.equal(await control().locator('[data-dataset-dialog="success"]').isVisible(),false);checks.postCannotReportSuccess=true;
  // A UI re-render can abort its POST wait even when the server will finish.
  // Preserve the explicit receipt intent across an intervening local GET, so
  // a fast queued -> ACK transition between polls still raises the reminder.
  postValue=null;holdPost=true;value={...value,state:'local',queued_at:null,remote_path:null};await fixture();await flush();await confirm();
  assert.equal(heldPosts.length,1);
  await control().evaluate(el=>{const host=el.parentElement;el.remove();host.append(el)});await flush();
  assert.equal(await main().innerText(),'上传到云');assert.equal(await control().locator('[data-dataset-dialog="success"]').isVisible(),false);
  value={...value,state:'uploaded',remote_path:'D:\\真实回执测试桩\\'+runId};await tick(2000);
  assert.equal(await control().locator('[data-dataset-dialog="success"]').isVisible(),true);
  assert.equal(await control().locator('[data-dataset-remote-path]').innerText(),value.remote_path);
  await heldPosts[0].fulfill({status:200,contentType:'application/json',body:JSON.stringify({run_id:runId,state:'queued'})}).catch(()=>{});
  await control().locator('[data-dataset-done]').click();holdPost=false;checks.delayedPostRemountLocalThenReceiptShowsSuccess=true;
  // Switch to another run while the original component has pending polling.
  const previous=requests.length;value={...value,run_id:'QA-next',state:'local'};
  await control().evaluate(el=>{el.data={runId:'QA-next',csrfToken:'qa-token'}});await flush();await tick(6000);
  assert.ok(requests.slice(previous).every(r=>r.runId==='QA-next'));checks.runChangeAbortsOldPolling=true;
  assert.deepEqual(qa.pageErrors,[]);
  await writeFile(result,JSON.stringify({status:'PASS',evidence:'controlled_browser_clock_and_route_stubs',checks,requests,posts,pageErrors:qa.pageErrors},null,2)+'\n');
 }catch(error){await writeFile(result,JSON.stringify({status:'FAIL',evidence:'controlled_browser_clock_and_route_stubs',checks,requests,posts,error:{message:error.message,stack:error.stack},pageErrors:qa.pageErrors},null,2)+'\n');throw error}
 finally{await qa.close()}
});
