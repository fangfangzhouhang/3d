
// Standalone prototype. No hardware adapter, transport or executable treatment plan.
const host=document.querySelector('#app'), pop=document.querySelector('#popup'), msg=document.querySelector('#message');
const paths={...viewIcons,
focus:'M9 3H4v5m11-5h5v5M4 16v5h5m11-5v5h-5 M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0Z',
scan:'M4 5h16M4 12h16M4 19h16M6 5v14M18 5v14',
mark:'M5 6a3 3 0 1 0 0 .1 M14 18a4 4 0 1 0 0 .1M5 6h9v8',
protect:'M12 3 4 6v5q0 6 8 10 8-4 8-10V6L12 3Zm-3 9 2 2 4-5',
target:'M12 2v4m0 12v4M2 12h4m12 0h4M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0ZM14 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0Z',
lamp:'M16 12a4 4 0 1 0-8 0 4 4 0 1 0 8 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
saved:'M20 12a8 8 0 1 1-8-8h1M9 11l3 3 8-9',
stop:'M8 3h8l5 5v8l-5 5H8l-5-5V8L8 3ZM9 9h6v6H9Z',
next:'m9 6 6 6-6 6',down:'m6 9 6 6 6-6',tools:'M4 7h4m4 0h8M4 17h8m4 0h4M8 5h4v4H8zM12 15h4v4h-4z',
history:'M3 10a9 9 0 1 1 1 7M3 5v5h5M12 7v5l3 2',range:'M12 2A10 10 0 1 0 22 12 M12 6a6 6 0 1 0 6 6M12 12l8-8m-4 0h4v4',
back:'m10 6-6 6 6 6M4 12h16',right:'m14 6 6 6-6 6M20 12H4',add:'M5 12h14m-7-7v14',info:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 11v5m0-9v.2',
zoom:'M16 10a6 6 0 1 1-12 0 6 6 0 1 1 12 0ZM15 15l6 6m-11-14v6m-3-3h6',layers:'m3 8 9-5 9 5-9 5-9-5Zm0 5 9 5 9-5M3 17l9 5 9-5',
eye:'M2 12q10-15 20 0-10 15-20 0ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z',file:'M5 3h9l5 5v13H5ZM14 3v6h5M9 13h6m-6 4h4',
};
const I=k=>`<svg class="p-icon" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[k]||paths.info}"/></svg>`;
const B=(label,k,type='',off=false,args={})=>{
 const icon={full:'full',photo:'camera',dataset:'dataset',exitFull:'leave',manualAgain:'move',stop:'stop',zero:'target',arm:'protect',focus:'focus',scan:'scan',zoom:'zoom',history:'history',back:'back',add:args.kind==='P'?'protect':'target',range:'range',decision:'mark',locate:'target',details:'file',hardware:'info',magnify:'zoom',overlay:'eye',scanopt:'tools',illum:'lamp',example:'layers',tools:'tools',visit:'target',tiles:'layers'}[k];
 const suffix=k==='scenes'?'down':label.endsWith(' →')?'right':['hardware','illum','range'].includes(k)?'next':'';
 const name=label.replace(/^← /,'').replace(/( →| ⌄|  ›)$/,'');
 if(k==='nudge')return btn(name,k,args,type,off).replace('data-action=', 'aria-label="'+({'↑':'向上','↓':'向下','←':'向左','→':'向右'})[name]+'" data-action=').replace('>'+name+'</button>', '>'+I('right')+'</button>');
 return btn(name,k,args,type,off).replace('>'+e(name)+'</button>','>'+(icon?I(icon):'')+e(name)+(suffix?I(suffix):'')+'</button>')
};
const group=(...values)=>'<div class="p-row">'+values.join('')+'</div>';
const pane=(...values)=>'<section class="p-card">'+values.join('')+'</section>';
const textLine=(t,v='')=>`<div class="p-line"><span>${t}</span><strong>${v}</strong></div>`;
const small=t=>`<p class="p-small">${t}</p>`;
const title=(t,d='')=>`<div class="p-title"><strong>${t}</strong><span>${d}</span></div>`;
const foot=(left,right)=>`<div class="p-foot"><div>${left}</div><div>${right}</div></div>`;
const columns=(l,r,bot,extra='')=>`<div class="p-content ${extra}"><div class="p-rail">${l}</div><div class="p-screen">${r}</div></div>${bot}`;
const prefKey='mcv-5952fa7-prototype-runs-v1';
let library=[], permanent=true;
try{library=JSON.parse(localStorage.getItem(prefKey)||'[]');if(!Array.isArray(library))library=[]}catch{library=[];permanent=false}
const scenarios={
  current:['按现有记录','Z 下限位未确认，保留观察记录'],
  ready:['虚拟回位','假设双限位齐备，演练同位复检'],
  missing:['缺合格参照','假设可回位，缺少匹配参照图'],
  low:['低置信对焦','首轮曲线过平，可重试或留痕跳过'],
  signal:['相机无信号','无替代画面，不允许拍照或对焦'],
  power:['电机电源未知','禁止模拟运动，可提前留档']
};
const clockText=()=>new Date().toLocaleTimeString('zh-CN',{hour12:false});
function initial(scene='current'){
  return {page:0,scene,run:'SIM-'+new Date().toISOString().replace(/\D/g,'').slice(2,17),started:new Date().toISOString(),armed:false,zero:false,known:false,epoch:0,z:0,gear:100,startXY:[0,0],startZ:null,moves:0,groups:[],singleShots:[],light:60,focus:'',samples:[],size:3,done:0,aligned:false,sel:'',items:[],radius:90,error:30,assumed:false,zoom:false,step:1,at:null,pos:[0,0],stopped:false,rounds:[],logs:[],mode:'ref',factor:1,overlay:true,wipe:50,saved:null,seq:{P:0,T:0}};
}
let s=initial(), job=null, ed=null, pending=null, countClock=0, loopClock=0, tipClock=0, lastInput=Date.now(), previousFocus=null;
const log=t=>s.logs.push({time:clockText(),event:t});
const includes=()=>s.items.filter(x=>x.kind==='T'&&x.included);
const protect=()=>s.items.filter(x=>x.kind==='P');
const hasLower=()=>['ready','missing'].includes(s.scene);
const power=()=>s.scene!=='power';
const hasRef=()=>s.scene!=='missing';
const cur=()=>s.items.find(x=>x.id===s.sel)||includes()[0]||s.items[0];
const xy=i=>opt.center(i.g);
const um=()=>s.size*1000/opt.N;
const stepsXY=i=>xy(i).map((v,k)=>s.startXY[k]+Math.round(v*um()*preset.STEPS_PER_MM/1000));
const sameXY=(a,b)=>a&&b&&a[0]===b[0]&&a[1]===b[1];
const dpix=(pos,i)=>pos.map((v,k)=>xy(i)[k]+(v-stepsXY(i)[k])*1000/(um()*preset.STEPS_PER_MM));
const zNow=()=>s.z;
const pGrid=()=>{const columns=s.size===3?5:8, rows=s.size===3?7:11;return {columns,rows,total:columns*rows,done:s.done}};
function distData(i,point){
  if(!i||i.kind!=='T'||!protect().length)return null;
  const c=point||(i.endpoint?dpix(i.endpoint,i):xy(i));
  const d=Math.min(...protect().map(p=>opt.clearance(c,p.g)))*um();
  return {d,m:d-s.radius-s.error,c};
}
const statusWhy=()=>s.stopped?'已停止，位置未知':!power()?'电机电源未知':!s.known?'模拟位置未知':!hasLower()?'Z 下限位未确认':s.focus!=='focused'?'未确认焦点':!s.armed?'流程未武装':'';
const reason=i=>statusWhy()||(!i?.endpoint||i.epoch!==s.epoch||i.z!==zNow()?'微调终点无效':'');
function toast(t){clearTimeout(tipClock);msg.hidden=false;msg.textContent=t;tipClock=setTimeout(()=>msg.hidden=true,2400)}
function closePop(){clearInterval(countClock);pending=null;pop.innerHTML='';host.querySelectorAll('.p-content,.p-foot,.p-edit,.home,.p-head > :not([data-action="stop"])').forEach(n=>n.inert=false);if(previousFocus?.isConnected)previousFocus.focus({preventScroll:true});previousFocus=null}
function modal(t,body,bar='',wide=false){
  closePop();msg.hidden=true;previousFocus=document.activeElement;
  host.querySelectorAll('.p-content,.p-foot,.p-edit,.home,.p-head > :not([data-action="stop"])').forEach(n=>n.inert=true);
  pop.innerHTML=`<div class="p-veil ${s.page?'':'p-full'}"><section class="p-dialog ${wide?'p-wide':''}" role="dialog" aria-labelledby="pt"><div class="p-dhead"><h2 id="pt">${t}</h2>${B('关闭','close','p-light')}</div><div class="p-dbody">${body}</div>${bar?'<div class="p-dfoot">'+bar+'</div>':''}</section></div>`;
  pop.querySelector('.p-dhead .btn').focus({preventScroll:true});
}
function ask(t,body,label,act,timed=false){
  modal(t,body+(timed?small('本次仅演练，不发出任何硬件指令。<span id="seconds">20</span> 秒内有效。'):''),B('取消','close')+B(label,'yes','primary'));
  const limit=Date.now()+20000;pending=()=>{if(!timed||Date.now()<=limit)act();else toast('确认已过期，请重新检查。')};
  if(timed)countClock=setInterval(()=>{const left=Math.ceil((limit-Date.now())/1000);if(left<=0){closePop();toast('确认已过期，未执行。')}else pop.querySelector('#seconds').textContent=left},250);
}
function topbar(){
 const state=s.saved?'报告只读':s.stopped?'已停止':job?'模拟运行中':s.armed?'已武装':'未武装';
 return `<header class="p-head kiosk-header"><button class="p-logo" data-action="home">MCV<small>离线</small></button><div class="topbar-workflow">${steps({workflow:{order:'focus_first',page:s.page}})}</div><div class="p-status"><b>${state}</b><span>无泵演练</span></div>${B('模拟 ⌄','scenes','p-light',!!job||!!ed||!!s.saved)}${B('工具 ⌄','tools','p-light',!!job||!!ed)}${B('停止','stop','danger',s.stopped||!!s.saved)}</header>`;
}
function deviceSummary(){
 return `<div class="p-facts">${textLine('注射泵','采购中 · 全程无供液')}${textLine('电机供电',power()?'假设 PC3 有效':'未知 · 锁定运动')}${textLine('Z 轴限位',hasLower()?'假设上下限位齐备':'下限位未确认')}${textLine('同位参照',hasRef()?'合成样例 · 未核验':'缺失 · 仅供观察')}${textLine('图像与位置',isSignal()?'合成图 · 模拟脉冲账本':'相机无信号')}</div>`
}
function scenes(){
 modal('演练场景',small('选择后从第一步开始。所有场景都没有泵，均不读取实物状态。')+Object.entries(scenarios).map(([k,[t,d]])=>`<button class="p-option ${k===s.scene?'p-on':''}" data-action="scene" data-id="${k}"><strong>${t}</strong><span>${d}</span>${k===s.scene?'●':'○'}</button>`).join(''));
}
function hardware(){
 modal('本轮能力',deviceSummary(),B('未来硬件接入','connections')+B('返回流程','close','primary'));
}
function connections(){
 modal('未来硬件接入',pane(title('运动与保护'),small('实机由桥接层核验电源、限位、参考系、Z 高度和回执。脉冲账本无法证明机构到位。界面停止不能替代物理急停。'))+pane(title('相机与参照'),small('应锁定原始帧、曝光、倍率、标定和参照版本。这里只使用固定种子的合成样片。'))+pane(title('注射泵与执行头'),small('泵未到货，未建立任何控制通道。未来需独立验证流量、延迟、作用范围、误差与硬件互锁。显示值仅为界面假设。')));
}
function menu(){
 modal('工具',group(B('本轮能力','hardware'),B('操作指引','help'))+group(B('事件记录','log'),B('历史记录','history'))+(s.page===1||s.page===2&&!s.done||s.groups.length?group(B('数据采集','dataset'),B('工作台接口','portInfo')):'')+group(B('返回封面','home'),B('新一轮','again'))+(s.saved?'':group(B('提前结束并留档','end'))));
}
function help(n=s.page){
 const hints=[
 '确认本轮能力。先在模拟最低点归零，流程武装后用 XY 对位、Z+ 粗调，能看清轮廓再确认对焦。中间的步数可切档，双击预览可全屏。若跳过对焦，本轮按当前高度生成演练图，自动回位关闭。',
 '选定范围后确认蛇形扫描。完成后可对比拼接图、对齐预览或查看原始分块。标点始终使用原图。',
 '先用虚线圈出不可触碰的结构，再用实线圈待处理区。可先载入示例。点「范围预演」调整假设半径与误差。形状变化会作废后续终点。',
 '选中目标并模拟移到目标。点方向键逐步核对十字，确认终点。偏移为零也要确认。所有纳入目标需逐个完成。',
 '无下限位只看示例。虚拟回位场景需先移开，再回到已确认终点。A、B 均为无泵观察。参照用来排查既有缺口，不能作为清洗结论。',
 '本轮已锁定。可下载图文或结构化记录。历史保存在本浏览器。'];
 modal('第 '+n+' 步 · '+focusLabels[n-1],pane(hints[n-1])+small('顶部「模拟」可重开不同场景。点「停止」立即打断本轮并撤销武装。'));
}
function showLog(rows=s.logs){modal('事件记录',rows.length?rows.slice().reverse().map(r=>textLine(e(r.time),e(r.event))).join(''):small('尚无事件'))}
function runStart(scene){clearInterval(loopClock);closePop();job=ed=null;tray.active=null;s=initial(scene);resetLight();s.page=1;lastInput=Date.now();log('启动 · '+scenarios[scene][0]+' · 无泵');render()}
function changeRun(scene,home=false){

 const go=()=>{if(home){tray.active=null;s=initial();ed=job=null;render()}else runStart(scene)};
 if(s.page&&!s.saved&&(s.zero||s.items.length||s.stopped||s.logs.length>1||s.groups.length))ask(home?'返回封面？':'开始新一轮？',small('尚未保存的本轮记录会丢失。若需要保留，请先用「工具」提前结束并留档。'),home?'返回封面':'重新开始',go);else{closePop();go()}
}
function go(n){closePop();s.page=n;log('进入 · '+focusLabels[n-1]);render()}
function camera(caption,center=[620,545],w=780,fx='',overlay='',kind='a'){
 return `<div class="p-camera"><div class="p-image"><img alt="合成显微图" style="${fx}" src="${opt.crop(kind,center,w,w*2/3,990)}">${overlay}</div><div class="p-cap">${caption}</div></div>`;
}
const endBtn=()=>B('提前留档','end','p-link');
const back=(t='上一步')=>B('← '+t,'back','p-light');
function focusPage(){
 if(!s.focus&&!job)return manualPage();
 const busy=job==='focus',done=s.focus==='focused',skip=s.focus==='skipped',bad=s.focus==='low_confidence';
 const cap=!power()?'运动已锁定':hasLower()?'可扫描、模拟回位':'可扫描，复检看样例';
 const hint=skip?'已跳过对焦':!power()?'电机电源未知':!s.zero?'确认扫描起点':!s.armed?'准备对焦':bad?'清晰度不足':done?'焦点已确认':busy?'寻找清晰点':'自动寻找焦点';
 const sub=!power()?'请先核对电源状态。':skip?'将按当前高度扫描。':!s.zero?'放平样品，核对平台原点。':!s.armed?'起点已记录，请武装本轮。':bad?'试着调光，或跳过并留痕。':done?'已锁定 Z 高度，准备扫描。':busy?'采样与复核将自动完成。':'只确认一次，完成本次对焦。';
 const f={samples:s.samples,status:busy?'focusing':s.focus,activity:s.samples.length<12?'search':s.samples.length<20?'refine':'verify',segment:Math.min(s.samples.length,21),total_segments:21,current_z_um:busy?s.samples.at(-1)?.z_um:zNow(),Z_focus:zNow()};
 const l=`<div class="p-lead"><h2>${hint}</h2>${small(sub)}</div>`+
  `<button class="p-finding" data-action="hardware">${I('layers')}<span><strong>${cap}</strong><small>${!hasLower()?'下限位未确认':'虚拟双限位'} · 泵采购中</small></span>${I('next')}</button>`+
  (busy?'':focusBox());
 const graph=(busy||bad||done)?`<div class="p-chart focus-run">${focusPlot(f)}</div>`:'';
 const right=liveBox(graph);
 const primary=!s.armed?B('流程武装','arm','primary'):done||skip?B('去扫描 →','next','primary',!s.light):B('重试对焦','focus','primary',!canFocus());
 const alt=B('返回粗调','manualAgain','p-light')+(s.armed?B('解除武装','arm','p-link'):'');
 const bottom=busy?foot(small('正在自动对焦…'),B('停止','stop','danger')):foot(alt,(bad?B('跳过并留痕','skipfocus','p-link'):'')+primary);
 return columns(l,right,bottom,'p-first');
}
function scanPage(){
 const g=pGrid(),ok=s.done===g.total,busy=job==='scan';
 const pick=[3,5].map(n=>B(n+' × '+n+' mm','size',n===s.size?'selected':'',busy||ok,{n})).join('');
 const l=pane(title('固定高度扫描','Z '+zNow()+' 步'),group(pick),textLine('蛇形路径',g.columns+' 列 × '+g.rows+' 行 · '+g.total+' 幅'),small(s.focus==='skipped'?'已跳过对焦，清晰度未确认。':'高度已锁定 · 名义重叠 20%'))+
 (busy?pane(scanRoute({scan:g})):ok?pane(title('拼接完成',g.total+' / '+g.total),group(B('原图','raw',!s.aligned?'selected':''),B('对齐预览','aligned',s.aligned?'selected':'')),group(B('查看原始分块','tiles'))):pane(title('采集前核对'),small('核对样片方向和扫描范围。')));
 let r=ok?mapImage('scan'):busy?mapImage('running'):liveBox();
 return columns(l,r,foot(busy?small('扫描中　'+s.done+' / '+g.total):back('对焦')+endBtn(),busy?B('停止','stop','danger'):ok?B('去标点 →','next','primary'):B('开始扫描','scan','primary',!s.armed||!s.known||!s.light||!isSignal())));
}
function tile(k=0){
 const g=pGrid(),{columns:c,rows:r}=g,y=Math.floor(k/c),x=y%2?c-1-k%c:k%c;
 const w=preset.FIELD_WIDTH_MM*1000/um(),h=preset.FIELD_HEIGHT_MM*1000/um();
 const center=[w/2+x*(1200-w)/(c-1),h/2+y*(1200-h)/(r-1)];
 modal('合成分块　'+(k+1)+' / '+g.total,`<img class="p-sample" src="${opt.crop('a',center,w,h,660)}" alt="当前分块">`+small('第 '+(y+1)+' 行 · 第 '+(x+1)+' 列　/　按蛇形顺序浏览，取自同一合成样片。'), B('上一幅','tiles','',k<=0,{k:k-1})+B('下一幅','tiles','',k>=g.total-1,{k:k+1})+B('返回全图','close','primary'));
}


