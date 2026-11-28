// Rendering and event dispatch tests. Actual geometry/lifecycle is checked by browser QA.
import test from 'node:test';
import assert from 'node:assert/strict';

const registry=new Map();
class TestElement {
 constructor(){this.innerHTML='';this.children=[];this._data={};this._slots=new Map()}
 set data(value){this._data=value;this.render?.()}
 get data(){return this._data}
 append(node){this.children.push(node)}
 querySelector(selector){
  if(!selector.startsWith('#')||!this.innerHTML.includes(`id="${selector.slice(1)}"`))return null;
  if(!this._slots.has(selector))this._slots.set(selector,{children:[],append(node){this.children.push(node)}});
  return this._slots.get(selector);
 }
}
globalThis.HTMLElement=TestElement;
globalThis.customElements={define:(name,ctor)=>registry.set(name,ctor)};
globalThis.document={createElement:name=>new (registry.get(name)||TestElement)()};
globalThis.location={hash:'#work'};
const {nav}=await import('../components.js');
const {pages}=await import('../pages.js');
const {adjustmentHTML,adjustmentScene,adjustmentPadData}=await import('../adjust.js');
const {reviewHTML,recheckHTML,panoramaScene,panoramaCoordinates,reportRoundsHTML,loopRoute}=await import('../loop.js');
await import('../app.js');

function adjustment(overrides={}) {
 return {session:'test',phase:'review',busy:false,armed:false,steps_per_mm:320,max_steps:20000,
  position:{known:true,x_steps:320,y_steps:0},targets:[{id:'T2',x:60.5,y:44}],
  adjustment:{active:true,step:'align',base_position:{known:true,x_steps:320,y_steps:0},
   delta_steps:{x:160,y:0},delta_mm:{x:.5,y:0},target_id:'T2',return_phase:'review',
   view:{width_mm:12.5,height_mm:9.375},cancelling:false,remaining_moves:0},...overrides};
}
function component(tag,data){const el=new (registry.get(tag))();el.data=data;return el}
function disabled(html,action){return new RegExp('data-action="'+action+'"[^>]*disabled').test(html)}
function click(action,args={}){return {target:{closest:selector=>selector==='[data-action]'?{dataset:{action,args:JSON.stringify(args)},disabled:false}:null}}}

test('B navigation inserts panorama review after work and retains a hidden independent jog page',()=>{
 const entries=[...pages.values()].filter(p=>p.navOrder!==null&&!p.internal).sort((a,b)=>a.navOrder-b.navOrder);
 assert.deepEqual(entries.map(p=>p.id),['work','review','report','home']);
 assert.equal(pages.get('jog').component,'mcv-jog');assert.equal(pages.get('jog').navOrder,null);
 assert.ok(!nav('work').includes('手动点动'));assert.equal(registry.has('mcv-jog'),true);
});

test('work combines both ledger axes in one position card with an adjustment entry',()=>{
 const state=adjustment({adjustment:null,targets:[],position:{known:true,x_steps:713,y_steps:-42}});
 const page=component('mcv-work',{state}),html=page.innerHTML;
 assert.equal((html.match(/position-card/g)||[]).length,1);assert.ok(html.includes('713'));assert.ok(html.includes('-42'));
 assert.ok(html.includes('平台位置 · 脉冲账本'));assert.ok(html.includes('data-action="adjust.enter"'));
 assert.deepEqual(page._slots.get('#metrics').children.map(n=>n.data.label),['对焦方差','污染目标']);
});

