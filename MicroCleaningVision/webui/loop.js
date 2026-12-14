import {steps,stepOf,focusFirst,fixedHeight,workspace as sixWorkspace} from './six-step.js';
import {button,escape as e,motorPower} from './components.js';
import {areaMm,geometryFromTarget} from './shape-geometry.js';
import {shapeOverlay,legacyMarkersHTML,latestTarget} from './target-shapes.js';
import {scanSafetyHTML} from './camera-view.js';

const reading=value=>value===undefined||value===null?'—':e(value);
const fixed=value=>Number.isFinite(Number(value))?Number(value).toFixed(2):'—';
const source=t=>t.source==='manual'?'人工补标':'算法检出';
export function targetGeometryArea(target,panorama){
  const geometry=geometryFromTarget(target);return geometry?areaMm(geometry,panorama):null;
}
function manualEntry(target,panorama,disabled,context){
  if(target.source!=='manual')return '';
  const area=targetGeometryArea(target,panorama);
  const animation=context==='six'?'':rollAttrs('manual-'+context+'-'+target.id,area,{decimals:3,suffix:' mm²'});
  return '<div class="row" data-manual-entry="'+e(target.id)+'">'+(area===null?'':'<span data-target-area="'+e(area)+'"'+animation+'>'+area.toFixed(3)+' mm²</span>')+button('改形状','annotation.edit',{id:target.id},'',disabled)+'</div>';
}

// Presentation metadata only. The original formatted text remains the final value.
export function rollAttrs(key,value,{decimals=0,prefix='',suffix='',signed=false,grouped=false,duration=400}={}){
  if(value===null||value===undefined||!Number.isFinite(Number(value)))return '';
  return ' data-roll-key="'+e(key)+'" data-roll-value="'+e(value)+'" data-roll-decimals="'+decimals+'" data-roll-prefix="'+e(prefix)+'" data-roll-suffix="'+e(suffix)+'" data-roll-signed="'+signed+'" data-roll-grouped="'+grouped+'" data-roll-duration="'+duration+'"';
}

export function rollSpan(key,value,text,options){
  const attributes=rollAttrs(key,value,options);
  return attributes?'<span'+attributes+'>'+e(text)+'</span>':e(text);
}

export function usesWorkflowWorkspace(state){
  if(!state)return false;
  if(state.panorama){
    return (state.mode==='real'||state.panorama.evidence==='mock_scan')&&
      ['review','cleaning','rechecking','recheck_decision','done','stopped'].includes(state.phase);
  }
  return Boolean(state.scan?.artifact_id&&(state.mode==='real'||state.workflow)&&['done','stopped'].includes(state.phase));
}

export const workflowStepsHTML=steps;

// Match the original review rail: give coordinates in the original panorama,
// separate from the stage ledger and the alignment preview.
function reviewContext(target,pano){
  if(!pano)return '';
  const range=pano.range_mm;
  const point=target&&Number.isFinite(target.gx)&&Number.isFinite(target.gy)?
    '<section class="card review-target-detail"><h3>'+e(target.id)+' · '+source(target)+'</h3>'+
    '<p>全图坐标　X '+fixed(target.gx)+'　Y '+fixed(target.gy)+' mm</p></section>':'';
  const coordinates=pano.coordinate_system==='全图坐标 mm · 原点 = 拼接影像左上角 · X 向右 / Y 向下'?
    '左上角为原点　X 向右 · Y 向下':pano.coordinate_system;
  const footprint=Number.isFinite(range?.width)&&Number.isFinite(range?.height)?
    '<section class="card scan-information"><h3>本轮扫描</h3><p>'+fixed(range.width)+' × '+fixed(range.height)+' mm'+
    (Number.isInteger(pano.frame_count)?'　'+pano.frame_count+' 帧':'')+'</p>'+
    (coordinates?'<p class="muted">'+e(coordinates)+'</p>':'')+'</section>':'';
  return point||footprint?'<div class="review-context">'+point+footprint+'</div>':'';
}

export function sixHTML(s,online,deviceControls){
  const t=s.targets?.find(v=>v.id===s.selected);
  const marking=stepOf(s)===(focusFirst(s)?3:2);
  const preview=marking||[1,2,4].includes(stepOf(s));
  const plane=s.panorama?'<div class="six-plane" style="--ratio:'+Number(s.panorama.width_px)/Number(s.panorama.height_px)+
    ';--label-size:'+Number(s.panorama.width_px)*.028+'px">'+panoramaScene(s,{outsideLabels:true})+'</div>':'';
  return sixWorkspace(s,{online,deviceControls,views:{
    target:(r,index)=>markRow(r,t,s.panorama,!online||s.busy||s.stopped,index),
    context:reviewContext(t,s.panorama),
    focus:targetFocusHTML(s,t,online,true),
    panorama:preview&&plane?'<section class="six-preview">'+(marking?'':'<div class="preview-meta">'+
      '<span class="workflow-image-source tag">'+
      (s.panorama.evidence==='real_scan'?'相机拼接原图':'合成拼接原图')+'</span></div>')+plane+'</section>':plane,
    rescan:scanPresetButtons(s,'rescan',{online}),footprint:scanFootprintHTML(s),
    report:workflowActionsHTML(s,{online})
  }});
}