function mapImage(type){
 const running=type==='running',scan=type==='scan'||running,{rows:r,columns:c}=pGrid();
 const t=cur(),cent=t?xy(t):[600,600],ratio=s.zoom&&!scan?2.05:1,span=1200/ratio;
 const origin=cent.map((v,j)=>clamp(v-span/2-(j||!t||t.kind==='P'?0:span*.16),0,1200-span));
 const sw=7/ratio,label=54/ratio;
 let overlay='';
 if(running)for(let y=0;y<r;y++)for(let x=0;x<c;x++){
    const order=y*c+(y%2?c-1-x:x);
    if(order>=s.done)overlay+=`<rect x="${1200*x/c}" y="${1200*y/r}" width="${1200/c}" height="${1200/r}" fill="${order===s.done?'#ffffff99':'#101114ee'}" stroke="#9aa0ab55" stroke-width="2"/>`;
 }
 if(!scan)for(const i of s.items){
    const p=i.kind==='P',a=geometryBounds(i.g),[cx,cy]=xy(i);
    const k=i.included?'1':'.44', col='#ffffff';
    const attrs=`fill="${col}" fill-opacity=".09" stroke="${col}" stroke-width="${sw}" ${p?'stroke-dasharray="'+sw*3+' '+sw*2+'"':''}`;
    const px=clamp(a.x,origin[0]+6,origin[0]+span-label*2), py=Math.max(label+12,a.y-18/ratio);
    overlay+=`<g opacity="${k}">${geometryNode(i.g,attrs.replace('stroke="#ffffff"','stroke="#060607"').replace('fill-opacity=".09"','fill-opacity="0"').replace('stroke-width="'+sw+'"','stroke-width="'+(sw+4/ratio)+'"'))}${geometryNode(i.g,attrs)}<text x="${px}" y="${py}" font-weight="700" font-size="${label}" paint-order="stroke" stroke-width="${sw*1.4}" stroke="#060607" fill="${col}">${i.id}</text></g>`;
    if(!p&&s.assumed&&i.included){
       const [x,y]=i.endpoint?dpix(i.endpoint,i):[cx,cy], rr=s.radius/um(), er=(s.radius+s.error)/um();
       overlay+=`<circle cx="${x}" cy="${y}" r="${rr}" fill="#ffffff30" stroke="white" stroke-width="${sw*.68}"/><circle cx="${x}" cy="${y}" r="${er}" fill="none" stroke="white" stroke-width="${sw*.75}" stroke-dasharray="${sw} ${sw}"/>`;
    }
 }
 const caption=scan?running?'合成采集 · '+s.done+' / '+pGrid().total:s.aligned?'对齐预览 · 仅供查看':'合成拼接原图　·　'+s.size+' × '+s.size+' mm':'<span class="p-key"><i></i>保护区</span><span class="p-target"><i></i>待处理区</span>';
 return `<div class="p-camera p-map"><svg role="img" aria-label="合成拼接图" viewBox="${origin.join(' ')} ${span} ${span}"><image href="${opt.crop('a',[600,600],1200,1200,1200)}" width="1200" height="1200" ${scan&&s.aligned?'transform="rotate(-1.2 600 600)"':''}/>${overlay}</svg><div class="p-cap">${caption}${!scan?B(s.zoom?'全图':'放大','zoom','p-light'):''}</div></div>`
}
function markPage(){
 const list=s.items.map(i=>`<div class="p-mark ${i.id===s.sel?'p-chosen':''}"><button data-action="select" data-id="${i.id}"><span class="${i.kind==='P'?'p-key':'p-target'}">${I(i.kind==='P'?'protect':'target')} ${i.id}</span>${!i.included?'已排除':(areaPx(i.g)*(um()/1000)**2).toFixed(3)+' mm²'}</button>${B('编辑','edit','p-link',false,{id:i.id})}</div>`).join('');
 const l=title('圈出保护与目标',includes().length+' 个目标')+group(B('保护区','add','',false,{kind:'P'}),B('待处理区','add','',false,{kind:'T'}))+
 (list?`<div class="p-list">${list}</div>`:`<div class="p-empty">${I('mark')}${small('先圈要保护的固化结构。')}${B('载入示例标注','example','p-linebutton')}</div>`)+
 (includes().length?B(rangeSummary(includes().find(i=>i.id===s.sel)||includes()[0]),'range','p-linebutton'):'');
 return columns(l,mapImage('mark'),foot(back('全图')+endBtn(),B('去微调 →','next','primary',!includes().length)),'p-marks');
}
function rangeSummary(i){
 const m=distData(i);
 return !s.assumed?'范围预演 · 未标定':!m?'范围预演 · 缺保护区':m.m<=0?'预演触及保护区 · 详看':'预演余量 '+m.m.toFixed(1)+' µm';
}
function rangeModal(){
 const item=includes().find(i=>i.id===s.sel)||includes()[0];if(!item)return;
 const m=distData(item);
 const controls=(key,label,num,max)=>`<label class="p-slider"><span>${label}<b id="${key}value">${num} µm</b></span><input type="range" min="0" max="${max}" step="5" name="${key}" value="${num}" aria-label="${label}"></label>`;
 modal('范围预演 · '+item.id,`<div class="p-range"><div id="crossSec"></div><div>${controls('radius','假设作用半径',s.radius,300)}${controls('error','假设位置误差',s.error,150)}<p id="marginLine"></p></div></div>`+small('仅比较目标中心到最近保护边界的距离。白实圈为作用范围，虚圈含误差。未标定，不能用作安全判据。'),B('隐藏叠加','clearRange')+B('叠加到原图','applyRange','primary'),true);
 updateRange(m,item);
}
function updateRange(m,i){
 const [r,u]=['radius','error'].map(k=>{const val=Number(pop.querySelector('[name='+k+']').value);document.getElementById(k+'value').textContent=val+' µm';return val});
 const left=m?m.d-r-u:0,c=m?.c||xy(i),w=Math.max(400,(r+u)*2.6/um());
 document.querySelector('#marginLine').textContent=m?'净距 '+m.d.toFixed(1)+' − '+r+' − '+u+' = '+left.toFixed(1)+' µm · '+(left<=0?'触及保护区':'仅为假设'):'尚无保护区，无法计算余量。';
 document.querySelector('#crossSec').innerHTML=`<svg viewBox="${c[0]-w*.64} ${c[1]-w/2} ${w*1.28} ${w}"><image href="${opt.crop('a')}" width="1200" height="1200"/>${protect().map(p=>geometryNode(p.g,'fill="#ffffff19" stroke="#ffffff" stroke-width="3" stroke-dasharray="9 4"')).join('')}<circle cx="${c[0]}" cy="${c[1]}" r="${r/um()}" fill="#ffffff30" stroke="white" stroke-width="2"/><circle cx="${c[0]}" cy="${c[1]}" r="${(r+u)/um()}" stroke-dasharray="7 5" stroke="#fff" stroke-width="3" fill="none"/></svg>`;
}
function createItem(kind,g){
 const i={kind,g,id:kind+(++s.seq[kind]),included:true,visits:0};
 s.items.push(i);s.sel=i.id;log('标注 '+i.id);return i
}
function invalidate(){
 for(const i of s.items){delete i.endpoint;delete i.epoch;delete i.z;delete i.decision;i.visits=0}
 s.at=null;s.rounds.forEach(r=>r.historical=true);
}
function editItem(i){
 s.sel=i.id;render();modal(i.id+' · '+(i.kind==='P'?'保护区':'待处理区'),textLine('面积 · 合成尺度',(areaPx(i.g)*(um()/1000)**2).toFixed(4)+' mm²')+small(i.kind==='P'?'保护区始终生效。':'排除后保留轮廓，微调时会跳过。')+group(B('改形状','redraw','',false,{id:i.id}),...(i.kind==='P'?[]:[B(i.included?'排除目标':'重新纳入','include','',false,{id:i.id})]),B('删除','remove','',false,{id:i.id}))+small('改动标注后需重新微调，旧回位只保留为历史。'));
}
function beginDraw(kind,i){
 closePop();ed={kind,id:i?.id,draft:createDraft(i?{id:i.id,...i.g}:null)};if(!i)ed.draft.tool=kind==='P'?'rect':'circle';render()
}
function mountDraw(){
 const cmp=document.createElement('mcv-annotation');
 const pano={frame:opt.crop('a',[600,600],1200,1200,1200),width_px:1200,height_px:1200,range_mm:{width:s.size,height:s.size}};
 cmp.data={state:{phase:'review',panorama:pano,targets:s.items.map(i=>({...i.g,id:i.id,included:i.included,gx:xy(i)[0]*s.size/1200,gy:xy(i)[1]*s.size/1200}))},editor:ed.draft};
 host.querySelector('.p-edit').append(cmp);cmp.querySelector('.annotation-heading strong').textContent=(ed.kind==='P'?'保护区':'待处理区')+' · '+(ed.id||ed.kind+(s.seq[ed.kind]+1));
}
host.addEventListener('annotation-cancel',()=>{
 const cancel=()=>{ed=null;render()};if(draftDirty(ed.draft))ask('放弃这次描画？',small('已保存的轮廓会保留。'),'放弃描画',cancel);else cancel()
});
host.addEventListener('annotation-save',ev=>{
 if(!ed||s.stopped)return;
 const g=cloneGeometry(ev.detail.geometry);invalidate();
 if(ed.id){s.items.find(i=>i.id===ed.id).g=g;log('修改 '+ed.id)}else createItem(ed.kind,g);
 ed=null;render();
});
function selectStrip(page){
 return `<div class="p-strip">${includes().map(i=>B(i.id+(page===4?i.endpoint?' ✓':'':i.decision?' ✓':i.visits?' · '+i.visits:''),'choose',i.id===s.sel?'selected':'',!!job,{id:i.id})).join('')}</div>`
}
function adjustPage(){
 const i=cur(),at=s.at===i.id,done=includes().every(j=>j.endpoint),count=includes().filter(j=>j.endpoint).length;
 const base=stepsXY(i),d=s.pos.map((v,j)=>v-base[j]),off=!at||!s.armed||!!job;
 const move=(t,x,y)=>B(t,'nudge','',off,{x,y});
 const label=title('核对十字中心',count+' / '+includes().length)+selectStrip(4);
 const navigator=`<div class="p-crosspad">${move('↑',0,-1)}${move('←',-1,0)}${B(s.step+' 步','stride','p-step',off)}${move('→',1,0)}${move('↓',0,1)}</div>`;
 const left=label+(at?navigator+textLine('脉冲偏移','X '+d[0]+'　Y '+d[1]):pane(title(i.id+' · '+(i.endpoint?'终点已确认':'待定位')),textLine('目标 X / Y',(i.endpoint||base).join(' / ')+' 步'),small('只模拟 XY 平移，Z 固定 '+zNow()+' 步。')));
 const cross=`<svg class="p-hair" viewBox="0 0 300 200"><path d="M150 0V90 M150 110V200 M0 100H140 M160 100H300" stroke="white" stroke-width=".85" opacity=".9"/><circle cx="150" cy="100" r="9" fill="none" stroke="#fff" stroke-width="1.3"/></svg>`;
 const r=camera(i.id+'　·　'+(at?'模拟定位画面':'目标预览')+'　 /　Z '+zNow()+' 步',at?dpix(s.pos,i):i.endpoint?dpix(i.endpoint,i):xy(i),360,'',cross);
 const primary=at?B('确认终点','finishAdjust','primary',off):done?B('去复检 →','next','primary'):B('移到目标','locate','primary',!s.armed||!!job);
 return columns(left,r,foot(at?B('撤销微调','undoAdjust'):back('标点')+endBtn(),(at?'':done?B('重新微调','locate','',!s.armed):'')+primary),'p-adjust');
}
function stepChoice(){modal('选择步长',group(...[1,5,10].map(n=>B(n+' 步','setstep',s.step===n?'selected':'',false,{n})))+small('仅影响模拟 XY 点动。名义 '+preset.STEPS_PER_MM+' 步/mm，尚未实测。'))}
function compareData(i){
 const c=i.endpoint?dpix(i.endpoint,i):xy(i),near=Math.abs(c[0]-745)<70&&Math.abs(c[1]-490)<85;
 const target=near?[620,525]:c;
 const w=(near?560:480)/s.factor;
 const mid=s.factor>1&&near?[554,479]:target;
 const h=w*.77,dx=(539-mid[0])/w*100+50,dy=(468-mid[1])/h*100+50;
 const visible=dx>6&&dx<94&&dy>8&&dy<92;
 return {mid,w,h,dx,dy,visible,protectedGap:protect().some(p=>containsPoint(p.g,[539,468]))};
}
function comparePane(i){
 const c=compareData(i),gold=s.mode!=='frames'&&hasRef(),wipe=s.mode==='wipe',mask=c.visible&&s.overlay;
 const ratio=wipe?2.58:100/77;
 if(wipe){c.h=c.w/ratio;c.dy=(468-c.mid[1])/c.h*100+50;if(c.visible&&(c.dy<12||c.dy>88)){c.mid=[c.mid[0],468];c.dy=50}}
 function fig(kind,name){
  const label=`<span class="p-figtag">${name}</span>`;
  const detail=mask?`<span class="p-gap" style="left:${c.dx}%;top:${c.dy}%"></span>`:'';
  const pic=k=>`<img alt="${k==='gold'?'合成合格参照':'合成观察图 '+k}" src="${opt.crop(k,c.mid,c.w,c.h,740)}">`;
  return `<div class="p-fig"><div class="p-holder" style="aspect-ratio:${ratio};--ratio:${ratio}">${pic(kind)}${wipe?'<div class="p-wipe" style="clip-path:inset(0 '+(100-s.wipe)+'% 0 0)">'+pic('a')+'</div><div class="p-divider" style="left:'+s.wipe+'%"></div>':''}${detail}</div>${label}${wipe?`<input name="wipe" aria-label="左右对照分割位置" type="range" min="0" max="100" value="${s.wipe}">`:''}</div>`;
 }
 return `<div class="p-review"><div class="p-row p-tabs">${hasRef()?B('看参照','mode',s.mode==='ref'?'selected':'',false,{v:'ref'}):''}${B('看两帧','mode',s.mode==='frames'?'selected':'',false,{v:'frames'})}${hasRef()?B('滑动对比','mode',wipe?'selected':'',false,{v:'wipe'}):''}</div><div class="p-pair ${wipe?'p-single':''}">${wipe?fig('gold','左 · 观察 A　 /　右 · 合格参照'):fig('a','观察 A')+fig(gold?'gold':'b',gold?'合格参照':'观察 B')}</div><div class="p-cap">${B(s.overlay?'隐去提示':'显示提示','overlay','p-light',!c.visible)}${B(s.factor>1?'还原':'同步放大','magnify','p-light')}</div></div>`
}
function reviewPage(){
 const i=cur(),c=compareData(i),block=s.tour?'Z 下限位未确认':reason(i),at=sameXY(s.pos,i.endpoint),vis=i.visits>0;
 const gapRegion=protect().find(p=>containsPoint(p.g,[539,468]));
 const hero=hasRef()&&c.visible?(gapRegion?gapRegion.id+' 内有缺口':'样片上沿有缺口'):hasRef()?'等待人工核对':'缺少合格参照';
 const hint=hasRef()&&c.visible?'观察 A、B 都有缺口':'未核验结构完整性';
 const move=block?B(block,'hardware','p-linebutton'):B(at?'模拟离位':'确认回位并复检',at?'away':'visit',vis?'':'primary',!!job);
 const tag=block?block:at?'先移离当前终点':'已离位，等待回位';
 const left=(includes().length>1?selectStrip(5):'')+`<div class="p-lead"><h2>${hero}</h2>${small('复检 '+i.id+' · '+(vis?'模拟回位 '+i.visits+' 次':'样例未回位'))}</div>`+
 `<button class="p-finding" data-action="finding">${I('eye')}<span><strong>${c.protectedGap&&c.visible?'保护区详情':'结构详情'}</strong><small>${hint}</small></span>${I('next')}</button>`+(block||vis?'':small(tag))+group(move);
 return columns(left,comparePane(i),foot(back('微调'),B(i.decision||'人工决定','decision')+B('保存报告 →','end',block||vis?'primary':'')),'p-reviewpage')
}
function finding(i){
 const c=compareData(i);
 modal('结构详情 · 复检 '+i.id,(c.visible?`<div class="p-detailpair">${['a',hasRef()?'gold':'b'].map((k,j)=>`<figure><img alt="合成结构局部" src="${opt.crop(k,[539,468],160,90,480)}"><figcaption>${j?hasRef()?'合格参照 · 连续':'观察 B · 有缺口':'观察 A · 有缺口'}</figcaption></figure>`).join('')}</div>`:'')+
 (c.visible?small('A、B 都有预设缺口，无法归因于本次操作。'+(c.protectedGap?'位于保护区内。':'')):small('此视场没有预设的结构标记，不能推断结构完整。'))+
 textLine(i.visits?'模拟回位 · 合成双帧':'样例预览 · 未回位',hasRef()?'参照未核验 · 需复核':'缺少参照 · 需复核')+small('未供液，去除率未知。'),B('返回对照','close')+B('人工决定','decision','primary'),true);
}
function decide(){
 const i=cur(),ops=['需复核','跳过','登记建议','强制继续'];
 modal('人工决定 · '+i.id,small('只登记意见，不执行动作。没有真实供液，所有决定均保留“工艺未验证”。')+`<div class="p-choices">${ops.map((label,j)=>B(label,'setDecision',i.decision===label?'selected':'',false,{j})).join('')}</div>`+
 (i.decision?textLine('当前决定',i.decision):'')+small('“登记建议”供后续讨论是否需要补处理。“强制继续”仅允许带着缺项结束。'));
}


