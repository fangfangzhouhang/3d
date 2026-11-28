import test from 'node:test';
import assert from 'node:assert/strict';
const registry=new Map();
globalThis.HTMLElement=class extends EventTarget{};
globalThis.customElements={define:(name,ctor)=>registry.set(name,ctor)};
globalThis.document={documentElement:{style:{}}};
const {SlideAlign,movementReason,segmentIntent,projectedRange,slideHTML}=await import('../slide-align.js');
await import('../app.js');
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-8,`${a} != ${b}`);
function state(x=0,y=0,extra={}){return {session:'same',steps_per_mm:320,max_steps:20000,armed:true,busy:false,stopped:false,confirmation:null,position:{known:true},treatment:{active:true,target_id:'T3',reference_mm:{x:0,y:0},nozzle_mm:{x,y}},targets:[{id:'T3',history:[]}],...extra}}
function view(s=state()){const v=new SlideAlign();v.state=s;v.online=true;v.preview={...s.treatment.nozzle_mm};v.schedule=()=>{};v.querySelector=()=>null;return v}

test('all original movement gates keep the same visible reasons, including once-only arming',()=>{
 assert.match(movementReason(state(),false),/桥未连接/);
 assert.match(movementReason(state(0,0,{armed:false})),/未武装：请先点击「武装一次」/);
 assert.match(movementReason(state(0,0,{busy:true})),/上一项操作尚未结束/);
 assert.match(movementReason(state(0,0,{position:{known:false}})),/位置未知/);
 assert.match(movementReason(state(0,0,{stopped:true})),/已停止/);
 assert.match(movementReason({...state(),treatment:{invalidated:true}}),/参考已失效/);
 assert.match(movementReason({...state(),treatment:{readonly:true}}),/只读目标/);
 assert.equal(movementReason(state()),'');
});
test('geometry projection uses the recorded image map; legacy scripted areas never imply a radius',()=>{
 const p={width_px:1200,height_px:800,range_mm:{width:30,height:20}},r={x:4,y:3};
 const range=projectedRange({shape:'rect',points:[[120,80],[240,80],[240,200],[120,200]]},p,r);
 assert.deepEqual(range.x,[-1,2]);assert.deepEqual(range.y,[-1,2]);
 assert.deepEqual(projectedRange({area_before:999999},p,r).x,[-.15,.15]);
 assert.deepEqual(projectedRange({radius_mm:.7},p,r).y,[-.7,.7]);
});
test('vector segments cap each axis independently and invert image Y only at intent conversion',()=>{
 assert.deepEqual(segmentIntent({x:-128,y:96},20000),{dx:-1,dy:-1,steps:128,axis_steps:[128,96]});
 assert.deepEqual(segmentIntent({x:20160,y:-24000},20000),{dx:1,dy:1,steps:20000,axis_steps:[20000,20000]});
 assert.deepEqual(segmentIntent({x:160,y:0},20000),{dx:1,dy:0,steps:160,axis_steps:[160,0]});
 assert.equal(segmentIntent({x:0,y:0},20000),null);
 assert.throws(()=>segmentIntent({x:1,y:0},0));assert.throws(()=>segmentIntent({x:1.5,y:0},20000));
});
test('no-target slide mode has platform sliders but no target or spray and recheck actions',()=>{
 const html=slideHTML({treatment:{target_id:null,reference_mm:{x:0,y:0}},targets:[],steps_per_mm:320,spray_coverage_radius_mm:.3,panorama:{width_px:600,height_px:600,range_mm:{width:6,height:6}}});
 assert.match(html,/data-mode="platform"/);assert.match(html,/data-axis="x"/);assert.match(html,/data-axis="y"/);
 assert.doesNotMatch(html,/slide-knob|data-slide-axis|data-action="target\.spray"|data-action="target\.recheck"/);
});
test('over-cap preview requires a new explicit arm and confirmation before its second segment',async()=>{
 const v=view(),calls=[];v.preview.x=63;v.pending={goal:{x:63,y:0},phase:'submit',flight:null};
 v.send=async(name,args)=>{calls.push({name,args});if(name==='arm')v.updateState(state(62.5,0));else v.updateState(state(v.state.treatment.nozzle_mm.x,0,{armed:false,busy:true,confirmation:{id:'one'}}));return true};
 await v.submitSegment();assert.deepEqual(calls,[{name:'jog',args:{dx:1,dy:0,steps:20000,axis_steps:[20000,0]}}]);
 v.updateState(state(62.5,0,{armed:false}));assert.equal(v.pending.phase,'next');near(v.preview.x,63);assert.equal(calls.length,1,'no automatic continuation or arming');
 await v.submitSegment();assert.equal(calls.length,1,'unarmed continuation cannot dispatch');
 const next={disabled:false,dataset:{slideLocal:'next'}};
 await v.localClick({target:{closest:selector=>selector==='[data-slide-local]'?next:null},stopPropagation(){}});
 assert.deepEqual(calls.map(c=>c.name),['jog','arm','jog']);assert.deepEqual(calls.at(-1).args,{dx:1,dy:0,steps:160,axis_steps:[160,0]});
 v.updateState(state(63,0,{armed:false}));assert.equal(v.pending,null);near(v.preview.x,63);
});
test('cancelled original confirmation restores the sole ledger without a reverse movement',async()=>{
 const v=view(),calls=[];v.preview.y=.5;v.pending={goal:{x:0,y:.5},phase:'submit',flight:null};
 v.send=async(name,args)=>{calls.push({name,args});v.updateState(state(0,0,{armed:false,busy:true,confirmation:{id:'cancel'}}));return true};
 await v.submitSegment();v.updateState(state(0,0,{armed:false}));
 assert.equal(v.pending,null);assert.deepEqual(v.preview,{x:0,y:0});assert.equal(calls.length,1);assert.match(v.message,/已撤销/);
});
test('pending position blocks spray and recheck before the HTTP transport, with a visible reason',async()=>{
 const shell=new (registry.get('mcv-shell'))(),messages=[];
 shell.querySelector=()=>({hasPending:true});shell.notify=text=>messages.push(text);
 assert.equal(await shell.send('target.spray',{id:'T3'}),false);
 assert.equal(await shell.send('target.recheck',{id:'T3'}),false);
 assert.equal(messages.length,2);assert.ok(messages.every(x=>x.includes('位置未落账')));
});

