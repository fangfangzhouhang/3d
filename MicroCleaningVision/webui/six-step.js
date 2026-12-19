import {button as btn, escape as e,motorPower} from './components.js';
import {guideButton} from './work-guidance.js';
import {Z_STEPS_PER_MM} from './xy-scale.js';

const legacyLabels=['扫描全图','人工标点','Z 对焦','人工微调','模拟复检','保存报告'];
const focusLabels=['自动对焦','扫描全图','人工标点','人工微调','模拟复检','保存报告'];

// The bridge declares the order on each run. Saved sessions and older
// bridges keep their original page numbers and target-based focus actions.
export function focusFirst(s){
  return s.workflow ? s.workflow.order==='focus_first' : Object.hasOwn(s,'scan_focus');
}

export function fixedHeight(s){
  const f=s.scan_focus,p=s.position;
  return ['focused','skipped'].includes(f?.status)&&p?.known&&
    p.reference_epoch===f.reference_epoch&&p.z_steps===f.z_steps&&
    p.x_steps===f.xy_target_steps?.[0]&&p.y_steps===f.xy_target_steps?.[1];
}

const hints=[
 ['放平样品，核对零点和行程后再扫描。','打开相机，归零并武装后选择范围。确认一次后按蛇形路径取图，每段仍检查运动条件。','M12 16H80V37H12V58H80 M71 50L80 58L71 66'],
 ['圈出未固化区域，再点选要处理的目标。','只在原图标点，避开已固化结构。对齐图只作复查。','M16 18H63V54H16Z M43 32L75 44L62 49L70 61L64 65L56 52L47 62Z'],
 ['选中目标，留足 Z 轴行程再对焦。','对焦只确认一次。横轴是高度，纵轴是清晰度。出现双峰或曲线过平，请调光再试。','M10 54H82 M11 51Q25 50 34 28T53 30T81 51 M43 8V62'],
 ['对照十字检查位置，无需修正可直接退出。','修正前核对方向与步数。每个目标单独对焦和微调。','M46 7V65 M15 36H77 M28 18H64V54H28Z M62 13L73 13L73 24 M73 13L57 29'],
 ['核对高度后回位，也可直接保存。','回到微调终点后采两帧。缺少相同位置的金标准件时，只记为需复核。','M10 20H28L37 30H56 M48 22L56 30L48 38 M67 14A16 16 0 1 0 67 46A16 16 0 1 0 67 14 M11 57H80'],
 ['如何查看报告','点「打开 HTML」看图文报告，点「打开 JSON」查原始记录。共享盘暂不可达时，本机仍保留副本。','M20 8H58L72 22V63H20Z M56 9V24H70 M31 41L40 50L59 32']
];
export function stepOf(s){
  const w=s.workflow;
  if(s.adjustment?.active)return 4;
  if(['done','report_failed','reporting'].includes(w?.stage))return 6;
  if(w?.stage==='simulating')return 5;
  // Cancelling a scan can leave a partial image for inspection in live mode.
  if(['idle','live','scanning'].includes(s.phase)){
    return focusFirst(s)&&(fixedHeight(s)||s.phase==='scanning')?2:1;
  }
  return w?.page||(s.panorama?2:1);
}
export function steps(s){
  const page=stepOf(s),labels=focusFirst(s)?focusLabels:legacyLabels;
  return '<details class="kiosk-menu step-menu"><summary aria-label="查看全部步骤，当前第 '+page+' 步，'+labels[page-1]+'">'+
    '<span class="step-count">'+page+' / 6</span><strong>'+labels[page-1]+'</strong>'+
    '<progress value="'+page+'" max="6" aria-label="步骤进度"></progress></summary>'+
    '<ol class="workflow-steps menu-panel" aria-label="运行流程">'+labels.map((label,i)=>
    '<li '+(page===i+1?'aria-current="step"':'')+'>'+(i+1)+' '+label+'</li>').join('')+'</ol></details>';
}
const picture=d=>'<svg viewBox="0 0 92 72" fill="none" stroke="currentColor" stroke-width="3" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="'+d+'"/></svg>';
export function guideHidden(s,topic){
  return Boolean(s?.hidden_guides?.includes(String(topic)));
}
export function guide(n,s,visible=!guideHidden(s,n)){
  // Keep preferences bound to a task even when the displayed number changes.
  const [original,detail,d]=hints[n-1];
  const first=focusFirst(s);
  const action=first&&n===3?'先手动粗调到能看清轮廓。':n===5?'回位说明':original;
  const why=first&&n===3?'点动 X、Y 找到样品，小步调整 Z。回到起点页再确认自动对焦。竖虚线标历史峰值，亮点标最近采样。跳过只记录当前高度。':
    first&&n===4?'按标点移到目标，核对十字后逐个微调。':n===5?original+detail:detail;
  const toggle=btn(visible?'收起':'操作指引','guide.toggle',{topic:n,visible:!visible},'guide-toggle');
  return '<section class="six-guide" data-guide="'+n+'">'+(visible?
    '<details><summary>'+action+'</summary><div class="guide-explanation">'+picture(d)+'<p>'+why+'</p></div>'+
    (n===1?'<p>XY 标定请长按左上角 MCV 4 秒。</p>':'')+
    '<div class="row">'+toggle+(guideHidden(s,n)?'':btn('本步不再提示','guide.hide',{topic:n},'guide-hide'))+'</div></details>':toggle)+'</section>';
}

