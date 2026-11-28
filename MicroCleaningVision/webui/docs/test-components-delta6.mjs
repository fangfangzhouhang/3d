// Delta 6 presentation and event timing; no device, camera or serial transport.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const read=name=>readFile(new URL('../'+name,import.meta.url),'utf8');
const motion=await import('../motion.js');

class Classes{
 constructor(){this.values=new Set()}
 add(...names){names.forEach(x=>this.values.add(x))}
 remove(...names){names.forEach(x=>this.values.delete(x))}
 contains(name){return this.values.has(name)}
 toggle(name,value){if(value??!this.contains(name))this.add(name);else this.remove(name)}
}
function element(text='0',dataset={}){
 const animations=[];
 return {textContent:text,dataset,classList:new Classes(),style:{},animations,
  animate(frames,options){const a={frames,options,cancelled:false,cancel(){this.cancelled=true},finished:Promise.resolve()};animations.push(a);return a}};
}
function frames(){
 let next=0;const pending=new Map(),oldRaf=globalThis.requestAnimationFrame,oldCancel=globalThis.cancelAnimationFrame;
 globalThis.requestAnimationFrame=fn=>{pending.set(++next,fn);return next};
 globalThis.cancelAnimationFrame=id=>pending.delete(id);
 return {at(time){const now=[...pending.values()];pending.clear();now.forEach(fn=>fn(time))},pending,
  restore(){globalThis.requestAnimationFrame=oldRaf;globalThis.cancelAnimationFrame=oldCancel}};
}
function clock(){
 let now=0,id=0;const jobs=new Map();
 return {setTimeout(fn,delay){jobs.set(++id,{at:now+delay,fn});return id},clearTimeout(id){jobs.delete(id)},
  tick(delta){const until=now+delta;for(;;){const next=[...jobs.entries()].filter(([,j])=>j.at<=until).sort((a,b)=>a[1].at-b[1].at||a[0]-b[0])[0];if(!next)break;now=next[1].at;jobs.delete(next[0]);next[1].fn()}now=until},jobs};
}

test('motion tokens exist, transitions reference tokens and no transition-all is introduced',async()=>{
 const tokens=await read('tokens.css'),css=await read('styles.css');
 for(const [name,value] of [['micro',120],['short',220],['long',420]]){
  assert.match(tokens,new RegExp('--dur-'+name+'\\s*:\\s*'+value+'ms'));
  assert.ok(css.includes('var(--dur-'+name+')'),'CSS must consume '+name);
 }
 assert.match(tokens,/--ease-(?:in|exit)\s*:/);assert.match(tokens,/--ease-(?:out|enter)\s*:/);
 assert.doesNotMatch(css,/transition\s*:\s*all\b/i);
 const addition=css.slice(css.indexOf('/* Delta 6'));
 assert.ok(addition.length>100,'named Delta 6 interaction section');
 for(const declaration of addition.matchAll(/(?:transition|animation)(?:-duration|-delay)?\s*:\s*([^;}]+)/g)){
  if(/(?:^|\s)\d+(?:\.\d+)?m?s\b/.test(declaration[1]))assert.ok(declaration[1].includes('var('),'new timing must reference tokens: '+declaration[0]);
 }
});

test('all shared click targets get 1px press and disabled elements are opacity-only with no hit testing',async()=>{
 const css=await read('styles.css');
 assert.match(css,/:active[\s\S]*?transform\s*:\s*translateY\(1px\)/);
 const section=css.slice(css.indexOf('/* Delta 6'));
 assert.match(section,/\[disabled\]|:disabled/);assert.match(section,/opacity\s*:\s*\.55/);assert.match(section,/pointer-events\s*:\s*none/);
 assert.match(section,/\[data-action\]/);assert.match(section,/\[data-logo\]/);
});

