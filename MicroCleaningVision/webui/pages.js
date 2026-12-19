import {guide,focusPlot,focusFirst,fixedHeight,stepOf} from './six-step.js';
import './live-view.js';
import {focusTools} from './work-guidance.js';
import {View,button,escape as e,fill,mount,setNavigation,portraitStatus,motorPower} from './components.js';
import {positionCard,renderAdjustment} from './adjust.js';
import {cameraFrameLabel,cameraViewHTML,scanSafetyHTML} from './camera-view.js';
import {sixHTML,reviewHTML,reportRoundsHTML,rollAttrs,scanFootprintHTML,scanPresetButtons,scanProgressHTML,scanReadiness,targetGeometryArea,usesWorkflowWorkspace,workflowActionsHTML} from './loop.js';
import {latestTarget,targetJudgment,workTargetMarkers} from './target-shapes.js';
import {DEFAULT_XY_STEPS_PER_MM,gearStepsForMm,xyGearsForScale} from './xy-scale.js';
import './annotation.js';
import './dataset-upload.js';
export const PHASES={idle:'待机',live:'待扫描',capturing:'抓图中',detecting:'检测中',scanning:'扫描中',review:'全图审核',planning:'规划中',cleaning:'清洗中',rechecking:'复检中',recheck_decision:'复检决策',done:'已完成',stopped:'已停止'};
export const GEARS=xyGearsForScale(DEFAULT_XY_STEPS_PER_MM);
export const pages=new Map();
export function registerPage(id,title,component,icon,internal=false,navOrder=null){pages.set(id,{id,title,component,icon,internal,navOrder});setNavigation([...pages.values()].filter(p=>p.navOrder!==null&&!p.internal).sort((a,b)=>a.navOrder-b.navOrder))}
class Home extends View{
render(){this.innerHTML='<section class="home"><img class="hero-image" src="/assets/home.webp" alt="微觅智造整机理想架构示意，非实物照片"><div class="hero-copy"><h1><button type="button" class="cover-brand" data-logo title="长按 4 秒进入维护" aria-label="微觅智造，长按 4 秒进入维护">微觅智造</button></h1><p>微纳 3D 打印聚焦显影技术开拓者</p><div class="home-paths">'+button('正式显影','flow.nav',{id:'work',step:1},'primary home-start')+button('数据采集','nav',{id:'capture'},'home-capture')+'</div><div class="home-status" role="status"><span data-home-state>正在连接设备桥</span><span>未接泵</span></div></div><div class="caption">理想架构示意 · 非实物照片</div></section>'}
}

function workLightHTML(state, online) {
  const light = state.light;
  const disabled = !online || state.busy || state.stopped || !!state.confirmation;
  if (!light?.available) {
    return '<section class="card work-light" aria-label="照明"><h3>照明</h3>' +
      button('检查灯光连接','light.probe',{},'',disabled) + '</section>';
  }
  const active = light.enabled === true, percent = active ? light.percent : 0;
  return '<section class="card work-light" aria-label="照明"><label class="work-brightness">照明' +
    '<input data-work-light type="range" min="0" max="100" step="1" value="'+e(percent)+'" '+
    (disabled?'disabled':'')+' aria-label="照明亮度"><output>'+e(percent)+'%</output></label></section>';
}

