import {button,escape as e,mount,deviceStatus} from './components.js';
import {pages,registerPage} from './pages.js';
import './treatment.js';
import './slide-align.js';
import {loopRoute} from './loop.js';
import {createDraft,draftDirty} from './annotation.js';
import {snapshotNumbers,stopNumberAnimations,animateNumbers,decorateHoldTargets,startHoldVisual,stopHoldVisual,setPendingButton,closeOverlay} from './motion.js';
registerPage('treatment','单目标处理台','mcv-treatment',null,true);
registerPage('slide-align','滑动微调','mcv-slide-align',null,true);
export const DOUBLE_TAP_WINDOW_MS=360, DOUBLE_TAP_DISTANCE_PX=24, TAP_MAX_DURATION_MS=280, TAP_MOVE_PX=12;
class Shell extends HTMLElement {
connectedCallback(){
this.state=null;this.gear=320;this.adjustGearMm=.5;this.gearGroup='fine';this.markMode=false;this.route=location.hash.slice(1)||'home';this.overlay=null;this.confirmId=null;this.online=false;this.logOpen=false;
this.pendingActions=new Set();
this.annotationDraft=null;
this.treatmentGearMm=.05;this.treatmentSource={id:'report'};this.treatmentHistory=null;this.reviewMode=null;this.pendingNavigation=null;
this.stopInteraction=()=>{this.tapDown=null;this.holdActive=false;stopHoldVisual(this.holdTarget)};
this.visibilityStop=()=>{if(document.hidden)this.stopInteraction()};
window.addEventListener('blur',this.stopInteraction);
document.addEventListener?.('visibilitychange',this.visibilityStop);
// Views share one history entry. Refill the same-document guard on every Back.
history.pushState(null,'',location.href);
this.historyTrap=()=>history.pushState(null,'',location.pathname+location.search+'#'+this.route);
window.addEventListener('popstate',this.historyTrap);
let scale;try{scale=Number(localStorage.getItem('mcv-scale'))}catch{}if([.875,1,1.125].includes(scale))document.documentElement.style.fontSize=(16*scale)+'px';
this.innerHTML='<div id="header"></div><main id="content" class="content"></main><div id="modal"></div><div id="drawer"></div><div id="toast"></div><div id="network"></div>';
this.addEventListener('click',event=>this.click(event));
this.addEventListener('annotation-save',event=>this.saveAnnotation(event));
this.addEventListener('annotation-cancel',()=>this.cancelAnnotation());
this.addEventListener('pointerdown',event=>this.holdStart(event));
this.addEventListener('pointerdown',event=>this.targetPointerDown(event));
this.addEventListener('pointerup',event=>this.targetPointerUp(event));
for(const type of ['pointerup','pointercancel','pointerleave'])this.addEventListener(type,()=>clearTimeout(this.holdTimer));
for(const type of ['pointerup','pointercancel','pointerleave'])this.addEventListener(type,this.stopInteraction);
this.addEventListener('pointercancel',()=>{this.lastTap=null;this.targetPointers?.clear()});
this.addEventListener('pointermove',event=>{if(this.holdPoint&&Math.hypot(event.clientX-this.holdPoint[0],event.clientY-this.holdPoint[1])>12)clearTimeout(this.holdTimer)});
this.addEventListener('pointermove',event=>{if(this.holdPoint&&Math.hypot(event.clientX-this.holdPoint[0],event.clientY-this.holdPoint[1])>12){this.holdActive=false;stopHoldVisual(this.holdTarget)}});
this.addEventListener('keydown',event=>this.key(event));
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
this.events.onopen=()=>{this.online=true;this.network()};
this.events.onerror=()=>{this.online=false;this.network()};
this.renderPage();
}
disconnectedCallback(){window.removeEventListener('popstate',this.historyTrap);window.removeEventListener('blur',this.stopInteraction);document.removeEventListener?.('visibilitychange',this.visibilityStop);stopHoldVisual(this.holdTarget);this.events?.close();clearInterval(this.clockTimer);clearTimeout(this.holdTimer)}
async load(){try{const r=await fetch('/api/state');if(!r.ok)throw Error();this.accept(await r.json())}catch{this.online=false;this.network()}}
accept(s){if(this.state?.session===s.session&&this.state.revision>s.revision)return;if(this.state&&this.state.session!==s.session){this.overlay=null;this.confirmId=null;this.querySelector('#modal').replaceChildren();this.notify('桥已重启：已重新读取桥端账本，请核对状态')}
if(this.state?.phase!==s.phase){this.reviewMode=null;this.flowStep=null}let route=this.route==='slide-align'&&s.treatment?.active?'slide-align':loopRoute(s,this.state,this.route);if(this.route==='annotation'&&(s.phase!=='review'||s.stopped||s.adjustment?.active||this.state?.session!==s.session)){this.annotationDraft=null;route='work';if(this.overlay==='annotation-discard'){this.overlay=null;this.closeModal(false)}}if(['treatment','slide-align'].includes(this.route)&&!s.treatment?.active)route='work';if(this.pendingNavigation&&this.state?.adjustment?.active&&!s.adjustment?.active){route=this.pendingNavigation.id;this.reviewMode=this.pendingNavigation.mode||null;this.pendingNavigation=null}if(s.phase!=='review')this.markMode=false;this.state=s;if(route!==this.route){this.route=route;history.replaceState(null,'','#'+route)}if(this.route==='gallery'&&!s.maintenance){this.route='work';history.replaceState(null,'','#work')}this.online=true;this.network();this.renderPage();this.renderConfirmation();if(this.logOpen)this.renderLogs()}
network(){this.querySelector('#network').innerHTML=this.online?'':'<div class="offline" role="status">桥未连接 · 操作暂停 · 正在重连</div>';this.querySelector('mcv-slide-align')?.updateState(this.state,{online:this.online})}
async navigate(id,mode=null,{discardTreatment=false}={}){
if(this.querySelector?.('mcv-slide-align')?.hasPending){this.notify('位置未落账：请先处理待确认项');return}
if(this.annotationDraft&&this.route==='annotation'&&id!=='annotation'){this.pendingNavigation={id,mode};this.cancelAnnotation();return}
if(this.state?.adjustment?.active&&!['work','slide-align'].includes(id)){this.pendingNavigation={id,mode};this.route='work';history.replaceState(null,'','#work');this.renderPage();this.overlay='adjust-navigation';this.showOverlay('<section class="dialog" role="dialog" aria-modal="true"><h2>微调尚未完成</h2><p>离开前需核对并完成当前偏移；不会静默丢弃位移账本。</p><div class="row">'+button('继续微调','overlay.close')+button('核对偏移后离开','adjust.navigation',{},'primary')+'</div></section>');return}
if(!pages.has(id))id='home';if(id==='annotation'&&!this.annotationDraft)id='review';if(id==='treatment'&&!this.state?.treatment?.active)id='review';
if(id==='slide-align'&&!this.state?.treatment?.active){await this.openSlide(null);return}
if(id==='gallery'&&!this.state?.maintenance){this.notify('请先解锁维护菜单');return}
this.reviewMode=mode;history.replaceState(null,'','#'+id);this.route=id;this.renderPage()
}
treatmentHasPendingOffset(){const a=this.state?.treatment;if(!a?.active||!a.nozzle_mm||Math.hypot(a.delta_mm?.x||0,a.delta_mm?.y||0)<1e-9)return false;const target=this.state.targets.find(t=>t.id===a.target_id),shot=target?.history?.findLast(x=>x.source==='处理台点喷');return !shot?.nozzle_mm||Math.hypot(a.nozzle_mm.x-shot.nozzle_mm.x,a.nozzle_mm.y-shot.nozzle_mm.y)>1e-9}
renderPage(){
const slide=this.querySelector('mcv-slide-align');
if(this.route==='slide-align'&&!this.state)return;
if(slide&&this.route==='slide-align'&&this.state?.treatment?.active){slide.updateState(this.state,{online:this.online});this.renderPending();this.clock();return}
if(slide){slide.remove();this.querySelector('#content').inert=false}
if(this.route==='annotation'&&!this.annotationDraft){this.route='review';history.replaceState(null,'','#review')}
const existingEditor=this.querySelector('mcv-annotation');
if(this.route==='annotation'&&this.renderedRoute==='annotation'&&existingEditor){existingEditor.updateState(this.state);this.renderPending();this.clock();return}
const previousNumbers=snapshotNumbers(this.querySelector('#content'));
stopNumberAnimations(this.querySelector('#content'));
const previousEntries=new Set([...this.querySelectorAll('[data-d6-entry-key]')].map(node=>node.dataset.d6EntryKey));
const routeChanged=this.renderedRoute!==this.route;
// Keep the report's upload confirmation/receipt panel across unrelated SSE renders.
const upload=this.route==='report'&&!routeChanged&&this.querySelector('mcv-dataset-upload');
const retainedUpload=upload&&upload.runId===this.state?.report?.run_id?upload:null;
const page=pages.get(this.route)||pages.get('home'),home=page.id==='home',s=this.state||{};
this.querySelector('#header').innerHTML=home?'':'<header class="topbar"><button class="logo" data-logo title="长按 4 秒进入维护">MCV</button><span class="tag">MOCK</span>'+deviceStatus(s)+'<span class="connection muted">'+(this.online?'本机在线':'连接中')+'</span><time></time>'+button('日志','logs')+'<div class="emergency-group" role="group" aria-label="停止操作">'+button('停止','stop',{},'danger global-stop')+'</div></header>';
const adjustScroll=this.querySelector('.adjust-console')?.scrollTop;
const content=this.querySelector('#content');content.style.height=home?'100dvh':'';content.replaceChildren();mount(content,page.component,{state:s,gear:this.gear,gearMm:this.adjustGearMm,gearGroup:this.gearGroup,markMode:this.markMode,flowStep:this.flowStep,reviewMode:this.reviewMode,editor:this.annotationDraft,treatmentGearMm:this.treatmentGearMm,treatmentSource:this.treatmentSource,treatmentHistory:this.treatmentHistory,id:page.id,online:this.online,send:(...args)=>this.send(...args)});if(adjustScroll!==undefined&&this.querySelector('.adjust-console'))this.querySelector('.adjust-console').scrollTop=adjustScroll;
if(retainedUpload){retainedUpload.data={runId:s.report.run_id,csrfToken:s.csrf_token};content.querySelector('mcv-dataset-upload')?.replaceWith(retainedUpload)}
content.firstElementChild?.classList.toggle('d6-view-enter',routeChanged);
content.querySelectorAll('[data-d6-row-index]').forEach(node=>{node.style.setProperty('--d6-row-index',node.dataset.d6RowIndex);if(routeChanged||!previousEntries.has(node.dataset.d6EntryKey)){node.classList.add('d6-row-enter');node.querySelector('strong')?.classList.add('d6-row-tone')}});
if(!routeChanged){content.querySelectorAll('[data-d6-entry-key]').forEach(node=>{if(previousEntries.has(node.dataset.d6EntryKey)){node.classList.remove('d6-row-enter');node.querySelector('.d6-row-tone')?.classList.remove('d6-row-tone')}});content.querySelectorAll('.d6-report-enter').forEach(node=>node.classList.remove('d6-report-enter'))}
animateNumbers(content,previousNumbers);decorateHoldTargets(this);this.renderPending();
if(this.holdActive&&!this.holdTarget?.isConnected){this.holdTarget=this.querySelector('[data-logo]');startHoldVisual(this.holdTarget,Date.now()-this.holdVisualStarted)}
this.renderedRoute=this.route;this.clock()}
notify(message){const slide=this.querySelector('mcv-slide-align');if(slide&&!slide.pending&&message==='位置未落账：请先处理待确认项')message='位置未落账：预览待提交，请确认移动或撤销';slide?.showFeedback(message);clearTimeout(this.toastTimer);const host=this.querySelector('#toast');host.replaceChildren();mount(host,'mcv-toast',{message});this.toastTimer=setTimeout(()=>host.replaceChildren(),4000)}
actionKey(node){return node?node.dataset.action+'|'+(node.dataset.args||'{}'):null}
renderPending(){this.querySelectorAll('button[data-action]').forEach(node=>setPendingButton(node,this.pendingActions.has(this.actionKey(node))));this.clock()}
async send(intent,args={},source=null){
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
if(previous&&previous.id===down.id&&previous.type===event.pointerType&&now-previous.time<=DOUBLE_TAP_WINDOW_MS&&Math.hypot(event.clientX-previous.x,event.clientY-previous.y)<=DOUBLE_TAP_DISTANCE_PX){this.lastTap=null;await this.openSlide(down.id)}else await this.send('target.select',{id:down.id});
}
closeModal(restore=true){closeOverlay(this.querySelector('#modal'),()=>{if(restore)this.lastFocus?.focus()})}
async click(event){
if(this.suppressClickUntil>Date.now()&&event.target.closest('[data-logo]')){event.preventDefault();event.stopPropagation();return}
const actionNode=event.target.closest('[data-action]');
if(!actionNode||actionNode.disabled)return;
const action=actionNode.dataset.action,args=JSON.parse(actionNode.dataset.args||'{}');
if(action==='target.select'&&this.route==='work'&&event.detail!==0){event.preventDefault();return}
if(action==='slide.open'){await this.openSlide(Object.hasOwn(args,'id')?args.id:this.state?.adjustment?.target_id??this.state?.treatment?.target_id??null);return}
if(action==='slide.close'){if(this.querySelector('mcv-slide-align')?.hasPending||this.state?.busy){this.notify('位置未落账：请先确认或撤销');return}await this.navigate(this.slideSource||'work');return}
if(action==='treatment.select'){await this.send('target.enter',{id:args.id});return}
if(action==='nav'||action==='flow.nav'){this.flowStep=action==='flow.nav'?args.step:null;this.overlay=null;this.closeModal(false);this.navigate(args.id,args.mode||null);return}
if(action==='treatment.open'){if(await this.send('target.enter',{id:args.id},actionNode)){this.treatmentSource={id:args.source||this.route,mode:args.mode||this.reviewMode};this.treatmentHistory=null;this.navigate('treatment')}return}
if(action==='treatment.back'){this.navigate(this.treatmentSource.id,this.treatmentSource.mode);return}
if(action==='treatment.leave-confirm'){const next=this.pendingNavigation;this.pendingNavigation=null;this.overlay=null;this.closeModal(false);if(next)this.navigate(next.id,next.mode,{discardTreatment:true});return}
if(action==='treatment.gear'){this.treatmentGearMm=args.mm;this.renderPage();return}
if(action==='treatment.history'){this.treatmentHistory=args.sequence??null;this.renderPage();return}
if(action==='adjust.navigation'){this.overlay=null;this.closeModal(false);await this.send('adjust.exit',{},actionNode);return}
if(action==='gear'){this.gear=args.value;this.renderPage();return}
if(action==='adjust.gear'){this.adjustGearMm=args.mm;this.renderPage();return}
if(action==='adjust.gear-group'){this.gearGroup=args.group;this.adjustGearMm=args.group==='coarse'?5:.5;this.renderPage();return}
if(action==='panorama.mark-toggle'){this.openAnnotation();return}
if(action==='annotation.edit'){this.openAnnotation(args.id);return}
if(action==='annotation.discard'){this.annotationDraft=null;this.overlay=null;this.closeModal(false);const next=this.pendingNavigation||{id:'review'};this.pendingNavigation=null;this.navigate(next.id,next.mode);return}
if(action==='panorama.add'){
this.openAnnotation();return}
if(action==='demo'){this.notify('组件演示 · 未派发控制意图');return}
if(action==='gallery.segment'){actionNode.closest('mcv-segments').data={...actionNode.closest('mcv-segments').data,value:args.value};return}
if(action==='gallery.check'){const el=actionNode.closest('mcv-check');el.data={...el.data,approved:!el.data.approved};return}
if(action==='gallery.toggle'){const el=actionNode.closest('mcv-toggle');el.data={...el.data,enabled:!el.data.enabled};return}
if(action==='logs'){this.logOpen=!this.logOpen;this.renderLogs();return}
if(action==='overlay.close'){this.pendingNavigation=null;this.overlay=null;this.closeModal();return}
if(action==='pin.key'){const input=actionNode.closest('mcv-pin').querySelector('input');input.value=args.key==='清空'?'':args.key==='退格'?input.value.slice(0,-1):(input.value+args.key).slice(0,12);return}
if(action==='pin.submit'){const pin=this.querySelector('#modal input').value;if(await this.send('maintenance.unlock',{pin},actionNode))this.maintenance();return}
if(action==='scale'){document.documentElement.style.fontSize=(args.value*16)+'px';try{localStorage.setItem('mcv-scale',args.value)}catch{}this.notify('显示缩放已保存');return}
if(action==='gallery'){this.overlay=null;this.closeModal(false);this.navigate('gallery');return}
if(action==='maintenance.action'){
if(args.command==='reboot'&&!args.confirmed){this.showOverlay('<section class="dialog" role="dialog" aria-modal="true"><h2>重启这台电脑？</h2><p>会关闭当前桌面应用；请先保存其他工作。</p><div class="row">'+button('取消','overlay.close')+button('确认重启','maintenance.action',{command:'reboot',confirmed:true},'danger')+'</div></section>');return}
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
if(draftDirty(this.annotationDraft)){this.overlay='annotation-discard';this.showOverlay('<section class="dialog" role="dialog" aria-modal="true" aria-labelledby="annotation-discard-title"><h2 id="annotation-discard-title">放弃未保存的轮廓？</h2><p>本次绘制与改点尚未写入目标账本。</p><div class="row">'+button('继续编辑','overlay.close')+button('放弃更改','annotation.discard',{},'danger')+'</div></section>');return}
this.annotationDraft=null;const next=this.pendingNavigation||{id:'review'};this.pendingNavigation=null;this.navigate(next.id,next.mode);
}
async saveAnnotation(event){
const view=event.target.closest('mcv-annotation'),draft=this.annotationDraft;
if(!view||!draft||this.annotationSaving||this.route!=='annotation'||this.state?.phase!=='review')return;
const geometry=view.getGeometry();if(!geometry)return;
this.annotationSaving=true;view.setSaving(true);
try{if(await this.send('target.annotate',{...(draft.targetId?{id:draft.targetId}:{}),geometry})&&this.annotationDraft===draft&&this.route==='annotation'&&this.state?.phase==='review'){this.annotationDraft=null;this.navigate('review')}}
finally{this.annotationSaving=false;view.setSaving(false)}
}
holdStart(event){if(!event.target.closest('[data-logo]'))return;this.holdTarget=event.target.closest('[data-logo]');this.holdActive=true;this.holdVisualStarted=Date.now();startHoldVisual(this.holdTarget);this.holdPoint=[event.clientX,event.clientY];clearTimeout(this.holdTimer);this.holdTimer=setTimeout(()=>{this.suppressClickUntil=Date.now()+1000;this.openPin()},4000)}
openPin(){if(this.state?.confirmation){this.notify('请先处理当前确认请求');return}this.overlay='pin';this.showOverlay('<section class="dialog" role="dialog" aria-modal="true" aria-label="维护解锁"><h2>维护入口</h2><p>输入本机 PIN</p><div id="pin-mount"></div></section>');mount(this.querySelector('#pin-mount'),'mcv-pin',{});this.querySelector('#modal input').focus()}
showOverlay(html){const host=this.querySelector?.('#modal');if(!host)return;this.lastFocus=document.activeElement;host.innerHTML='<div class="overlay">'+html+'</div>';this.querySelector('#modal button')?.focus()}
maintenance(){this.overlay='maintenance';this.showOverlay('<section class="dialog stack" role="dialog" aria-modal="true" aria-label="维护菜单"><h2>维护菜单</h2><p>仅影响本机 Kiosk；不重发任何运动命令。</p>'+button('继续运行','maintenance.action',{command:'continue'},'primary')+button('重启界面','maintenance.action',{command:'restart_ui'})+button('退出到桌面','maintenance.action',{command:'exit'})+button('重启电脑','maintenance.action',{command:'reboot'},'danger')+'<h3>显示缩放</h3><div class="row">'+[.875,1,1.125].map(value=>button((value*100)+'%','scale',{value})).join('')+'</div>'+button('组件展示 · 内部','gallery')+'<h3>注册页面</h3><div class="row">'+[...pages.values()].filter(p=>p.navOrder===null&&!p.internal).map(p=>button(p.title,'nav',{id:p.id})).join('')+'</div></section>')}
renderConfirmation(){
const pending=this.state?.confirmation;
if(pending?.id===this.confirmId)return;
this.confirmId=pending?.id;
if(pending){this.overlay='confirm';this.lastFocus=document.activeElement;this.querySelector('#modal').innerHTML='<div class="overlay"><mcv-confirm></mcv-confirm></div>';this.querySelector('mcv-confirm').data=pending;this.querySelector('#modal button')?.focus()}
else if(this.overlay==='confirm'){this.overlay=null;this.closeModal()}
}
renderLogs(){const drawer=this.querySelector('#drawer');drawer.innerHTML=this.logOpen?'<aside class="drawer" aria-label="运行日志"><div class="row"><h2>运行日志</h2>'+button('关闭','logs')+'</div><div id="log-list"></div></aside>':'';if(this.logOpen)(this.state?.logs||[]).slice().reverse().forEach(log=>mount(drawer.querySelector('#log-list'),'mcv-log',{...log,details:true}))}
clock(){const time=this.querySelector('time');if(time)time.textContent=new Date().toLocaleTimeString('zh-CN',{hour12:false});this.querySelectorAll('[data-deadline]').forEach(node=>{const remaining=Math.max(0,Math.ceil(Number(node.dataset.deadline)-Date.now()/1000));node.textContent=remaining;if(!remaining)node.closest('mcv-confirm')?.querySelectorAll('button').forEach(b=>b.disabled=true)})}
key(event){
if(event.key==='Escape'&&this.overlay==='confirm'){this.send('confirm',{id:this.confirmId,answer:false});return}
if(event.key==='Escape'&&this.overlay){this.pendingNavigation=null;this.overlay=null;this.closeModal(false);return}
const slide=this.querySelector('mcv-slide-align');
if(slide&&event.key==='Escape'){if(slide.hasPending){this.notify('位置未落账：请先处理待确认项');return}this.querySelector('[data-action="slide.close"]:not(:disabled)')?.click();return}
if(slide&&!this.overlay&&event.key==='Tab'){const items=[...slide.querySelectorAll('button:not(:disabled):not([hidden]),[role="slider"]')].filter(n=>n.getBoundingClientRect().width);const first=items[0],last=items.at(-1);if(event.shiftKey&&event.target===first){event.preventDefault();last?.focus()}else if(!event.shiftKey&&event.target===last){event.preventDefault();first?.focus()}}
if(event.key==='Escape'&&this.route==='annotation'){this.cancelAnnotation();return}
if(event.key==='Enter'&&event.target.matches('.home')){this.navigate('work');return}
if(['Enter',' '].includes(event.key)&&event.target.matches('svg [data-action="target.select"]')){event.preventDefault();this.send('target.select',JSON.parse(event.target.dataset.args));return}
if(event.target.matches('[data-logo]')&&event.key==='Enter'&&!event.repeat){this.holdTarget=event.target;this.holdActive=true;this.holdVisualStarted=Date.now();startHoldVisual(this.holdTarget);this.holdTimer=setTimeout(()=>this.openPin(),4000);event.target.addEventListener('keyup',()=>{clearTimeout(this.holdTimer);this.holdActive=false;stopHoldVisual(this.holdTarget)},{once:true})}
if(event.key==='Tab'&&this.querySelector('#modal .overlay')){
const items=[...this.querySelectorAll('#modal button:not(:disabled),#modal input')];if(!items.length)return;
const first=items[0],last=items.at(-1);if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus()}else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus()}}
}
}
customElements.define('mcv-shell',Shell);


