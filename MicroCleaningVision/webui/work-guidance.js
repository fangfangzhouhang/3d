// Local aids for the six-step workspace. No movement, planning or capture intents.
import {button,escape as e,motorPower} from './components.js';
import {geometryBounds,geometryFromTarget} from './shape-geometry.js';
import {geometryNode} from './target-shapes.js';

const titles={ability:'本轮能力',range:'范围预演',compare:'复检对照'};
export function guideButton(kind,disabled=false,visit=''){
  return '<mcv-work-guide data-kind="'+kind+'" data-visit="'+e(visit)+'">'+
    '<button type="button" class="btn" aria-haspopup="dialog"'+(disabled?' disabled':'')+'>'+titles[kind]+'</button></mcv-work-guide>';
}

export function focusTools(s,online){
  const lock=!online||s.busy||s.stopped||s.confirmation;
  return '<div class="wg-actions">'+button('手动粗调','tool.nav',{id:'jog'},'',lock)+
    guideButton('ability',lock)+'</div>';
}

function snapshot(shell){
  const s=shell.state||{},w=s.workflow||{},p=s.panorama||{};
  return JSON.stringify([shell.route,shell.online,s.session,s.mode,s.csrf_token,s.position,s.armed,s.arm_mode,s.arm_scope,
    s.motor_power,s.z_limits,s.z_limit_fitted,s.z_soft_limit,s.camera,s.evidence,!!s.frame,s.capture_frame_stale,s.focus_requirements,
    s.phase,s.stopped,s.busy,!!s.confirmation,s.selected,s.targets?.find(t=>t.id===s.selected),s.adjustment?.active,
    w.run_id,w.page,w.stage,w.visits?.at(-1)?.visit_id,p.artifact_id,p.width_px,p.height_px]);
}

function closeOnChange(shell,panel){
  const initial=snapshot(shell),content=shell.querySelector('#content'),wasInert=content.inert;
  content.inert=true;
  const controller=new AbortController(),signal=controller.signal;
  const close=()=>{
    observer.disconnect();
    controller.abort();
    panel.remove();
    if(!wasInert&&!shell.querySelector('mcv-slide-align'))content.inert=false;
  };
  // SSE can rebuild the workspace. Keep a stationary panel for harmless updates
  // but discard it and any in-flight reads when the run or interlocks change.
  const observer=new MutationObserver(()=>{
    if(initial!==snapshot(shell)||shell.querySelector('#modal .overlay')||!panel.isConnected)close();
  });
  observer.observe(shell,{subtree:true,childList:true});
  panel.querySelector('[data-wg-close]').onclick=close;
  document.addEventListener('keydown',event=>{if(event.key==='Escape')close()},{signal});
  window.addEventListener('pagehide',close,{signal});
  return signal;
}

function inspect(trigger){
  const shell=trigger.closest('mcv-shell'),s=shell?.state,kind=trigger.dataset.kind;
  if(!shell?.online||!s||s.busy||s.stopped||s.confirmation||shell.querySelector('.wg-panel'))return;
  const panel=document.createElement('aside');
  panel.className='wg-panel';
  panel.setAttribute('role','dialog');
  panel.setAttribute('aria-label',titles[kind]);
  panel.innerHTML='<div class="wg-head"><h2>'+titles[kind]+'</h2><span>'+
    (s.mode==='mock'?'模拟演练':'无液观察')+'　·　'+
    (kind==='ability'?'不执行喷射':e(s.selected||'未选目标'))+'</span>'+
    '<button class="btn" type="button" data-wg-close>关闭</button></div><div class="wg-body"></div>';
  shell.append(panel);
  const signal=closeOnChange(shell,panel),body=panel.querySelector('.wg-body');
  panel.querySelector('[data-wg-close]').focus({preventScroll:true});
  if(kind==='ability')ability(body,s);
  if(kind==='range')range(body,s);
  if(kind==='compare')compare(body,s,trigger.dataset.visit,signal);
}

if(globalThis.customElements&&!customElements.get?.('mcv-work-guide')){
  customElements.define('mcv-work-guide',class extends HTMLElement{
    connectedCallback(){this.onclick=()=>inspect(this)}
  });
}