function focusControls(s,online){
  const f=s.scan_focus;
  const busy=!online||s.busy||s.stopped||!!s.confirmation;
  const reason=focusReason(s,online);
  return '<div class="row" aria-label="扫描起点对焦">'+
    button(f?'重新对焦':'自动对焦','scan.focus',{},'primary',!!reason,reason)+
    button('跳过并留痕','scan.skipFocus',{},'',busy||!s.position?.known||s.phase!=='live')+'</div>';
}
export function focusReason(s,online){
  if(!online)return '等待桥连接';
  if(s.stopped)return '已停止，请复位后重新归零';
  if(s.confirmation)return s.confirmation.scope==='autofocus'?'请确认本次自动对焦':'请核对本次移动';
  if(s.busy)return '正在处理，请等待';
  const power=motorPower(s,online);
  if(power.blocked)return power.label;
  if(!s.camera)return '请打开相机';
  if(s.mode==='real'&&(s.evidence!=='camera'||s.capture_frame_stale))return '相机无信号，请重新连接';
  if(!s.position?.known)return '核对起点，先人工归零';
  if(s.armed&&s.arm_scope!=='workflow')return '请先解除手动武装，再点持续武装';
  const req=s.focus_requirements||{};
  if(req.preflight_reason)return req.preflight_reason;
  if(req.down_ready===false||s.mode==='real'&&req.down_ready!==true&&!req.lower_limit_fitted)
    return req.down_reason||'请检查 Z 下行保护，未放行时可跳过对焦';
  return !req.armed_session?'请持续武装后再对焦':'';
}
function scanRoute(s){
  const {done=0,total,rows,columns}=s.scan||{};
  const grid=Number.isSafeInteger(rows)&&Number.isSafeInteger(columns)&&rows>0&&columns>0&&rows*columns===total&&total<=512;
  const current=Math.min(done,total-1);
  const cells=grid?Array.from({length:total},(_,i)=>{
    const row=Math.floor(i/columns),col=i%columns;
    const order=row*columns+(row%2?columns-1-col:col);
    return '<i class="'+(order<done?'visited':order===current?'current':'')+'"></i>';
  }).join(''):'';
  return '<section class="scan-route" aria-label="扫描路径"><h3>'+(done>=total?'正在拼接全图':'蛇形采集')+'</h3>'+
    (grid?'<div class="scan-grid" aria-hidden="true" style="--nx:'+columns+';--ny:'+rows+'">'+cells+'</div>':'')+
    '<p class="muted">'+(done>=total?'完成后查看全景图':grid?'白格为当前采集点，灰格已走过。':'正在采集扫描画面。')+'</p></section>';
}
function focusAudit(s,online){
  const f=s.scan_focus,reason=focusReason(s,online);
  if(!s.stopped&&s.busy&&f?.status==='focusing'&&!s.confirmation){
    return '<section class="focus-run" aria-label="自动对焦进度">'+focusPlot(f)+'</section>';
  }
  const stale=['skipped','focused'].includes(f?.status)&&!fixedHeight(s);
  const message=stale?'起点已变，请重新对焦或确认跳过。':f?.message;
  const problem=s.scan?.failure_message||s.error;
  const z=s.position?.known&&Number.isInteger(s.position.z_steps)?s.position.z_steps+' 步':'未知';
  return '<h3>扫描起点　Z '+e(z)+'</h3>'+
    (message?'<p role="status">'+e(message)+'</p>':'')+
    (problem&&problem!==message?'<p role="alert">'+e(problem)+'</p>':'')+
    (reason&&reason!==message&&reason!==problem?'<p role="status">'+e(reason)+'</p>':'')+
    (!reason&&!message?'<p>确认一次，自动完成对焦。</p>':'')+
    focusTools(s,online)+
    (f?.samples?.length&&!stale?'<details class="focus-result"><summary>查看清晰度曲线</summary>'+focusPlot(f)+'</details>':'');
}

