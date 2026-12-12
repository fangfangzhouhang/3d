import {button as btn, escape as e} from './components.js';

const labels=['扫描全图','人工标点','Z 对焦','人工微调','模拟复检','保存报告'];
const hints=[
 ['把样品放平，打开相机。核对零点和行程后武装，点选扫描范围。','每段位移单独确认。按蛇形路径取图，先看覆盖是否完整。','M12 16H80V37H12V58H80 M71 50L80 58L71 66'],
 ['在原图上画出未固化区域，保存后点选要处理的团。','避开已固化的结构。只有原图能标点，对齐图只作复查。','M16 18H63V54H16Z M43 32L75 44L62 49L70 61L64 65L56 52L47 62Z'],
 ['选中目标，留足 Z 行程。逐次确认位移，等曲线标出焦点。','纵轴为清晰度，横轴为 Z 高度。双峰或曲线过平时请调光再试。','M10 54H82 M11 51Q25 50 34 28T53 30T81 51 M43 8V62'],
 ['对照中心十字检查位置。需要时点动修正，无需修正就退出微调。','修正前核对方向与步数。每个目标单独对焦和微调。','M46 7V65 M15 36H77 M28 18H64V54H28Z M62 13L73 13L73 24 M73 13L57 29'],
 ['选团，核对 Z。若已在目标位，先手动点动 XY，再确认回位。','按微调终点回位，取两帧。未接泵，无真实喷射。无同位金标准时只记需复核。','M10 20H28L37 30H56 M48 22L56 30L48 38 M67 14A16 16 0 1 0 67 46A16 16 0 1 0 67 14 M11 57H80'],
 ['核对每团走位、复检和人工决定。看到“已保存到本机”再开始下一轮。','本机先写报告和校验清单。共享盘暂不可达时保留本机副本。','M20 8H58L72 22V63H20Z M56 9V24H70 M31 41L40 50L59 32']
];
export function stepOf(s){
  const w=s.workflow;
  if(s.adjustment?.active)return 4;
  if(['done','report_failed','reporting'].includes(w?.stage))return 6;
  if(w?.stage==='simulating')return 5;
  return s.phase==='scanning'?1:w?.page||(s.panorama?2:1);
}
export function steps(s){
  const page=stepOf(s);
  return '<ol class="workflow-steps" aria-label="运行流程">'+labels.map((label,i)=>
    '<li '+(page===i+1?'aria-current="step"':'')+'>'+(i+1)+' '+label+'</li>').join('')+'</ol>';
}
const picture=d=>'<svg viewBox="0 0 92 72" fill="none" stroke="currentColor" stroke-width="3" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="'+d+'"/></svg>';
export function guide(n){
  const [action,why,d]=hints[n-1];
  return '<section class="six-guide card">'+picture(d)+'<div><strong>0'+n+' / 06　'+labels[n-1]+'</strong><p>'+action+
    '</p><details><summary>了解原理</summary>'+why+'</details></div></section>';
}