export function loopRoute(state,previous,route){
  if(state?.adjustment?.active){
    if(state.adjustment.step==='confirm')return 'work';
    if(route==='slide-align')return 'slide-align';
    if(route==='report')return 'report';
    return 'work';
  }
  if(usesWorkflowWorkspace(state)&&(['review','report'].includes(route)||route!=='annotation'&&previous?.phase!==state.phase))return 'work';
  if(previous?.phase===state?.phase&&!previous?.adjustment?.active)return route;
  if(['review','recheck_decision'].includes(state?.phase))return 'review';
  if(['scanning','cleaning','rechecking'].includes(state?.phase))return 'work';
  if(state?.phase==='done'&&state.report)return 'report';
  return route;
}

export function panoramaCoordinates(rect,clientX,clientY,panorama){
  const range=panorama?.range_mm;
  if(!range||!rect.width||!rect.height||range.width<=0||range.height<=0)return null;
  const x=(clientX-rect.left)/rect.width,y=(clientY-rect.top)/rect.height;
  if(x<0||x>1||y<0||y>1)return null;
  return {gx:Number((x*range.width).toFixed(4)),gy:Number((y*range.height).toFixed(4))};
}

export function scanReadiness(s, action, online=true) {
  if (!online) return '等待桥连接';
  if (s.stopped) return '请人工对位并重新归零';
  if (s.busy) return '正在处理当前操作';
  if (!s.camera) return '请打开相机';
  if (action === 'detect' && s.phase !== 'live') return '请回到待扫描状态';
  if (action === 'detect' && s.mode==='real' && s.evidence !== 'camera') return '相机无信号，请重新连接。替代画面不能扫描';
  const power=motorPower(s,online);
  if (power.blocked) return power.label;
  if (!s.position?.known) return '请建立人工零点';
  if (focusFirst(s)&&s.armed&&s.arm_scope!=='workflow')return '请先解除手动武装，再点持续武装';
  if (!s.armed || s.arm_mode !== 'session') return '请启用持续武装';
  return '';
}

export function scanPresetButtons(s, action, {online=true}={}) {
  const reason = scanReadiness(s, action, online);
  const first=focusFirst(s);
  if (first&&action==='rescan'&&!fixedHeight(s))return '<p>重扫需回到原扫描起点，或选择新一轮。</p>';
  const label = action === 'rescan' ? '重扫' : '扫描';
  return [3, 5].map(size => button(label + ' ' + size + '×' + size + ' mm',
    action, first&&action==='detect'?{size_mm:size,focus_first:true}:{size_mm:size}, size === 3 ? 'primary' : '', Boolean(reason), reason)).join('');
}

export function scanFootprintHTML(s) {
  const previews = s?.scan_previews;
  if (!previews || typeof previews !== 'object') return '';
  const items = [3, 5].map(size => previews[String(size)]).filter(item => item && typeof item.disclosure === 'string');
  if (!items.length) return '';
  const warning = '请确认起点离行程边缘有足够余量';
  const suffix = '；' + warning;
  const shared = items.length > 1 && items.every(item => item.disclosure.endsWith(suffix));
  if(shared&&items.every(i=>i.x_dir_label&&i.y_dir_label&&Number.isFinite(i.size_mm)&&
      Number.isFinite(i.x_span_mm)&&Number.isFinite(i.y_span_mm)&&Number.isInteger(i.tile_count))){
    const rows=items.map(i=>'<tr><th scope="row">'+i.size_mm+'×'+i.size_mm+'</th><td>'+
      e(i.x_dir_label)+' '+fixed(i.x_span_mm)+'</td><td>'+e(i.y_dir_label)+' '+fixed(i.y_span_mm)+
      '</td><td>'+i.tile_count+'</td></tr>').join('');
    const errors=items.filter(i=>i.in_range===false&&i.range_error).map(i=>
      '<p class="scan-footprint-warn" role="alert">'+e(i.range_error)+'</p>').join('');
    return '<div class="scan-footprint" data-scan-footprint role="note"><strong>'+warning+'</strong>'+errors+
      '<table aria-label="计划范围和从起点的位移，单位毫米"><thead><tr><th>范围</th><th colspan="2">预计位移 (mm)</th><th>格数</th></tr></thead>'+
      '<tbody>'+rows+'</tbody></table><details data-remember="scan-travel"><summary>查看行程与脉冲</summary>'+
      items.map(i=>'<p>'+e(i.disclosure.slice(0,-suffix.length))+'</p>').join('')+'</details></div>';
  }
  return '<div class="scan-footprint" data-scan-footprint role="note">' +
    (shared ? '<strong>' + warning + '</strong>' : '') + items.map(item =>
    '<p>' + e(shared ? item.disclosure.slice(0, -suffix.length) : item.disclosure) +
    (item.in_range === false && item.range_error ? ' <span class="scan-footprint-warn">· ' + e(item.range_error) + '</span>' : '') +
    '</p>'
  ).join('') + '</div>';
}