function ability(body,s){
  const req=s.focus_requirements||{},soft=s.z_soft_limit;
  const limit=key=>{
    if(s.z_limit_fitted?.[key]===false||key==='down'&&req.lower_limit_fitted===false)return '未安装';
    const value=s.z_limits?.[key];
    return value===true?'已触发':value===false?'未触发':'读数未知';
  };
  const items=[
    ['相机',!s.camera?'未打开':s.mode==='mock'?'模拟画面':s.capture_frame_stale||s.evidence!=='camera'?'无信号':s.frame?'已取图':'等待首帧'],
    ['电机供电',motorPower(s).label||(s.mode==='mock'?'模拟模式':'未知')],
    ['位置',s.position?.known?'已登记参考点':'待人工归零'],
    ['ARM',motorPower(s).blocked?'禁止武装':!s.armed?'未武装':s.arm_scope==='workflow'?'流程武装':'手动武装'],
    ['Z 上限位',limit('up')],['Z 下限位',limit('down')],
    ['Z 软限位',soft?.enabled?soft.ready?'已设置':'未就绪':soft?.enabled===false?'未启用':'状态未知'],
    ['复检回位',req.lower_limit_fitted?'需另行核对行程':'缺少下限位，须跳过']
  ];
  body.innerHTML='<div class="wg-capability"><section><h3>先看清样品轮廓</h3>'+
    '<p>用「手动粗调」点动 X、Y，将样品移入视野。核对上下行程，再小步调 Z。</p>'+
    '<p>回到自动对焦，核对起点和武装状态。位置来自控制记录，需现场确认。</p>'+
    '<p class="muted">'+e(req.preflight_reason||req.down_reason||'本轮未接泵。复检只记录观察结果。')+'</p></section>'+
    '<dl>'+items.map(([key,val])=>'<div><dt>'+key+'</dt><dd>'+e(val)+'</dd></div>').join('')+'</dl></div>';
}

function empty(body,reason){
  body.innerHTML='<p class="wg-empty" role="status">'+e(reason)+'</p>';
}

// A user-specified illustration in the original panorama's pixel grid.
// No hardware scale, fitted beam, physical protection or motion path is implied.
export function clearance(cx,cy,box,radius,error){
  if(!box)return null;
  const dx=Math.max(0,box.x-cx,cx-box.x-box.width);
  const dy=Math.max(0,box.y-cy,cy-box.y-box.height);
  return Math.hypot(dx,dy)-radius-error;
}

const png=value=>typeof value==='string'&&value.startsWith('data:image/png;base64,');
function range(body,s){
  const t=s.targets?.find(t=>t.id===s.selected),p=s.panorama||{};
  if(!t?.included)return empty(body,'先在原图上标点并选中一个已纳入的目标。');
  const geometry=geometryFromTarget(t),b=geometryBounds(geometry);
  if(!b||![b.x,b.y,b.width,b.height].every(Number.isFinite)||b.width<=0||b.height<=0)
    return empty(body,'缺少可用的标点轮廓。请回原图核对形状。');
  const w=p.width_px,h=p.height_px,cx=b.x+b.width/2,cy=b.y+b.height/2;
  const illustration=s.mode==='mock'&&p.frame?.startsWith('data:image/svg+xml;base64,');
  if(![w,h].every(x=>Number.isSafeInteger(x)&&x>0)||cx<0||cy<0||cx>w||cy>h||
     !(/^\/api\/scans\/[0-9a-f]{24}\/panorama(?:_preview)?\.png$/.test(p.frame)||png(p.frame)||illustration))
    return empty(body,'缺少有效的原始拼图，不能用对齐图代替。');
  const max=Math.ceil(Math.max(w,h)/2),pad=Math.max(w,h)*.045;
  const viewBox=[-pad,-pad,w+2*pad,h+2*pad].join(' ');
  const slider=(label,key)=>'<label>'+label+' <output></output>'+
    '<input type="range" min="0" max="'+max+'" value="0" data-dim="'+key+'" aria-label="'+label+'"></label>';
  body.innerHTML='<div class="wg-range"><svg viewBox="'+viewBox+'" aria-label="在原图拖出临时保护框">'+
    '<image href="'+e(p.frame)+'" width="'+w+'" height="'+h+'" preserveAspectRatio="none"/>'+
    geometryNode(geometry,'class="wg-contour"')+
    '<rect class="wg-protect" width="0" height="0"/>'+
    '<circle class="wg-disk" cx="'+cx+'" cy="'+cy+'" r="0"/>'+
    '<circle cx="'+cx+'" cy="'+cy+'" r="'+Math.max(w,h)*.006+'" fill="white" stroke="black"/>'+
    '<circle class="wg-allowance" cx="'+cx+'" cy="'+cy+'" r="0"/></svg>'+
    '<section><h3>拖框标出要保护的结构</h3><p class="muted">以轮廓框中心为假设落点。只在此页预演，不改变标点或行程。</p>'+
    slider('假设半径','radius')+slider('位置误差','error')+
    '<p role="status"></p><button type="button" class="btn" data-clear>清除保护框</button></section></div>';
  const svg=body.querySelector('svg'),rect=svg.querySelector('rect.wg-protect'),clear=body.querySelector('[data-clear]');
  const radius=body.querySelector('[data-dim="radius"]'),error=body.querySelector('[data-dim="error"]');
  let box=null,drag=null;
  function render(){
    for(const input of [radius,error])input.previousElementSibling.value=input.value+' px';
    svg.querySelector('.wg-disk').setAttribute('r',radius.value);
    svg.querySelector('.wg-allowance').setAttribute('r',+radius.value + +error.value);
    for(const k of ['x','y','width','height'])rect.setAttribute(k,box?.[k]??0);
    const gap=clearance(cx,cy,box,+radius.value,+error.value);
    body.querySelector('[role="status"]').textContent=gap===null?'尚未画保护框':
      gap<=0?'假设范围触及保护框':'图上间距 '+gap.toFixed(1)+' px';
    clear.disabled=!box;
  }
  const point=event=>{
    const q=new DOMPoint(event.clientX,event.clientY).matrixTransform(svg.getScreenCTM().inverse());
    return {x:Math.max(0,Math.min(w,q.x)),y:Math.max(0,Math.min(h,q.y))};
  };
  svg.onpointerdown=event=>{
    if(drag||event.button!==0)return;
    svg.setPointerCapture(event.pointerId);
    drag={...point(event),id:event.pointerId,prior:box};
  };
  const move=event=>{
    if(drag?.id!==event.pointerId)return;
    const p=point(event);
    box={x:Math.min(drag.x,p.x),y:Math.min(drag.y,p.y),width:Math.abs(drag.x-p.x),height:Math.abs(drag.y-p.y)};
    if(box.width<1||box.height<1)box=drag.prior;
    render();
  };
  svg.onpointermove=move;
  svg.onpointerup=event=>{if(drag?.id===event.pointerId){move(event);drag=null}};
  svg.onlostpointercapture=event=>{if(drag?.id===event.pointerId){box=drag.prior;drag=null;render()}};
  svg.querySelector('image').onerror=()=>empty(body,'原图加载失败，请核对本轮拼图。');
  radius.oninput=error.oninput=render;
  clear.onclick=()=>{box=null;drag=null;render()};
  render();
}

