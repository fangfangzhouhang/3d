// Delta 8 presentation contracts. Browser QA separately exercises real navigation and Mock intents.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';

const registry=new Map();
class Element extends EventTarget{
 constructor(){super();this.innerHTML='';this.style={};this.slots=new Map();this.children=[]}
 append(node){this.children.push(node)}
 getAttribute(){return null}
 querySelector(selector){
  if(!selector.startsWith('#')||!this.innerHTML.includes('id="'+selector.slice(1)+'"'))return null;
  if(!this.slots.has(selector))this.slots.set(selector,new Element());return this.slots.get(selector);
 }
 insertAdjacentHTML(where,html){this.innerHTML=where==='afterbegin'?html+this.innerHTML:this.innerHTML+html}
}
globalThis.HTMLElement=Element;
globalThis.customElements={define:(name,ctor)=>registry.set(name,ctor)};
globalThis.document={createElement:name=>new (registry.get(name)||Element)(),documentElement:{style:{}}};
const {geometryNode,latestTarget,targetJudgment,shapeOverlay,legacyMarkersHTML,workTargetMarkers}=await import('../target-shapes.js');
const {flowHTML}=await import('../flow.js');
const {panoramaScene,reviewHTML,recheckHTML}=await import('../loop.js');
const {reportActionsHTML}=await import('../pages.js');