export function scanProgressHTML(scan) {
  if (!scan || !Number.isInteger(scan.total) || scan.total <= 0) return '';
  const done = Math.min(scan.total, Math.max(0, Number.isInteger(scan.done) ? scan.done : 0));
  const text = '扫描进度 ' + done + '/' + scan.total + ' 格 · 有效 '
    + (scan.successful || 0) + ' · 缺失 ' + (scan.missing || 0);
  return '<div class="scan-progress"><progress aria-label="扫描格进度" max="'+e(scan.total)+'" value="'+e(done)
    +'"></progress><p role="status">'+e(text)+'</p></div>';
}

function panoramaSource(pano,recheckFrame=null){
  return recheckFrame?'<span class="workflow-image-source tag">MOCK · 原图叠加模拟复检判定</span>'
    :pano.evidence==='real_scan'?'<span class="workflow-image-source tag">REAL · 相机拼接原图</span>'
    :pano.evidence==='mock_scan'?'<span class="workflow-image-source tag">MOCK · 模拟拼接原图</span>':'';
}
export function panoramaScene(s,{decision=false,markMode=false,recheckFrame=null,outsideLabels=false}={}){
  const pano=s.panorama||{};
  const alt = recheckFrame?'扫描原图与模拟复检判定叠加':decision ? 'Mock 复检全图，同坐标合成判定'
    : pano.evidence==='real_scan' ? '实机相机拼接全图'
    : pano.evidence==='mock_scan' ? 'MOCK 模拟拼接全图'
    : 'Mock 拼接全图，非实物效果';
  return '<div class="panorama-plane '+(markMode&&!decision?'mark-enabled':'')+'" data-panorama-plane data-action="panorama.add" data-evidence="'+e(recheckFrame?'mock_recheck':pano.evidence)+'" data-physical-effect-verified="'+e(recheckFrame?false:pano.physical_effect_verified)+'">'+
    '<img class="panorama-image" src="'+e(recheckFrame|| (decision?(s.recheck_frame||pano.frame):pano.frame))+'" alt="'+alt+'" draggable="false">'+
    (outsideLabels?'':panoramaSource(pano,recheckFrame)+
      (decision&&!recheckFrame?'<mcv-safety></mcv-safety>':scanSafetyHTML(s)))+
    shapeOverlay(s,{decision,context:decision?'recheck':'review'})+legacyMarkersHTML(s,{decision})+
    (!decision&&markMode?'<span class="panorama-mark-hint">点全图空白处 · 补标记入桥账本</span>':'')+'</div>';
}

const FOCUS_STATUS_LABELS={
  positioning:'移到目标',focusing:'对焦中',focused:'已对焦',
  failed:'对焦失败',low_confidence:'焦点置信度不足',cancelled:'对焦已取消'
};

function knownXYZ(s){
  const p=s.position;
  return p?.known && Number.isInteger(p.x_steps) && Number.isInteger(p.y_steps) && Number.isInteger(p.z_steps);
}

function focusRecovery(s,online){
  if(!online)return '等待桥连接';
  if(s.stopped)return '请在工作台复位';
  if(s.confirmation)return '等待确认';
  if(s.busy)return '正在处理当前操作';
  return '';
}

