import {View,button,nav,escape as e,fill,mount,setNavigation,portraitStatus} from './components.js';
import {positionCard,renderAdjustment} from './adjust.js';
import {reviewHTML,reportRoundsHTML,rollAttrs,targetGeometryArea} from './loop.js';
import {flowHTML} from './flow.js';
import {latestTarget,targetJudgment,workTargetMarkers} from './target-shapes.js';
import './annotation.js';
import './dataset-upload.js';
export const PHASES={idle:'待机',live:'待扫描',capturing:'抓图中',detecting:'检测中',scanning:'扫描中',review:'全图审核',planning:'规划中',cleaning:'清洗中',rechecking:'复检中',recheck_decision:'复检决策',done:'已完成',stopped:'已停止'};
export const GEARS=[32,160,320,1600,3200,6400].map((value,i)=>({value,label:['0.1','0.5','1','5','10','20'][i]+' mm · '+value+' 步'}));
export const pages=new Map();
export function registerPage(id,title,component,icon,internal=false,navOrder=null){pages.set(id,{id,title,component,icon,internal,navOrder});setNavigation([...pages.values()].filter(p=>p.navOrder!==null&&!p.internal).sort((a,b)=>a.navOrder-b.navOrder))}
class Home extends View{
render(){this.innerHTML='<section class="home" data-action="nav" data-args="'+e(JSON.stringify({id:'work'}))+'" tabindex="0" aria-label="展示首页，点击进入工作台"><img class="hero-image" src="/assets/home.webp" alt="微觅智造整机理想架构示意，非实物照片"><div class="home-brand"><button class="logo" data-logo>MICROCLEANING · VISION</button><span class="tag">MOCK · 未接实机</span></div><div class="hero-copy"><h1>微觅智造</h1><p>微纳 3D 打印聚焦显影技术开拓者</p></div><div class="keywords">识别定位 · 定点清洗 · 闭环复检</div><div class="tap">点击任意处进入工作台</div><div class="caption">理想架构示意 · 非实物照片</div></section>'}
}
class Work extends View{
render(){
const s=this.data.state||{}, ts=s.targets||[], active=!!s.busy, phase=s.phase||'idle', p=s.position||{};
if(s.adjustment?.active){renderAdjustment(this,this.data);if(this.insertAdjacentHTML)this.insertAdjacentHTML('afterbegin',flowHTML(s,{step:3}));else this.innerHTML=flowHTML(s,{step:3})+this.innerHTML;return}
this.innerHTML='<section class="d8-work-shell">'+flowHTML(s,{step:this.data.flowStep})+'<section class="work"><aside class="rail"><div class="card brand-card"><div class="brand">MICROCLEANING · VISION</div><h1>清洗工作台</h1><p class="muted">显微智能自清洗平台 · 工位 01</p>'+portraitStatus(s)+'<div style="margin-top:var(--pad)">'+nav('work')+'</div></div>'+positionCard(s,{entry:true})+'<div class="metrics" id="metrics"></div><div class="card"><div id="status"></div><div class="meta-grid"><div><small>相机</small><span>'+ (s.camera?'已打开（模拟）':'未打开')+'</span></div><div><small>模式</small><span>Mock 仿真</span></div><div><small>串口</small><span>协议替身</span></div><div><small>泵 / 阀</small><span>'+(s.pump?'模拟运行':'未运行')+'</span></div></div></div><div class="card"><h3>闭环进度</h3><div id="steps"></div></div><div class="card" id="hints"><h3>操作提示</h3></div></aside><div class="stage"><mcv-safety></mcv-safety>'+(s.frame?'<img class="frame '+(s.light?'':'dim')+'" src="'+s.frame+'" alt="Mock 合成显微画面">':'<div class="scene-empty"><span class="tag">LIVE VIEW · MOCK</span><strong>摄像头未打开</strong><p>开启合成画面，开始一轮工作</p>'+button('打开摄像头','camera.open',{},'primary',active||s.stopped)+'</div>')+'<div id="markers"></div><div id="target-detail"></div><div class="stage-caption">MOCK 合成图 · '+e(PHASES[phase]||phase)+' · 非实物效果</div></div><div class="deck"><div class="card audit"><h3>'+(s.report?'本轮结果':'目标审核')+'</h3><div id="targets"></div></div><div class="card controls"><div class="row">'+button('打开摄像头','camera.open',{},'',active||s.camera||s.stopped)+button('扫描合成全图','detect',{},'primary',active||phase!=='live')+'</div><div class="row">'+button(s.report?'再来一轮':phase==='recheck_decision'?'继续复检决策':'进入全图审核',s.report?'reset':'nav',s.report?{}:{id:'review'},'primary',active||(!s.report&&!['review','recheck_decision'].includes(phase)))+button('停止','stop',{},'danger')+(s.stopped?button('复位重开','reset',{},'',active):'')+'</div></div></div></section></section>';
fill(this,'#status','mcv-big-status',{label:PHASES[phase],state:phase==='stopped'?'near':phase==='done'?'ok':active?'mid':''});
fill(this,'#steps','mcv-steps',{step:s.step??-1});
const metrics=this.querySelector('#metrics');
[{label:'对焦方差',value:s.focus??'—',status:'合成像素指标',limit:'未设实物合格阈值',tone:'b'},
{label:'污染目标',value:ts.length||'—',unit:'处',status:phase==='review'?'等待审核':'Mock 场景',limit:'数量不代表清洁程度',tone:'a'}].forEach(d=>mount(metrics,'mcv-metric',d));
[{text:'物理急停未验收，实机不放行。',level:'danger'},{text:p.known?'位置为账本估算，不是物理反馈。':'位置未知：点动前先人工对位并归零。',level:'warning'},
{text:'扫描与复检使用确定性合成脚本，不代表实物效果。'}].forEach(d=>fill(this,'#hints','mcv-hint',d));
if(s.report)this.querySelector('#targets').innerHTML='<p>'+e(s.report.conclusion)+'</p><p class="muted">检测 '+s.report.before+' 处 · 处理 '+s.report.processed+' 处 · 剩余 '+s.report.residual+' 处</p><small>Mock 场景，非物理去除率；本机 JSON 已归档</small>';
else if(!ts.length)this.querySelector('#targets').innerHTML='<p class="muted">尚无检测结果</p>';
else ts.forEach(t=>fill(this,'#targets','mcv-check',{...t,disabled:phase!=='review'||active}));
this.querySelector('#markers').innerHTML=workTargetMarkers(s);
const target=ts.find(t=>t.id===s.selected);
if(target&&phase==='review')fill(this,'#target-detail','mcv-glass',target);
}
}
const JOG_GEARS=GEARS.slice(0,4);
const Z_JOG_GEARS=[
  {value:10,label:'10μm'}, {value:100,label:'100μm'},
  {value:1000,label:'1mm'}, {value:5000,label:'5mm'},
];
const Z_JOG_DIRECTIONS=[{label:'Z+ 上',direction:'UP'},{label:'Z− 下',direction:'DOWN'}];
const Z_MAX_STEPS=20000;
const JOG_DIRECTIONS=[
  {label:'↑ Y− 后',dx:0,dy:-1,placement:'up'},
  {label:'← X− 左',dx:-1,dy:0,placement:'left'},
  {label:'→ X+ 右',dx:1,dy:0,placement:'right'},
  {label:'↓ Y+ 前',dx:0,dy:1,placement:'down'},
];
// The shell replaces the page on each state update. Keep an in-flight click
// exclusive across those replacements while leaving the shell's STOP path free.
const jogDispatches=new WeakSet();
const zJogGearsByShell=new WeakMap();

