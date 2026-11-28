// Image-pixel geometry only. View zoom/pan never participates in these functions.
export const cloneGeometry=value=>value==null?null:JSON.parse(JSON.stringify(value));
export const distance=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);

export function geometryBounds(geometry){
  if(!geometry)return null;
  if(geometry.shape==='circle')return {x:geometry.cx-geometry.r,y:geometry.cy-geometry.r,width:geometry.r*2,height:geometry.r*2};
  if(!geometry.points?.length)return null;
  const xs=geometry.points.map(p=>p[0]),ys=geometry.points.map(p=>p[1]);
  return {x:Math.min(...xs),y:Math.min(...ys),width:Math.max(...xs)-Math.min(...xs),height:Math.max(...ys)-Math.min(...ys)};
}

export function boxPoints(a,b){
  const x=Math.min(a[0],b[0]),y=Math.min(a[1],b[1]),right=Math.max(a[0],b[0]),bottom=Math.max(a[1],b[1]);
  return [[x,y],[right,y],[right,bottom],[x,bottom]];
}

export function areaPx(geometry){
  if(!geometry)return 0;
  if(geometry.shape==='circle')return Number.isFinite(geometry.r)&&geometry.r>0?Math.PI*geometry.r**2:0;
  const points=geometry.points||[];
  if(geometry.shape==='rect'||geometry.shape==='ellipse'){
    const b=geometryBounds(geometry);if(!b)return 0;
    return b.width*b.height*(geometry.shape==='ellipse'?Math.PI/4:1);
  }
  if(geometry.shape!=='polygon'||points.length<3)return 0;
  return Math.abs(points.reduce((sum,p,i)=>{const q=points[(i+1)%points.length];return sum+p[0]*q[1]-q[0]*p[1]},0))/2;
}

// Derived from the existing panorama coordinate map; this is a Mock scene scale,
// not a camera calibration or a measured physical area.
export function areaMm(geometry,panorama){
  const {width_px:w,height_px:h,range_mm:range}=panorama||{};
  if(!(w>0&&h>0&&range?.width>0&&range?.height>0))return null;
  return areaPx(geometry)*(range.width/w)*(range.height/h);
}

// A shoelace value is an ordinary region area only for a simple closed outline.
// Non-adjacent edges may neither cross nor touch/overlap. Adjacent edges share
// their one endpoint by definition and are excluded from the intersection scan.
export function isSimplePolygon(points){
  if(!Array.isArray(points)||points.length<3||!points.every(p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite)))return false;
  const epsilon=1e-8;
  const cross=(a,b,c)=>(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
  const on=(a,b,p)=>Math.abs(cross(a,b,p))<=epsilon&&p[0]>=Math.min(a[0],b[0])-epsilon&&p[0]<=Math.max(a[0],b[0])+epsilon&&p[1]>=Math.min(a[1],b[1])-epsilon&&p[1]<=Math.max(a[1],b[1])+epsilon;
  const intersects=(a,b,c,d)=>{
    const abC=cross(a,b,c),abD=cross(a,b,d),cdA=cross(c,d,a),cdB=cross(c,d,b);
    return ((abC>epsilon&&abD< -epsilon||abC< -epsilon&&abD>epsilon)&&(cdA>epsilon&&cdB< -epsilon||cdA< -epsilon&&cdB>epsilon))||on(a,b,c)||on(a,b,d)||on(c,d,a)||on(c,d,b);
  };
  for(let i=0;i<points.length;i++){
    const a=points[i],b=points[(i+1)%points.length];if(distance(a,b)<=epsilon)return false;
    for(let j=i+1;j<points.length;j++){
      if(j===i+1||i===0&&j===points.length-1)continue;
      if(intersects(a,b,points[j],points[(j+1)%points.length]))return false;
    }
  }
  return true;
}