// The server plans a new set of movements after each peak. A sample is not
// a segment, and the highest sample is not an accepted final focus plane.
const stageNames={positioning:'定位',coarse:'粗扫',fine:'精扫',return:'回到最佳焦点'};
const activities={origin:'起点采样',search:'寻找峰值',reverse:'折返搜索',refine:'精扫找峰',verify:'回焦复核'};
const heightText=z=>Number.isFinite(z)?Number(z.toFixed(3))+' µm':'—';
function focusReadings(f,peak){
  const done=f.status==='focused',live=['positioning','focusing'].includes(f.status);
  const recovery=f.recovery_target==='origin'?'起点':f.recovery_target==='candidate'?'候选点':'';
  const activity=f.activity==='recover'?(recovery?'返回'+recovery:'回位'):activities[f.activity];
  const stage=activity||stageNames[f.stage]||(/^refine_\d+$/.test(f.stage)?'精扫 '+f.stage.split('_')[1]:'对焦准备');
  const counted=Number.isInteger(f.total_segments)&&f.total_segments>0&&Number.isInteger(f.segment);
  const progress=counted?'第 '+f.segment+' / '+f.total_segments+' 段':'规划中';
  const returning=f.stage==='return'&&!f.activity;
  const best=done?f.Z_focus:returning?f.best_z_um:peak;
  const reason=f.status==='low_confidence'?'低置信 · 未确认焦点':'未确认焦点';
  const row=(label,value)=>'<div><span>'+label+'</span><strong>'+value+'</strong></div>';
  return '<div class="focus-readings">'+
    (done?'':'<div class="focus-stage" role="status"><strong>'+(live?stage:reason)+'</strong><span>'+(live?progress:'')+'</span></div>')+
    row('当前高度',heightText(f.current_z_um))+
    row(done?'最佳焦点':returning?'回焦目标':'峰值采样',heightText(best))+
    (recovery&&!done?row(recovery+' · '+(live?'回位目标':f.recovery_verified===true?'已复核':'未核实'),heightText(f.recovery_z_um)):'')+
    '</div>';
}

export function focusPlot(f){
  const rows=(f.samples||[]).filter(r=>Number.isFinite(r.z_um)&&Number.isFinite(r.score));
  const highest=rows.reduce((best,r)=>!best||r.score>best.score?r:best,null);
  const peak=Number.isFinite(f.peak_z_um)?f.peak_z_um:highest?.z_um??f.best_z_um;
  const readings=focusReadings(f,peak);
  if(!rows.length)return readings+'<p class="muted">'+(f.status==='focusing'?'正在等待清晰度采样':'没有有效采样')+'</p>';
  const x0=Math.min(...rows.map(r=>r.z_um)), x1=Math.max(...rows.map(r=>r.z_um));
  const high=highest.score,low=Math.min(...rows.map(r=>r.score)),span=high-low;
  // Visual scale only. Keep a zero baseline for flat traces, sparse input
  // or tiny fluctuations. The bridge alone decides whether a peak is usable.
  const zoom=rows.length>=3&&high>0&&low>high*.55&&span>=high*.025;
  const margin=zoom?Math.max(span*.1,(high*.14-span)/2):0;
  const top=zoom?high+margin:Math.max(high,0),bottom=zoom?low-margin:Math.min(0,low);
  const x=z=>x0===x1?150:6+288*(z-x0)/(x1-x0);
  const y=v=>91-82*(v-bottom)/(top-bottom||1);
  // Preserve actual Z coordinates, including repeated measurements. Never
  // join a reversal, a new phase or two scores measured at the same height.
  const runs=[];
  for(const r of rows){
    const run=runs.at(-1),last=run?.at(-1);
    const dir=last?Math.sign(r.z_um-last.z_um):0;
    if(!last||last.phase!==r.phase||!dir||run.length>1&&dir!==Math.sign(last.z_um-run.at(-2).z_um))runs.push([r]);
    else run.push(r);
  }
  const curves=runs.map(series=>{
    const coarse=series[0].phase==='coarse';
    return '<g stroke="'+(coarse?'var(--muted)':'var(--paper)')+'">'+
      (series.length>1?'<polyline fill="none" stroke-width="2" '+(coarse?'stroke-dasharray="5 4" ':'')+
      'points="'+series.map(r=>x(r.z_um)+','+y(r.score)).join(' ')+'"/>':'')+
      series.map(r=>'<circle cx="'+x(r.z_um)+'" cy="'+y(r.score)+'" r="2" fill="var(--card)"/>').join('')+'</g>';
  }).join('');
  const mark=Number.isFinite(peak)&&peak>=x0&&peak<=x1?
    '<path data-focus-peak d="M'+x(peak)+' 2V96" stroke="var(--paper)" stroke-dasharray="3 3"/>':'';
  const latest=rows.at(-1);
  const score=v=>Number(v.toPrecision(4)).toString();
  const point='<rect data-focus-latest x="'+(x(latest.z_um)-4)+'" y="'+(y(latest.score)-4)+
    '" width="8" height="8" rx="4" fill="var(--paper)" stroke="var(--bg)"/>';
  return readings+'<figure class="focus-plot"><figcaption><span>最近清晰度 '+score(latest.score)+
    '</span><span>峰值 '+score(highest.score)+'</span></figcaption>'+
    (zoom?'<div class="focus-scale">纵轴范围 '+score(bottom)+' – '+score(top)+'</div>':'')+
    '<svg role="img" aria-label="Z 高度与清晰度曲线，亮点为最近采样，竖虚线为历史峰值" viewBox="0 0 300 100" preserveAspectRatio="none">'+
    '<path d="M4 9H296M4 50H296M4 91H296" stroke="var(--line)"/>'+curves+mark+point+'</svg>'+
    '<div><span>'+heightText(x0)+'</span><span>'+rows.length+' 个采样</span><span>'+(x0===x1?'':heightText(x1))+'</span></div></figure>';
}

