import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';

const registry=new Map();
globalThis.HTMLElement=class extends EventTarget{};
globalThis.customElements={define:(name,ctor)=>registry.set(name,ctor)};
globalThis.document={documentElement:{style:{}}};
const {SlideAlign,slideHTML,projectedRange,segmentIntent}=await import('../slide-align.js');
const {treatmentHTML}=await import('../treatment.js');
const {adjustmentHTML}=await import('../adjust.js');

const initial={kind:'initial',source:'脚本轮次',round:0,sequence:0,area_after:100,rate:0,passed:false};
const script={kind:'script_round',source:'脚本轮次',round:1,sequence:1,area_after:40,rate:60,passed:false};
const spray={kind:'处理台点喷',source:'处理台点喷',round:1,sequence:2,area_after:12,rate:88,passed:false};
const recheck={kind:'单目标复检',source:'单目标复检',round:1,sequence:3,area_after:12,rate:88,passed:false};
const target={id:'T3',shape:'rect',points:[[100,100],[200,100],[200,200],[100,200]],gx:3.75,gy:3.75,area_before:100,included:true,history:[initial,script,spray,recheck],latest:recheck};
function state(id='T3'){
 return {session:'same',phase:'done',busy:false,stopped:false,armed:true,max_steps:20000,steps_per_mm:320,confirmation:null,selected:'T3',position:{known:true,x_steps:0,y_steps:0},spray_coverage_radius_mm:1.2,
  panorama:id?{width_px:1200,height_px:800,range_mm:{width:30,height:20}}:null,
  targets:id?[structuredClone(target),{...structuredClone(target),id:'T6',included:false,history:[initial],latest:initial}]:[],
  treatment:{active:true,target_id:id,reference_mm:{x:3.75,y:3.75},nozzle_mm:{x:4.2,y:3.45},distance_mm:Math.hypot(.45,.3)}};
}
const action=(html,name)=>[...html.matchAll(/<button\b[^>]*data-action="([^"]+)"[^>]*>/g)].filter(m=>m[1]===name);
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-8,`${a} != ${b}`);

test('formal microadjust page has its own identity and no overlay or rotary input',()=>{
 const html=slideHTML(state());
 assert.match(html,/data-page-id="slide-align" data-target-id="T3" data-mode="target"/);
 assert.match(html,/滑动微调 · T3/);assert.match(html,/MOCK · 未接实机/);
 assert.doesNotMatch(html,/role="dialog"|aria-modal|slide-knob|data-slide-axis|精细旋钮/);
 assert.equal((html.match(/class="slide-axis-track"/g)||[]).length,2);
 assert.equal((html.match(/aria-valuemin="-3" aria-valuemax="3"/g)||[]).length,2);
});

test('target mode keeps bridge coverage, projection and manual operations without mutating bridge reads',()=>{
 const s=state(),before=JSON.stringify(s),html=slideHTML(s);
 assert.match(html,/class="slide-coverage" rx="48" ry="48"/);
 assert.match(html,/class="slide-projection"/);assert.match(html,/待实测/);
 assert.equal(action(html,'target.spray').length,1);assert.equal(action(html,'target.recheck').length,1);
 assert.match(html,/data-slide-local="submit"/);assert.match(html,/data-slide-local="undo"/);
 assert.equal(JSON.stringify(s),before);
});

test('no-target mode renders only platform references and never fabricates contamination or manual target actions',()=>{
 const s=state(null),before=JSON.stringify(s),html=slideHTML(s);
 assert.match(html,/data-target-id="" data-mode="platform"/);assert.match(html,/无目标模式/);
 assert.match(html,/class="platform-crop"/);assert.match(html,/平台脉冲账本网格/);
 assert.equal(action(html,'target.spray').length,0);assert.equal(action(html,'target.recheck').length,0);
 assert.doesNotMatch(html,/data-slide-distance|class="slide-result"|class="slide-verdict"|class="slide-coverage"|data-shape=|NaN|undefined/);
 assert.deepEqual(projectedRange(null,null,null),{x:[0,0],y:[0,0],source:'无目标平台模式'});
 assert.equal(JSON.stringify(s),before);
});

test('treatment has one row per target, shot counts and the unchanged three history sources',()=>{
 const s=state(),before=JSON.stringify(s),html=treatmentHTML(s);
 assert.equal(action(html,'treatment.select').length,2);
 assert.match(html,/T3/);assert.match(html,/T6/);assert.match(html,/已排除/);
 assert.match(html,/<span>1<small>点喷次数<\/small>/);
 for(const source of ['脚本轮次','处理台点喷','单目标复检'])assert.match(html,new RegExp('<td>'+source+'</td>'));
 assert.equal((html.match(/data-history-sequence=/g)||[]).length,4);
 assert.equal(action(html,'slide.open').length,1);assert.match(action(html,'slide.open')[0][0],/&quot;id&quot;:&quot;T3&quot;/);
 assert.equal(JSON.stringify(s),before);
});

