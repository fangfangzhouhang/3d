// B: drive the real Mock bridge through the browser, then compare DOM and archive.
import assert from 'node:assert/strict';
import {copyFile,readFile,readdir} from 'node:fs/promises';
import {join} from 'node:path';
import {startQA,save,evidenceState,docs,sha} from './qa-delta3.mjs';

const expectedRounds=[
 {round:1,included_ids:['T1','T2','T3','T5','T6'],cleared_ids:['T1','T2','T5'],residual_ids:['T3','T6'],rate:60},
 {round:2,included_ids:['T3','T6'],cleared_ids:['T3','T6'],residual_ids:[],rate:100},
];
const roundFields=r=>Object.fromEntries(Object.keys(expectedRounds[0]).map(key=>[key,r[key]]));
const qa=await startQA('loop');
const {page,click,intent,wait,settle,sync,answer,capture}=qa;
const checkpoints={},comparisons=[];
async function verifyDecision(round){
 const s=await wait(s=>s.phase==='recheck_decision'&&!s.busy);await sync();
 assert.deepEqual(roundFields(s.recheck),expectedRounds[round-1]);
 const dom=await page.locator('.recheck-view').evaluate(root=>({
  text:root.textContent,rate:Number(root.querySelector('.recheck-rate').dataset.rate),
  rewash:root.querySelector('[data-action="recheck.rewash"]').textContent,
  rewashDisabled:root.querySelector('[data-action="recheck.rewash"]').disabled,
  verdicts:[...root.querySelectorAll('.recheck-verdict')].map(el=>({id:el.dataset.targetId,verdict:el.dataset.verdict})),
  markers:[...root.querySelectorAll('.panorama-target')].map(el=>({id:el.dataset.targetId,badge:el.querySelector('.verdict-badge')?.textContent})),
 }));
 assert.equal(dom.rate,s.recheck.rate);
 for(const id of s.recheck.included_ids)assert.ok(dom.text.includes(id));
 assert.equal(dom.rewashDisabled,s.recheck.residual_ids.length===0);
 assert.deepEqual(dom.verdicts,s.recheck.included_ids.map(id=>({id,verdict:s.recheck.cleared_ids.includes(id)?'cleared':'residual'})));
 assert.deepEqual(dom.markers,s.recheck.included_ids.map(id=>({id,badge:s.recheck.cleared_ids.includes(id)?'✓':'!'})));
 assert.ok(dom.rewash.includes(String(s.recheck.residual_ids.length)));
 assert.ok(new RegExp(s.recheck.cleared_ids.length+'\\s*/\\s*'+s.recheck.included_ids.length).test(dom.text),dom.text);
 assert.equal(s.report,null,'Report must await the explicit finish decision');
 checkpoints['round'+round]={state:evidenceState(s),rendered:dom};return s;
}
try{
 await page.goto(qa.base+'/#report');await page.locator('.report-empty').waitFor();
 assert.equal(await page.locator('.report-rounds').count(),0);
 await page.getByRole('button',{name:'前往工作页',exact:true}).click();
 await click('camera.open');await click('detect');
 let s=await wait(s=>s.phase==='review'&&!s.busy);await sync();
 assert.deepEqual(s.targets.map(t=>t.id),['T1','T2','T3','T4','T5']);
 assert.ok(s.targets.every(t=>t.source==='detected'&&t.included));
 checkpoints.scan=evidenceState(s);
 // A rescan is another bridge operation, with no manual target carried forward.
 await click('rescan');s=await wait(s=>s.phase==='review'&&!s.busy);await sync();
 assert.deepEqual(s.targets.map(t=>t.id),['T1','T2','T3','T4','T5']);
 await page.locator('.review-target[data-target-id="T4"]').click();
 await wait(s=>!s.targets.find(t=>t.id==='T4').included);await sync();
 await click('panorama.mark-toggle');
 const plane=await page.locator('.panorama-plane[data-panorama-plane]').boundingBox();
 const pointer={x:plane.x+plane.width*.58,y:plane.y+plane.height*.595};
 await page.mouse.click(pointer.x,pointer.y);
 s=await wait(s=>s.targets.length===6);await sync();
 const manual=s.targets.find(t=>t.id==='T6');
 assert.equal(manual.source,'manual');assert.equal(manual.included,true);
 assert.ok(Math.abs(manual.gx-17.4)<.02);assert.ok(Math.abs(manual.gy-11.9)<.02);
 // Clicking a marker while marking is enabled must select, not add another target.
 await page.locator('.panorama-target[data-target-id="T3"]').click();
 s=await wait(s=>s.selected==='T3');assert.equal(s.targets.length,6);
 await click('panorama.mark-toggle');await sync();
 assert.deepEqual(s.targets.filter(t=>t.included).map(t=>t.id),expectedRounds[0].included_ids);
 const details=await page.locator('.review-target-detail').innerText();
 for(const text of ['T3','18.24','9.60'])assert.ok(details.includes(text),details);
 const startText=await page.locator('button[data-action="clean"]').innerText();assert.ok(startText.includes('5'));
 checkpoints.review={state:evidenceState(s),pointer,plane,manual,details,startText};
 for(const [w,h] of [[1920,1080],[1280,720]]){
  await capture('.panorama-review-view',w,h,`panorama-review-${w}x${h}-delta3.png`);
  const footer=await page.locator('.panorama-review-view .loop-actionbar').boundingBox();
  assert.ok(footer.y+footer.height<=h+1,'Review actions must be visible');
 }
 await click('clean');await answer(false);s=await settle();assert.equal(s.phase,'review');assert.equal(s.rounds.length,0);
 await click('clean');await answer();await verifyDecision(1);
 for(const [w,h] of [[1920,1080],[1280,720]]){
  await capture('.recheck-view',w,h,`recheck-decision-${w}x${h}-delta3.png`);
  for(const action of ['recheck.rewash','recheck.finish','adjust.enter']){
   const box=await page.locator(`.recheck-view button[data-action="${action}"]`).boundingBox();
   assert.ok(box&&box.y>=56&&box.y+box.height<=h+1,`${action}: visible without scrolling`);
  }
 }
 // Both adjustment exits must preserve the current decision and frozen round.
 await click('adjust.enter');await wait(s=>s.adjustment?.active);await click('zero');await answer();await settle();
 await click('arm');await page.locator('#adjust-pad button[data-action="jog"]').filter({hasText:'X＋'}).click();
 await answer();s=await settle();assert.equal(s.adjustment.delta_steps.x,160);assert.equal(s.position.x_steps,0);
 await click('adjust.next');await click('adjust.commit');s=await wait(s=>!s.adjustment&&!s.busy);
 assert.equal(s.position.x_steps,160);await verifyDecision(1);checkpoints.decisionAfterCommit=evidenceState(s);
 await click('adjust.enter');await click('arm');
 await page.locator('#adjust-pad button[data-action="jog"]').filter({hasText:'Y＋'}).click();
 await answer();await settle();await click('adjust.next');await click('adjust.cancel');
 await wait(s=>s.adjustment?.cancelling);await click('arm');await click('adjust.cancel');await answer();
 s=await wait(s=>!s.adjustment&&!s.busy);assert.equal(s.position.x_steps,160);assert.equal(s.position.y_steps,0);
 await verifyDecision(1);checkpoints.decisionAfterCancel=evidenceState(s);
 await click('recheck.rewash');await answer(false);s=await settle();assert.equal(s.phase,'recheck_decision');
 assert.equal(s.rounds.length,1);await verifyDecision(1);
 await click('recheck.rewash');await answer();s=await verifyDecision(2);
 assert.deepEqual(s.rounds.map(roundFields),expectedRounds);
 const firstCoordinates=new Map(checkpoints.review.state.targets.map(t=>[t.id,[t.gx,t.gy]]));
 for(const target of s.targets)assert.deepEqual([target.gx,target.gy],firstCoordinates.get(target.id),'Recheck coordinates must not move');
 await click('recheck.finish');s=await wait(s=>s.phase==='done'&&!s.busy);await sync();
 assert.equal(s.report.rounds_count,2);assert.deepEqual(s.report.rounds.map(roundFields),expectedRounds);
 assert.equal(s.report.before,6);assert.equal(s.report.processed,5);assert.equal(s.report.residual,1);
 assert.deepEqual(s.report.excluded_ids,['T4']);
 await page.goto(qa.base+'/#report');await page.locator('.report-rounds').waitFor();await sync();
 const rendered=await page.locator('.report-page').evaluate(root=>{
  const conclusion=root.querySelector('.report-conclusion'),time=conclusion.querySelector('time');
  return {conclusion:conclusion.querySelector('h2').textContent,protocol:root.querySelector('.report-protocol').textContent,
   mode:conclusion.dataset.mode,evidence:conclusion.dataset.evidence,physical_effect_verified:JSON.parse(conclusion.dataset.physicalEffectVerified),
   time:Number(time.dataset.epoch),isoTime:time.dateTime,warning:conclusion.classList.contains('report-warning'),
   counts:[...root.querySelectorAll('mcv-metric')].map(el=>el.data.value),
   roundsCount:Number(root.querySelector('.report-rounds').dataset.roundsCount),
   roundRows:[...root.querySelectorAll('.report-rounds [data-round]')].map(el=>({round:Number(el.dataset.round),text:el.textContent,residualText:el.cells[4].textContent})),
   disclaimer:root.querySelector('.report-evidence').textContent,roundsText:root.querySelector('.report-rounds').textContent};
 });
 for(const field of ['conclusion','protocol','mode','evidence','physical_effect_verified','time'])assert.deepEqual(rendered[field],s.report[field]);
 assert.deepEqual(rendered.counts,[s.report.before,s.report.processed,s.report.residual]);assert.equal(rendered.warning,true);
 assert.equal(rendered.isoTime,new Date(s.report.time*1000).toISOString());assert.equal(rendered.roundsCount,2);
 assert.equal(rendered.disclaimer,'Mock 合成场景 · 非物理去除率 · 物理效果未验证');
 assert.equal(rendered.roundRows.length,2);
 for(const [i,row] of rendered.roundRows.entries()){
  const round=expectedRounds[i];assert.equal(row.round,round.round);assert.ok(row.text.includes(round.rate+'%'));
  assert.ok(row.text.includes(String(round.residual_ids.length)));assert.ok(new RegExp(round.cleared_ids.length+'\\s*/\\s*'+round.included_ids.length).test(row.text));
  assert.deepEqual(row.residualText==='无'?[]:row.residualText.split('、'),round.residual_ids);
 }
 // The new section is at the end of the original report content and must remain reachable.
 for(const [width,height] of [[1920,1080],[1280,720]]){
  await page.setViewportSize({width,height});await page.locator('.report-rounds').scrollIntoViewIfNeeded();
  const bounds=await page.locator('.report-rounds').boundingBox();assert.ok(bounds.y>=55&&bounds.y+bounds.height<=height+1);
 }
 const files=(await readdir(qa.output)).filter(name=>/^report_.*\.json$/.test(name));assert.equal(files.length,1);
 const source=join(qa.output,files[0]),bytes=await readFile(source),archiveReport=JSON.parse(bytes);
 assert.deepEqual(archiveReport,s.report);const archive=files[0].replace('.json','-delta3.json');await copyFile(source,join(docs,archive));
 comparisons.push({archive,sha256:sha(bytes),archiveReport,rounds:2,rendered,allReportFieldsMatch:true,outputDirectory:qa.output});
 checkpoints.done=evidenceState(s);assert.deepEqual(qa.pageErrors,[]);
 const adjustMetrics=JSON.parse(await readFile(join(docs,'adjust-viewport-metrics-delta3.json'),'utf8'));
 await save('viewport-metrics-delta3.json',{...qa.metadata,captures:[...adjustMetrics.captures,...qa.captures]});
 await save('lifecycle-delta3.json',{...qa.metadata,phases:qa.phases,intents:qa.intents,checkpoints,comparisons,pageErrors:qa.pageErrors});
 console.log(JSON.stringify({scenario:'two_round_loop',rounds:expectedRounds,archive,captures:qa.captures.length,totalCaptures:8,pageErrors:qa.pageErrors}));
}catch(error){console.error(JSON.stringify(evidenceState(await qa.state()),null,2));throw error}finally{await qa.close()}