class Jog extends View{
  constructor(){
    super();
    this.addEventListener('click',event=>{
      const gear=event.target.closest('.jog-console-z-gears button');
      if(gear){
        event.stopPropagation();
        const shell=this.closest('mcv-shell');
        if(shell&&!gear.disabled){
          zJogGearsByShell.set(shell,JSON.parse(gear.dataset.args).value);
          this.render();
        }
        return;
      }
      const direction=event.target.closest('.jog-console-direction');
      if(!direction)return;
      event.stopPropagation();
      if(!direction.disabled)this.sendDirection(JSON.parse(direction.dataset.args));
    });
  }

  blockedReason(zDirection){
    const s=this.data.state||{};
    if(s.stopped)return '已停止：请重新人工归零';
    if(s.confirmation)return '请先处理待确认项';
    if(s.busy)return '正在执行操作，请稍候';
    if(!s.position?.known)return '位置未知：请人工对位并归零';
    if(!this.data.online)return '桥未连接';
    if(zDirection){
      if(s.adjustment||s.treatment?.active)return '请先退出处理台或结束人工微调，再进行 Z 点动';
      const z=s.position.z_steps;
      if(!Number.isInteger(z))return 'Z 位置未知：请将 Z 移到最低点，再人工归零';
      if(zDirection==='UP'&&z>=Z_MAX_STEPS)return 'Z 已到上界';
      if(zDirection==='DOWN'&&z<=0)return 'Z 已到下界';
    }
    return '';
  }