function curve(t){
  if(['positioning','focusing'].includes(t?.focus?.status)&&t.focus.stage){
    return '<section class="six-chart focus-run" aria-label="自动对焦进度">'+focusPlot(t.focus)+'</section>';
  }
  const f=t?.focus||{},rows=f.samples||[];
  const status=f.status==='low_confidence'?'低置信 · 调光或换个目标再试':f.status==='focused'?'已对焦 · '+e(f.Z_focus)+' µm':f.message||'等待采集';
  const title='<h2>'+e(t?.id)+'　'+e(status)+'</h2>';
  if(!rows.length)return '<div class="six-chart">'+title+picture(hints[2][2])+'<p>采集后显示 Z 高度和清晰度</p></div>';
  const x0=Math.min(...rows.map(r=>r.z_um)), x1=Math.max(...rows.map(r=>r.z_um));
  const top=Math.max(...rows.map(r=>r.score))||1;
  const x=z=>54+640*(z-x0)/(x1-x0||1), y=v=>282-226*v/top;
  const lines=[...new Set(rows.map(r=>r.phase))].map((phase,i)=>{
    const series=rows.filter(r=>r.phase===phase);
    return '<g stroke="'+(i?'var(--accent)':'var(--muted)')+'"><polyline fill="none" stroke-width="'+(i?3:2)+'" stroke-dasharray="'+(i?'none':'6 4')+'" points="'+series.map(r=>x(r.z_um)+','+y(r.score)).join(' ')+'"/>'+
      series.map(r=>'<circle cx="'+x(r.z_um)+'" cy="'+y(r.score)+'" r="3" fill="var(--card)"/>').join('')+'</g>';
  }).join('');
  const marker=Number.isFinite(f.Z_focus)?'<path d="M'+x(f.Z_focus)+' 41V282" stroke="var(--ok)" stroke-dasharray="5 5"/><text x="'+x(f.Z_focus)+'" y="30" text-anchor="middle">'+f.Z_focus+' µm</text>':'';
  return '<section class="six-chart">'+title+'<svg role="img" aria-label="Z 高度与清晰度曲线" viewBox="0 0 750 330">'+
    '<path d="M54 56H694M54 169H694M54 282H694" stroke="var(--line)"/><text x="4" y="60">峰值</text><text x="24" y="286">0</text>'+
    lines+marker+'<text x="54" y="311">'+x0+'</text><text x="694" y="311" text-anchor="end">'+x1+'</text><text x="374" y="311" text-anchor="middle">Z 高度 / µm</text></svg>'+
    '<p>虚线 · 粗扫　<span class="six-warn">实线 · 精修与复核</span>　相对置信度 '+(Number.isFinite(f.confidence)?f.confidence.toFixed(3):'—')+'　'+rows.length+' 帧</p></section>';
}

