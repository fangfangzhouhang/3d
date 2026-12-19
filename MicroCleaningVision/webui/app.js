import {calibration,calibrationGuide,guide,guideHidden,stepOf} from './six-step.js';
import {button,escape as e,mount,motorPower} from './components.js';
import {pages,registerPage} from './pages.js';
import './treatment.js';
import './slide-align.js';
import {loopRoute,usesWorkflowWorkspace,workflowStepsHTML} from './loop.js';
import {flowHTML,workStep} from './flow.js';
import {bindCameraTaps,updateCameraOverlay,cancelPendingLight,clearCaptureRole} from './live-view.js';
import {Calibration} from './calibration-workflow.js';
import {cameraStatus,scanSafetyHTML} from './camera-view.js';
import {createDraft,draftDirty} from './annotation.js';
import {DEFAULT_XY_STEPS_PER_MM,gearStepsForMm,validStepsPerMm,xyGearsForScale} from './xy-scale.js';
import {snapshotNumbers,stopNumberAnimations,animateNumbers,decorateHoldTargets,startHoldVisual,stopHoldVisual,setPendingButton,closeOverlay} from './motion.js';
registerPage('treatment','单目标处理台','mcv-treatment',null,true);
registerPage('slide-align','滑动微调','mcv-slide-align',null,true);
export const DOUBLE_TAP_WINDOW_MS=360, DOUBLE_TAP_DISTANCE_PX=24, TAP_MAX_DURATION_MS=280, TAP_MOVE_PX=12;
const isTool=id=>id==='capture'||tools.has(id);
const tools = new Map([['jog','手动控制'],['detect','实时画面']]);

function activeAutofocus(state){
  if(state?.phase==='scanning'||state?.calibration?.wizard?.status==='capturing'||
     ['scan','calibration'].includes(state?.confirmation?.scope))return true;
  return state?.confirmation?.scope==='autofocus'||(state?.busy&&
    [state.scan_focus,state.target_focus].some(f=>f?.scope==='autofocus'&&['positioning','focusing'].includes(f.status)));
}