  async sendDirection(args){
    const shell=this.closest('mcv-shell');
    if(!shell||this.blockedReason(args.direction)||jogDispatches.has(shell))return;
    const {state,send}=this.data;
    let cancelled=false;
    const cancelOnClick=event=>{
      const action=event.target.closest('[data-action]')?.dataset.action;
      if(['stop','zero','nav','flow.nav','slide.open'].includes(action))cancelled=true;
    };

    jogDispatches.add(shell);
    shell.addEventListener('click',cancelOnClick,true);
    this.render();
    try{
      if(!state.armed&&!(await send('arm')))return;
      const current=shell.querySelector('mcv-jog');
      const latest=current?.data.state;
      if(cancelled||shell.route!=='jog'||latest?.session!==state.session
          ||!latest?.armed||current.blockedReason(args.direction))return;
      await current.data.send('jog',args);
    }finally{
      shell.removeEventListener('click',cancelOnClick,true);
      jogDispatches.delete(shell);
      shell.querySelector('mcv-jog')?.render();
    }
  }

  render(){
    const s=this.data.state||{},p=s.position||{};
    const gear=JOG_GEARS.some(option=>option.value===this.data.gear)?this.data.gear:320;
    const shell=this.closest('mcv-shell');
    const pending=jogDispatches.has(shell);
    const zGear=zJogGearsByShell.get(shell)??Z_JOG_GEARS[0].value;
    const reason=this.blockedReason()||(pending?'正在提交点动，请稍候':'');
    const readings=p.known?[['X',p.x_steps],['Y',p.y_steps]].map(([axis,steps])=>
      '<div class="jog-console-reading"><span class="muted">'+axis+' 轴</span><strong>'+
      e((steps/320).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:6}))+
      ' mm</strong><span class="muted">'+e(steps)+' 步</span></div>').join(''):'<p>位置未知</p>';
    const gears=JOG_GEARS.map(({value,label})=>
      button(label,'gear',{value},gear===value?'selected':'',pending)
        .replace(' type="button"',' type="button" aria-pressed="'+(gear===value)+'"')).join('');
    const directions=JOG_DIRECTIONS.map(({label,dx,dy,placement})=>
      button(label,'jog.direction',{dx,dy,steps:gear},'jog-console-direction jog-console-'+placement,!!reason,reason)).join('');
    const zReading=p.known&&Number.isInteger(p.z_steps)&&Number.isFinite(p.z_mm)
      ?'<strong>'+p.z_mm.toFixed(3)+' mm</strong><span class="muted">'+e(p.z_steps)+' 步</span>'
      :'<p>位置未知</p>';
    const zGears=Z_JOG_GEARS.map(({value,label})=>
      button(label,'jog.z.gear',{value},zGear===value?'selected':'',pending)
        .replace(' type="button"',' type="button" aria-pressed="'+(zGear===value)+'"')).join('');
    const zDirections=Z_JOG_DIRECTIONS.map(({label,direction})=>{
      const blocked=reason||this.blockedReason(direction);
      return button(label,'jog.direction',{direction,steps:zGear},'jog-console-direction',!!blocked,blocked);
    }).join('');
    const zReason=reason?'':(this.blockedReason('UP')||this.blockedReason('DOWN'));
    const zLimitIndicator=(axis,label,tripped)=>{
      const state=tripped===true?'near':tripped===false?'ok':'';
      const status=tripped===true?'已触发':tripped===false?'未触发':'未知';
      return '<div class="jog-console-z-limit'+(tripped===true?' triggered':'')+'" data-limit-axis="'+axis+'" data-limit-state="'+(tripped===true?'triggered':tripped===false?'clear':'unknown')+'">'+
        '<mcv-dot state="'+state+'" label="'+e(label+' · '+status)+'"></mcv-dot>'+
        '<span>'+e(label)+'</span><small>'+e(status)+'</small></div>';
    };
    const zLimitItems=[];
    if(s.z_limits&&typeof s.z_limits==='object'){
      if(Object.prototype.hasOwnProperty.call(s.z_limits,'up')){
        zLimitItems.push(zLimitIndicator('up','上限位',s.z_limits.up));
      }
      if(Object.prototype.hasOwnProperty.call(s.z_limits,'down')){
        zLimitItems.push(zLimitIndicator('down','下限位',s.z_limits.down));
      }
    }
    const zLimits=zLimitItems.length
      ?'<div class="jog-console-z-limits" role="group" aria-label="Z 轴限位状态">'+zLimitItems.join('')+'</div>'
      :'';
    const zZone='<section class="stack jog-console-z" aria-labelledby="jog-console-z-title">'+
      '<h3 id="jog-console-z-title">Z 轴点动</h3>'+
      '<div class="jog-console-reading jog-console-z-reading">'+zReading+
      '<span class="muted">行程区间 0–20.00mm</span></div>'+
      zLimits+
      '<div class="segments jog-console-z-gears" role="group" aria-label="Z 轴点动步长">'+zGears+'</div>'+
      '<div class="jog-console-z-directions" role="group" aria-label="Z 轴点动方向">'+zDirections+'</div>'+
      '<p class="muted">人工归零前，确认 Z 已在最低点。</p>'+
      '<p class="muted" role="status">'+e(zReason)+'</p></section>';
    const mode=s.mode==='real'?'实机 · 位置为脉冲账本':'MOCK · 未接实机 · 位置为脉冲估算';
    const slide=s.mode==='real'?'':button('无目标滑动微调 →','slide.open',{id:null},'primary',s.busy||s.stopped||pending);
    this.innerHTML='<section class="page"><div class="page-head brand-card"><h1>平台滑动微调</h1>'+
      nav('jog')+portraitStatus(s)+'</div><section class="card stack jog-console"'+
      (s.confirmation?' data-confirming':'')+'><h2>实机点动控制台</h2>'+
      '<p class="muted">'+mode+'</p><div class="jog-console-layout"><div class="stack">'+
      '<h3>平台位置 · 脉冲账本</h3><div class="jog-console-readings">'+readings+'</div>'+
      '<h3>点动步长</h3><div class="segments jog-console-gears" role="group" aria-label="点动步长">'+gears+'</div>'+
      '<div class="row jog-console-actions">'+button('人工归零','zero',{},'',s.busy||pending)+
      button('停止','stop',{},'danger jog-console-stop')+slide+'</div></div>'+
      '<div class="stack"><h3>方向 · 从机器正面看</h3><div class="jog-console-pad" role="group" aria-label="点动方向">'+
      directions+'</div><p class="muted jog-console-reason" role="status">'+e(reason)+'</p></div>'+
      zZone+'</div></section></section>';
  }
}
class PanoramaReview extends View{
render(){this.innerHTML=reviewHTML(this.data.state||{},this.data)}
}
export function reportActionsHTML(s){
 const below=(s.targets||[]).filter(t=>t.included&&latestTarget(t,s)?.passed!==true);
 if(!below.length)return '';
 return '<section class="card stack d8-report-actions" data-below-count="'+below.length+'"><h2>还有 '+below.length+' 个未达标</h2><p class="muted">继续单目标处理，或按原复洗流程再洗当前未达标目标。</p><div class="row">'+button('逐个处理未达标','treatment.open',{id:below[0].id,source:'report'},'primary',s.busy||s.stopped)+button('再洗一轮','recheck.rewash',{},'',s.busy||s.stopped)+'</div></section>';
}