export function geometryFromTarget(target){
  if(!target)return null;
  if((target.shape==='circle'||!target.shape)&&[target.cx,target.cy,target.r].every(Number.isFinite)&&target.r>0)
    return {shape:'circle',cx:target.cx,cy:target.cy,r:target.r};
  if(['rect','ellipse','polygon'].includes(target.shape)&&target.points?.length)
    return {shape:target.shape,points:cloneGeometry(target.points)};
  // Legacy targets recorded only a scripted area and gx/gy. Neither implies a
  // measured radius; an explicit redraw is required to create real geometry.
  return null;
}

export function createDraft(target=null){
  const geometry=geometryFromTarget(target),openPoints=[];
  return {targetId:target?.id||null,geometry,openPoints,initial:JSON.stringify({geometry,openPoints}),
    legacy:!!target&&!geometry,tool:geometry?'edit':'polygon',history:[],future:[],view:null,saving:false};
}

export const draftDirty=draft=>!!draft&&JSON.stringify({geometry:draft.geometry,openPoints:draft.openPoints})!==draft.initial;

function segmentDistance(p,a,b){
  const dx=b[0]-a[0],dy=b[1]-a[1],length=dx*dx+dy*dy;
  const t=length?Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/length)):0;
  return distance(p,[a[0]+t*dx,a[1]+t*dy]);
}

function douglasPeucker(points,epsilon){
  if(points.length<=2)return points.slice();
  const keep=new Set([0,points.length-1]),stack=[[0,points.length-1]];
  while(stack.length){
    const [start,end]=stack.pop();let furthest=-1,max=epsilon;
    for(let i=start+1;i<end;i++){const d=segmentDistance(points[i],points[start],points[end]);if(d>max){max=d;furthest=i}}
    if(furthest!==-1){keep.add(furthest);stack.push([start,furthest],[furthest,end])}
  }
  return [...keep].sort((a,b)=>a-b).map(i=>points[i]);
}

export function simplifyFreehand(input,epsilon=2.2,maxVertices=48){
  if(!Number.isFinite(epsilon)||epsilon<=0||!Number.isInteger(maxVertices)||maxVertices<3)
    throw new RangeError('Simplification requires a positive epsilon and at least three vertices');
  const points=input.filter((p,i)=>!i||distance(p,input[i-1])>.01).map(p=>p.slice());
  if(points.length<3)return points;
  if(distance(points[0],points.at(-1))<.01)points.pop();
  const closed=[...points,points[0]];
  let result=douglasPeucker(closed,epsilon).slice(0,-1);
  // The specified 2.2 image-pixel simplification is performed first. If a very
  // detailed contour still exceeds the touch-editing budget, raise epsilon
  // deterministically until the same simplifier meets the 48-vertex cap.
  let threshold=epsilon;
  while(result.length>maxVertices){threshold*=1.15;result=douglasPeucker(closed,threshold).slice(0,-1)}
  if(result.length<3)result=[points[0],points[Math.floor(points.length/3)],points[Math.floor(points.length*2/3)]];
  return result;
}

export function containsPoint(geometry,p){
  if(!geometry)return false;
  if(geometry.shape==='circle')return distance(p,[geometry.cx,geometry.cy])<=geometry.r;
  const b=geometryBounds(geometry);if(!b||!b.width||!b.height)return false;
  if(geometry.shape==='rect')return p[0]>=b.x&&p[0]<=b.x+b.width&&p[1]>=b.y&&p[1]<=b.y+b.height;
  if(geometry.shape==='ellipse')return ((p[0]-b.x-b.width/2)/(b.width/2))**2+((p[1]-b.y-b.height/2)/(b.height/2))**2<=1;
  let inside=false;const points=geometry.points;
  for(let i=0,j=points.length-1;i<points.length;j=i++){
    const a=points[i],b=points[j];
    if((a[1]>p[1])!==(b[1]>p[1])&&p[0]<(b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1])+a[0])inside=!inside;
  }
  return inside;
}

export function translateGeometry(geometry,dx,dy){
  const result=cloneGeometry(geometry);
  if(result.shape==='circle'){result.cx+=dx;result.cy+=dy}
  else result.points=result.points.map(([x,y])=>[x+dx,y+dy]);
  return result;
}
