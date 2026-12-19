"use strict";
(() => {
const $ = id => document.getElementById(id);
const icons = {
 split:'M3 4h18v16H3ZM12 4v16',
 export:'M12 3v12m-4-4 4 4 4-4M4 15v5h16v-5',
 brush:'m10 13 9-10 2 2-9 10M11 16c0 4-3 5-8 5 3-2 1-6 5-7Z',
 eraser:'m3 14 10-11 8 7L11 21H9ZM8 9l8 7m-5 5h10',
 tidy:'M12 3Q12 12 3 12Q12 12 12 21Q12 12 21 12Q12 12 12 3ZM19 2v5m-2.5-2.5h5',
 moon:'M21 14A9.3 9.3 0 0 1 10 3 9.3 9.3 0 1 0 21 14Z',
 sun:'M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5',
 grid:'M4 3h5q1 0 1 1v5q0 1-1 1H4q-1 0-1-1V4q0-1 1-1Zm10 0h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
 info:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0Zm-10-1v6m0-10v.2',
 spark:'M10 3Q10 12 2 12Q10 12 10 21Q10 12 18 12Q10 12 10 3ZM19 2v6M16 5h6',
 locate:'M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0ZM12 2v4m0 12v4M2 12h4m12 0h4M14 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0Z',
 pen:'m16 4 4 4m-6-2 3-3q1-1 2 0l2 2q1 1 0 2L8 20l-5 1 1-5L14 6Z',
 expand:'M14 4h6v6m0-6-7 7M4 14v6h6m-6 0 7-7',
 collapse:'M20 4l-7 7h6m-6 0V5m-2 14v-6H5m6 0-7 7',
 tags:'M10 4 6 20M18 4l-4 16M4 9h17M3 15h17',
 list:'M3 5h18M3 12h18M3 19h18',
 refresh:'M20 11a8 8 0 1 0-2 6M20 4v7h-7',
 help:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM9 9a3 3 0 1 1 5 2c-1 1-2 1-2 3m0 3h.01',
 close:'M6 6l12 12M18 6 6 18', left:'m15 6-6 6 6 6',right:'m9 6 6 6-6 6',
 search:'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0ZM16 16l5 5',
 stack:'m12 3 10 5-10 5L2 8l10-5ZM2 12l10 5 10-5M2 16l10 5 10-5',
 layers:'m12 3 10 6-10 6L2 9l10-6ZM2 15l10 6 10-6',
 image:'M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2ZM3 17l5-5 4 4 3-3 6 6M16 8a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0Z',
 pan:'M7 12V6a1.5 1.5 0 0 1 3 0v4-6a1.5 1.5 0 0 1 3 0v6-5a1.5 1.5 0 0 1 3 0v6-3a1.5 1.5 0 0 1 3 0v6q0 8-7 8-4 0-6-4l-3-5a1.5 1.5 0 0 1 2-2l2 2Z',
 minus:'M5 12h14',plus:'M5 12h14M12 5v14',fit:'M4 9V4h5m6 0h5v5M4 15v5h5m6 0h5v-5',
 undo:'M9 5 3 11l6 6M3 11h11q7 0 7 8',
 positive:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM8 12h8M12 8v8',
 negative:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM8 12h8',
 polygon:'M3 3h4v4H3zM17 6h4v4h-4zM5 17h4v4H5zM15 16h4v4h-4zM7 5l10 3m1 2-1 6m-2 2-6 1m-2-2L5 7',
 scan:'M3 8V5q0-2 2-2h3m8 0h3q2 0 2 2v3M3 16v3q0 2 2 2h3m8 0h3q2 0 2-2v-3M3 12h18M9 8h6m-6 8h6',
 back:'m9 5-6 6 6 6M3 11h12a5 5 0 0 1 5 5v3',
 save:'M4 3h12l5 5v13H3V3h1Zm3 0v6h9V3M7 21v-7h10v7',
 check:'m4 12 5 5L20 6', trash:'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7',
 phone:'M7 2h10q2 0 2 2v16q0 2-2 2H7q-2 0-2-2V4q0-2 2-2ZM11 18h2',
 logout:'M11 3H4v18h7m5-14 5 5-5 5m-8-5h13'
};
function icon(key) {
 const ns='http://www.w3.org/2000/svg', svg=document.createElementNS(ns,'svg');
 for(const [k,v] of Object.entries({viewBox:'0 0 24 24',fill:'none',stroke:'currentColor','stroke-width':'1.65','stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true'})) svg.setAttribute(k,v);
 const path=document.createElementNS(ns,'path'); path.setAttribute('d',icons[key]); svg.append(path); return svg;
}
function el(tag, cls, text){
 const node=document.createElement(tag); if(cls)node.className=cls;
 if(text!==undefined)node.textContent=text;return node;
}
function button(label, key, fn, cls='icon'){
 const b=el('button',cls);b.type='button';b.setAttribute('aria-label',label);b.title=label;
 b.append(icon(key));b.onclick=fn;return b;
}
const phone=button('连接手机','phone',connectDevice);phone.id='device';phone.hidden=true;
$('help').before(phone);
const guides=button('显示或隐藏实例编号','tags',()=>{showGuides=!showGuides;pressed('guides',showGuides);redraw();},'');
guides.id='guides';guides.className='icon';guides.setAttribute('aria-pressed','true');
document.querySelector('.compare').append(guides);
document.querySelectorAll('[data-ico]').forEach(n=>{
 n.prepend(icon(n.dataset.ico));if(n.ariaLabel)n.title=n.ariaLabel;
});
const types={0:'已固化',1:'未固化',2:'基底',255:'不可判'};
const colors={0:'#73b2ff',1:'#ffa95b',2:'#7cd7c4',255:'#c2b2fa'};
const statuses={pending:'未处理',draft:'待审核',verified:'已通过',rejected:'已退回',running:'处理中',queued:'排队中',failed:'处理失败'};
const materials={resin:'树脂',plastic:'塑料',unknown:'待核材料',standard:'标准件'};
const isTouch = item=>item.source==='touch'||item.source==='inbox';
const sourceName = item=>[isTouch(item)?'触摸屏':'历史',materials[item.material]||'待核材料'].join(' · ');
const secs = t=>t!=null&&Number.isFinite(+t)?Number(t).toFixed(2)+' 秒':'—';
const pathFor = id=>'/api/image/'+encodeURIComponent(id);
const fmt = n=>String(n).padStart(2,'0');
const canvas=$('canvas'),ctx=canvas.getContext('2d');
const pressed=(id,b)=>$(id).setAttribute('aria-pressed',String(b));
let state={items:[],jobs:[],capabilities:{}}, item=null, photo=null, shown=[], activeId=null;
let change=0, conflict=false, loading=false, busy=false, refreshing=false, dirty=false, authRequired=false;
let selection=null, tool='pan', cls=1, marks=[], instances=[], history=[], overlay=true;
let view={x:0,y:0,z:1},fitScale=1,autoFit=true,maskCache=new Map(),gesture=null,pointers=new Map();
let toastTimer,clock=Date.now(),elapsed=0,maskError=false,segmentTime=null;
let showGuides=true,guideHits=[];
const ref=$('reference'),refCtx=ref.getContext('2d');
const isBrush=()=>tool==='add'||tool==='erase';
const isBox=s=>!!s.box&&!s.mask&&!s.polygon;
const hintBlue='#2684ff';
let paired=false,preview=false,revising=false,replacing=false,cursor=null;
let openInbox=new URLSearchParams(location.search).get('inbox')==='1';
let reviewLink=openInbox?null:new URLSearchParams(location.search).get('sample');
const roles={pre_develop:'显影前',golden_clean:'标准件',post_spray:'喷洗后',recheck:'复检'};
let deliveries=new Map();
let strokeBusy=false,proposalInfo=null;
function optionalTick(id,text){
 const line=checkbox(id,text);line.querySelector('input').required=false;return line;
}
function alertBar(text,bad=false){
 clearTimeout(toastTimer);const t=$('toast');t.textContent=text;t.hidden=false;t.classList.toggle('error',bad);
 toastTimer=setTimeout(()=>{t.hidden=true;},bad?6400:3200);
}
function textField(label,id,opts={}){
 const line=el('label','',label), input=el(opts.textarea?'textarea':'input');input.id=id;
 input.maxLength=opts.textarea?500:64;Object.assign(input,opts);line.append(input);return line;
}
function checkbox(id,caption){
 const label=el('label','check'),c=el('input');c.type='checkbox';c.id=id;c.required=true;label.append(c,el('span','',caption));return label;
}
function dialog(title,entries,submitLabel,action,required=false){
 const d=$('modal');
 $('dialogTitle').textContent=title;
 $('cancel').textContent='取消';$('confirm').hidden=false;
 $('dialogBody').replaceChildren(...entries.map(e=>typeof e==='string'?el('p','',e):e));
 $('dialogError').textContent='';$('cancel').hidden=$('dismiss').hidden=required||!action;
 $('confirm').textContent=submitLabel;$('confirm').disabled=false;
 d.oncancel=e=>{if(required||$('confirm').disabled)e.preventDefault();};
 $('cancel').onclick=$('dismiss').onclick=()=>{if(!$('confirm').disabled)d.close();};
 $('form').onsubmit=async e=>{
  e.preventDefault();if($('confirm').disabled||$('confirm').hidden)return;
  $('confirm').disabled=true;$('dialogError').textContent='';
  const prior=$('form').onsubmit;
  try{if(action)await action();if(prior===$('form').onsubmit)d.close();}
  catch(err){$('dialogError').textContent=err.message;}
  finally{$('confirm').disabled=false;}
 };
 if(!d.open)d.showModal();
 const first=$('dialogBody').querySelector('input:required,textarea:required');if(first)first.focus();
}
function clearSession(){
 change++;state={items:[],jobs:[],capabilities:{}};activeId=null;item=null;photo=null;
 maskCache.clear();instances=[];marks=[];history=[];dirty=false;shown=[];authRequired=true;
 if($('queuePanel').open)closeQueue(true);$('queue').replaceChildren();$('instances').replaceChildren();$('job').textContent='';$('progressText').textContent='等待登录';
 deliveries.clear();$('source').value='all';$('deliveryOptions').replaceChildren();renderDeliveries();phone.hidden=true;updateUI();redraw();
}
function login(){
 if(authRequired&&$('token'))return;
 clearSession();
 dialog('连接微觅工作台',['在游戏本上打开「连接手机」，输入一次性配对码。',textField('配对码','token',{required:true,type:'password',autocomplete:'one-time-code'})],'连接',async()=>{
  await api('/api/login',{token:$('token').value.trim()});
  authRequired=false;$('token').value='';setTimeout(()=>refresh(true),0);
 },true);
}
async function connectDevice(){
 if(!state.local){
  if(!canLeave())return;
  dialog('断开当前设备',['断开后需要重新配对。'],'断开',async()=>{
   await api('/api/logout',{});login();
  });return;
 }
 if(!state.remote_url){dialog('连接手机',['专网入口未开启。请在游戏本上以专网模式启动工作台，并在同一 Tailscale 网络使用手机或电脑访问。'],'知道了');return;}
 try{
  const pair=await api('/api/pair',{});
  const code=el('strong','pairCode',pair.token);
  dialog('连接手机或电脑',['在同一 Tailscale 专网下，用浏览器打开以下地址。',el('p','pairUrl',pair.url),'输入下面的一次性配对码，有效期 '+Math.ceil(pair.expires_in/60)+' 分钟。',code],'关闭');
  $('modal').addEventListener('close',()=>code.remove(),{once:true});
 }catch(e){alertBar(e.message,true);}
}
async function api(url,payload){
 const options={cache:'no-store',credentials:'same-origin'};
 if(payload!==undefined)Object.assign(options,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF':state.csrf||''},body:JSON.stringify(payload)});
 let response;
 try{response=await fetch(url,options);}catch{throw Error('连接中断，请检查审核服务后重试。');}
 const result=await response.json().catch(()=>null);
 if(response.status===401&&url!=='/api/login')login();
 if(!response.ok||!result){
  const e=Error(result?.error||'请求未完成，状态码 '+response.status); e.code=response.status;throw e;
 }
 return result;
}
const jobs = ()=>new Map((state.jobs||[]).map(j=>[j.id,j]));
const running = j=>['running','queued'].includes(j?.state);
const stageOf=(i,j)=>running(j)?j.state:j?.state==='error'?'failed':i.status;
function changed(){return dirty||marks.length>0||!!gesture?.stroke;}
function canLeave(){
 if(busy){alertBar('操作进行中，请稍候。');return false;}
 return !changed()||window.confirm('当前图片还有未保存的标注，确定放弃修改吗？');
}
let pane='inspect', libraryFilters=null, comparing=false;
function setTheme(value){
 const dark=value==='dark';
 document.documentElement.dataset.theme=dark?'dark':'light';
 const label=dark?'切换浅色模式':'切换深色模式';
 $('theme').replaceChildren(icon(dark?'sun':'moon'));
 $('theme').title=label;$('theme').setAttribute('aria-label',label);
 document.querySelector('meta[name="theme-color"]').content=dark?'#060607':'#fafaf9';
}
let preference;
try{preference=localStorage.getItem('mcv-theme');}catch{}
setTheme(preference||'dark');
$('theme').onclick=()=>{
 const value=document.documentElement.dataset.theme==='dark'?'light':'dark';
 setTheme(value);
 try{localStorage.setItem('mcv-theme',value);}catch{}
};
function captureLabel(record,compact=false){
 if(!record)return '';
 if(record.source==='inbox'&&photoTime(record)){
  const time=new Date(photoTime(record));
  return arrivalTime(time)+':'+fmt(time.getSeconds())+(compact?'':' 拍摄');
 }
 const match=record.name.match(/(\d{4})(\d{2})(\d{2})[_T](\d{2})(\d{2})(\d{2})(Z?)/);
 if(!match)return compact?record.name:sourceName(record);
 const [,,month,day,hh,mm,ss,utc]=match;
 if(compact&&record.source==='inbox')return month+'/'+day+' '+hh+':'+mm+':'+ss+(utc?' UTC':'');
 return Number(month)+' 月 '+Number(day)+' 日  '+hh+':'+mm+':'+ss+(utc?' UTC':'');
}
function updatePane(){
 const details=pane==='details',editing=pane==='edit';
 $('details').hidden=!details;$('workPane').hidden=details;
 document.querySelector('.modes').hidden=details;
 $('editTools').hidden=!editing;
 $('detailOpen').setAttribute('aria-expanded',String(details));
 pressed('editMode',editing);pressed('inspectMode',!editing);
 document.querySelector('.inspector').dataset.pane=pane;
}
function navigate(next){
 if(next===pane)return;
 if(marks.length){alertBar('请先完成或取消当前绘制。');return;}
 pane=next;
 if(pane!=='edit'){tool='pan';replacing=false;cursor=null;}
 updateUI();redraw();
 $('workPane').scrollTop=0;
 if(pane==='details')$('detailBack').focus();
}
$('inspectMode').onclick=()=>navigate('inspect');
$('editMode').onclick=()=>navigate('edit');
$('detailOpen').onclick=()=>navigate(pane==='details'?'inspect':'details');
$('detailBack').onclick=()=>{navigate('inspect');$('detailOpen').focus();};
$('caution').onclick=()=>navigate('details');
$('quickProcess').onclick=()=>processImages(false);
function toggleFocus(){
 const on=document.body.classList.toggle('focusView');
 const label=on?'返回审核':'专注看图';
 pressed('focusView',on);$('focusView').title=label;$('focusView').setAttribute('aria-label',label);
 $('focusView').replaceChildren(icon(on?'collapse':'expand'));
}
$('focusView').onclick=toggleFocus;
function stopComparing(){
 if(comparing){comparing=false;setOverlay(true);}
}
window.addEventListener('blur',stopComparing);
window.addEventListener('keyup',e=>{if(e.code==='KeyM')stopComparing();});
// Render an unmodified crop from the original, independent of the annotation overlay.
function cropPreview(instance){
 const c=el('canvas','crop');c.width=c.height=120;c.setAttribute('aria-hidden','true');
 const b=bounds(instance);if(!photo||!b)return c;
 const [l,t,r,bottom]=b;
 const size=Math.min(photo.width,photo.height,Math.max(44,(r-l+1)*1.8,(bottom-t+1)*1.8));
 const x=Math.max(0,Math.min(photo.width-size,(l+r+1-size)/2));
 const y=Math.max(0,Math.min(photo.height-size,(t+bottom+1-size)/2));
 c.getContext('2d').drawImage(photo,x,y,size,size,0,0,120,120);
 return c;
}
function photoTime(row){
 return Date.parse(row.capture?.captured_at)||0;
}
function arrivalTime(value){
 const d=new Date(value);
 return Number.isNaN(d.getTime())?'':[fmt(d.getMonth()+1)+'/'+fmt(d.getDate()),fmt(d.getHours())+':'+fmt(d.getMinutes())].join(' ');
}
function indexDeliveries(){
 const previous=$('source').value,groups=new Map();
 for(const i of state.items){
  if(i.source!=='inbox'||!i.group)continue;
  if(!groups.has(i.group))groups.set(i.group,{name:i.group,rows:[],time:''});
  const group=groups.get(i.group);group.rows.push(i);
  if(i.imported_at>group.time)group.time=i.imported_at;
 }
 deliveries=new Map([...groups].sort((a,b)=>b[1].time.localeCompare(a[1].time)));
 const options=$('deliveryOptions');options.replaceChildren();
 for(const g of deliveries.values()){
  g.rows.sort((a,b)=>photoTime(a)-photoTime(b));
  options.append(new Option([g.rows[0].capture?.batch_id,'#'+g.name.slice(-6),g.rows.length+' 张'].filter(Boolean).join(' · '),'group:'+g.name));
 }
 options.hidden=!deliveries.size;
 $('source').value=previous.startsWith('group:')&&!deliveries.has(previous.slice(6))?'inbox':previous;
}
function renderDeliveries(){
 const source=$('source').value,current=source.startsWith('group:');
 const group=current?deliveries.get(source.slice(6)):deliveries.values().next().value;
 const strip=$('delivery'),issues=state.ingest?.errors||[];
 const receiver=state.receiver;
 const watch=receiver?(receiver.watch_active?(receiver.ready?'自动收件中':'收件暂不可用，正在重试'):'自动收件未开启'):'';
 const last=receiver?.last_scan?(' · 上次检查 '+arrivalTime(receiver.last_scan)):'';
 strip.hidden=!group&&source!=='inbox'&&!issues.length&&(!receiver||receiver.ready);
 $('deliveryErrors').replaceChildren(...issues.map(issue=>el('div','',issue.name+' · '+issue.reason)));
 $('deliveryErrors').hidden=!issues.length;
 $('deliveryStack').replaceChildren();
 $('onlyDelivery').hidden=!group;
 const title=group?('触屏收件 · '+(current?'本组':'最新')+' '+group.rows.length+' 张'):'触屏收件';
 $('deliveryTitle').textContent=title+(watch?' · '+watch:'');
 $('deliveryTitle').title=watch+last;
 if(!group){
  $('deliveryNote').textContent=receiver&&!receiver.watch_active?'请在游戏本启动自动收件':'等待触屏发送选中的照片'+last;
  $('deliveryNote').title='';$('onlyDelivery').onclick=null;return;
 }
 const meta=group.rows[0].capture;
 const pending=issues.some(issue=>issue.name===group.name&&issue.reason.includes('回执'));
 const note=[pending?'回执待核对':null,meta?.simulation_only?'隔离演练':null,meta?.design_id,meta?.batch_id,meta?.part_id,'#'+group.name.slice(-6),arrivalTime(group.time)+' 入库'].filter(Boolean).join(' · ');
 $('deliveryNote').textContent=note;$('deliveryNote').title=group.name;
 for(const row of group.rows.slice(0,3)){
  const thumb=el('img');thumb.alt='';thumb.src=pathFor(row.id)+'?thumb=1';$('deliveryStack').append(thumb);
 }
 $('onlyDelivery').textContent=current?'所有收件':'只看这组';
 $('onlyDelivery').onclick=()=>{
  $('source').value=current?'inbox':'group:'+group.name;
  $('state').value='all';$('search').value='';queue();$('queue').scrollTop=0;
 };
}
function openQueue(){
 const d=$('queuePanel');if(d.open||busy)return;
 libraryFilters=[$('source').value,$('state').value,$('search').value];
 d.showModal();
 const row=$('queue').querySelector('.selected');
 if(row){row.scrollIntoView({block:'nearest'});row.focus({preventScroll:true});}
 else $('queueClose').focus();
}
function closeQueue(apply=false){
 if(!apply&&libraryFilters){
  [$('source').value,$('state').value,$('search').value]=libraryFilters;
  queue();
 }
 libraryFilters=null;$('queuePanel').close();
}
$('queuePanel').oncancel=e=>{e.preventDefault();closeQueue();};
$('search').onkeydown=e=>{
 if(e.key==='Escape'){e.preventDefault();e.stopPropagation();closeQueue();}
};
$('queuePanel').onclick=e=>{if(e.target===$('queuePanel'))closeQueue();};
function queue(render=true){
 const source=$('source').value,status=$('state').value,search=$('search').value.trim().toLowerCase(), jobMap=jobs();
 shown=state.items.filter(i=>
  (source==='all'||(source==='camera'?isTouch(i):source==='inbox'?i.source==='inbox':
   source.startsWith('group:')?i.source==='inbox'&&i.group===source.slice(6):i.material===source))&&
  (status==='all'||stageOf(i,jobMap.get(i.id))===status)&&
  [i.name,i.group,i.id,sourceName(i),i.capture?.batch_id,i.capture?.design_id,i.capture?.part_id,i.capture?.notes].join(' ').toLowerCase().includes(search)
 );
 if(source==='inbox'||source.startsWith('group:'))shown.sort((a,b)=>
  (deliveries.get(b.group)?.time||'').localeCompare(deliveries.get(a.group)?.time||'')||photoTime(a)-photoTime(b));
 $('count').textContent=shown.length;
 const index=shown.findIndex(i=>i.id===activeId);
 $('position').textContent=index<0?'— / '+shown.length:fmt(index+1)+' / '+shown.length;
 $('prev').disabled=index<=0||busy;$('next').disabled=index+1>=shown.length||busy;
 const pending=shown.filter(i=>i.material==='resin'&&i.status==='pending'&&!running(jobMap.get(i.id)));
 $('batch').disabled=!pending.length||busy||loading;
 $('batch').title='仅处理当前筛选中未处理的树脂图，共 '+pending.length+' 张';
 if(!render)return;
 renderDeliveries();
 const list=$('queue'),scroll=list.scrollTop,focused=document.activeElement?.dataset?.id;
 const existing=new Map(Array.from(list.children).map(n=>[n.dataset.id,n]));
 const fragment=document.createDocumentFragment();
 shown.forEach(i=>{
  const stage=stageOf(i,jobMap.get(i.id));
  let row=existing.get(i.id);
  if(!row){
   row=el('button','item');row.dataset.id=i.id;
   const thumb=el('img');thumb.alt='';thumb.loading='lazy';thumb.src=pathFor(i.id)+'?thumb=1';
   const info=el('div'),small=el('small');
   small.append(el('span','',roles[i.capture?.role]||(isTouch(i)?'触摸屏':materials[i.material]||'样本')),el('em'));
   info.append(el('strong','',captureLabel(i,true)),small);
   if(i.source==='inbox'&&Number.isFinite(i.capture?.light_percent))
    info.append(el('span','captureLight','照明 '+i.capture.light_percent+'%'));
   row.append(thumb,info);
   row.title=[i.group,i.name,i.capture?.notes].filter(Boolean).join(' · ');
   row.onclick=()=>{
    if((i.id!==activeId||conflict)&&!canLeave())return;
    closeQueue(true);
    if(i.id!==activeId||!photo||conflict)openItem(i.id,true);
   };
  }
  row.classList.toggle('selected',i.id===activeId);row.setAttribute('aria-current',String(i.id===activeId));
  const tag=row.querySelector('em');tag.textContent=statuses[stage]||stage;tag.dataset.status=stage;
  fragment.append(row);
 });
 if(!shown.length)fragment.append(el('p','message',source==='inbox'&&!deliveries.size?'尚未收到采集组。旧版单张拍照请在「触摸屏」中查看。':state.items.length?'没有匹配的样本，请调整筛选。':'队列为空，等待触屏发送照片。'));
 list.replaceChildren(fragment);list.scrollTop=scroll;
 if(focused&&$('queuePanel').open)existing.get(focused)?.focus({preventScroll:true});
}
function summary(){
 const items=state.items.filter(i=>i.material!=='plastic'),done=items.filter(i=>i.status==='verified').length,total=items.length;
 $('progressText').textContent='已通过 '+done+' / 可审 '+total;
 $('progress').title='可审核 '+total+' 张，已排除 '+(state.items.length-total)+' 张塑料对照图';
 $('progressBar').max=total||1;$('progressBar').value=done;
 const runs=state.jobs||[],waiting=runs.filter(running).length,errors=runs.filter(j=>j.state==='error').length;
 const finished=runs.filter(j=>j.state==='done'&&Number.isFinite(j.seconds));
 const average=finished.length?finished.reduce((v,j)=>v+j.seconds,0)/finished.length:null;
 $('job').textContent=[waiting?'排队和处理 '+waiting+' 张':'',errors?'失败 '+errors+' 张':'',average!=null?'本轮平均 '+secs(average):''].filter(Boolean).join(' · ');
 const local=state.local;phone.hidden=false;phone.className='subtle';phone.title=local?'连接手机，配对码有效期 5 分钟':'断开当前设备';
 phone.setAttribute('aria-label',local?'连接手机':'断开当前设备');
 phone.replaceChildren(icon(local?'phone':'logout'),el('span','',local?'连接手机':'断开设备'));
}
async function refresh(force=false){
 if(refreshing||authRequired)return;refreshing=true;
 try{
  const next=await api('/api/state');if(authRequired)return;
  // Keep the sample groups in backend order. Within the historical touchscreen
  // collection use the UTC capture timestamp encoded in camera-YYYYMMDDTHHMMSSZ.
  const captures=next.items.filter(i=>i.source==='touch').sort((a,b)=>b.name.localeCompare(a.name));
  let captureIndex=0;next.items=next.items.map(i=>i.source==='touch'?captures[captureIndex++]:i);
  const old=state;state=next;
  if(reviewLink&&next.items.some(r=>r.has_report&&r.status==='draft')){
   $('source').value='resin';$('state').value='draft';
  }
  const offline=state.receiver&&!state.receiver.ready;
  $('connect').className=offline?'status error':'status ok';
  $('connect').textContent=offline?'收件暂停':state.local?'本机在线':'远程在线';
  $('connect').title=state.receiver?(state.receiver.watch_active?'自动收件 · 上次检查 '+(arrivalTime(state.receiver.last_scan)||'等待扫描'):'自动收件未开启'):'审核服务连接状态';
  const changedList=force||openInbox||JSON.stringify(old.receiver)!==JSON.stringify(next.receiver)||JSON.stringify(old.ingest?.errors)!==JSON.stringify(next.ingest?.errors)||JSON.stringify(old.items)!==JSON.stringify(next.items)||JSON.stringify(old.jobs)!==JSON.stringify(next.jobs);
  if(changedList){
   const prior=deliveries;indexDeliveries();
   if(openInbox)$('source').value='inbox';
   const arrivals=[...deliveries.values()].filter(group=>!prior.has(group.name));
   if(old.storage&&arrivals.length&&!$('queuePanel').open&&!$('modal').open&&!changed())
    alertBar('触屏新到 '+arrivals.length+' 组 · '+arrivals.reduce((n,g)=>n+g.rows.length,0)+' 张，打开样本库查看');
   summary();queue();if(!strokeBusy)updateUI();
   if(openInbox){openInbox=false;openQueue();}
  }
  const fresh=state.items.find(i=>i.id===activeId);
  if(!loading&&!busy&&!$('modal').open&&!$('queuePanel').open){
   if(!item&&!activeId&&!shown.length){
    $('emptyTitle').textContent=state.items.length?'暂无匹配样本':'采集队列为空';
    $('emptyNote').textContent=state.items.length?'更换筛选条件后再试。':'在触屏上选好照片并发送，工作台将自动接收。';
   }
   if(!item&&!activeId&&shown.length){
    const chosen=reviewLink&&state.items.filter(r=>r.has_report)[Number(reviewLink)-1];
    reviewLink=null;
    await openItem((shown.find(r=>r.id===chosen?.id)||shown[0]).id,true);
   }
   else if(item&&fresh&&fresh.revision!==item.revision){
    if(changed()){conflict=true;updateUI();}else await openItem(fresh.id,true);
   }
  }
 }catch(e){
  $('connect').textContent='已断开';$('connect').className='status error';
  if(state.receiver){state.receiver.ready=false;$('deliveryTitle').textContent='收件状态未知 · 正在重连';}
  if(!item&&!authRequired){$('emptyTitle').textContent='无法读取队列';$('emptyNote').textContent=e.message;}
  if(force&&!authRequired)alertBar(e.message,true);
 }finally{refreshing=false;}
}
function readImage(src){
 return new Promise((resolve,reject)=>{
  const im=new Image();im.onload=()=>resolve(im);im.onerror=()=>reject(Error('图像载入失败，请重新打开。'));im.src=src;
 });
}
async function warmMasks(){
 const token=change;
 maskError=false;
 const live=new Set([...instances,...history.flatMap(h=>h.instances)].map(s=>s.mask).filter(Boolean));
 if(!strokeBusy)for(const key of maskCache.keys())if(!live.has(key))maskCache.delete(key);
 await Promise.all(instances.filter(s=>s.mask&&!maskCache.has(s.mask)).map(async s=>{
  try{
   const im=await readImage('data:image/png;base64,'+s.mask);
   if(token!==change)return;
   if(im.naturalWidth!==item.width||im.naturalHeight!==item.height)throw Error();
   const c=document.createElement('canvas');c.width=im.naturalWidth;c.height=im.naturalHeight;
   const cc=c.getContext('2d');cc.drawImage(im,0,0);
   const data=cc.getImageData(0,0,c.width,c.height);
   let l=c.width,t=c.height,r=-1,b=-1;
   for(let i=0;i<data.data.length;i+=4){
    data.data[i+3]=data.data[i];
    if(!data.data[i])continue;
    const x=(i/4)%c.width,y=Math.floor(i/4/c.width);l=Math.min(l,x);r=Math.max(r,x);t=Math.min(t,y);b=Math.max(b,y);
   }
   if(r<0)throw Error('空掩码');
   cc.putImageData(data,0,0);cc.globalCompositeOperation='source-in';
   maskCache.set(s.mask,{c,cc,color:null,bounds:[l,t,r,b]});
  }catch{if(change===token)maskError=true;}
 }));
 if(token===change){redraw();updateUI();}
}
function resetEditor(){
 comparing=preview=revising=replacing=false;cursor=null;proposalInfo=null;pane='inspect';
 photo=null;item=null;selection=null;marks=[];instances=[];history=[];maskCache.clear();
 maskError=conflict=dirty=false;elapsed=0;segmentTime=null;tool='pan';autoFit=true;overlay=true;gesture=null;pointers.clear();
}
async function openItem(id,force=false){
 if(!id||(!force&&id===activeId&&photo&&!conflict))return;
 if(!force&&!canLeave())return;
 const token=++change;resetEditor();activeId=id;loading=true;
 $('emptyTitle').textContent='正在载入原图';$('emptyNote').textContent='';
 updateUI();queue();redraw();
 const row=$('queue').querySelector('.selected');if(row)row.scrollIntoView({block:'nearest'});
 try{
  const [record,image]=await Promise.all([api('/api/item/'+encodeURIComponent(id)),readImage(pathFor(id))]);
  if(token!==change)return;
  if(record.width!==image.naturalWidth||record.height!==image.naturalHeight)throw Error('原图尺寸与登记不符，已暂停编辑。');
  item=record;photo=image;instances=[...(record.instances||[])];clock=Date.now();fit();
  // Only an untouched, first machine draft starts in report preview. A saved
  // human revision always wins, even when a matching comparison exists.
  if(state.items.find(r=>r.id===id)?.has_report&&record.revision===1&&record.action==='process'){
   try{
    const result=await api('/api/candidate',{id,revision:record.revision});
    if(token!==change)return;
    instances=result.instances;proposalInfo=result.provenance;preview=true;
   }catch(e){if(token!==change)return;alertBar('预览不可用，已显示原记录。'+e.message,true);}
  }
  await warmMasks();
 }catch(e){
  if(token===change){
   $('emptyTitle').textContent='打开样本失败';$('emptyNote').textContent=e.message+' 请在队列中点选图片重试。';
   alertBar(e.message,true);
  }
 }finally{if(token===change){loading=false;updateUI();queue(false);redraw();}}
}
async function pendingVersion(){
 if(!item||busy||loading||!canLeave())return;
 const {id,revision}=item,previous=preview;
 busy=true;updateUI();
 try{
  const next=previous?item:await api('/api/candidate',{id,revision});
  if(item?.id!==id)return;
  instances=next.instances||[];proposalInfo=previous?null:next.provenance;preview=!previous;tool='pan';dirty=false;history=[];marks=[];
  selection=null;replacing=false;setOverlay(true);fit();await warmMasks();
 }catch(e){alertBar(e.message,true);}
 finally{busy=false;updateUI();}
}
$('loadReport').onclick=pendingVersion;
$('revise').onclick=()=>{revising=true;pane='edit';updateUI();};
function move(delta){
 const i=shown.findIndex(s=>s.id===activeId);if(shown[i+delta])openItem(shown[i+delta].id);
}
function fit(){
 if(!photo)return;
 const w=canvas.clientWidth,h=canvas.clientHeight;
 const padding=w>600?12:4;
 fitScale=Math.max(.001,Math.min((w-padding)/photo.width,(h-padding)/photo.height));
 view={x:(w-photo.width*fitScale)/2,y:(h-photo.height*fitScale)/2,z:fitScale};autoFit=true;redraw();
}
function zoom(z,x=canvas.clientWidth/2,y=canvas.clientHeight/2){
 if(!photo)return;
 z=Math.max(fitScale*.3,Math.min(Math.max(8,fitScale*8),z));
 view.x=x-(x-view.x)*z/view.z;view.y=y-(y-view.y)*z/view.z;view.z=z;autoFit=false;redraw();
}
function bounds(s){
 if(s.polygon?.length){
  const xs=s.polygon.map(v=>v[0]),ys=s.polygon.map(v=>v[1]);
  return [Math.min(...xs),Math.min(...ys),Math.max(...xs),Math.max(...ys)];
 }
 return maskCache.get(s.mask)?.bounds||s.box;
}
function focusInstance(i){
 if(busy||marks.length){alertBar('请先完成当前操作。');return;}
 if(isBrush())tool='pan';
 replacing=false;cursor=null;
 const box=bounds(instances[i]);
 if(!box)return;
 setOverlay(true);
 if(selection===i){selection=null;fit();}
 else{
  const [x1,y1,x2,y2]=box,w=canvas.clientWidth,h=canvas.clientHeight;
  const z=Math.max(fitScale,Math.min(Math.max(fitScale*2,10),w*.47/(x2-x1+1),(h-12)*.5/(y2-y1+1)));
  view={x:(w-(x1+x2+1)*z)/2,y:(h-(y1+y2+1)*z)/2-4,z};
  autoFit=false;selection=i;redraw();
 }
 updateUI();
 const focused=$('instances').children[i]?.querySelector('.objname');
 if(focused&&pane!=='details'&&!document.body.classList.contains('focusView')){
  focused.focus({preventScroll:true});
  if(pane==='edit'&&selection!=null)$('workPane').scrollTop=0;
  else focused.scrollIntoView({block:'nearest',inline:'nearest'});
 }
}
// Number chips, leaders and corner brackets are measured in screen pixels.
// Keep both endpoints outside the object. Never export display aids as annotations.
function drawGuides(w,h){
 const rects=instances.map((s,i)=>{
  if(s.origin==='human_substrate')return null;
  const b=bounds(s);if(!b)return null;
  const [l,t,r,bottom]=b,z=view.z;
  return {i,l:l*z+view.x-5,r:(r+1)*z+view.x+5,t:t*z+view.y-5,b:(bottom+1)*z+view.y+5};
 }).filter(r=>r&&r.r>0&&r.l<w&&r.b>0&&r.t<h);
 const overlap=(a,b)=>a.l<b.r&&a.r>b.l&&a.t<b.b&&a.b>b.t;
 const stage=canvas.getBoundingClientRect();
 const reserved=Array.from(document.querySelectorAll('#stage .float:not([hidden])')).map(n=>{
  const r=n.getBoundingClientRect();return {l:r.left-stage.left-4,r:r.right-stage.left+4,t:r.top-stage.top-4,b:r.bottom-stage.top+4};
 });
 const used=[...rects,...reserved];
 const stroke=(color,width)=>{
  ctx.strokeStyle='rgba(12,24,34,.83)';ctx.lineWidth=width+2;ctx.stroke();
  ctx.strokeStyle=color;ctx.lineWidth=width;ctx.stroke();
 };
 ctx.save();ctx.lineCap='round';ctx.lineJoin='round';ctx.textAlign='center';ctx.textBaseline='middle';
 ctx.font='bold 13px Georgia,serif';
 rects.sort((a,b)=>(b.i===selection)-(a.i===selection));
 for(const target of rects){
  const {i,l,t,r,b}=target,color=isBox(instances[i])?hintBlue:colors[instances[i].cls],active=i===selection;
  const len=Math.min(9,(r-l)*.3,(b-t)*.3);
  ctx.beginPath();
  for(const x of [l,r])for(const y of [t,b]){
   ctx.moveTo(x+(x===l?len:-len),y);ctx.lineTo(x,y);ctx.lineTo(x,y+(y===t?len:-len));
  }
  stroke(active?'#fff':color,active?2.3:1.6);
  const text=fmt(i+1),bw=Math.max(29,ctx.measureText(text).width+13),bh=21;
  let chip;
  for(const distance of [18,34,52]){
   for(const [dx,dy] of [[1,-1],[-1,-1],[1,1],[-1,1],[1,0],[-1,0],[0,-1],[0,1]]){
    const x=dx===1?r:dx===-1?l:(l+r)/2,y=dy===1?b:dy===-1?t:(t+b)/2;
    const cx=x+dx*(distance+bw/2+5),cy=y+dy*(distance+bh/2);
    const area={l:cx-bw/2,r:cx+bw/2,t:cy-bh/2,b:cy+bh/2};
    if(area.l<5||area.r>w-5||area.t<5||area.b>h-5||used.some(a=>overlap(a,area)))continue;
    const leg={l:Math.min(x,cx),r:Math.max(x,cx),t:Math.min(y,cy),b:Math.max(y,cy)};
    if(used.some(a=>a!==target&&overlap(a,leg)))continue;
    chip={...area,x,y,cx,cy,dx,dy,i};break;
   }
   if(chip)break;
  }
  if(!chip)continue;
  const {x,y,cx,cy,dx,dy}=chip;
  ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(cx-dx*(bw/2+5),cy);ctx.lineTo(cx,cy);stroke(color,1.35);
  ctx.beginPath();ctx.roundRect(chip.l,chip.t,bw,bh,5);
  ctx.fillStyle=active?color:'#1b1d23fa';ctx.fill();ctx.strokeStyle=active?'#fff':color;ctx.lineWidth=1.4;ctx.stroke();
  ctx.fillStyle=active?'#0e1a26':'#fff';ctx.fillText(text,cx,cy+.5);
  guideHits.push(chip);used.push({l:chip.l-4,r:chip.r+4,t:chip.t-4,b:chip.b+4});
 }
 ctx.restore();
}
function redraw(){
 guideHits=[];
 const {clientWidth:w,clientHeight:h}=canvas;
 const dpr=Math.min(3,window.devicePixelRatio||1);
 if(canvas.width!==Math.round(w*dpr)||canvas.height!==Math.round(h*dpr)){canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);}
 ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);
 $('empty').hidden=!!photo;
 ref.hidden=$('referenceTag').hidden=$('overlayTag').hidden=!paired||!photo;
 if(!photo){refCtx.clearRect(0,0,ref.width,ref.height);return;}
 if(paired){
  if(ref.width!==canvas.width||ref.height!==canvas.height){ref.width=canvas.width;ref.height=canvas.height;}
  refCtx.setTransform(dpr,0,0,dpr,0,0);refCtx.clearRect(0,0,w,h);
  refCtx.save();refCtx.translate(view.x,view.y);refCtx.scale(view.z,view.z);
  refCtx.imageSmoothingEnabled=view.z<2;refCtx.drawImage(photo,0,0);refCtx.restore();
  $('overlayTag').textContent=overlay?(preview?'V2.1 草稿':'标注'):'原图';
 }
 const {x,y,z}=view;$('scale').textContent=Math.round(z*100)+'%';
 ctx.save();ctx.translate(x,y);ctx.scale(z,z);ctx.imageSmoothingEnabled=z<2;
 ctx.drawImage(photo,0,0);ctx.beginPath();ctx.rect(0,0,photo.width,photo.height);ctx.clip();
 if(overlay){
  const priority=[2,1,0,255];
  const ordered=instances.map((s,i)=>[s,i]).sort((a,b)=>priority.indexOf(a[0].cls)-priority.indexOf(b[0].cls));
  for(const [s,i] of ordered){
   const color=colors[s.cls],selected=i===selection;
   ctx.save();ctx.strokeStyle=selected?'#fff':color;ctx.lineWidth=(selected?2.7:1.6)/z;ctx.fillStyle=color;
   if(s.mask){
    const m=maskCache.get(s.mask);
    if(m){if(m.color!==color){m.cc.fillStyle=color;m.cc.fillRect(0,0,m.c.width,m.c.height);m.color=color;}
     ctx.globalAlpha=selected?.72:s.origin==='human_substrate'?.09:.48;ctx.drawImage(m.c,0,0);ctx.globalAlpha=1;}
   }else if(s.polygon?.length){
    ctx.beginPath();s.polygon.forEach(([px,py],k)=>k?ctx.lineTo(px,py):ctx.moveTo(px,py));ctx.closePath();
    ctx.globalAlpha=selected?.55:.3;ctx.fill();ctx.globalAlpha=1;ctx.stroke();
   }
   if(s.box&&!s.polygon&&!s.mask){
    const [x1,y1,x2,y2]=s.box;
    ctx.strokeStyle=hintBlue;ctx.lineWidth=2/z;ctx.setLineDash([6/z,4/z]);ctx.strokeRect(x1,y1,x2-x1+1,y2-y1+1);
   }
   ctx.restore();
  }
  if(gesture?.stroke){
   const {points,radius,mode}=gesture.stroke;
   ctx.save();ctx.lineCap='round';ctx.lineJoin='round';ctx.globalAlpha=.66;
   ctx.strokeStyle=mode==='erase'?'#ff5d68':colors[instances[selection]?.cls]||'#fff';
   ctx.lineWidth=2*radius+1;ctx.beginPath();ctx.moveTo(...points[0]);
   for(const [px,py] of points)ctx.lineTo(px+.01,py+.01);
   ctx.stroke();ctx.restore();
  }
  if(isBrush()&&cursor&&inside(cursor)){
   ctx.beginPath();ctx.arc(cursor.px+.5,cursor.py+.5,Number($('radius').value)+.5,0,Math.PI*2);
   ctx.lineWidth=3/z;ctx.strokeStyle='#222';ctx.stroke();ctx.lineWidth=1.5/z;ctx.strokeStyle='#fff';ctx.stroke();
  }
  if(tool==='polygon'&&marks.length){
   ctx.beginPath();marks.forEach(([a,b],k)=>k?ctx.lineTo(a,b):ctx.moveTo(a,b));
   ctx.strokeStyle=colors[cls];ctx.lineWidth=2/z;ctx.stroke();
   if(marks.length>2){ctx.closePath();ctx.fillStyle=colors[cls];ctx.globalAlpha=.19;ctx.fill();ctx.globalAlpha=1;}
  }
  for(const [px,py,t] of marks){
   const poly=tool==='polygon';ctx.beginPath();ctx.arc(px,py,(poly?4:7)/z,0,Math.PI*2);
   ctx.fillStyle=poly?colors[cls]:t?'#19ba8c':'#e6625d';ctx.fill();ctx.strokeStyle='#fff';ctx.lineWidth=1.6/z;ctx.stroke();
   if(!poly){ctx.beginPath();ctx.moveTo(px-3.2/z,py);ctx.lineTo(px+3.2/z,py);
    if(t){ctx.moveTo(px,py-3.2/z);ctx.lineTo(px,py+3.2/z);}ctx.stroke();}
  }
 }
 ctx.restore();
 if(overlay&&showGuides&&!isBrush())drawGuides(w,h);
}
function setOverlay(b){
 overlay=b;pressed('raw',!paired&&!b);pressed('overlay',!paired&&b);pressed('split',paired);
 guides.disabled=!b||!photo;redraw();
}
function showView(mode){
 const wasPaired=paired;paired=mode==='split';$('stage').classList.toggle('paired',paired);
 setOverlay(mode!=='raw');if(paired!==wasPaired)fit();
}
function originalXY(e){
 const r=e.currentTarget.getBoundingClientRect(),x=e.clientX-r.left,y=e.clientY-r.top;
 return {x,y,px:Math.floor((x-view.x)/view.z),py:Math.floor((y-view.y)/view.z)};
}
function inside(p){return item&&p.px>=0&&p.py>=0&&p.px<item.width&&p.py<item.height;}
function pose(){
 const [a,b]=Array.from(pointers.values());if(!a||!b)return null;
 return {x:(a.x+b.x)/2,y:(a.y+b.y)/2,d:Math.max(1,Math.hypot(a.x-b.x,a.y-b.y))};
}
canvas.onpointerdown=e=>{
 if(!photo||busy||loading||e.button>1)return;
 if(e.currentTarget===canvas&&!overlay&&tool!=='pan')return;
 e.currentTarget.setPointerCapture(e.pointerId);
 const p=originalXY(e);pointers.set(e.pointerId,p);
 if(pointers.size>1){gesture={pinch:pose()};return;}
 gesture={...p,startX:view.x,startY:view.y,pan:e.currentTarget===ref||tool==='pan'||e.button===1};
 if(!gesture.pan&&isBrush()&&editable()&&inside(p)&&selection!=null){
  gesture.stroke={mode:tool,radius:Number($('radius').value),points:[[p.px,p.py]]};
  cursor=p;setOverlay(true);
 }
 if(gesture.pan)canvas.classList.add('grabbing');
};
canvas.onpointermove=e=>{
 const p=originalXY(e);$('xy').textContent=inside(p)?'X '+p.px+'　Y '+p.py:'X —　Y —';
 if(e.currentTarget===canvas&&isBrush()){cursor=p;if(!gesture)redraw();}
 if(!gesture||!pointers.has(e.pointerId))return;
 if(gesture.stroke){
  const pts=gesture.stroke.points,last=pts[pts.length-1];
  if(inside(p)&&(last[0]!==p.px||last[1]!==p.py)){pts.push([p.px,p.py]);redraw();}
  return;
 }
 pointers.set(e.pointerId,p);
 if(gesture.pinch){
  const v=gesture.pinch,n=pose();if(!n)return;
  view.x+=n.x-v.x;view.y+=n.y-v.y;zoom(view.z*n.d/v.d,n.x,n.y);gesture.pinch=n;
 }else if(gesture.pan){
  view.x=gesture.startX+p.x-gesture.x;view.y=gesture.startY+p.y-gesture.y;autoFit=false;redraw();
 }
};
function endPointer(e,cancel){
 const g=gesture;gesture=null;pointers.delete(e.pointerId);canvas.classList.remove('grabbing');
 if(!g||cancel||g.pinch||busy||loading||!photo){redraw();return;}
 const pos=originalXY(e);
 if(g.stroke){
  if(inside(pos))g.stroke.points.push([pos.px,pos.py]);
  maskOperation('brush',{strokes:[g.stroke]});return;
 }
 if(e.currentTarget===ref||isBrush())return;
 if(g.pan||tool==='pan'){
  const hit=guideHits.find(a=>pos.x>=a.l-3&&pos.x<=a.r+3&&pos.y>=a.t-3&&pos.y<=a.b+3);
  if(hit&&Math.hypot(g.x-pos.x,g.y-pos.y)<5)focusInstance(hit.i);
  return;
 }
 if(!inside(pos)||Math.hypot(g.x-pos.x,g.y-pos.y)>10||!editable())return;
 setOverlay(true);
 const pt=[pos.px,pos.py];
 if(tool==='polygon'){
  if(marks.length>=3&&Math.hypot(pt[0]-marks[0][0],pt[1]-marks[0][1])*view.z<8){finish();return;}
  marks.push(pt);
 }else marks.push([...pt,tool==='positive'?1:0]);
 updateUI();redraw();
}
canvas.onpointerup=e=>endPointer(e,false);canvas.onpointercancel=e=>endPointer(e,true);
canvas.onlostpointercapture=e=>{if(pointers.has(e.pointerId))endPointer(e,true);};
canvas.onwheel=e=>{if(!photo)return;e.preventDefault();const {x,y}=originalXY(e);zoom(view.z*(e.deltaY<0?1.18:1/1.18),x,y);};
for(const ev of ['onwheel','onpointerdown','onpointermove','onpointerup','onpointercancel','onlostpointercapture'])ref[ev]=canvas[ev];
canvas.onpointerleave=()=>{if(cursor){cursor=null;redraw();}};
let lastSize;
new ResizeObserver(()=>{
 const w=canvas.clientWidth,h=canvas.clientHeight;
 if(!w||!h)return;
 if(autoFit)fit();
 else if(lastSize){
  view.x+=(w-lastSize.w)/2;view.y+=(h-lastSize.h)/2;redraw();
 }
 lastSize={w,h};
}).observe(canvas);
function resetPainting(){tool='pan';replacing=false;cursor=null;marks=[];}
function applyReplacement(i,result){
 const next=instances.slice();
 next[i]={...result,id:instances[i].id,cls:instances[i].cls};
 mutate(next);selection=i;redraw();updateUI();
}
async function maskOperation(operation,extra={}){
 if(!editable()||selection==null||marks.length)return;
 const original=instances,idx=selection,instance=instances[idx],key=item.id;
 if(!instance)return;
 busy=true;strokeBusy=true;
 try{
  const data=await api('/api/'+operation,{id:key,revision:item.revision,instance,...extra});
  if(item?.id!==key||instances!==original||conflict)return;
  if(operation==='tidy'){
   if(!data.filled&&!data.removed){alertBar('轮廓完整，没有孔洞或分离的碎片。');return;}
   // Display the proposed change first. No audit, version or mask is saved yet.
   const next=instances.slice();next[idx]=data.instance;instances=next;
   await warmMasks();redraw();
   const bar=$('currentEdit');bar.hidden=false;
   $('pointCount').textContent='填孔 '+data.filled+' px · 去碎片 '+data.removed+' px';
   $('finish').textContent='采用修整';$('finish').disabled=$('cancelEdit').disabled=false;
   const accept=await new Promise(resolve=>{
    const handle=e=>{if(e.key==='Escape'){e.preventDefault();done(false);}};
    const done=v=>{document.removeEventListener('keydown',handle);resolve(v);};
    $('finish').onclick=()=>done(true);$('cancelEdit').onclick=()=>done(false);
    document.addEventListener('keydown',handle);
   });
   $('finish').onclick=finish;$('cancelEdit').onclick=cancelPoints;
   instances=original;
   if(!accept)return;
  }
  busy=false;applyReplacement(idx,data.instance);
  busy=true;await warmMasks();
 }catch(e){if(e.code===409)conflict=true;alertBar(e.message,true);}
 finally{busy=strokeBusy=false;updateUI();redraw();}
}
function cancelPoints(){marks=[];startTool('pan');}
function jumpTo(i){
 if(selection===i)selection=null;
 if(pane!=='edit'&&editable())navigate('edit');
 focusInstance(i);$('workPane').scrollTop=0;
}
async function checkGeometry(){
 if(!editable()||marks.length)return;
 busy=true;updateUI();
 try{
  const result=await api('/api/contours',{id:item.id,revision:item.revision,instances});
  const rows=result.issues.map(issue=>{
   const idx=instances.findIndex(s=>s.id===issue.id);
   const line=el('button','issue',fmt(idx+1)+'　'+issue.reason);
   line.type='button';line.onclick=()=>{$('modal').close();jumpTo(idx);};return line;
  });
  dialog('检查轮廓',rows.length?
   ['点编号定位。蓝框可补画或删除。碎片与孔洞可先预览「修整」，确认后采用。',...rows]:
   ['现有轮廓可转换。整图是否标全仍需你判断，随后可在训练集里预检。'],'返回修订');
 }catch(e){alertBar(e.message,true);}
 finally{busy=false;updateUI();}
}
$('geometry').onclick=checkGeometry;
$('tidy').onclick=()=>{resetPainting();setOverlay(true);maskOperation('tidy');};
$('radius').oninput=()=>{$('brushWidth').textContent=$('radius').value+' px';redraw();};
$('replace').onclick=()=>{
 if(selection==null||marks.length||!editable())return;
 replacing=!replacing;if(replacing){cls=instances[selection].cls;startTool(state.capabilities.sam?'positive':'polygon');}
 else startTool('pan');
};
function startTool(next){
 if(busy||loading)return;
 if((next==='add'||next==='erase')&&(selection==null||marks.length))return;
 if(next==='pan'||next==='add'||next==='erase')replacing=false;
 cursor=null;
 if(marks.length&&next!=='pan'&&((tool==='polygon')!==(next==='polygon'))){
  if(!confirm('切换工具将清空当前未完成的点，确定切换吗？'))return;marks=[];
 }
 if(next==='pan'&&marks.length){alertBar('请先完成或取消绘制。触屏可用双指平移。');return;}
 tool=next;if(next!=='pan')setOverlay(true);updateUI();redraw();
}
function mutate(next){
 if(!editable())return;
 history.push({instances,dirty,selection});if(history.length>50)history.shift();dirty=true;instances=next;selection=null;replacing=false;
 updateUI();redraw();
}
function undo(){
 if(busy||gesture?.stroke)return;
 if(marks.length)marks.pop();
 else if(history.length){
  const last=history.pop();instances=last.instances;dirty=last.dirty;selection=last.selection;resetPainting();
 }
 updateUI();redraw();
}
function editable(){return item&&photo&&!busy&&!loading&&!conflict&&!maskError&&(item.status!=='verified'||revising)&&item.material!=='plastic'&&!running(jobs().get(item.id));}
function newId(){
 let id=Date.now().toString(36);while(instances.some(s=>s.id===id))id+='x';return id;
}
async function finish(){
 if(!editable()||!marks.length)return;
 if(tool!=='polygon'&&marks.length>128){alertBar('单次最多 128 个点，请撤销多余点。');return;}
 if(tool==='polygon'){
  if(marks.length<3)return;
  const area=Math.abs(marks.reduce((v,[x,y],i)=>{
   const [a,b]=marks[(i+1)%marks.length];return v+x*b-y*a;
  },0))/2;
  if(area<1){alertBar('轮廓太小或交叉，请重新绘制。',true);return;}
  const poly={id:newId(),cls,polygon:marks,origin:'human'};marks=[];
  if(replacing&&selection!=null){resetPainting();applyReplacement(selection,poly);}
  else mutate([...instances,poly]);
  return;
 }
 if(!marks.some(p=>p[2]===1))return;
 const id=item.id,start=performance.now();busy=true;updateUI();
 try{
  const res=await api('/api/segment',{id,points:marks,cls});
  if(item?.id!==id)return;
  if(!res.instances?.length)throw Error('未生成有效掩码，请调整正负点后重试。');
  busy=false;const occupied=new Set(instances.map(i=>i.id));
  const add=res.instances.map(s=>{
   let candidate=s.id||newId();while(occupied.has(candidate))candidate+='x';occupied.add(candidate);
   return {...s,id:candidate};
  });
  const replace=replacing&&selection!=null;
  marks=[];
  if(replace){resetPainting();applyReplacement(selection,add[0]);}else mutate([...instances,...add]);
  busy=true;await warmMasks();
  const time=res.provenance?.seconds??(performance.now()-start)/1000;
  segmentTime=time;alertBar((replace?'已替换当前轮廓':'新增 '+add.length+' 个实例')+'，耗时 '+secs(time)+'。请检查后保存。');
 }catch(e){alertBar(e.message,true);}
 finally{busy=false;updateUI();}
}
function renderObjects(){
 $('objCount').textContent=instances.length;
 const target=$('instances'),scroll=target.scrollTop,left=target.scrollLeft;target.replaceChildren();
 if(!instances.length){
  const empty=el('div','message');empty.append(icon('layers'),el('span','',item?.material==='plastic'?'对照样本':item?'暂无标注':'请在样本库中选图'));target.append(empty);return;
 }
 instances.forEach((s,i)=>{
  const group=el('div','objrow'+(selection===i?' active':''));group.dataset.cls=s.cls;
  group.classList.toggle('blue',isBox(s));
  const focus=el('button','objname'),name=(s.mask?'掩码':s.polygon?'轮廓':'候选框')+' '+fmt(i+1);
  focus.setAttribute('aria-label',name);
  focus.append(cropPreview(s),el('span','regionNo',fmt(i+1)));
  if(pane!=='edit')focus.append(el('i'),el('span','regionClass',isBox(s)?'蓝框待定':types[s.cls]||'不可判'));
  focus.title=selection===i?'恢复全图':'居中放大'+name;focus.setAttribute('aria-pressed',String(i===selection));
  focus.append(icon(selection===i?'fit':'search'));focus.onclick=()=>focusInstance(i);
  const select=el('select');select.setAttribute('aria-label',name+'分类');
  for(const [v,t] of Object.entries(types))select.append(new Option(t,v,false,+v===s.cls));
  select.disabled=!editable()||!!marks.length;select.onchange=()=>mutate(instances.map((inst,n)=>i===n?{...inst,cls:+select.value,origin:'human'}:inst));
  const remove=button('删除'+name,'trash',()=>mutate(instances.filter((_,n)=>n!==i)),'icon remove');remove.disabled=!editable()||!!marks.length;
  group.append(focus);if(pane==='edit')group.append(select,remove);target.append(group);
 });
 target.scrollTop=scroll;target.scrollLeft=left;
}
function updateUI(){
 const j=jobs().get(item?.id),stage=item?stageOf(item,j):'';
 const edit=editable(),blocked=!edit||marks.length>0;
 const boxOnly=instances.some(s=>!s.mask&&!s.polygon),plastic=item?.material==='plastic';
 const verified=item?.status==='verified'&&!revising,sam=!!state.capabilities?.sam;
 const processable=item&&(item.status==='pending'||item.status==='draft'&&(item.action==='process'||item.action==null&&!!item.provenance?.method));
 $('filename').textContent=item?.name||(loading?'正在载入…':'未选择样本');
 $('filename').title=item?.name||'';
 const capture=item?.capture;
 $('fileInfo').textContent=item?[sourceName(item),capture?.simulation_only?'隔离演练':null,roles[capture?.role],capture?.design_id,capture?.part_id,
  capture?.batch_id,capture?.resin_batch,item.group].filter(Boolean).join(' · '):'';
 $('dimensions').textContent=item?item.width+' × '+item.height+' px':'—';
 const machine=preview?proposalInfo?.seconds:(item?.provenance?.report?item.provenance.seconds:item?.seconds||item?.provenance?.seconds);
 const times=[machine?'处理 '+secs(machine):'',segmentTime!=null?'点选 '+secs(segmentTime):'',item?.review_seconds?'审核 '+secs(item.review_seconds):''].filter(Boolean);
 $('timing').textContent=running(j)?statuses[j.state]+'…':j?.state==='error'?'处理失败 · 用时 '+secs(j.seconds):(times.length===1&&machine?secs(machine):times.join(' · '))||'尚无处理计时';
 $('timing').title=$('timing').textContent;
 $('badge').textContent=statuses[stage]||'—';$('badge').dataset.status=stage;
 $('revision').textContent=item?String(item.revision):'';
 $('hint').textContent=verified?'该版本已核验，可切换原图与叠加图对照。':tool==='polygon'?'依次点出轮廓，至少三个顶点。点首点或「完成」闭合。':tool==='positive'||tool==='negative'?'正点选中目标，负点排除周围区域。完成后运行 SAM 分割。':sam?'点选分割，或画多边形。':'可手绘多边形。当前未启用 SAM 点选。';
 const picked=selection!=null?instances[selection]:null;
 const painting=isBrush();
 if(!picked&&painting)resetPainting();
 if(picked&&painting)$('hint').textContent='在标注图上按住拖动，松手更新轮廓。可逐笔撤销。';
 if(replacing)$('hint').textContent='下一次分割或闭合多边形将替换选中的区域，编号与类别不变。';
 $('targetLabel').textContent=picked?'选中 '+fmt(selection+1)+' · '+(isBox(picked)?'蓝框待定':types[picked.cls]):'点选编号后修边';
 for(const name of ['add','erase','tidy','replace']){
  $(name).disabled=blocked||!picked||(isBox(picked)&&['erase','tidy'].includes(name));
  pressed(name,name==='replace'?replacing:tool===name);
 }
 $('geometry').disabled=blocked||!instances.length;
 $('brushSize').hidden=!painting;
 $('revise').hidden=!verified||plastic;
 $('revise').disabled=busy||loading;
 $('exportSet').hidden=!state.local||!state.capabilities?.export_yolo;
 $('exportSet').disabled=busy||loading;
 const known=state.items.find(r=>r.id===item?.id)?.has_report;
 $('versionChooser').hidden=!known||pane!=='inspect'||verified;
 $('versionChooser').dataset.preview=String(preview);
 $('versionInfo').textContent=preview?'V2.1 预览 · 未保存':(item?.provenance?.report?'含 V2.1 修订':'已保存版本')+' · r'+(item?.revision||0);
 $('loadReport').textContent=preview?'看已存版':'载入 V2.1';
 $('loadReport').disabled=blocked;
 for(const key of ['positive','negative','polygon','pan']){
  pressed(key,tool===key);$(key).disabled=key==='pan'?!photo:!edit||(!sam&&key!=='polygon');
 }
 for(const b of document.querySelectorAll('#palette button')){
  b.setAttribute('aria-pressed',String(+b.dataset.cls===cls));b.disabled=!edit||replacing;
 }
 for(const k of ['fit','minus','plus','raw','overlay','scale','split'])$(k).disabled=!photo;
 guides.disabled=!photo||!overlay;
 pressed('raw',!paired&&!overlay);pressed('overlay',!paired&&overlay);pressed('split',paired);
 canvas.classList.toggle('editing',tool!=='pan');
 $('currentEdit').hidden=!marks.length;
 $('pointCount').textContent=tool==='polygon'?marks.length+' 个顶点':'正 '+marks.filter(p=>p[2]).length+' / 负 '+marks.filter(p=>!p[2]).length;
 $('finish').textContent=tool==='polygon'?'完成轮廓':busy?'分割中…':'运行分割';
 $('finish').disabled=!edit||(tool==='polygon'?marks.length<3:!marks.some(p=>p[2]));
 $('cancelEdit').disabled=busy;$('undo').disabled=busy||(!marks.length&&!history.length);
 $('rescan').disabled=busy||loading;
 $('process').disabled=blocked||plastic||!processable||dirty||preview;
 $('process').replaceChildren(icon('scan'),document.createTextNode(running(j)?statuses[stage]:stage==='failed'?'重新处理':item?.status==='draft'?'重新处理':'处理当前图'));
 const provenance=(preview?proposalInfo:item?.provenance)||{},warning=(provenance.warnings||[]),notes=[
  j?.state==='error'?'处理失败，'+(j.error||'请稍后重试。'):null,provenance.method?'来源 '+provenance.method:null,
  Array.isArray(warning)?warning.join('，'):warning,capture?.notes?'采集备注 '+capture.notes:null,item?.note||null,item?.reviewer?'审核人 '+item.reviewer:null
 ].filter(Boolean);
 $('processInfo').textContent=notes.join(' · ');$('processInfo').classList.toggle('error',!!j?.error);
 $('save').disabled=blocked;$('reject').disabled=blocked;
 $('approve').disabled=blocked||plastic||boxOnly;
 const hint=$('notice');hint.classList.toggle('error',conflict||maskError);
 hint.textContent=conflict?'其他设备已更新本图，请重新载入后再审。':maskError?'掩码无法读取，已暂停审核。':!item?'请选择样本。':running(j)?'处理完成后可开始审核。':verified?'已完成核验，当前只读。':plastic?'塑料样本仅供对照，禁止通过。':boxOnly?'蓝框只提示位置。请在修订中补画、替换或删除。':marks.length?'先完成或取消当前绘制。':dirty?'修改尚未保存。':'请核对整幅图，留意漏标和结构误标。';
 if(conflict||maskError){
  const retry=el('button','subtle','重新载入');retry.onclick=()=>{if(canLeave())openItem(item.id,true);};hint.append(retry);
 }
 $('sampleTitle').textContent=item?(isTouch(item)?'触屏样本':(materials[item.material]||'显微')+'样本'):'显微样本';
 $('captureDate').textContent=captureLabel(item);
 $('shortTiming').textContent=running(j)?statuses[j.state]:machine?'处理 '+secs(machine):'';
 $('quickProcess').hidden=!item||item.status!=='pending'||plastic;
 $('quickProcess').disabled=$('process').disabled;
 $('caution').hidden=!item||pane!=='inspect'||(!warning.length&&!j?.error&&!item?.note&&!capture?.notes);
 $('caution').replaceChildren(icon(j?.error?'info':'spark'),document.createTextNode(j?.error?'处理失败，查看详情':capture?.notes?'查看采集备注':item?.note?'查看审核备注':provenance.method?.includes('暗区')?'留意沟槽与阴影':'查看处理提示'),icon('right'));
 $('editMode').disabled=!edit;$('detailOpen').disabled=!item;
 $('notice').hidden=!!(item&&!conflict&&!maskError&&!running(j)&&!verified&&!plastic&&!boxOnly&&!marks.length&&!dirty);
 if(verified||plastic)pane=pane==='edit'?'inspect':pane;
 updatePane();
 renderObjects();queue(false);
}
function updateClock(){
 if(!document.hidden&&photo)elapsed+=(Date.now()-clock)/1000;
 clock=Date.now();
}
function exportSummary(result){
 const details=el('details');
 const entries=Object.entries(result.skipped);
 const total=entries.reduce((n,[,count])=>n+count,0);
 details.append(el('summary','',total+' 张未纳入，查看原因'));
 for(const [why,n] of entries)details.append(el('p','',why+' · '+n+' 张'));
 const verified=new Map(state.items.filter(r=>r.status==='verified').map(r=>[r.id,r]));
 for(const issue of result.issues||[]){
  const row=verified.get(issue.id);if(!row)continue;
  const line=el('button','issue',row.name+' · '+issue.reason);
  line.type='button';line.onclick=()=>{
   if(!canLeave())return;
   $('modal').close();$('source').value=$('state').value='all';$('search').value='';
   queue();openItem(issue.id,true);
  };
  details.append(line);
 }
 return details;
}
$('exportSet').onclick=async()=>{
 if(busy||loading)return;
 if(changed()){alertBar('请先保存当前修改，训练集只读取已通过的版本。',true);return;}
 const light=optionalTick('lighting','光照变化，亮度分别减低和提高 15%');
 const rotate=optionalTick('rotation','旋转 90°、180°、270°，轮廓同步旋转');
 const counts=el('div','exportTotals','正在核对已审核图片…');
 counts.id='exportCounts';
 const reason=el('p',''),excluded=el('div'),options=el('div');
 options.append(light,rotate);
 const explanation='只导出人工通过且标全的树脂图。按组分开训练和验证，只增强训练图。';
 const body=[explanation,counts,options,reason,excluded];
 const flags=()=>({lighting:light.querySelector('input').checked,rotation:rotate.querySelector('input').checked});
 const start=async()=>{
  $('confirm').textContent='正在生成…';
  try{
   const res=await api('/api/export',{dry_run:false,...flags()});
   if(!res.ready||!res.path)throw Error(res.reason||'样本有更新，请重新预检。');
   const file=el('code','path',res.path);
   const copy=el('button','secondary','复制 data.yaml 路径');copy.type='button';
   copy.onclick=async()=>{
    try{await navigator.clipboard.writeText(res.path);copy.textContent='路径已复制';}
    catch{copy.textContent='请选中上方路径复制';}
   };
   dialog('训练集已生成',[
    '训练 '+(res.train+res.augmented)+' 张，其中增强 '+res.augmented+' 张。独立验证 '+res.val+' 张。',
    '在 YOLO 实例分割训练中选择这个文件。',file,copy,exportSummary(res)],'完成');
  }finally{if($('confirm').textContent==='正在生成…')$('confirm').textContent='生成训练集';}
 };
 dialog('导出 YOLO 分割数据',body,'生成训练集',start);
 const form=$('form').onsubmit;
 // A preview must not publish a package or leave the user stuck in a modal.
 $('confirm').hidden=true;
 const restore=()=>{$('confirm').hidden=false;};
 $('modal').addEventListener('close',restore,{once:true});
 try{
  const res=await api('/api/export',{dry_run:true});
  if(!$('modal').open||$('form').onsubmit!==form)return;
  const redrawTotal=()=>{
   const v=flags(),extra=res.train*((v.lighting?2:0)+(v.rotation?3:0));
   counts.textContent='符合条件 '+res.eligible+' 张 · 训练 '+res.train+' 张 · 验证 '+res.val+' 张'+
     (res.ready?'\n增强 '+extra+' 张，合计输出 '+(res.eligible+extra)+' 张。':'');
  };
  redrawTotal();options.onchange=redrawTotal;
  reason.textContent=res.reason||'两项都可选。输出到 Google Drive 的新目录，保留已有版本。';
  excluded.append(exportSummary(res));
  if(res.ready)restore();
  else{
   $('cancel').textContent='返回审核';
   reason.textContent+=' 需要两组可用图片，生成时只增强训练图。';
  }
 }catch(e){if($('form').onsubmit===form)counts.textContent=e.message;}
};
function review(action){
 if(!item||!editable()||marks.length)return;
 const approve=action==='approve',reject=action==='reject';
 const entries=[item.name+'　'+instances.length+' 个区域'];
 const feedback=el('div');
 const unknown=approve&&item.material==='unknown',empty=approve&&!instances.length;
 if(approve){
  if(!empty)entries.push(feedback);
  entries.push(empty?'请确认这张图没有遗漏目标。':'请核对整图、类别和轮廓。点击通过会保留旧版并保存本次人工决定。');
  if(unknown)entries.push('材质未登记。只有确认是树脂后才能通过。');
  if(item.material==='resin'||unknown){
   entries.push(optionalTick('confirmBase','我确认未圈出的地方全部是基底，补齐这些区域'));
   entries.push('不选也能通过。仍有不可判或未标区域的图不会进入训练集。');
  }
 }
 if(reject)entries.push('保留标注，稍后可继续修订。');
 const extra=el('details');
 extra.append(el('summary','',action==='draft'?'备注（选填）':'审核信息（选填）'));
 if(action!=='draft')extra.append(textField('审核人（选填）','reviewer',{autocomplete:'off'}));
 extra.append(textField(reject?'退回原因（选填）':'备注（选填）','note',{textarea:true,value:reject?'':item.note||''}));
 entries.push(extra);
 const submit=async()=>{
  const reviewer=$('reviewer')?.value.trim()||'',note=$('note').value.trim();
  updateClock();
  const id=item.id;
  const body={id,revision:item.revision,action,instances,reviewer,note,seconds:Math.round(elapsed*100)/100,
   confirmed_empty:empty,confirmed_material:unknown,use_report:preview,confirm_substrate:!!$('confirmBase')?.checked};
  busy=true;updateUI();
  try{
   const updated=await api('/api/review',body);
   item=updated;instances=updated.instances||[];preview=revising=dirty=false;history=[];selection=null;elapsed=0;clock=Date.now();resetPainting();
   await warmMasks();
   const row=state.items.find(i=>i.id===id);
   if(row)Object.assign(row,{revision:item.revision,status:item.status,count:instances.length});
   queue();summary();redraw();
   alertBar(approve?'审核通过，已写入审核记录。':reject?'已退回，保留原记录。':'草稿已保存。');
   setTimeout(()=>refresh(true),0);
  }catch(e){
   if(e.code===409){conflict=true;throw Error('版本冲突，修改未覆盖其他设备的结果。请返回画布重新载入。');}
   throw e;
  }finally{busy=false;updateUI();}
 };
 const acceptance=unknown?(empty?'确认树脂空图并通过':'确认树脂并通过'):(empty?'确认空图并通过':'确认通过');
 dialog(approve?'审核通过':reject?'退回样本':'保存草稿',entries,approve?acceptance:reject?'确认退回':'保存草稿',submit);
 if(approve&&!empty&&state.capabilities?.workflow){
  const key=item.id;
  api('/api/contours',{id:key,revision:item.revision,instances}).then(({issues})=>{
   if(!feedback.isConnected||item?.id!==key||!issues.length)return;
   const label=el('p','',issues.length+' 处需修订才能导出。仍可先通过，稍后再修。');
   const go=el('button','issue','查看具体位置');go.type='button';
   go.onclick=()=>{if(busy)return;$('modal').close();navigate('edit');checkGeometry();};
   feedback.append(label,go);
  }).catch(()=>{feedback.textContent='请在导出时再检查轮廓。';});
 }
}
function processImages(batch){
 if(busy)return;
 if(changed()&&batch){closeQueue();alertBar('请先完成标注并保存草稿。');return;}
 if(!canLeaveProcessing())return;
 const j=jobs();
 const ids=batch?shown.filter(s=>s.status==='pending'&&s.material==='resin'&&!running(j.get(s.id))).slice(0,128).map(s=>s.id):[item.id];
 if(!ids.length)return;
 const mode=el('select');mode.append(new Option('本机 V1.1 · 暗点','local'));
 if(state.capabilities.local_regions&&(batch||item.material==='resin'&&item.status==='pending'&&!item.revision)){
  mode.append(new Option('本机 V2 · 多尺度','v2'),new Option('本机 V2.1 · 多种分割提示','v2.1'));
  mode.value='v2.1';
 }
 if(state.capabilities.llm&&state.local)mode.append(new Option('大模型预标注（外发图片）','llm'));
 const label=el('label','','处理方式');label.append(mode);
 const explain=el('p'),warning=checkbox('externalConfirm','确认允许发送本次图片到已配置的模型服务，并接受可能产生的费用。');
 mode.onchange=()=>{
  const external=mode.value==='llm';warning.hidden=!external;warning.querySelector('input').disabled=!external;
  explain.textContent=external?'图片将传送给外部模型服务，结果只会生成待审核草稿。':'在工作台所在电脑执行。结果仅作草稿，需要人工核验。';
 };mode.onchange();
 dialog(batch?'批量处理':'处理当前图',[batch?'仅处理筛选范围内未处理的树脂样本，本次 '+ids.length+' 张，每次最多 128 张。':item.name,label,explain,warning],'开始处理',async()=>{
  const res=await api('/api/process',{ids,mode:mode.value});if(batch)closeQueue();alertBar('已加入处理队列 '+res.queued+' 张。');
  setTimeout(()=>refresh(true),0);
 });
}
function canLeaveProcessing(){
 if(changed()){alertBar('请先完成标注并保存草稿。');return false;}
 return true;
}
$('search').oninput=$('source').onchange=$('state').onchange=()=>{queue();$('queue').scrollTop=0;};
$('prev').onclick=()=>move(-1);$('next').onclick=()=>move(1);
$('queueOpen').onclick=openQueue;
$('queueClose').onclick=()=>closeQueue();
$('fit').onclick=()=>{selection=null;fit();renderObjects();};$('minus').onclick=()=>zoom(view.z/1.25);$('plus').onclick=()=>zoom(view.z*1.25);
$('scale').onclick=()=>zoom(1);$('overlay').onclick=()=>showView('overlay');$('raw').onclick=()=>showView('raw');
$('split').onclick=()=>showView(paired?'overlay':'split');
$('finish').onclick=finish;$('cancelEdit').onclick=cancelPoints;
$('undo').onclick=undo;
for(const k of ['pan','positive','negative','polygon','add','erase'])$(k).onclick=()=>startTool(k);
for(const b of document.querySelectorAll('#palette button'))b.onclick=()=>{cls=Number(b.dataset.cls);updateUI();redraw();};
$('save').onclick=()=>review('draft');$('approve').onclick=()=>review('approve');$('reject').onclick=()=>review('reject');
$('process').onclick=()=>processImages(false);$('batch').onclick=()=>processImages(true);
$('rescan').onclick=async()=>{
 if(busy)return;
 busy=true;updateUI();
 try{
  const result=await api('/api/ingest',{});await refresh(true);
  if($('queuePanel').open){
   $('job').textContent='已刷新 · 新增 '+result.added+' 张';
   renderDeliveries();
  }else alertBar('采集目录已刷新，当前共 '+state.items.length+' 张。');
 }catch(e){closeQueue();alertBar(e.message,true);}
 finally{busy=false;updateUI();if(!$('queuePanel').open&&!item&&shown.length)openItem(shown[0].id);}
};
$('help').onclick=()=>dialog('工作台操作',[
 '打开样本库，点选照片开始审核。批量处理仅包含当前筛选中未处理的树脂图，机器结果须人工核验。',
 '在来源中选「触屏收件」查看整组发来的照片。点「只看这组」看最新一组，也可以按批号、零件或备注搜索。',
 '点「对照」可同时看原图和标注。左图只能查看，右图可以修订，两边同步缩放。',
 '点编号进入「修订」。用补画、擦除修边，或打开「替换选中」后用 SAM 正点、负点重分割。蓝框仅提示位置，请补画或删除。',
 '按住 M 对照原图，松开恢复。滚轮缩放、拖动平移。触屏可用双指缩放和平移。左右方向键切图，Ctrl + Z 撤销，Esc 取消绘制。',
 '点击列表中的实例或平移模式下的编号即可放大，再点一次恢复全图。可单独关闭编号检查边界。',
 '用「检查轮廓」定位问题。「修整」仅预览保留最大主体和填孔的效果。请先检查会不会丢掉真实目标，再决定是否采用。',
 '核对全图后通过，审核信息可不填。确认其余都是基底才勾选补齐。不确定就留空，训练集会跳过。点顶部「训练集」预检、选择增强并生成 YOLO 数据。',
 state.storage?'存储位置　'+state.storage:''
].filter(Boolean),'知道了');
window.addEventListener('beforeunload',e=>{if(changed()){e.preventDefault();e.returnValue='';}});
document.addEventListener('visibilitychange',()=>{if(document.hidden){if(photo)elapsed+=(Date.now()-clock)/1000;}else refresh(true);clock=Date.now();});
document.addEventListener('keydown',e=>{
 if($('modal').open||$('queuePanel').open||busy||e.target.closest('input,textarea,select'))return;
 if(e.code==='KeyM'&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&overlay&&photo&&!e.repeat){comparing=true;setOverlay(false);}
 if(e.key==='Escape'){
  if(document.body.classList.contains('focusView'))toggleFocus();
  else if(marks.length||tool!=='pan'){marks=[];startTool('pan');}
  else if(pane!=='inspect')navigate('inspect');
 }
 if(e.key==='ArrowLeft')move(-1);if(e.key==='ArrowRight')move(1);
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='z'){e.preventDefault();undo();}
});
updateUI();refresh(true);
setInterval(()=>{if(!document.hidden&&!authRequired)refresh();},2500);
})();