const panorama={width_px:1200,height_px:800,range_mm:{width:30,height:20},frame:'mock-before.svg'};
const geometry={shape:'polygon',points:[[100,100],[260,100],[260,180],[100,180]]};
function state(){
 const initial={kind:'initial',round:0,source:'脚本轮次',area_before:8,area_after:8,rate:0,rate_display:0,passed:false};
 const scripted={kind:'round',round:1,source:'脚本轮次',area_before:8,area_after:2,rate:75,rate_display:75,passed:false};
 return {phase:'done',panorama,frame:'mock-after.svg',selected:'T6',included_count:2,target_count:3,
  targets:[{id:'T1',x:20,y:30,gx:6,gy:6,included:true,cleaned:true,history:[initial,scripted],latest:scripted},
   {id:'T6',x:15,y:17.5,gx:4.5,gy:3.5,source:'manual',included:true,cleaned:true,...geometry,history:[initial,scripted],latest:scripted},
   {id:'T4',x:50,y:50,gx:15,gy:10,included:false,history:[initial],latest:initial}],
  recheck:{round:1,pass_rate:90,included_ids:['T1','T6'],below_ids:['T1','T6'],per_target:[{id:'T1',...scripted},{id:'T6',...scripted}],mean_rate:75,mean_rate_display:75},
  report:{time:1730000000,mode:'mock',evidence:'synthetic',physical_effect_verified:false,protocol:'test',before:2,processed:2,residual:2,conclusion:'Mock 完成',rounds_count:1,
   rounds:[{round:1,included_ids:['T1','T6'],below_ids:['T1','T6'],per_target:[{id:'T1',...scripted},{id:'T6',...scripted}],mean_rate:75,mean_rate_display:75}]},logs:[]};
}
const decode=value=>value.replaceAll('&quot;','"').replaceAll('&amp;','&').replaceAll('&#39;',"'");
const actions=(html,action)=>[...html.matchAll(/<button\b([^>]*)>/g)].filter(([,attrs])=>attrs.includes('data-action="'+action+'"')).map(([,attrs])=>({args:JSON.parse(decode(attrs.match(/data-args="([^"]+)"/)[1])),disabled:/\bdisabled\b/.test(attrs),attrs}));

test('SVG nodes preserve each recorded shape and real image-space dimensions',()=>{
 assert.match(geometryNode({shape:'circle',cx:310,cy:220,r:42}),/^<circle cx="310" cy="220" r="42" data-shape="circle"/);
 assert.match(geometryNode({shape:'rect',points:geometry.points}),/^<rect x="100" y="100" width="160" height="80" data-shape="rect"/);
 assert.match(geometryNode({shape:'ellipse',points:geometry.points}),/^<ellipse cx="180" cy="140" rx="80" ry="40" data-shape="ellipse"/);
 assert.match(geometryNode(geometry),/^<polygon points="100,100 260,100 260,180 100,180" data-shape="polygon"/);
 assert.equal(geometryNode(null),'');
});

test('work, review and recheck render the same polygon in the panorama coordinate system',()=>{
 const s=state(),before=JSON.stringify(s);
 const renders=[workTargetMarkers(s),panoramaScene(s),panoramaScene(s,{decision:true})];
 for(const [index,html] of renders.entries()){
  assert.match(html,/viewBox="0 0 1200 800" preserveAspectRatio="none"/);
  assert.match(html,/polygon points="100,100 260,100 260,180 100,180"/);
  assert.match(html,/data-shape-area="8"[^>]*>T6 · 8\.000 mm²/);
  assert.match(html,/<button[^>]*data-target-id="T1"[^>]*left:20%;top:30%/);
  assert.doesNotMatch(html,/<button[^>]*data-target-id="T6"/,'geometry has no duplicate fixed-size dot');
  assert.match(html,new RegExp('data-shape-context="'+['work','review','recheck'][index]+'"'));
 }
 assert.equal(JSON.stringify(s),before,'rendering does not alter targets or round snapshots');
});

test('initial history stays orange while latest adjudication selects red or green and keeps its badge',()=>{
 const s=state(),t=s.targets[1];
 t.latest=t.history[0];assert.equal(targetJudgment(t,s),null);assert.match(shapeOverlay(s),/d8-target-shape unjudged selected/);
 t.latest={...t.history[1],passed:true,rate:95,rate_display:95};
 const html=shapeOverlay(s);assert.match(html,/d8-target-shape cleared selected/);assert.match(html,/d8-verdict-badge/);assert.match(html,/>✓<\/text>/);
 t.latest={...t.latest,passed:false};assert.match(shapeOverlay(s),/d8-target-shape residual selected/);
});

test('latest values prefer the bridge history over an immutable scripted recheck snapshot',()=>{
 const s=state(),t=s.targets[1],newest={kind:'recheck',round:1,source:'单目标复检',area_after:.6,rate:92.5,rate_display:93,passed:true};
 t.history.push(newest);delete t.latest;assert.equal(latestTarget(t,s),newest);
 t.latest={...newest,source:'人工处理记录'};assert.equal(latestTarget(t,s),t.latest);
 assert.equal(s.recheck.per_target[1].area_after,2);
});

test('legacy coordinates remain valid when only the original percentage position is recorded',()=>{
 const s={panorama,targets:[{id:'old',x:26,y:37,included:true}]};
 assert.match(legacyMarkersHTML(s),/left:26%;top:37%/);assert.doesNotMatch(legacyMarkersHTML(s),/NaN/);
});

test('five-step workflow preserves exact routes, review modes and visible reasons for unavailable steps',()=>{
 const html=flowHTML({phase:'live'}),links=actions(html,'flow.nav');
 assert.deepEqual(links.map(x=>x.args),[{id:'work',step:1},{id:'review',mode:'review',step:2},{id:'work',step:3},{id:'review',mode:'recheck',step:4},{id:'report',step:5}]);
 assert.deepEqual(links.map(x=>x.disabled),[false,true,true,true,true]);
 const enteredReview=actions(flowHTML({phase:'review'}),'flow.nav');
 assert.deepEqual(enteredReview.map(x=>x.disabled),[false,false,true,true,true]);
 assert.match(html,/aria-current="step"/);assert.match(html,/d8-flow-reason[^>]*>尚无复检数据/);
 assert.equal(actions(flowHTML(state()),'flow.nav').filter(x=>x.disabled).length,0);
});

test('done review freezes inclusion editing and retains usable per-target treatment plus work exit',()=>{
 const s=state(),html=reviewHTML(s,{reviewMode:'review'});
 assert.equal(actions(html,'target.review').length,0);assert.equal(actions(html,'annotation.edit').length,0);
 assert.equal(actions(html,'treatment.open').length,3);assert.ok(actions(html,'treatment.open').every(x=>!x.disabled));
 assert.ok(actions(html,'nav').some(x=>x.args.id==='work'&&!x.disabled));assert.equal(actions(html,'flow.nav').length,0,'workflow is rendered by the shell');
 assert.match(html,/只读清单/);assert.equal(actions(html,'target.select').filter(x=>x.args.id==='T6').length,1);
});

test('recheck has a work exit and explicit mode remains navigable after report generation',()=>{
 const s=state(),html=reviewHTML(s,{reviewMode:'recheck'});
 assert.match(html,/recheck-view/);assert.match(html,/← 工作页/);assert.equal(actions(html,'flow.nav').length,0,'workflow is rendered by the shell');
 assert.ok(actions(html,'nav').some(x=>x.args.id==='work'&&!x.disabled));
 assert.deepEqual(actions(html,'treatment.open').map(x=>x.args),[{id:'T1',source:'review',mode:'recheck'},{id:'T6',source:'review',mode:'recheck'}]);
 assert.match(reviewHTML({...s,phase:'recheck_decision'},{reviewMode:'review'}),/panorama-review-view/);
});

test('empty review and recheck screens retain a usable return with workflow in the shell',()=>{
 for(const html of [reviewHTML({}),recheckHTML({})]){
  assert.equal(actions(html,'flow.nav').length,0,'workflow is rendered by the shell');assert.ok(actions(html,'nav').some(x=>x.args.id==='work'&&!x.disabled));
 }
});

test('report rows use the latest source and exact residual while scripted round summaries stay frozen',()=>{
 const s=state(),t=s.targets[1],snapshot=JSON.stringify(s.report);
 t.latest={kind:'recheck',round:1,source:'单目标复检',area_after:.6,rate:92.5,rate_display:93,passed:true};t.history.push(t.latest);
 const Report=registry.get('mcv-report'),page=new Report();page.data={state:s};
 assert.match(page.innerHTML,/<tr data-target-id="T6" data-area-after="0\.6" data-rate="92\.5" data-rate-display="93" data-latest-source="单目标复检"/);
 assert.match(page.innerHTML,/0\.600 mm²/);assert.match(page.innerHTML,/data-below-count="1"/);
 assert.match(page.innerHTML,/class="round-mean-rate" data-mean-rate="75">75%/);
 assert.equal(JSON.stringify(s.report),snapshot);assert.equal(actions(page.innerHTML,'flow.nav').length,0,'the report body does not duplicate the shell workflow');
 const first=actions(page.innerHTML,'treatment.open')[0];assert.equal(first.args.source,'report');
});

test('report actions select the first included unresolved target and disappear when all pass',()=>{
 const s=state(),html=reportActionsHTML(s);assert.match(html,/还有 2 个未达标/);
 assert.deepEqual(actions(html,'treatment.open')[0].args,{id:'T1',source:'report'});assert.equal(actions(html,'recheck.rewash').length,1);
 for(const t of s.targets.filter(t=>t.included))t.latest={passed:true};assert.equal(reportActionsHTML(s),'');
});

test('work and existing adjustment use the shell workflow and keep the slide entry without a jog pad',()=>{
 const Work=registry.get('mcv-work'),work=new Work();work.data={state:state()};
 assert.equal(actions(work.innerHTML,'flow.nav').length,0);assert.match(work.slots.get('#markers').innerHTML,/data-shape-context="work"/);
 for(const step of [1,3])assert.match(flowHTML(state(),{step}),new RegExp('data-current-step="'+step+'"'));
 const adjust=new Work();adjust.data={state:{...state(),adjustment:{active:true,base_position:{known:true,x_steps:0,y_steps:0},delta_steps:{x:0,y:0},delta_mm:{x:0,y:0}}}};
 assert.equal(actions(adjust.innerHTML,'flow.nav').length,0);assert.match(adjust.innerHTML,/data-action="slide\.open"/);
 assert.doesNotMatch(adjust.innerHTML,/data-action="jog"|adjust-pad|treatment-pad/);
});

test('new scrolling and shape styling preserve gesture policy and Delta 6 motion tokens',async()=>{
 const css=await readFile(new URL('../delta8.css',import.meta.url),'utf8');
 assert.match(css,/\.d8-report-target-section\{[^}]*overflow:auto;touch-action:pan-y;overscroll-behavior:none/);
 assert.match(css,/\.d8-target-shape\.selected \.d8-contour\{stroke-width:4/);
 assert.doesNotMatch(css,/transition\s*:\s*all\b/);assert.match(css,/var\(--dur-micro\)/);
});
