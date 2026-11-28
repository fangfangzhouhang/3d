// Run with node --test. Component rendering only; viewport geometry is checked in browser.
import test from 'node:test';
import assert from 'node:assert/strict';
const registry = new Map();
class TestElement {
 constructor(){this.innerHTML='';this.children=[];this._data=undefined}
 set data(value){this._data=value;this.render?.()}
 get data(){return this._data||{}}
 append(node){this.children.push(node)}
 querySelector(selector){
  const id=selector.startsWith('#')?selector.slice(1):null;
  if(!id||!this.innerHTML.includes(`id="${id}"`))return null;
  if(!this._slots)this._slots=new Map();
  if(!this._slots.has(selector))this._slots.set(selector,{children:[],append(node){this.children.push(node)}});
  return this._slots.get(selector);
 }
}
globalThis.HTMLElement = TestElement;
globalThis.customElements = {define:(name,ctor)=>registry.set(name,ctor)};
globalThis.document = {createElement:name=>new (registry.get(name)||TestElement)()};
const {deviceStatus,portraitStatus} = await import('../components.js');
const {pages} = await import('../pages.js');
function render(tag,data){const el=new (registry.get(tag))();el.data=data;return el.innerHTML}
test('recent operations show action and clock, IDs are opt-in drawer details',()=>{
 const data={id:'private-event',message:'raw receipt',operator_message:'向 +X 点动 320 步 · 已完成',time:Date.now()/1000};
 const recent=render('mcv-log',data);
 assert.ok(recent.includes(data.operator_message));assert.ok(!recent.includes(data.id));assert.ok(!recent.includes(data.message));
 assert.match(recent,/<time>\d{2}:\d{2}:\d{2}<\/time>/);
 const detail=render('mcv-log',{...data,details:true});
 assert.match(detail,/<details class="log-details">/);assert.ok(detail.includes(data.id));assert.ok(detail.includes(data.message));
});
test('arm is a single-action button, armed state cannot dispatch disarm',()=>{
 const idle=render('mcv-arm',{}),armed=render('mcv-arm',{armed:true}),demo=render('mcv-arm',{demo:true});
 assert.match(idle,/data-action="arm"/);assert.ok(idle.includes('武装一次'));
 assert.ok(!idle.includes('switch'));assert.ok(!armed.includes('disarm'));assert.match(armed,/disabled/);
 assert.match(demo,/data-action="demo"/);
});
test('disabled reason and armed banner are above the direction pad',()=>{
 const locked=render('mcv-jog-pad',{disabled:true,reason:'未武装'});
 assert.ok(locked.indexOf('未武装')<locked.indexOf('class="jog-pad'));
 assert.match(locked,/jog-pad unavailable/);assert.equal((locked.match(/ disabled/g)||[]).length,9);
 const armed=render('mcv-jog-pad',{armed:true});assert.match(armed,/armed-banner/);assert.ok(armed.includes('下一次移动有效'));
 assert.equal((armed.match(/ disabled/g)||[]).length,1);
 assert.ok(!render('mcv-jog-pad',{disabled:true,reason:'上一项操作尚未结束'}).includes('armed-banner'));
});
test('portrait brand summary retains all four named device states',()=>{
 const state={session:'test',camera:true,position:{known:false},pump:false};
 const html=portraitStatus(state);
 for(const name of ['相机','COM','XY','泵'])assert.ok(html.includes(name));
 assert.ok(html.includes(deviceStatus(state)));assert.match(html,/aria-label="设备状态"/);
});
test('log data is escaped in operator and details views',()=>{
 const html=render('mcv-log',{id:'<id>',message:'<script>',operator_message:'<action>',details:true});
 assert.ok(!html.includes('<script>'));assert.ok(!html.includes('<action>'));assert.ok(html.includes('&lt;id&gt;'));
});