test('two different pointers accumulate axes concurrently; releasing one leaves the other active and sends no jog',()=>{
 const v=view(),calls=[];v.axis='x';v.send=(...args)=>calls.push(args);
 const track=axis=>({dataset:{axis},classList:{contains:()=>false},getBoundingClientRect:()=>({left:0,top:0,x:0,y:0,width:600,height:600}),setPointerCapture(){},hasPointerCapture:()=>true,releasePointerCapture(){}}),x=track('x'),y=track('y');
 const event=(target,id,cx,cy)=>({target:{closest:()=>target},button:0,pointerId:id,clientX:cx,clientY:cy,preventDefault(){}});
 v.pointerDown(event(x,11,300,20));v.pointerDown(event(y,22,20,300));
 v.pointerMove(event(x,11,400,20));v.pointerMove(event(y,22,20,350));
 near(v.preview.x,1);near(v.preview.y,.5);assert.equal(v.drags.size,2);
 v.pointerUp(event(x,11,400,20));assert.equal(v.drags.size,1);
 v.pointerMove(event(y,22,20,400));v.pointerUp(event(y,22,20,400));
 assert.deepEqual(v.preview,{x:1,y:1});assert.equal(v.drags.size,0);assert.equal(v.hasPending,true);assert.equal(v.pending,undefined);assert.deepEqual(calls,[]);
 v.undoPreview();assert.deepEqual(v.preview,{x:0,y:0});assert.equal(v.hasPending,false);assert.deepEqual(calls,[]);
});
test('pointer cancellation restores only its own axis to its prior preview and never cancels the other pointer',()=>{
 const v=view(),track=axis=>({dataset:{axis},classList:{contains:()=>false},getBoundingClientRect:()=>({left:0,top:0,x:0,y:0,width:600,height:600}),setPointerCapture(){},hasPointerCapture:()=>true,releasePointerCapture(){}});
 const event=(target,id,cx,cy)=>({target:{closest:()=>target},button:0,pointerId:id,clientX:cx,clientY:cy,preventDefault(){}}),x=track('x'),y=track('y');v.axis='x';v.preview={x:.2,y:.3};
 v.pointerDown(event(x,1,320,20));v.pointerDown(event(y,2,20,330));v.pointerMove(event(x,1,400,20));v.pointerMove(event(y,2,20,350));v.cancelDrag(1);
 near(v.preview.x,.2);near(v.preview.y,.5);assert.equal(v.drags.size,1);v.pointerUp(event(y,2,20,400));near(v.preview.y,1);
});

