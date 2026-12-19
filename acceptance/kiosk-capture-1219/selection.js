// IndexedDB stores the operator's local choices, never an indication of publication.
const tray={db:null,active:null,groups:[],index:0,busy:false,saving:0,storageError:false,zoom:1,rot:0,brightness:100,compare:-1};
function openLocal(){
 return new Promise(resolve=>{
  let r;
  try{r=indexedDB.open('mcv-simulation-selection-v2',1)}catch{tray.storageError=true;resolve();return}
  r.onupgradeneeded=()=>r.result.createObjectStore('groups');
  r.onerror=r.onblocked=()=>{tray.storageError=true;resolve()};
  r.onsuccess=()=>{
    tray.db=r.result;const all=r.result.transaction('groups').objectStore('groups').getAll();
    all.onerror=()=>{tray.storageError=true;resolve()};
    all.onsuccess=()=>{tray.groups=all.result.filter(g=>g.group?.simulation_only).sort((a,b)=>b.group.created_at.localeCompare(a.group.created_at));resolve()}
  }
 })
}
const trayReady=openLocal();
function persist(g){
 if(!tray.db){tray.storageError=true;return Promise.resolve(false)}
 return new Promise(resolve=>{
  try{
   const tx=tray.db.transaction('groups','readwrite');tray.saving++;
   tx.oncomplete=()=>{tray.saving--;g.stored=true;document.querySelectorAll('[data-db-status]').forEach(x=>x.textContent='本机已保存');resolve(true)};
   tx.onabort=()=>{tray.saving--;tray.storageError=true;toast('存储不可用，本轮仅内存暂存。');resolve(false)};
   tx.objectStore('groups').put(g,g.group.group_id)
  }catch{tray.storageError=true;resolve(false)}
 })
}
window.addEventListener('beforeunload',ev=>{if(tray.saving||tray.storageError&&tray.groups.length){ev.preventDefault();ev.returnValue=''}});
const urlCache=new WeakMap();
function picURL(f){if(!urlCache.has(f))urlCache.set(f,URL.createObjectURL(new Blob([f.png],{type:'image/png'})));return urlCache.get(f)}
const chosen=g=>g.frames.filter(f=>f.selected&&!f.removed&&!f.retake);
const stateText=g=>({queued:'等待同步',published:'已送达共享目录 · 等工作台确认',received:'工作台已接收',rejected:'需处理 · 工作台拒收',issue:'需处理 · 核对回执'}[g.tx?.state]|| (tray.storageError?'仅内存暂存':tray.saving?'本机保存中…':'本机已保存'));
function selectGroup(g){
 tray.active=g;tray.index=Math.max(0,g.frames.findIndex(f=>!f.removed));tray.compare=-1;
 if(!s.groups.includes(g))s.groups.push(g);
 closePop();render();dataPanel();
}
function dataPanel(){
 const g=tray.active;
 if(g?.tx){transferPanel(g);return}
 if(g&&g.frames.length){sheet(g);return}
 if(g){rolePanel(g);return}
 groupList()
}
function groupList(){
 const entries=tray.groups.map((g,k)=>`<button class="p-option v-grouprow" data-action="resumeSet" data-index="${k}"><b>${e(g.group.design_id)} · ${e(g.group.batch_id)}</b><span>${g.frames.length} 张　${stateText(g)}</span>${I('next')}</button>`).join('');
 modal('数据采集',small('合成演练 · 本机选片，确认发送前不发布。')+group(B('新建采集组','createSet','primary',!liveAvailable()||s.page>2||!!s.done),B('工作台接口','portInfo'))+(entries?title('本机采集组')+entries:small('普通拍照只下载单张 PNG，不进入工作台。'))+(tray.active?B('暂停本组 · 仅拍单图','pauseSet','p-link'):''));
}
function roleChoices(g){
 return group(...[g.group.category==='未固化'?'pre_develop':'golden_clean','recheck'].map(r=>B(mcvForms.roles[r],'chooseRole',g.role===r?'selected':'',false,{role:r})))
}
function rolePanel(g){
 modal('数据采集 · '+g.frames.length+' 张',textLine(e(g.group.category),e(g.group.design_id)+' / '+e(g.group.batch_id))+roleChoices(g)+small(g.role?'当前角色将用于普通预览和全屏的下一张组图。':'选择角色后可连续拍数据图。未选角色时全屏拍照只下载单图。')+group(B('切换组','groups'),B('工作台接口','portInfo')), B('回到画面','close')+B('拍数据图','datasetPhoto','primary',!g.role||!s.light||!isSignal()||!liveAvailable()||s.page>2||!!s.done));
}
function metadata(g,i){
 const f=g.frames[i],gcat=g.group.category;
 modal('类别、角色与备注',small('类别适用于整组。照片角色和备注只对应当前一张。')+
 `<div class="v-form"><label>全组分类<select name="classEdit">${mcvForms.categories.map(c=>`<option ${c===gcat?'selected':''}>${e(c)}</option>`).join('')}</select></label><label>当前照片角色<select name="roleEdit"></select></label><label class="v-span">照片备注<input name="noteEdit" autocomplete="off" maxlength="240" value="${e(f.sidecar.notes||'')}"></label></div>`,B('返回选片','dataset')+B('保存修改','saveMeta','primary',false,{i}));
 const fill=()=>{const cat=pop.querySelector('[name=classEdit]').value;pop.querySelector('[name=roleEdit]').innerHTML=[cat==='未固化'?'pre_develop':'golden_clean','recheck'].map(k=>`<option value="${k}" ${k===f.sidecar.role?'selected':''}>${mcvForms.roles[k]}</option>`).join('')};
 fill();pop.querySelector('[name=classEdit]').onchange=fill;
}
function sheet(g){
 const selected=chosen(g).length,total=g.frames.length;
 const f=g.frames[tray.index]||g.frames[0],i=g.frames.indexOf(f);
 const strip=g.frames.map((v,j)=>`<div class="v-film ${v.removed?'v-trash':''} ${i===j?'v-picked':''}"><button class="v-thumb" data-action="pick" data-index="${j}" aria-label="查看第 ${j+1} 张"><img alt="合成样片 ${j+1}" src="${picURL(v)}"><span>${j+1}${v.removed?' 移除':v.retake?' 待重拍':''}</span></button><button class="v-check" aria-pressed="${v.selected&&!v.removed&&!v.retake}" aria-label="选择第 ${j+1} 张" data-action="tick" data-index="${j}" ${v.removed||v.retake?'disabled':''}>${v.selected&&!v.removed&&!v.retake?'✓':'○'}</button></div>`).join('');
 const header=`<div class="v-select-bar">${B('切换组','groups','p-light')}<b>${e(g.group.design_id)} / ${e(g.group.batch_id)}</b><span data-db-status>${stateText(g)}</span>${B('角色','roles','p-light')}</div>`;
 const actions=group(B('放大对比','inspect'),B('编辑','metadata','',f.removed),B(f.removed?'撤销移除':'移除','softRemove'));
 const footer=B(f.retake?'取消重拍':'标记重拍','retake','',f.removed||!liveAvailable()||s.page>2||!!s.done)+B('回到画面','close')+B('核对选片 '+selected+' / '+total,'confirmBatch','primary',!selected);
 modal('本机选片　'+selected+' / '+total,header+`<div class="v-tray"><div class="v-strip">${strip}</div><div class="v-current"><button data-action="inspect" class="v-image" aria-label="放大当前照片"><img alt="选中照片预览" src="${picURL(f)}"></button><div class="v-summary">${i+1}　${mcvForms.roles[f.sidecar.role]} · 照明 ${f.sidecar.light_percent}%　${f.removed?'已移除':f.retake?'待重拍':f.selected?'已勾选':'未勾选'}</div>${actions}</div></div>`,footer,true);
 pop.querySelector('.p-dialog').classList.add('v-picker');
 pop.querySelector('.v-picked')?.scrollIntoView({block:'nearest'});
}
function zoomSheet(g,retake=false){
 const i=tray.index,f=g.frames[i],j=tray.compare,other=g.frames[j];
 const fig=(v,k,t)=>`<figure><div><img alt="原图预览 ${k+1}" src="${picURL(v)}"></div><figcaption>${t} ${k+1} · 照明 ${v.sidecar.light_percent}%</figcaption></figure>`;
 const flags=`<div class="v-comparison ${other?'':'v-alone'}">${fig(f,i,retake?'原片':'照片')}${other?fig(other,j,retake?'重拍':'对照'):''}</div>`;
 const controls=`<div class="v-preview-controls">${B('1× / 2×','viewZoom')}${B('旋转','viewRotate')}<label>仅预览<input aria-label="预览亮度" type="range" value="100" name="viewLight" min="40" max="180" step="1"></label></div>`;
 modal(retake?'重拍对照 · 两张均保留':'清晰度对照 · 原图不变',flags+controls,retake?B('用原片','takeOld')+B('用重拍','takeNew','primary'):B('换一张对照','swapCompare','',g.frames.filter(v=>!v.removed).length<2)+B('返回选片','dataset','primary'),true);
 tray.zoom=1;tray.rot=0;tray.brightness=100;
}
function updateLook(){
 for(const img of pop.querySelectorAll('.v-comparison img')){
   img.style.transform='rotate('+tray.rot+'deg) scale('+tray.zoom+')';img.style.filter='brightness('+tray.brightness+'%)'
 }
}
document.addEventListener('input',ev=>{if(ev.target.name==='viewLight'){tray.brightness=+ev.target.value;updateLook()}});
function nextOther(g){
 for(let a=1;a<=g.frames.length;a++){
   let j=((tray.compare===-1?tray.index:tray.compare)+a)%g.frames.length;
   if(j!==tray.index&&!g.frames[j].removed)return j;
 }
 return -1
}
function sendReview(g){
 const shots=chosen(g);if(!shots.length)return;
 modal('发送前核对 · 合成演练',`<div class="v-contract">组号　${e(g.group.group_id)}</div>`+textLine(e(g.group.category),'选中 '+shots.length+' / '+g.frames.length+' 张')+thumbs(shots)+small('仅为选中的照片生成隔离提交。未选和移除的照片留在本机。当前未接真实共享盘，需使用联调脚本转交。'),B('返回选片','dataset')+B('发送选中 '+shots.length+' 张到标注工作台','sendBatch','primary'),true)
}
const thumbs=frames=>`<div class="v-batch">${frames.map(f=>`<figure><img alt="选片 ${f.number}" src="${picURL(f)}"><figcaption>第 ${f.number} 张</figcaption></figure>`).join('')}</div>`;
function transferPanel(g){
 const tx=g.tx,w=tx.group.workbench,ok=tx.state==='received',issue=tx.state==='issue'||tx.state==='rejected';
 const shown=ok?'隔离联调 · 已接收，尚未人工审核':issue?e(tx.reason):tx.state==='published'?'共享目录已有完整组，等待工作台回执。':'提交已冻结。用本机脚本转交演练包，再读取送达记录或工作台回执。';
 const info=`<details class="v-ids"><summary>查看组号和提交号</summary><div class="v-contract">组号　${e(g.group.group_id)}<br>提交号　${w.submission_id}</div></details>`;
 modal(stateText(g),textLine(e(g.group.design_id)+' · '+e(g.group.batch_id),tx.frames.length+' / '+g.frames.length+' 张')+thumbs(tx.frames)+small(shown)+(ok?textLine('接收时间 · UTC',e(tx.received_at.slice(0,19).replace('T',' '))):info)+`<input type="file" hidden data-receipt accept=".json,application/json">`,B('采集组','groups')+(ok?B('查看提交','showIds','primary'):B('重试导出','retry')+B('读取进度或回执','readAck','primary')),true)
}
async function sendBatch(g){
 if(tray.busy||!g||g.tx)return;tray.busy=true;
 const run=s;const id=g.group.group_id;const b=pop.querySelector('[data-action=sendBatch]');if(b){b.disabled=true;b.textContent='核对原图…'}
 try{
  const tx=await workbenchPort.freeze(g,chosen(g));
  if(s!==run||s.stopped||g!==tray.active||g.group.group_id!==id||!b?.isConnected)return;
  g.tx=tx;g.closed=true;g.role='';log('冻结选片 '+tx.frames.length+' 张，尚未送达');const saved=await persist(g);
  if(!saved){delete g.tx;g.closed=false;throw Error('本地未能持久保存。本次未发送。')}
  if(s!==run||s.stopped||!b.isConnected)return;
  exportSubmission(g);closePop();render();transferPanel(g)
 }catch(err){if(b?.isConnected){b.disabled=false;b.textContent='重新核对并发送'}toast(err.message)}
 finally{tray.busy=false}
}
function exportSubmission(g){
 if(!g?.tx||g.tx.state==='received')return;
 const bundle=workbenchPort.packet(g);
 workbenchPort.download(bundle,'SIM-ONLY-'+g.tx.group.workbench.submission_id+'.zip');
 g.tx.attempts++;persist(g);
}
document.addEventListener('change',async ev=>{
 if(!ev.target.matches('[data-receipt]'))return;
 const file=ev.target.files[0],g=tray.active;if(!file||!g?.tx||g.tx.state==='received')return;
 const old=g.tx;
 try{
   if(file.size>256000)throw Error('回执过大');
   const raw=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
   const r=workbenchPort.parseRecord(raw),status=workbenchPort.validate(old,r);
   if(old.state==='received')return;
   if(old.state==='rejected'&&status.state==='published')throw Error('上次提交被拒绝，需核对原因');
   Object.assign(old,status);old.reply=r
 }catch(err){if(old.state!=='received'){old.state='issue';old.reason='回执未通过核对 · '+err.message.slice(0,90)}}
 await persist(g);
 if(ev.target.isConnected&&tray.active===g)transferPanel(g)
});