function targetFocusHTML(s,target,online,formal=false){
  const requirements=s.focus_requirements||{};
  const position=s.position||{};
  const xyz=knownXYZ(s);
  const blocked=focusRecovery(s,online),power=motorPower(s,online);
  const current=s.target_focus;
  const focus=target && (current?.target_id===target.id ? current : target.focus);
  const focusing=focus?.status==='positioning'||focus?.status==='focusing';
  const focused=focus?.status==='focused' && Number.isFinite(focus.Z_focus);
  const readyToAdjust=focused&&current?.target_id===target.id&&xyz;
  const status=focusing&&s.confirmation?'等待确认':FOCUS_STATUS_LABELS[focus?.status];
  // Older bridges report only the physical switch. A new refusal always wins.
  const downReady=Object.hasOwn(requirements,'down_ready')?requirements.down_ready===true:requirements.lower_limit_fitted===true;
  const downReason=requirements.down_reason||'对焦需要有效的 Z 下行保护，请检查限位配置';
  const prereq=!requirements.scan_ready?'需要已拼接的扫描全图'
    : !downReady&&requirements.down_reason?downReason
    : !xyz?'请人工对位并归零，建立 XYZ 参考点'
    : !downReady?downReason
    : !requirements.camera_ready?'等待相机新帧，可重新连接相机'
    : !requirements.armed_session?'请启用持续武装'
    : !requirements.z_window_ready?'请粗调 Z，使起始位置留出完整对焦窗口'
    : '';
  const focusReason=blocked||(power.blocked&&power.label)||(!target?.included?'请选中已纳入的目标':prereq);
  const coarseBlocked=blocked||power.blocked||!xyz||!requirements.armed_session;
  const zUm=Number.isFinite(position.z_mm)?position.z_mm*1000:null;
  const measuredZ=zUm===null?'':fixed(zUm)+' µm · ';
  const hasWindow=Number.isFinite(requirements.min_z_um)&&Number.isFinite(requirements.max_z_um);
  const coarseButton=(label,direction,steps)=>{
    const awayFromWindow=hasWindow&&zUm!==null&&(direction==='DOWN'?zUm<requirements.min_z_um:zUm>requirements.max_z_um);
    const soft=s.z_soft_limit;
    const exceedsBudget=direction==='DOWN'&&!requirements.lower_limit_fitted&&
      (soft?.enabled!==true||soft.ready!==true||s.z_limits?.up!==false||
       !Number.isInteger(soft.remaining_steps)||!Number.isInteger(soft.max_down_steps)||
       steps>soft.remaining_steps||steps>soft.max_down_steps);
    return button(label,'jog',{direction,steps},'',coarseBlocked||awayFromWindow||exceedsBudget);
  };
  const setup=(s.mode==='real'&&!requirements.camera_ready
    ? button('重新连接相机','camera.restart',{},'',Boolean(blocked)) : '')+
    (!xyz?button('人工归零','zero',{},'',Boolean(blocked)): '')+
    (!requirements.armed_session?button('持续武装','arm',{mode:'session'},'',
      Boolean(blocked)||power.blocked||!xyz):'');
  const detail=focused?(readyToAdjust?'Z 焦点 ':'上次 Z 焦点 ')+fixed(focus.Z_focus)+' µm'
    : formal&&focus?.status==='low_confidence'?
      (focus.reason?.endsWith('flat_curve')?'不同高度清晰度太接近，请调光后再试':'没有可靠焦点，请调光或换个目标')
    : focus?.message||focus?.reason||'';
  return '<section class="card target-focus" aria-label="目标对焦">'+
    (formal?'':'<div class="workflow-heading"><span class="tag">'+(s.mode==='real'?'REAL':'MOCK')+'</span><h3>Z 自动对焦'+(target?' · '+e(target.id):'')+'</h3></div>')+
    (status?'<p data-focus-status="'+e(focus.status)+'" role="status"><strong>'+status+'</strong>'+
      (detail?' · '+e(detail):'')+'</p>':'')+
    (focusReason&&!(focusing&&s.confirmation)?'<p class="muted">'+e(focusReason)+'</p>':'')+
    '<div class="row">'+button('移到目标并对焦','target.focus',{id:target?.id},formal&&focused?'':'primary',Boolean(focusReason),focusReason)+
    (formal?'':button('微调当前目标','adjust.enter',{},'',Boolean(blocked)||!readyToAdjust||!target?.included,
      blocked||(!readyToAdjust?'请先完成当前目标对焦':'')))+'</div>'+
    (setup?'<div class="row focus-recovery" aria-label="连接与定位">'+setup+'</div>':'')+
    (xyz&&!requirements.z_window_ready&&(requirements.lower_limit_fitted||s.z_soft_limit?.enabled)?
      '<details class="focus-coarse" open><summary>Z 粗调 · '+measuredZ+e(position.z_steps)+' 脉冲</summary>'+
      (hasWindow?'<p class="muted">对焦起始 Z 范围 '+fixed(requirements.min_z_um)+'–'+fixed(requirements.max_z_um)+' µm</p>':'')+
      '<div class="row" aria-label="Z 粗调">'+coarseButton('Z−500','DOWN',500)+coarseButton('Z−100','DOWN',100)+
      coarseButton('Z+100','UP',100)+coarseButton('Z+500','UP',500)+'</div></details>':'')+
    '</section>';
}