test('only explicit submit quantizes the accumulated vector and sends one 128/96 request',async()=>{
 const v=view(),calls=[];v.preview={x:-.4,y:.3};
 v.send=async(name,args)=>{calls.push({name,args});v.updateState(state(0,0,{armed:false,busy:true,confirmation:{id:'combined'}}));return true};
 assert.equal(v.pending,undefined);assert.equal(calls.length,0);
 await v.submitPreview();assert.deepEqual(calls,[{name:'jog',args:{dx:-1,dy:-1,steps:128,axis_steps:[128,96]}}]);
 assert.deepEqual(v.preview,{x:-.4,y:.3});v.updateState(state(-.4,.3,{armed:false}));assert.equal(v.pending,null);assert.equal(v.hasPending,false);
});

test('two over-cap axes retain their independent remainders and never auto-arm the next segment',async()=>{
 const v=view(),calls=[];v.preview={x:63,y:64};
 v.send=async(name,args)=>{calls.push({name,args});if(name==='arm')v.updateState(state(62.5,62.5));else v.updateState(state(v.state.treatment.nozzle_mm.x,v.state.treatment.nozzle_mm.y,{armed:false,busy:true,confirmation:{id:'segment'}}));return true};
 await v.submitPreview();assert.deepEqual(calls[0].args,{dx:1,dy:-1,steps:20000,axis_steps:[20000,20000]});
 v.updateState(state(62.5,62.5,{armed:false}));assert.equal(v.pending.phase,'next');assert.deepEqual(v.preview,{x:63,y:64});assert.equal(calls.length,1);
 const next={disabled:false,dataset:{slideLocal:'next'}};await v.localClick({target:{closest:s=>s==='[data-slide-local]'?next:null},stopPropagation(){}});
 assert.deepEqual(calls.map(c=>c.name),['jog','arm','jog']);assert.deepEqual(calls[2].args,{dx:1,dy:-1,steps:480,axis_steps:[160,480]});
 v.updateState(state(63,64,{armed:false}));assert.equal(v.pending,null);assert.deepEqual(v.preview,{x:63,y:64});
});
test('discarding remaining segments preserves the already confirmed ledger without reverse requests',async()=>{
 const v=view(),calls=[];v.preview={x:63,y:64};v.pending={goal:{x:63,y:64},phase:'submit',flight:null};
 v.send=async(name,args)=>{calls.push({name,args});v.updateState(state(0,0,{armed:false,busy:true,confirmation:{id:'first'}}));return true};
 await v.submitSegment();v.updateState(state(62.5,62.5,{armed:false}));const cancel={disabled:false,dataset:{slideLocal:'cancel'}};
 await v.localClick({target:{closest:s=>s==='[data-slide-local]'?cancel:null},stopPropagation(){}});
 assert.equal(v.pending,null);assert.deepEqual(v.preview,{x:62.5,y:62.5});assert.equal(calls.length,1);assert.deepEqual(v.state.treatment.nozzle_mm,{x:62.5,y:62.5});
});
