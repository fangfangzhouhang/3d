import {View,button,escape as e} from './components.js';
import {flowHTML} from './flow.js';
import {geometryNode,latestTarget} from './target-shapes.js';
import {geometryFromTarget,geometryBounds,areaPx} from './shape-geometry.js';

const fmt=n=>n!==null&&n!==undefined&&Number.isFinite(Number(n))?Number(n).toFixed(2):'—';
const sign=n=>(Number(n)>0?'+':'')+fmt(n);

// The retained portion is a vertical half-plane intersection with the original
// outline. Solve its area, rather than scaling a circle about an arbitrary point
// (which could leave a concave polygon). This is a synthetic illustration only.
export function residualCutX(g,ratio){
 const b=geometryBounds(g);ratio=Math.max(0,Math.min(1,ratio));
 if(!b)return 0;if(ratio===0)return b.x;if(ratio===1)return b.x+b.width;
 const fraction=x=>{
  if(g.shape==='circle'||g.shape==='ellipse'){
   const u=Math.max(-1,Math.min(1,(x-b.x)/b.width*2-1));
   return (u*Math.sqrt(1-u*u)+Math.asin(u)+Math.PI/2)/Math.PI;
  }
  if(g.shape==='rect')return (x-b.x)/b.width;
  const points=g.points,out=[];
  for(let i=0;i<points.length;i++){
   const a=points[i],c=points[(i+1)%points.length],inside=a[0]<=x,next=c[0]<=x;
   if(inside)out.push(a);
   if(inside!==next){const t=(x-a[0])/(c[0]-a[0]);out.push([x,a[1]+t*(c[1]-a[1])])}
  }
  return areaPx({shape:'polygon',points:out})/areaPx(g);
 };
 let low=b.x,high=b.x+b.width;
 for(let i=0;i<45;i++){const mid=(low+high)/2;if(fraction(mid)<ratio)low=mid;else high=mid}
 return (low+high)/2;
}

function sceneGeometry(t,p){
 const g=geometryFromTarget(t);if(g)return g;
 const x=Number(t.gx)/p.range_mm.width*p.width_px,y=Number(t.gy)/p.range_mm.height*p.height_px;
 // Same illustrative footprint as the old panorama, never saved as geometry.
 return {shape:'ellipse',points:[[x-19,y-13],[x+19,y-13],[x+19,y+13],[x-19,y+13]]};
}

export function targetCropSVG(t,s,entry,{nozzle=false,key='latest'}={}){
 const p=s.panorama||{width_px:1200,height_px:800,range_mm:{width:30,height:20}},g=sceneGeometry(t,p),b=geometryBounds(g);
 const pad=Math.max(38,Math.max(b.width,b.height)*.25),crop={x:b.x-pad,y:b.y-pad,width:b.width+2*pad,height:b.height+2*pad};
 const ratio=Math.max(0,Math.min(1,Number(entry?.area_after??t.area_before)/Number(t.area_before||1))),cut=residualCutX(g,ratio);
 const id='crop-'+t.id+'-'+key,passed=entry?.passed===true,color=passed?'#58d6a0':entry?.kind==='initial'?'#efa445':'#ff777b';
 let cross='';
 if(nozzle&&s.treatment?.nozzle_mm){const n=s.treatment.nozzle_mm,nx=n.x/p.range_mm.width*p.width_px,ny=n.y/p.range_mm.height*p.height_px;
  cross='<g class="nozzle-cross" data-nozzle-x="'+e(n.x)+'" data-nozzle-y="'+e(n.y)+'"><path d="M '+(nx-8)+' '+ny+' h 16 M '+nx+' '+(ny-8)+' v 16"/><circle cx="'+nx+'" cy="'+ny+'" r="3"/></g>';
 }
 return '<svg class="target-crop" viewBox="'+[crop.x,crop.y,crop.width,crop.height].join(' ')+'" role="img" aria-label="MOCK '+e(t.id)+' 面积重建裁切" data-residual-ratio="'+ratio+'" data-cut-x="'+cut+'"><defs><clipPath id="'+id+'">'+geometryNode(g)+'</clipPath></defs><rect x="'+crop.x+'" y="'+crop.y+'" width="'+crop.width+'" height="'+crop.height+'" fill="#818b93"/><g opacity=".22" stroke="#34414b" stroke-width="2">'+[0,1,2,3,4,5,6,7,8].map(i=>'<path d="M '+(crop.x+i*crop.width/8)+' '+crop.y+' v '+crop.height+'"/>').join('')+'</g><g clip-path="url(#'+id+')"><rect class="residual-region" x="'+b.x+'" y="'+b.y+'" width="'+Math.max(0,cut-b.x)+'" height="'+b.height+'" fill="#343c42"/></g>'+geometryNode(g,'fill="none" stroke="'+color+'" stroke-width="1.6" vector-effect="non-scaling-stroke"')+cross+'</svg>';
}