test('hold SVG is a hidden absolute overlay and shell wires visual start and cancellation to existing hold',async()=>{
 const app=await read('app.js'),css=await read('styles.css');
 assert.match(app,/decorateHoldTargets\(/);assert.match(app,/startHoldVisual\(/);assert.match(app,/stopHoldVisual\(/);
 assert.match(app,/4000\)/);assert.match(app,/pointerup/);assert.match(app,/pointercancel/);assert.match(app,/pointerleave/);
 let inserted='';const target={querySelector:()=>null,insertAdjacentHTML:(where,html)=>{assert.equal(where,'beforeend');inserted=html}};
 motion.decorateHoldTargets({querySelectorAll:()=>[target]});
 assert.match(inserted,/<svg[^>]+class="d6-hold-ring"/);assert.match(inserted,/<circle[^>]+pathLength="1"/);assert.match(inserted,/aria-hidden="true"/);
 assert.match(css,/\.d6-hold-ring\s*\{[^}]*position\s*:\s*absolute/s);
 assert.match(css,/\.d6-hold-ring\s*\{[^}]*pointer-events\s*:\s*none/s);
});

test('rollNumber uses ease-out frames and preserves exact authoritative final formatting',()=>{
 const f=frames(),el=element('89.7%',{rollDecimals:'1',rollSuffix:'%'});
 try{
  motion.rollNumber(el,0,89.7,700);f.at(0);assert.equal(el.textContent,'0.0%');
  f.at(350);const halfway=parseFloat(el.textContent);assert.ok(halfway>44.85&&halfway<89.7,'ease-out leads linear progress');
  f.at(700);assert.equal(el.textContent,'89.7%');assert.equal(f.pending.size,0);assert.equal(el.classList.contains('d6-rolling'),false);
 }finally{f.restore()}
});

test('rollNumber cancellation and overlapping updates never restore an obsolete value',()=>{
 const f=frames(),el=element('+160',{rollSigned:'true'});
 try{
  const cancel=motion.rollNumber(el,0,160,400);f.at(0);f.at(100);const stopped=el.textContent;cancel();f.at(400);assert.equal(el.textContent,stopped);
  el.textContent='-40';motion.rollNumber(el,160,-40,400);f.at(500);f.at(900);assert.equal(el.textContent,'-40');
  el.textContent='12';motion.rollNumber(el,0,12,400);f.at(1000);el.textContent='24';motion.rollNumber(el,12,24,400);f.at(1100);f.at(1500);assert.equal(el.textContent,'24');
 }finally{f.restore()}
});

test('reduced motion exposes final number immediately and uses a 150ms opacity fade',()=>{
 const old=globalThis.matchMedia;globalThis.matchMedia=()=>({matches:true});
 const el=element('+0.50',{rollDecimals:'2'});
 try{motion.rollNumber(el,0,.5,700);assert.equal(el.textContent,'+0.50');assert.deepEqual(el.animations[0].frames,[{opacity:0},{opacity:1}]);assert.equal(el.animations[0].options.duration,150)}finally{globalThis.matchMedia=old}
});

test('numeric snapshot and rerender use displayed values without mutating the authoritative dataset',()=>{
 const f=frames(),before=element('0.25',{rollKey:'delta-x',rollValue:'.5',rollDecimals:'2'}),after=element('1.00',{rollKey:'delta-x',rollValue:'1',rollDecimals:'2',rollDuration:'--dur-number'});
 try{
  const prior=motion.snapshotNumbers({querySelectorAll:()=>[before]});assert.equal(prior.get('delta-x'),.25);
  motion.animateNumbers({querySelectorAll:()=>[after]},prior);f.at(0);assert.equal(after.textContent,'0.25');assert.equal(after.dataset.rollValue,'1');f.at(400);assert.equal(after.textContent,'1.00');
 }finally{f.restore()}
});

test('replacing a view cancels every old numeric frame and leaves its displayed snapshot stable',()=>{
 const f=frames(),x=element('320',{rollKey:'x',rollValue:'320'}),y=element('-160',{rollKey:'y',rollValue:'-160'});
 try{
  motion.rollNumber(x,0,320,400);motion.rollNumber(y,0,-160,400);f.at(0);f.at(100);
  const prior=[x.textContent,y.textContent];motion.stopNumberAnimations({querySelectorAll:()=>[x,y]});
  assert.equal(f.pending.size,0);f.at(400);assert.deepEqual([x.textContent,y.textContent],prior);
  assert.equal(x.classList.contains('d6-rolling'),false);assert.equal(y.classList.contains('d6-rolling'),false);
 }finally{f.restore()}
});

test('recheck stagger is 30ms per index, 220ms per row, with status fade after landing',async()=>{
 const css=await read('styles.css'),loop=await read('loop.js'),app=await read('app.js');
 assert.match(loop,/data-d6-row-index/);assert.match(app,/classList\.add\('d6-row-enter'\)/);assert.match(app,/--d6-row-index/);
 assert.match(css,/--d6-row-index/);assert.match(css,/--dur-stagger/);assert.match(css,/\.d6-row-enter[\s\S]*?var\(--dur-short\)/);
 assert.match(css,/\.d6-row-tone/);assert.match(css,/animation-delay[^;]*var\(--dur-short\)/);
 const tokens=await read('tokens.css');assert.match(tokens,/--dur-stagger\s*:\s*calc\(var\(--dur-micro\)\s*(?:\/\s*4|\*\s*\.25)\)/);
});

test('modal entry/exit recipes share keyframes and the existing report structure gets entry motion',async()=>{
 const css=await read('styles.css'),loop=await read('loop.js');
 for(const name of ['d6-scrim-in','d6-dialog-in'])assert.ok(css.includes('@keyframes '+name));
 assert.match(css,/scale\(\.96\)/);assert.match(css,/d6-closing/);assert.match(css,/--dur-exit/);
 assert.match(loop,/d6-report-enter/);assert.match(css,/\.d6-report-enter[\s\S]*?var\(--dur-short\)/);
 assert.match(css,/@media\s*\(prefers-reduced-motion:\s*reduce\)/);
 assert.match(css,/--dur-reduced/);assert.match(css,/transform\s*:\s*none\s*!important/);
});

test('shell drops direction repeat handlers without changing hold or transport boundaries',async()=>{
 const app=await read('app.js');
 assert.doesNotMatch(app,/stepRepeater|createStepRepeater|consumeClick|jogStep|data-action="jog"/);
 assert.match(app,/holdTimer|holdActive|startHold/);assert.doesNotMatch(app,/serial\.write|MOVEXY|WebSocket/);
});

test('pending button restores its prior disabled state and removes the spinner after receipt',()=>{
 let spinner=null;const b=element('开始清洗');b.disabled=false;b.setAttribute=(name,value)=>b[name]=value;b.removeAttribute=name=>delete b[name];b.querySelector=()=>spinner;b.insertAdjacentHTML=()=>{spinner={remove(){spinner=null}}};
 motion.setPendingButton(b,true);assert.equal(b.disabled,true);assert.equal(b['aria-busy'],'true');assert.ok(spinner);assert.equal(b.classList.contains('d6-loading'),true);
 motion.setPendingButton(b,false);assert.equal(b.disabled,false);assert.equal(b['aria-busy'],undefined);assert.equal(spinner,null);assert.equal(b.textContent,'开始清洗');
 b.disabled=true;motion.setPendingButton(b,true);motion.setPendingButton(b,false);assert.equal(b.disabled,true);
});

test('pending updates are idempotent and never enable an unrelated disabled button',()=>{
 let spinner=null;const b=element('打开摄像头');b.disabled=false;b.setAttribute=(name,value)=>b[name]=value;b.removeAttribute=name=>delete b[name];b.querySelector=()=>spinner;b.insertAdjacentHTML=()=>{spinner={remove(){spinner=null}}};
 motion.setPendingButton(b,true);motion.setPendingButton(b,true);motion.setPendingButton(b,false);assert.equal(b.disabled,false);
 b.disabled=true;motion.setPendingButton(b,false);assert.equal(b.disabled,true,'untouched gate remains disabled');
});

test('snapshot ignores numeric count suffixes instead of merging included and total values',()=>{
 const el=element('已纳入 3 / 5 个目标',{rollKey:'included',rollValue:'3',rollPrefix:'已纳入 ',rollSuffix:' / 5 个目标'});
 assert.equal(motion.snapshotNumbers({querySelectorAll:()=>[el]}).get('included'),3);
});

const registry=new Map();
globalThis.HTMLElement=class extends EventTarget{};
globalThis.customElements={define:(name,ctor)=>registry.set(name,ctor)};
globalThis.document={documentElement:{style:{}}};
await import('../app.js');
const shell=()=>new (registry.get('mcv-shell'))();

test('rendered recheck metadata preserves source order, rates, verdicts and 700ms durations',async()=>{
 const {recheckHTML}=await import('../loop.js');
 const state={panorama:{range_mm:{width:10,height:10}},targets:[],recheck:{round:2,included_ids:['T3','T1','T2'],below_ids:['T1'],mean_rate_display:83,mean_rate:.833,pass_rate:80,
  per_target:[{id:'T1',rate_display:50,rate:.5,passed:false},{id:'T2',rate_display:100,rate:1,passed:true},{id:'T3',rate_display:100,rate:1,passed:true}]}};
 const original=JSON.stringify(state),html=recheckHTML(state);
 assert.deepEqual([...html.matchAll(/class="recheck-verdict" data-target-id="([^"]+)"[^>]*data-d6-row-index="(\d+)"/g)].map(x=>[x[1],+x[2]]),[['T3',0],['T1',1],['T2',2]]);
 assert.equal((html.match(/data-roll-duration="700"/g)||[]).length,4);
 assert.match(html,/data-target-id="T1" data-verdict="residual" data-rate="50" data-raw-rate="0\.5" data-passed="false"/);
 assert.equal(JSON.stringify(state),original,'presentation must not edit source data');
});

test('shell pending guard rejects duplicate dispatch and cleans up on success or failure',async()=>{
 const s=shell(),source={dataset:{action:'camera',args:'{}'}},pending=[];let finish,requests=0;
 s.online=true;s.state={csrf_token:'synthetic'};s.pendingActions=new Set();s.renderPending=()=>pending.push(s.pendingActions.size);s.load=async()=>{};s.notify=()=>{};
 const previousFetch=globalThis.fetch;globalThis.fetch=()=>{requests++;return new Promise(resolve=>finish=resolve)};
 try{
  const first=s.send('camera',{},source);assert.equal(s.pendingActions.size,1);assert.equal(await s.send('camera',{},source),false);assert.equal(requests,1);
  finish({ok:true,json:async()=>({})});assert.equal(await first,true);assert.equal(s.pendingActions.size,0);assert.deepEqual(pending,[1,0]);
  const failure=s.send('camera',{},source);finish({ok:false,json:async()=>({message:'synthetic rejection'})});assert.equal(await failure,false);assert.equal(s.pendingActions.size,0);
 }finally{globalThis.fetch=previousFetch}
});

test('main adjustment offers only the slide entry, including an explicit null target',async()=>{
 globalThis.HTMLElement=class extends EventTarget{};globalThis.customElements={define(){}};
 const {adjustmentHTML}=await import('../adjust.js');
 const html=adjustmentHTML({adjustment:{active:true,target_id:null,base_position:{known:true,x_steps:0,y_steps:0},delta_mm:{x:0,y:0},delta_steps:{x:0,y:0}},position:{known:true,x_steps:0,y_steps:0},targets:[],armed:true});
 assert.match(html,/data-action="slide\.open"/);assert.match(html,/&quot;id&quot;:null/);
 assert.doesNotMatch(html,/data-action="jog"|adjust-pad|treatment-pad|knob/);
});

test('shell removes direction repeat dispatch while retaining the separately tested hold feedback',async()=>{
 const source=await read('app.js');
 assert.doesNotMatch(source,/stepRepeater|jogStep|adjust-pad.*data-action="jog"|treatment-pad.*data-action="jog"/);
 assert.match(source,/holdTimer|holdActive|hold/);
});

test('slide controls have no rotary knob implementation',async()=>{
 const source=await read('slide-align.js');
 assert.doesNotMatch(source,/slide-knob|data-slide-axis|unwrapAngle/);
 assert.match(source,/data-axis=/);
});

test('completion cleanup releases only the finished recipe and keeps row entry until its status fade finishes',()=>{
 globalThis.window=new EventTarget();globalThis.location=new URL('http://127.0.0.1/#work');globalThis.history={pushState(){}};
 globalThis.localStorage={getItem:()=>null};globalThis.EventSource=class extends EventTarget{close(){}};
 const s=shell(),listeners=new Map();s.addEventListener=(name,listener)=>{if(!listeners.has(name))listeners.set(name,[]);listeners.get(name).push(listener)};s.renderPage=()=>{};s.load=()=>{};s.connectedCallback();
 const finish=(target,animationName)=>listeners.get('animationend').forEach(listener=>listener({target,animationName}));
 const view=element(),report=element(),row=element(),tone=element(),sibling=element();
 view.classList.add('d6-view-enter');report.classList.add('d6-report-enter');row.classList.add('d6-row-enter');tone.classList.add('d6-row-tone');sibling.classList.add('d6-row-enter');tone.closest=selector=>selector==='.d6-row-enter'?row:null;
 try{
  finish(view,'d6-spin');assert.equal(view.classList.contains('d6-view-enter'),true,'unrelated completion preserves entry');
  finish(view,'d6-view-in');assert.equal(view.classList.contains('d6-view-enter'),false);
  finish(report,'d6-view-in');assert.equal(report.classList.contains('d6-report-enter'),true,'view completion does not finish report recipe');
  finish(report,'d6-row-in');assert.equal(report.classList.contains('d6-report-enter'),false);
  finish(row,'d6-row-in');assert.equal(row.classList.contains('d6-row-enter'),true,'landing remains while its later tone fade is pending');
  finish(tone,'d6-row-in');assert.equal(tone.classList.contains('d6-row-tone'),true);assert.equal(row.classList.contains('d6-row-enter'),true);
  finish(tone,'d6-fade-in');assert.equal(tone.classList.contains('d6-row-tone'),false);assert.equal(row.classList.contains('d6-row-enter'),false);assert.equal(sibling.classList.contains('d6-row-enter'),true,'other rows keep independent timing');
  view.classList.add('d6-view-enter');report.classList.add('d6-report-enter');finish(view,'d6-fade-in');finish(report,'d6-fade-in');assert.equal(view.classList.contains('d6-view-enter'),false);assert.equal(report.classList.contains('d6-report-enter'),false);
 }finally{s.disconnectedCallback()}
});