function closing(){

 const rest=includes().filter(i=>!i.decision).length;
 ask('保存本轮报告？',textLine('已模拟回位',includes().filter(i=>i.visits).length+' / '+includes().length+' 个目标')+textLine('未决定的目标',rest+' 个将留痕跳过')+
 small('将解除武装并锁定记录。本机保存无泵演练，去除率和实位均未验证。'),'确认保存',saveRun);
}
function saveRun(){
 if(s.saved||job)return;
 s.armed=false;
 for(const i of includes())if(!i.decision){i.decision='自动跳过';log(i.id+' · 未决，自动跳过')}
 log('保存本地演练记录 · 解除武装');
 const evidence=includes().map(i=>{
    const c=compareData(i),gap=Math.abs(c.mid[0]-539)<c.w*.5&&Math.abs(c.mid[1]-468)<c.h*.5;
    return {id:i.id,source:i.visits?'synthetic_return_pair':'no_return',human:i.decision,review:'需复核',synthetic_center_px:c.mid,synthetic_gap_in_view:gap,protected_gap:gap&&c.protectedGap,removal_rate:null,physical_position_verified:false,reference_verified:false}
 });
 const record=cloneGeometry({schema:'offline-mcv-six-v2',manual_origin_steps:s.known?[...s.startXY,s.startZ]:null,manual_jogs:s.moves,capture:captureSummary(),baseline:'5952fa7',id:s.run,start:s.started,end:new Date().toISOString(),source:'synthetic',scene:s.scene,completed_to:focusLabels[s.page-1],stop:s.stopped,armed:false,pump_connected:false,fluid_delivered:false,physical_effect_verified:false,removal_rate:null,conclusion:'工艺未验证',z_steps:s.zero?zNow():null,focus:s.focus||'未对焦',samples:s.samples,range_mm:s.size,frames:s.done,total:pGrid().total,light:s.light,nominal_xy_steps_mm:preset.STEPS_PER_MM,reference_demo:hasRef(),assumption:s.assumed?{radius_um:s.radius,error_um:s.error,calibrated:false}:null,items:s.items,evidence,history:s.rounds,log:s.logs});
 s.saved=record;library.unshift(record);
 try{localStorage.setItem(prefKey,JSON.stringify(library));permanent=true}catch{permanent=false}
 s.page=6;render();
}
function reportFacts(r){
 return textLine('演练场景',scenarios[r.scene][0])+textLine('结束位置',r.completed_to+(r.stop?' · 已停止':''))+textLine('扫描分块',r.frames+' / '+r.total)+textLine('模拟回位',r.evidence.filter(i=>i.source==='synthetic_return_pair').length+' / '+r.evidence.length+' 个目标')+textLine('工艺结果',r.conclusion);
}
function reportPage(){
 const r=s.saved;
 const left=`<div class="p-success">${I('saved')}<h2>${permanent?'报告已保存':'仅存本次会话'}</h2>${small(permanent?'本地演练 · 已解除武装':'存储不可用，请立即下载报告。')}</div>`+
 group(B('查看记录','details'),B('事件记录','log'))+(s.groups.length?group(B('本机采集组','dataset')):'')+group(B('下载 HTML','download','',false,{kind:'html'}),B('下载 JSON','download','',false,{kind:'json'}));
 const right=`<div class="p-sheet">${title('本轮摘要',new Date(r.end).toLocaleString('zh-CN',{hour12:false}))}${reportFacts(r)}${small('无泵 · 无真实运动 · 去除率未知')}</div>`;
 return columns(left,right,foot(B('返回封面','home','p-light')+B('历史记录','history','p-light'),B('新一轮 →','again','primary')),'p-final')
}
function history(){
 modal('历史记录',library.length?small(permanent?'仅在此浏览器保存。':'此浏览器未开放持久存储。')+library.map((r,k)=>`<button class="p-option" data-action="past" data-index="${k}"><b>${new Date(r.end).toLocaleString('zh-CN',{hour12:false})}</b><span>${e(r.completed_to)} · ${r.evidence.length} 个目标</span>›</button>`).join(''):small('还没有保存的演练报告。'))
}
function detailRows(r){
 return r.evidence.map(q=>pane(title(e(q.id),e(q.human)),textLine('证据',q.source==='synthetic_return_pair'?'模拟同位 · 合成双帧':'未回位 · 无同位证据'),small('需复核。'+(q.source!=='synthetic_return_pair'?'未用样例代替证据。':!r.reference_demo?'缺合格参照。':q.synthetic_gap_in_view?'样例原有缺口，不能归因为处理。':'结构待人工检查。')))).join('')||small('未纳入任何目标。')
}
function recordDetails(index){
 const r=library[index];if(!r)return;
 modal('演练详情',reportFacts(r)+detailRows(r)+small(e(r.id)+' · 纯合成记录，硬件未连接。'),B('历史记录','history')+B('下载 JSON','download','',false,{kind:'json',index})+B('下载 HTML','download','primary',false,{kind:'html',index}));
}
function printable(r){
 return `<!DOCTYPE html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${e(r.id)}</title><style>body{max-width:850px;margin:4vw auto;padding:0 4vw;font-family:Georgia,SimSun,serif;line-height:1.65;color:#1b1d23}h1,h2{font-weight:600}section{break-inside:avoid;margin:18px 0;padding:15px;border:1px solid #bfc1c6;border-radius:12px}.p-line,.p-title{display:flex;justify-content:space-between;gap:10px;border-bottom:1px solid #ddd;padding:7px 0}.p-title{font-size:1.2em}figure{display:inline-block;width:31%;margin:8px 1% 0}img{width:100%}small{color:#52545a}p{margin:6px 0}</style><small>MCV　/　${e(r.id)}　/　5952fa7</small><h1>无泵演练报告</h1><p>全程使用合成图像，未驱动平台或泵。实位、去除率和结构完好情况均未验证。</p>${reportFacts(r)}<p>${e(new Date(r.end).toLocaleString('zh-CN'))}　·　参考图${r.reference_demo?'仅作演示':'缺失'}</p><h2>标注与微调</h2>${r.items.map(i=>textLine(i.id+'　'+(i.kind==='P'?'保护区':i.included?'待处理区':'已排除'),(areaPx(i.g)*(r.range_mm/1200)**2).toFixed(4)+' mm²'+(i.endpoint?' · XYZ '+i.endpoint.join('/')+'/'+i.z+' 步':''))).join('')}${small(r.assumption?'假设半径 '+r.assumption.radius_um+' µm，误差 '+r.assumption.error_um+' µm。未标定。':'未叠加假设作用范围。')}<h2>逐团记录</h2>${detailRows(r)}${r.evidence.filter(q=>q.source==='synthetic_return_pair').map(q=>`<section><b>${q.id}　·　模拟回位后的合成对照</b><br>${(r.reference_demo?['a','b','gold']:['a','b']).map(k=>`<figure><img alt="合成图" src="${opt.crop(k,q.synthetic_center_px,560,430,550)}"><figcaption>${k==='gold'?'参照示例':'观察 '+k.toUpperCase()}</figcaption></figure>`).join('')}</section>`).join('')}<h2>操作轨迹</h2>${r.log.map(v=>textLine(e(v.time),e(v.event))).join('')}</html>`;
}
function download(kind,r){
 const file=new Blob([kind==='json'?JSON.stringify(r,null,2):printable(r)],{type:kind==='json'?'application/json':'text/html;charset=utf-8'});
 const a=document.createElement('a');a.href=URL.createObjectURL(file);a.download=r.id+'.'+kind;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),4000);
}
function stopRun(reason='已停止'){
 if(s.saved||!s.page||s.tour)return;
 clearInterval(loopClock);job=ed=null;largeView=false;lightQueue?.clearPending();if(document.fullscreenElement===host)document.exitFullscreen().catch(()=>{});closePop();s.armed=false;s.known=false;s.at=null;s.stopped=true;s.message=reason;log(reason+' · 撤销武装和当前位置');render()
}
function stopPage(){
 return `<div class="p-stop"><div>${I('stop')}<h2>${s.message}</h2>${small('已解除武装，位置未知。本轮不会自动回位。')}${group(B('新一轮','again'),B('保存已有记录','end','primary'))}</div></div>`
}
function animate(task,count,ms,tick,finish){
 if(job||!s.armed||!s.known||!power())return;
 job=task;let k=0;tick(0);render();
 loopClock=setInterval(()=>{if(job!==task)return;k++;tick(k);if(k>=count){clearInterval(loopClock);job=null;finish()}render()},ms)
}
function autofocus(){
 if(!canFocus())return;
 const start=s.z,delta=136-start;
 const low=s.scene==='low'&&s.focus!=='low_confidence'||Math.abs(delta)>100||s.light<10;
 s.samples=[];s.focus='focusing';s.done=0;s.items=[];s.at=null;s.rounds.forEach(q=>q.historical=true);s.zoom=s.aligned=false;
 s.startZ=start;s.startXY=[...s.pos];const center=Math.max(-90,Math.min(90,delta)),dir=center>=0?1:-1;
 const coarse=Array.from({length:11},(_,n)=>start+n*dir*10);
 const fine=[-10,-7,-4,-2,0,2,4,7,10,0].map(v=>start+center+v);
 const heights=coarse.concat(fine);
 animate('focus',21,88,n=>{if(!n)return;const z=heights[n-1];s.samples.push({z_um:z,phase:n<12?'coarse':'fine',score:low?107+Math.sin(n)*.5:Math.round(38+198*Math.exp(-((z-136)**2)/357))})},()=>{s.focus=low?'low_confidence':'focused';s.z=low?start:136;log(low?'对焦低置信，未锁焦':'演练固定焦点 136 步')});
}
function fakeScan(){
 s.items=[];s.at=null;s.done=0;s.aligned=false;const total=pGrid().total;
 animate('scan',total,total===35?57:31,n=>s.done=n,()=>{s.pos=[...s.startXY];log('完成 '+total+' 幅合成扫描 · Z '+zNow()+' 步')});
}
function redrawStatus(){
 host.querySelectorAll('.p-head details[open]').forEach(n=>n.open=false)
}