function markRow(target,selected,panorama,disabled,index){
  const active=selected?.id===target.id,id=e(target.id),area=targetGeometryArea(target,panorama);
  const measure=area===null?'<span>'+source(target)+'</span>':
    '<span data-target-area="'+e(area)+'">'+area.toFixed(3)+' mm²</span>';
  const select=button('','target.select',{id:target.id},'mark-id',disabled)
    .replace('data-action=','aria-pressed="'+active+'" data-action=').replace('title=""','title="'+source(target)+'"')
    .replace('</button>','<strong>'+id+'</strong>'+measure+'</button>');
  const toggle=button(target.included?'已纳入':'已排除','target.review',{id:target.id,included:!target.included},'mark-state',disabled)
    .replace('data-action=','aria-label="'+id+' 纳入清单" aria-pressed="'+!!target.included+'" data-action=');
  const edit=target.source==='manual'?button('改形状','annotation.edit',{id:target.id},'mark-edit',disabled):'';
  return '<div class="focus-target-row mark-row" data-review-target="'+id+'" data-d6-entry-key="target-'+id+
    '" data-d6-row-index="'+Math.min(index,5)+'" aria-current="'+active+'"'+(edit?' data-manual-entry="'+id+'"':'')+'>'+select+toggle+edit+'</div>';
}

function focusTargetRow(target,selected,panorama,disabled,context='ledger'){
  const active=selected?.id===target.id;
  const state=target.included?'纳入':'排除';
  const name=button(target.id+' '+source(target),'target.select',{id:target.id},active?'selected':'',disabled)
    .replace('data-action=', 'aria-pressed="'+active+'" data-action=');
  const include=button(state,'target.review',{id:target.id,included:!target.included},'',disabled)
    .replace('data-action=','aria-label="'+e(target.id+' 纳入清单')+'" aria-pressed="'+!!target.included+'" data-action=');
  return '<div class="focus-target-row" data-review-target="'+e(target.id)+'">'+name+include+'</div>'+
    manualEntry(target,panorama,disabled,context);
}

const ARCHIVE_STATUS={pending:'待同步',synced:'已同步',failed:'同步失败'};

function runReportLink(path,label){
  if(typeof path!=='string'||!path.startsWith('/')||path.startsWith('//')||path.includes('\\'))return '';
  const local=new URL(path,'https://workbench.invalid');
  if(local.origin!=='https://workbench.invalid')return '';
  if(/^\/workflow-runs\/[a-f0-9]{24}\/report\.json$/.test(local.pathname))return button(label,'report.json');
  return '<a class="btn" href="'+e(local.pathname+local.search)+'" target="_blank" rel="noopener">'+label+'</a>';
}

export function workflowActionsHTML(s,{online=true}={}){
  const workflow=s.workflow||{},report=workflow.report||{},recheck=s.recheck?.per_target||[];
  const stage=workflow.stage||'ready';
  const active=!online||s.busy||Boolean(s.confirmation)||['simulating','reporting'].includes(stage);
  const processed=recheck.length>0;
  const canFinish=Boolean(s.workflow&&s.scan?.artifact_id)&&stage!=='done';
  const formal=Array.isArray(workflow.visits)&&!processed;
  const progress=formal?stage==='done'?'报告已保存':stage==='report_failed'?'请检查磁盘空间后重试':stage==='reporting'?'正在写入本机':'可保存当前记录':stage==='reporting'?'正在生成运行报告':s.confirmation?.kind==='clean'?'等待确认模拟喷洗和复检'
    : stage==='simulating'?(s.phase==='rechecking'?'正在模拟复检':s.phase==='cleaning'?'正在模拟喷洗':'正在准备模拟喷洗与复检')
    : processed?'模拟喷洗与复检已完成'
    : stage==='done'?'本轮未执行模拟喷洗与复检'
    : online?(workflow.ready?'已完成对焦与微调，可开始模拟':workflow.blocked_reason||'选中目标并完成对焦与微调后可模拟处理'):'等待桥连接';
  const archiveStatus=ARCHIVE_STATUS[report.status]||'';
  const archiveDetails=report.status==='pending'?(report.error||'游戏本共享可达后自动补送')
    : report.status==='failed'?(report.error||'请查看运行日志'):'';
  const links=runReportLink(report.links?.html,'打开 HTML')+runReportLink(report.links?.json,'打开 JSON');
  const archive=archiveStatus?'<div class="workflow-archive" data-archive-status="'+e(report.status)+'" role="'+
    (report.status==='failed'?'alert':'status')+'"><h3>游戏本数据集</h3><strong>'+archiveStatus+'</strong>'+
    (archiveDetails?'<p>'+e(archiveDetails)+'</p>':'')+'</div>':'';
  const id=report.run_id?'<p>运行编号 '+e(report.run_id)+'</p>':'';
  return '<section class="card workflow-actions" aria-label="模拟处理与报告" data-post-focus-actions>'+
    (formal?'':'<div class="workflow-heading"><span class="tag">MOCK</span><h3>模拟喷洗与模拟复检</h3></div>')+
    (formal&&stage==='done'&&links?'':'<p role="status" data-simulation-status>'+e(progress)+'</p>')+
    (processed?'<ul class="workflow-verdicts" aria-label="模拟复检结果">'+recheck.map(row=>
      '<li>'+e(row.id)+' <strong>'+ (row.passed===true?'模拟达标':row.passed===false?'模拟未达标':'模拟判定未记录')+'</strong></li>').join('')+'</ul>':'')+
    (!formal&&!processed&&s.mode==='mock'&&!['done','report_failed','reporting'].includes(stage)&&!s.stopped
      ? '<div class="row">'+button('模拟喷洗＋复检','workflow.simulate',{},'primary',active||!workflow.ready,workflow.blocked_reason)+'</div>':'')+
    '<div class="workflow-report">'+(formal?'':'<h3>运行报告</h3>')+
    (stage==='report_failed'?'<p role="alert">报告生成失败'+(workflow.error?' · '+e(workflow.error):'')+'</p>':'')+
    (formal?'':id)+
    (links?'<p class="report-local-success">已保存到本机</p><div class="row" aria-label="本机报告文件">'+links+'</div>':'')+
    (canFinish?'<div class="row">'+button(stage==='report_failed'?'重试生成报告':'人工结束并生成报告','workflow.finish',{},'',active)+'</div>':'')+
    (formal&&(id||archive)?
      (report.status==='failed'?archive:'')+'<details data-remember="archive"><summary>归档与同步</summary>'+
        id+(report.status==='failed'?'':archive)+'</details>':archive)+
    '</div></section>';
}