test('alignment reads delta in both units, has no navigation and disables next at zero',()=>{
 const s=adjustment(),html=adjustmentHTML(s,{gearMm:.5});
 assert.ok(html.includes('自动定位已暂停'));assert.ok(html.includes('ΔX +0.50 mm'));assert.ok(html.includes('+160 / 0 步'));
 assert.ok(!html.includes('<nav'));assert.equal(disabled(html,'adjust.next'),false);
 assert.equal(disabled(html,'zero'),true);
 const a={...s.adjustment,delta_steps:{x:0,y:0},delta_mm:{x:0,y:0}},zero=adjustmentHTML({...s,adjustment:a});
 assert.equal(disabled(zero,'adjust.next'),true);assert.equal(disabled(zero,'zero'),false);
 assert.ok(zero.includes('只重记参考点，不自动回零'));
});

test('shared jog pad retains the eight direction intents and renders delta only in its center',()=>{
 const s=adjustment({armed:true}),pad=component('mcv-jog-pad',adjustmentPadData(s)).innerHTML;
 assert.equal((pad.match(/data-action="jog"/g)||[]).length,8);
 assert.ok(pad.includes('本次偏移'));assert.ok(pad.includes('+0.50 , 0.00'));assert.ok(pad.includes('已武装 · 下一次移动有效'));
 assert.ok(pad.includes('&quot;dx&quot;:1,&quot;dy&quot;:0'));
 const unarmed=component('mcv-jog-pad',adjustmentPadData(adjustment())).innerHTML;
 assert.equal((unarmed.match(/ disabled/g)||[]).length,8);assert.ok(unarmed.includes('请先点击「武装一次」'));
});

test('double rings use bridge target and signed nominal view offsets without clipping or fake targets',()=>{
 const s=adjustment(),html=adjustmentScene(s);
 assert.ok(html.includes('left:60.5%;top:44%'));assert.ok(html.includes('left:64.5%;top:44%'));
 assert.ok(html.includes('ghost-ring'));assert.ok(html.includes('current-ring'));
 const shifted=adjustmentScene({...s,adjustment:{...s.adjustment,delta_mm:{x:5,y:1}}});
 assert.ok(shifted.includes('left:100.5%'));assert.ok(!shifted.includes('left:100%'));
 const empty=adjustmentScene({...s,targets:[]});assert.ok(empty.includes('当前无选中目标'));assert.ok(!empty.includes('current-ring'));
});

test('confirmation shows ledger-to-corrected values and both explicit exits from bridge delta',()=>{
 const s=adjustment(),html=adjustmentHTML({...s,adjustment:{...s.adjustment,step:'confirm'}});
 assert.ok(html.includes('账本 320 步'));assert.ok(html.includes('480 步'));assert.ok(html.includes('偏移 +0.50 mm · +160 步'));
 for(const action of ['adjust.commit','adjust.cancel','adjust.back'])assert.ok(html.includes('data-action="'+action+'"'));
 assert.ok(html.includes('无偏移'));assert.ok(!html.includes('<nav'));assert.ok(html.includes('<mcv-safety>'));
});

test('undo presents each remaining reverse intent and requires fresh explicit arm',()=>{
 const s=adjustment(),a={...s.adjustment,step:'confirm',cancelling:true,remaining_moves:2};
 const locked=adjustmentHTML({...s,adjustment:a}),armed=adjustmentHTML({...s,armed:true,adjustment:a});
 assert.ok(locked.includes('剩余 2 次反向意图'));assert.ok(locked.includes('id="adjust-arm"'));
 assert.equal(disabled(locked,'adjust.cancel'),true);assert.equal(disabled(armed,'adjust.cancel'),false);
 assert.equal(disabled(locked,'adjust.back'),true);assert.ok(!locked.includes('data-action="adjust.commit"'));
});