function reportPage(state){const page=new (registry.get('mcv-report'))();page.data={id:'report',state};return page}
function slotHTML(page,id){return page._slots?.get('#'+id)?.children.map(node=>node.innerHTML).join('')||''}
function reportState(overrides={}){
 return {report:{protocol:'mcv-web-v1',mode:'mock',evidence:'synthetic_ui_scenario',before:3,processed:2,residual:1,
   physical_effect_verified:false,conclusion:'Mock 复检仍有目标',time:1794200000},targets:[],logs:[],...overrides};
}
test('report page is registered in the public navigation after panorama review',()=>{
 assert.deepEqual(pages.get('report'),{id:'report',title:'结果报告',component:'mcv-report',icon:'file-report',internal:false,navOrder:2});
});
test('report empty state has work navigation and no report content slots',()=>{
 const page=reportPage({report:null,targets:[],logs:[]}),html=page.innerHTML;
 assert.ok(html.includes('本轮还没有结果'));assert.match(html,/data-action="nav"[^>]*data-args="\{&quot;id&quot;:&quot;work&quot;\}"/);
 for(const forbidden of ['report-metrics','report-logs','<figure','<table','mcv-metric','mcv-log'])assert.ok(!html.includes(forbidden),forbidden);
});
test('zero residual preserves all zero counts without warning and renders real metric and log components',()=>{
 const input=reportState({report:{...reportState().report,before:0,processed:0,residual:0,conclusion:'Mock 复检未发现目标'},targets:[],logs:[{id:'hidden-id',message:'归档完成',operator_message:'Mock 结果已归档',time:1794200000}]});
 const snapshot=JSON.stringify(input),page=reportPage(input),html=page.innerHTML;
 assert.ok(!html.includes('report-warning'));assert.ok(html.includes('Mock 复检未发现目标'));
 assert.ok(html.includes('Mock 合成场景 · 非物理去除率 · 物理效果未验证'));
 assert.match(html,/data-epoch="1794200000"/);assert.match(html,/datetime="\d{4}-\d\d-\d\dT/);
 assert.ok(html.includes('mcv-web-v1'));
 const metrics=slotHTML(page,'report-metrics');
 for(const label of ['识别目标','已处理','复检残留'])assert.ok(metrics.includes(label));
 const metricNodes=page._slots.get('#report-metrics').children;
 assert.equal(metricNodes.length,3);assert.ok(metricNodes.every(node=>node.innerHTML.includes('>0 <small>处</small>')));
 const logs=slotHTML(page,'report-logs');assert.ok(logs.includes('Mock 结果已归档'));assert.ok(!logs.includes('hidden-id'));
 assert.equal(page._slots.get('#report-logs').children.length,1);assert.ok(!html.includes('<figure'));assert.ok(!html.includes('<table'));
 assert.equal(JSON.stringify(input),snapshot);
});
test('residual report warns and renders target table with coordinates and approved/cleaned semantics',()=>{
 const targets=[{id:'T&1',x:12.5,y:87.25,approved:true,cleaned:true},{id:'T2',x:0,y:0,approved:false,cleaned:false}];
 const page=reportPage(reportState({targets})),html=page.innerHTML;
 assert.match(html,/class="[^"]*report-warning/);assert.ok(html.includes('Mock 复检仍有目标'));
 assert.ok(html.includes('T&amp;1'));assert.ok(html.includes('12.5% / 87.3%'));assert.ok(html.includes('0.0% / 0.0%'));
 assert.ok(html.includes('✓'));assert.ok(html.includes('已批准'));assert.ok(html.includes('未批准'));assert.ok(html.includes('已处理'));assert.ok(html.includes('未处理'));
 const metricNodes=page._slots.get('#report-metrics').children;
 assert.deepEqual(metricNodes.map(node=>node.data.value),[3,2,1]);assert.equal(targets.length,2);
 assert.ok(!html.includes('<figure'));
});
test('report omits absent frame and empty target list, shows only newest eight log rows without IDs',()=>{
 const logs=Array.from({length:10},(_,i)=>({id:'event-'+i,message:'raw-'+i,operator_message:'action-'+i,time:1794200000+i,details:true}));
 const page=reportPage(reportState({frame:null,targets:[],logs})),html=page.innerHTML,rendered=slotHTML(page,'report-logs');
 assert.ok(!html.includes('<figure'));assert.ok(!html.includes('<table'));
 assert.equal(page._slots.get('#report-logs').children.length,8);
 assert.ok(rendered.includes('action-9'));assert.ok(rendered.includes('action-2'));assert.ok(!rendered.includes('action-1'));
 assert.ok(!rendered.includes('event-'));assert.ok(!rendered.includes('raw-'));
 const logNodes=page._slots.get('#report-logs').children;
 assert.deepEqual(logNodes.map(node=>node.data.operator_message),['action-9','action-8','action-7','action-6','action-5','action-4','action-3','action-2']);
 assert.ok(logNodes.every(node=>node.data.details===false));
});
test('report conclusion and log text are escaped',()=>{
 const page=reportPage(reportState({report:{...reportState().report,conclusion:'<script>no</script>'},logs:[{id:'<id>',message:'<raw>',operator_message:'<action>',time:1794200000}]}));
 const logs=slotHTML(page,'report-logs');
 assert.ok(page.innerHTML.includes('&lt;script&gt;no&lt;/script&gt;'));assert.ok(!page.innerHTML.includes('<script>'));
 assert.ok(logs.includes('&lt;action&gt;'));assert.ok(!logs.includes('<action>'));assert.ok(!logs.includes('&lt;id&gt;'));
});