function flowDestination(step){
  if(step===2)return {id:'review',mode:'review',step};
  if(step===4)return {id:'review',mode:'recheck',step};
  if(step===5)return {id:'report',mode:null,step};
  return {id:'work',mode:null,step};
}
class Shell extends HTMLElement {
connectedCallback(){
this.state=null;this.gear=gearStepsForMm(1,DEFAULT_XY_STEPS_PER_MM);this._gearMm=1;this._lastStepsPerMm=DEFAULT_XY_STEPS_PER_MM;this.adjustGearMm=.5;this.gearGroup='fine';this.markMode=false;this.route=location.hash.slice(1)||'home';this.overlay=null;this.confirmId=null;this.online=false;this.logOpen=false;
this.pendingActions=new Set();
this.annotationDraft=null;
this.treatmentGearMm=.05;this.treatmentSource={id:'report'};this.treatmentHistory=null;this.reviewMode=null;this.pendingNavigation=null;
this.flowStep=null;this.toolOrigin=null;this.workflowHTML=null;
this.workspaceFrame=null;
this.mockWorkflowEntry=false;
this.stopInteraction=()=>{this.tapDown=null;this.holdActive=false;clearTimeout(this.holdTimer);stopHoldVisual(this.holdTarget)};
this.visibilityStop=()=>{if(document.hidden)this.stopInteraction()};
window.addEventListener('blur',this.stopInteraction);
document.addEventListener?.('visibilitychange',this.visibilityStop);
// Views share one history entry. Refill the same-document guard on every Back.
history.pushState(null,'',location.href);
this.historyTrap=()=>history.pushState(null,'',location.pathname+location.search+'#'+this.route);
window.addEventListener('popstate',this.historyTrap);
let scale;try{scale=Number(localStorage.getItem('mcv-scale'))}catch{}if([.875,1,1.125].includes(scale))document.documentElement.style.fontSize=(16*scale)+'px';
this.innerHTML='<div id="header"></div><main id="content" class="content"></main><div id="modal"></div><div id="drawer"></div><div id="toast"></div><div id="network"></div>';
if(globalThis.ResizeObserver){
  const header=this.querySelector('#header');
  this.headerObserver=new ResizeObserver(()=>this.style.setProperty('--kiosk-header-size',header.offsetHeight+'px'));
  this.headerObserver.observe(header);
}
bindCameraTaps(this, DOUBLE_TAP_WINDOW_MS, DOUBLE_TAP_DISTANCE_PX, TAP_MAX_DURATION_MS, TAP_MOVE_PX);
this.addEventListener('click',event=>this.click(event));
// Local interactions such as drawing and scrolling need not send an intent.
// Record only trusted input, never SSE, video, timers or simulated clicks.
const activity=event=>{
  if(!event.isTrusted||!this.online||this.state?.arm_scope!=='workflow'||this.state.confirmation||
     this.state.busy||event.target.closest?.('[data-action="stop"],[data-action="disarm"],[data-action="reset"],[data-action="confirm"]'))return;
  const now=performance.now();
  if(now-this.lastActivity<1000)return;
  this.lastActivity=now;
  this.workflowSignal('workflow.activity');
};
for(const event of ['pointerdown','keydown','wheel'])this.addEventListener(event,activity,{capture:true,passive:true});
this.leavePage=()=>{
  if(activeAutofocus(this.state))this.workflowSignal('stop',true);
  else if(this.state?.arm_scope==='workflow')this.workflowSignal('disarm',true);
};
window.addEventListener('pagehide',this.leavePage);
this.addEventListener('annotation-save',event=>this.saveAnnotation(event));
this.addEventListener('annotation-cancel',()=>this.cancelAnnotation());
this.addEventListener('pointerdown',event=>this.holdStart(event));
this.addEventListener('pointerdown',event=>this.targetPointerDown(event));
this.addEventListener('pointerup',event=>this.targetPointerUp(event));
for(const type of ['pointerup','pointercancel','pointerleave'])this.addEventListener(type,this.stopInteraction);
this.addEventListener('pointercancel',()=>{this.lastTap=null;this.targetPointers?.clear()});
this.addEventListener('pointermove',event=>{
  if(!this.holdActive||!this.holdPoint||Math.hypot(event.clientX-this.holdPoint[0],event.clientY-this.holdPoint[1])<=12)return;
  this.logoHoldTriggered=true;
  this.stopInteraction();
});
this.addEventListener('keydown',event=>this.key(event));
this.addEventListener('keyup',event=>{
  if(event.key!=='Enter'||!this.keyboardLogoHold)return;
  this.keyboardLogoHold=false;
  const {holdTarget:logo,holdActive,logoHoldTriggered}=this;
  this.stopInteraction();
  this.logoHoldTriggered=false;
  if(holdActive&&!logoHoldTriggered)logo.click();
});
this.addEventListener('contextmenu',event=>event.preventDefault());
this.addEventListener('animationend',event=>{
const node=event.target;
if(['d6-view-in','d6-fade-in'].includes(event.animationName))node.classList.remove('d6-view-enter');
if(['d6-row-in','d6-fade-in'].includes(event.animationName))node.classList.remove('d6-report-enter');
if(event.animationName==='d6-fade-in'&&node.classList.contains('d6-row-tone')){node.closest('.d6-row-enter')?.classList.remove('d6-row-enter');node.classList.remove('d6-row-tone')}
});
window.addEventListener('hashchange',()=>{const id=location.hash.slice(1)||'home';history.replaceState(null,'','#'+this.route);this.navigate(id)});
this.clockTimer=setInterval(()=>this.clock(),250);
this.load();
this.events=new EventSource('/api/events');
this.events.addEventListener('state',event=>{
  try{this.accept(JSON.parse(event.data))}catch{this.loseStream();this.notify('状态解析失败，请核对连接')}
});
this.events.addEventListener('heartbeat',event=>{
  // Heartbeats attest to stream continuity only. A mismatch requires a new snapshot.
  if(!this.state||this.exiting)return;
  try{
    const beat=JSON.parse(event.data);
    if(!beat?.session||!Number.isSafeInteger(beat.revision))return this.loseStream();
    if(beat.session!==this.state.session||beat.revision>this.state.revision||!this.online){
      if(this.online)this.loseStream();
      this.refreshStream();return;
    }
    if(beat.revision===this.state.revision)this.lastStreamAt=performance.now();
  }catch{this.loseStream()}
});
this.events.onopen=()=>{
  // Reconnecting the stream alone does not refresh the power, limit or arm readings.
  if(!this.online)return this.refreshStream();
};
this.events.onerror=()=>this.loseStream();
this.renderPage();
}
disconnectedCallback(){window.removeEventListener('pagehide',this.leavePage);window.removeEventListener('popstate',this.historyTrap);window.removeEventListener('blur',this.stopInteraction);document.removeEventListener?.('visibilitychange',this.visibilityStop);stopHoldVisual(this.holdTarget);this.headerObserver?.disconnect();this.events?.close();clearInterval(this.clockTimer);clearTimeout(this.holdTimer)}
workflowSignal(intent,keepalive=false){
  fetch('/api/intents',{method:'POST',keepalive,headers:{'Content-Type':'application/json','X-MCV-Token':this.state.csrf_token},
    body:JSON.stringify({protocol:'mcv-web-v1',request_id:crypto.randomUUID(),intent,args:{}})})
    .then(r=>{if(!r.ok&&!keepalive)this.load()}).catch(()=>{if(!keepalive)this.load()});
}
loseStream(){
  if(this.exiting)return;
  this.streamEpoch=(this.streamEpoch||0)+1;
  this.online=false;
  this.network();
  if(this.route==='work')this.renderPage();
  else this.renderHeader();
  this.renderConfirmation();
}
async refreshStream(){
  if(this.refreshing)return;
  this.refreshing=true;
  try{await this.load(AbortSignal.timeout(3500))}finally{this.refreshing=false}
}
async load(signal){
  const epoch=this.streamEpoch||0,prior=this.state?.session;
  try{
    const r=await fetch('/api/state',{signal,cache:'no-store'});
    if(!r.ok)throw Error();
    const s=await r.json();
    if(epoch!==(this.streamEpoch||0)||prior!==this.state?.session&&this.state?.session!==s.session)return;
    this.accept(s);
  }catch{if(epoch===(this.streamEpoch||0))this.loseStream()}
}
accept(s){
  if(this.exiting)return;
  if(!s||!s.session||!Number.isSafeInteger(s.revision))return this.loseStream();
  const previous=this.state;
  if(previous?.session===s.session&&previous.revision>s.revision)return;
  if(previous?.session!==s.session||s.stopped||s.busy||s.confirmation||!s.light?.available)cancelPendingLight(this);
  // An archived six-step run can reopen without passing through the cover.
  // Keep its entry only after the bridge accepts the reset in this session.
  if(s.mode==='mock'&&previous?.mode==='mock'&&previous.session===s.session&&
     previous.workflow&&usesWorkflowWorkspace(previous)&&!s.workflow&&s.phase==='idle')this.mockWorkflowEntry=true;
  if(s.mode==='mock'&&s.scan_focus&&(!previous||previous.session!==s.session))this.mockWorkflowEntry=true;
  if(s.mode==='mock'&&s.scan?.status==='failed'&&
     (previous?.session!==s.session||previous?.scan?.status!=='failed'))this.mockWorkflowEntry=true;
  if(previous?.session!==s.session||previous?.panorama?.frame!==s.panorama?.frame)this.workspaceFrame=null;
  if(previous&&previous.session!==s.session){
    this.calUI=null;this.savedCal=null;
    this.overlay=null;this.confirmId=null;
    this.querySelector('#modal').replaceChildren();
    this.notify('桥已重启：已重新读取桥端账本，请核对状态');
  }
  if(previous?.phase!==s.phase){this.reviewMode=null;this.flowStep=null}
  const keepCurrent=(isTool(this.route)&&!s.adjustment?.active)||(this.route==='slide-align'&&s.treatment?.active&&s.adjustment?.step!=='confirm');
  let route=keepCurrent?this.route:loopRoute(s,previous,this.route);
  if(this.route==='annotation'&&(s.phase!=='review'||s.stopped||s.adjustment?.active||previous?.session!==s.session)){
    this.annotationDraft=null;route='work';
    if(this.overlay==='annotation-discard'){this.overlay=null;this.closeModal(false)}
  }
  if(['treatment','slide-align'].includes(this.route)&&!s.treatment?.active)route='work';
  let pendingExit;
  if(this.pendingNavigation&&previous?.adjustment?.active&&!s.adjustment?.active){
    const next=this.pendingNavigation;
    this.pendingNavigation=null;
    if(['home','gallery'].includes(next.id)){
      // Keep the workspace visible until normal navigation verifies release.
      route='work';
      pendingExit=next;
    }else{
      route=next.id;
      this.reviewMode=next.mode||null;
      this.flowStep=next.step??null;
    }
  }
  const nextScale=validStepsPerMm(s.steps_per_mm,DEFAULT_XY_STEPS_PER_MM);
  if(nextScale!==this._lastStepsPerMm){
    this._lastStepsPerMm=nextScale;
    this.gear=gearStepsForMm(this._gearMm??1,nextScale);
  }
  if(s.phase!=='review')this.markMode=false;
  if(this.overlay==='calibration'&&(s.calibration?.status!==this.state?.calibration?.status||s.busy!==this.state?.busy))this.showOverlay(calibration(s,this.calGuideIndex));
  this.state=s;
  if(s.stopped)this.querySelector('#toast [data-stop-unconfirmed]')?.remove();
  if(route==='gallery'&&!s.maintenance)route='work';
  if(route!==this.route){this.route=route;history.replaceState(null,'','#'+route)}
  this.lastStreamAt=performance.now();
  this.online=true;this.network();this.renderPage();this.renderConfirmation();
  if(this.logOpen)this.renderLogs();
  if(pendingExit)void this.navigate(pendingExit.id,pendingExit.mode,{step:pendingExit.step});
}
network(){
if(this.exiting)return;
if(!this.online){
  this.calUI?.render();
  if(this.state?.phase==='scanning'){
    this.querySelector('.work img[data-camera-frame]')?.remove();
    const caption=this.querySelector('.work .stage-caption');
    if(caption)caption.textContent='连接中断 · 扫描进度待核实';
  }
}
this.querySelector('#network').innerHTML=this.online?'':'<div class="offline" role="status">桥未连接 · 请核对现场 · 若桥已退出，请按 Alt+F4 后人工重启</div>';this.querySelector('mcv-slide-align')?.updateState(this.state,{online:this.online});if(!this.online){cancelPendingLight(this);this.querySelector('mcv-jog')?.setOffline();this.querySelector('mcv-live-view')?.setOffline()}}
currentFlowStep(){
  if(isTool(this.route)&&this.toolOrigin)return this.toolOrigin.step;
  if(this.flowStep!==null&&this.flowStep!==undefined)return this.flowStep;
  if(this.route==='annotation')return 2;
  if(this.route==='review')return this.reviewMode==='recheck'||(!this.reviewMode&&this.state?.phase==='recheck_decision')?4:2;
  if(this.route==='report')return 5;
  if(this.state?.adjustment?.active)return 3;
  return workStep(this.state||{});
}
rememberToolOrigin(){
  const step=this.currentFlowStep();
  if(['work','review','report'].includes(this.route)){
    const mode=this.route==='review'?(step===4?'recheck':'review'):this.reviewMode;
    this.toolOrigin={id:this.route,mode,step};
  }else{
    this.toolOrigin=flowDestination(step);
  }
}
homeStatus(){
  const label=this.querySelector('[data-home-state]');
  if(!label)return;
  const s=this.state;
  const text=!s?'正在连接设备桥':!this.online?'设备桥未连接':s.mode==='mock'?'模拟模式 · 未接设备':
    s.stopped?'已停止 · 请核对设备':s.armed?'实机 · '+(s.arm_scope==='workflow'?'流程已武装':'已武装'):'实机 · '+motorPower(s,this.online).label;
  if(label.textContent!==text)label.textContent=text;
}
renderHeader(){
  if(this.exiting||this.calUI)return;
  const header=this.querySelector('#header');
  if(this.route==='home'){
    this.homeStatus();
    if(header.firstElementChild)header.replaceChildren();
    this.workflowHTML=null;
    if(this.logOpen){this.logOpen=false;this.renderLogs()}
    return;
  }
  const state=this.state||{};
  const compact=Boolean(state.mode==='real'||this.mockWorkflowEntry||usesWorkflowWorkspace(state));
  const layout=compact?'six-'+state.mode:'classic';
  if(!header.firstElementChild||header.dataset.layout!==layout){
  header.dataset.layout=layout;
  this.workflowHTML=null;
  const toolItems=[...tools].map(([id,label])=>button(label,'tool.nav',{id},'tool-entry')).join('')+button('日志','logs');
  const status='<div class="topbar-status" role="status">'+(compact?'':'<span class="tag" data-bridge-mode></span>')+'<span class="muted" data-camera-status></span></div>';
  const drive=state.mode==='real'?'<div class="header-drive" role="status"><span data-motor-power></span><span data-header-upper></span></div>':'';
  header.innerHTML='<header class="topbar'+(compact?' kiosk-header':'')+'">'+
  '<button type="button" class="logo" data-logo data-action="nav" data-args="{&quot;id&quot;:&quot;home&quot;}" aria-label="回主页" title="点按回主页 · 长按 4 秒进入维护">MCV</button>'+
  '<div class="topbar-workflow"></div><div class="topbar-controls">'+
  (compact?'<div class="header-safety">'+drive+'<strong data-arm-status role="status"></strong>'+scanSafetyHTML(state,true)+'</div>'+
    '<details class="kiosk-menu mode-menu"><summary><span data-bridge-mode></span></summary>'+
    '<div class="menu-panel">'+status+'<p>'+(state.mode==='real'?'采像与运动使用实机。硬件武装和实际位置无反馈。':'仅在本机演练，不驱动设备。')+'</p></div></details>'+
    '<details class="kiosk-menu tools-menu"><summary>工具</summary><div class="menu-panel">'+toolItems+
    '<p>XY 标定请长按左上角 MCV 4 秒，输入维护 PIN。</p></div></details>':status+toolItems)+
  '<div class="emergency-group" role="group" aria-label="停止操作">'+
  button('停止','stop',{},'danger global-stop')+
  '</div></div></header>';
  }
  header.querySelector('header').classList.toggle('kiosk-subpage',
    ['annotation','slide-align','detect','jog'].includes(this.route)||!!state.adjustment?.active);
  const mode=header.querySelector('[data-bridge-mode]');
  const power=motorPower(state,this.online);
  const drive=header.querySelector('[data-motor-power]');
  if(drive){
    const upper=header.querySelector('[data-header-upper]');
    const fitted=state.z_limit_fitted?.up!==false;
    const reading=this.online&&fitted?state.z_limits?.up:null;
    const label='Z 上限位'+(!fitted?'未装':reading===true?'已触发':reading===false?'未触发':'未知');
    if(drive.textContent!==power.label)drive.textContent=power.label;
    if(upper.textContent!==label)upper.textContent=label;
    upper.classList.toggle('triggered',reading===true);
    drive.classList.toggle('power-fault',power.blocked);
  }
  const authorization=header.querySelector('[data-arm-status]');
  if(authorization){
    const label=!this.online?'武装状态未知':state.stopped?'已停止':power.blocked?'禁止武装':!state.armed?'未武装':state.arm_scope==='workflow'?'流程已武装':
      state.arm_mode==='session'?'持续武装中':'单次已武装';
    if(authorization.textContent!==label)authorization.textContent=label;
    authorization.classList.toggle('is-armed',!!(this.online&&!state.stopped&&!power.blocked&&state.armed));
    authorization.title=state.arm_scope==='workflow'?'停止、退出流程或连续 10 分钟无操作后解除':'';
  }
  const modeLabel=state.mode==='real'?'实机':state.mode==='mock'?(compact?'模拟':'MOCK'):'待连接';
  const camera=header.querySelector('[data-camera-status]');
  const cameraLabel=this.route==='capture'&&this.online&&state.mode==='real'&&state.camera&&
    (state.evidence!=='camera'||state.capture_frame_stale)?'相机 · 无信号':cameraStatus(this.state,this.online);
  if(mode.textContent!==modeLabel)mode.textContent=modeLabel;
  if(camera.textContent!==cameraLabel)camera.textContent=cameraLabel;
  const menu=header.querySelector('.tools-menu .menu-panel');
  if(menu){
    const showScript=state.mode==='mock'&&this.mockWorkflowEntry&&this.route==='work'&&['idle','live'].includes(state.phase);
    let script=menu.querySelector('[data-action="workflow.mock-entry"]');
    if(showScript&&!script){
      menu.querySelector('p').insertAdjacentHTML('beforebegin',button('返回脚本演示','workflow.mock-entry'));
      script=menu.querySelector('[data-action="workflow.mock-entry"]');
    }
    if(script&&!showScript)script.remove();
    else if(script)script.disabled=!!state.busy||!this.online||!!state.stopped;
  }
  const workflow=this.route==='capture'?'<span class="capture-heading">数据采集</span>':compact
    ? workflowStepsHTML(state)
    : flowHTML(state,{step:this.currentFlowStep(),compact:true});
  if(this.workflowHTML!==workflow){
    header.querySelector('.topbar-workflow').innerHTML=workflow;
    this.workflowHTML=workflow;
  }
  for(const entry of header.querySelectorAll('.tool-entry')){
    const active=JSON.parse(entry.dataset.args).id===this.route;
    entry.classList.toggle('selected',active);
    if(active)entry.setAttribute('aria-current','page');
    else entry.removeAttribute('aria-current');
  }
  decorateHoldTargets(header);
}
reviewRoute(){return usesWorkflowWorkspace(this.state)?'work':'review'}
async navigate(id,mode=null,{discardTreatment=false,step=null}={}){
const requestedId=id;
if(this.calUI||this.exiting)return;
if(['review','report'].includes(id)&&usesWorkflowWorkspace(this.state))id='work';
const destination={id,mode,...(step===null?{}:{step})};
if(this.querySelector?.('mcv-slide-align')?.hasPending){this.notify('位置未落账：请先处理待确认项');return}
if(id!==this.route&&activeAutofocus(this.state)){
  const origin=this.route,session=this.state.session;
  if(!await this.send('stop')||this.route!==origin||this.state.session!==session)return;
}
if(id==='capture')this.toolOrigin={id:'home'};
else if(this.route==='capture'&&isTool(id))this.toolOrigin={id:'capture'};
else if(isTool(id)&&!isTool(this.route))this.rememberToolOrigin();
if(this.annotationDraft&&this.route==='annotation'&&id!=='annotation'){this.pendingNavigation=destination;this.cancelAnnotation();return}
const leavingAdjustment=Boolean(this.state?.adjustment?.active)&&(!['work','slide-align'].includes(id)||(['review','report'].includes(requestedId)&&usesWorkflowWorkspace(this.state)));
if(leavingAdjustment){this.pendingNavigation=destination;if(!['work','slide-align','report'].includes(this.route)){this.route='work';history.replaceState(null,'','#work');this.renderPage()}this.overlay='adjust-navigation';this.notify('正在人工微调，先退出微调才能离开本页');this.showOverlay('<section class="dialog" role="dialog" aria-modal="true" aria-labelledby="adjust-nav-title"><div class="dialog-head"><h2 id="adjust-nav-title">正在人工微调</h2>'+button('× 关闭','overlay.close',{},'text-button dialog-close')+'</div><p>正在人工微调，先退出微调才能离开本页；不会静默丢弃偏移账本。</p><div class="row">'+button('继续微调','overlay.close')+button('退出微调','adjust.navigation',{},'primary')+'</div></section>');return}
 if(!pages.has(id))id='home';if(id==='annotation'&&!this.annotationDraft)id=this.reviewRoute();if(id==='treatment'&&!this.state?.treatment?.active)id=this.reviewRoute();
if(id==='slide-align'&&!this.state?.treatment?.active){await this.openSlide(null);return}
if(id==='gallery'&&!this.state?.maintenance){this.notify('请先解锁维护菜单');return}
if(['home','gallery','capture'].includes(id)&&this.state?.arm_scope==='workflow'){
  const session=this.state.session,origin=this.route;
  if(!await this.send('disarm')||this.route!==origin)return;
  if(!this.online||this.state?.session!==session||this.state?.armed!==false){
    this.notify('未能确认武装已解除，请核对状态后再退出');return;
  }
  if(id==='gallery'&&!this.state.maintenance){this.notify('请先解锁维护菜单');return}
}
// A dedicated collection session cannot bleed into the formal workflow.
if(id==='home'||(id==='work'&&(this.route==='capture'||this.toolOrigin?.id==='capture')))clearCaptureRole(this);
this.reviewMode=mode;this.flowStep=step;history.replaceState(null,'','#'+id);this.route=id;this.renderPage();
if(id==='jog')await this.querySelector?.('mcv-jog')?.loading;
}
treatmentHasPendingOffset(){const a=this.state?.treatment;if(!a?.active||!a.nozzle_mm||Math.hypot(a.delta_mm?.x||0,a.delta_mm?.y||0)<1e-9)return false;const target=this.state.targets.find(t=>t.id===a.target_id),shot=target?.history?.findLast(x=>x.source==='处理台点喷');return !shot?.nozzle_mm||Math.hypot(a.nozzle_mm.x-shot.nozzle_mm.x,a.nozzle_mm.y-shot.nozzle_mm.y)>1e-9}
renderPage(){
if(this.exiting)return;
if(this.calUI){this.calUI.render();this.renderPending();return}
updateCameraOverlay(this);
this.renderHeader();
// Keep the cover's focus and long-press target in place during bridge updates.
if(this.route==='home'&&this.querySelector('mcv-home'))return;
const live=this.querySelector('mcv-live-view:not([compact])');
if(live&&this.renderedRoute===this.route&&['capture','detect'].includes(this.route)){
  live.data={state:this.state||{},online:this.online,send:live.data.send,id:this.route};
  this.renderPending();
  return;
}
const manual=this.querySelector('mcv-jog');
if(manual&&this.route==='jog'){
  manual.data={state:this.state,online:this.online};
  this.renderPending();
  return;
}
const slide=this.querySelector('mcv-slide-align');
if(this.route==='slide-align'&&!this.state)return;
if(slide&&this.route==='slide-align'&&this.state?.treatment?.active){slide.updateState(this.state,{online:this.online});this.renderPending();this.clock();return}
if(slide){slide.remove();this.querySelector('#content').inert=false}
if(this.route==='annotation'&&!this.annotationDraft){this.route=this.reviewRoute();history.replaceState(null,'','#'+this.route)}
const existingEditor=this.querySelector('mcv-annotation');
if(this.route==='annotation'&&this.renderedRoute==='annotation'&&existingEditor){existingEditor.updateState(this.state);this.renderPending();this.clock();return}
if(this.route==='work'&&this.renderedRoute==='work'&&
    this.querySelector('mcv-work')?.retainWorkflow(this.state,this.online)){
  this.renderPending();
  return;
}
const previousNumbers=snapshotNumbers(this.querySelector('#content'));
stopNumberAnimations(this.querySelector('#content'));
const previousEntries=new Set([...this.querySelectorAll('[data-d6-entry-key]')].map(node=>node.dataset.d6EntryKey));
const routeChanged=this.renderedRoute!==this.route;
// Keep the report's upload confirmation/receipt panel across unrelated SSE renders.
const upload=this.route==='report'&&!routeChanged&&this.querySelector('mcv-dataset-upload');
const retainedUpload=upload&&upload.runId===this.state?.report?.run_id?upload:null;
const page=pages.get(this.route)||pages.get('home'),s=this.state||{};
const adjustScroll=this.querySelector('.adjust-console')?.scrollTop;
const previousSix=this.querySelector('.six');
const wasSelected=previousSix?.querySelector('.mark-row[aria-current="true"]')?.dataset.reviewTarget;
const sameStep=previousSix?.dataset.step===String(stepOf(s));
const historyScroll=sameStep?previousSix.querySelector('.six-history')?.scrollTop:undefined;
const openGuide=sameStep&&previousSix?.querySelector('.six-guide details[open]');
const priorGuide=this.querySelector('.six-guide');
const scanScroll=this.querySelector('.work .rail')?.scrollTop;
const auditScroll=this.querySelector('.work .audit')?.scrollTop;
const priorResult=this.querySelector('.work .audit .focus-result');
const priorFocus=this.querySelector('mcv-work')?.data.state?.scan_focus;
const preserveCollapse=priorResult&&!priorResult.open&&priorFocus?.status==='focused'&&
  priorFocus.attempt_id===s.scan_focus?.attempt_id;
const openDetails=this.querySelector('mcv-work')?.data.state?.session===s.session?
  ['.focus-result','.scan-tools','.example-details'].filter(selector=>this.querySelector('.work '+selector)?.open):[];
const retainedDetails=sameStep?[...previousSix.querySelectorAll('details[open][data-remember]')].map(el=>el.dataset.remember):[];
const workReviewScroll=usesWorkflowWorkspace(s)&&sameStep?this.querySelector('.real-review-workspace .panorama-rail')?.scrollTop:undefined;
const content=this.querySelector('#content');content.replaceChildren();mount(content,page.component,{state:s,gear:this.gear,gearMm:this.adjustGearMm,gearGroup:this.gearGroup,markMode:this.markMode,reviewMode:this.reviewMode,workspaceFrame:this.workspaceFrame,mockWorkflowEntry:this.mockWorkflowEntry,editor:this.annotationDraft,treatmentGearMm:this.treatmentGearMm,treatmentSource:this.treatmentSource,treatmentHistory:this.treatmentHistory,id:page.id,online:this.online,send:(...args)=>this.send(...args)});if(adjustScroll!==undefined&&this.querySelector('.adjust-console'))this.querySelector('.adjust-console').scrollTop=adjustScroll;
const nextGuide=this.querySelector('.six-guide');
if(preserveCollapse)this.querySelector('.work .audit .focus-result')?.removeAttribute('open');
if(!routeChanged&&priorGuide&&nextGuide?.dataset.guide===priorGuide.dataset.guide){
  nextGuide.replaceWith(priorGuide);
  for(const selector of openDetails)this.querySelector('.work '+selector)?.setAttribute('open','');
  if(scanScroll)this.querySelector('.work .rail:not(.run-monitor)')?.scrollTo(0,scanScroll);
  if(auditScroll)this.querySelector('.work .rail:not(.run-monitor) .audit')?.scrollTo(0,auditScroll);
}
for(const key of retainedDetails)this.querySelector('details[data-remember="'+key+'"]')?.setAttribute('open','');
if(openGuide)this.querySelector('.six-guide details')?.setAttribute('open','');
if(historyScroll)this.querySelector('.six-history')?.scrollTo(0,historyScroll);
if(workReviewScroll!==undefined){
  const rail=this.querySelector('.real-review-workspace .panorama-rail');
  if(rail)rail.scrollTop=workReviewScroll;
}
if(page.id==='home'){decorateHoldTargets(content);this.homeStatus()}
if(retainedUpload){retainedUpload.data={runId:s.report.run_id,csrfToken:s.csrf_token};content.querySelector('mcv-dataset-upload')?.replaceWith(retainedUpload)}
content.firstElementChild?.classList.toggle('d6-view-enter',routeChanged);
// A workflow step changes inside the same route. Animate the controls on
// entry, never the image transform or a repaint of the same bridge state.
const nextSix=content.querySelector('.six');
if(nextSix&&previousSix&&!sameStep)nextSix.classList.add('step-enter');
const nowSelected=nextSix?.querySelector('.mark-row[aria-current="true"]');
if(sameStep&&nowSelected&&wasSelected!==nowSelected.dataset.reviewTarget)nowSelected.classList.add('mark-chosen');
content.querySelectorAll('[data-d6-row-index]').forEach(node=>{node.style.setProperty('--d6-row-index',node.dataset.d6RowIndex);if(routeChanged||!previousEntries.has(node.dataset.d6EntryKey)){node.classList.add('d6-row-enter');node.querySelector('strong')?.classList.add('d6-row-tone')}});
if(!routeChanged){content.querySelectorAll('[data-d6-entry-key]').forEach(node=>{if(previousEntries.has(node.dataset.d6EntryKey)){node.classList.remove('d6-row-enter');node.querySelector('.d6-row-tone')?.classList.remove('d6-row-tone')}});content.querySelectorAll('.d6-report-enter').forEach(node=>node.classList.remove('d6-report-enter'))}
animateNumbers(content,previousNumbers);this.renderPending();
this.renderedRoute=this.route;this.clock()}
notify(message){const slide=this.querySelector('mcv-slide-align');if(slide&&!slide.pending&&message==='位置未落账：请先处理待确认项')message='位置未落账：预览待提交，请确认移动或撤销';slide?.showFeedback(message);clearTimeout(this.toastTimer);const host=this.querySelector('#toast');host.replaceChildren();mount(host,'mcv-toast',{message});this.toastTimer=setTimeout(()=>host.replaceChildren(),4000)}
actionKey(node){return node?node.dataset.action+'|'+(node.dataset.args||'{}'):null}
renderPending(){this.querySelectorAll('button[data-action]').forEach(node=>setPendingButton(node,this.pendingActions.has(this.actionKey(node))));this.clock()}
async send(intent,args={},source=null){
if(intent==='stop'||(intent==='confirm'&&args.answer===false)){
  this.querySelector?.('mcv-jog')?.cancelMotion({pause:intent==='stop'});
}
if(['target.spray','target.recheck'].includes(intent)&&this.querySelector?.('mcv-slide-align')?.hasPending){this.notify('位置未落账：请先处理待确认项');return false}
// Losing the event stream does not imply the command endpoint is lost.
if(intent!=='stop'&&this.online&&this.state?.mode==='real'&&performance.now()-this.lastStreamAt>5000)this.loseStream();
if(!this.state||(!this.online&&intent!=='stop')){this.notify('桥未连接，未发送操作');return false}
const power=motorPower(this.state,this.online);
const motion=['arm','jog','calibration.capture','scan.focus','detect','rescan','target.focus','target.position','workflow.visit','adjust.cancel'].includes(intent)
  ||(intent==='confirm'&&args.answer===true&&this.state.confirmation?.kind==='motion');
if(motion&&power.blocked){this.notify(power.label+'，未发送操作');return false}
if(intent==='arm'&&args.mode==='session'&&this.route==='work'&&!this.state.workflow&&
   this.state.phase==='live'&&this.state.camera&&(this.mockWorkflowEntry||this.state.mode==='real')){
  args={mode:'session',scope:'workflow'};
}
if(intent==='target.enter')return this.treatmentRequest('enter',{id:args.id??null},source);
if(['slide-align','treatment'].includes(this.route)){
 if(intent==='arm')return this.treatmentRequest('move',{phase:'arm'},source);
 if(intent==='jog')return this.treatmentRequest('move',{phase:'submit',x_steps:args.dx*(args.axis_steps?.[0]??args.steps),y_steps:args.dy*(args.axis_steps?.[1]??args.steps)},source);
 if(intent==='confirm'&&this.state.confirmation?.kind==='motion')return this.treatmentRequest('move',{phase:'confirm',confirmation_id:args.id,answer:args.answer},source);
 if(intent==='target.spray'||intent==='target.recheck')return this.treatmentRequest(intent.slice(7),{id:args.id},source);
}
const key=this.actionKey(source);if(key&&this.pendingActions.has(key))return false;
if(key){this.pendingActions.add(key);this.renderPending()}
try{
  const signal=intent==='stop'?AbortSignal.timeout(3500):undefined;
  const r=await fetch('/api/intents',{method:'POST',headers:{'Content-Type':'application/json','X-MCV-Token':this.state.csrf_token},
    signal,body:JSON.stringify({protocol:'mcv-web-v1',request_id:crypto.randomUUID(),intent,args})});
  const result=await r.json();
  if(!r.ok)throw Error(result.message||result.error);
  if(intent!=='maintenance.action'||args.command!=='exit')await this.load(signal);
  if(intent==='stop'&&this.state?.mode==='real'&&(!this.online||!this.state.stopped))throw Error();
  return true;
}catch(err){
  if(intent==='stop'){
    this.notify('停止未确认，请立即核对现场并重试停止');
    this.querySelector('#toast mcv-toast')?.setAttribute('data-stop-unconfirmed','');
  }else this.notify(err.message||'请求未完成，请核对状态后再操作');
  return false;
}finally{
  if(key){this.pendingActions.delete(key);this.renderPending()}
}}

async treatmentRequest(action,args,source=null){
const key=this.actionKey(source);if(key&&this.pendingActions.has(key))return false;
if(key){this.pendingActions.add(key);this.renderPending()}
try{const response=await fetch('/api/treatment',{method:'POST',headers:{'Content-Type':'application/json','X-MCV-Token':this.state.csrf_token},body:JSON.stringify({protocol:'mcv-treatment-v1',request_id:crypto.randomUUID(),action,args})});const result=await response.json();if(!response.ok)throw Error(result.message||result.error);await this.load();return true}catch(error){this.notify(error.message||'人工处理请求失败');return false}finally{if(key){this.pendingActions.delete(key);this.renderPending()}}
}
async openSlide(id=null){
if(this.querySelector('mcv-slide-align')?.hasPending)return;
const origin=this.route;
if(await this.treatmentRequest('enter',{id})){this.slideSource=origin;await this.navigate('slide-align')}
}
targetPointerDown(event){
if(this.route!=='work'||event.button!==0)return;
this.targetPointers??=new Set();this.targetPointers.add(event.pointerId);
if(!event.isPrimary||this.targetPointers.size>1){this.tapDown=null;this.lastTap=null;return}
const target=event.target.closest('[data-target-id][data-action="target.select"]');
if(target)this.tapDown={pointerId:event.pointerId,id:target.dataset.targetId,x:event.clientX,y:event.clientY,time:performance.now(),scroll:document.scrollingElement.scrollTop};
}
async targetPointerUp(event){
this.targetPointers?.delete(event.pointerId);
const down=this.tapDown;this.tapDown=null;if(!down||down.pointerId!==event.pointerId||this.route!=='work')return;
const target=event.target.closest('[data-target-id][data-action="target.select"]'),now=performance.now();
if(!target||target.dataset.targetId!==down.id||now-down.time>TAP_MAX_DURATION_MS||Math.hypot(event.clientX-down.x,event.clientY-down.y)>TAP_MOVE_PX||Math.abs(document.scrollingElement.scrollTop-down.scroll)>1){this.lastTap=null;return}
const previous=this.lastTap;this.lastTap={id:down.id,x:event.clientX,y:event.clientY,time:now,type:event.pointerType};
if(usesWorkflowWorkspace(this.state)){this.lastTap=null;if(!this.state.stopped)await this.send('target.select',{id:down.id});return}
 if(previous&&previous.id===down.id&&previous.type===event.pointerType&&now-previous.time<=DOUBLE_TAP_WINDOW_MS&&Math.hypot(event.clientX-previous.x,event.clientY-previous.y)<=DOUBLE_TAP_DISTANCE_PX){this.lastTap=null;await this.openSlide(down.id)}else await this.send('target.select',{id:down.id});
}
closeModal(restore=true){closeOverlay(this.querySelector('#modal'),()=>{if(restore)this.lastFocus?.focus()})}
async hideGuide(topic){
  const session=this.state.session;
  try{
    const response=await fetch('/api/guide-hide',{method:'POST',keepalive:true,
      headers:{'Content-Type':'application/json','X-MCV-Token':this.state.csrf_token},
      body:JSON.stringify({topic:String(topic)})});
    const saved=await response.json();
    if(!response.ok||!guideHidden(saved,topic))throw Error();
    if(this.state.session===session)this.state.hidden_guides=saved.hidden_guides;
  }catch{this.notify('未能保存偏好，本次已收起。请检查本机存储后重试')}
}
async click(event){
// Touch browsers can retarget the synthetic click on long-press release to
// the newly opened scrim. A fresh pointerdown always starts a new action.
if(this.logoHoldTriggered&&this.overlay==='pin'&&event.target?.matches?.('#modal .overlay')){
  this.logoHoldTriggered=false;event.preventDefault();
  this.querySelector('#modal input')?.focus({preventScroll:true});return;
}
if(event.target?.matches?.('#modal .overlay')){
  if(this.overlay==='confirm'){
    if(this.state?.confirmation?.kind!=='motion')await this.send('confirm',{id:this.confirmId,answer:false});
    return;
  }
  if(this.overlay){this.pendingNavigation=null;this.overlay=null;this.closeModal();return}
}
const flowHelp=this.querySelector?.('.d8-flow-help[open]');
if(flowHelp&&!flowHelp.contains(event.target))flowHelp.open=false;
for(const menu of this.querySelectorAll('#header .kiosk-menu[open]')){
  if(!menu.contains(event.target)||event.target.closest('button'))menu.open=false;
}
if(this.logoHoldTriggered&&event.target.closest('[data-logo]')){this.logoHoldTriggered=false;event.preventDefault();event.stopPropagation();return}
const actionNode=event.target.closest('[data-action]');
if(!actionNode||actionNode.disabled)return;
const action=actionNode.dataset.action,args=JSON.parse(actionNode.dataset.args||'{}');
if(action==='report.json'){
  const path=this.state.workflow?.report?.links?.json;
  if(!/^\/workflow-runs\/[a-f0-9]{24}\/report\.json$/.test(path))return this.notify('报告路径不可用');
  this.overlay='report.json';
  this.showOverlay('<section class="dialog report-json" role="dialog" aria-modal="true" aria-label="报告原始数据">'+
    '<div class="dialog-head"><h2>报告原始数据</h2>'+button('关闭','overlay.close')+'</div>'+
    '<pre data-report-json>正在读取报告…</pre></section>');
  const output=this.querySelector('#modal [data-report-json]');
  try{
    const r=await fetch(path);
    if(!r.ok)throw Error();
    output.textContent=JSON.stringify(await r.json(),null,2);
  }catch{output.textContent='未能读取本机报告。请关闭后重试。'}
  return;
}
if(action==='target.select'&&this.route==='work'&&event.detail!==0&&actionNode.hasAttribute('data-target-id')){event.preventDefault();return}
if(action==='guide.toggle'||action==='guide.hide'){
  if(action==='guide.hide')await this.hideGuide(args.topic);
  if(!actionNode.isConnected)return;
  actionNode.closest('.six-guide').outerHTML=guide(args.topic,this.state,Boolean(args.visible));
  this.querySelector('.six-guide .guide-toggle')?.focus({preventScroll:true});
  return;
}
if(action==='calibration.open'){
  if(this.state.busy||this.state.confirmation||this.state.adjustment?.active||this.state.treatment?.active)
    return this.notify('请先结束当前操作，再进行标定');
  this.overlay=null;this.closeModal(false);this.calUI=new Calibration(this);return;
}
if(action==='tool.back'&&this.savedCal){
  const form=this.savedCal;
  await this.navigate('work');
  if(this.route!=='work')return;
  this.savedCal=null;this.calUI=new Calibration(this);this.calUI.form=form;
  this.calUI.page=1;this.calUI.touched=true;this.calUI.render();return;
}
if(action==='cal.import'){
  this.overlay='calibration';
  this.calGuideIndex=guideHidden(this.state,'xy')?null:0;
  this.showOverlay(calibration(this.state,this.calGuideIndex));return;
}
if(action==='cal.guide'){
  if(args.permanent)await this.hideGuide('xy');
  if(!actionNode.isConnected)return;
  this.calGuideIndex=args.index;
  const host=this.querySelector('[data-cal-guide]');
  host.innerHTML=calibrationGuide(args.index,this.state);
  host.querySelector('.primary, .guide-toggle')?.focus({preventScroll:true});
  return;
}
if(this.calUI&&this.overlay!=='calibration'&&
   (action.startsWith('cal.')||action.startsWith('calibration.')||['scan.focus','arm','zero','camera.open','camera.restart','disarm'].includes(action))){
  await this.calUI.click(action,args,actionNode);return;
}
if(action==='calibration.measure'||action==='calibration.approve'){
  if(action==='calibration.approve')Object.assign(args,{operator:this.querySelector('#cal-operator').value,confirm:true});
  if(await this.send(action,args,actionNode)&&this.overlay==='calibration'){
    this.calGuideIndex=null;
    this.showOverlay(calibration(this.state,this.calGuideIndex));
  }
  return;
}
if(action==='focus.full'){
  if(this.route==='work'&&this.online&&this.state?.phase==='live'&&!this.state?.panorama&&!this.state?.workflow){
    const viewer=document.createElement('mcv-live-view');
    viewer.setAttribute('compact','');viewer.setAttribute('floating','');
    this.append(viewer);updateCameraOverlay(this);viewer.openFullscreen();if(!viewer.full)viewer.remove();
  }return
}
if(action==='workflow.image'){this.workspaceFrame=args.kind;this.renderPage();return}
if(action==='open-prefocus'){
  const s=this.state;
  if(!this.online||!s||s.busy||s.confirmation||s.stopped)return this.notify('请先处理当前状态，再进入对焦');
  if(s.workflow||!['idle','live'].includes(s.phase))return this.notify('请先结束本轮，选择新一轮后再对焦');
  if(!Object.hasOwn(s,'scan_focus'))return this.notify('当前版本不支持扫描前对焦');
  if(s.mode==='mock')this.mockWorkflowEntry=true;
  await this.navigate('work',null,{step:1});
  return;
}
if(action==='workflow.mock-entry'){
  if(this.mockWorkflowEntry&&this.state.arm_scope==='workflow'&&!await this.send('disarm'))return;
  this.mockWorkflowEntry=!this.mockWorkflowEntry;this.renderPage();return
}
if(action==='slide.open'){await this.openSlide(Object.hasOwn(args,'id')?args.id:this.state?.adjustment?.target_id??this.state?.treatment?.target_id??null);return}
if(action==='slide.close'){if(this.querySelector('mcv-slide-align')?.hasPending||this.state?.busy){this.notify('位置未落账：请先确认或撤销');return}await this.navigate(this.slideSource||'work');return}
if(action==='treatment.select'){await this.send('target.enter',{id:args.id});return}
if(action==='nav'||action==='flow.nav'||action==='tool.nav'||action==='tool.back'){
  // The cover enters the formal workflow. A historical script already in
  // progress keeps its own navigation. This choice never sends an intent.
  if(actionNode.matches('.home-start')&&this.state?.mode==='mock'&&
     ['idle','live'].includes(this.state.phase)&&!this.state.stopped&&!this.state.busy)this.mockWorkflowEntry=true;
  const destination=action==='tool.back'?(this.route==='capture'?{id:'home'}:this.toolOrigin||flowDestination(workStep(this.state||{}))):args;
  this.overlay=null;this.closeModal(false);
  await this.navigate(destination.id,destination.mode||null,{step:destination.step??null});
  return;
}
if(action==='treatment.open'){if(await this.send('target.enter',{id:args.id},actionNode)){this.treatmentSource={id:args.source||this.route,mode:args.mode||this.reviewMode};this.treatmentHistory=null;this.navigate('treatment')}return}
if(action==='treatment.back'){this.navigate(this.treatmentSource.id,this.treatmentSource.mode);return}
if(action==='treatment.leave-confirm'){const next=this.pendingNavigation;this.pendingNavigation=null;this.overlay=null;this.closeModal(false);if(next)this.navigate(next.id,next.mode,{discardTreatment:true,step:next.step??null});return}
if(action==='treatment.gear'){this.treatmentGearMm=args.mm;this.renderPage();return}
if(action==='treatment.history'){this.treatmentHistory=args.sequence??null;this.renderPage();return}
if(action==='adjust.navigation'){this.overlay=null;this.closeModal(false);const ok=await this.send('adjust.exit',{},actionNode);if(!ok)this.pendingNavigation=null;return}
if(action==='gear'){this.gear=args.value;const matched=xyGearsForScale(this.state?.steps_per_mm??DEFAULT_XY_STEPS_PER_MM).find(g=>g.value===args.value);this._gearMm=matched?matched.mm:null;this.renderPage();return}
if(action==='adjust.gear'){this.adjustGearMm=args.mm;this.renderPage();return}
if(action==='adjust.gear-group'){this.gearGroup=args.group;this.adjustGearMm=args.group==='coarse'?5:.5;this.renderPage();return}
if(action==='panorama.mark-toggle'){this.openAnnotation();return}
if(action==='annotation.edit'){this.openAnnotation(args.id);return}
if(action==='annotation.discard'){this.annotationDraft=null;this.overlay=null;this.closeModal(false);const next=this.pendingNavigation||{id:this.reviewRoute()};this.pendingNavigation=null;this.navigate(next.id,next.mode,{step:next.step??null});return}
if(action==='panorama.add'){
this.openAnnotation();return}
if(action==='demo'){this.notify('组件演示 · 未派发控制意图');return}
if(action==='gallery.segment'){actionNode.closest('mcv-segments').data={...actionNode.closest('mcv-segments').data,value:args.value};return}
if(action==='gallery.check'){const el=actionNode.closest('mcv-check');el.data={...el.data,approved:!el.data.approved};return}
if(action==='gallery.toggle'){const el=actionNode.closest('mcv-toggle');el.data={...el.data,enabled:!el.data.enabled};return}
if(action==='camera.capture'){
  if(await this.send('camera.capture',{},actionNode))this.notify(this.state.mode==='mock'?'已保存模拟照片':'已保存 · 仅照片');
  return;
}
if(action==='logs'){this.logOpen=!this.logOpen;this.renderLogs();return}
if(action==='overlay.close'){this.pendingNavigation=null;this.overlay=null;this.closeModal();return}
if(action==='pin.key'){const input=actionNode.closest('mcv-pin').querySelector('input');input.value=args.key==='清空'?'':args.key==='退格'?input.value.slice(0,-1):(input.value+args.key).slice(0,12);return}
if(action==='pin.submit'){const pin=this.querySelector('#modal input').value;if(await this.send('maintenance.unlock',{pin},actionNode)){
    if(this.calUI){this.overlay=null;this.closeModal(false);this.calUI.render()}
    else this.maintenance();
  }return}
if(action==='scale'){document.documentElement.style.fontSize=(args.value*16)+'px';try{localStorage.setItem('mcv-scale',args.value)}catch{}this.notify('显示缩放已保存');return}
if(action==='gallery'){this.overlay=null;this.closeModal(false);this.navigate('gallery');return}
if(action==='maintenance.action'){
if(args.command==='reboot'&&!args.confirmed){this.overlay='reboot-confirm';this.showOverlay('<section class="dialog" role="dialog" aria-modal="true" aria-labelledby="reboot-confirm-title"><div class="dialog-head"><h2 id="reboot-confirm-title">重启这台电脑？</h2>'+button('× 关闭','overlay.close',{},'text-button dialog-close')+'</div><p>会关闭当前桌面应用；请先保存其他工作。</p><div class="row">'+button('取消','overlay.close')+button('确认重启','maintenance.action',{command:'reboot',confirmed:true},'danger')+'</div></section>');return}
if(await this.send(action,{command:args.command},actionNode)){
  this.overlay=null;this.closeModal(false);
  if(args.command==='exit'){
    this.exiting=true;this.online=false;this.events.close();clearInterval(this.clockTimer);
    window.removeEventListener('pagehide',this.leavePage);
    this.querySelector('#header').replaceChildren();
    this.querySelector('#network').replaceChildren();
    this.querySelector('#content').innerHTML='<section class="page exit-message"><h1>已请求退出</h1><p>'+
      (this.state.kiosk_managed?'启动器正在收尾。如专属窗口仍在，请手动关闭本窗口（Alt + F4）。':'若浏览器仍在，请手动关闭此窗口（Alt + F4）。')+'</p></section>';
  }else this.notify(args.command==='continue'?'已返回运行':'已提交给本机启动器');
}
return}
if(action==='stop'){
  if(await this.send('stop',{},actionNode)){this.overlay=null;this.closeModal(false)}
  return;
}
await this.send(action,args,actionNode);
}
openAnnotation(id=null){
const s=this.state;if(!this.online||!s?.panorama||s.phase!=='review'||s.busy||s.stopped||s.confirmation||s.adjustment?.active)return;
const target=id?s.targets.find(t=>t.id===id):null;
if(id&&target?.source!=='manual'){this.notify('仅人工补标目标可以改形状');return}
this.annotationDraft=createDraft(target,s.panorama);this.navigate('annotation');
}
cancelAnnotation(){
if(!this.annotationDraft||this.annotationSaving)return;
this.querySelector('mcv-annotation')?.finishInteraction();
if(draftDirty(this.annotationDraft)){this.overlay='annotation-discard';this.showOverlay('<section class="dialog" role="dialog" aria-modal="true" aria-labelledby="annotation-discard-title"><div class="dialog-head"><h2 id="annotation-discard-title">放弃未保存的轮廓？</h2>'+button('× 关闭','overlay.close',{},'text-button dialog-close')+'</div><p>本次绘制与改点尚未写入目标账本。</p><div class="row">'+button('继续编辑','overlay.close')+button('放弃更改','annotation.discard',{},'danger')+'</div></section>');return}
this.annotationDraft=null;const next=this.pendingNavigation||{id:this.reviewRoute()};this.pendingNavigation=null;this.navigate(next.id,next.mode,{step:next.step??null});
}
async saveAnnotation(event){
const view=event.target.closest('mcv-annotation'),draft=this.annotationDraft;
if(!view||!draft||this.annotationSaving||this.route!=='annotation'||this.state?.phase!=='review')return;
const geometry=view.getGeometry();if(!geometry)return;
this.annotationSaving=true;view.setSaving(true);
try{if(await this.send('target.annotate',{...(draft.targetId?{id:draft.targetId}:{}),geometry})&&this.annotationDraft===draft&&this.route==='annotation'&&this.state?.phase==='review'){this.annotationDraft=null;this.navigate(this.reviewRoute())}}
finally{this.annotationSaving=false;view.setSaving(false)}
}
holdStart(event){
  const logo=event.target.closest('[data-logo]');
  if(!logo)this.logoHoldTriggered=false;
  if(!logo||event.button!==0)return;
  this.startLogoHold(logo,[event.clientX,event.clientY]);
}
startLogoHold(logo,point=null){
  clearTimeout(this.holdTimer);
  this.logoHoldTriggered=false;
  this.holdTarget=logo;
  this.holdPoint=point;
  this.holdActive=true;
  startHoldVisual(logo);
  this.holdTimer=setTimeout(()=>{this.logoHoldTriggered=true;this.openPin()},4000);
}
openPin(){if(this.state?.confirmation){this.notify('请先处理当前确认请求');return}this.overlay='pin';this.showOverlay('<section class="dialog" role="dialog" aria-modal="true" aria-label="维护解锁"><div class="dialog-head"><h2>维护入口</h2>'+button('× 关闭','overlay.close',{},'text-button dialog-close')+'</div><p>输入本机 PIN</p><div id="pin-mount"></div></section>');mount(this.querySelector('#pin-mount'),'mcv-pin',{});this.querySelector('#modal input').focus()}
showOverlay(html){const host=this.querySelector?.('#modal');if(!host)return;this.querySelector('.d8-flow-help[open]')?.removeAttribute('open');this.lastFocus=document.activeElement;host.innerHTML='<div class="overlay">'+html+'</div>';this.querySelector('#modal button')?.focus()}
maintenance(){this.overlay='maintenance';this.showOverlay('<section class="dialog stack maintenance-menu" role="dialog" aria-modal="true" aria-label="维护菜单"><div class="dialog-head"><h2>维护菜单</h2>'+button('× 关闭','overlay.close',{},'text-button dialog-close')+'</div><p>仅影响本机，不重发运动命令。</p><div class="maintenance-actions">'+button('XY 标定','calibration.open')+button('继续运行','maintenance.action',{command:'continue'},'primary')+(this.state.kiosk_managed?button('重启界面','maintenance.action',{command:'restart_ui'}):'')+button('退出到桌面','maintenance.action',{command:'exit'})+(this.state.kiosk_managed?button('重启电脑','maintenance.action',{command:'reboot'},'danger'):'')+'</div><h3>显示缩放</h3><div class="row">'+[.875,1,1.125].map(value=>button((value*100)+'%','scale',{value})).join('')+'</div>'+button('组件展示 · 内部','gallery')+'<h3>注册页面</h3><div class="row">'+[...pages.values()].filter(p=>p.navOrder===null&&!p.internal).map(p=>button(p.title,'nav',{id:p.id})).join('')+'</div>'+button('关闭','overlay.close')+'</section>')}
renderConfirmation(){
const pending=this.state?.confirmation;
if(pending?.id===this.confirmId){
  if(pending?.kind==='motion'&&motorPower(this.state,this.online).blocked){
    const accept=this.querySelector('mcv-confirm button.primary');
    if(accept)accept.disabled=true;
  }
  return;
}
this.confirmId=pending?.id;
if(pending){
  this.overlay='confirm';this.lastFocus=document.activeElement;
  this.querySelector('#modal').innerHTML='<div class="overlay"><mcv-confirm></mcv-confirm></div>';
  const confirm=this.querySelector('#modal mcv-confirm');
  const simulated=this.state.mode==='mock'&&pending.kind==='motion';
  confirm.data=simulated?{...pending,lines:(pending.lines||[]).map(line=>
    line.replace('确认后才会打开串口发送；','仅模拟位移，不向真机发送指令。'))}:pending;
  confirm.querySelector('.dialog').insertAdjacentHTML('afterbegin',scanSafetyHTML(this.state));
  if(pending.kind==='motion'&&motorPower(this.state,this.online).blocked)confirm.querySelector('button.primary').disabled=true;
  this.clock();
  confirm.querySelector('button')?.focus();
}
else if(this.overlay==='confirm'){this.overlay=null;this.closeModal()}
}
renderLogs(){const drawer=this.querySelector('#drawer');drawer.innerHTML=this.logOpen?'<aside class="drawer" aria-label="运行日志"><div class="row"><h2>运行日志</h2>'+button('关闭','logs')+'</div><div id="log-list"></div></aside>':'';if(this.logOpen)(this.state?.logs||[]).slice().reverse().forEach(log=>mount(drawer.querySelector('#log-list'),'mcv-log',{...log,details:true}))}
clock(){
  // Five missed one-second heartbeats invalidate the displayed permission. The
  // next snapshot has to come from the bridge, never from a locally kept timer.
  if(this.online&&this.state?.mode==='real'&&performance.now()-this.lastStreamAt>5000){
    this.loseStream();
    this.notify('状态更新超时，操作已锁定，请核对设备');
  }
  this.querySelectorAll('[data-deadline]').forEach(node=>{const remaining=Math.max(0,Math.ceil(Number(node.dataset.deadline)-Date.now()/1000));node.textContent=remaining;if(!remaining)node.closest('mcv-confirm')?.querySelectorAll('button.primary').forEach(b=>b.disabled=true)})}
key(event){
if(event.key==='Escape'&&this.overlay==='confirm'){this.send('confirm',{id:this.confirmId,answer:false});return}
if(event.key==='Escape'&&this.overlay){this.pendingNavigation=null;this.overlay=null;this.closeModal(false);return}
const menu=this.querySelector?.('#header .kiosk-menu[open]');
if(event.key==='Escape'&&menu){menu.open=false;menu.querySelector('summary').focus();return}
const flowHelp=this.querySelector?.('.d8-flow-help[open]');
if(event.key==='Escape'&&flowHelp){flowHelp.open=false;flowHelp.querySelector('summary').focus();return}
const slide=this.querySelector('mcv-slide-align');
if(slide&&event.key==='Escape'){if(slide.hasPending){this.notify('位置未落账：请先处理待确认项');return}this.querySelector('[data-action="slide.close"]:not(:disabled)')?.click();return}
if(slide&&!this.overlay&&event.key==='Tab'){const items=[...slide.querySelectorAll('button:not(:disabled):not([hidden]),[role="slider"]')].filter(n=>n.getBoundingClientRect().width);const first=items[0],last=items.at(-1);if(event.shiftKey&&event.target===first){event.preventDefault();last?.focus()}else if(!event.shiftKey&&event.target===last){event.preventDefault();first?.focus()}}
if(event.key==='Escape'&&this.route==='annotation'){this.cancelAnnotation();return}
if(['Enter',' '].includes(event.key)&&event.target.matches('svg [data-action="target.select"]')){event.preventDefault();this.send('target.select',JSON.parse(event.target.dataset.args));return}
if(event.target.matches('[data-logo]')){
  if(event.key===' ')this.logoHoldTriggered=false;
  if(event.key==='Enter'){
    event.preventDefault();
    if(!event.repeat){this.keyboardLogoHold=true;this.startLogoHold(event.target)}
  }
}
if(event.key==='Tab'&&this.querySelector('#modal .overlay')){
const items=[...this.querySelectorAll('#modal button:not(:disabled),#modal input')];if(!items.length)return;
const first=items[0],last=items.at(-1);if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus()}else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus()}}
}
}
customElements.define('mcv-shell',Shell);


