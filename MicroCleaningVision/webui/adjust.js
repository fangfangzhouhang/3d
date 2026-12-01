import {button,escape as e,fill} from './components.js';
import {rollAttrs,rollSpan} from './loop.js';

export const signed = (value, digits=0) => Number.isFinite(Number(value))
  ? (Number(value)>0?'+':'')+Number(value).toFixed(digits) : '—';
const moved = a => !!(a?.delta_steps?.x || a?.delta_steps?.y);

export function positionCard(s,{entry=false}={}) {
  const p=s.adjustment?.base_position||s.position||{};
  return '<section class="card position-card"><h3>平台位置 · 脉冲账本</h3><div class="position-axes">'+
    ['X','Y'].map(axis=>'<div class="position-row"><span>平台 '+axis+'</span><strong>'+rollSpan('position-'+axis,p.known?p[axis.toLowerCase()+'_steps']:null,p.known?p[axis.toLowerCase()+'_steps']:'未知')+' <small>'+(p.known?'步':'')+'</small></strong></div>').join('')+'</div>'+
    (entry?'<p class="muted">脉冲账本估算 · 机械行程未知</p>'+button('人工微调','adjust.enter',{},'adjust-entry',s.busy||s.stopped):'')+'</section>';
}

export function adjustmentPadData(s) {
  const a=s.adjustment||{},p=a.base_position||{},busy=!!s.busy;
  const reason=a.invalidated?'位置已失效：请人工对位并重新归零':s.stopped?'已停止：须重新归零':busy?'上一项操作尚未结束':!p.known?'位置未知：先人工对位并归零':!s.armed?'未武装：请先点击「武装一次」':'';
  return {disabled:!!reason,reason,armed:!!s.armed&&!busy&&!s.stopped&&!a.invalidated,
    center:{label:'本次偏移',value:signed(a.delta_mm?.x,2)+' , '+signed(a.delta_mm?.y,2),unit:'mm'}};
}

export function adjustmentScene(s) {
  const a=s.adjustment||{},view=a.view||{},targets=s.targets||[];
  const target=targets.find(t=>t.id===a.target_id),dx=Number(a.delta_mm?.x||0),dy=Number(a.delta_mm?.y||0);
  const offsetX=view.width_mm?dx/view.width_mm*100:0,offsetY=view.height_mm?-dy/view.height_mm*100:0;
  return '<div class="adjust-frame"><mcv-safety></mcv-safety><div class="adjust-cross vertical"></div><div class="adjust-cross horizontal"></div>'+
    targets.map(t=>'<span class="loop-ring '+(t===target?'ghost-ring':'')+'" style="left:'+Number(t.x)+'%;top:'+Number(t.y)+'%">'+e(t.id)+'</span>').join('')+
    (target?'<span class="loop-label ledger-label" style="left:'+Number(target.x)+'%;top:'+Number(target.y)+'%">账本以为的位置</span>'+
      '<span class="loop-ring current-ring" data-delta-x="'+e(dx)+'" data-delta-y="'+e(dy)+'" style="left:'+(Number(target.x)+offsetX)+'%;top:'+(Number(target.y)+offsetY)+'%">'+e(target.id)+'</span>'+
      '<span class="loop-label actual-label" style="left:'+(Number(target.x)+offsetX)+'%;top:'+(Number(target.y)+offsetY)+'%">实际位置 · 正在对位（Mock）</span>':'<p class="adjust-no-target">当前无选中目标 · 可先建立参考点</p>')+
    '<div class="loop-caption">MOCK 合成图 · 微调中 · 非实物效果</div></div>';
}

function modeBar(confirm) {
  return '<div class="loop-modebar adjust-modebar"><strong>人工微调</strong><span class="mode-description">'+
    (confirm?'核对偏移，确认后落账':'自动定位已暂停，请按画面对位')+
    '</span><div class="loop-stepper" aria-label="微调步骤"><span class="number '+(!confirm?'current':'')+'">'+(confirm?'✓':'1')+'</span>对位<span class="dash"></span><span class="number '+(confirm?'current':'')+'">2</span>确认</div></div>';
}

