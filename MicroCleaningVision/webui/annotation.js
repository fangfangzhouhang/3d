import {View,button,escape as e} from './components.js';
import {rollNumber,motionDuration,setPendingButton,stopNumberAnimations} from './motion.js';
import {areaPx,areaMm,boxPoints,cloneGeometry,containsPoint,createDraft,distance,draftDirty,geometryBounds,geometryFromTarget,isSimplePolygon,simplifyFreehand,translateGeometry} from './shape-geometry.js';
export {createDraft,draftDirty};

const tools=[['circle','点选圆'],['rect','矩形'],['ellipse','椭圆'],['polygon','多边形'],['freehand','自由描边'],['edit','改点']];
const localButton=(label,action,args={},variant='',disabled=false)=>button(label,action,args,variant,disabled).replace('data-action=','data-editor-action=');
const clamp=(v,min,max)=>Math.max(min,Math.min(max,v));
const snapshot=d=>cloneGeometry({geometry:d.geometry,openPoints:d.openPoints,tool:d.tool});
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);

// One component edits one draft. The shell owns this draft across SSE updates and
// owns the save/cancel boundary; pointer transforms remain local view state.
export class Annotation extends View{
  get editor(){return this.data.editor}
  connectedCallback(){this.render()}
  disconnectedCallback(){
    this.abortGesture();this.resizeObserver?.disconnect();this.numberCancel?.();stopNumberAnimations(this);
    window.removeEventListener('blur',this.onBlur);document.removeEventListener('visibilitychange',this.onVisibility);
  }
  render(){
    if(!this.isConnected)return;
    if(!this._data?.editor)this._data={...this.data,editor:createDraft()};
    if(this.canvas){this.updateState(this.data.state);return}
    const draft=this.editor;
    const real=this.data.state?.panorama?.evidence==='real_scan';
    this.innerHTML='<section class="loop-view annotation-view" aria-label="补标形状编辑器">'+
      '<div class="loop-modebar annotation-modebar">'+localButton('← 全图审核','cancel',{},'text-button')+
      '<div class="annotation-heading"><strong>'+(draft.targetId?'改形状 · '+e(draft.targetId):'补标 · 新建轮廓')+'</strong>'+
      '<small class="annotation-empty" data-editor-empty>'+(draft.legacy?'未记录轮廓，请重新描画。取消会保留原目标。':'只圈未固化区域，避开已固化结构。')+'</small></div>'+
      '<div class="annotation-zoom" role="group" aria-label="画布缩放">'+localButton('−','zoom-out')+'<span data-editor-zoom>100%</span>'+localButton('＋','zoom-in')+localButton('全图','fit')+'</div>'+
      '<div class="annotation-summary"><div class="annotation-reading"><small>当前面积</small><strong data-editor-area data-roll-decimals="3">0.000</strong><span>mm²</span></div>'+
      '<div class="annotation-canvas-caption"><span>'+(real?'相机拼接原图':'合成拼接原图')+'</span><span>双指平移 / 缩放 · 改点时拖空白平移</span></div></div></div>'+
      '<div class="annotation-main"><aside class="card annotation-toolbar" aria-label="轮廓工具"><small class="muted">轮廓工具</small>'+
      tools.map(([tool,label])=>localButton(label,'tool',{tool})).join('')+
      '<div class="annotation-history">'+localButton('撤销','undo')+localButton('重做','redo')+'</div>'+
      localButton('闭合图形','close',{},'primary')+
      '<p class="annotation-tool-hint muted">拖顶点改形状，点边中点加点<br>长按顶点删点</p></aside>'+
      '<div class="annotation-viewport"><canvas data-editor-canvas tabindex="0" role="application" aria-label="补标形状画布，图像像素坐标"></canvas>'+
      '<canvas class="annotation-lens" data-editor-lens aria-hidden="true" hidden></canvas></div></div>'+
      '<div class="loop-actionbar annotation-actionbar"><p data-editor-status role="status"></p><span class="grow"></span>'+localButton('取消','cancel')+localButton('完成 → 全图审核','save',{},'primary',true)+'</div></section>';
    this.canvas=this.querySelector('[data-editor-canvas]');this.lens=this.querySelector('[data-editor-lens]');
    this.viewport=this.querySelector('.annotation-viewport');this.pointers=new Map();
    this.addEventListener('click',event=>this.action(event));
    this.canvas.addEventListener('pointerdown',event=>this.pointerDown(event));
    this.canvas.addEventListener('pointermove',event=>this.pointerMove(event));
    this.canvas.addEventListener('pointerup',event=>this.pointerUp(event));
    this.canvas.addEventListener('pointercancel',()=>{this.abortGesture();this.pointers.clear();this.pinching=false});
    this.canvas.addEventListener('lostpointercapture',event=>{if(this.gesture?.pointerId===event.pointerId)this.abortGesture()});
    this.canvas.addEventListener('wheel',event=>{event.preventDefault();if(!this.blocked())this.zoom(Math.exp(-event.deltaY*.0015),this.localPoint(event))},{passive:false});
    this.canvas.addEventListener('keydown',event=>{
      if((event.ctrlKey||event.metaKey)&&['z','y'].includes(event.key.toLowerCase())){
        event.preventDefault();event.stopPropagation();this.history(event.key.toLowerCase()==='y'||event.shiftKey?'redo':'undo');
      }else if(event.key==='Enter'&&this.editor.openPoints.length>=3){event.preventDefault();this.closePolygon()}
    });
    this.onBlur=()=>{this.abortGesture();this.pointers.clear();this.pinching=false};
    this.onVisibility=()=>{if(document.hidden)this.onBlur()};
    window.addEventListener('blur',this.onBlur);document.addEventListener('visibilitychange',this.onVisibility);
    this.resizeObserver=new ResizeObserver(()=>this.resize());this.resizeObserver.observe(this.viewport);
    this.palette={};const style=getComputedStyle(this);
    for(const token of ['bg','card','ink','muted','ok','near'])this.palette[token]=style.getPropertyValue('--'+token).trim();
    this.canvasFont=style.fontFamily;
    this.loadImage();this.resize();this.refresh();
  }
  updateState(state){
    this._data={...this.data,state};
    if(!this.canvas)return;
    if(this.blocked())this.abortGesture();
    this.loadImage();this.refresh();
  }
  blocked(){const s=this.data.state;return this.editor?.saving||this.imageFailed||!this.image?.complete||!this.image?.naturalWidth||!s?.panorama||s.phase!=='review'||s.busy||s.stopped||!!s.confirmation}
  loadImage(){
    const source=this.data.state?.panorama?.frame;if(!source||this.imageSource===source)return;
    this.imageSource=source;const image=new Image();this.image=image;
    image.onload=()=>{if(this.image===image)this.refresh()};image.onerror=()=>{if(this.image===image){this.imageFailed=true;this.refresh()}};
    this.imageFailed=false;image.src=source;
  }
  dimensions(){const p=this.data.state?.panorama||{};return {width:p.width_px||this.image?.naturalWidth||0,height:p.height_px||this.image?.naturalHeight||0}}
  resize(){
    if(!this.canvas)return;
    const r=this.viewport.getBoundingClientRect();if(!r.width||!r.height)return;
    const previous=this.size,view=this.editor.view;
    this.size={width:r.width,height:r.height};const dpr=devicePixelRatio||1;
    this.canvas.width=Math.round(r.width*dpr);this.canvas.height=Math.round(r.height*dpr);
    // Preserve the image point at the viewport centre and the zoom relative
    // to a fitted image. Draft points stay in their original pixel space.
    if(view&&previous&&!this.gesture&&(previous.width!==r.width||previous.height!==r.height)){
      const {width,height}=this.dimensions();
      const fit=size=>Math.min((size.width-40)/width,(size.height-40)/height);
      if(width&&height&&fit(previous)>0&&fit(this.size)>0){
        const ratio=fit(this.size)/fit(previous);
        this.editor.view={scale:view.scale*ratio,x:r.width/2+(view.x-previous.width/2)*ratio,
          y:r.height/2+(view.y-previous.height/2)*ratio};
      }
    }
    if(!this.editor.view)this.fit();else this.draw();
  }
  fit(){
    const {width,height}=this.dimensions();if(!this.size||!width||!height)return;
    const scale=Math.min((this.size.width-40)/width,(this.size.height-40)/height);
    this.editor.view={scale,x:(this.size.width-width*scale)/2,y:(this.size.height-height*scale)/2};this.draw();
  }
  zoom(factor,anchor=[this.size.width/2,this.size.height/2]){
    if(!this.editor.view)return;
    const v=this.editor.view,{width,height}=this.dimensions(),fit=Math.min((this.size.width-40)/width,(this.size.height-40)/height);
    const scale=clamp(v.scale*factor,fit*.5,fit*20),ratio=scale/v.scale;
    this.editor.view={scale,x:anchor[0]-(anchor[0]-v.x)*ratio,y:anchor[1]-(anchor[1]-v.y)*ratio};this.draw();
  }
  localPoint(event){const r=this.canvas.getBoundingClientRect();return [event.clientX-r.left,event.clientY-r.top]}
  imagePoint(local,bounded=true){
    const v=this.editor.view,{width,height}=this.dimensions();const p=[(local[0]-v.x)/v.scale,(local[1]-v.y)/v.scale];
    return bounded?[clamp(p[0],0,width),clamp(p[1],0,height)]:p;
  }
  imageToClient(point){const r=this.canvas.getBoundingClientRect(),v=this.editor.view;return {x:r.left+v.x+point[0]*v.scale,y:r.top+v.y+point[1]*v.scale}}
  getGeometry(){
    const geometry=this.editor?.geometry;
    if(this.editor?.openPoints.length||areaPx(geometry)<=0||geometry?.shape==='polygon'&&!isSimplePolygon(geometry.points))return null;
    return cloneGeometry(geometry);
  }
  getDraftGeometry(){
    if(this.gesture?.kind==='freehand')return {shape:'polygon',points:cloneGeometry(this.gesture.raw)};
    return this.editor?.openPoints.length?{shape:'polygon',points:cloneGeometry(this.editor.openPoints)}:cloneGeometry(this.editor?.geometry);
  }
  getHandles(){
    const geometry=this.editor?.geometry;if(!geometry||this.editor.tool!=='edit')return [];
    if(geometry.shape==='circle')return [{kind:'center',index:0,x:geometry.cx,y:geometry.cy},{kind:'radius',index:1,x:geometry.cx+geometry.r,y:geometry.cy}];
    const handles=geometry.points.map(([x,y],index)=>({kind:geometry.shape==='polygon'?'vertex':'corner',index,x,y}));
    if(geometry.shape==='polygon')geometry.points.forEach((p,index)=>{const q=geometry.points[(index+1)%geometry.points.length];handles.push({kind:'midpoint',index,x:(p[0]+q[0])/2,y:(p[1]+q[1])/2})});
    return handles;
  }
  restore(before){Object.assign(this.editor,cloneGeometry(before))}
  record(before){
    if(same(snapshot(this.editor),before))return;
    this.editor.history.push(before);if(this.editor.history.length>100)this.editor.history.shift();this.editor.future=[];
  }
  history(direction){
    if(this.blocked()||this.gesture)return;
    const from=direction==='undo'?this.editor.history:this.editor.future,to=direction==='undo'?this.editor.future:this.editor.history;
    if(from.length){to.push(snapshot(this.editor));this.restore(from.pop());this.refresh()}
  }
  closePolygon(){
    if(this.blocked()||this.gesture||this.editor.openPoints.length<3)return;
    const before=snapshot(this.editor);this.editor.geometry={shape:'polygon',points:cloneGeometry(this.editor.openPoints)};
    this.editor.openPoints=[];this.editor.tool='edit';this.record(before);this.refresh();
  }
  setSaving(saving){
    this.editor.saving=!!saving;setPendingButton(this.querySelector('[data-editor-action="save"]'),!!saving);this.refresh();
  }
  action(event){
    const node=event.target.closest('[data-editor-action]');if(!node||node.disabled)return;
    event.stopPropagation();const action=node.dataset.editorAction,args=JSON.parse(node.dataset.args||'{}');
    if(action==='cancel'){this.dispatchEvent(new CustomEvent('annotation-cancel',{bubbles:true}));return}
    if(this.blocked()||this.gesture)return;
    if(action==='tool'){
      if(this.editor.openPoints.length){const before=snapshot(this.editor);this.editor.openPoints=[];this.record(before)}
      this.editor.tool=args.tool;this.refresh();
    }else if(action==='undo'||action==='redo')this.history(action);
    else if(action==='close')this.closePolygon();
    else if(action==='fit')this.fit();
    else if(action==='zoom-in'||action==='zoom-out')this.zoom(action==='zoom-in'?1.3:1/1.3);
    else if(action==='save'){
      const geometry=this.getGeometry();if(geometry)this.dispatchEvent(new CustomEvent('annotation-save',{bubbles:true,detail:{geometry,targetId:this.editor.targetId,source:node}}));
    }
  }
  pointerDown(event){
    if(event.button!==0||this.blocked()||!this.editor.view)return;
    event.preventDefault();this.canvas.focus({preventScroll:true});const local=this.localPoint(event);
    this.pointers.set(event.pointerId,local);this.canvas.setPointerCapture(event.pointerId);
    if(this.pointers.size>=2){
      this.abortGesture();this.pinching=true;const [a,b]=[...this.pointers.values()];
      this.pinch={distance:distance(a,b),mid:[(a[0]+b[0])/2,(a[1]+b[1])/2],view:{...this.editor.view}};return;
    }
    if(this.pinching)return;
    const point=this.imagePoint(local),before=snapshot(this.editor),tool=this.editor.tool;
    const gesture={pointerId:event.pointerId,start:point,startLocal:local,before,kind:tool,moved:false};this.gesture=gesture;
    if(tool==='polygon'){
      const points=this.editor.openPoints;
      if(points.length>=3&&distance(point,points[0])<=22/this.editor.view.scale){
        this.editor.geometry={shape:'polygon',points:cloneGeometry(points)};this.editor.openPoints=[];this.editor.tool='edit';gesture.kind='close';
      }else{
        if(points.length>=256){this.gesture=null;return}
        if(!points.length)this.editor.geometry=null;
        this.editor.openPoints.push(point);gesture.index=this.editor.openPoints.length-1;
      }
      this.showLens(local,point);
    }else if(tool==='freehand'){
      this.editor.geometry=null;this.editor.openPoints=[];gesture.raw=[point];this.showLens(local,point);
    }else if(['circle','rect','ellipse'].includes(tool)){
      this.editor.openPoints=[];this.editor.geometry=tool==='circle'?{shape:'circle',cx:point[0],cy:point[1],r:0}:{shape:tool,points:boxPoints(point,point)};
    }else if(tool==='edit'){
      const nearby=this.getHandles().map(h=>({...h,distance:distance(point,[h.x,h.y])*this.editor.view.scale}))
        .filter(h=>h.distance<=(h.kind==='midpoint'?17:26)).sort((a,b)=>a.distance-b.distance);
      const handle=nearby[0];
      if(handle){
        Object.assign(gesture,{kind:'handle',handle,offset:[handle.x-point[0],handle.y-point[1]]});
        if(handle.kind==='midpoint'){
          this.editor.geometry.points.splice(handle.index+1,0,[handle.x,handle.y]);
          gesture.handle={kind:'vertex',index:handle.index+1,x:handle.x,y:handle.y};gesture.added=true;
        }else if(handle.kind==='vertex'&&this.editor.geometry.points.length>3){
          this.deleteTimer=setTimeout(()=>{
            if(this.gesture!==gesture||gesture.moved)return;
            this.editor.geometry.points.splice(handle.index,1);gesture.deleted=true;this.hideLens();this.refresh();
          },620);
        }
        this.showLens(local,[handle.x,handle.y]);
      }else if(containsPoint(this.editor.geometry,point)){gesture.kind='translate'}
      else{gesture.kind='pan';gesture.view={...this.editor.view}}
    }
    this.refresh();
  }
  pointerMove(event){
    if(!this.pointers.has(event.pointerId))return;
    event.preventDefault();const local=this.localPoint(event);this.pointers.set(event.pointerId,local);
    if(this.pinching){
      if(this.pointers.size<2||!this.pinch)return;
      const [a,b]=[...this.pointers.values()],mid=[(a[0]+b[0])/2,(a[1]+b[1])/2],old=this.pinch;
      this.editor.view={...old.view};this.zoom(old.distance?distance(a,b)/old.distance:1,old.mid);
      this.editor.view.x+=mid[0]-old.mid[0];this.editor.view.y+=mid[1]-old.mid[1];this.draw();return;
    }
    const gesture=this.gesture;if(!gesture||gesture.pointerId!==event.pointerId||gesture.deleted)return;
    const point=this.imagePoint(local),movement=distance(local,gesture.startLocal);
    if(movement>8){gesture.moved=true;clearTimeout(this.deleteTimer)}
    if(gesture.kind==='pan'){
      this.editor.view={...gesture.view,x:gesture.view.x+local[0]-gesture.startLocal[0],y:gesture.view.y+local[1]-gesture.startLocal[1]};
    }else if(gesture.kind==='polygon'){
      this.editor.openPoints[gesture.index]=point;this.showLens(local,point);
    }else if(gesture.kind==='circle'){
      const {width,height}=this.dimensions(),[cx,cy]=gesture.start;
      this.editor.geometry.r=Math.min(distance(point,gesture.start),cx,cy,width-cx,height-cy);
    }else if(['rect','ellipse'].includes(gesture.kind))this.editor.geometry.points=boxPoints(gesture.start,point);
    else if(gesture.kind==='freehand'){
      if(distance(point,gesture.raw.at(-1))>=.6){gesture.raw.push(point);if(gesture.raw.length>4096)gesture.raw=gesture.raw.filter((_,i)=>i%2===0)}
      this.showLens(local,point);
    }else if(gesture.kind==='translate'){
      const b=geometryBounds(gesture.before.geometry),{width,height}=this.dimensions();
      const dx=clamp(point[0]-gesture.start[0],-b.x,width-b.x-b.width),dy=clamp(point[1]-gesture.start[1],-b.y,height-b.y-b.height);
      this.editor.geometry=translateGeometry(gesture.before.geometry,dx,dy);
    }else if(gesture.kind==='handle'){
      const geometry=this.editor.geometry,handle=gesture.handle,{width,height}=this.dimensions();
      const target=[clamp(point[0]+gesture.offset[0],0,width),clamp(point[1]+gesture.offset[1],0,height)];
      if(handle.kind==='vertex')geometry.points[handle.index]=target;
      else if(handle.kind==='center'){
        geometry.cx=clamp(target[0],geometry.r,width-geometry.r);geometry.cy=clamp(target[1],geometry.r,height-geometry.r);
      }else if(handle.kind==='radius')geometry.r=Math.min(distance(target,[geometry.cx,geometry.cy]),geometry.cx,geometry.cy,width-geometry.cx,height-geometry.cy);
      else if(handle.kind==='corner')geometry.points=boxPoints(gesture.before.geometry.points[(handle.index+2)%4],target);
      this.showLens(local,target);
    }
    this.refresh();
  }
  pointerUp(event){
    this.pointers.delete(event.pointerId);
    if(this.pinching){if(!this.pointers.size){this.pinching=false;this.pinch=null}return}
    const gesture=this.gesture;if(!gesture||gesture.pointerId!==event.pointerId)return;
    clearTimeout(this.deleteTimer);
    if(gesture.kind==='freehand'){
      const points=simplifyFreehand(gesture.raw);
      if(points.length>=3&&areaPx({shape:'polygon',points})>0){this.editor.geometry={shape:'polygon',points};this.editor.tool='edit'}
      else this.restore(gesture.before);
    }else if(['circle','rect','ellipse'].includes(gesture.kind)){
      if(areaPx(this.editor.geometry)>.01)this.editor.tool='edit';else this.restore(gesture.before);
    }
    if(gesture.kind!=='pan')this.record(gesture.before);
    this.gesture=null;this.hideLens();this.refresh();
    if(this.canvas.hasPointerCapture(event.pointerId))this.canvas.releasePointerCapture(event.pointerId);
  }
  finishInteraction(){
    // A cancel/navigation request can arrive from Escape or a second finger
    // before pointerup. Finish the visible stroke into the draft before the
    // shell checks dirtiness, then release capture so a modal stops all edits.
    const pointerIds=this.pointers?[...this.pointers.keys()]:[];
    clearTimeout(this.deleteTimer);
    if(this.gesture&&!this.pinching)this.pointerUp({pointerId:this.gesture.pointerId});
    this.pointers?.clear();this.pinching=false;this.pinch=null;this.hideLens();
    for(const pointerId of pointerIds)if(this.canvas?.hasPointerCapture(pointerId))this.canvas.releasePointerCapture(pointerId);
    if(this.canvas&&this.isConnected)this.refresh();
  }
  abortGesture(){
    clearTimeout(this.deleteTimer);
    if(this.gesture){if(this.gesture.kind!=='pan')this.restore(this.gesture.before);this.gesture=null}
    this.hideLens();if(this.canvas&&this.isConnected)this.refresh();
  }
  refresh(){
    if(!this.canvas)return;
    const d=this.editor,blocked=this.blocked(),drawing=!!this.gesture;
    this.querySelectorAll('[data-editor-action]').forEach(node=>{
      const action=node.dataset.editorAction;
      if(action==='cancel'){node.disabled=!!d.saving;return}
      let disabled=blocked||drawing;
      if(action==='undo')disabled||=!d.history.length;
      if(action==='redo')disabled||=!d.future.length;
      if(action==='close')disabled||=d.openPoints.length<3;
      if(action==='save')disabled||=!this.getGeometry()||areaMm(this.getGeometry(),this.data.state?.panorama)===null;
      if(action==='tool'){
        const tool=JSON.parse(node.dataset.args).tool;disabled||=tool==='edit'&&!d.geometry;
        node.classList.toggle('selected',tool===d.tool);node.setAttribute('aria-pressed',String(tool===d.tool));
      }
      if(action!=='save'||!d.saving)node.disabled=disabled;
    });
    this.canvas.setAttribute('aria-disabled',String(blocked));
    this.querySelector('[data-editor-empty]').hidden=!!(d.geometry||d.openPoints.length||this.gesture?.raw?.length);
    const status=this.querySelector('[data-editor-status]');
    status.textContent=this.imageFailed?'全景图未能加载，请返回后重试':blocked?'当前操作暂不可用':d.geometry?.shape==='polygon'&&!d.openPoints.length&&!isSimplePolygon(d.geometry.points)?'轮廓交叉，请移动顶点后完成':d.openPoints.length?
      '已落 '+d.openPoints.length+' 点 · 点实心首点或「闭合图形」收尾':d.tool==='edit'&&d.geometry?
      (d.geometry.shape==='polygon'?d.geometry.points.length+' 个顶点 · 拖顶点 / 点边中点加点 / 长按删点':'拖手柄改大小 · 拖图形内部整体移动'):
      ({circle:'按住定圆心，拖出半径后松手',rect:'按住拖出矩形外接框',ellipse:'按住拖出椭圆外接框',polygon:'逐点点击目标轮廓 · 至少 3 点',freehand:'按住沿边描画，抬手自动简化'}[d.tool]||'选择工具开始');
    const geometry=this.getDraftGeometry(),px=areaPx(geometry),mm=areaMm(geometry,this.data.state?.panorama),reading=this.querySelector('[data-editor-area]');
    if(reading.dataset.areaMm!==String(mm)){
      const before=parseFloat(reading.textContent)||0;this.numberCancel?.();reading.dataset.areaMm=String(mm);reading.dataset.areaPx=String(px);
      reading.dataset.rollValue=String(mm??0);reading.textContent=mm===null?'—':mm.toFixed(3);
      if(mm!==null)this.numberCancel=rollNumber(reading,before,mm,motionDuration('long')*20/21);
    }
    this.draw();
  }
  shapePath(ctx,geometry,close=true){
    if(!geometry)return false;
    ctx.beginPath();
    if(geometry.shape==='circle'){if(geometry.r<=0)return false;ctx.arc(geometry.cx,geometry.cy,geometry.r,0,Math.PI*2)}
    else if(geometry.shape==='ellipse'){const b=geometryBounds(geometry);if(!b?.width||!b.height)return false;ctx.ellipse(b.x+b.width/2,b.y+b.height/2,b.width/2,b.height/2,0,0,Math.PI*2)}
    else{const points=geometry.points;if(!points?.length)return false;ctx.moveTo(...points[0]);points.slice(1).forEach(p=>ctx.lineTo(...p));if(close)ctx.closePath()}
    return true;
  }
  paintScene(ctx,view,handles=false){
    const {width,height}=this.dimensions(),scale=view.scale;ctx.save();ctx.translate(view.x,view.y);ctx.scale(scale,scale);
    if(this.image?.complete&&this.image.naturalWidth)ctx.drawImage(this.image,0,0,width,height);
    const d=this.editor,pano=this.data.state?.panorama;
    for(const target of this.data.state?.targets||[]){
      if(target.id===d.targetId)continue;
      ctx.save();ctx.globalAlpha=target.included ? .84 : .62;ctx.fillStyle=this.palette.ink;
      if(!target.included)ctx.setLineDash([5/scale,5/scale]);
      const geometry=geometryFromTarget(target);
      const x=target.gx/pano.range_mm.width*width,y=target.gy/pano.range_mm.height*height;
      if(!geometry||!this.shapePath(ctx,geometry)){ctx.beginPath();ctx.rect(x-20/scale,y-20/scale,40/scale,40/scale)}
      ctx.strokeStyle=this.palette.bg;ctx.lineWidth=3.5/scale;ctx.stroke();
      ctx.strokeStyle=this.palette.ink;ctx.lineWidth=1.5/scale;ctx.stroke();
      ctx.setLineDash([]);ctx.font='14px '+this.canvasFont;
      ctx.save();ctx.translate(x,y);ctx.scale(1/scale,1/scale);
      ctx.strokeStyle=this.palette.bg;ctx.lineWidth=3;ctx.strokeText(target.id,24,-20);
      ctx.fillText(target.id,24,-20);ctx.restore();ctx.restore();
    }
    const geometry=this.getDraftGeometry(),open=!!d.openPoints.length||this.gesture?.kind==='freehand';
    if(this.shapePath(ctx,geometry,!open)){
      if(!open){ctx.save();ctx.fillStyle=this.palette.ink;ctx.globalAlpha=.12;ctx.fill();ctx.restore()}
      ctx.strokeStyle=this.palette.bg;ctx.lineWidth=4/scale;ctx.stroke();
      ctx.strokeStyle=this.palette.ink;ctx.lineWidth=2/scale;ctx.stroke();
      if(open&&geometry.points.length>=3){ctx.save();ctx.setLineDash([5/scale,5/scale]);ctx.beginPath();ctx.moveTo(...geometry.points.at(-1));ctx.lineTo(...geometry.points[0]);ctx.stroke();ctx.restore()}
    }
    if(handles){
      const points=d.openPoints.length?d.openPoints.map(([x,y],index)=>({kind:'vertex',index,x,y})):this.getHandles();
      for(const point of points){
        ctx.beginPath();ctx.arc(point.x,point.y,(point.kind==='midpoint'?5:8)/scale,0,Math.PI*2);
        ctx.fillStyle=d.openPoints.length&&point.index===0?this.palette.ok:this.palette.card;ctx.fill();
        ctx.strokeStyle=this.palette.bg;ctx.lineWidth=4/scale;ctx.stroke();
        ctx.strokeStyle=this.palette.ink;ctx.lineWidth=2/scale;ctx.stroke();
        if(point.kind==='midpoint'){ctx.beginPath();ctx.moveTo(point.x-2/scale,point.y);ctx.lineTo(point.x+2/scale,point.y);ctx.moveTo(point.x,point.y-2/scale);ctx.lineTo(point.x,point.y+2/scale);ctx.stroke()}
      }
    }
    ctx.restore();
  }
  draw(){
    if(!this.canvas||!this.editor.view||!this.size)return;
    const dpr=devicePixelRatio||1,ctx=this.canvas.getContext('2d');ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,this.size.width,this.size.height);
    this.paintScene(ctx,this.editor.view,true);
    const v=this.editor.view,g=this.getDraftGeometry(),size=this.dimensions();
    Object.assign(this.canvas.dataset,{scale:String(v.scale),offsetX:String(v.x),offsetY:String(v.y),widthPx:String(size.width),heightPx:String(size.height),shape:g?.shape||'',points:JSON.stringify(g?.points||[]),open:String(!!this.editor.openPoints.length)});
    this.querySelector('[data-editor-zoom]').textContent=Math.round(v.scale*100)+'%';
    if(this.lensPoint)this.paintLens();
  }
  showLens(local,point){this.lensPoint={local:local.slice(),point:point.slice()};if(this.lens)this.lens.hidden=false}
  hideLens(){this.lensPoint=null;if(this.lens)this.lens.hidden=true}
  paintLens(){
    if(!this.lensPoint||!this.size)return;
    const size=180,dpr=devicePixelRatio||1,{local,point}=this.lensPoint;
    this.lens.style.left=clamp(local[0]-size/2,8,this.size.width-size-8)+'px';
    this.lens.style.top=Math.max(8,local[1]-size-44)+'px';
    this.lens.width=size*dpr;this.lens.height=size*dpr;
    const ctx=this.lens.getContext('2d');ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,size,size);
    ctx.fillStyle=this.palette.bg;ctx.fillRect(0,0,size,size);
    const scale=this.editor.view.scale*2.6;this.paintScene(ctx,{scale,x:size/2-point[0]*scale,y:size/2-point[1]*scale},false);
    ctx.beginPath();ctx.moveTo(size/2-12,size/2);ctx.lineTo(size/2+12,size/2);ctx.moveTo(size/2,size/2-12);ctx.lineTo(size/2,size/2+12);
    ctx.strokeStyle=this.palette.bg;ctx.lineWidth=3;ctx.stroke();
    ctx.strokeStyle=this.palette.ink;ctx.lineWidth=1;ctx.stroke();
  }
}
customElements.define('mcv-annotation',Annotation);