export function reviewHTML(s,{markMode=false,reviewMode=null,online=true,workspace=false,deviceControls='',workspaceFrame=null}={}){
  if(!s.panorama)return '<section class="page panorama-review-view"><div class="page-head"><h1>全图审核</h1></div><div class="empty">'+(s.mode==='real'?'<h2>实机尚未扫描</h2>':'<span class="tag">MOCK</span><h2>还没有扫描全图</h2>')+'<p class="muted">在工作页打开相机后扫描。</p>'+button('前往工作页','nav',{id:'work'},'primary')+'</div></section>';
  if(!workspace&&(reviewMode==='recheck'||!reviewMode&&s.phase==='recheck_decision'))return recheckHTML(s);
  const pano=s.panorama,range=pano.range_mm||{},targets=s.targets||[],selected=targets.find(t=>t.id===s.selected);
  const disabled=s.busy||s.stopped||s.phase!=='review'||(workspace&&!online),readonly=s.phase!=='review';
  const real=s.mode==='real';
  const focusFlow=!readonly&&(real||pano.evidence==='mock_scan');
  const hasRecheckFrame=workspace&&Boolean(pano.recheck_frame);
  const recheckFrame=hasRecheckFrame&&(workspaceFrame==='recheck'||workspaceFrame===null)?pano.recheck_frame:null;
  const scanTiming=pano.evidence==='synthetic_ui_scenario'?'<p>脚本时长 '+reading(pano.duration_seconds)+' 秒 · 非实际耗时</p>'
    : pano.evidence==='real_scan'?'<p class="tag">REAL · 相机拼接</p>'
    : pano.evidence==='mock_scan'?'<p class="tag">MOCK · 模拟拼接</p>'
    : '<p>脚本时长 '+reading(pano.duration_seconds)+' 秒 · 非实际耗时</p>';
  const markButton=button(focusFlow?'添加人工形状':('点图补标：'+(markMode?'开':'关')),
    'panorama.mark-toggle',{},markMode?'selected':'ghost',disabled);
  const rescanReason=focusFlow?scanReadiness(s,'rescan',online):'';
  const rescan=focusFlow ? scanPresetButtons(s,'rescan',{online})
    : button('重新扫描','rescan',{},'ghost',disabled);
  const scanHint=rescanReason ? '<p class="muted" role="status">'+e(rescanReason)+'</p>' : '';
  const next=focusFlow?'':button('开始清洗 · '+reading(s.included_count)+' 个目标 →','clean',{},'primary',disabled||!s.included_count);
  const viewButtons=hasRecheckFrame?'<div class="row workflow-image-buttons" aria-label="查看全图">'+
    button('扫描原图','workflow.image',{kind:'scan'},recheckFrame?'':'selected')+
    button('MOCK · 复检判定','workflow.image',{kind:'recheck'},recheckFrame?'selected':'')+'</div>':'';
  const restart=button('新一轮','reset',{},'',!online||s.busy||Boolean(s.confirmation));
  return '<section class="loop-view panorama-review-view'+(workspace?' real-review-workspace':'')+'"><div class="loop-modebar">'+(workspace?'':button('← 工作页','nav',{id:'work'},'text-button review-back'))+'<strong>'+ (workspace?'运行工作台':'全图 · 目标审核')+'</strong>'+viewButtons+'<span class="mode-description">'+(readonly?'只读清单 · 纳入名单已冻结':'点目标看详情，点空白处补标')+'</span></div><div class="loop-main panorama-main"><aside class="panorama-rail">'+
    (focusFlow?targetFocusHTML(s,selected,online):'')+deviceControls+
    (workspace?workflowActionsHTML(s,{online}):'')+
    '<section class="card review-target-list"><h3>目标清单 · '+(readonly?'只读查看':'点选纳入 / 排除')+'</h3>'+(!targets.length&&(real||pano.evidence==='mock_scan')?'<p class="muted">'+(readonly?'本轮未记录目标。':'暂无识别结果，请在全图上添加人工形状。')+'</p>':'')+targets.map(t=>focusFlow?focusTargetRow(t,selected,pano,disabled):workspace?'<div class="review-target"><span>'+e(t.id)+' '+source(t)+'</span><span class="target-status">'+(t.included?'已纳入':'已排除')+'</span></div>':readonly?'<div class="d8-review-readonly" data-target-id="'+e(t.id)+'"><button class="review-target '+(t.included?'included':'excluded')+'" data-action="target.select" data-args="'+e(JSON.stringify({id:t.id}))+'"><span>'+e(t.id)+' '+source(t)+'</span><span class="target-status">'+(t.included?'已纳入':'已排除')+'</span></button>'+button('详情 / 处理这个 →','treatment.open',{id:t.id,source:'review',mode:'review'},'d8-target-entry')+'</div>':'<button class="review-target '+(t.included?'included':'excluded')+'" data-target-id="'+e(t.id)+'" data-action="target.review" data-args="'+e(JSON.stringify({id:t.id,included:!t.included}))+'" aria-pressed="'+!!t.included+'" '+(disabled?'disabled':'')+'><span class="review-checkbox" aria-hidden="true">'+(t.included?'✓':'')+'</span><span>'+e(t.id)+' '+source(t)+'</span><span class="target-status">'+(t.included?'已纳入':'已排除')+'</span></button>'+manualEntry(t,pano,disabled,'ledger')).join('')+'</section>'+
    '<section class="card review-target-detail"><h3>选中目标</h3>'+(selected?'<strong>'+e(selected.id)+'</strong><p>全图坐标 X '+fixed(selected.gx)+' mm · Y '+fixed(selected.gy)+' mm</p><p class="muted">来源：'+source(selected)+' · 状态：'+(selected.included?'已纳入':'已排除')+'</p>'+(readonly?'':manualEntry(selected,pano,disabled,'detail')):'<p class="muted">点全图目标环查看坐标与来源</p>')+'</section>'+
    '<section class="card scan-information"><h3>本轮扫描</h3><p>范围 '+reading(range.width)+' × '+reading(range.height)+' mm · 拼图 '+reading(pano.frame_count)+' 帧</p>'+scanTiming+'<p class="muted">'+e(pano.coordinate_system)+'</p>'+scanHint+(focusFlow?scanFootprintHTML(s):'')+'</section>'+'</aside>'+panoramaScene(s,{decision:Boolean(recheckFrame),recheckFrame,markMode:markMode&&!disabled})+'</div><div class="loop-actionbar review-actionbar">'+
    (readonly?(workspace?(['done','stopped'].includes(s.phase)?restart:''):button('查看报告 →','nav',{id:'report'},'primary')):rescan+markButton+'<span class="grow"></span><span class="review-count"'+rollAttrs('review-included',s.included_count,{prefix:'已纳入 ',suffix:' / '+reading(s.target_count)+' 个目标'})+'>已纳入 '+reading(s.included_count)+' / '+reading(s.target_count)+' 个目标</span>'+next)+'</div></section>';
}