export function adjustmentHTML(s,{gearMm=.5,gearGroup='fine'}={}) {
  const a=s.adjustment||{},busy=!!s.busy,confirm=a.step==='confirm',hasDelta=moved(a),p=a.base_position||{};
  const recovery=a.invalidated?'<div class="adjust-recovery"><p>位置失效。人工对位后归零只记参考点、清偏移，不自动回零。</p>'+button('人工对位后重新归零','zero',{},'',busy)+'</div>':'';
  if(confirm) {
    const rows=['x','y'].map(axis=>{
      const base=p[axis+'_steps'],delta=a.delta_steps?.[axis]||0;
      return '<div class="adjust-comparison" data-axis="'+axis+'"><span class="axis">'+axis.toUpperCase()+' 轴</span><span class="from"'+rollAttrs('adjust-base-'+axis,p.known?base:null,{prefix:'账本 ',suffix:' 步'})+'>账本 '+e(p.known?base:'未知')+' 步</span><span class="arrow">→</span><strong class="to"'+rollAttrs('adjust-estimate-'+axis,p.known?base+delta:null,{suffix:' 步'})+'>'+e(p.known?base+delta:'未知')+' 步</strong><span class="offset '+(delta?'':'zero')+'"'+(delta?rollAttrs('adjust-offset-'+axis,a.delta_mm?.[axis],{decimals:2,prefix:'偏移 ',signed:true,suffix:' mm · '+signed(delta)+' 步'}):'')+'>'+(delta?'偏移 '+signed(a.delta_mm?.[axis],2)+' mm · '+signed(delta)+' 步':'无偏移')+'</span></div>';
    }).join('');
    const actions=a.cancelling?'<div class="adjust-undo"><p>正在撤销移动 · 剩余 '+e(a.remaining_moves)+' 次反向移动。每步需武装、确认。</p><div class="adjust-confirm-buttons"><div id="adjust-arm"></div>'+button('撤销下一步','adjust.cancel',{},'',busy||!s.armed||s.stopped||a.invalidated)+'</div></div>':
      '<p class="muted adjust-confirm-note">确认后记录新位置并继续。<br>撤销会反向回到原位，保留原账本。</p><div class="adjust-confirm-buttons">'+button('确认修正','adjust.commit',{},'primary',busy||!p.known||s.stopped||!hasDelta||a.invalidated)+button('撤销移动并返回','adjust.cancel',{},'',busy||s.stopped||a.invalidated)+'</div>';
    return '<section class="loop-view adjust-view" data-adjust-step="confirm">'+modeBar(true)+'<div class="adjust-confirm-wrap"><div class="adjust-confirm-safety"><mcv-safety></mcv-safety></div><section class="card adjust-confirm-card">'+
      button('← 返回对位','adjust.back',{},'text-button',busy||a.cancelling||a.invalidated)+'<h1>确认修正</h1>'+rows+recovery+actions+'</section></div></section>';
  }
  return '<section class="loop-view adjust-view" data-adjust-step="align">'+modeBar(false)+'<div class="loop-main adjust-main"><aside class="adjust-console">'+
    positionCard(s).replace('</section>','<div class="adjust-delta"><span class="adjust-delta-heading">本次偏移 </span><b'+rollAttrs('adjust-delta-x',a.delta_mm?.x,{decimals:2,prefix:'ΔX ',suffix:' mm',signed:true})+'>ΔX '+signed(a.delta_mm?.x,2)+' mm</b><span class="adjust-delta-separator"> · </span><b'+rollAttrs('adjust-delta-y',a.delta_mm?.y,{decimals:2,prefix:'ΔY ',suffix:' mm',signed:true})+'>ΔY '+signed(a.delta_mm?.y,2)+' mm</b><small>'+signed(a.delta_steps?.x)+' / '+signed(a.delta_steps?.y)+' 步</small></div></section>')+
    '<section class="card adjust-reference"><h3>参考点</h3>'+(recovery||button('人工归零 · 以当前为参考点','zero',{},'',busy||hasDelta)+'<p class="muted">只重记参考点，不自动回零。</p>')+'</section>'+
    '<section class="card stack adjust-slide-entry"><h3>'+(a.target_id?'当前污渍 '+e(a.target_id):'无目标平台微调')+'</h3><p>'+(a.target_id?'按编号进入，滑动预览后确认移动。':'无目标时只移动平台。')+'</p>'+button('滑动微调 →','slide.open',{id:a.target_id??null},'primary',busy||s.stopped||a.invalidated)+'<p class="muted">每次提交须武装一次并人工确认。</p></section></aside>'+adjustmentScene(s)+'</div><div class="loop-actionbar">'+
    button('退出微调','adjust.exit',{},'ghost',busy)+'<span class="grow"></span>'+button('下一步：确认修正 →','adjust.next',{},'primary',busy||!hasDelta||s.stopped||a.invalidated)+'</div></section>';
}

export function renderAdjustment(root,data) {
  const s=data.state||{},a=s.adjustment||{},pad=adjustmentPadData(s);
  root.innerHTML=adjustmentHTML(s,data);
  fill(root,'#adjust-arm','mcv-arm',{armed:s.armed&&!a.invalidated,disabled:!!s.busy||!a.base_position?.known||s.stopped||a.invalidated,reason:pad.reason});
}
