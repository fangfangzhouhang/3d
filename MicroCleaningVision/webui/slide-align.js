import {button,escape as e,motorPower} from './components.js';
import {targetCropSVG} from './treatment.js';
import {geometryFromTarget,geometryBounds} from './shape-geometry.js';
import {latestTarget} from './target-shapes.js';

const clamp=n=>Math.max(-3,Math.min(3,n));
const fmt=n=>Number.isFinite(n)?n.toFixed(2):'—';
const copy=p=>p?{x:p.x,y:p.y}:null;
const evidenceIdentity=(t,s)=>JSON.stringify([t?.id,latestTarget(t,s),t?.shape,t?.points,t?.cx,t?.cy,t?.r]);

// A preview is an unapproved destination, never another position ledger.
export function movementReason(s,online=true){
 const a=s?.treatment||{};
 const power=motorPower(s,online);
 return !online?'桥未连接，操作暂停':power.blocked?power.label:a.invalidated?'参考已失效：请人工对位并重新归零':a.readonly?'只读目标：尚不可处理':s?.stopped?'已停止：须复位':s?.busy?'上一项操作尚未结束':!s?.position?.known?'位置未知：请人工对位并归零':!s?.armed?'未武装：请先点击「武装一次」':'';
}
export function segmentIntent(delta,maxSteps){
 if(!delta||!Number.isInteger(delta.x)||!Number.isInteger(delta.y)||!Number.isInteger(maxSteps)||maxSteps<1)throw Error('Invalid slide movement');
 const axis_steps=[Math.min(Math.abs(delta.x),maxSteps),Math.min(Math.abs(delta.y),maxSteps)],steps=Math.max(...axis_steps);
 if(!steps)return null;
 return {dx:Math.sign(delta.x),dy:-Math.sign(delta.y)||0,steps,axis_steps};
}
export function projectedRange(t,p,reference){
 if(!t)return {x:[0,0],y:[0,0],source:'无目标平台模式'};
 const b=geometryBounds(geometryFromTarget(t));
 if(b)return {x:[b.x/p.width_px*p.range_mm.width-reference.x,(b.x+b.width)/p.width_px*p.range_mm.width-reference.x],y:[b.y/p.height_px*p.range_mm.height-reference.y,(b.y+b.height)/p.height_px*p.range_mm.height-reference.y],source:'记录轮廓的轴向投影'};
 // Old scripted areas do not imply a physical radius. This is a point affordance.
 const radius=Number.isFinite(t.radius_mm)&&t.radius_mm>0?t.radius_mm:.15;
 return {x:[-radius,radius],y:[-radius,radius],source:Number.isFinite(t.radius_mm)?'记录半径':'旧目标点范围 ±0.15 mm · 示意'};
}

function axisHTML(axis,range){
 const ticks=Array.from({length:13},(_,i)=>{const n=i*.5-3;return '<span class="slide-tick" style="--tick:'+i/12+'"><i></i><small>'+n.toFixed(1)+'</small></span>'}).join('');
 const from=(clamp(range[0])+3)/6,to=(clamp(range[1])+3)/6;
 return '<div class="slide-axis slide-axis-'+axis+'"><div class="slide-axis-track" data-axis="'+axis+'" role="slider" tabindex="0" aria-label="'+axis.toUpperCase()+' 轴滑动微调" aria-valuemin="-3" aria-valuemax="3"><div class="slide-axis-line"></div><div class="slide-target-range" style="--from:'+from+';--extent:'+(to-from)+'"></div>'+ticks+'<span class="slide-axis-marker" data-marker="'+axis+'"><i></i></span></div><strong class="slide-axis-name">'+axis.toUpperCase()+' / mm</strong></div>';
}