const names={pass:'达标',review:'需复核',respray_then_recheck:'建议补喷',skip:'跳过',force:'强制继续',respray:'登记补喷'};
const reasons={missing_gold:'无金标准',unconfirmed_comparability:'图像可比性待确认',empty_post:'后图无暗残余',empty_baseline:'前图无暗残余',
  clipped_cluster:'目标触边',uncertain_clearance:'局部亮度变化',background_changed:'背景变化',gold_structure_mismatch:'保护结构异常',
  invalid_gold:'金标准不可用',baseline_structure_mismatch:'前图结构不匹配',residual_displaced:'区域偏移',
  interrupted:'上次中断',capture_failed:'采像或入账失败',motion_interrupted:'走位中断',ledger_unavailable:'账本无法复算'};
const alignmentReasons={
  incomplete_scan:'扫描不完整',no_neighbours:'没有相邻图块',rejected_edges:'部分接缝未通过',
  insufficient_overlap:'重叠不足',low_texture:'细节太少',low_correlation:'重叠区差异过大',
  ambiguous_peak:'匹配不唯一',search_boundary:'偏移过大',periodic_texture:'纹理重复',
  periodic_overlap:'重叠区重复',inconsistent_local_support:'各区域偏移不一致',missing_tile:'缺少图块',
  correlation_error:'匹配计算失败',lost_overlap:'未找到重叠',inconsistent_edges:'接缝互相矛盾',
  reversed_axis:'坐标方向冲突',excessive_output_size:'画面过大',excessive_brightness_correction:'亮度变化过大'
};
function current(v,t){
  const record=t.manual_adjustments?.at(-1);
  return t.included&&v.attempt_id===t.focus?.attempt_id&&record?.focus_attempt===v.attempt_id&&
    ['x_steps','y_steps','z_steps','reference_epoch'].every(k=>v.destination?.[k]===record?.position?.[k]);
}
const abortedVisit='位置或授权变化，已中止本团走位';
function supersededVisit(s,v,t){
  if(!t||!v||s.stopped||s.busy||v.arrived||v.error!==abortedVisit||!v.attempt_id||!v.visit_id||!v.destination?.reference_epoch||
      !v.result?.reasons?.includes('motion_interrupted')||!current(v,t))return false;
  const latest=s.workflow.visits.findLast(item=>item.id===t.id);
  return latest&&latest!==v&&v.id===t.id&&latest.visit_id&&latest.arrived&&!latest.error&&current(latest,t)&&
    latest.visit_id!==v.visit_id&&Date.parse(latest.arrival)>=Date.parse(v.started);
}
function history(s,panorama,inspect=''){
  const w=s.workflow, visits=w.visits||[],decisions=w.decisions||[];
  const active=(s.targets||[]).filter(t=>t.included);
  function warning(issue){
    // The archive emits this summary once for each attempt without a
    // capture hash. Keep it current unless ALL such attempts are identified
    // pre-motion aborts and a newer matching, verified receipt exists.
    const target=active.find(t=>issue===t.id+' 复检未完成');
    if(w.stage==='done'&&target){
      const same=visits.filter(v=>v.id===target.id),last=same.at(-1);
      const missing=same.filter(v=>!v.sha256);
      if(last?.sha256&&!last.record_error&&!last.unverified_result_sha256&&missing.length&&
         missing.every(v=>supersededVisit(s,v,target))){
        return '<p class="muted" data-previous-warning>此前尝试 · '+e(issue)+'</p>';
      }
    }
    return '<p role="alert">'+e(issue)+'</p>';
  }
  const arrived=active.filter(t=>visits.some(v=>v.id===t.id&&v.arrived&&current(v,t))).length;
  const excluded=(s.targets||[]).length-active.length;
  const automatic=decisions.filter(d=>d.early_finish).length;
  const metrics='<div class="six-summary">'+(inspect?'<div class="wg-event-head"><h2>逐团记录</h2>'+inspect+'</div>':'<h2>逐团记录</h2>')+
    '<p>回位回执　<b>'+arrived+' / '+active.length+'</b></p>'+
    (active.length?'<progress aria-label="回位进度" value="'+arrived+'" max="'+active.length+'"></progress>':'')+
    '<p class="muted">'+excluded+' 团已排除　·　'+(decisions.length-automatic)+' 次人工决定'+
    (automatic?'　·　结束时自动跳过 '+automatic+' 团':'')+'</p>'+
    '<p class="muted">未核验实际位置。</p><p class="six-warn">未接泵，无真实喷射。</p></div>';
  return '<section class="six-history" tabindex="0" aria-label="逐团复检与决定记录"><div class="six-overview">'+metrics+
    (panorama?'<figure inert>'+panorama+'<figcaption>扫描原图 · 仅供核对目标</figcaption></figure>':'')+'</div>'+
    (w.warnings||[]).map(warning).join('')+
    (s.targets||[]).map(t=>{
      const items=visits.filter(v=>v.id===t.id),actions=decisions.filter(d=>d.id===t.id);
      return '<article class="card" data-included="'+!!t.included+'"><h3>'+e(t.id)+'　'+(t.included?items.length+' 次记录':'已排除')+'</h3>'+
      (!items.length&&t.included?'<p>未走位 · 去除率未知 · 金标准未核验</p>':'')+items.map((v,index)=>{
        const r=v.result,rate=r.removal_rate,prior=supersededVisit(s,v,t);
        return '<div class="six-event"><strong class="'+(prior?'muted':r.decision==='pass'?'six-good':'six-warn')+'">'+
        (prior?'此前尝试 · ':current(v,t)?'':'历史 · ')+(v.round?'第 '+e(v.round)+' 轮 · ':'')+e(names[r.decision])+'</strong><span>'+(v.arrived?'已收回执':'走位未完成')+
        '　去除率 '+(Number.isFinite(rate)?(100*rate).toFixed(2)+'%':'未知')+'　金标准 '+(r.gold_passed==null?'未核验':r.gold_passed?'通过':'不通过')+'</span></div>'+
        (prior?'<p class="muted" data-previous-visit>'+e(v.error)+'。之后已收到回位回执。</p>':v.error?'<p role="alert">'+e(v.error)+'</p>':r.reasons.length?
          '<details data-remember="reasons-'+e(t.id)+'-'+index+'"><summary>查看判定原因</summary><p>'+
          e(r.reasons.map(k=>reasons[k]||k).join(' · '))+'</p></details>':'');
      }).join('')+actions.map(d=>'<p class="six-decision">'+(d.early_finish?'结束时自动记为':'人工决定 · ')+e(names[d.choice])+
        '　<small>'+e(new Date(d.at).toLocaleString('zh-CN'))+'</small></p>').join('')+'</article>';
    }).join('')+'</section>';
}