test('invalidated adjustment blocks movement and provides explicit reference recovery in both steps',()=>{
 const s=adjustment({armed:true,stopped:true}),a={...s.adjustment,invalidated:true};
 const page=component('mcv-work',{state:{...s,adjustment:a}});
 assert.equal(disabled(page.innerHTML,'zero'),false);assert.equal(disabled(page.innerHTML,'adjust.next'),true);
 assert.ok(page.innerHTML.includes('清除本次待确认偏移'));assert.ok(page.innerHTML.includes('不会自动回零'));
 assert.equal(page._slots.get('#adjust-arm').children[0].data.disabled,true);
 assert.equal(adjustmentPadData({...s,adjustment:a}).disabled,true);
 for(const cancelling of [false,true]){
  const html=adjustmentHTML({...s,adjustment:{...a,step:'confirm',cancelling}});
  assert.equal(disabled(html,'zero'),false);assert.equal(disabled(html,'adjust.cancel'),true);
  assert.equal(disabled(html,'adjust.back'),true);assert.ok(html.includes('人工对位后重新归零'));
  if(!cancelling)assert.equal(disabled(html,'adjust.commit'),true);
 }
});

test('shell dispatches fine adjustment through existing jog and bridge steps-per-mm',async()=>{
 const shell=new (registry.get('mcv-shell'))();shell.state=adjustment({steps_per_mm:640});shell.adjustGearMm=.5;shell.gear=160;
 const sent=[];shell.send=async(action,args)=>{sent.push({action,args});return true};
 await shell.click(click('jog',{dx:1,dy:0}));
 assert.deepEqual(sent,[{action:'jog',args:{dx:1,dy:0,steps:320}}]);
 shell.state={...shell.state,adjustment:null};await shell.click(click('jog',{dx:0,dy:-1}));
 assert.deepEqual(sent[1],{action:'jog',args:{dx:0,dy:-1,steps:160}});
});

test('shell submits commit/cancel/exit independently and never synthesizes an arm',async()=>{
 const shell=new (registry.get('mcv-shell'))();shell.state=adjustment();const sent=[];
 shell.send=async(action,args)=>{sent.push({action,args});return true};
 for(const action of ['adjust.exit','adjust.commit','adjust.cancel'])await shell.click(click(action));
 assert.deepEqual(sent.map(s=>s.action),['adjust.exit','adjust.commit','adjust.cancel']);
});

test('gear group is an in-page selection and active adjustment cannot navigate away',async()=>{
 const shell=new (registry.get('mcv-shell'))();shell.state=adjustment();shell.renderPage=()=>{};
 await shell.click(click('adjust.gear-group',{group:'coarse'}));assert.equal(shell.gearGroup,'coarse');assert.equal(shell.adjustGearMm,5);
 await shell.click(click('adjust.gear',{mm:20}));assert.equal(shell.adjustGearMm,20);
 const html=adjustmentHTML(shell.state,{gearGroup:shell.gearGroup,gearMm:shell.adjustGearMm});
 for(const label of ['5 mm','10 mm','20 mm'])assert.ok(html.includes(label));assert.ok(!html.includes('0.5 mm</button>'));
 shell.navigate('report');assert.equal(shell.route,'work');assert.equal(location.hash,'work');
});

function loopState(){
 const included=['T1','T2','T3','T5','T6'],cleared=['T1','T2','T5'],residual=['T3','T6'];
 return {phase:'review',busy:false,stopped:false,selected:'T3',included_count:5,target_count:6,
  detected_count:5,manual_count:1,excluded_count:1,current_round:1,
  panorama:{frame:'data:image/svg+xml,test',range_mm:{width:30,height:20},frame_count:255,duration_seconds:240,
   coordinate_system:'全图坐标 mm · 原点=左上标定点 · X向右/Y向下',evidence:'synthetic_ui_scenario',physical_effect_verified:false},
  targets:['T1','T2','T3','T4','T5','T6'].map((id,i)=>({id,gx:id==='T3'?18.24:3+i*2,gy:id==='T3'?9.6:4+i,
   source:id==='T6'?'manual':'detected',included:id!=='T4',verdicts:id==='T4'?[]:[{round:1,verdict:cleared.includes(id)?'cleared':'residual'}]})),
  recheck:{round:1,included_ids:included,cleared_ids:cleared,residual_ids:residual,rate:60,included_count:5,cleared_count:3,residual_count:2}};
}