function featureMenu(){
 modal('重点体验',small('直接试用三个改进。样例不会写入报告。')+
   [['layers','本轮能力','先看能做到哪一步'],['protect','保护区与目标','移动滑块，看误差外沿'],['eye','同位对照','查找样片上的断口']].map(([ic,t,h],j)=>`<button class="p-option p-feature" data-action="tour" data-id="${j}">${I(ic)}<b>${t}</b><span>${h}</span>${I('next')}</button>`).join(''),B('从第一步开始','start','primary'));
}
function openTour(j){
 if(j===0){modal('本轮能做到哪一步',deviceSummary(),B('返回重点体验','features')+B('看联合标注 →','tour','primary',false,{id:'1'}));return}
 closePop();s=initial();s.tour=true;s.page=j===1?3:5;
 createItem('P',{shape:'rect',points:boxPoints([390,452],[690,680])});
 createItem('T',{shape:'circle',cx:745,cy:490,r:40});s.zoom=true;render()
}
function tourHead(){
 return `<header class="p-head kiosk-header p-tour"><button class="p-logo" data-action="leaveTour">MCV<small>离线</small></button><strong>${s.page===3?'03　人工标点':'05　模拟复检'}</strong><div class="p-status"><b>样例预览</b><span>无泵 · 不留档</span></div>${B('本轮能力','tour','p-light',!!ed,{id:'0'})}${B('退出体验','leaveTour','',!!ed)}</header>`;
}
function tourRender(){
 const page=s.page===3?markPage():reviewPage();
 const next=s.page===3?B('看复检对照 →','tourNext','primary',!includes().length):B('开始完整流程 →','start','primary');
 host.innerHTML=tourHead()+(ed?'<div class="p-edit"></div>':page.slice(0,page.indexOf('<div class="p-foot">'))+foot(s.page===3?B('返回封面','leaveTour','p-light'):B('← 标点','tourBack','p-light'),(s.page===5?B('人工决定','decision'):'')+next));
 if(ed)mountDraw();
}