export function recheckHTML(s){
  const r=s.recheck||{},targets=s.targets||[],below=r.below_ids||[],disabled=s.busy||s.stopped;
  if(!r.per_target?.length)return '<section class="page recheck-view">'+button('← 工作页','nav',{id:'work'},'text-button review-back')+'<div class="empty"><h2>尚无复检数据</h2><p class="muted">完成一轮清洗与复检后可查看。</p></div></section>';
  return '<section class="loop-view recheck-view"><div class="loop-modebar">'+button('← 工作页','nav',{id:'work'},'text-button review-back')+'<strong>复检 · 第 '+reading(r.round)+' 轮</strong><span class="mode-description">Mock · 按原坐标复检</span></div><div class="loop-main recheck-main">'+panoramaScene(s,{decision:true})+'<aside class="panorama-rail recheck-rail">'+
    '<section class="card recheck-rate-card"><h3>本轮平均清洗率</h3><div class="recheck-rate-row"><strong class="recheck-rate" data-rate="'+reading(r.mean_rate_display)+'" data-mean-rate="'+reading(r.mean_rate)+'"'+rollAttrs('recheck-'+r.round+'-mean',r.mean_rate_display,{suffix:'%',duration:700})+'>'+reading(r.mean_rate_display)+'%</strong><div><p>第 '+reading(r.round)+' 轮 · 纳入 '+reading((r.included_ids||[]).length)+' 个目标</p><p class="muted">达标线 '+reading(r.pass_rate)+'%</p></div></div><p class="muted recheck-definition">按各目标面积去除率计算</p></section>'+
    '<section class="card recheck-verdicts"><h3>逐个判定 · 按目标 ID 对照</h3>'+(r.included_ids||[]).map((id,index)=>{
      const target=targets.find(t=>t.id===id)||{},result=latestTarget(target,s)||(r.per_target||[]).find(v=>v.id===id),passed=result?.passed===true;
      return '<div class="recheck-verdict" data-target-id="'+e(id)+'" data-verdict="'+(passed?'cleared':'residual')+'" data-rate="'+reading(result?.rate_display)+'" data-raw-rate="'+reading(result?.rate)+'" data-passed="'+passed+'" data-d6-entry-key="recheck-'+e(r.round)+'-'+e(id)+'" data-d6-row-index="'+index+'"><span>'+e(id)+(target.source==='manual'?' 人工补标':'')+'</span><strong class="'+(passed?'cleared':'residual')+'"'+rollAttrs('recheck-'+r.round+'-'+id,result?.rate_display,{suffix:'% · '+(passed?'达标':'未达标'),duration:700})+'>'+reading(result?.rate_display)+'% · '+(passed?'达标':'未达标')+'</strong>'+button('详情 / 处理 →','treatment.open',{id,source:'review',mode:'recheck'},'d8-target-entry',disabled)+'</div>';
    }).join('')+'</section><section class="card recheck-decision"><h3>人工决定</h3><div class="recheck-actions">'+button(below.length?'再洗一轮 · 仅未达标 '+reading(below.length)+' 个':'全部达标 · 无需再洗','recheck.rewash',{},'primary',disabled||!below.length)+button('结束本轮 · 生成报告','recheck.finish',{},'',disabled)+'</div>'+button('多个目标同向偏移？→ 进人工微调','adjust.enter',{},'text-button',disabled)+'<p class="muted recheck-evidence">Mock 脚本面积 · 非实测去除率</p></section></aside></div></section>';
}