// A formal page, rendered only after the bridge has resolved its target ID.
// No-target mode deliberately has no contamination, spray or recheck objects.
export function slideHTML(s){
 const a=s.treatment||{},t=(s.targets||[]).find(t=>t.id===a.target_id),p=s.panorama||{width_px:600,height_px:600,range_mm:{width:6,height:6}},r=a.reference_mm||{x:0,y:0},range=projectedRange(t,p,r);
 const scale={x:p.width_px/p.range_mm.width,y:p.height_px/p.range_mm.height},origin={x:(r.x-3)*scale.x,y:(r.y-3)*scale.y};
 const viewBox=[origin.x,origin.y,6*scale.x,6*scale.y].join(' ');
 const platform='<svg class="platform-crop" viewBox="'+viewBox+'" role="img" aria-label="平台脉冲账本网格"><defs><pattern id="platform-grid" width="'+scale.x*.5+'" height="'+scale.y*.5+'" patternUnits="userSpaceOnUse"><path d="M '+scale.x*.5+' 0 H 0 V '+scale.y*.5+'" fill="none" stroke="var(--faint)" stroke-width="1"/></pattern></defs><rect x="'+origin.x+'" y="'+origin.y+'" width="'+6*scale.x+'" height="'+6*scale.y+'" fill="url(#platform-grid)"/></svg>';
 const base=t?targetCropSVG(t,s,latestTarget(t,s),{key:'slide'}).replace(/viewBox="[^"]+"/,'viewBox="'+viewBox+'"'):platform;
 const coverage='喷水覆盖 Ø'+fmt(s.spray_coverage_radius_mm*2)+' mm · 模拟值待实测';
 const projection='<path class="slide-projection"/><g class="slide-spray">'+(t?'<ellipse class="slide-coverage" rx="'+s.spray_coverage_radius_mm*scale.x+'" ry="'+s.spray_coverage_radius_mm*scale.y+'"/>':'')+'<path d="M -8 0 H 8 M 0 -8 V 8"/><circle r="3"/></g>';
 const crop=base.replace('</svg>',projection+'</svg>');
 const workflowAdjustment=s.adjustment?.active&&s.workflow?.page===4&&Array.isArray(s.workflow.visits);
 const actions=workflowAdjustment
   ?'<p>返回微调页，有偏移就确认修正，没有就退出微调。第 5 步再做模拟复检。</p>'
   :t?button('点喷一次 · MOCK','target.spray',{id:t.id},'primary')+button('喷后复检这个','target.recheck',{id:t.id})+'<p class="slide-result"></p><p class="slide-verdict"></p>':'';
 const exitAdjust=s.adjustment?.active?button('退出微调','adjust.exit',{},'slide-exit-adjust',!!s.busy):'';
 return '<section class="slide-page'+(workflowAdjustment?' slide-workflow':'')+'" data-page-id="slide-align" data-target-id="'+e(t?.id||'')+'" data-mode="'+(t?'target':'platform')+'" aria-labelledby="slide-title"><header class="slide-header">'+button('← 返回','slide.close',{},'text-button')+'<div><h1 id="slide-title">滑动微调 · '+e(t?.id||'无目标模式')+'</h1></div>'+exitAdjust+''+(workflowAdjustment?'<p class="slide-stage-label">位置示意 · 非相机照片</p>':'<span class="tag">MOCK · 未接实机</span>')+'</header><div class="slide-body"><div class="slide-scene"><div class="slide-stage-corner"><div class="slide-stage">'+crop+'</div>'+axisHTML('y',range.y)+axisHTML('x',range.x)+'</div><p class="slide-legend">'+(t?'<span>实线 · 目标</span><span>白点 · 喷点投影</span>':'<span>白点 · 平台投影</span><span>仅移动平台 · 无点喷或复检</span>')+'<span>每格 0.5 mm · X→ / Y↓</span></p>'+(workflowAdjustment?'':'<p class="slide-stage-label">'+(t?coverage+' · 面积重建裁切，非相机照片':'平台脉冲账本网格 · 非物理反馈')+'</p><p class="muted">'+e(range.source)+' · 双轴±3 mm</p>')+'</div><aside class="slide-sidebar"><section class="card"><div class="row"><h2>'+(t?'喷点对位':'平台移动')+'</h2><strong class="slide-status" role="status"></strong></div>'+(t?'<div class="slide-distance"><b data-slide-distance>—</b><span>mm 偏差</span></div><p class="slide-covered"></p>':'')+'<div class="slide-values"><div><span>账本现值 · 偏移 mm</span><strong data-slide-ledger></strong></div><div><span>预览目标 · 偏移 mm</span><strong data-slide-preview></strong></div></div><p class="slide-reason" role="status"></p>'+(workflowAdjustment?'<p class="slide-hint">拖动只预览，确认后才会移动。</p>':'')+'<div class="slide-arming">'+button('武装一次','arm',{},'primary')+'<button class="btn primary slide-submit" type="button" data-slide-local="submit">确认移动</button><button class="btn slide-undo" type="button" data-slide-local="undo">撤销</button><button class="btn primary slide-next" type="button" data-slide-local="next">重新武装并提交下一段</button><button class="btn slide-cancel" type="button" data-slide-local="cancel">撤销剩余预览</button></div></section><section class="card slide-actions">'+actions+button('完成 · 返回来源页','slide.close')+exitAdjust+(workflowAdjustment?'<details><summary>位置、覆盖与方向</summary><p class="slide-stage-label">'+(t?coverage+' · 面积重建裁切，非相机照片':'平台脉冲账本网格 · 非物理反馈')+'</p><p class="muted">'+e(range.source)+' · 双轴±3 mm</p><p>按脉冲估算位置，图像 Y 向下为正，账本 Y 取反。</p></details>':'<p class="muted">拖动只预览，点「确认移动」并人工确认后执行。<br>移动后按脉冲估算落账，图像 Y 向下为正，账本 Y 取反。</p>')+'<p class="slide-feedback" role="status" aria-live="polite"></p></section></aside></div></section>';
}