export function workspace(s,{online,deviceControls,views}){
  const w=s.workflow, n=stepOf(s), rows=s.targets||[],t=rows.find(v=>v.id===s.selected), req=s.focus_requirements||{};
  const busy=s.busy||!online||!!s.confirmation,lock=busy||s.stopped;
  const step=(label,num,primary=false,blocked=false)=>btn(label,'workflow.step',{step:num},primary?'primary':'',lock||blocked);
  const first=focusFirst(s),mark=first?3:2,comparePage=first?2:1;
  const atFocus=(r,p)=>(first?r.focus?.source==='scan_origin'&&['focused','skipped'].includes(r.focus.status):r.Z_focus!=null)&&
    p?.known&&p.reference_epoch===w.reference_epoch&&
    p.x_steps===r.focus?.xy_target_steps?.[0]&&p.y_steps===r.focus?.xy_target_steps?.[1]&&
    p.z_steps===(first?r.focus.z_steps:Math.round(r.Z_focus*Z_STEPS_PER_MM/1000));
  const checked=r=>atFocus(r,r.manual_adjustments?.at(-1)?.base_position)&&
    r.manual_adjustments.at(-1).focus_attempt===r.focus?.attempt_id;
  const visited=r=>w.visits.some(v=>v.id===r.id&&v.arrived&&current(v,r));
  const included=rows.filter(r=>r.included);
  const tally=n===mark?'已纳入 '+included.length+' / '+rows.length:
    (n===3?'已对焦 '+included.filter(r=>r.Z_focus!=null).length:n===5?'已收回执 '+included.filter(visited).length:
      '已微调 '+included.filter(checked).length)+' / '+included.length;
  const describe=r=>!r.included?'已排除':n===5?(visited(r)?'已收回执':'待回位'):
    checked(r)?'已微调':first?(atFocus(r,s.position)?'已定位':'待定位'):r.Z_focus!=null?'已对焦':'待对焦';
  const blank=n===mark&&!rows.length;
  const example='<figure class="first-shape"><svg viewBox="0 0 220 120" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">'+
    '<path d="M25 88V32Q25 22 35 22H80V98H35Q25 98 25 88ZM170 22H190Q200 22 200 32V88Q200 98 190 98H170Z" fill="var(--card2)"/>'+
    '<path d="M107 43Q114 30 134 39T150 60Q154 83 132 83T105 70Q99 52 107 43Z" fill="var(--muted)" stroke="none"/>'+
    '<rect x="94" y="27" width="66" height="66" stroke="var(--near)" stroke-dasharray="6 3"/>'+
    '<path d="M152 82L182 95L169 98L164 111Z" fill="var(--paper)" stroke="var(--bg)"/></svg>'+
    '<figcaption>示意 · 先点「矩形」，再拖框圈住未固化区域。</figcaption></figure>';
  const targets='<section class="card six-targets"><h3>'+(blank?'目标清单':tally+' 团')+(n===mark?
    '<span class="workflow-image-source">'+(s.panorama.evidence==='real_scan'?'相机拼接原图':'合成拼接原图')+'</span>':'')+'</h3>'+
    (blank?example:rows.map((r,index)=>n===mark?views.target(r,index):btn(r.id+' · '+describe(r),'target.select',{id:r.id},r.id===s.selected?'selected':'',lock||!r.included)).join('')||'<p>请先添加人工形状</p>')+'</section>';
  const power=motorPower(s,online);
  const arm=btn('持续武装','arm',{mode:'session'},'',lock||power.blocked||s.armed&&s.arm_mode==='session');
  let left=guide(n===mark?2:n===comparePage?1:n,s),right='',actions='';
  if(n===comparePage||n===mark){
    const a=w.alignment;
    const compare=a?.preview?'<div class="six-compare"><figure><img src="'+e(s.panorama.frame)+'"><figcaption>原拼图 · 定位依据</figcaption></figure><figure><img src="'+e(a.preview)+'"><figcaption>'+(a.success?'对齐图':'原图回退')+' · 复查用，不参与定位</figcaption></figure></div>':'';
    const info='<section class="card compare-status"><h3>拼图复查 · '+e(s.panorama.frame_count)+' 帧</h3><p>未覆盖 '+e(s.scan.uncovered_pixel_count??'未知')+' px</p>'+
      (a?'<p class="'+(a.success?'six-good':'six-warn')+'">邻边成功率 '+(a.success_rate==null?'未知':(a.success_rate*100).toFixed(1)+'%')+' · '+
        (a.success?'对齐完成':'回退原图 · '+e([a.reason,...a.rejected||[]].filter(Boolean).map(k=>alignmentReasons[k]||k).join(' · ')))+'</p>':'')+
      btn('重建对照','workflow.align',{},'',lock)+'</section>';
    if(n===comparePage){
      left+=info+'<section class="card compare-actions"><p>复查用，不参与定位。标点请回原图。</p>'+arm+views.rescan+'</section>'+
        (views.footprint?'<details class="compare-plan" data-remember="compare-plan"><summary>查看扫描行程</summary>'+views.footprint+'</details>':'');
      right=compare||views.panorama;
      actions=step('在原图标点 →',mark,true);
    }else{
      left+='<div class="wg-actions wg-mark">'+btn('＋ 添加人工形状','panorama.mark-toggle',{},rows.length?'':'primary',lock)+
        guideButton('range',lock)+'</div>'+targets+deviceControls+views.context;
      right=views.panorama;
      actions=step('← 扫描与对照',comparePage)+(first?
        step('去微调 →',4,true,!t?.included):step('去对焦 →',3,true,!t?.included));
    }
  }else if(n===3){
    const adaptive=req.strategy==='adaptive';
    left+=views.focus+'<section class="card six-strategy">'+
      (s.mode==='mock'?btn(adaptive?'旧版自适应对照 · 切回稳健':'旧版自适应对照','workflow.adaptive',{enabled:!adaptive},'',lock):
        '<strong>稳健对焦</strong>')+
      '<details data-remember="strategy"><summary>对焦参数</summary><p>'+e(req.score)+' · ±'+e(req.half)+' µm</p><p>粗扫 '+e(req.coarse)+' µm　精扫起点 '+e(req.fine)+' µm</p></details></section>'+targets+deviceControls;
    right=curve(t&&s.target_focus?.target_id===t.id?{...t,focus:s.target_focus}:t);
    actions=step('← 人工标点',2)+step('检查微调 →',4,true,!t?.included||t.Z_focus==null);
  }else if(n===4&&first){
    const ready=w.ready&&included.every(checked);
    const here=t?.included&&atFocus(t,s.position)&&s.target_focus?.target_id===t.id;
    const blocked=power.blocked?power.label:!s.position?.known?'位置未知，请重新归零并开始新一轮':
      s.position.reference_epoch!==w.reference_epoch?'参考点已变，请开始新一轮':
      s.position.z_steps!==w.scan_focus.z_steps?'当前高度与扫描高度不同，请先用手动控制核对并恢复高度':
      !req.armed_session?'请持续武装后再定位':'';
    const skip=w.scan_focus.status==='skipped';
    left+='<section class="card scan-origin"><h3>'+e(t?.id||'请选择目标')+' · '+(skip?'沿用人工高度':'扫描焦点')+'</h3>'+
      '<p>Z '+e(w.scan_focus.z_steps)+' 步'+(skip?' · 已跳过对焦':'')+'</p>'+
      '<p role="status">'+e(ready?'微调已完成，可以去复检':here?'已到目标，可以微调':blocked||'按标点移动 XY，高度不变。')+'</p>'+
      (!req.armed_session?arm:'')+
      (here?btn('微调当前目标','adjust.enter',{},checked(t)?'':'primary',lock):
        btn('移到目标','target.position',{id:t?.id},ready?'':'primary',lock||!t?.included||!!blocked))+
      '</section>'+targets+views.context;
    right=views.panorama;
    actions=step('← 人工标点',mark)+step('去复检 →',5,true,!ready);
  }else if(n===4){
    const ready=w.ready&&included.every(checked);
    const refocus=t?.included&&t.Z_focus!=null&&(!atFocus(t,s.position)||s.target_focus?.target_id!==t.id);
    const hint=ready?'微调已完成，可以去复检':w.blocked_reason||'微调起点与焦点不同，请返回重新对焦';
    left+='<p class="six-next '+(ready?'six-good':'six-warn')+'">'+e(hint)+'</p>'+
      (refocus?'<p class="six-next">要重做微调，请先返回对焦，重新定位当前目标。</p>':
      btn('微调当前目标','adjust.enter',{},t&&checked(t)?'':'primary',lock||!t?.included||t.Z_focus==null))+targets+views.context;
    right=views.panorama;
    actions=step('← 返回对焦',3)+step('去复检 →',5,true,!ready);
  }else if(n===5){
    const end=t?.manual_adjustments?.at(-1)?.position;
    const position=p=>['x','y','z'].map(axis=>axis.toUpperCase()+' '+e(p?.[axis+'_steps']??'未知')).join('　');
    const unavailable=power.blocked?power.label+'，可跳过并保存':w.session!==s.session||w.reference_epoch!==s.position?.reference_epoch?
      '参考点已变，请重新扫描。也可跳过并保存报告。':!req.camera_ready?'相机无信号，可跳过或重试':
      first&&w.scan_focus.status==='skipped'?'未确认焦点，跳过走位后可保存报告':
      !req.lower_limit_fitted?'缺少 Z 下限位，请跳过走位':
      !end||!s.position?.known?'位置未知，可跳过并保存':
      !checked(t)?'微调起点与焦点不同，请返回重新对焦':
      end.z_steps!==s.position.z_steps?'请先核对安全高度，手动回到目标 Z，或跳过走位':
      end.x_steps===s.position.x_steps&&end.y_steps===s.position.y_steps?
        (t&&visited(t)?'已收回执，可保存报告或登记决定':'已在目标位置。要验证回位，先确认行程安全，再手动点动 XY 离开。'):
      !req.armed_session?'回位前请持续武装':'';
    const arrived=t&&visited(t);
    left='<section class="card six-return"><h3>'+e(t?.id)+' · 回位检查</h3>'+left+
      (unavailable?'<p class="'+(arrived&&unavailable.startsWith('已收回执')?'six-good':'six-warn')+'">'+e(unavailable)+'</p>':'')+
      '<details data-remember="return-position"><summary>核对位置与步数</summary><p>当前　'+position(s.position)+'<br>目标　'+position(end)+'</p></details>'+
      btn('手动点动','nav',{id:'jog'},unavailable.startsWith('已在目标')?'primary':'',lock)+arm+
      btn('确认回位并复检','workflow.visit',{id:t?.id},unavailable?'':'primary',lock||!w.ready||!t?.included||!!unavailable)+'</section>'+
      targets+
      '<section class="card recheck-choice"><h3>'+e(t?.id)+' · 人工决定</h3><p>补喷仅记建议，不执行，不算最终决定。</p>'+
      ['respray','skip','force'].map(choice=>btn(names[choice],'workflow.decide',{id:t?.id,choice},'',lock||!t?.included)).join('')+'</section>';
    const latest=t&&w.visits.findLast(v=>v.id===t.id&&current(v,t));
    right=history(s,views.panorama,guideButton('compare',lock,latest?.visit_id));
    const unresolved=included.filter(r=>{
      const visit=w.visits.findLast(v=>v.id===r.id&&current(v,r));
      return visit?.result?.decision!=='pass'&&!(w.decisions||[]).some(d=>
        d.id===r.id&&d.visit_id===(visit?.visit_id??null)&&d.attempt_id===(r.focus?.attempt_id??null)&&
        ['skip','force'].includes(d.choice));
    }).length;
    actions=step('← 人工微调',4)+'<p class="six-finish-note">保存将结束本轮并解除武装。'+
      (unresolved?'未作最终决定的 '+unresolved+' 团自动跳过，回位记录保留。':'')+'</p>';
  }else{
    left+=views.report+(w.stage==='done'?'<p class="muted" data-run-ended>本轮已结束'+
      (s.armed?'':' · 武装已解除')+'</p>':'');
    right=history(s,views.panorama);
  }
  if(n!==6) actions+=btn(n===5?'保存报告 →':'提前结束并保存','workflow.finish',{},
    n===5&&included.length&&included.every(visited)?'primary':'',busy);
  const pastAbort=(n===5||n===6)&&s.error===abortedVisit&&
    supersededVisit(s,w.visits.findLast(v=>v.error===s.error),t);
  return '<section class="loop-view real-review-workspace six" '+(n===mark?'data-marking ':'')+'data-step="'+n+'">'+
    '<div class="loop-main panorama-main"><aside class="panorama-rail">'+(s.stopped?'<p class="stop-status" role="alert">已停止。可保存记录，或点新一轮重新归零。</p>':'')+
      (s.error&&!pastAbort?'<p role="alert">'+e(s.error)+'</p>':'')+left+'</aside>'+right+'</div>'+
    '<div class="loop-actionbar">'+actions+'<span class="grow"></span>'+btn('新一轮','reset',{},'',busy)+'</div></section>';
}