export function treatmentHTML(s,{treatmentHistory=null}={}){
 const a=s.treatment||{},targets=s.targets||[],t=targets.find(t=>t.id===a.target_id)||targets.find(t=>t.id===s.selected)||targets[0],disabled=!!s.busy||!!s.stopped;
 const list=targets.map(target=>{const latest=latestTarget(target,s),initial=latest?.kind==='initial',shots=(target.history||[]).filter(x=>x.source==='处理台点喷').length,chosen=target===t;return '<button class="treatment-target-row '+(chosen?'selected':'')+'" data-action="treatment.select" data-args="'+e(JSON.stringify({id:target.id}))+'" aria-pressed="'+chosen+'" '+(disabled?'disabled':'')+'><strong>'+e(target.id)+'</strong><span>'+fmt(latest?.area_after??target.area_before)+'<small>残留</small></span><span class="'+(latest?.passed?'cleared':'residual')+'">'+(!target.included?'已排除':initial?'未判定':latest?.passed?'达标':'仍残留')+'</span><span>'+shots+'<small>点喷次数</small></span></button>'}).join('');
 const h=t?.history||[],latest=t?latestTarget(t,s):null,selected=treatmentHistory===null?latest:h.find(x=>x.sequence===treatmentHistory)||latest;
 const detail=t?'<section class="card treatment-summary"><div class="row"><h2>'+e(t.id)+' · 选中污渍</h2><strong class="treatment-verdict '+(latest?.passed?'cleared':'residual')+'">'+(latest?.kind==='initial'?'未判定':latest?.passed?'✓ 已达标':'! 仍残留')+'</strong></div><div class="treatment-summary-main">'+(s.panorama?targetCropSVG(t,s,selected,{key:'selected'}):'')+'<div class="stack"><p class="treatment-summary-reading">残留 <strong>'+fmt(latest?.area_after??t.area_before)+'</strong><br>清洗率 <strong>'+fmt(latest?.rate)+'%</strong></p><p>最新来源：'+e(latest?.source||'脚本轮次')+'</p><p class="treatment-distance">当前偏差 <b>'+fmt(a.distance_mm)+'</b> mm</p><p class="treatment-offset">喷点偏移 ΔX '+(a.nozzle_mm?sign(a.nozzle_mm.x-a.reference_mm.x):'—')+' · ΔY '+(a.nozzle_mm?sign(a.nozzle_mm.y-a.reference_mm.y):'—')+' mm</p>'+button('滑动微调 →','slide.open',{id:t.id},'primary slide-launch',disabled)+'<small>点喷和单污渍复检在微调页进行。</small></div></div><p class="muted">MOCK 面积重建 · 未接实机；位置来自脉冲账本估算，不代表真实效果。</p></section><section class="card treatment-history"><h2>该污渍历史</h2><div class="treatment-history-picker" aria-label="查看历次状态">'+button('最新','treatment.history',{},treatmentHistory===null?'selected':'')+h.filter(x=>x.kind!=='initial').map(x=>button('第 '+x.round+' 轮 · '+x.source+' #'+x.sequence,'treatment.history',{sequence:x.sequence},x===selected?'selected':'')).join('')+'</div><table><thead><tr><th>轮次</th><th>残留面积</th><th>清洗率</th><th>判定</th><th>来源</th></tr></thead><tbody>'+h.map(x=>'<tr data-history-sequence="'+e(x.sequence)+'"><td>'+e(x.round)+'</td><td>'+fmt(x.area_after)+'</td><td>'+fmt(x.rate)+'%</td><td class="'+(x.passed?'cleared':'residual')+'">'+(x.kind==='initial'?'未判定':x.passed?'达标':'未达标')+'</td><td>'+e(x.source)+'</td></tr>').join('')+'</tbody></table></section>':'<section class="card empty"><h2>尚无污渍</h2><p>扫描后可按编号进入滑动微调。</p>'+button('返回工作页','nav',{id:'work'})+'</section>';
 return '<section class="treatment-view">'+flowHTML(s,{step:4})+'<div class="loop-modebar treatment-modebar">'+button('← 返回来源页','treatment.back',{},'text-button')+'<strong>单目标处理台</strong><span class="tag">MOCK · 未接实机</span></div><div class="treatment-main"><section class="card treatment-list"><div class="row"><h2>污渍清单</h2><span class="muted">'+targets.length+' 个目标</span></div><div class="treatment-list-head"><span>编号</span><span>残留</span><span>状态</span><span>点喷次数</span></div><div class="treatment-target-list">'+(list||'<p class="muted">尚无检测结果</p>')+'</div><p class="muted">选择污渍后查看最新桥端读数、来源和完整历史；微调仅按编号进入。</p></section><aside class="treatment-console" data-treatment-id="'+e(t?.id||'')+'">'+detail+'</aside></div></section>';
}

class Treatment extends View{
 render(){this.innerHTML=treatmentHTML(this.data.state||{},this.data)}
}
customElements.define('mcv-treatment',Treatment);