function workControlsHTML(s, phase, active, online, explicitMock) {
  const partial = s.mode==='real' && phase==='stopped' && Boolean(s.panorama) && !s.report;
  const finish = button(s.report?'再来一轮':partial?'查看已保存的全图':phase==='recheck_decision'?'继续复检决策':'进入全图审核',
    s.report?'reset':'nav',s.report?{}:{id:'review'},'primary',
    active||(!s.report&&!partial&&!['review','recheck_decision'].includes(phase)));
  const stop = button('停止','stop',{},'danger') + (s.stopped?button('复位重开','reset',{},'',active):'');
  // After a stop, remove inert controls instead of crowding the reset exit
  // into a second, clipped row on the landscape console.
  if(s.stopped&&!partial&&(s.mode==='real'||explicitMock)){
    return '<div class="card controls work-scanning-controls"><div class="row">'+stop+'</div></div>';
  }
  const camera = button('打开摄像头','camera.open',{},(s.mode==='real'||explicitMock)&&!s.camera?'primary':'',active||s.camera||s.stopped||(s.mode==='real'&&!online));
  const sessionArmed=s.armed&&s.arm_mode==='session';
  const manualGrant=focusFirst(s)&&s.armed&&s.arm_scope!=='workflow';
  const readyCamera=s.camera&&(s.mode==='mock'||(s.evidence==='camera'&&!s.capture_frame_stale));
  const zeroStyle=readyCamera&&!s.position?.known?'primary':'';
  const armStyle=readyCamera&&s.position?.known&&!sessionArmed?'primary':'';
  // A retained frame can still occupy the stage if the camera was closed.
  const fallbackOpen=!s.camera&&s.frame?camera:'';
  const first=focusFirst(s)&&stepOf(s)===1;
  if (s.mode !== 'real') {
    const explicit=explicitMock;
    const workflowChoice=button('MOCK 全流程','workflow.mock-entry',{},'primary',active||!online||s.stopped);
    const scanControls=explicit&&phase!=='scanning'?
      '<div class="row">'+fallbackOpen+button('人工归零','zero',{},zeroStyle,active||!online||s.stopped)+
      (manualGrant?button('解除武装','disarm',{},'',active||!online):
        button('持续武装','arm',{mode:'session'},armStyle,active||!online||s.stopped||sessionArmed||!s.position?.known))+'</div>'+
      (first?focusControls(s,online):'<div class="row" aria-label="MOCK 扫描范围">'+scanPresetButtons(s,'detect',{online})+'</div>'):scanProgressHTML(s.scan);
    return '<div class="card controls'+(explicit?' work-scanning-controls':'')+'">'+
      (explicit?'':'<div class="row">'+camera+button('扫描合成全图','detect',{},'',active||phase!=='live')+'</div>')+
      scanControls+'<div class="row">'+(explicit?'':finish)+stop+(explicit?'':workflowChoice)+'</div></div>';
  }

  const scanning = phase === 'scanning';
  const zero = button('人工归零','zero',{},zeroStyle,active||!online||motorPower(s,online).blocked);
  const arm = button(sessionArmed||manualGrant?'解除武装':'持续武装',sessionArmed||manualGrant?'disarm':'arm',
    sessionArmed||manualGrant?{}:{mode:'session'},armStyle,active||!online||
      (!sessionArmed&&!manualGrant&&(s.stopped||!s.position?.known||motorPower(s,online).blocked)));
  const presets = '<div class="row" aria-label="扫描范围">'+scanPresetButtons(s,'detect',{online})+'</div>';
  const mark = phase === 'review' ? button('添加人工形状','panorama.mark-toggle',{},'',active||s.stopped) : '';
  return '<div class="card controls work-scanning-controls">' +
    (scanning ? '' : '<div class="row">'+(s.camera&&phase==='live'&&!readyCamera
      ?button('重新连接相机','camera.restart',{},'primary',active||!online||s.stopped):fallbackOpen)+zero+arm+'</div>') +
    (phase === 'review' || scanning ? '' : first?focusControls(s,online):presets) +
    (scanning ? scanProgressHTML(s.scan) : '') +
    '<div class="row">'+mark+(partial||phase==='review'?finish:'')+stop+'</div></div>';
}

function workflowMarkup(s,online){
  if(s.adjustment?.active||!usesWorkflowWorkspace(s)||!Array.isArray(s.workflow?.visits)||
      !(s.panorama||s.workflow.history_only))return null;
  const light=s.mode==='real'&&s.phase==='review'&&s.workflow.stage==='ready';
  return sixHTML(s,online,light?workLightHTML(s,online):'');
}