export function calibrationGuide(index,s){
  const pages=[
    ['放好参照物','测 X 时把刻线竖放，测 Y 时横放。看清刻线再取图。若用纹理法，选没有重复图案的细纹。','M11 19V55H82V19Z M21 19V38 M31 19V30 M41 19V38 M51 19V30 M61 19V38 M71 19V30'],
    ['准备两轴图像','每轴至少采两遍，每遍至少三张。将原图、步数清单 batch.json 和设备编号 hardware.txt 放到本机运行目录的 calibration/inbox。','M20 54H78L68 45M78 54L68 63M20 54V9L12 20M20 9L28 20'],
    ['量测并核对','点「量测已导入图像」。两轴都通过后，核对设备编号、旧值与新值。若提示漏检，检查刻线和光照，重新取图。','M16 39L35 57L74 14']
  ];
  if(index==null)return btn('查看教程','cal.guide',{index:0},'guide-toggle');
  const [title,text,icon]=pages[index];
  return '<section class="cal-walkthrough" aria-label="标定教程"><div class="cal-step" aria-live="polite">'+
    picture(icon)+'<div><h3>第 '+(index+1)+' / '+pages.length+' 步　'+title+'</h3><p>'+text+'</p></div></div>'+
    '<div class="cal-guide-actions">'+
    (index?btn('上一步','cal.guide',{index:index-1}):'')+
    (index<pages.length-1?btn('下一步','cal.guide',{index:index+1},'primary'):'')+
    '<span class="grow"></span>'+btn('暂时收起','cal.guide',{index:null},'guide-toggle')+
    (guideHidden(s,'xy')?'':btn('不再提示','cal.guide',{index:null,permanent:true},'guide-toggle'))+'</div></section>';
}