function reportTargetsHTML(s){
 const targets=s.targets||[];if(!targets.length)return '';
 return '<section class="card stack d8-report-target-section"><h2>目标清单 · 最新状态</h2><p class="muted">逐目标行随单目标处理更新；下方已生成轮次的汇总快照保留。</p><table class="report-targets"><thead><tr><th scope="col">编号</th><th scope="col">坐标（x / y）</th><th scope="col">审核 / 处理</th><th scope="col">最新残留 / 清洗率</th><th scope="col">最新来源</th><th scope="col">行动</th></tr></thead><tbody>'+targets.map(t=>{
  const latest=latestTarget(t,s),judgment=targetJudgment(t,s),area=targetGeometryArea(t,s.panorama);
  return '<tr data-target-id="'+e(t.id)+'" data-area-after="'+e(latest?.area_after??'')+'" data-rate="'+e(latest?.rate??'')+'" data-rate-display="'+e(latest?.rate_display??'')+'" data-latest-source="'+e(latest?.source||'脚本轮次')+'"><th scope="row">'+e(t.id)+(area!==null?'<br><small data-report-area="'+e(area)+'">'+area.toFixed(3)+' mm²</small>':'')+'</th><td>'+Number(t.x).toFixed(1)+'% / '+Number(t.y).toFixed(1)+'%</td><td>'+(t.included?'已纳入':'已排除')+'<br><span class="report-processed">'+(t.cleaned?'<span aria-hidden="true">✓</span> 已处理':'未处理')+'</span></td><td>'+(latest?Number(latest.area_after).toFixed(3)+(area!==null?' mm²':'（Mock 脚本面积）'):'—')+'<br><strong class="'+(judgment?(judgment.passed?'cleared':'residual'):'')+'">'+(judgment?e(judgment.rate_display)+'% · '+(judgment.passed?'✓ 达标':'! 未达标'):'未判定')+'</strong></td><td>'+e(latest?.source||'脚本轮次')+'</td><td>'+button('详情 / 处理这个 →','treatment.open',{id:t.id,source:'report'},'d8-target-entry',s.busy||s.stopped)+'</td></tr>';
 }).join('')+'</tbody></table></section>';
}

