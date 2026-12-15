export const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
// Real motion always requires an explicit, current power reading. Mock has no PC3.
export function motorPower(state, online=true) {
  if (state?.mode !== 'real' && state?.motor_power_required !== true) return {label:'',blocked:false};
  const value = online ? state.motor_power : null;
  const label = value === true ? '电机电源已接通' : value === false ? '电机电源未接通' : '电机电源未知';
  return {label,blocked:value !== true};
}

export function button(text, action, args={}, variant='', disabled=false, reason='') {
  return '<button type="button" class="btn '+variant+'" data-action="'+escape(action)+'" data-args="'+escape(JSON.stringify(args))+'" '+(disabled?'disabled ':'')+' title="'+escape(reason)+'">'+escape(text)+'</button>';
}
export function icon(name){return '<span class="icon" aria-hidden="true" style="mask-image:url(/assets/icons/'+escape(name)+'.svg)"></span>'}
let navigation=[];
export function setNavigation(entries){navigation=entries}
export function nav(current){return '<nav class="nav" aria-label="主导航">'+navigation.map(p=>button(p.title,'nav',{id:p.id},current===p.id?'selected':'').replace('>'+escape(p.title)+'</button>','>'+icon(p.icon)+escape(p.title)+'</button>')).join('')+'</nav>'}

export function deviceStatus(s={}){return [['相机',s.camera],['COM',!!s.session],['XY',s.position?.known],['泵',s.pump]].map(([name,on])=>'<span class="device"><mcv-dot state="'+(on?'ok':'')+'" label="'+name+(on?' · 模拟':' · 无数据')+'"></mcv-dot>'+name+(on?'·模拟':'·无数据')+'</span>').join('')}
export function portraitStatus(s){return '<div class="portrait-status" role="group" aria-label="设备状态">'+deviceStatus(s)+'</div>'}