export function reportRoundsHTML(report){
  if(!report?.rounds?.length)return '';
  return '<section class="card stack report-rounds" data-rounds-count="'+reading(report.rounds_count)+'"><h2 class="d6-report-enter">轮次记录 <small>· '+reading(report.rounds_count)+' 轮</small></h2><p class="muted d6-report-enter">清洗率 = 1 − 残留面积 ÷ 清洗前面积。<br>均值使用未取整原值。</p>'+
    '<table class="d6-report-enter"><thead><tr><th scope="col">轮次</th><th scope="col">平均清洗率</th><th scope="col">逐目标清洗率</th><th scope="col">未达标目标</th></tr></thead><tbody>'+report.rounds.map(r=>'<tr data-round="'+reading(r.round)+'"><th scope="row">第 '+reading(r.round)+' 轮<br><small>纳入 '+reading((r.included_ids||[]).length)+' 个</small></th><td class="round-mean-rate" data-mean-rate="'+reading(r.mean_rate)+'">'+reading(r.mean_rate_display)+'%</td><td><ul class="round-target-rates">'+(r.per_target||[]).map(t=>'<li data-round-target-id="'+e(t.id)+'" data-rate="'+reading(t.rate_display)+'" data-raw-rate="'+reading(t.rate)+'" data-passed="'+!!t.passed+'"><span>'+e(t.id)+'</span> <strong>'+reading(t.rate_display)+'%</strong> <span class="'+(t.passed?'cleared':'residual')+'">'+(t.passed?'达标':'未达标')+'</span></li>').join('')+'</ul></td><td>'+((r.below_ids||[]).map(e).join('、')||'全部达标')+'</td></tr>').join('')+'</tbody></table>'+
    (report.excluded_ids?.length?'<p class="report-exclusions">排除且未清洗：'+report.excluded_ids.map(e).join('、')+'。</p>':'')+'</section>';
}
