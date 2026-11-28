// Real browser -> local Mock bridge -> archive, with no injected page state.
import assert from 'node:assert/strict';
import {copyFile,readFile,readdir} from 'node:fs/promises';
import {join} from 'node:path';
import {startQA,save,evidenceState,docs,sha} from './qa-delta4.mjs';

const areas1=[['T1',120,0],['T2',86,3],['T3',210,122],['T5',64,0],['T6',150,98]];
const areas2=[['T3',210,8],['T6',150,0]];
function expectedRound(round,areas){
 const per_target=areas.map(([id,area_before,area_after])=>{
  const rate=(1-area_after/area_before)*100;
  return {id,area_before,area_after,rate,rate_display:Math.floor(rate+.5),passed:rate>=90};
 });
 const mean_rate=per_target.reduce((sum,t)=>sum+t.rate,0)/per_target.length;
 return {round,included_ids:per_target.map(t=>t.id),per_target,mean_rate,
  mean_rate_display:Math.floor(mean_rate+.5),below_ids:per_target.filter(t=>!t.passed).map(t=>t.id),pass_rate:90};
}
const expectedRounds=[expectedRound(1,areas1),expectedRound(2,areas2)];
const roundFields=r=>Object.fromEntries(Object.keys(expectedRounds[0]).map(key=>[key,r[key]]));
function verifyRound(actual,expected){
 const {mean_rate:actualMean,...a}=roundFields(actual),{mean_rate:expectedMean,...b}=expected;
 assert.deepEqual(a,b);
 // Only the independent JS arithmetic oracle has a floating summation tolerance.
 // State -> DOM -> archived JSON values below must still be exactly equal.
 assert.ok(Math.abs(actualMean-expectedMean)<1e-12);
}
const qa=await startQA('area-loop');
const {page,click,wait,settle,sync,answer,capture}=qa;
const checkpoints={},comparisons=[];
async function decision(expected,label){
 const s=await wait(s=>s.phase==='recheck_decision'&&!s.busy);await sync();
 verifyRound(s.recheck,expected);
 const dom=await page.locator('.recheck-view').evaluate(root=>({
  text:root.textContent,meanDisplay:Number(root.querySelector('.recheck-rate').dataset.rate),
  meanRaw:Number(root.querySelector('.recheck-rate').dataset.meanRate),
  rewash:root.querySelector('[data-action="recheck.rewash"]').textContent,
  rewashDisabled:root.querySelector('[data-action="recheck.rewash"]').disabled,
  verdicts:[...root.querySelectorAll('.recheck-verdict')].map(el=>({id:el.dataset.targetId,
   rate_display:Number(el.dataset.rate),rate:Number(el.dataset.rawRate),passed:JSON.parse(el.dataset.passed),text:el.textContent})),
  markers:[...root.querySelectorAll('.panorama-target')].map(el=>({id:el.dataset.targetId,badge:el.querySelector('.verdict-badge')?.textContent})),
 }));
 assert.equal(dom.meanDisplay,s.recheck.mean_rate_display);assert.equal(dom.meanRaw,s.recheck.mean_rate);
 assert.equal(dom.rewashDisabled,!expected.below_ids.length);
 if(expected.below_ids.length)assert.ok(dom.rewash.includes('仅未达标 '+expected.below_ids.length+' 个'));
 else assert.ok(dom.rewash.includes('全部达标'));
 assert.deepEqual(dom.verdicts.map(({text,...v})=>v),expected.per_target.map(({id,rate,rate_display,passed})=>({id,rate,rate_display,passed})));
 for(const [i,item] of dom.verdicts.entries()){
  assert.ok(item.text.includes(expected.per_target[i].rate_display+'%'));
  assert.ok(item.text.includes(expected.per_target[i].passed?'达标':'未达标'));
 }
 assert.deepEqual(dom.markers,expected.per_target.map(t=>({id:t.id,badge:t.passed?'✓':'!'})));
 assert.ok(dom.text.includes('逐个目标按面积去除率计算'));
 assert.ok(dom.text.includes('Mock 脚本面积 · 非实测去除率'));
 assert.ok(!dom.text.includes('达标目标数 ÷'));
 assert.equal(s.report,null,'Explicit finish must precede archive creation');
 checkpoints[label]={state:evidenceState(s),rendered:dom};return s;
}
async function archivedReport(s,label){
 await page.goto(qa.base+'/#report');await page.locator('.report-rounds').waitFor();await sync();
 const dom=await page.locator('.report-page').evaluate(root=>{
  const conclusion=root.querySelector('.report-conclusion'),time=conclusion.querySelector('time');
  return {conclusion:conclusion.querySelector('h2').textContent,
   protocol:root.querySelector('.report-protocol').textContent,mode:conclusion.dataset.mode,
   evidence:conclusion.dataset.evidence,physical_effect_verified:JSON.parse(conclusion.dataset.physicalEffectVerified),
   time:Number(time.dataset.epoch),isoTime:time.dateTime,warning:conclusion.classList.contains('report-warning'),
   counts:[...root.querySelectorAll('mcv-metric')].map(el=>el.data.value),
   roundsCount:Number(root.querySelector('.report-rounds').dataset.roundsCount),
   rounds:[...root.querySelectorAll('.report-rounds tr[data-round]')].map(row=>({round:Number(row.dataset.round),
    mean_rate:Number(row.querySelector('.round-mean-rate').dataset.meanRate),
    mean_rate_display:Number(row.querySelector('.round-mean-rate').textContent.replace('%','')),
    belowText:row.cells[3].textContent,
    per_target:[...row.querySelectorAll('[data-round-target-id]')].map(el=>({id:el.dataset.roundTargetId,
     rate:Number(el.dataset.rawRate),rate_display:Number(el.dataset.rate),passed:JSON.parse(el.dataset.passed),text:el.textContent}))})),
   disclaimer:root.querySelector('.report-evidence').textContent,roundsText:root.querySelector('.report-rounds').textContent};
 });
 for(const field of ['conclusion','protocol','mode','evidence','physical_effect_verified','time'])assert.deepEqual(dom[field],s.report[field]);
 assert.deepEqual(dom.counts,[s.report.before,s.report.processed,s.report.residual]);assert.equal(dom.warning,s.report.residual>0);
 assert.equal(dom.isoTime,new Date(s.report.time*1000).toISOString());assert.equal(dom.roundsCount,s.report.rounds_count);
 assert.equal(dom.rounds.length,s.report.rounds.length);
 for(const [i,r] of s.report.rounds.entries()){
  const rendered=dom.rounds[i];assert.equal(rendered.round,r.round);assert.equal(rendered.mean_rate,r.mean_rate);
  assert.equal(rendered.mean_rate_display,r.mean_rate_display);
  assert.equal(rendered.belowText,r.below_ids.length?r.below_ids.join('、'):'全部达标');
  assert.deepEqual(rendered.per_target.map(({text,...v})=>v),r.per_target.map(({id,rate,rate_display,passed})=>({id,rate,rate_display,passed})));
 }
 assert.ok(dom.roundsText.includes('Mock 脚本面积 · 非实测去除率'));
 const files=(await readdir(qa.output)).filter(n=>/^report_.*\.json$/.test(n));
 let source,bytes;
 for(const file of files){const candidate=await readFile(join(qa.output,file));if(JSON.parse(candidate).time===s.report.time){source=file;bytes=candidate;break}}
 assert.ok(source,'Find exactly this finished report in bridge output');
 const archiveReport=JSON.parse(bytes);assert.deepEqual(archiveReport,s.report);
 const archive=source.replace('.json','-delta4.json');await copyFile(join(qa.output,source),join(docs,archive));
 comparisons.push({scenario:label,archive,sha256:sha(bytes),archiveReport,rendered:dom,allReportFieldsMatch:true});
 return dom;
}
try{
 await page.goto(qa.base+'/#home');await page.locator('.home').waitFor();
 await capture('.home',1920,1080,'cover-subtitle-1920x1080-delta4.png');
 const subtitle=await page.locator('.hero-copy p').evaluate(el=>({text:el.textContent,
  fontFamily:getComputedStyle(el).fontFamily,fontStyle:getComputedStyle(el).fontStyle}));
 assert.equal(subtitle.text,'微纳 3D 打印聚焦显影技术开拓者');
 assert.ok(subtitle.fontFamily.startsWith('"Times New Roman", Times,'));assert.equal(subtitle.fontStyle,'normal');
 const cdp=await page.context().newCDPSession(page);await cdp.send('DOM.enable');await cdp.send('CSS.enable');
 const {root}=await cdp.send('DOM.getDocument');
 const {nodeId}=await cdp.send('DOM.querySelector',{nodeId:root.nodeId,selector:'.hero-copy p'});
 const {fonts}=await cdp.send('CSS.getPlatformFontsForNode',{nodeId});
 assert.ok(fonts.some(f=>f.familyName==='Times New Roman'&&f.glyphCount>=2),'3D must use installed Times glyphs');
 checkpoints.cover={...subtitle,fonts};await cdp.detach();
 await page.goto(qa.base+'/#report');await page.locator('.report-empty').waitFor();
 assert.equal(await page.locator('.report-rounds').count(),0);
 checkpoints.emptyReport={text:await page.locator('.report-empty').innerText()};
 await page.getByRole('button',{name:'前往工作页',exact:true}).click();
 await click('camera.open');await click('detect');
 let s=await wait(s=>s.phase==='review'&&!s.busy);await sync();
 assert.deepEqual(s.targets.map(t=>t.id),['T1','T2','T3','T4','T5']);
 await page.locator('.review-target[data-target-id="T4"]').click();
 await wait(s=>!s.targets.find(t=>t.id==='T4').included);await sync();
 await click('panorama.mark-toggle');
 const plane=await page.locator('.panorama-plane[data-panorama-plane]').boundingBox();
 const pointer={x:plane.x+plane.width*.58,y:plane.y+plane.height*.595};await page.mouse.click(pointer.x,pointer.y);
 s=await wait(s=>s.targets.length===6);await sync();await click('panorama.mark-toggle');
 assert.deepEqual(s.targets.filter(t=>t.included).map(t=>t.id),expectedRounds[0].included_ids);
 assert.deepEqual(s.targets.filter(t=>t.included).map(t=>t.area_before),[120,86,210,64,150]);
 checkpoints.review={state:evidenceState(s),plane,pointer};
 await click('clean');await answer(false);s=await settle();assert.equal(s.rounds.length,0);
 await click('clean');await answer();await decision(expectedRounds[0],'round1');
 for(const [w,h] of [[1920,1080],[1280,720]]){
  await capture('.recheck-view',w,h,`recheck-decision-${w}x${h}-delta4.png`);
  for(const action of ['recheck.rewash','recheck.finish','adjust.enter']){
   const box=await page.locator(`.recheck-view button[data-action="${action}"]`).boundingBox();
   assert.ok(box&&box.y>=56&&box.y+box.height<=h+1,`${action}: visible without scrolling`);
  }
 }
 await click('recheck.rewash');await answer(false);s=await settle();assert.equal(s.rounds.length,1);
 await decision(expectedRounds[0],'rewashCancelled');
 await click('recheck.rewash');await answer();s=await decision(expectedRounds[1],'round2');
 s.rounds.forEach((r,i)=>verifyRound(r,expectedRounds[i]));
 const original=new Map(checkpoints.review.state.targets.map(t=>[t.id,[t.gx,t.gy]]));
 for(const target of s.targets){
  assert.deepEqual([target.gx,target.gy],original.get(target.id));
  for(const verdict of target.verdicts){
   const expected=s.rounds[verdict.round-1].per_target.find(t=>t.id===target.id);
   for(const key of ['rate','rate_display','area_before','area_after','passed'])assert.deepEqual(verdict[key],expected[key]);
  }
 }
 await capture('.recheck-view',1920,1080,'recheck-all-passed-1920x1080-delta4.png');
 await click('recheck.finish');s=await wait(s=>s.phase==='done'&&!s.busy);await sync();
 s.report.rounds.forEach((r,i)=>verifyRound(r,expectedRounds[i]));
 assert.deepEqual([s.report.before,s.report.processed,s.report.residual],[5,5,0]);
 assert.deepEqual(s.report.excluded_ids,['T4']);assert.ok(!s.report.conclusion.includes('仍有'));
 const rendered=await archivedReport(s,'reviewed_two_rounds');
 assert.equal(rendered.warning,false);checkpoints.done=evidenceState(s);
 await page.setViewportSize({width:1920,height:1080});
 await page.locator('.content').evaluate(el=>{el.scrollTop=0});
 await page.evaluate(()=>window.scrollTo(0,0));
 await capture('.report-page',1920,1080,'report-summary-1920x1080-delta4.png');
 await page.locator('.report-rounds').scrollIntoViewIfNeeded();
 await capture('.report-page',1920,1080,'report-1920x1080-delta4.png');
 const roundBox=await page.locator('.report-rounds').boundingBox();assert.ok(roundBox.y>=55&&roundBox.y+roundBox.height<=1081);
 // Bare run: the same scripted target areas, with T4 included and no T6.
 await page.goto(qa.base+'/#work');await click('reset');await wait(s=>s.phase==='idle');
 await click('camera.open');await click('detect');await wait(s=>s.phase==='review'&&!s.busy);
 await click('clean');await answer();
 const bareFirst=expectedRound(1,[...areas1.slice(0,3),['T4',150,0],areas1[3]]);
 await decision(bareFirst,'bareRound1');
 await click('recheck.finish');s=await wait(s=>s.phase==='done'&&!s.busy);
 assert.deepEqual([s.report.before,s.report.processed,s.report.residual],[5,5,1]);
 const warning=await archivedReport(s,'bare_early_finish');assert.equal(warning.warning,true);
 assert.deepEqual(qa.pageErrors,[]);
 await save('viewport-metrics-delta4.json',{...qa.metadata,captures:qa.captures});
 await save('lifecycle-delta4.json',{...qa.metadata,phases:qa.phases,intents:qa.intents,checkpoints,comparisons,pageErrors:qa.pageErrors});
 console.log(JSON.stringify({scenario:'area_removal_loop',rounds:expectedRounds,comparisons:comparisons.map(c=>({scenario:c.scenario,archive:c.archive,sha256:c.sha256})),captures:qa.captures.length,fonts,pageErrors:qa.pageErrors}));
}catch(error){console.error(JSON.stringify(evidenceState(await qa.state()),null,2));throw error}finally{await qa.close()}