class View extends HTMLElement {
  set data(value){this._data=value;this.render()} get data(){return this._data||{}}
  connectedCallback(){this.render()} render(){}
}
const register=(name, render)=>{customElements.define(name,class extends View{render(){this.innerHTML=render(this.data,this)}})};
register('mcv-dot',(d,e)=>'<span class="dot '+escape(d.state||e.getAttribute('state')||'')+'" role="img" aria-label="'+escape(d.label||e.getAttribute('label')||({ok:'远离限值 / 正常',mid:'接近限值',near:'临界 / 请核对文字'}[d.state||e.getAttribute('state')]||'无数据'))+'"></span>');
register('mcv-metric',d=>'<div class="metric '+escape(d.tone||'')+'"><span class="muted">'+escape(d.label)+'</span><div class="metric-value"><mcv-dot state="'+escape(d.state||'')+'"></mcv-dot>'+escape(d.value??'—')+' <small>'+escape(d.unit||'')+'</small></div><div class="metric-meta">'+escape(d.status||'无数据')+'<br>'+escape(d.limit||'物理限值未知')+'</div></div>');
register('mcv-big-status',d=>'<div class="muted">全机状态</div><div class="big-word"><mcv-dot state="'+escape(d.state||'')+'"></mcv-dot>'+escape(d.label||'待机')+'</div>');
register('mcv-tile',d=>'<button type="button" class="tile '+escape(d.variant||'')+'" data-action="'+escape(d.action||'demo')+'" data-args="'+escape(JSON.stringify(d.args||{}))+'" '+(d.disabled?'disabled':'')+'>'+icon(d.icon||'arrows-move')+'<strong>'+escape(d.title||'操作')+'</strong><small>'+escape(d.disabled?d.reason:d.subtitle)+'</small></button>');
register('mcv-segments',d=>'<div class="segments" role="group" aria-label="'+escape(d.label||'步长')+'">'+(d.options||[]).map(o=>button(o.label,d.action||'gear',{value:o.value},o.value===d.value?'selected':'',d.disabled)).join('')+'</div>');
register('mcv-arm',d=>button('武装一次',d.demo?'demo':'arm',{},'primary arm-once',d.disabled||d.armed,d.armed?'已武装 · 下一次移动有效':d.reason||''));
register('mcv-safety',(_,host)=>'<div class="safety-pill"><mcv-dot state="near" label="G0 未验收"></mcv-dot>'+(host.hasAttribute('data-mode-in-header')?'物理急停未验收 · 实机禁用':'G0 物理急停未验收 · 实机不放行 · MOCK')+'</div>');
register('mcv-glass',d=>'<div class="glass"><div class="row"><strong>'+escape(d.id||'T1')+'</strong>'+button('关闭',d.demo?'demo':'target.close',{},'close')+'</div><p>'+escape(d.name||'合成污染目标')+'</p><div class="row"><span class="muted">面积</span><span>'+escape(d.area??'—')+' px²</span></div><div class="row"><span class="muted">位置</span><span>'+Number(d.x||0).toFixed(1)+'% / '+Number(d.y||0).toFixed(1)+'%</span></div><small>Mock · 未标定毫米面积</small><div class="row">'+button(d.approved?'取消纳入':'纳入清洗',d.demo?'demo':'target.review',{id:d.id,approved:!d.approved},'primary')+button('忽略',d.demo?'demo':'target.review',{id:d.id,approved:false})+'</div></div>');
register('mcv-confirm',d=>{
  const focus=d.kind==='motion'&&d.scope==='autofocus';
  const scope=d.kind==='motion'&&d.scope;
  const whole=focus||scope==='scan'||scope==='calibration';
  const title=scope==='scan'?'授权本次扫描？':scope==='calibration'?'授权本轴标定？':focus?'授权本次自动对焦？':d.kind==='zero'?'记录人工零点？':d.kind==='clean'?'确认 Mock 清洗？':'确认点动？';
  const action=d.demo?'demo':'confirm';
  return '<section class="dialog'+(whole?' autofocus-dialog':'')+'" role="dialog" aria-modal="true" aria-labelledby="confirm-title">'+
    '<h2 id="confirm-title">'+title+'</h2>'+
    (d.lines||[]).map(t=>'<p>'+escape(t)+'</p>').join('')+
    '<p><span class="count" data-deadline="'+escape(d.expires_at)+'">'+Math.max(0,Math.ceil(d.expires_at-Date.now()/1000))+'</span> 秒后自动取消</p>'+
    '<div class="row">'+button('取消',action,{id:d.id,answer:false})+
    button(scope==='scan'?'确认本次扫描':scope==='calibration'?'确认本轴标定':focus?'确认本次对焦':'确认',action,{id:d.id,answer:true},'primary')+
    (whole?button('停止','stop',{},'danger'):'')+'</div></section>';
});
register('mcv-steps',d=>'<div class="steps '+(d.horizontal?'horizontal':'')+'">'+['抓图','识别','审核','规划','清洗','复检','归档'].map((s,i)=>'<div class="step '+(i<d.step?'done':i===d.step?'current':'')+'"><span class="number">'+(i+1)+'</span>'+s+'</div>').join('')+'</div>');
register('mcv-hint',d=>'<div class="hint"><mcv-dot state="'+escape(d.level==='danger'?'near':d.level==='warning'?'mid':'')+'"></mcv-dot><span>'+escape(d.text)+'</span></div>');
register('mcv-check',d=>'<button type="button" class="check-row" role="checkbox" aria-checked="'+!!d.approved+'" data-action="'+(d.demo?'gallery.check':'target.review')+'" data-args="'+escape(JSON.stringify({id:d.id,approved:!d.approved}))+'" '+(d.disabled?'disabled':'')+'><span class="check-box">'+(d.approved?'✓':'')+'</span><span>'+escape(d.id+' '+d.name)+'</span><small>'+escape(d.cleaned?'模拟完成':d.approved?'已纳入':'未纳入')+'</small></button>');
register('mcv-toggle',d=>'<button type="button" class="toggle" role="switch" aria-checked="'+!!d.enabled+'" data-action="'+escape(d.action||'light')+'" data-args="'+escape(JSON.stringify({enabled:!d.enabled}))+'" '+(d.disabled?'disabled':'')+'><span>'+escape(d.label||'照明（模拟）')+'</span><small>'+escape(d.reason||'')+'</small><span class="switch">'+(d.enabled?'开启':'关闭')+'</span></button>');
register('mcv-pin',d=>'<div class="pin-pad compact"><label>'+escape(d.numeric?'输入数值':'维护 PIN')+'<input class="pin-display" type="'+(d.numeric?'text':'password')+'" inputmode="numeric" maxlength="12" autocomplete="off" aria-label="'+(d.numeric?'数值':'维护 PIN')+'" value="'+escape(d.value||'')+'"></label><div class="pin-keys">'+['1','2','3','4','5','6','7','8','9','清空','0','退格'].map(k=>button(k,'pin.key',{key:k})).join('')+'</div><div class="row" style="margin-top:var(--gap)">'+button('取消','overlay.close')+button('确认',d.demo?'demo':'pin.submit',{},'primary')+'</div></div>');
register('mcv-log',d=>'<div class="log-row"><mcv-dot state="'+escape(d.state||'')+'"></mcv-dot><div class="log-content"><span>'+escape(d.operator_message||d.message)+'</span>'+(d.details?'<details class="log-details"><summary>详情</summary><p>事件 ID：'+escape(d.id||'')+'</p><p>'+escape(d.message)+'</p></details>':'')+'</div><time>'+new Date((d.time||Date.now()/1000)*1000).toLocaleTimeString('zh-CN',{hour12:false,hour:'2-digit',minute:'2-digit',second:'2-digit'})+'</time></div>');
register('mcv-toast',d=>'<div class="toast" role="status">'+escape(d.message)+'</div>');
export function mount(parent, tag, data){const node=document.createElement(tag);node.data=data;parent.append(node);return node}
export function fill(root, selector, tag, data){const parent=root.querySelector(selector);if(parent)return mount(parent,tag,data)}
export {View};
