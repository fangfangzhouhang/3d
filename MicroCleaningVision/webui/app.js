import {calibration,stepOf} from './six-step.js';
import {button,escape as e,mount} from './components.js';
import {pages,registerPage} from './pages.js';
import './treatment.js';
import './slide-align.js';
import {loopRoute,usesWorkflowWorkspace,workflowStepsHTML} from './loop.js';
import {flowHTML,workStep} from './flow.js';
import {cameraStatus} from './camera-view.js';
import {createDraft,draftDirty} from './annotation.js';
import {DEFAULT_XY_STEPS_PER_MM,gearStepsForMm,validStepsPerMm,xyGearsForScale} from './xy-scale.js';
import {snapshotNumbers,stopNumberAnimations,animateNumbers,decorateHoldTargets,startHoldVisual,stopHoldVisual,setPendingButton,closeOverlay} from './motion.js';
registerPage('treatment','单目标处理台','mcv-treatment',null,true);
registerPage('slide-align','滑动微调','mcv-slide-align',null,true);
export const DOUBLE_TAP_WINDOW_MS=360, DOUBLE_TAP_DISTANCE_PX=24, TAP_MAX_DURATION_MS=280, TAP_MOVE_PX=12;
const tools = new Map([['jog','手动控制'],['detect','实时画面']]);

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
this.addEventListener('click',event=>this.click(event));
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
this.events.addEventListener('state',event=>{try{this.accept(JSON.parse(event.data))}catch{this.notify('状态解析失败')}});
this.events.onopen=()=>{this.online=true;this.network();this.renderHeader()};
this.events.onerror=()=>{this.online=false;this.network();this.renderHeader()};
this.renderPage();
}
disconnectedCallback(){window.removeEventListener('popstate',this.historyTrap);window.removeEventListener('blur',this.stopInteraction);document.removeEventListener?.('visibilitychange',this.visibilityStop);stopHoldVisual(this.holdTarget);this.headerObserver?.disconnect();this.events?.close();clearInterval(this.clockTimer);clearTimeout(this.holdTimer)}
async load(){try{const r=await fetch('/api/state');if(!r.ok)throw Error();this.accept(await r.json())}catch{this.online=false;this.network();this.renderHeader()}}
accept(s){
  const previous=this.state;
  if(previous?.session===s.session&&previous.revision>s.revision)return;
  if(s.mode==='mock'&&s.scan?.status==='failed'&&
     (previous?.session!==s.session||previous?.scan?.status!=='failed'))this.mockWorkflowEntry=true;
  if(previous?.session!==s.session||previous?.panorama?.frame!==s.panorama?.frame)this.workspaceFrame=null;
  if(previous&&previous.session!==s.session){
    this.overlay=null;this.confirmId=null;
    this.querySelector('#modal').replaceChildren();
    this.notify('桥已重启：已重新读取桥端账本，请核对状态');
  }
  if(previous?.phase!==s.phase){this.reviewMode=null;this.flowStep=null}
  const keepCurrent=(tools.has(this.route)&&!s.adjustment?.active)||(this.route==='slide-align'&&s.treatment?.active&&s.adjustment?.step!=='confirm');
  let route=keepCurrent?this.route:loopRoute(s,previous,this.route);
  if(this.route==='annotation'&&(s.phase!=='review'||s.stopped||s.adjustment?.active||previous?.session!==s.session)){
    this.annotationDraft=null;route='work';
    if(this.overlay==='annotation-discard'){this.overlay=null;this.closeModal(false)}
  }
  if(['treatment','slide-align'].includes(this.route)&&!s.treatment?.active)route='work';
  if(this.pendingNavigation&&previous?.adjustment?.active&&!s.adjustment?.active){
    route=this.pendingNavigation.id;
    this.reviewMode=this.pendingNavigation.mode||null;
    this.flowStep=this.pendingNavigation.step??null;
    this.pendingNavigation=null;
  }
  const nextScale=validStepsPerMm(s.steps_per_mm,DEFAULT_XY_STEPS_PER_MM);
  if(nextScale!==this._lastStepsPerMm){
    this._lastStepsPerMm=nextScale;
    this.gear=gearStepsForMm(this._gearMm??1,nextScale);
  }
  if(s.phase!=='review')this.markMode=false;
  if(this.overlay==='calibration'&&s.calibration?.status!==this.state?.calibration?.status)this.showOverlay(calibration(s));
  this.state=s;
  if(route==='gallery'&&!s.maintenance)route='work';
  if(route!==this.route){this.route=route;history.replaceState(null,'','#'+route)}
  this.online=true;this.network();this.renderPage();this.renderConfirmation();
  if(this.logOpen)this.renderLogs();
}
network(){this.querySelector('#network').innerHTML=this.online?'':'<div class="offline" role="status">桥未连接 · 操作暂停 · 正在重连</div>';this.querySelector('mcv-slide-align')?.updateState(this.state,{online:this.online});if(!this.online){this.querySelector('mcv-jog')?.setOffline();this.querySelector('mcv-live-view')?.setOffline()}}
currentFlowStep(){
  if(tools.has(this.route)&&this.toolOrigin)return this.toolOrigin.step;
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
renderHeader(){
  const header=this.querySelector('#header');
  if(this.route==='home'){
    if(header.firstElementChild)header.replaceChildren();
    this.workflowHTML=null;
    if(this.logOpen){this.logOpen=false;this.renderLogs()}
    return;
  }
  if(!header.firstElementChild)header.innerHTML='<header class="topbar">'+
  '<button type="button" class="logo" data-logo data-action="nav" data-args="{&quot;id&quot;:&quot;home&quot;}" aria-label="回主页" title="点按回主页 · 长按 4 秒进入维护">MCV</button>'+
  '<div class="topbar-workflow"></div><div class="topbar-controls">'+
  '<div class="topbar-status" role="status"><span class="tag" data-bridge-mode></span><span class="muted" data-camera-status></span></div>'+
  [...tools].map(([id,label])=>button(label,'tool.nav',{id},'tool-entry')).join('')+
  button('日志','logs')+'<div class="emergency-group" role="group" aria-label="停止操作">'+
  button('停止','stop',{},'danger global-stop')+
  '</div></div></header>';
  const state=this.state||{};
  const mode=header.querySelector('[data-bridge-mode]');
  const modeLabel=state.mode==='real'?'REAL':state.mode==='mock'?'MOCK':'待连接';
  const camera=header.querySelector('[data-camera-status]');
  const cameraLabel=cameraStatus(this.state,this.online);
  if(mode.textContent!==modeLabel)mode.textContent=modeLabel;
  if(camera.textContent!==cameraLabel)camera.textContent=cameraLabel;
  const workflow=(state.mode==='real'||this.mockWorkflowEntry||usesWorkflowWorkspace(state))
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
if(['review','report'].includes(id)&&usesWorkflowWorkspace(this.state))id='work';
const destination={id,mode,...(step===null?{}:{step})};
if(this.querySelector?.('mcv-slide-align')?.hasPending){this.notify('位置未落账：请先处理待确认项');return}
if(tools.has(id)&&!tools.has(this.route))this.rememberToolOrigin();
if(this.annotationDraft&&this.route==='annotation'&&id!=='annotation'){this.pendingNavigation=destination;this.cancelAnnotation();return}
const leavingAdjustment=Boolean(this.state?.adjustment?.active)&&(!['work','slide-align'].includes(id)||(['review','report'].includes(requestedId)&&usesWorkflowWorkspace(this.state)));
if(leavingAdjustment){this.pendingNavigation=destination;if(!['work','slide-align','report'].includes(this.route)){this.route='work';history.replaceState(null,'','#work');this.renderPage()}this.overlay='adjust-navigation';this.notify('正在人工微调，先退出微调才能离开本页');this.showOverlay('<section class="dialog" role="dialog" aria-modal="true" aria-labelledby="adjust-nav-title"><div class="dialog-head"><h2 id="adjust-nav-title">正在人工微调</h2>'+button('× 关闭','overlay.close',{},'text-button dialog-close')+'</div><p>正在人工微调，先退出微调才能离开本页；不会静默丢弃偏移账本。</p><div class="row">'+button('继续微调','overlay.close')+button('退出微调','adjust.navigation',{},'primary')+'</div></section>');return}
 if(!pages.has(id))id='home';if(id==='annotation'&&!this.annotationDraft)id=this.reviewRoute();if(id==='treatment'&&!this.state?.treatment?.active)id=this.reviewRoute();
if(id==='slide-align'&&!this.state?.treatment?.active){await this.openSlide(null);return}
if(id==='gallery'&&!this.state?.maintenance){this.notify('请先解锁维护菜单');return}
this.reviewMode=mode;this.flowStep=step;history.replaceState(null,'','#'+id);this.route=id;this.renderPage();
if(id==='jog')await this.querySelector?.('mcv-jog')?.loading;
}
treatmentHasPendingOffset(){const a=this.state?.treatment;if(!a?.active||!a.nozzle_mm||Math.hypot(a.delta_mm?.x||0,a.delta_mm?.y||0)<1e-9)return false;const target=this.state.targets.find(t=>t.id===a.target_id),shot=target?.history?.findLast(x=>x.source==='处理台点喷');return !shot?.nozzle_mm||Math.hypot(a.nozzle_mm.x-shot.nozzle_mm.x,a.nozzle_mm.y-shot.nozzle_mm.y)>1e-9}
renderPage(){
this.renderHeader();
// Keep the cover's focus and long-press target in place during bridge updates.
if(this.route==='home'&&this.querySelector('mcv-home'))return;
const live=this.querySelector('mcv-live-view');
if(live&&this.route==='detect'){
  live.data={state:this.state||{},online:this.online,send:live.data.send};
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
const sameStep=previousSix?.dataset.step===String(stepOf(s));
const historyScroll=sameStep?previousSix.querySelector('.six-history')?.scrollTop:undefined;
const openGuide=sameStep&&previousSix?.querySelector('.six-guide details[open]');
const workReviewScroll=usesWorkflowWorkspace(s)&&sameStep?this.querySelector('.real-review-workspace .panorama-rail')?.scrollTop:undefined;
const content=this.querySelector('#content');content.replaceChildren();mount(content,page.component,{state:s,gear:this.gear,gearMm:this.adjustGearMm,gearGroup:this.gearGroup,markMode:this.markMode,reviewMode:this.reviewMode,workspaceFrame:this.workspaceFrame,mockWorkflowEntry:this.mockWorkflowEntry,editor:this.annotationDraft,treatmentGearMm:this.treatmentGearMm,treatmentSource:this.treatmentSource,treatmentHistory:this.treatmentHistory,id:page.id,online:this.online,send:(...args)=>this.send(...args)});if(adjustScroll!==undefined&&this.querySelector('.adjust-console'))this.querySelector('.adjust-console').scrollTop=adjustScroll;
if(openGuide)this.querySelector('.six-guide details')?.setAttribute('open','');
if(historyScroll)this.querySelector('.six-history')?.scrollTo(0,historyScroll);
if(workReviewScroll!==undefined){
  const rail=this.querySelector('.real-review-workspace .panorama-rail');
  if(rail)rail.scrollTop=workReviewScroll;
}
if(page.id==='home')decorateHoldTargets(content);
if(retainedUpload){retainedUpload.data={runId:s.report.run_id,csrfToken:s.csrf_token};content.querySelector('mcv-dataset-upload')?.replaceWith(retainedUpload)}
content.firstElementChild?.classList.toggle('d6-view-enter',routeChanged);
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
if(!this.online||!this.state){this.notify('桥未连接，未发送操作');return false}
if(intent==='target.enter')return this.treatmentRequest('enter',{id:args.id??null},source);
if(['slide-align','treatment'].includes(this.route)){
 if(intent==='arm')return this.treatmentRequest('move',{phase:'arm'},source);
 if(intent==='jog')return this.treatmentRequest('move',{phase:'submit',x_steps:args.dx*(args.axis_steps?.[0]??args.steps),y_steps:args.dy*(args.axis_steps?.[1]??args.steps)},source);
 if(intent==='confirm'&&this.state.confirmation?.kind==='motion')return this.treatmentRequest('move',{phase:'confirm',confirmation_id:args.id,answer:args.answer},source);
 if(intent==='target.spray'||intent==='target.recheck')return this.treatmentRequest(intent.slice(7),{id:args.id},source);
}
const key=this.actionKey(source);if(key&&this.pendingActions.has(key))return false;
if(key){this.pendingActions.add(key);this.renderPending()}
try{const r=await fetch('/api/intents',{method:'POST',headers:{'Content-Type':'application/json','X-MCV-Token':this.state.csrf_token},body:JSON.stringify({protocol:'mcv-web-v1',request_id:crypto.randomUUID(),intent,args})});const result=await r.json();if(!r.ok)throw Error(result.message||result.error);await this.load();return true}catch(err){this.notify(err.message||'请求未完成，请核对状态后再操作');return false}finally{if(key){this.pendingActions.delete(key);this.renderPending()}}}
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
async click(event){
if(event.target?.matches?.('#modal .overlay')){
  if(this.overlay==='confirm'){
    if(this.state?.confirmation?.kind!=='motion')await this.send('confirm',{id:this.confirmId,answer:false});
    return;
  }
  if(this.overlay){this.pendingNavigation=null;this.overlay=null;this.closeModal();return}
}
const flowHelp=this.querySelector?.('.d8-flow-help[open]');
if(flowHelp&&!flowHelp.contains(event.target))flowHelp.open=false;
if(this.logoHoldTriggered&&event.target.closest('[data-logo]')){this.logoHoldTriggered=false;event.preventDefault();event.stopPropagation();return}
const actionNode=event.target.closest('[data-action]');
if(!actionNode||actionNode.disabled)return;
const action=actionNode.dataset.action,args=JSON.parse(actionNode.dataset.args||'{}');
if(action==='target.select'&&this.route==='work'&&event.detail!==0&&actionNode.hasAttribute('data-target-id')){event.preventDefault();return}
if(action==='calibration.open'){this.overlay='calibration';this.showOverlay(calibration(this.state));return}
if(action==='calibration.measure'||action==='calibration.approve'){
  if(action==='calibration.approve')Object.assign(args,{operator:this.querySelector('#cal-operator').value,confirm:true});
  if(await this.send(action,args,actionNode)&&this.overlay==='calibration')this.showOverlay(calibration(this.state));
  return;
}
if(action==='workflow.image'){this.workspaceFrame=args.kind;this.renderPage();return}
if(action==='workflow.mock-entry'){this.mockWorkflowEntry=!this.mockWorkflowEntry;this.renderPage();return}
if(action==='slide.open'){await this.openSlide(Object.hasOwn(args,'id')?args.id:this.state?.adjustment?.target_id??this.state?.treatment?.target_id??null);return}
if(action==='slide.close'){if(this.querySelector('mcv-slide-align')?.hasPending||this.state?.busy){this.notify('位置未落账：请先确认或撤销');return}await this.navigate(this.slideSource||'work');return}
if(action==='treatment.select'){await this.send('target.enter',{id:args.id});return}
if(action==='nav'||action==='flow.nav'||action==='tool.nav'||action==='tool.back'){
  const destination=action==='tool.back'?this.toolOrigin||flowDestination(workStep(this.state||{})):args;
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
  if(await this.send('camera.capture',{},actionNode))this.notify('照片已存证');
  return;
}
if(action==='logs'){this.logOpen=!this.logOpen;this.renderLogs();return}
if(action==='overlay.close'){this.pendingNavigation=null;this.overlay=null;this.closeModal();return}
if(action==='pin.key'){const input=actionNode.closest('mcv-pin').querySelector('input');input.value=args.key==='清空'?'':args.key==='退格'?input.value.slice(0,-1):(input.value+args.key).slice(0,12);return}
if(action==='pin.submit'){const pin=this.querySelector('#modal input').value;if(await this.send('maintenance.unlock',{pin},actionNode))this.maintenance();return}
if(action==='scale'){document.documentElement.style.fontSize=(args.value*16)+'px';try{localStorage.setItem('mcv-scale',args.value)}catch{}this.notify('显示缩放已保存');return}
if(action==='gallery'){this.overlay=null;this.closeModal(false);this.navigate('gallery');return}
if(action==='maintenance.action'){
if(args.command==='reboot'&&!args.confirmed){this.overlay='reboot-confirm';this.showOverlay('<section class="dialog" role="dialog" aria-modal="true" aria-labelledby="reboot-confirm-title"><div class="dialog-head"><h2 id="reboot-confirm-title">重启这台电脑？</h2>'+button('× 关闭','overlay.close',{},'text-button dialog-close')+'</div><p>会关闭当前桌面应用；请先保存其他工作。</p><div class="row">'+button('取消','overlay.close')+button('确认重启','maintenance.action',{command:'reboot',confirmed:true},'danger')+'</div></section>');return}
if(await this.send(action,{command:args.command},actionNode)){this.overlay=null;this.closeModal(false);this.notify(args.command==='continue'?'已返回运行':'维护指令已提交给本机 launcher')}return}
if(action==='stop'){await this.send('stop',{},actionNode);this.overlay=null;this.closeModal(false);return}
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
maintenance(){this.overlay='maintenance';this.showOverlay('<section class="dialog stack" role="dialog" aria-modal="true" aria-label="维护菜单"><div class="dialog-head"><h2>维护菜单</h2>'+button('× 关闭','overlay.close',{},'text-button dialog-close')+'</div><p>仅影响本机 Kiosk；不重发任何运动命令。</p>'+button('XY 标定','calibration.open')+button('继续运行','maintenance.action',{command:'continue'},'primary')+button('重启界面','maintenance.action',{command:'restart_ui'})+button('退出到桌面','maintenance.action',{command:'exit'})+button('重启电脑','maintenance.action',{command:'reboot'},'danger')+'<h3>显示缩放</h3><div class="row">'+[.875,1,1.125].map(value=>button((value*100)+'%','scale',{value})).join('')+'</div>'+button('组件展示 · 内部','gallery')+'<h3>注册页面</h3><div class="row">'+[...pages.values()].filter(p=>p.navOrder===null&&!p.internal).map(p=>button(p.title,'nav',{id:p.id})).join('')+'</div>'+button('关闭','overlay.close')+'</section>')}
renderConfirmation(){
const pending=this.state?.confirmation;
if(pending?.id===this.confirmId)return;
this.confirmId=pending?.id;
if(pending){this.overlay='confirm';this.lastFocus=document.activeElement;this.querySelector('#modal').innerHTML='<div class="overlay"><mcv-confirm></mcv-confirm></div>';this.querySelector('mcv-confirm').data=pending;this.querySelector('#modal button')?.focus()}
else if(this.overlay==='confirm'){this.overlay=null;this.closeModal()}
}
renderLogs(){const drawer=this.querySelector('#drawer');drawer.innerHTML=this.logOpen?'<aside class="drawer" aria-label="运行日志"><div class="row"><h2>运行日志</h2>'+button('关闭','logs')+'</div><div id="log-list"></div></aside>':'';if(this.logOpen)(this.state?.logs||[]).slice().reverse().forEach(log=>mount(drawer.querySelector('#log-list'),'mcv-log',{...log,details:true}))}
clock(){this.querySelectorAll('[data-deadline]').forEach(node=>{const remaining=Math.max(0,Math.ceil(Number(node.dataset.deadline)-Date.now()/1000));node.textContent=remaining;if(!remaining)node.closest('mcv-confirm')?.querySelectorAll('button').forEach(b=>b.disabled=true)})}
key(event){
if(event.key==='Escape'&&this.overlay==='confirm'){this.send('confirm',{id:this.confirmId,answer:false});return}
if(event.key==='Escape'&&this.overlay){this.pendingNavigation=null;this.overlay=null;this.closeModal(false);return}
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