function render(){
 msg.hidden=true;
 if(largeView){host.innerHTML=fullPage();paintLens();return}
 if(s.tour){tourRender();return}
 if(!s.page){host.replaceChildren(document.getElementById('cover').content.cloneNode(true));return}
 host.innerHTML=topbar()+(s.saved?reportPage():s.stopped?stopPage():ed?'<div class="p-edit"></div>':[null,focusPage,scanPage,markPage,adjustPage,reviewPage,reportPage][s.page]());
 if(ed)mountDraw();paintLens();
 const menuSteps=host.querySelectorAll('.workflow-steps li');
 menuSteps.forEach((li,j)=>{li.innerHTML=B(focusLabels[j],'help','p-light',!!job||!!ed,{n:j+1}).replace('>'+focusLabels[j], '><span class="p-idx">'+String(j+1).padStart(2,'0')+'</span>'+focusLabels[j]+I('info'))});
}
function act(k,a,node){
 const i=cur(),t=s.items.find(q=>q.id===a.id);
 if(k==='stop'){stopRun();return}
 if(k==='close'){closePop();return}
 if(k==='yes'){const run=pending;closePop();run?.();return}
 if(job)return;
 if(handlePrep(k,a))return;
 switch(k){
  case 'features':featureMenu();break;
  case 'tour':openTour(+a.id);break;
  case 'leaveTour':closePop();ed=null;s=initial();render();break;
  case 'tourBack':s.page=3;render();break;
  case 'tourNext':if(includes().length){s.sel=(i?.included&&i.kind==='T'?i:includes()[0]).id;s.page=5;render()}break;
  case 'start':runStart('current');break;
  case 'home':changeRun('current',true);break;
  case 'again':changeRun(s.scene);break;
  case 'scenes':scenes();break;
  case 'scene':if(Object.hasOwn(scenarios,a.id))changeRun(a.id);break;
  case 'tools':menu();break;
  case 'hardware':hardware();break;
  case 'connections':connections();break;
  case 'help':help(a.n||s.page);break;
  case 'log':showLog();break;
  case 'history':history();break;
  case 'past':recordDetails(+a.index);break;
  case 'details':recordDetails(library.indexOf(s.saved));break;
  case 'download':download(a.kind,a.index==null?s.saved:library[a.index]);break;
  case 'end':if(!s.saved)closing();break;
  case 'zero':if(!power()||!isSignal())return;ask('在模拟最低点记零',textLine('模拟 XYZ','0 / 0 / 0 步')+small('只建立演练参考系。真机须人工确认 Z 在最低点，记零不会自动寻零。'),'确认归零',()=>{s.known=s.zero=true;s.epoch++;s.pos=[0,0];s.z=0;log('建立模拟参考系 '+s.epoch);render()});break;
  case 'arm':if(!s.zero||!power())return;
   if(s.armed){s.armed=false;log('解除武装');render()}else ask('武装本轮演练',small('对焦、扫描和回位将分别确认。按停止或闲置十分钟会解除武装。'),'确认武装',()=>{s.armed=true;log('流程武装 · 仅演练');render()});break;
  case 'focus':if(canFocus())ask('从当前位置自动对焦？',textLine('扫描起点 XYZ',[...s.pos,s.z].join(' / ')+' 步')+small('请先确认样品轮廓已大致可见。一次确认只覆盖本次演练对焦。'),'确认对焦',autofocus,true);break;
  case 'skipfocus':if(s.zero)ask('跳过自动对焦？',small('使用当前高度继续。焦点未验证，第五步无法自动回位。'),'跳过并留痕',()=>{s.focus='skipped';s.startZ=s.z;s.startXY=[...s.pos];s.samples=[];log('跳过对焦 · 不允许自动回位');render()});break;
  case 'back':
    if(s.page===2&&s.done){ask('回到对焦？',small('将清空这次扫描和标注，旧回位仅作历史。'),'返回对焦',()=>{invalidate();s.done=0;s.items=[];s.pos=[...s.startXY];s.focus='';s.samples=[];go(1)});break}
    if(s.page===4&&s.at)return;
    if(s.page>1&&s.page<6){if(s.page===3)s.aligned=false;go(s.page-1)}break;
  case 'next':
   if(s.page===1&&['skipped','focused'].includes(s.focus)&&s.armed&&s.light)go(2);
   else if(s.page===2&&s.done===pGrid().total){s.aligned=false;go(3)}
   else if(s.page===3&&includes().length){if(i?.kind!=='T'||!i.included)s.sel=includes()[0].id;go(4)}
   else if(s.page===4&&!s.at&&includes().length&&includes().every(x=>x.endpoint)){if(!hasRef())s.mode='frames';go(5)}
   break;
  case 'size':if(!s.done){s.size=a.n;render()}break;
  case 'scan':if(s.armed&&!s.done&&s.light&&isSignal())ask('开始固定高度扫描？',textLine('范围',s.size+' × '+s.size+' mm')+textLine('合成分块',pGrid().total+' 幅')+textLine('高度','Z '+zNow()+' 步'),'确认扫描',fakeScan,true);break;
  case 'tiles':tile(a.k||0);break;
  case 'aligned':case 'raw':s.aligned=k==='aligned';render();break;
  case 'zoom':s.zoom=!s.zoom;render();break;
  case 'add':beginDraw(a.kind);break;
  case 'select':s.sel=t.id;render();break;
  case 'edit':editItem(t);break;
  case 'redraw':beginDraw(t.kind,t);break;
  case 'include':closePop();invalidate();t.included=!t.included;log(t.id+(t.included?' 纳入':' 排除'));render();break;
  case 'remove':ask('删除 '+t.id+'？',small('改动标注后需重新确认微调终点。'),'确认删除',()=>{invalidate();s.items=s.items.filter(x=>x!==t);s.sel=includes()[0]?.id||s.items[0]?.id||'';log('删除 '+t.id);render()});break;
  case 'example':
    if(!s.items.length){createItem('P',{shape:'rect',points:boxPoints([390,452],[690,680])});createItem('T',{shape:'circle',cx:745,cy:490,r:40});s.zoom=true;render()}break;
  case 'range':rangeModal();break;
  case 'clearRange':s.assumed=false;closePop();render();break;
  case 'applyRange':for(const key of ['radius','error'])s[key]=Number(pop.querySelector('[name='+key+']').value);s.assumed=true;s.zoom=true;closePop();log('假设半径 '+s.radius+' / 误差 '+s.error+' µm');render();break;
  case 'choose':if(!s.at){s.sel=a.id;s.factor=1;render()}else toast('请先确认终点或撤销微调。');break;
  case 'locate':if(s.armed&&s.known)ask('模拟移到 '+i.id,textLine('标点 X / Y',stepsXY(i).join(' / ')+' 步')+textLine('固定 Z',zNow()+' 步')+small('只演练平移，未核实物理位置。'),'确认定位',()=>{s.restore=[...s.pos];s.pos=stepsXY(i);s.at=i.id;log(i.id+' 模拟定位');render()},true);break;
  case 'nudge':if(s.at&&s.armed){const v=[s.pos[0]+a.x*s.step,s.pos[1]+a.y*s.step];if(v.some((n,k)=>n<s.startXY[k]||n>s.startXY[k]+s.size*preset.STEPS_PER_MM)){toast('已到合成画面边界。');return}s.pos=v;log('点动至 '+v.join(' / ')+' 步');render()}break;
  case 'stride':stepChoice();break;
  case 'setstep':s.step=a.n;closePop();render();break;
  case 'undoAdjust':s.pos=s.restore;s.at=null;log('撤销本次模拟微调');render();break;
  case 'finishAdjust':if(s.at===i.id)ask('确认 '+i.id+' 的终点',textLine('X / Y',s.pos.join(' / ')+' 步')+textLine('Z',zNow()+' 步')+small(sameXY(s.pos,stepsXY(i))?'已核对中心，保留零偏移。':'保留修正后的模拟坐标。'),'保存终点',()=>{
    s.rounds.filter(q=>q.id===i.id).forEach(q=>q.historical=true);i.endpoint=[...s.pos];i.epoch=s.epoch;i.z=zNow();i.visits=0;delete i.decision;s.at=null;log(i.id+' 核对终点 '+i.endpoint.join('/'));s.sel=includes().find(q=>!q.endpoint)?.id||i.id;render()});break;
  case 'away':if(!reason(i)&&sameXY(s.pos,i.endpoint))ask('先模拟离位',small('当前就在终点，不能算作回位。先沿 X 方向模拟移开 16 步。'),'确认离位',()=>{s.pos[0]+=s.pos[0]+16>s.startXY[0]+s.size*preset.STEPS_PER_MM?-16:16;log('模拟离位 · X 偏移 16 步');render()},true);break;
  case 'visit':if(!reason(i)&&!sameXY(s.pos,i.endpoint))ask('核对回位高度',textLine('微调终点',i.id+'　'+i.endpoint.join(' / ')+' 步')+textLine('固定 Z',zNow()+' 步')+small('确认 Z 未变后，模拟回位并生成无泵双帧。'),'Z 已核对，模拟回位',()=>{
    if(reason(i)||sameXY(s.pos,i.endpoint))return;
    s.rounds.push({time:clockText(),id:i.id,round:++i.visits,from:s.pos,to:i.endpoint,z:i.z,epoch:i.epoch,historical:false,source:'synthetic',physical_effect_verified:false});s.pos=[...i.endpoint];delete i.decision;log(i.id+' 模拟回位，第 '+i.visits+' 轮 · 无泵');render();toast('已记录模拟回位 · 未验证实位')},true);break;
  case 'mode':s.mode=a.v;render();break;
  case 'overlay':s.overlay=!s.overlay;render();break;
  case 'magnify':s.factor=s.factor>1?1:1.95;render();break;
  case 'finding':finding(i);break;
  case 'decision':decide();break;
  case 'setDecision':{const choice=['需复核','跳过','登记建议','强制继续'][a.j];const set=()=>{closePop();i.decision=choice;log(i.id+' · '+choice+' · 无执行');render()};if(a.j===3)ask('带缺项继续？',small('保留“需复核”和全部缺项，不改写质量结论。'),'确认记录',set);else set();break}
 }
}
document.addEventListener('click',ev=>{
 lastInput=Date.now();if(!ev.target.closest('.step-menu'))redrawStatus();
 const node=ev.target.closest('[data-action]');if(!node||node.disabled)return;
 const k=node.dataset.action;
 if(node.closest('.step-menu'))redrawStatus();
 if(pop.childElementCount&&!pop.contains(node)&&k!=='stop')return;
 act(k,{...node.dataset,...JSON.parse(node.dataset.args||'{}')},node);
});
document.addEventListener('input',ev=>{
 lastInput=Date.now();
 if(ev.target.name==='wipe'){s.wipe=+ev.target.value;host.querySelector('.p-wipe').style.clipPath='inset(0 '+(100-s.wipe)+'% 0 0)';host.querySelector('.p-divider').style.left=s.wipe+'%'}
 if(['radius','error'].includes(ev.target.name)){const i=includes().find(i=>i.id===s.sel)||includes()[0];updateRange(distData(i),i)}
});
document.addEventListener('keydown',ev=>{
 lastInput=Date.now();
 if(ev.key==='Escape'){if(pop.childElementCount)closePop();else redrawStatus()}
 if(ev.key==='Tab'&&pop.childElementCount){
  const nodes=[...pop.querySelectorAll('button:enabled,input'),...host.querySelectorAll('[data-action="stop"]:enabled')];let j=nodes.indexOf(document.activeElement);
  ev.preventDefault();nodes[(j+(ev.shiftKey?-1:1)+nodes.length)%nodes.length]?.focus()
 }
});
document.addEventListener('pointerdown',()=>lastInput=Date.now(),{passive:true});
setInterval(()=>{if(s.armed&&Date.now()-lastInput>=600000)stopRun('闲置超时，已停止')},1000);
window.addEventListener('pagehide',()=>{if(s.armed)stopRun('离开页面，已停止')});
render();