export class SlideAlign extends HTMLElement{
 set data(value){this.state=value.state;this.send=value.send;this.online=value.online!==false;this.preview=copy(this.state.treatment.nozzle_mm);this.render()}
 get drags(){return this._drags??=new Map()}
 get hasPreview(){const n=this.state?.treatment?.nozzle_mm;return !!(n&&this.preview&&['x','y'].some(axis=>Math.abs(this.preview[axis]-n[axis])>1e-9))}
 get hasPending(){return !!(this.drags.size||this.hasPreview||this.pending)}
 connectedCallback(){
  this.onDown=event=>this.pointerDown(event);this.onMove=event=>this.pointerMove(event);this.onUp=event=>this.pointerUp(event);
  this.addEventListener('pointerdown',this.onDown);this.addEventListener('pointermove',this.onMove);this.addEventListener('pointerup',this.onUp);
  this.addEventListener('pointercancel',event=>this.cancelDrag(event.pointerId));this.addEventListener('lostpointercapture',event=>this.cancelDrag(event.pointerId));
  this.addEventListener('click',event=>this.localClick(event));
  this.addEventListener('keydown',event=>{if(event.key==='Escape'&&this.drags.size){event.stopPropagation();this.cancelDrag()}});
  this.abort=()=>this.cancelDrag();window.addEventListener('blur',this.abort);
  this.visibilityListener=()=>{if(document.hidden)this.cancelDrag()};document.addEventListener('visibilitychange',this.visibilityListener);
  this.resize=new ResizeObserver(()=>this.schedule());this.resize.observe(this);this.schedule();
 }
 disconnectedCallback(){cancelAnimationFrame(this.frame);this.resize?.disconnect();window.removeEventListener('blur',this.abort);document.removeEventListener('visibilitychange',this.visibilityListener)}
 render(){
  const s=this.state,a=s.treatment;
  if(!a?.active){this.innerHTML='<section class="slide-page"><div class="empty"><h1>微调状态未读取</h1><p>请从工作页或处理台进入微调。</p>'+button('返回工作页','nav',{id:'work'})+'</div></section>';return}
  const p=s.panorama||{width_px:600,height_px:600,range_mm:{width:6,height:6}},r=a.reference_mm;
  this.scale={x:p.width_px/p.range_mm.width,y:p.height_px/p.range_mm.height};
  this.origin={x:(r.x-3)*this.scale.x,y:(r.y-3)*this.scale.y};
  this.innerHTML=slideHTML(s);this.evidenceKey=evidenceIdentity((s.targets||[]).find(t=>t.id===a.target_id),s);this.paint();
 }
 updateState(s,{online=this.online}={}){
  const old=this.state,hadPreview=this.hasPreview;this.state=s;this.online=online;
  if(!s.treatment?.active){this.cancelDrag();this.pending=null;return}
  if(old?.treatment?.target_id!==s.treatment.target_id||old?.treatment?.reference_mm?.x!==s.treatment.reference_mm?.x||old?.treatment?.reference_mm?.y!==s.treatment.reference_mm?.y){this.cancelDrag();this.pending=null;this.preview=copy(s.treatment.nozzle_mm);this.render();return}
  if(old?.session!==s.session||s.stopped||s.treatment?.invalidated||!online){this.cancelDrag();this.pending=null;this.preview=copy(s.treatment?.nozzle_mm);this.schedule();return}
  if(this.drags.size&&(s.busy||s.confirmation||!s.armed)){this.cancelDrag();return}
  const f=this.pending?.flight;
  if(f){
   if(s.busy||s.confirmation)f.observed=true;
   else if(f.observed&&!this.submitting){
    const actual=s.treatment.nozzle_mm,epsilon=.51/s.steps_per_mm;
    if(actual&&['x','y'].every(axis=>Number.isFinite(actual[axis])&&Math.abs(actual[axis]-f.expected[axis])<=epsilon)){
     if(['x','y'].every(axis=>Math.abs(actual[axis]-this.pending.goal[axis])<=epsilon)){this.pending=null;this.preview=copy(actual);this.message='已确认 · 与账本一致'}
     else {this.pending.flight=null;this.pending.phase='next';this.message=s.arm_scope==='workflow'?'待确认 · 下一段':'待确认 · 下一段需重新武装'}
    }else {this.pending=null;this.preview=copy(s.treatment.nozzle_mm);this.message='已撤销 · 已回到账本位置'}
   }
  }else if(!this.pending&&!this.drags.size&&!hadPreview)this.preview=copy(s.treatment?.nozzle_mm);
  // Rebuild just the evidence SVG from the newest target, preserving capture nodes.
  const t=(s.targets||[]).find(t=>t.id===s.treatment.target_id),latest=latestTarget(t,s);
  const evidenceKey=evidenceIdentity(t,s);
  if(t&&evidenceKey!==this.evidenceKey&&this.querySelector('.target-crop')){
   const template=document.createElement('template');template.innerHTML=targetCropSVG(t,s,latest,{key:'slide'});
   const svg=this.querySelector('.target-crop'),fresh=template.content.querySelector('svg');
   if(svg&&fresh){
    const projection=svg.querySelector('.slide-projection'),spray=svg.querySelector('.slide-spray');
    svg.replaceChildren(...fresh.childNodes,projection,spray);
    for(const name of ['data-residual-ratio','data-cut-x'])svg.setAttribute(name,fresh.getAttribute(name));
   }
   if(this.evidenceKey&&latest?.source==='处理台点喷')this.feedback='点喷成功 · 新残留与判定已更新';
   else if(this.evidenceKey&&latest?.source==='单目标复检')this.feedback='复检完成 · 当前读数已更新';
   this.evidenceKey=evidenceKey;
  }
  this.schedule();
 }
 schedule(){if(!this.frame)this.frame=requestAnimationFrame(()=>{this.frame=0;this.paint()})}
 paint(){
  if(!this.state||!this.querySelector('.slide-status'))return;
  const s=this.state,a=s.treatment,r=a.reference_mm,preview=this.preview,ledger=a.nozzle_mm,pending=this.hasPending;
  this.dataset.pending=String(pending);
  const reason=this.pending?'位置未落账：请先处理待确认项':pending?'位置未落账：预览待提交，请确认移动或撤销':movementReason(s,this.online);
  this.querySelector('.slide-status').textContent=this.pending?'待确认':pending?'待提交':this.message||'账本已同步';
  this.querySelector('.slide-reason').textContent=reason||'已武装 · 拖动后点击「确认移动」';
  const describe=p=>p?'X '+fmt(p.x-r.x)+' / Y '+fmt(p.y-r.y):'—';
  this.querySelector('[data-slide-ledger]').textContent=describe(ledger);this.querySelector('[data-slide-preview]').textContent=describe(preview);
  const distance=preview?Math.hypot(preview.x-r.x,preview.y-r.y):NaN;
  if(this.querySelector('[data-slide-distance]'))this.querySelector('[data-slide-distance]').textContent=fmt(distance);
  const covered=distance<=s.spray_coverage_radius_mm,coveredNode=this.querySelector('.slide-covered');
  if(coveredNode){coveredNode.textContent=Number.isFinite(distance)?covered?'✓ 参考点在覆盖圈内':'参考点在覆盖圈外':'参考点位置未知';if(preview&&(Math.abs(preview.x-r.x)>3||Math.abs(preview.y-r.y)>3))coveredNode.textContent+=' · 喷点超出 ±3 mm 视窗，轴标记停在边界';coveredNode.classList.toggle('cleared',covered)}
  const t=(s.targets||[]).find(t=>t.id===a.target_id);
  const verdict=this.querySelector('.slide-verdict'),result=this.querySelector('.slide-result');
  if(t&&verdict&&result){
   const latest=latestTarget(t,s);
   verdict.textContent=latest?.passed?'✓ 当前目标已达标':'当前目标仍残留 · 覆盖位置不等于清洗达标';
   result.textContent='残留 '+fmt(latest?.area_after)+(latest?.area_unit==='mm2'?' mm²':' 脚本面积单位')+' · 清洗率 '+fmt(latest?.rate)+'% · 来源：'+(latest?.source||'尚未处理');
  }
  this.querySelector('.slide-feedback').textContent=this.feedback||'';
  for(const axis of ['x','y']){
   const track=this.querySelector('.slide-axis-track[data-axis="'+axis+'"]'),marker=this.querySelector('[data-marker="'+axis+'"]'),rect=track.getBoundingClientRect(),offset=preview?preview[axis]-r[axis]:0;
   marker.style.transform=axis==='x'?'translate3d('+((clamp(offset)+3)/6*rect.width)+'px,0,0) translate(-50%,-50%)':'translate3d(0,'+((clamp(offset)+3)/6*rect.height)+'px,0) translate(-50%,-50%)';
   marker.hidden=!preview;track.setAttribute('aria-valuenow',fmt(offset));track.setAttribute('aria-disabled',String(!!(this.pending||movementReason(s,this.online))));
  }
  const spray=this.querySelector('.slide-spray'),projection=this.querySelector('.slide-projection');
  spray.style.display=preview?'':'none';projection.style.display=preview?'':'none';
  if(preview){const x=preview.x*this.scale.x,y=preview.y*this.scale.y;spray.setAttribute('transform','translate('+x+' '+y+')');projection.setAttribute('d','M '+x+' '+(this.origin.y+6*this.scale.y)+' V '+y+' H '+(this.origin.x+6*this.scale.x));this.dataset.previewX=String(preview.x);this.dataset.previewY=String(preview.y)}
  for(const node of this.querySelectorAll('[data-action="target.spray"],[data-action="target.recheck"]')){const disabled=pending||s.busy||s.stopped||a.readonly||a.invalidated;node.disabled=!!disabled;node.title=pending?'位置未落账：请先处理待确认项':disabled?'当前目标不可处理':''}
  for(const node of this.querySelectorAll('[data-action="slide.close"],[data-action="adjust.exit"]')){node.disabled=pending||!!s.busy;node.title=pending?'位置未落账：请先确认或撤销':''}
  const power=motorPower(s,this.online);
  const arm=this.querySelector('[data-action="arm"]');arm.hidden=!!this.pending||s.arm_scope==='workflow';arm.disabled=!!(power.blocked||s.armed||s.busy||s.stopped||a.readonly||a.invalidated||!s.position?.known||!this.online||this.drags.size);
  const next=this.querySelector('.slide-next');next.hidden=this.pending?.phase!=='next';next.disabled=!!(power.blocked||this.continuing||s.busy||s.confirmation||s.stopped||!this.online);
  next.textContent=s.arm_scope==='workflow'?'确认下一段':'重新武装并提交下一段';
  this.querySelector('.slide-cancel').hidden=this.pending?.phase!=='next';
  const submit=this.querySelector('.slide-submit');submit.hidden=!!this.pending;submit.disabled=!this.hasPreview||!!this.drags.size||!!movementReason(s,this.online)||!!s.confirmation;
  const undo=this.querySelector('.slide-undo');undo.hidden=!!this.pending;undo.disabled=!pending;
 }
 showFeedback(message){this.feedback=message;this.schedule()}
 pointerDown(event){
  const target=event.target.closest('.slide-axis-track');if(!target||event.button!==0)return;
  const axis=target.dataset.axis;
  if(this.pending||movementReason(this.state,this.online)||this.drags.has(event.pointerId)||[...this.drags.values()].some(d=>d.axis===axis)){this.schedule();return}
  event.preventDefault();const rect=target.getBoundingClientRect();this.message='';this.feedback='';
  this.drags.set(event.pointerId,{target,id:event.pointerId,axis,rect,start:this.preview[axis]});
  target.setPointerCapture(event.pointerId);this.movePreview(event);this.schedule();
 }
 movePreview(event){
  const d=this.drags.get(event.pointerId);if(!d)return;
  const offset=(d.axis==='x'?(event.clientX-d.rect.left)/d.rect.width:(event.clientY-d.rect.top)/d.rect.height)*6-3;
  this.preview[d.axis]=this.state.treatment.reference_mm[d.axis]+clamp(offset);this.schedule();
 }
 pointerMove(event){if(!this.drags.has(event.pointerId))return;event.preventDefault();const samples=event.getCoalescedEvents?.();for(const sample of samples?.length?samples:[event])this.movePreview(sample)}
 pointerUp(event){
  const d=this.drags.get(event.pointerId);if(!d)return;event.preventDefault();this.movePreview(event);
  this.drags.delete(event.pointerId);if(d.target.hasPointerCapture?.(d.id))d.target.releasePointerCapture(d.id);
  // Releasing one finger changes no ledger and does not end another axis.
  this.schedule();
 }
 cancelDrag(id){
  const selected=id===undefined?[...this.drags.values()]:[this.drags.get(id)].filter(Boolean);
  for(const d of selected){this.drags.delete(d.id);this.preview[d.axis]=d.start;if(d.target.hasPointerCapture?.(d.id))d.target.releasePointerCapture(d.id)}
  if(selected.length){this.message='当前手势已撤销';this.schedule()}
 }
 undoPreview(){if(this.pending)return;this.cancelDrag();this.preview=copy(this.state.treatment.nozzle_mm);this.message='预览已撤销 · 账本未变';this.feedback='';this.schedule()}
 async submitPreview(){
  const s=this.state;if(this.pending||this.drags.size||movementReason(s,this.online)||s.confirmation)return;
  const before=s.treatment.nozzle_mm,goal=Object.fromEntries(['x','y'].map(axis=>[axis,before[axis]+Math.round((this.preview[axis]-before[axis])*s.steps_per_mm)/s.steps_per_mm]));
  this.preview=copy(goal);this.feedback='';
  if(['x','y'].every(axis=>Math.abs(goal[axis]-before[axis])<1e-9)){this.message='预览与账本一致';this.schedule();return}
  this.pending={goal,phase:'submit',flight:null};await this.submitSegment();
 }
 async submitSegment(){
  const p=this.pending,s=this.state;if(!p||p.flight||movementReason(s,this.online))return;
  const before=s.treatment.nozzle_mm,delta=Object.fromEntries(['x','y'].map(axis=>[axis,Math.round((p.goal[axis]-before[axis])*s.steps_per_mm)])),args=segmentIntent(delta,s.max_steps);
  if(!args){this.pending=null;this.preview=copy(s.treatment.nozzle_mm);this.schedule();return}
  p.flight={expected:{x:before.x+args.dx*args.axis_steps[0]/s.steps_per_mm,y:before.y-args.dy*args.axis_steps[1]/s.steps_per_mm},observed:false};p.phase='confirmation';this.submitting=true;this.schedule();
  const accepted=await this.send('jog',args);this.submitting=false;
  if(!accepted&&this.pending===p){this.pending=null;this.preview=copy(this.state.treatment.nozzle_mm);this.message='请求未完成 · 已回读账本'}
  this.updateState(this.state);
 }
 async localClick(event){
  const local=event.target.closest('[data-slide-local]');if(!local||local.disabled)return;event.stopPropagation();
  if(local.dataset.slideLocal==='undo')this.undoPreview();
  if(local.dataset.slideLocal==='submit')await this.submitPreview();
  if(local.dataset.slideLocal==='cancel'&&this.pending?.phase==='next'){this.pending=null;this.preview=copy(this.state.treatment.nozzle_mm);this.message='剩余预览已撤销 · 已完成位移保留在账本';this.schedule()}
  if(local.dataset.slideLocal==='next'&&this.pending?.phase==='next'&&!this.continuing){this.continuing=true;local.disabled=true;try{if(this.state.arm_scope==='workflow'||await this.send('arm'))await this.submitSegment()}finally{this.continuing=false;this.schedule()}}
 }
}
customElements.define('mcv-slide-align',SlideAlign);
