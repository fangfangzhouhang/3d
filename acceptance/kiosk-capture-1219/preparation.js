// First-step manual alignment and camera-only mode for an offline exercise.
const viewIcons={
 camera:'M3 7h4l2-3h6l2 3h4v13H3ZM16 13a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
 full:'M3 9V3h6m6 0h6v6M3 15v6h6m6 0h6v-6',
 dataset:'M2 6h8l2 3h10v11H2ZM2 6V4h8l2 2h8v3',
 leave:'M9 3v6H3m12-6v6h6M3 15h6v6m6 0v-6h6',
 move:'M2 12h20M12 2v20M5 9l-3 3 3 3m14-6 3 3-3 3M9 5l3-3 3 3m-6 14 3 3 3-3'
};
const isSignal=()=>s.scene!=='signal';
const inFocusWindow=()=>s.known && s.z>=preset.Z_MIN_STEPS+100 && s.z<=preset.Z_MAX_STEPS-100;
const openSet=()=>tray.active&&!tray.active.tx?tray.active:null;
const currentPlane=()=>job==='focus'?(s.samples.at(-1)?.z_um??s.z):s.z;
const frameOffset=()=>[621+s.pos[0]*.53,548-s.pos[1]*.53];
const liveAvailable=()=>s.page>0&&!job&&!s.at&&!ed&&!s.saved&&!s.stopped&&!s.tour;
let largeView=false,previousTap=null,lightQueue=null;
function resetLight(){
 lightQueue?.dispose();const run=s;
 lightQueue=makeLightQueue(async n=>{if(s!==run||s.stopped||s.saved)return false;run.previewLevel=n;return true},()=>{});
}
function lightSlider(){
 return `<label class="v-light">${I('lamp')}<span>照明</span><input type="range" aria-label="照明亮度" name="lamp" min="0" max="100" step="1" value="${s.light}"><output data-percent>${s.light}%</output></label>`
}
function previewPixels(){
 const c=document.createElement('canvas');c.width=900;c.height=600;
 const ctx=c.getContext('2d'),[x,y]=frameOffset(),z=currentPlane(),f=Math.min(8,Math.abs(z-136)/23);
 ctx.fillStyle='#101114';ctx.fillRect(0,0,900,600);
 ctx.filter=`blur(${f.toFixed(2)}px)`;ctx.drawImage(opt.frame('a'),x-370.5,y-247,741,494,0,0,900,600);ctx.filter='none';
 return c;
}
function paintLens(){
 const target=host.querySelector('canvas[data-live-frame]');if(!target)return;
 const basis=previewPixels();const ctx=target.getContext('2d');
 ctx.drawImage(basis,0,0);target.style.filter='brightness('+s.light/60+')';
}
function currentPNG(){
 const basis=previewPixels(),c=document.createElement('canvas');c.width=basis.width;c.height=basis.height;
 const ctx=c.getContext('2d');ctx.filter='brightness('+s.light/60+')';ctx.drawImage(basis,0,0);return c.toDataURL('image/png');
}
function lightUpdate(n,finish=false){
 if(!Number.isInteger(n)||n<0||n>100||job||s.stopped||s.saved)return;
 s.light=n;if(!lightQueue)resetLight();lightQueue.offer(n);
 host.querySelectorAll('[data-percent]').forEach(el=>el.textContent=n+'%');
 host.querySelectorAll('[name=lamp]').forEach(el=>{if(+el.value!==n)el.value=n});
 const frame=host.querySelector('[data-live-frame]');if(frame)frame.style.filter='brightness('+n/60+')';
 if(finish){log('演练照明 '+n+'%');updateLightButtons()}
}
function updateLightButtons(){
 for(const b of document.querySelectorAll('[data-action="photo"],[data-action="datasetPhoto"],[data-action="focus"],[data-action="scan"]')){
  if(b.dataset.action==='focus')b.disabled=!canFocus();
  else if(b.dataset.action==='scan')b.disabled=!s.armed||!s.known||!s.light||!isSignal();
  else b.disabled=!isSignal()||!s.light||b.dataset.action==='datasetPhoto'&&!openSet()?.role;
 }
 const help=host.querySelector('[data-coarse-help]');if(help)help.textContent=prepareHint();
}
function liveCanvas(){
 return `<div class="v-lens" data-preview aria-label="合成相机画面，双击切换全屏">${isSignal()?'<canvas width="900" height="600" data-live-frame aria-label="无泵演练的合成预览"></canvas>':'<span class="v-empty">无相机信号</span>'}</div>`
}
function roleLine(){
 const g=openSet();return !g?.role?'仅照片':mcvForms.roles[g.role]+'　'+g.frames.length+' 张'
}
function liveBox(chart=''){
 const busy=!!job;
 return `<section class="v-live">${liveCanvas()}${busy?'':`<div class="v-live-actions">${lightSlider()}${B('全屏','full','p-light')}</div>`}${chart}</section>`
}
function focusBox(){
 const active=openSet();
 return group(B(active?'采集组 · '+active.frames.length:'数据采集','dataset','p-light'),B('拍照','photo','p-light',!isSignal()||!s.light))
}
function fullPage(){
 return `<section class="v-full"><div class="v-over"><span>合成预览　·　无泵　·　点动已锁定</span><strong data-full-note>${roleLine()}</strong></div>${liveCanvas()}<div class="v-full-foot">${lightSlider()}${B('拍照','photo','primary',!isSignal()||!s.light)}${B('退出','exitFull','')}</div></section>`
}
function enterFull(){
 if(!liveAvailable()||pop.childElementCount||largeView||!(s.page===1||s.page===2&&!s.done))return;
 previousTap=null;largeView=true;render();
 try{if(!document.fullscreenElement&&document.fullscreenEnabled)host.requestFullscreen({navigationUI:'hide'}).catch(()=>{})}catch{}
}
function exitFull(){
 previousTap=null;largeView=false;
 if(document.fullscreenElement===host)document.exitFullscreen().catch(()=>{});
 render()
}
document.addEventListener('fullscreenchange',()=>{if(largeView&&document.fullscreenElement!==host)exitFull()});
document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&largeView)exitFull()});
document.addEventListener('dblclick',ev=>{
 if(!ev.target.closest('[data-preview]')||ev.sourceCapabilities?.firesTouchEvents)return;
 ev.preventDefault();if(largeView)exitFull();else enterFull()
});
document.addEventListener('pointerup',ev=>{
 if(ev.pointerType==='mouse'||!ev.isPrimary||!ev.target.closest('[data-preview]')){previousTap=null;return}
 const now=performance.now();
 if(previousTap&&now-previousTap.time<=400&&Math.hypot(ev.clientX-previousTap.x,ev.clientY-previousTap.y)<30){
    previousTap=null;ev.preventDefault();if(largeView)exitFull();else enterFull()
 }else previousTap={time:now,x:ev.clientX,y:ev.clientY}
});
document.addEventListener('input',ev=>{if(ev.target.name==='lamp')lightUpdate(+ev.target.value)});
document.addEventListener('change',ev=>{if(ev.target.name==='lamp')lightUpdate(+ev.target.value,true)});
function softState(){
 const left=s.known?s.z-preset.Z_MIN_STEPS:null;
 const st={mode:'real',motor_power:power(),position:{known:s.known,z_steps:s.z},z_limit_fitted:{up:true,down:hasLower()},z_limits:{up:false,down:hasLower()?s.z<=preset.Z_MIN_STEPS:null},z_soft_limit:{enabled:true,ready:s.known,remaining_steps:left,max_down_steps:100}};
 return mcvManual.zGuard(st,true,s.gear);
}
function jogReason(axis,sign){
 if(!s.known||!s.zero||!s.armed||!power()||s.stopped||job||largeView||!isSignal())return '需归零、武装并确认有画面';
 if(axis==='Z'){
  const guard=softState();if(guard.upper.value!=='clear')return '上限位未就绪';
  if(sign<0&&guard.reason)return guard.reason;
  const next=s.z+sign*s.gear;
  if(next<preset.Z_MIN_STEPS||next>preset.Z_MAX_STEPS)return '超出演练 Z 范围';
 }else if(Math.abs(s.pos[axis==='X'?0:1]+sign*s.gear)>420)return '超出合成视野';
 return ''
}
function canFocus(){
 return s.armed&&s.known&&power()&&isSignal()&&s.light>0&&inFocusWindow()&&!job&&!s.stopped&&!largeView;
}
function prepareHint(){
 if(!isSignal())return '无信号，请切换演练场景';
 if(!power())return '电机电源未知，已锁定运动';
 if(!s.light)return '请先调亮画面';
 if(!s.zero)return '核对起点，在模拟最低点记零';
 if(!s.armed)return '归零完成，武装后可点动';
 if(s.z<100)return '先点 Z+，留出对焦行程';
 if(!inFocusWindow())return '上方行程不足，请减小 Z';
 if(Math.abs(s.z-136)>100)return '样例偏糊，请把 Z 调回 100 步附近';
 return '看清轮廓后，确认自动对焦';
}
function manualPage(){
 const guard=softState(),unavailable=!power()||!isSignal();
 const val=v=>s.known?v:'—';
 const keys=mcvManual.directions.map(([axis,sign,slot])=>{
  const r=jogReason(axis,sign);
  return btn(axis+(sign>0?'+':'−'),'coarse',{axis,sign},'v-axis v-'+slot,!!r,r).replace('data-action=',`data-dir="${slot}" data-action=`)
 }).join('');
 const rule=`<div class="v-axes"><div class="v-position">${['X','Y','Z'].map((a,k)=>`<span>${a}　<b>${val([...s.pos,s.z][k])}</b></span>`).join('')}<small>步</small></div>
 <div class="v-pad">${keys}${B(s.gear+' 步','gear','v-gear')}<span class="v-dot">Z</span></div>
 <button class="v-limit" data-action="limits">${I('info')}${!s.known?'查看限位与步长':hasLower()?'虚拟上下限位':s.gear>100?'Z− 单次最多 100 步':'Z− 余量 '+s.z+' 步'}${I('next')}</button></div>`;
 const action=unavailable?B('提前留档','end','primary'):!s.zero?B('人工归零','zero','primary'):!s.armed?B('流程武装','arm','primary'):B('自动对焦','focus','primary',!canFocus());
 const extras=s.armed?B('跳过并留痕','skipfocus','p-link'):'';

 return `<div class="p-content v-prepare"><div class="p-screen">${liveBox()}</div><div class="p-rail v-right"><div class="p-lead"><h2>手动粗调</h2><p class="p-small" data-coarse-help>${prepareHint()}</p></div>${rule}</div></div>`+
 foot(focusBox()+B(s.armed?'解除武装':hasLower()?'本轮能力':'复检受限',s.armed?'arm':'hardware','p-link'),extras+action)
}
function coarse(axis,sign){
 if(s.page!==1||s.focus||!mcvManual.directions.some(([a,b])=>axis===a&&sign===b)||jogReason(axis,sign))return;
 if(axis==='Z')s.z+=s.gear*sign;else s.pos[axis==='X'?0:1]+=s.gear*sign;
 s.startXY=[...s.pos];s.moves++;log('手动 '+axis+(sign>0?'+':'−')+s.gear+' 步 · XYZ '+[...s.pos,s.z].join('/'));render()
}
function gears(){
 modal('选择粗调步长',`<div class="v-step">${mcvManual.presets.map(n=>B(n+' 步','setGear',n===s.gear?'selected':'',false,{n})).join('')}</div>`+
 textLine('XY 名义折算',mcvManual.distance(s.gear,preset.STEPS_PER_MM))+textLine('Z 脉冲折算',mcvManual.distance(s.gear,preset.Z_STEPS_PER_MM))+small('超出合成视野或下行余量的方向会锁定。数值不代表实测行程。'));
}
function limits(){
 modal('三轴与限位 · 离线演练',textLine('XY 限位','未装 · 合成视野 ±420 步')+textLine('Z 上限位','假设未触发')+textLine('Z 下限位',hasLower()?'虚拟已装':'未确认 · 软件限位演练')+textLine('下行余量',s.known?s.z+' 步':'位置未知')+small('演练采用 0 步下界，缺下限位时单次降幅最多 100 步。对焦预留上下各 100 步。真机以桥端配置与实时反馈为准。'),B('选择步长','gear')+B('返回粗调','close','primary'));
}