async function compare(body,s,id,signal){
  const w=s.workflow,v=w?.visits?.find(v=>v.visit_id===id&&v.id===s.selected);
  if(!v?.arrived||v.source!==s.mode||!v.sha256||v.error||v.record_error||v.unverified_result_sha256||v.pump_connected!==false||
    !/^[a-f0-9]{24}$/.test(id)||!s.csrf_token)
    return empty(body,'当前目标缺少完整的回位图像记录。可返回查看原因或保存报告。');
  empty(body,'正在核对本轮复检记录…');
  try{
    const response=await fetch('/api/recheck-preview/'+id,{headers:{'X-MCV-Token':s.csrf_token},cache:'no-store',signal});
    if(!response.ok)throw new Error();
    const data=await response.json();
    if(signal.aborted)return;
    if(data.run_id!==w.run_id||data.visit_id!==id||data.target_id!==v.id||data.round!==v.round||
      data.evidence!==(v.source==='mock'?'synthetic':'unverified')||
      !png(data.before)||!png(data.after)||(data.gold!==null&&!png(data.gold)))throw new Error();
    const frames=await Promise.all([data.before,data.after,data.gold].filter(Boolean).map(async url=>{
      const img=new Image();
      img.src=url;
      await img.decode();
      return img;
    }));
    if(signal.aborted)return;
    if(frames.some(f=>f.naturalWidth!==frames[0].naturalWidth||f.naturalHeight!==frames[0].naturalHeight))throw new Error();
    comparison(body,frames,data);
  }catch{
    if(!signal.aborted)empty(body,'无法核对两帧记录。请检查连接与本轮账本，稍后再试。');
  }
}

function comparison(body,frames,data){
  const [before,after,gold]=frames;
  before.alt='首轮基准';
  after.alt='第 '+data.round+' 轮观察';
  if(gold)gold.alt='金标准参照';
  body.innerHTML='<div class="wg-proof"><div class="wg-images"><figure></figure><figure></figure></div>'+
    '<div class="wg-proof-controls"><button class="btn" type="button" data-view>滑动对照</button>'+
    '<button class="btn" type="button" data-ref '+(gold?'':'disabled')+'>'+(gold?'看金标准':'无可比参照')+'</button>'+
    '<span>'+(data.evidence==='synthetic'?'合成图像':'无液观察')+' · 未核验物理效果</span></div></div>';
  const area=body.querySelector('.wg-images'),view=body.querySelector('[data-view]'),ref=body.querySelector('[data-ref]');
  let first=before,slide=false;
  const figure=image=>{
    const fig=document.createElement('figure'),label=document.createElement('figcaption');
    label.textContent=image.alt;
    fig.append(image,label);
    return fig;
  };
  function render(){
    view.textContent=slide?'并排对照':'滑动对照';
    if(gold)ref.textContent=first===gold?'看首轮基准':'看金标准';
    area.classList.toggle('wg-slide',slide);
    if(!slide)return area.replaceChildren(figure(first),figure(after));
    const frame=document.createElement('div'),pair=document.createElement('div');
    frame.className='wg-window';pair.className='wg-pair';
    frame.style.setProperty('--wg-ratio',String(first.naturalWidth/first.naturalHeight));
    pair.append(first,after);
    frame.append(pair);
    area.replaceChildren(frame);
    frame.insertAdjacentHTML('beforeend','<div class="wg-slide-control"><span>'+e(first.alt)+'</span>'+
      '<input aria-label="两帧分界" type="range" min="0" max="100" value="50"><span>'+e(after.alt)+'</span></div>');
    const slider=area.querySelector('input');
    slider.oninput=()=>area.style.setProperty('--wg-split',slider.value+'%');
    slider.oninput();
  }
  view.onclick=()=>{slide=!slide;render()};
  ref.onclick=()=>{first=first===before?gold:before;render()};
  render();
}