test('panorama review reads scan metadata, included state, source and selected global coordinates',()=>{
 const s=loopState(),html=reviewHTML(s,{markMode:true});
 assert.ok(html.includes('255 帧'));assert.ok(html.includes('240 秒 · 非实际耗时'));
 assert.ok(html.includes('全图坐标 X 18.24 mm · Y 9.60 mm'));assert.ok(html.includes('已纳入 5 / 6 个目标'));
 assert.ok(html.includes('开始清洗 · 5 个目标'));assert.ok(html.includes('点图补标：开'));
 assert.match(html,/data-action="nav"[^>]*&quot;id&quot;:&quot;work&quot;[^>]*>← 工作页/);
 assert.match(html,/review-target excluded[^>]*data-target-id="T4"[^>]*&quot;included&quot;:true/);
 assert.match(html,/review-target included[^>]*data-target-id="T3"[^>]*&quot;included&quot;:false/);
 assert.match(html,/panorama-target manual[^>]*data-target-id="T6"/);
 assert.match(html,/panorama-target selected[^>]*data-target-id="T3"[^>]*left:60\.8%;top:48%/);
 assert.equal(disabled(html,'clean'),false);
 const none=reviewHTML({...s,included_count:0});assert.equal(disabled(none,'clean'),true);
 assert.ok(reviewHTML({...s,included_count:4}).includes('开始清洗 · 4 个目标'));
});

test('review without panorama provides the scan entry without inventing targets or dimensions',()=>{
 const html=reviewHTML({phase:'idle',targets:[]});
 assert.ok(html.includes('还没有扫描全图'));assert.ok(html.includes('前往工作页'));
 assert.ok(!html.includes('panorama-plane'));assert.ok(!html.includes('255'));
});

test('blank panorama click converts the shared image rectangle to bridge millimetres',async()=>{
 const s=loopState(),rect={left:400,top:100,width:1000,height:600};
 assert.deepEqual(panoramaCoordinates(rect,980,457,s.panorama),{gx:17.4,gy:11.9});
 assert.equal(panoramaCoordinates(rect,399,457,s.panorama),null);
 assert.equal(panoramaCoordinates({...rect,width:0},980,457,s.panorama),null);
 const shell=new (registry.get('mcv-shell'))();shell.state=s;shell.markMode=true;const sent=[];
 shell.send=async(action,args)=>{sent.push({action,args});return true};shell.renderPage=()=>{};
 const event={clientX:980,clientY:457,target:{closest:selector=>selector==='[data-action]'?{dataset:{action:'panorama.add'},getBoundingClientRect:()=>rect}:null}};
 await shell.click(event);assert.deepEqual(sent,[{action:'target.add',args:{gx:17.4,gy:11.9}}]);
 await shell.click(click('target.select',{id:'T3'}));assert.deepEqual(sent[1],{action:'target.select',args:{id:'T3'}});
 await shell.click(click('panorama.mark-toggle'));assert.equal(shell.markMode,false);await shell.click(event);assert.equal(sent.length,2);
 shell.markMode=true;shell.state={...s,phase:'recheck_decision'};await shell.click(event);assert.equal(sent.length,2);
});

test('first recheck displays the bridge rate, fraction, residual-only decision and ID verdicts',()=>{
 const s={...loopState(),phase:'recheck_decision'},html=recheckHTML(s);
 assert.ok(html.includes('data-rate="60">60%'));assert.ok(html.includes('3 / 5 个目标达标'));
 assert.ok(html.includes('再洗一轮 · 仅残留 2 个'));assert.equal(disabled(html,'recheck.rewash'),false);
 for(const [id,result] of [['T1','cleared'],['T2','cleared'],['T3','residual'],['T5','cleared'],['T6','residual']]){
  assert.ok(html.includes('data-target-id="'+id+'" data-verdict="'+result+'"'));
 }
 assert.ok(!html.includes('data-target-id="T4"'));assert.equal((html.match(/verdict-badge/g)||[]).length,5);
 assert.equal((html.match(/aria-hidden="true">!<\/span>/g)||[]).length,2);
 assert.ok(html.includes('data-action="adjust.enter"'));assert.equal(disabled(html,'recheck.finish'),false);
 assert.ok(html.includes('synthetic_ui_scenario'));assert.ok(html.includes('data-physical-effect-verified="false"'));
});