function captureSummary(){
 return {adapter:workbenchPort.schema,photos:s.singleShots,groups:s.groups.map(g=>({group:g.group,closed:g.closed,files:g.frames.map(f=>({...f.sidecar,selected:f.selected,removed:f.removed})),submission:g.tx?.group.workbench||null,delivery_state:g.tx?.state||'local',receipt:g.tx?.reply||null}))};
}
function registration(){
 const {categories,required,identifiers,optional,field}=mcvForms;
 modal('新建演练采集组',`<form id="v-register" autocomplete="off"><div class="v-form"><label>样本分类<select name="category" required><option value="" disabled selected>请选择分类</option>${categories.map(t=>'<option>'+e(t)+'</option>').join('')}</select></label>${Object.entries(required).map(field).join('')}</div><details><summary>更多登记项</summary><div class="v-form">${[...Object.entries(identifiers),...Object.entries(optional)].map(field).join('')}</div></details><p class="v-form-note" role="status">请使用演练编号，信息仅供本轮查看。</p></form>`,
 B('填入示例','exampleSet')+B('确认开组','submitSet','primary'),true);
 const form=pop.querySelector('#v-register');form.addEventListener('submit',ev=>{ev.preventDefault();submitSet()});
}
function submitSet(){
 const form=pop.querySelector('#v-register');if(!form)return;
 try{
  const g=workbenchPort.registration(form);
  tray.groups.unshift(g);persist(g);log('新建演练采集组 '+g.group.group_id);selectGroup(g);
 }catch(err){form.querySelector('.v-form-note').textContent=err.message}
}
function portInfo(){
 const g=openSet();
 modal('数据处理工作台',textLine('真实采集入口','MCV-Captures / dataset_inbox')+textLine('工作台刷新','每 60 秒或手动刷新')+textLine('本原型','仅演练，不写共享盘')+small('真机由采集服务发布完整组。组登记、原图 PNG 与同名 JSON 一起交给工作台，导入后仍需人工审核。')+
 (g?`<div class="v-contract">${e(workbenchPort.plan(g.group).directory)}</div>`:'')+
 small('本机只导出选中演练图。隔离测试程序转交后，需逐张核对接收器的回执。'),B('返回采集','dataset','primary'));
}
function shoot(required=false){
 if(!liveAvailable()||!isSignal()||!s.light||!(s.page===1||s.page===2&&!s.done)){toast('当前无法拍照。');return}
 const g=openSet(),role=g?.role||'';
 if(required&&!role){toast('请先选照片角色。');return}
 if(role&&g.frames.length>=40){toast('本组已满，请进入数据采集切换组。');return}
 let note='';
 try{
  const f=workbenchPort.makeFrame(currentPNG(),s,role?g.group:null,role);
  if(role){
    const old=g.frames.findIndex(x=>x.retake&&!x.removed);
    const seq=g.frames.length+1;Object.assign(f,{number:seq,selected:true,removed:false,retake:false});
    g.frames.push(f);tray.index=seq-1;
    if(old!==-1){
      g.frames[old].retake=false;g.frames[old].selected=true;f.selected=false;tray.index=old;tray.compare=seq-1;
      persist(g);log('重拍第 '+(old+1)+' 张，保留两份原图');
      closePop();if(largeView)exitFull();else render();zoomSheet(g,true);return
    }
    persist(g);note=mcvForms.roles[role]+' · 第 '+seq+' 张 · '+(tray.storageError?'仅暂存':'本机选片');

  }else{
    workbenchPort.download(new Blob([f.png],{type:'image/png'}),f.sidecar.file);
    s.singleShots.push(f.sidecar);note='仅照片 · 已请求下载 PNG';
  }
  log('合成采集 · '+note);
  if(largeView)host.querySelector('[data-full-note]').textContent=note;else{closePop();render();if(required)dataPanel()}
  toast(note)
 }catch{toast('保存失败，采集组未关闭。')}
}
function handlePrep(k,a){
 if(trayAction(k,a))return true;
 switch(k){
 case 'full':enterFull();break;
 case 'exitFull':exitFull();break;
 case 'coarse':coarse(a.axis,a.sign);break;
 case 'gear':gears();break;
 case 'setGear':if(mcvManual.presets.includes(a.n)){s.gear=a.n;closePop();render()}break;
 case 'limits':limits();break;
 case 'manualAgain':
   s.focus='';s.samples=[];s.startXY=[...s.pos];log('返回粗调，原焦点作废');render();break;

 case 'portInfo':portInfo();break;
 case 'createSet':registration();break;
 case 'exampleSet':{
    const form=pop.querySelector('#v-register');
    for(const [n,v] of Object.entries({category:'未固化',design_id:'DEMO-01',batch_id:'B-01',resin_batch:'R-01'}))form.elements[n].value=v;
    break}
 case 'submitSet':submitSet();break;
 case 'chooseRole':{
   const g=openSet();if(!g||![g.group.category==='未固化'?'pre_develop':'golden_clean','recheck'].includes(a.role))return true;
   g.role=a.role;persist(g);log('照片角色 · '+mcvForms.roles[a.role]);closePop();render();rolePanel(g);break}
 case 'photo':shoot();break;
 case 'datasetPhoto':shoot(true);break;
 default:return false
 }
 return true
}
