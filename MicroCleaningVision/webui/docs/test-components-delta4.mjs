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
globalThis.history={replaceState:(_state,_title,url)=>{location.hash=url.replace(/^#/,'')}};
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

// Script areas are test fixtures; rendering must read bridge display fields.
function round(number,ids,after){
 const before={T1:120,T2:86,T3:210,T5:64,T6:150};
 const per_target=ids.map(id=>{const rate=(1-after[id]/before[id])*100;return {id,area_before:before[id],area_after:after[id],rate,rate_display:Math.round(rate),passed:rate>=90}});
 const mean_rate=per_target.reduce((sum,t)=>sum+t.rate,0)/per_target.length;
 return {round:number,included_ids:ids,per_target,mean_rate,mean_rate_display:Math.round(mean_rate),below_ids:per_target.filter(t=>!t.passed).map(t=>t.id),pass_rate:90};
}
function firstRound(){return round(1,['T1','T2','T3','T5','T6'],{T1:0,T2:3,T3:122,T5:0,T6:98})}
function secondRound(){return round(2,['T3','T6'],{T3:8,T6:0})}
function loopState(){
 const recheck=firstRound();
 return {phase:'review',busy:false,stopped:false,selected:'T3',included_count:5,target_count:6,
  detected_count:5,manual_count:1,excluded_count:1,current_round:1,
  panorama:{frame:'data:image/svg+xml,test',range_mm:{width:30,height:20},frame_count:255,duration_seconds:240,
   coordinate_system:'全图坐标 mm · 原点=左上标定点 · X向右/Y向下',evidence:'synthetic_ui_scenario',physical_effect_verified:false},
  targets:['T1','T2','T3','T4','T5','T6'].map((id,i)=>({id,gx:id==='T3'?18.24:3+i*2,gy:id==='T3'?9.6:4+i,
   source:id==='T6'?'manual':'detected',included:id!=='T4',verdicts:id==='T4'?[]:[{round:1,...recheck.per_target.find(t=>t.id===id)}]})),recheck};
}
function reportState(rounds=[firstRound(),secondRound()]){
 return {report:{before:5,processed:5,residual:0,time:1794200000,conclusion:'Mock 纳入目标全部达标',mode:'mock',protocol:'mcv-web-v1',evidence:'synthetic_ui_scenario',physical_effect_verified:false,rounds,rounds_count:rounds.length,excluded_ids:['T4']},targets:[],logs:[]};
}

test('panorama review reads scan metadata, included state, source and selected coordinates',()=>{
 const s=loopState(),html=reviewHTML(s,{markMode:true});
 assert.ok(html.includes('255 帧'));assert.ok(html.includes('240 秒 · 非实际耗时'));
 assert.ok(html.includes('全图坐标 X 18.24 mm · Y 9.60 mm'));assert.ok(html.includes('已纳入 5 / 6 个目标'));
 assert.ok(html.includes('开始清洗 · 5 个目标'));assert.ok(html.includes('点图补标：开'));
 assert.match(html,/review-target excluded[^>]*data-target-id="T4"[^>]*&quot;included&quot;:true/);
 assert.match(html,/review-target included[^>]*data-target-id="T3"[^>]*&quot;included&quot;:false/);
 assert.match(html,/panorama-target manual[^>]*data-target-id="T6"/);
 assert.equal(disabled(html,'clean'),false);assert.equal(disabled(reviewHTML({...s,included_count:0}),'clean'),true);
});

test('review without panorama provides entry without inventing targets',()=>{
 const html=reviewHTML({phase:'idle',targets:[]});assert.ok(html.includes('还没有扫描全图'));
 assert.ok(html.includes('前往工作页'));assert.ok(!html.includes('panorama-plane'));
});

test('blank panorama click maps coordinates and dispatches manual target intent',async()=>{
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

test('first recheck renders 75 average and individual 100 97 42 100 35 with checked and warning badges',()=>{
 const s={...loopState(),phase:'recheck_decision'},html=recheckHTML(s);
 assert.ok(html.includes('data-rate="75"'));assert.ok(html.includes('>75%</strong>'));
 assert.ok(html.includes('第 1 轮 · 纳入 5 个目标'));assert.ok(html.includes('逐个目标按面积去除率计算'));
 assert.ok(html.includes('达标线 90%'));assert.ok(!html.includes('达标目标数 ÷ 本轮纳入目标数'));
 assert.ok(html.includes('再洗一轮 · 仅未达标 2 个'));assert.equal(disabled(html,'recheck.rewash'),false);
 for(const [id,rate,passed] of [['T1',100,true],['T2',97,true],['T3',42,false],['T5',100,true],['T6',35,false]]){
  const row=html.match(new RegExp('<div class="recheck-verdict" data-target-id="'+id+'"[^>]*>.*?</div>'))?.[0];
  assert.ok(row,id);assert.ok(row.includes('data-rate="'+rate+'"'));assert.ok(row.includes('data-passed="'+passed+'"'));
  assert.ok(row.includes(rate+'% · '+(passed?'达标':'未达标')));
 }
 assert.ok(!html.includes('data-target-id="T4"'));assert.equal((html.match(/verdict-badge/g)||[]).length,5);
 assert.equal((html.match(/aria-hidden="true">!<\/span>/g)||[]).length,2);
 assert.equal((html.match(/class="verdict-badge" aria-hidden="true">✓<\/span>/g)||[]).length,3);
 assert.ok(html.includes('data-action="adjust.enter"'));assert.equal(disabled(html,'recheck.finish'),false);
 assert.ok(html.includes('Mock 脚本面积 · 非实测去除率'));
 assert.ok(html.includes('synthetic_ui_scenario'));assert.ok(html.includes('data-physical-effect-verified="false"'));
});

test('second recheck renders only T3 T6 at 96 100 and average 98 with disabled all-passed rewash',()=>{
 const s={...loopState(),phase:'recheck_decision',recheck:secondRound()},html=recheckHTML(s);
 assert.ok(html.includes('>98%</strong>'));assert.ok(html.includes('第 2 轮 · 纳入 2 个目标'));
 assert.ok(html.includes('96% · 达标'));assert.ok(html.includes('100% · 达标'));
 assert.equal(disabled(html,'recheck.rewash'),true);assert.ok(html.includes('全部达标 · 无需再洗'));
 assert.equal(disabled(html,'recheck.finish'),false);
 assert.equal((html.match(/class="recheck-verdict"/g)||[]).length,2);assert.equal((html.match(/class="verdict-badge"/g)||[]).length,2);
 assert.ok(!html.includes('data-target-id="T1"'));assert.ok(!html.includes('aria-hidden="true">!</span>'));
});

test('display fields and below_ids override conflicting obsolete count and rate fields',()=>{
 const s=loopState();s.phase='recheck_decision';s.recheck={...s.recheck,mean_rate:12.34,mean_rate_display:12,pass_rate:88,rate:99,residual_count:999,below_ids:[]};
 s.recheck.per_target=s.recheck.per_target.map(t=>({...t,rate_display:17}));
 const html=recheckHTML(s);assert.ok(html.includes('>12%</strong>'));assert.ok(html.includes('17% · 达标'));
 assert.ok(html.includes('达标线 88%'));assert.ok(!html.includes('99%'));assert.equal(disabled(html,'recheck.rewash'),true);
 assert.ok(!html.includes('999'));assert.ok(!html.includes('12.34%'));
});

test('busy and stopped states disable both human decisions',()=>{
 for(const lock of [{busy:true},{stopped:true}]){
  const html=recheckHTML({...loopState(),phase:'recheck_decision',...lock});
  assert.equal(disabled(html,'recheck.rewash'),true);assert.equal(disabled(html,'recheck.finish'),true);
 }
});

test('phase routing preserves recheck decision after both adjustment exits',()=>{
 assert.equal(loopRoute({phase:'review'},{phase:'scanning'},'work'),'review');
 assert.equal(loopRoute({phase:'cleaning'},{phase:'review'},'review'),'work');
 assert.equal(loopRoute({phase:'recheck_decision'},{phase:'rechecking'},'work'),'review');
 assert.equal(loopRoute({phase:'recheck_decision',adjustment:{active:true}},{phase:'recheck_decision'},'review'),'work');
 assert.equal(loopRoute({phase:'recheck_decision',adjustment:null},{phase:'recheck_decision',adjustment:{active:true}},'work'),'review');
 assert.equal(loopRoute({phase:'done',report:{}},{phase:'recheck_decision'},'review'),'report');
});

test('report reads excluded-free topbar counts and every round and target percentage',()=>{
 const state=reportState(),page=component('mcv-report',{state}),html=page.innerHTML;
 assert.deepEqual(page._slots.get('#report-metrics').children.map(n=>n.data.value),[5,5,0]);
 assert.ok(!html.includes('report-warning'));assert.ok(html.includes('data-rounds-count="2"'));
 for(const r of state.report.rounds){
  const row=html.match(new RegExp('<tr data-round="'+r.round+'">.*?</tr>'))?.[0];assert.ok(row);
  assert.ok(row.includes('>'+r.mean_rate_display+'%</td>'));
  for(const t of r.per_target){assert.ok(row.includes('data-round-target-id="'+t.id+'" data-rate="'+t.rate_display+'"'));assert.ok(row.includes('>'+t.rate_display+'%</strong>'))}
 }
 assert.ok(html.includes('T3、T6'));assert.ok(html.includes('全部达标'));assert.ok(html.includes('审核排除目标：T4，未清洗'));
 assert.ok(html.includes('顶栏计数与结论仅统计未被人工排除的目标'));
 assert.ok(html.indexOf('report-rounds')>html.indexOf('report-log-section'));
 assert.ok(!html.includes('达标目标数 ÷ 本轮纳入目标数'));assert.ok(html.includes('Mock 脚本面积 · 非实测去除率'));
 assert.equal(reportRoundsHTML({}), '');
});

test('report empty, zero residual and residual-warning states retain Delta 2 behavior',()=>{
 const empty=component('mcv-report',{state:{report:null,targets:[],logs:[]}}).innerHTML;
 assert.ok(empty.includes('本轮还没有结果'));assert.ok(empty.includes('前往工作页'));assert.ok(!empty.includes('report-metrics'));
 const zero=reportState([]);zero.report={...zero.report,before:0,processed:0,residual:0,conclusion:'Mock 无目标'};
 const zeroPage=component('mcv-report',{state:zero});assert.deepEqual(zeroPage._slots.get('#report-metrics').children.map(n=>n.data.value),[0,0,0]);
 assert.ok(!zeroPage.innerHTML.includes('report-warning'));
 const warning=reportState([firstRound()]);warning.report={...warning.report,residual:2,conclusion:'Mock 复检仍有目标'};
 const page=component('mcv-report',{state:warning});assert.ok(page.innerHTML.includes('report-warning'));assert.ok(page.innerHTML.includes('Mock 复检仍有目标'));
 assert.deepEqual(page._slots.get('#report-metrics').children.map(n=>n.data.value),[5,5,2]);
});

test('report IDs and exclusions escape HTML while preserving source data',()=>{
 const state=reportState();state.report.rounds[0].per_target[0].id='<img onerror=bad>';state.report.excluded_ids=['<excluded>'];
 const snapshot=JSON.stringify(state),html=component('mcv-report',{state}).innerHTML;
 assert.ok(html.includes('&lt;img onerror=bad&gt;'));assert.ok(!html.includes('<img onerror'));
 assert.ok(html.includes('&lt;excluded&gt;'));assert.equal(JSON.stringify(state),snapshot);
});