test('second round renders only its two included IDs and disables rewash at zero residual',()=>{
 const s=loopState();s.phase='recheck_decision';s.recheck={round:2,included_ids:['T3','T6'],cleared_ids:['T3','T6'],residual_ids:[],rate:100,included_count:2,cleared_count:2,residual_count:0};
 s.targets.forEach(t=>{if(['T3','T6'].includes(t.id))t.verdicts.push({round:2,verdict:'cleared'})});
 const html=recheckHTML(s);assert.ok(html.includes('100%'));assert.ok(html.includes('2 / 2 个目标达标'));
 assert.equal(disabled(html,'recheck.rewash'),true);assert.equal(disabled(html,'recheck.finish'),false);
 assert.equal((html.match(/class="recheck-verdict"/g)||[]).length,2);assert.equal((html.match(/class="verdict-badge"/g)||[]).length,2);
 assert.ok(!html.includes('data-target-id="T1"'));
});

test('workflow phase routing preserves the recheck decision after both adjustment exits',()=>{
 assert.equal(loopRoute({phase:'review'},{phase:'scanning'},'work'),'review');
 assert.equal(loopRoute({phase:'cleaning'},{phase:'review'},'review'),'work');
 assert.equal(loopRoute({phase:'recheck_decision'},{phase:'rechecking'},'work'),'review');
 assert.equal(loopRoute({phase:'recheck_decision',adjustment:{active:true}},{phase:'recheck_decision'},'review'),'work');
 assert.equal(loopRoute({phase:'recheck_decision',adjustment:null},{phase:'recheck_decision',adjustment:{active:true}},'work'),'review');
 assert.equal(loopRoute({phase:'done',report:{}},{phase:'recheck_decision'},'review'),'report');
 assert.equal(loopRoute({phase:'review'},{phase:'review'},'home'),'home');
});

test('report appends rounds without replacing legacy remaining counts or classifying excluded targets as cleared',()=>{
 const first=loopState().recheck,second={round:2,included_ids:['T3','T6'],cleared_ids:['T3','T6'],residual_ids:[],rate:100,included_count:2,cleared_count:2,residual_count:0};
 const report={before:6,processed:5,residual:1,time:1,conclusion:'Mock 完成',mode:'mock',protocol:'mcv-web-v1',evidence:'synthetic_ui_scenario',physical_effect_verified:false,rounds:[first,second],rounds_count:2,excluded_ids:['T4']};
 const page=component('mcv-report',{state:{report,targets:[],logs:[]}}),html=page.innerHTML;
 assert.deepEqual(page._slots.get('#report-metrics').children.map(n=>n.data.value),[6,5,1]);
 assert.ok(html.includes('report-warning'));assert.ok(html.includes('data-rounds-count="2"'));assert.ok(html.includes('data-round="1"'));assert.ok(html.includes('data-round="2"'));
 for(const text of ['60%','100%','3 / 5','2 / 2','T3、T6','审核排除目标：T4，未清洗'])assert.ok(html.includes(text),text);
 assert.ok(html.indexOf('report-rounds')>html.indexOf('report-log-section'));
 assert.equal(reportRoundsHTML({}), '');
 const escaped=reportRoundsHTML({...report,excluded_ids:['<img onerror=bad>']});assert.ok(escaped.includes('&lt;img onerror=bad&gt;'));assert.ok(!escaped.includes('<img onerror'));
});
