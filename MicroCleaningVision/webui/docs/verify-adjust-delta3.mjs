// A: actual browser controls and original Mock JogIntent safety chain.
import assert from 'node:assert/strict';
import {startQA,save,evidenceState} from './qa-delta3.mjs';

const qa=await startQA('adjust');
const {page,intent,wait,settle,sync,click,answer,capture}=qa;
const checkpoints={};
async function completedJog(dx,dy,steps){
 await intent('arm');await intent('jog',{dx,dy,steps});await answer();return settle();
}
async function enterAdjustment(){
 await sync();
 if(await page.locator('.panorama-review-view').count())await page.locator('.panorama-review-view').getByRole('button',{name:'← 工作页',exact:true}).click();
 await click('adjust.enter');await wait(s=>s.adjustment?.active);
}
try{
 await click('camera.open');await intent('detect');await settle();
 await intent('target.select',{id:'T2'});
 await intent('zero');await answer();await settle();
 await completedJog(1,0,320);
 await enterAdjustment();await wait(s=>s.adjustment?.step==='align');await sync();
 assert.equal((await qa.state()).position.x_steps,320);
 assert.ok(await page.locator('button[data-action="adjust.next"]').isDisabled());
 assert.equal(await page.locator('.adjust-view nav').count(),0);
 await page.locator('button[data-action="adjust.gear"]').filter({hasText:'0.5 mm'}).click();
 await click('arm');
 await page.locator('#adjust-pad button[data-action="jog"]').filter({hasText:'X＋'}).click();
 await answer();let s=await settle();
 assert.equal(s.position.x_steps,320);assert.deepEqual(s.adjustment.delta_steps,{x:160,y:0});
 assert.deepEqual(s.adjustment.delta_mm,{x:.5,y:0});
 await page.evaluate(()=>{location.hash='report'});await page.waitForURL('**/#work');
 assert.equal((await qa.state()).adjustment.delta_steps.x,160);
 checkpoints.aligned=evidenceState(s);
 for(const [w,h] of [[1920,1080],[1280,720]]){
  const m=await capture('.adjust-view',w,h,`adjust-align-${w}x${h}-delta3.png`);assert.equal(m.navigationCount,0);
  const footer=await page.locator('.loop-actionbar').boundingBox();assert.ok(footer.y+footer.height<=h+1);
  const pad=await page.locator('#adjust-pad .jog-pad').boundingBox(),consoleBox=await page.locator('.adjust-console').boundingBox();
  assert.ok(pad.y>=consoleBox.y&&pad.y+pad.height<=consoleBox.y+consoleBox.height+1,'Entire direction pad must be visible');
 }
 // A nonzero exit must route to the confirmation step, never discard movement.
 await click('adjust.exit');s=await wait(s=>s.adjustment?.step==='confirm');await sync();
 assert.equal(s.position.x_steps,320);assert.equal(s.adjustment.delta_steps.x,160);
 const row=await page.locator('.adjust-comparison[data-axis="x"]').innerText();
 for(const value of ['320','480','0.50','160'])assert.ok(row.includes(value),row);
 checkpoints.confirmation=evidenceState(s);
 for(const [w,h] of [[1920,1080],[1280,720]])await capture('.adjust-view',w,h,`adjust-confirm-${w}x${h}-delta3.png`);
 await click('adjust.back');await wait(s=>s.adjustment?.step==='align');
 await click('adjust.next');await wait(s=>s.adjustment?.step==='confirm');
 await click('adjust.commit');s=await wait(s=>!s.adjustment&&!s.busy);
 assert.equal(s.position.x_steps,480);assert.equal(s.position.y_steps,0);
 assert.equal(s.phase,checkpoints.aligned.adjustment.return_phase);
 assert.ok(s.logs.some(l=>l.message.includes('人工微调修正')));
 checkpoints.committed=evidenceState(s);
 // Explicit zero-delta exit also returns to the same workflow.
 await enterAdjustment();await click('adjust.exit');
 s=await wait(s=>!s.adjustment);assert.equal(s.position.x_steps,480);
 checkpoints.zeroExit=evidenceState(s);
 // Multiple completed intents must each be reversed using a separate arm and confirmation.
 await enterAdjustment();await completedJog(1,0,160);await completedJog(0,1,32);
 await click('adjust.next');await click('adjust.cancel');s=await wait(s=>s.adjustment?.cancelling);
 assert.equal(s.armed,false);assert.equal(s.adjustment.remaining_moves,2);
 checkpoints.cancelPrepared=evidenceState(s);
 await click('arm');await click('adjust.cancel');await answer(false);s=await settle();
 assert.deepEqual(s.adjustment.delta_steps,{x:160,y:32});assert.equal(s.adjustment.remaining_moves,2);assert.equal(s.armed,false);
 checkpoints.cancelDeclined=evidenceState(s);
 for(let remaining=2;remaining>0;remaining--){
  await click('arm');await click('adjust.cancel');await answer();s=await settle();
  if(remaining>1){assert.equal(s.adjustment.remaining_moves,remaining-1);assert.equal(s.armed,false)}
 }
 assert.equal(s.adjustment,null);assert.equal(s.position.x_steps,480);assert.equal(s.position.y_steps,0);
 assert.equal(s.phase,checkpoints.aligned.adjustment.return_phase);checkpoints.cancelled=evidenceState(s);
 // STOP on the confirmation screen must leave an explicit reference recovery path.
 await enterAdjustment();await completedJog(1,0,32);await click('adjust.next');await click('stop');
 s=await wait(s=>s.adjustment?.invalidated&&!s.busy);assert.equal(s.position.known,false);
 await click('zero');await answer();s=await settle();
 assert.equal(s.position.known,true);assert.equal(s.position.x_steps,0);assert.equal(s.adjustment.invalidated,false);
 assert.deepEqual(s.adjustment.delta_steps,{x:0,y:0});checkpoints.recovered=evidenceState(s);
 await click('adjust.exit');await wait(s=>!s.adjustment);
 assert.deepEqual(qa.pageErrors,[]);
 await save('adjust-lifecycle-delta3.json',{...qa.metadata,phases:qa.phases,intents:qa.intents,checkpoints,pageErrors:qa.pageErrors});
 await save('adjust-viewport-metrics-delta3.json',{captures:qa.captures});
 console.log(JSON.stringify({scenario:'adjust',captures:qa.captures.length,committedX:checkpoints.committed.position.x_steps,cancelledX:checkpoints.cancelled.position.x_steps,stopRecovered:true,pageErrors:qa.pageErrors}));
}catch(error){console.error(JSON.stringify(evidenceState(await qa.state()),null,2));throw error}finally{await qa.close()}
