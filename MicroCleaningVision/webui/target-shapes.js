import {escape as e} from './components.js';
import {areaMm,geometryBounds,geometryFromTarget} from './shape-geometry.js';

export function latestTarget(target,state={}){
  return target?.latest||target?.history?.at(-1)||(state.recheck?.per_target||[]).find(row=>row.id===target?.id)||target?.verdicts?.at(-1)||null;
}

export function targetJudgment(target,state={}){
  const latest=latestTarget(target,state);
  return latest&&latest.kind!=='initial'&&latest.round!==0&&typeof latest.passed==='boolean'?latest:null;
}

export function geometryNode(geometry,attrs=''){
  if(!geometry)return '';
  const attributes=' data-shape="'+e(geometry.shape)+'" '+attrs;
  if(geometry.shape==='circle')return '<circle cx="'+e(geometry.cx)+'" cy="'+e(geometry.cy)+'" r="'+e(geometry.r)+'"'+attributes+'/>';
  const bounds=geometryBounds(geometry);if(!bounds)return '';
  if(geometry.shape==='rect')return '<rect x="'+e(bounds.x)+'" y="'+e(bounds.y)+'" width="'+e(bounds.width)+'" height="'+e(bounds.height)+'"'+attributes+'/>';
  if(geometry.shape==='ellipse')return '<ellipse cx="'+e(bounds.x+bounds.width/2)+'" cy="'+e(bounds.y+bounds.height/2)+'" rx="'+e(bounds.width/2)+'" ry="'+e(bounds.height/2)+'"'+attributes+'/>';
  return '<polygon points="'+geometry.points.map(point=>point.map(e).join(',')).join(' ')+'"'+attributes+'/>';
}

function visibleTargets(state,decision){
  return (state.targets||[]).filter(target=>!decision||(state.recheck?.included_ids||[]).includes(target.id));
}

export function shapeOverlay(state,{decision=false,context='panorama'}={}){
  const panorama=state.panorama||{},width=panorama.width_px,height=panorama.height_px;
  if(!(width>0&&height>0))return '';
  const shapes=visibleTargets(state,decision).map(target=>{
    const geometry=geometryFromTarget(target);if(!geometry)return '';
    const bounds=geometryBounds(geometry),result=targetJudgment(target,state),selected=state.selected===target.id;
    const tone=result?(result.passed?'cleared':'residual'):'unjudged';
    const area=areaMm(geometry,panorama),args=e(JSON.stringify({id:target.id}));
    const x=Math.min(width-8,Math.max(8,bounds.x)),y=Math.max(24,bounds.y-12);
    const suffix=selected&&area!==null?' · '+area.toFixed(3)+' mm²':'';
    const label=target.id+suffix;
    // Anchor to the inside of the panorama at its right edge. The contour
    // remains in the original image coordinates even in the report thumbnail.
    const anchor=context==='review'&&x>width*.67?'end':'start';
    return '<g class="d8-target-shape '+tone+(selected?' selected':'')+(target.included?'':' excluded')+'" role="button" tabindex="'+(state.busy?-1:0)+'" aria-disabled="'+!!state.busy+'" aria-pressed="'+selected+'" aria-label="'+e(label+' '+(result?(result.passed?'达标':'未达标'):'未判定'))+'" data-target-id="'+e(target.id)+'" data-action="target.select" data-args="'+args+'">'+
      geometryNode(geometry,'class="d8-underlay" aria-hidden="true" pointer-events="none" vector-effect="non-scaling-stroke"')+
      geometryNode(geometry,'class="d8-contour" vector-effect="non-scaling-stroke"')+
      '<text class="d8-shape-label" x="'+x+'" y="'+y+'" text-anchor="'+anchor+'"'+(suffix?' data-shape-area="'+e(area)+'"':'')+'>'+e(target.id)+(suffix?'<tspan>'+e(suffix)+'</tspan>':'')+'</text>'+
      (result?'<g class="d8-verdict-badge" aria-hidden="true" transform="translate('+Math.min(width-16,bounds.x+bounds.width+8)+' '+Math.max(16,bounds.y)+')"><circle r="13"/><text text-anchor="middle" dominant-baseline="central">'+(result.passed?'✓':'!')+'</text></g>':'')+'</g>';
  }).join('');
  return shapes?'<svg class="d8-shape-overlay" data-shape-context="'+e(context)+'" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 '+width+' '+height+'" preserveAspectRatio="none" aria-label="目标真实轮廓">'+shapes+'</svg>':'';
}

export function legacyMarkersHTML(state,{decision=false,context='panorama'}={}){
  const panorama=state.panorama||{},range=panorama.range_mm||{};
  return visibleTargets(state,decision).filter(target=>!geometryFromTarget(target)).map(target=>{
    const result=targetJudgment(target,state),passed=result?.passed===true;
    const classes=[context==='work'?'marker':'panorama-target',target.included?'':'excluded',target.source==='manual'?'manual':'',state.selected===target.id?'selected':'',result?(passed?'cleared':'residual'):'', 'd8-legacy-marker'].filter(Boolean).join(' ');
    const x=range.width&&Number.isFinite(Number(target.gx))?Number(target.gx)/range.width*100:Number(target.x),y=range.height&&Number.isFinite(Number(target.gy))?Number(target.gy)/range.height*100:Number(target.y);
    return '<button class="'+classes+'" data-target-id="'+e(target.id)+'" data-action="target.select" data-args="'+e(JSON.stringify({id:target.id}))+'" style="left:'+x+'%;top:'+y+'%" aria-label="'+e('查看目标 '+target.id+' '+(result?(passed?'达标':'未达标'):'未判定'))+'" '+(state.busy?'disabled':'')+'>'+e(target.id)+(result?'<span class="verdict-badge" aria-hidden="true">'+(passed?'✓':'!')+'</span>':'')+'</button>';
  }).join('');
}

export function workTargetMarkers(state){
  return shapeOverlay(state,{context:'work'})+legacyMarkersHTML(state,{context:'work'});
}