class Work extends View{
disconnectedCallback(){this.stopReportLayout?.()}
// SSE and the response to an action can carry the same view. Replacing it
// between pointerdown and pointerup discards a real click on the old button.
retainWorkflow(s,online){
  const prior=this.data.state;
  // Do not tear the slider out from under a finger on every camera frame or
  // light acknowledgement. Any permission, mode or machine state change still
  // takes the ordinary rendering path immediately, even mid-gesture.
  if(online&&this.data.online&&s?.light?.available&&!s.busy&&!s.stopped&&!s.confirmation&&
     this.querySelector('[data-work-light][data-dragging]')){
    const stable = ({frame,focus,revision,logs,arm_idle_remaining_s,light,...rest}) =>
      JSON.stringify([rest,light?.available]);
    if(stable(prior)===stable(s)){
      const image=this.querySelector('.stage [data-camera-source="camera"]');
      if(image&&s.frame&&s.frame!==prior.frame)image.src=s.frame;
      this._data={...this.data,state:s};
      return true;
    }
  }
  if(!this.workflowMarkup||!s||this.data.online!==online||s.confirmation||prior.confirmation||
      ['session','mode','phase','csrf_token','busy','stopped','maintenance'].some(k=>prior[k]!==s[k])||
      prior.position?.reference_epoch!==s.position?.reference_epoch||
      this.workflowMarkup!==workflowMarkup(s,online))return false;
  // Only the marking list has no arm-dependent actions. If the session
  // expires while it is being pressed, keep exactly identical controls and
  // apply the new permission state now. Never defer, replay or synthesize a tap.
  if((prior.armed!==s.armed||prior.arm_mode!==s.arm_mode)&&
     !this.querySelector('.six[data-marking] .mark-row'))return false;
  this._data={...this.data,state:s};
  return true;
}
placeReportMap(){
  const overview=this.querySelector('.six[data-step="6"] .six-overview');
  const map=overview?.querySelector('figure');
  if(!map)return;
  const rail=this.querySelector('.panorama-rail');
  const history=overview.parentElement;
  const wide=window.matchMedia('(orientation:landscape) and (min-width:1101px) and (min-height:700px)');
  const compact=window.matchMedia('(orientation:landscape) and (min-width:750px) and (max-height:600px)');
  const place=()=>{
    // A single map node is moved with its caption, never cloned or rescaled
    // separately from its annotation plane. Keep the event column independent.
    if(compact.matches)rail.append(overview);
    else if(overview.parentElement!==history)history.prepend(overview);
    const target=wide.matches?rail:overview;
    if(map.parentElement!==target)target.append(map);
  };
  place();
  for(const media of [wide,compact])media.addEventListener('change',place);
  this.stopReportLayout=()=>{
    for(const media of [wide,compact])media.removeEventListener('change',place);
  };
}
render(){
this.stopReportLayout?.();
this.stopReportLayout=null;
this.workflowMarkup=null;
const s=this.data.state||{}, ts=s.targets||[], active=!!s.busy, phase=s.phase||'idle', p=s.position||{};
const real=s.mode==='real',online=this.data.online!==false;
const explicitMock=s.mode==='mock'&&(this.data.mockWorkflowEntry||phase==='scanning'&&Boolean(s.workflow));
if(s.adjustment?.active){
  renderAdjustment(this,this.data);
  if(real)this.querySelector('.adjust-console')?.insertAdjacentHTML('beforeend',workLightHTML(s,online));
  return;
}
if(usesWorkflowWorkspace(s)){
  const showLight=real&&phase==='review'&&(!s.workflow||s.workflow.stage==='ready');
  this.workflowMarkup=workflowMarkup(s,online);
  if(this.workflowMarkup){
    this.innerHTML=this.workflowMarkup;
    if(this.isConnected)this.placeReportMap();
    return;
  }
  this.innerHTML=s.panorama
    ? reviewHTML(s,{...this.data,reviewMode:'review',workspace:true,deviceControls:showLight?workLightHTML(s,online):''})
    : '<section class="page workflow-partial"><div class="page-head"><h1>运行工作台</h1></div><div class="card"><h2>扫描未完成</h2>'+
      scanProgressHTML(s.scan)+'<p>本轮保留已采集的扫描记录。</p>'+button('新一轮','reset',{},'',!online||s.busy)+'</div>'+
      workflowActionsHTML(s,{online})+'</section>';
  return;
}
const modeStatus=real?'<p class="tag">REAL · 采像与运动</p>':portraitStatus(s);
const scanFailed=(real||explicitMock)&&s.scan?.status==='failed'&&['idle','live'].includes(phase);
const phaseLabel=scanFailed?'扫描失败':(real||explicitMock)&&focusFirst(s)&&stepOf(s)===1&&phase==='live'?'扫描起点':PHASES[phase]||phase;
this.innerHTML='<section class="d8-work-shell"><section class="work'+(real?' work-real':explicitMock?' work-mock-scan':'')+'"><aside class="rail"><div class="card brand-card"><h1>清洗工作台</h1>'+modeStatus+
  '</div>'+positionCard(s,{entry:!(real||explicitMock)})+(real?workLightHTML(s,online):'')+
  '<div class="metrics" id="metrics"></div><div class="card"><div id="status"></div><div class="meta-grid"><div><small>泵 / 阀</small><span>'+
  (real?'无信号 · 未接泵':s.pump?'模拟运行':'未运行')+'</span></div></div></div><div class="card"><h3>闭环进度</h3><div id="steps"></div></div><div class="card" id="hints"><h3>操作提示</h3></div></aside><div class="stage">'+
  (real||explicitMock?'':scanSafetyHTML(s))+cameraViewHTML(s,{workflow:true,online})+
  '<div id="markers"></div><div id="target-detail"></div><div class="stage-caption">'+e(!online&&phase==='scanning'?'连接中断 · 扫描进度待核实':[online?cameraFrameLabel(s):'连接中断',phaseLabel].filter(Boolean).join(' · '))+
  '</div></div><div class="deck"><div class="card audit"><h3>'+(s.report?'本轮结果':'目标审核')+'</h3><div id="targets"></div></div>'+
  workControlsHTML(s,phase,active,online,explicitMock)+'</div></section></section>';
fill(this,'#status','mcv-big-status',{label:phaseLabel,state:scanFailed||phase==='stopped'?'near':phase==='done'?'ok':active?'mid':''});
fill(this,'#steps','mcv-steps',{step:s.step??-1});
const metrics=this.querySelector('#metrics');
[{label:'对焦方差',value:online?s.focus??'—':'—',status:online?cameraFrameLabel(s)||'等待画面':'连接中断',limit:'未设实物合格阈值',tone:'b'},
{label:'污染目标',value:ts.length||'—',unit:'处',status:phase==='review'?'等待审核':real?'待人工补标':'Mock 场景',limit:'数量不代表清洁程度',tone:'a'}].forEach(d=>mount(metrics,'mcv-metric',d));
[{text:p.known?'位置来自脉冲账本，勿作物理反馈。':'位置未知：点动前先人工对位并归零。',level:'warning'},
{text:real?'扫描整次确认。喷洗与复检属于 MOCK 模拟。':'扫描与复检使用模拟流程。'}].forEach(d=>fill(this,'#hints','mcv-hint',d));
if(s.report)this.querySelector('#targets').innerHTML='<p>'+e(s.report.conclusion)+'</p><p class="muted">检测 '+s.report.before+' 处 · 处理 '+s.report.processed+' 处 · 剩余 '+s.report.residual+' 处</p><small>合成结果 · 本机 JSON 已归档</small>';
else if(!ts.length)this.querySelector('#targets').innerHTML=real&&!s.panorama
  ? '<p class="muted" data-scan-empty>实机尚未扫描</p>'
  : '<p class="muted">'+(real&&phase==='review'?'暂无识别结果，请添加人工形状。':'尚无检测结果')+'</p>';
else ts.forEach(t=>fill(this,'#targets','mcv-check',{...t,disabled:phase!=='review'||active}));
this.querySelector('#markers').innerHTML=workTargetMarkers(s);
const target=ts.find(t=>t.id===s.selected);
if(real||explicitMock){
  const focusing=focusFirst(s)&&stepOf(s)===1;
  this.querySelector('.brand-card').outerHTML=guide(focusing?3:1,s);
  this.querySelector('#metrics').remove();
  this.querySelector('#steps').parentElement.remove();
  this.querySelector('#hints').remove();
  this.querySelector('#status').parentElement.remove();
  if(s.phase==='live'&&s.panorama&&s.workflow){
    this.querySelector('.rail').insertAdjacentHTML('afterbegin',
      '<div class="card"><p>扫描已中断，保留已采画面。</p>'+
      button('新一轮','reset',{},'',!online||active)+'</div>');
  }
  const problem=s.scan?.failure_message||s.error;
  const reason=scanReadiness(s,'detect',online);
  const audit=this.querySelector('.audit');
  const height=focusFirst(s)&&fixedHeight(s)?'<p data-fixed-height>'+
    (s.scan_focus.status==='skipped'?'已跳过对焦':'对焦完成')+' · 固定 Z '+e(s.scan_focus.z_steps)+' 步</p>'+
    (s.scan_focus.status==='focused'&&s.scan_focus.samples?.length?
      '<details class="focus-result" open><summary>最佳焦点 '+e(s.scan_focus.Z_focus)+' µm · 曲线</summary>'+
      focusPlot(s.scan_focus)+'</details>':'')+
    (phase==='live'?button('重新对焦','scan.focus',{},'',!!focusReason(s,online)):''):'';
  audit.innerHTML=focusing?focusAudit(s,online):'<h3>扫描准备</h3>'+height+
    (problem||reason||!s.scan_previews?'<p '+(problem?'role="alert"':'role="status"')+'>'+
      e(problem||reason||'请选择扫描范围')+'</p>':'')+(problem&&reason?'<p>'+e(reason)+'</p>':'')+
    (s.error&&problem!==s.error?'<p role="alert">'+e(s.error)+'</p>':'')+scanFootprintHTML(s);
  const rail=this.querySelector('.rail');
  const running=audit.querySelector('.focus-run');
  if(phase==='scanning')audit.innerHTML=scanRoute(s);
  if(running||phase==='scanning'){
    // A prior scroll position must never bury the live chart during a run.
    rail.classList.add('run-monitor');
    rail.prepend(audit);
  }else if(focusing){
    rail.insertBefore(audit,rail.querySelector('.position-card'));
    // A separate viewer can only display the live camera, never a panorama.
    if(real&&s.phase==='live'&&s.evidence==='camera'&&s.camera&&!s.capture_frame_stale&&!s.panorama&&!s.workflow)
      this.querySelector('.stage').insertAdjacentHTML('beforeend',
        button('全屏','focus.full',{},'focus-full',!online||s.busy||s.stopped||!!s.confirmation));
  }else{
    // Keep the travel warning and measured curve visible together. Secondary
    // checks can be opened without displacing the camera or stopping controls.
    rail.classList.add('scan-plan');
    const travel=audit.querySelector('.scan-footprint details');
    const tools=travel||document.createElement('details');
    tools.classList.add('scan-tools');
    if(!travel)tools.innerHTML='<summary></summary>';
    tools.querySelector('summary').textContent=(travel?'行程与脉冲 · ':'')+'起点与指引'+(real?' · 照明':'');
    tools.append(...rail.querySelectorAll('.position-card,.six-guide,.work-light'));
    rail.append(audit);
    if(!travel)rail.append(tools);
    const refocus=audit.querySelector('[data-action="scan.focus"]');
    if(refocus)this.querySelector('.work-scanning-controls .row').append(refocus);
    if(height)audit.querySelector('h3').remove();
  }
}else if(s.mode==='mock'&&['idle','live'].includes(phase)){
  const entry=this.querySelector('.brand-card');
  entry.classList.add('six-entry');
  entry.innerHTML='<h1>六步演练</h1><p>先对焦、扫描，再标点和微调，完成后查看报告。</p>';
  const begin=this.querySelector('[data-action="workflow.mock-entry"]');
  begin.setAttribute('aria-label','MOCK 全流程');
  begin.textContent='开始六步演练 →';
  entry.append(begin);
  const rail=entry.parentElement,more=document.createElement('details');
  more.className='example-details';
  more.innerHTML='<summary>脚本状态与记录</summary>';
  more.append(...[...rail.children].filter(el=>el!==entry&&!el.matches('.position-card')));
  rail.append(more);
  this.querySelector('.audit').innerHTML='<h3>五步脚本示例</h3><p>标点请选择六步演练。</p><p class="muted">标定请长按 MCV 4 秒。</p>';
}
if(target&&phase==='review'&&!real)fill(this,'#target-detail','mcv-glass',target);
}
}
class Jog extends View{
  async connectedCallback(){
    // A long-lived view owns the input queue while the shell owns bridge state.
    const loading=this.loading=import('./manual-control.js');
    const {ManualControlPage}=await loading;
    if(!this.isConnected||this.loading!==loading)return;
    const shell=this.closest('mcv-shell');
    this.view=new ManualControlPage(this,{reload:()=>shell.load(),notify:message=>shell.notify(message)});
    this.render();
  }