test('treatment removes every retired movement, arm, zero, spray and recheck control',()=>{
 const html=treatmentHTML(state());
 for(const name of ['jog','arm','zero','target.spray','target.recheck'])assert.equal(action(html,name).length,0,name);
 assert.doesNotMatch(html,/mcv-jog-pad|treatment-pad|treatment-gears|treatment-arm|长按首步/);
 assert.match(html,/点喷和单污渍复检在微调页进行/);
});

test('main-flow adjustment keeps zero, confirmation and exit while entering slide by ID or null',()=>{
 const s=state(),a={active:true,step:'align',target_id:null,base_position:{known:true,x_steps:0,y_steps:0},delta_steps:{x:0,y:0},delta_mm:{x:0,y:0},view:{}};s.adjustment=a;
 let html=adjustmentHTML(s);
 assert.match(html,/无目标平台微调/);assert.match(action(html,'slide.open')[0][0],/&quot;id&quot;:null/);
 assert.equal(action(html,'zero').length,1);assert.equal(action(html,'adjust.exit').length,1);assert.equal(action(html,'adjust.next').length,1);
 assert.doesNotMatch(html,/mcv-jog-pad|id="adjust-pad"|adjust.gear|长按/);
 a.target_id='T3';html=adjustmentHTML(s);assert.match(action(html,'slide.open')[0][0],/&quot;id&quot;:&quot;T3&quot;/);
 a.step='confirm';a.delta_steps={x:128,y:-96};a.delta_mm={x:.4,y:-.3};html=adjustmentHTML(s);
 assert.equal(action(html,'adjust.commit').length,1);assert.equal(action(html,'adjust.cancel').length,1);assert.equal(action(html,'adjust.back').length,1);
 a.cancelling=true;a.remaining_moves=1;html=adjustmentHTML(s);assert.match(html,/id="adjust-arm"/);assert.equal(action(html,'adjust.cancel').length,1);
});

test('two axis pointers retain independent previews and never submit on release',()=>{
 const v=new SlideAlign();v.state=state(null);v.preview={x:3.75,y:3.75};v.online=true;v.schedule=()=>{};
 const calls=[];v.send=(...args)=>calls.push(args);
 const track=axis=>({dataset:{axis},getBoundingClientRect:()=>({left:0,top:0,width:600,height:600}),setPointerCapture(){},hasPointerCapture:()=>true,releasePointerCapture(){}});
 const ev=(target,id,x,y)=>({target:{closest:()=>target},button:0,pointerId:id,clientX:x,clientY:y,preventDefault(){}}),x=track('x'),y=track('y');
 v.pointerDown(ev(x,10,300,0));v.pointerDown(ev(y,20,0,300));v.pointerMove(ev(x,10,400,0));v.pointerMove(ev(y,20,0,350));
 near(v.preview.x,4.75);near(v.preview.y,4.25);assert.equal(v.drags.size,2);
 v.pointerUp(ev(x,10,400,0));assert.equal(v.drags.size,1);v.pointerMove(ev(y,20,0,400));v.cancelDrag(20);
 near(v.preview.x,4.75);near(v.preview.y,3.75);assert.deepEqual(calls,[]);
 v.undoPreview();assert.deepEqual(v.preview,v.state.treatment.nozzle_mm);assert.deepEqual(calls,[]);
});

test('unequal step vector, per-axis cap and explicit next-segment submit remain unchanged',()=>{
 assert.deepEqual(segmentIntent({x:-128,y:96},20000),{dx:-1,dy:-1,steps:128,axis_steps:[128,96]});
 assert.deepEqual(segmentIntent({x:20160,y:24000},20000),{dx:1,dy:-1,steps:20000,axis_steps:[20000,20000]});
 assert.deepEqual(segmentIntent({x:160,y:4000},20000),{dx:1,dy:-1,steps:4000,axis_steps:[160,4000]});
 assert.equal(segmentIntent({x:0,y:0},20000),null);
});

test('page CSS uses the same axis size without a fixed overlay, knob or retired treatment-pad selectors',async()=>{
 const slide=await readFile(new URL('../slide-align.css',import.meta.url),'utf8'),treatment=await readFile(new URL('../treatment.css',import.meta.url),'utf8');
 assert.match(slide,/grid-template-columns:var\(--slide-size\) 76px;grid-template-rows:var\(--slide-size\) 76px/);
 assert.doesNotMatch(slide,/slide-knob|slide-axis-choices|mcv-slide-align\{position:fixed/);
 assert.doesNotMatch(treatment,/jog-pad|treatment-controls|treatment-arm-row/);
});
