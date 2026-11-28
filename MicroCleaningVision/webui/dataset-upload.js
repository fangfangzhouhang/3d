// Dataset transport is independent of the five manual-treatment actions.
const states=new Set(['local','queued','uploaded']);
const POLL_MS=2000,SLOW_POLL_MS=5000,WAIT_MS=90000,DRAG_PX=12;

function packageSize(bytes){
 if(bytes<1024)return bytes+' B';
 const unit=bytes<1024*1024?'KB':'MB',value=bytes/(unit==='KB'?1024:1024*1024);
 return new Intl.NumberFormat('zh-CN',{maximumFractionDigits:value<10?1:0}).format(value)+' '+unit;
}

export class DatasetUpload extends HTMLElement{
 set data(value){
  const changed=this.runId!==value?.runId;
  this.runId=value?.runId||null;this.csrfToken=value?.csrfToken||'';
  if(changed){
   this.stop();this.closePanel(false);this.status=null;this.details=null;this.waitingSince=null;
   this.awaitingReceipt=false;this.receiptExpected=false;this.connectionError=false;this.requestError='';
   if(this.isConnected){this.renderState();this.start()}
  }
 }
 connectedCallback(){
  if(!this.button){
   this.classList.add('stack');
   this.innerHTML='<div class="row"><button type="button" class="btn primary" data-dataset-upload disabled>上传到云</button></div><p class="muted" role="status" aria-live="polite" data-dataset-status style="min-height:1.5em;margin:0"></p>'+
    '<dialog class="dialog dataset-dialog" data-dataset-dialog="confirm" aria-labelledby="dataset-confirm-title"><h2 id="dataset-confirm-title">上传到云</h2><p>目标位置</p><p class="dataset-path" data-dataset-destination></p><p data-dataset-package></p><div class="row"><button type="button" class="btn primary" data-dataset-confirm>确定上传</button><button type="button" class="btn" data-dataset-cancel>取消</button></div></dialog>'+
    '<dialog class="dialog dataset-dialog" data-dataset-dialog="success" aria-labelledby="dataset-success-title"><h2 id="dataset-success-title" class="dataset-success-title">上传成功</h2><p>已保存到</p><p class="dataset-path" data-dataset-remote-path></p><div class="row"><button type="button" class="btn primary" data-dataset-done>完成</button></div></dialog>';
   this.button=this.querySelector('[data-dataset-upload]');this.message=this.querySelector('[role="status"]');
   this.confirmPanel=this.querySelector('[data-dataset-dialog="confirm"]');this.successPanel=this.querySelector('[data-dataset-dialog="success"]');
   this.confirmButton=this.querySelector('[data-dataset-confirm]');
   this.bindTap(this.button,()=>this.upload());
   this.bindTap(this.confirmButton,()=>this.confirmUpload());
   this.bindTap(this.querySelector('[data-dataset-cancel]'),()=>this.closePanel());
   this.bindTap(this.querySelector('[data-dataset-done]'),()=>this.closePanel());
   for(const panel of [this.confirmPanel,this.successPanel]){
    // Native modal dialogs keep background controls inert. No backdrop/ESC close.
    panel.addEventListener('cancel',event=>event.preventDefault());
    panel.addEventListener('keydown',event=>{
     if(event.key==='Escape'){event.preventDefault();event.stopPropagation()}
     if(event.key==='Tab'){
      const buttons=[...panel.querySelectorAll('button:not(:disabled)')],first=buttons[0],last=buttons.at(-1);
      if(event.shiftKey&&event.target===first){event.preventDefault();last?.focus()}
      else if(!event.shiftKey&&event.target===last){event.preventDefault();first?.focus()}
     }
    });
   }
  }
  this.renderState();this.start();
  // The shell may re-render the same report after an unrelated SSE update.
  if(this.panelKind)this.showPanel(this.panelKind);
 }
 disconnectedCallback(){this.stop()}
 bindTap(button,action){
  let gesture;
  button.addEventListener('pointerdown',event=>{gesture={id:event.pointerId,x:event.clientX,y:event.clientY,moved:false}});
  button.addEventListener('pointermove',event=>{
   if(gesture?.id===event.pointerId&&Math.hypot(event.clientX-gesture.x,event.clientY-gesture.y)>DRAG_PX)gesture.moved=true;
  });
  button.addEventListener('pointercancel',()=>{if(gesture)gesture.moved=true});
  button.addEventListener('click',event=>{
   if(event.detail!==0&&gesture?.moved){event.preventDefault();return}
   if(!button.disabled)action();
  });
 }
 start(){
  const generation=this.generation=(this.generation||0)+1;
  queueMicrotask(()=>{if(this.isConnected&&generation===this.generation)this.refresh()});
 }
 stop(){
  this.generation=(this.generation||0)+1;clearTimeout(this.timer);clearTimeout(this.waitTimer);
  this.controller?.abort();this.controller=null;this.pending=false;this.submitting=false;
 }
 get uploading(){return this.status==='queued'||this.awaitingReceipt}
 get longWait(){return this.waitingSince!=null&&Date.now()-this.waitingSince>=WAIT_MS}
 renderState(){
  if(!this.button)return;
  this.button.disabled=this.uploading||this.status!=='local'||!this.details||this.connectionError;
  this.button.textContent=this.uploading?'上传中…':this.status==='uploaded'?'已上传到云':'上传到云';
  this.button.setAttribute('aria-busy',String(!!this.uploading));
  this.message.textContent=this.connectionError?'连接中断，正在重试':this.requestError||
   (this.uploading?(this.longWait?'仍在等待游戏本接收':'正在上传到游戏本…'):this.status==='uploaded'?'已上传到云':this.status==='local'?'未上传':'');
  this.dataset.state=this.uploading?'queued':this.status||'loading';
  this.confirmButton.disabled=this.button.disabled;
  if(this.details){
   this.querySelector('[data-dataset-destination]').textContent=this.details.dest_label+'\\'+this.runId;
   this.querySelector('[data-dataset-package]').textContent=packageSize(this.details.zip_bytes)+' · 共 '+this.details.file_count+' 个文件';
  }
 }
 showPanel(kind){
  this.panelKind=kind;
  const panel=kind==='confirm'?this.confirmPanel:this.successPanel;
  // Removing an open dialog from the DOM leaves open=true but exits top layer.
  if(panel.open&&!panel.matches(':modal'))panel.close();
  if(!panel.open)panel.showModal();
 }
 closePanel(restore=true){
  this.confirmPanel?.close();this.successPanel?.close();this.panelKind=null;
  if(restore)this.button?.focus();
 }
 schedule(){
  clearTimeout(this.timer);clearTimeout(this.waitTimer);
  if(this.status==='uploaded'&&!this.awaitingReceipt&&!this.connectionError)return;
  this.timer=setTimeout(()=>this.refresh(),this.uploading&&this.longWait?SLOW_POLL_MS:POLL_MS);
  if(this.uploading&&!this.longWait){
   this.waitTimer=setTimeout(()=>{this.renderState();this.schedule()},Math.max(1,WAIT_MS-(Date.now()-this.waitingSince)));
  }
 }
 async fetchState(path,options,controller){
  const timeout=setTimeout(()=>controller.abort(),8000);
  try{
   const response=await fetch(path,{...options,signal:controller.signal,cache:'no-store'}),value=await response.json();
   if(!response.ok)throw Object.assign(Error(value.message||value.error||'数据包请求失败'),{rejected:true});
   if(value.run_id!==this.runId||!states.has(value.state))throw Error('数据包状态无效');
   return value;
  }finally{clearTimeout(timeout)}
 }
 async refresh(){
  if(!this.isConnected||!this.runId||this.pending)return;
  const generation=this.generation,controller=new AbortController();this.controller=controller;this.pending=true;clearTimeout(this.timer);
  try{
   const value=await this.fetchState('/api/dataset/status?run_id='+encodeURIComponent(this.runId),{},controller);
   if(!this.isConnected||generation!==this.generation)return;
   if(!Number.isSafeInteger(value.zip_bytes)||value.zip_bytes<0||!Number.isSafeInteger(value.file_count)||value.file_count<0||typeof value.dest_label!=='string'||
    (value.state==='uploaded'&&(typeof value.remote_path!=='string'||!value.remote_path.trim())))throw Error('数据包状态无效');
   const wasWaiting=this.uploading||this.receiptExpected;
   this.status=value.state;this.details=value;this.connectionError=false;this.requestError='';
   if(value.state==='queued'){
    this.receiptExpected=true;
    const queuedAt=Date.parse(value.queued_at);
    this.waitingSince=Number.isFinite(queuedAt)?queuedAt:(this.waitingSince??Date.now());
   }else{this.awaitingReceipt=false;this.waitingSince=null}
   if(value.state==='uploaded'&&wasWaiting){
    this.receiptExpected=false;
    this.closePanel(false);this.querySelector('[data-dataset-remote-path]').textContent=value.remote_path;this.showPanel('success');
   }
  }catch(error){
   if(this.isConnected&&generation===this.generation)this.connectionError=true;
  }finally{
   if(this.isConnected&&generation===this.generation){this.pending=false;this.controller=null;this.renderState();this.schedule()}
  }
 }
 upload(){
  if(!this.isConnected||!this.runId||this.button.disabled)return;
  this.showPanel('confirm');
 }
 async confirmUpload(){
  if(this.panelKind!=='confirm'||this.confirmButton.disabled||this.submitting)return;
  // Invalidate any GET already in flight so it cannot undo the confirmed POST.
  this.stop();const generation=this.generation,controller=new AbortController();this.controller=controller;
  this.closePanel(false);this.awaitingReceipt=true;this.receiptExpected=true;this.waitingSince=Date.now();this.submitting=true;this.pending=true;
  this.connectionError=false;this.requestError='';this.renderState();
  try{
   // POST only queues. Even an uploaded POST response must be verified by GET.
   await this.fetchState('/api/dataset/request-upload',{method:'POST',headers:{'Content-Type':'application/json','X-MCV-Token':this.csrfToken},body:JSON.stringify({run_id:this.runId})},controller);
  }catch(error){
   if(this.isConnected&&generation===this.generation){
    if(error.rejected){this.awaitingReceipt=false;this.receiptExpected=false;this.requestError=error.message}
    else this.connectionError=true;
   }
  }finally{
   if(this.isConnected&&generation===this.generation){
    this.pending=false;this.submitting=false;this.controller=null;this.renderState();
    if(this.connectionError||this.requestError)this.schedule();else this.refresh();
   }
  }
 }
}
customElements.define('mcv-dataset-upload',DatasetUpload);