class Report extends View{
render(){
const s=this.data.state||{},r=s.report,targets=s.targets||[],logs=(s.logs||[]).slice(-8).reverse();
const heading=flowHTML(s,{step:5})+'<div class="page-head brand-card"><h1>结果报告</h1>'+nav('report')+portraitStatus(s)+'</div>';
if(!r){this.innerHTML='<section class="page report-page">'+heading+'<div class="empty report-empty"><span class="tag">MOCK</span><h2>本轮还没有结果</h2><p class="muted">前往工作页，完成识别、审核、清洗与复检后查看本轮结果。</p>'+button('前往工作页','nav',{id:'work'},'primary')+'</div></section>';return}
const warning=r.residual>0,completed=new Date(r.time*1000),validTime=Number.isFinite(completed.getTime());
this.innerHTML='<section class="page report-page">'+heading+
'<section class="card stack report-conclusion '+(warning?'report-warning':'')+'" aria-labelledby="report-conclusion-title" data-mode="'+e(r.mode)+'" data-evidence="'+e(r.evidence)+'" data-physical-effect-verified="'+e(r.physical_effect_verified)+'"><span class="tag">MOCK · 本轮结果</span><h2 id="report-conclusion-title">'+e(r.conclusion)+'</h2><p class="report-evidence">Mock 合成场景 · 非物理去除率 · 物理效果未验证</p><p class="muted">完成时间：<time data-epoch="'+e(r.time)+'" datetime="'+(validTime?completed.toISOString():'')+'">'+(validTime?e(completed.toLocaleString('zh-CN',{hour12:false})):'时间不可用')+'</time> · 协议版本：<span class="report-protocol">'+e(r.protocol)+'</span></p></section>'+
'<div class="report-metrics" id="report-metrics" role="group" aria-label="本轮计数"></div>'+
(s.frame?'<figure class="card report-frame"><h2>复检画面</h2><img src="'+e(s.frame)+'" alt="Mock 合成复检画面"><figcaption class="muted">复检画面 · Mock 合成图 · 非实物效果</figcaption></figure>':'')+
reportTargetsHTML(s)+
'<section class="card stack report-log-section"><h2 class="d6-report-enter">本轮日志 <small>· 最近 '+logs.length+' 条</small></h2><div id="report-logs" class="d6-report-enter">'+(logs.length?'':'<p class="muted">本轮暂无日志</p>')+'</div></section>'+reportRoundsHTML(r)+reportActionsHTML(s)+'<div id="dataset-upload"></div></section>';
[{label:'识别目标',value:r.before,tone:'a',status:'未被人工排除的目标'},
{label:'已处理',value:r.processed,tone:'c',status:'Mock 处理标记'},
{label:'复检残留',value:r.residual,tone:'b',state:warning?'mid':'',status:warning?'请核对纳入目标的未达标状态':'纳入目标全部达标'}]
.forEach(d=>fill(this,'#report-metrics','mcv-metric',{...d,unit:'处',limit:'非物理去除率'}));
logs.forEach(log=>fill(this,'#report-logs','mcv-log',{...log,details:false}));
fill(this,'#dataset-upload','mcv-dataset-upload',{runId:r.run_id,csrfToken:s.csrf_token});
}
}
class Empty extends View{render(){const page=pages.get(this.data.id);this.innerHTML='<section class="page"><div class="page-head brand-card"><h1>'+e(page?.title)+'</h1>'+nav(this.data.id)+portraitStatus(this.data.state)+'</div><div class="empty"><span class="tag">MOCK · FRAMEWORK</span><h2>建设中</h2><p class="muted">此页面已注册，功能将在后续阶段确认。</p>'+button('返回工作页','nav',{id:'work'},'primary')+'</div></section>'}}
class Gallery extends View{
render(){
this.innerHTML='<section class="page"><div class="page-head brand-card"><h1>组件展示 · 16 件</h1>'+nav('gallery')+portraitStatus(this.data.state)+'</div><p class="muted">内部活文档 · 所有数值均为演示 · 不派发运动意图</p><div class="gallery"></div></section>';
const grid=this.querySelector('.gallery');
const section=(title)=>{const el=document.createElement('section');el.className='card stack';el.innerHTML='<h2>'+title+'</h2>';grid.append(el);return el};
let p=section('01 · StatusDot');['ok','mid','near',''].forEach((state,i)=>{const row=document.createElement('div');row.className='row';mount(row,'mcv-dot',{state,label:['正常距离','接近限值','临界','无数据'][i]});row.append(document.createTextNode(['远离限值','接近限值','临界','无数据'][i]));p.append(row)});
p=section('02 · MetricCard');['a','b','c','d'].forEach((tone,i)=>mount(p,'mcv-metric',{label:'演示读数',value:[28,78,96,'—'][i],unit:'%',tone,state:['ok','mid','near',''][i],status:['远离限值','接近','临界','无数据'][i],limit:'示例限值 ≤ 100%'}));
p=section('03 · BigStatus');['待机','检测中','待审核','清洗中','复检中','已完成','已停止'].forEach(label=>mount(p,'mcv-big-status',{label}));
p=section('04 · TileButton');['默认','按下','选中','禁用','危险'].forEach((title,i)=>mount(p,'mcv-tile',{title,subtitle:'主标与副标',variant:['','pressed','selected','','danger'][i],disabled:i===3,reason:'示例：位置未知'}));
p=section('05 · Button');p.insertAdjacentHTML('beforeend',button('主行动','demo',{},'primary')+button('次行动','demo')+button('停止','demo',{},'danger')+button('禁用','demo',{},'',true));
p=section('06 · SegmentPicker');mount(p,'mcv-segments',{value:2,action:'gallery.segment',options:[1,2,3,4].map(value=>({value,label:value+' 档'}))});
p=section('07 · 滑动微调');p.insertAdjacentHTML('beforeend','<p>平台移动使用独立滑动微调页；拖动预览，经一次性武装与人工确认后落账。</p>');
p=section('08 · SafetyPill');mount(p,'mcv-safety',{});
p=section('09 · GlassCard');mount(p,'mcv-glass',{id:'T1',name:'演示目标',area:324,x:30,y:36,approved:true,demo:true});
p=section('10 · ConfirmDialog');mount(p,'mcv-confirm',{id:'demo',kind:'motion',lines:['演示：X 轴 +320 步，不派发实际意图。'],expires_at:Date.now()/1000+20,demo:true});
p=section('11 · StepProgress');mount(p,'mcv-steps',{step:3});mount(p,'mcv-steps',{step:3,horizontal:true});
p=section('12 · HintRow');['info','warning','danger'].forEach(level=>mount(p,'mcv-hint',{level,text:{info:'信息：Mock 数据',warning:'警告：位置未知',danger:'危险：G0 未验收'}[level]}));
p=section('13 · CheckRow');[true,false].forEach(approved=>mount(p,'mcv-check',{id:'T1',name:'演示目标',approved,demo:true}));
p=section('14 · ToggleRow');[true,false].forEach(enabled=>mount(p,'mcv-toggle',{label:'演示照明',enabled,action:'gallery.toggle'}));mount(p,'mcv-toggle',{label:'禁用开关',disabled:true,reason:'维护锁定'});
p=section('15 · PinPad');mount(p,'mcv-pin',{demo:true});mount(p,'mcv-pin',{demo:true,numeric:true});
p=section('16 · Toast / LogRow');p.insertAdjacentHTML('beforeend',button('显示 Toast','demo'));mount(p,'mcv-log',{id:'001',message:'Mock 操作已记录',time:Date.now()/1000-120});
}
}
customElements.define('mcv-home',Home);customElements.define('mcv-work',Work);customElements.define('mcv-jog',Jog);customElements.define('mcv-panorama-review',PanoramaReview);customElements.define('mcv-report',Report);customElements.define('mcv-empty',Empty);customElements.define('mcv-gallery',Gallery);
registerPage('home','展示首页','mcv-home','home',false,3);
registerPage('work','工作页','mcv-work','layout-dashboard',false,0);
registerPage('detect','实时检测','mcv-empty','camera');
registerPage('review','全图审核','mcv-panorama-review','file-report',false,1);
registerPage('monitor','清洗监控','mcv-empty','layout-dashboard');
registerPage('report','结果报告','mcv-report','file-report',false,2);
registerPage('jog','手动点动','mcv-jog','arrows-move',true);
registerPage('gallery','组件展示','mcv-gallery','layout-dashboard',true);
registerPage('annotation','补标形状编辑','mcv-annotation','file-report',true);