export function calibration(s,guideIndex){
  const cal=s.calibration||{}, c=cal.candidate,record=cal.active;
  const axes=c?['x','y'].map(k=>{
    const a=c.axes[k],old=cal.old[k];
    return '<tr><th>'+k.toUpperCase()+'</th><td>'+old.steps_per_mm.toFixed(2)+' → '+a.steps_per_mm.toFixed(2)+'</td><td>'+old.um_per_pixel.toFixed(5)+' → '+a.um_per_pixel.toFixed(5)+'</td><td>'+(100*a.steps_cv).toFixed(3)+'%</td></tr>';
  }).join(''):'';
  return '<section class="dialog stack six-cal" role="dialog" aria-modal="true" aria-label="XY 标定"><div class="dialog-head"><h2>XY 标定</h2>'+btn('关闭','overlay.close')+'</div>'+
    '<div data-cal-guide>'+calibrationGuide(guideIndex,s)+'</div>'+
    '<div class="row">'+btn(cal.status==='measuring'?'量测中…':'量测已导入图像','calibration.measure',{},'primary',s.busy)+'</div>'+
    (cal.error?'<p role="alert">未得到可用结果 · '+e(cal.error)+'</p>':'')+
    (c?'<p><strong class="six-good">闸门通过 · '+(c.source==='synthetic'?'合成候选，不可生效':'实拍候选')+'</strong>　'+e(c.hardware||'缺少硬件编号')+' · '+e(c.method==='texture'?'光学尺度来自配置':'测微尺')+'</p>'+
    '<table><caption>旧值 → 新值</caption><tr><th>轴</th><th>步 / mm</th><th>µm / 像素</th><th>步数波动</th></tr>'+axes+'</table>'+
    (cal.status==='candidate'&&c.source==='bench'&&c.hardware?'<label>确认人 <input maxlength="64" id="cal-operator" autocomplete="off"></label>'+btn('人工确认 · 仅量测版本生效','calibration.approve',{version:c.version}):''):'')+
    (record?'<p>已确认量测版本 '+e(record.version)+' · '+e(record.operator)+' · '+e(record.confirmed_at)+'</p>':'')+
    '<p class="muted">人工确认只更新量测记录，设备定位仍用原配置。</p>'+
    '<details><summary>文件与量测原理</summary>将 batch.json、hardware.txt 和原始图像放在运行目录的 calibration/inbox。图像配准估计位移，刻线间距用于核对光学尺度。纹理法沿用光学配置，不能单独验证光学尺度。步数波动是多次量测的变异系数，波动小不保证准确。</details></section>';
}