  disconnectedCallback(){
    this.loading=null;
    this.view?.dispose();
    this.view=null;
  }

  render(){
    this.view?.updateState(this.data.state,this.data.online);
  }

  setOffline(){
    this.view?.updateState(this.data.state,false);
  }

  cancelMotion(options){
    this.view?.cancelPending(options);
  }
}
class PanoramaReview extends View{
render(){this.innerHTML=reviewHTML(this.data.state||{},this.data)}
}
export function reportActionsHTML(s){
 const below=(s.targets||[]).filter(t=>t.included&&latestTarget(t,s)?.passed!==true);
 if(!below.length)return '';
 return '<section class="card stack d8-report-actions" data-below-count="'+below.length+'"><h2>还有 '+below.length+' 个未达标</h2><div class="row">'+button('逐个处理未达标','treatment.open',{id:below[0].id,source:'report'},'primary',s.busy||s.stopped)+button('再洗一轮','recheck.rewash',{},'',s.busy||s.stopped)+'</div></section>';
}

function reportTargetsHTML(s){
 const targets=s.targets||[];if(!targets.length)return '';
 return '<section class="card stack d8-report-target-section"><h2>目标清单 · 最新状态</h2><p class="muted">目标状态会更新，已生成轮次保留原值。</p><table class="report-targets"><thead><tr><th scope="col">编号</th><th scope="col">坐标（x / y）</th><th scope="col">审核 / 处理</th><th scope="col">最新残留 / 清洗率</th><th scope="col">最新来源</th><th scope="col">行动</th></tr></thead><tbody>'+targets.map(t=>{
  const latest=latestTarget(t,s),judgment=targetJudgment(t,s),area=targetGeometryArea(t,s.panorama);
  return '<tr data-target-id="'+e(t.id)+'" data-area-after="'+e(latest?.area_after??'')+'" data-rate="'+e(latest?.rate??'')+'" data-rate-display="'+e(latest?.rate_display??'')+'" data-latest-source="'+e(latest?.source||'脚本轮次')+'"><th scope="row">'+e(t.id)+(area!==null?'<br><small data-report-area="'+e(area)+'">'+area.toFixed(3)+' mm²</small>':'')+'</th><td>'+Number(t.x).toFixed(1)+'% / '+Number(t.y).toFixed(1)+'%</td><td>'+(t.included?'已纳入':'已排除')+'<br><span class="report-processed">'+(t.cleaned?'<span aria-hidden="true">✓</span> 已处理':'未处理')+'</span></td><td>'+(latest?Number(latest.area_after).toFixed(3)+(area!==null?' mm²':'（Mock 脚本面积）'):'—')+'<br><strong class="'+(judgment?(judgment.passed?'cleared':'residual'):'')+'">'+(judgment?e(judgment.rate_display)+'% · '+(judgment.passed?'✓ 达标':'! 未达标'):'未判定')+'</strong></td><td>'+e(latest?.source||'脚本轮次')+'</td><td>'+button('详情 / 处理这个 →','treatment.open',{id:t.id,source:'report'},'d8-target-entry',s.busy||s.stopped)+'</td></tr>';
 }).join('')+'</tbody></table></section>';
}