function trayAction(k,a){
 const g=tray.active,i=Number(a.index??tray.index),f=g?.frames[i];
 if(k==='dataset'){trayReady.then(dataPanel);return true}
 if(k==='groups'){groupList();return true}
 if(k==='pauseSet'){tray.active=null;closePop();render();return true}
 if(k==='resumeSet'){selectGroup(tray.groups[i]);return true}
 if(!g)return false;
 if(k==='readAck'){pop.querySelector('[data-receipt]')?.click();return true}
 if(k==='showIds'){modal('提交记录',`<div class="v-contract">组号　${e(g.group.group_id)}<br>提交号　${g.tx.group.workbench.submission_id}</div>`+g.tx.group.workbench.photos.map(p=>`<div class="v-contract">${e(p.file)}<br>${e(p.sha256)}</div>`).join(''),B('返回回执','dataset'));return true}
 if(k==='retry'){exportSubmission(g);toast('重试导出 · 沿用原提交号');return true}
 if(g.tx||tray.busy)return false;
 const refresh=()=>{persist(g);sheet(g)};
 switch(k){
 case 'roles':rolePanel(g);break;
 case 'pick':tray.index=i;sheet(g);break;
 case 'tick':if(!f.removed&&!f.retake){f.selected=!f.selected;tray.index=i;refresh()}break;
 case 'softRemove':f.removed=!f.removed;refresh();break;
 case 'retake':{
  if(f.retake){f.retake=false;f.selected=!!f.was;refresh();break}
  g.frames.forEach(x=>{if(x.retake){x.retake=false;x.selected=!!x.was}});
  f.was=f.selected;f.retake=true;f.selected=false;g.role=f.sidecar.role;persist(g);closePop();render();toast('下一张将与第 '+(i+1)+' 张对照，原图保留。');break}
 case 'inspect':tray.compare=-1;tray.compare=nextOther(g);zoomSheet(g);break;
 case 'swapCompare':tray.compare=nextOther(g);zoomSheet(g);break;
 case 'viewZoom':tray.zoom=tray.zoom===1?2:1;updateLook();break;
 case 'viewRotate':tray.rot=(tray.rot+90)%360;updateLook();break;
 case 'takeOld':case 'takeNew':
   g.frames[tray.index].retake=false;g.frames[tray.index].selected=k==='takeOld';g.frames[tray.compare].selected=k==='takeNew';
   if(k==='takeNew')tray.index=tray.compare;refresh();break;
 case 'metadata':metadata(g,i);break;
 case 'saveMeta':{
   g.group.category=pop.querySelector('[name=classEdit]').value;
   const def=g.group.category==='未固化'?'pre_develop':'golden_clean';
   for(const x of g.frames)if(x.sidecar.role!=='recheck')x.sidecar.role=def;
   f.sidecar.role=pop.querySelector('[name=roleEdit]').value;f.sidecar.notes=pop.querySelector('[name=noteEdit]').value.trim();
   g.role=f.sidecar.role;refresh();break
 }
 case 'confirmBatch':sendReview(g);break;
 case 'sendBatch':sendBatch(g);break;
 default:return false
 }
 return true
}