function curve(t){
  const f=t?.focus||{},rows=f.samples||[];
  const status=f.status==='low_confidence'?'低置信 · 调光或换个目标再试':f.status==='focused'?'已对焦 · '+e(f.Z_focus)+' µm':f.message||'等待采集';
  const title='<h2>'+e(t?.id)+'　'+e(status)+'</h2>';
  if(!rows.length)return '<div class="six-chart">'+title+picture(hints[2][2])+'<p>采集后显示 Z 高度和清晰度</p></div>';
  const x0=Math.min(...rows.map(r=>r.z_um)), x1=Math.max(...rows.map(r=>r.z_um));
  const top=Math.max(...rows.map(r=>r.score))||1;
  const x=z=>54+640*(z-x0)/(x1-x0||1), y=v=>282-226*v/top;
  const lines=[...new Set(rows.map(r=>r.phase))].map((phase,i)=>{
    const series=rows.filter(r=>r.phase===phase);
    return '<g stroke="'+(i?'var(--ok)':'var(--muted)')+'"><polyline fill="none" stroke-width="2" points="'+series.map(r=>x(r.z_um)+','+y(r.score)).join(' ')+'"/>'+
      series.map(r=>'<circle cx="'+x(r.z_um)+'" cy="'+y(r.score)+'" r="3" fill="var(--card)"/>').join('')+'</g>';
  }).join('');
  const marker=Number.isFinite(f.Z_focus)?'<path d="M'+x(f.Z_focus)+' 41V282" stroke="var(--ok)" stroke-dasharray="5 5"/><text x="'+x(f.Z_focus)+'" y="30" text-anchor="middle">'+f.Z_focus+' µm</text>':'';
  return '<section class="six-chart">'+title+'<svg role="img" aria-label="Z 高度与清晰度曲线" viewBox="0 0 750 330">'+
    '<path d="M54 56H694M54 169H694M54 282H694" stroke="var(--line)"/><text x="4" y="60">峰值</text><text x="24" y="286">0</text>'+
    lines+marker+'<text x="54" y="311">'+x0+'</text><text x="694" y="311" text-anchor="end">'+x1+'</text><text x="374" y="311" text-anchor="middle">Z 高度 / µm</text></svg>'+
    '<p>灰 · 粗扫　<span class="six-good">绿 · 精修与复核</span>　相对置信度 '+(Number.isFinite(f.confidence)?f.confidence.toFixed(3):'—')+'　'+rows.length+' 帧</p></section>';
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
function history(s){
  const w=s.workflow, visits=w.visits||[],decisions=w.decisions||[];
  return '<section class="six-history"><h2>逐团记录 <small>未接泵 · 模拟喷射</small></h2>'+
    '<p class="muted">走位以控制器回执为准，未核验实际位置。判定只作建议。</p>'+
    (w.warnings||[]).map(issue=>'<p role="alert">'+e(issue)+'</p>').join('')+
    (s.targets||[]).map(t=>{
      const items=visits.filter(v=>v.id===t.id),actions=decisions.filter(d=>d.id===t.id);
      return '<article class="card"><h3>'+e(t.id)+'　'+(t.included?items.length+' 次记录':'已排除')+'</h3>'+
      (!items.length&&t.included?'<p>未走位 · 去除率未知 · 金标准未核验</p>':'')+items.map(v=>{
        const r=v.result,rate=r.removal_rate;
        return '<div class="six-event"><strong class="'+(r.decision==='pass'?'six-good':'six-warn')+'">'+
        (current(v,t)?'':'历史 · ')+(v.round?'第 '+e(v.round)+' 轮 · ':'')+e(names[r.decision])+'</strong><span>'+(v.arrived?'回执到位':'走位未完成')+
        '　去除率 '+(Number.isFinite(rate)?(100*rate).toFixed(2)+'%':'未知')+'　金标准 '+(r.gold_passed==null?'未核验':r.gold_passed?'通过':'不通过')+'</span></div>'+
        '<p class="muted">'+e(v.error||r.reasons.map(k=>reasons[k]||k).join(' · '))+'</p>';
      }).join('')+actions.map(d=>'<p>'+(d.early_finish?'结束时记为':'人工决定 · ')+e(names[d.choice])+
        '　<small>'+e(new Date(d.at).toLocaleString('zh-CN'))+'</small></p>').join('')+'</article>';
    }).join('')+'</section>';
}

export function workspace(s,{online,deviceControls,views}){
  const w=s.workflow, n=stepOf(s), rows=s.targets||[],t=rows.find(v=>v.id===s.selected), req=s.focus_requirements||{};
  const busy=s.busy||!online||!!s.confirmation,lock=busy||s.stopped;
  const step=(label,num,primary=false,blocked=false)=>btn(label,'workflow.step',{step:num},primary?'primary':'',lock||blocked);
  const checked=r=>r.Z_focus!=null&&r.manual_adjustments?.at(-1)?.focus_attempt===r.focus?.attempt_id;
  const visited=r=>w.visits.some(v=>v.id===r.id&&v.arrived&&current(v,r));
  const included=rows.filter(r=>r.included);
  const tally=n===2?'已纳入 '+included.length+' / '+rows.length:
    (n===3?'已对焦 '+included.filter(r=>r.Z_focus!=null).length:n===5?'已回位 '+included.filter(visited).length:
      '已微调 '+included.filter(checked).length)+' / '+included.length;
  const describe=r=>!r.included?'已排除':n===5?(visited(r)?'已回位':'待回位'):
    checked(r)?'已微调':r.Z_focus!=null?'已对焦':'待对焦';
  const targets='<section class="card six-targets"><h3>'+tally+' 团</h3>'+
    (rows.map(r=>n===2?views.target(r):btn(r.id+' · '+describe(r),'target.select',{id:r.id},r.id===s.selected?'selected':'',lock||!r.included)).join('')||'<p>请先添加人工形状</p>')+'</section>';
  const arm=btn('持续武装','arm',{mode:'session'},'',lock||s.armed&&s.arm_mode==='session');
  let left=guide(n),right='',actions='';
  if(n===1||n===2){
    const a=w.alignment;
    const compare=a?.preview?'<div class="six-compare"><figure><img src="'+e(s.panorama.frame)+'"><figcaption>原拼图 · 定位依据</figcaption></figure><figure><img src="'+e(a.preview)+'"><figcaption>'+(a.success?'对齐图':'原图回退')+' · 复查用，不参与定位</figcaption></figure></div>':'';
    const info='<section class="card"><h3>拼图复查 · '+e(s.panorama.frame_count)+' 帧</h3><p>未覆盖 '+e(s.scan.uncovered_pixel_count??'未知')+' px</p>'+
      (a?'<p class="'+(a.success?'six-good':'six-warn')+'">邻边成功率 '+(a.success_rate==null?'未知':(a.success_rate*100).toFixed(1)+'%')+' · '+
        (a.success?'对齐完成':'回退原图 · '+e([a.reason,...a.rejected||[]].filter(Boolean).map(k=>alignmentReasons[k]||k).join(' · ')))+'</p>':'')+
      btn('重建对照','workflow.align',{},'',lock)+'</section>';
    if(n===1){
      left+=info+'<section class="card"><p>复查用，不参与定位。标点请回原图。</p>'+arm+views.rescan+'</section>'+views.footprint;
      right=compare||views.panorama;
      actions=step('在原图标点 →',2,true);
    }else{
      left+=btn('＋ 添加人工形状','panorama.mark-toggle',{},'primary',lock)+targets+deviceControls;
      right=views.panorama;
      actions=step('← 扫描与对照',1)+step('去对焦 →',3,true,!t?.included);
    }
  }else if(n===3){
    const adaptive=req.strategy==='adaptive';
    left+='<section class="card"><h3>'+e(req.score)+' · ±'+e(req.half)+' µm</h3><p>粗扫 '+e(req.coarse)+' µm　精扫起点 '+e(req.fine)+' µm</p>'+
      btn(adaptive?'自适应已开启 · 切回固定':'开启自适应','workflow.adaptive',{enabled:!adaptive},'',lock)+'</section>'+views.focus+targets+deviceControls;
    right=curve(t);
    actions=step('← 人工标点',2)+step('检查微调 →',4,true,!t?.included||t.Z_focus==null);
  }else if(n===4){
    left+=targets+btn('微调当前目标','adjust.enter',{},'primary',lock||!t?.included||t.Z_focus==null||s.target_focus?.target_id!==t.id)+
      '<p class="muted">'+e(w.ready?'已完成本轮微调':w.blocked_reason||'请先对焦')+'</p>';
    right=views.panorama;
    actions=step('← 返回对焦',3)+step('去复检 →',5,true,!w.ready);
  }else if(n===5){
    const end=t?.manual_adjustments?.at(-1)?.position;
    const position=p=>['x','y','z'].map(axis=>axis.toUpperCase()+' '+e(p?.[axis+'_steps']??'未知')).join('　');
    const unavailable=w.session!==s.session||w.reference_epoch!==s.position?.reference_epoch?
      '参考点已变，请重新扫描。也可跳过并保存报告。':!req.camera_ready?'相机无信号，可跳过或重试':
      !req.lower_limit_fitted?'缺少 Z 下限位，请跳过走位':!req.armed_session?'回位前请持续武装':'';
    left+=targets+'<section class="card"><h3>回位检查 · 脉冲账本</h3><p>当前　'+position(s.position)+'<br>目标　'+position(end)+'</p>'+
      (unavailable?'<p class="six-warn">'+e(unavailable)+'</p>':'')+
      btn('手动点动','nav',{id:'jog'},'',lock)+arm+
      btn('确认回位并复检','workflow.visit',{id:t?.id},'primary',lock||!w.ready||!t?.included||!!unavailable)+'</section>'+
      '<section class="card"><h3>'+e(t?.id)+' · 人工决定</h3><p>补喷只登记，不启动设备。</p>'+
      ['respray','skip','force'].map(choice=>btn(names[choice],'workflow.decide',{id:t?.id,choice},'',lock||!t?.included)).join('')+'</section>';
    right=history(s);
    actions=step('← 人工微调',4);
  }else{
    left+=views.report;
    right=history(s);
  }
  if(n!==6) actions+=btn(n===5?'保存报告 →':'提前结束并保存','workflow.finish',{},n===5?'primary':'',busy);
  return '<section class="loop-view real-review-workspace six" data-step="'+n+'"><div class="loop-modebar"><strong>'+labels[n-1]+'</strong><span class="mode-description">'+
    (s.mode==='real'?'REAL · 外部电源、硬件 ARM 与实际位置无信号':'MOCK · 仅离线验证')+'　未接泵 · 模拟喷射</span></div>'+
    '<div class="loop-main panorama-main"><aside class="panorama-rail">'+(s.stopped?'<p role="alert">已停止。可保存记录，或点新一轮重新归零。</p>':'')+
      (s.error?'<p role="alert">'+e(s.error)+'</p>':'')+left+'</aside>'+right+'</div>'+
    '<div class="loop-actionbar">'+actions+'<span class="grow"></span>'+btn('新一轮','reset',{},'',busy)+'</div></section>';
}

export function calibration(s){
  const cal=s.calibration||{}, c=cal.candidate,record=cal.active;
  const axes=c?['x','y'].map(k=>{
    const a=c.axes[k],old=cal.old[k];
    return '<tr><th>'+k.toUpperCase()+'</th><td>'+old.steps_per_mm.toFixed(2)+' → '+a.steps_per_mm.toFixed(2)+'</td><td>'+old.um_per_pixel.toFixed(5)+' → '+a.um_per_pixel.toFixed(5)+'</td><td>'+(100*a.steps_cv).toFixed(3)+'%</td></tr>';
  }).join(''):'';
  const art=['M11 19V55H82V19Z M21 19V38 M31 19V30 M41 19V38 M51 19V30 M61 19V38 M71 19V30',
    'M20 54H78L68 45M78 54L68 63M20 54V9L12 20M20 9L28 20','M16 39L35 57L74 14'];
  const steps=['测 X 时刻线竖放，测 Y 时横放。纹理法用不重复的细纹。','每轴至少两遍，每遍三幅以上。将原图、步数清单和硬件编号导入本机。','点量测。两轴均通过后，核对旧值、新值和重复性。'];
  return '<section class="dialog stack six-cal" role="dialog" aria-label="XY 标定"><div class="dialog-head"><h2>XY 标定</h2>'+btn('关闭','overlay.close')+'</div>'+
    '<div class="six-instructions">'+steps.map((line,i)=>'<div>'+picture(art[i])+'<p>'+line+'</p></div>').join('')+'</div>'+
    '<details><summary>文件与量测原理</summary>将 batch.json、hardware.txt 和采集图放在 calibration/inbox。配准估计位移，刻线周期估算光学尺度。纹理法沿用光学配置，不能单独验证光学尺度。</details>'+
    '<div class="row">'+btn(s.busy?'处理中…':'量测已导入图像','calibration.measure',{},'primary',s.busy)+
    (cal.error?'<p role="alert">拒绝出数 · '+e(cal.error)+'</p>':'')+'</div>'+
    (c?'<p><strong class="six-good">闸门通过 · '+(c.source==='synthetic'?'合成候选，不可生效':'实拍候选')+'</strong>　'+e(c.hardware||'缺少硬件编号')+' · '+e(c.method==='texture'?'光学尺度来自配置':'测微尺')+'</p>'+
    '<table><tr><th>轴</th><th>步 / mm</th><th>µm / 像素</th><th>步数 CV</th></tr>'+axes+'</table>'+
    (cal.status==='candidate'&&c.source==='bench'&&c.hardware?'<label>确认人 <input maxlength="64" id="cal-operator" autocomplete="off"></label>'+btn('人工确认 · 仅量测版本生效','calibration.approve',{version:c.version}):''):'')+
    (record?'<p>已确认量测版本 '+e(record.version)+' · '+e(record.operator)+' · '+e(record.confirmed_at)+'</p>':'')+
    '<p class="muted">候选不自动生效。人工确认仅更新量测记录，设备定位沿用现有配置。</p></section>';
}