class Report extends View{
render(){
const s=this.data.state||{},r=s.report,targets=s.targets||[],logs=(s.logs||[]).slice(-8).reverse();
const heading='<div class="page-head brand-card"><h1>结果报告</h1>'+portraitStatus(s)+'</div>';
const adjustExit=s.adjustment?.active?'<section class="card row report-adjust-banner" role="status"><span>正在人工微调，可在此直接退出微调后再继续操作。</span>'+button('退出微调','adjust.exit',{},'primary',!!s.busy)+'</section>':'';
if(!r){this.innerHTML='<section class="page report-page">'+heading+adjustExit+'<div class="empty report-empty"><span class="tag">MOCK</span><h2>本轮还没有结果</h2><p class="muted">完成复检后生成报告。</p>'+button('前往工作页','nav',{id:'work'},'primary')+'</div></section>';return}
const warning=r.residual>0,completed=new Date(r.time*1000),validTime=Number.isFinite(completed.getTime());
this.innerHTML='<section class="page report-page">'+heading+adjustExit+
'<section class="card stack report-conclusion '+(warning?'report-warning':'')+'" aria-labelledby="report-conclusion-title" data-mode="'+e(r.mode)+'" data-evidence="'+e(r.evidence)+'" data-physical-effect-verified="'+e(r.physical_effect_verified)+'"><span class="tag">MOCK · 本轮结果</span><h2 id="report-conclusion-title">'+e(r.conclusion)+'</h2><p class="report-evidence">Mock 合成场景 · 非物理去除率 · 物理效果未验证</p><p class="muted">完成时间：<time data-epoch="'+e(r.time)+'" datetime="'+(validTime?completed.toISOString():'')+'">'+(validTime?e(completed.toLocaleString('zh-CN',{hour12:false})):'时间不可用')+'</time> · 协议版本：<span class="report-protocol">'+e(r.protocol)+'</span></p></section>'+
'<div class="report-metrics" id="report-metrics" role="group" aria-label="本轮计数"></div>'+
reportActionsHTML(s)+
(s.frame?'<figure class="card report-frame"><h2>复检画面</h2><img src="'+e(s.frame)+'" alt="Mock 合成复检画面"></figure>':'')+
reportTargetsHTML(s)+
'<section class="card stack report-log-section"><h2 class="d6-report-enter">本轮日志 <small>· 最近 '+logs.length+' 条</small></h2><div id="report-logs" class="d6-report-enter">'+(logs.length?'':'<p class="muted">本轮暂无日志</p>')+'</div></section>'+reportRoundsHTML(r)+'<div id="dataset-upload"></div></section>';
[{label:'识别目标',value:r.before,tone:'a',status:'未被人工排除的目标'},
{label:'已处理',value:r.processed,tone:'c',status:'Mock 处理标记'},
{label:'复检残留',value:r.residual,tone:'b',state:warning?'mid':'',status:warning?'请核对纳入目标的未达标状态':'纳入目标全部达标'}]
.forEach(d=>fill(this,'#report-metrics','mcv-metric',{...d,unit:'处',limit:'非物理去除率'}));
logs.forEach(log=>fill(this,'#report-logs','mcv-log',{...log,details:false}));
fill(this,'#dataset-upload','mcv-dataset-upload',{runId:r.run_id,csrfToken:s.csrf_token});
}
}
class Empty extends View{render(){const page=pages.get(this.data.id);this.innerHTML='<section class="page"><div class="page-head brand-card"><h1>'+e(page?.title)+'</h1>'+portraitStatus(this.data.state)+'</div><div class="empty"><h2>监控暂未开放</h2>'+button('返回工作页','nav',{id:'work'},'primary')+'</div></section>'}}
class Gallery extends View{
render(){
this.innerHTML='<section class="page"><div class="page-head brand-card"><h1>组件展示</h1>'+portraitStatus(this.data.state)+'</div><p class="muted">内部演示 · 不派发运动意图</p><div class="gallery"></div></section>';
const grid=this.querySelector('.gallery');
const section=(title)=>{const el=document.createElement('section');el.className='card stack';el.innerHTML='<h2>'+title+'</h2>';grid.append(el);return el};
let p=section('01 · StatusDot');['ok','mid','near',''].forEach((state,i)=>{const row=document.createElement('div');row.className='row';mount(row,'mcv-dot',{state,label:['正常距离','接近限值','临界','无数据'][i]});row.append(document.createTextNode(['远离限值','接近限值','临界','无数据'][i]));p.append(row)});
p=section('02 · MetricCard');['a','b','c','d'].forEach((tone,i)=>mount(p,'mcv-metric',{label:'演示读数',value:[28,78,96,'—'][i],unit:'%',tone,state:['ok','mid','near',''][i],status:['远离限值','接近','临界','无数据'][i],limit:'示例限值 ≤ 100%'}));
p=section('03 · BigStatus');['待机','检测中','待审核','清洗中','复检中','已完成','已停止'].forEach(label=>mount(p,'mcv-big-status',{label}));
p=section('04 · TileButton');['默认','按下','选中','禁用','危险'].forEach((title,i)=>mount(p,'mcv-tile',{title,subtitle:'主标与副标',variant:['','pressed','selected','','danger'][i],disabled:i===3,reason:'示例：位置未知'}));
p=section('05 · Button');p.insertAdjacentHTML('beforeend',button('主行动','demo',{},'primary')+button('次行动','demo')+button('停止','demo',{},'danger')+button('禁用','demo',{},'',true));
p=section('06 · SegmentPicker');mount(p,'mcv-segments',{value:2,action:'gallery.segment',options:[1,2,3,4].map(value=>({value,label:value+' 档'}))});
p=section('07 · 滑动微调');p.insertAdjacentHTML('beforeend','<p>拖动预览，武装一次并人工确认后落账。</p>');
p=section('08 · SafetyPill');mount(p,'mcv-safety',{});
p=section('09 · GlassCard');mount(p,'mcv-glass',{id:'T1',name:'演示目标',area:324,x:30,y:36,approved:true,demo:true});
p=section('10 · ConfirmDialog');mount(p,'mcv-confirm',{id:'demo',kind:'motion',lines:['演示：X 轴 +'+gearStepsForMm(1)+' 步，不派发实际意图。'],expires_at:Date.now()/1000+20,demo:true});
p=section('11 · StepProgress');mount(p,'mcv-steps',{step:3});mount(p,'mcv-steps',{step:3,horizontal:true});
p=section('12 · HintRow');['info','warning','danger'].forEach(level=>mount(p,'mcv-hint',{level,text:{info:'信息：Mock 数据',warning:'警告：位置未知',danger:'危险：G0 未验收'}[level]}));
p=section('13 · CheckRow');[true,false].forEach(approved=>mount(p,'mcv-check',{id:'T1',name:'演示目标',approved,demo:true}));
p=section('14 · ToggleRow');[true,false].forEach(enabled=>mount(p,'mcv-toggle',{label:'演示照明',enabled,action:'gallery.toggle'}));mount(p,'mcv-toggle',{label:'禁用开关',disabled:true,reason:'维护锁定'});
p=section('15 · PinPad');mount(p,'mcv-pin',{demo:true});mount(p,'mcv-pin',{demo:true,numeric:true});
p=section('16 · Toast / LogRow');p.insertAdjacentHTML('beforeend',button('显示 Toast','demo'));mount(p,'mcv-log',{id:'001',message:'Mock 操作已记录',time:Date.now()/1000-120});
}
}
customElements.define('mcv-home',Home);customElements.define('mcv-work',Work);customElements.define('mcv-jog',Jog);customElements.define('mcv-panorama-review',PanoramaReview);customElements.define('mcv-report',Report);customElements.define('mcv-empty',Empty);customElements.define('mcv-gallery',Gallery);
registerPage('home','展示首页','mcv-home','home',false,3);
registerPage('work','工作页','mcv-work','layout-dashboard',false,0);
registerPage('detect','实时画面','mcv-live-view','camera');
registerPage('capture','数据采集','mcv-live-view',null,true);
registerPage('review','全图审核','mcv-panorama-review','file-report',false,1);
registerPage('monitor','清洗监控','mcv-empty','layout-dashboard');
registerPage('report','结果报告','mcv-report','file-report',false,2);
registerPage('jog','手动控制','mcv-jog','arrows-move');
registerPage('gallery','组件展示','mcv-gallery','layout-dashboard',true);
registerPage('annotation','补标形状编辑','mcv-annotation','file-report',true);
