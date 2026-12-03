import {button,escape as e} from './components.js';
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
  return '<div class="row" data-manual-entry="'+e(target.id)+'">'+(area===null?'':'<span data-target-area="'+e(area)+'"'+rollAttrs('manual-'+context+'-'+target.id,area,{decimals:3,suffix:' mm²'})+'>'+area.toFixed(3)+' mm²</span>')+button('改形状','annotation.edit',{id:target.id},'',disabled)+'</div>';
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

export function loopRoute(state,previous,route){
  if(state?.adjustment?.active)return route==='slide-align'?'slide-align':'work';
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
  if (action === 'detect' && s.evidence !== 'camera') return '等待真实相机画面';
  if (!s.position?.known) return '请建立人工零点';
  if (!s.armed || s.arm_mode !== 'session') return '请启用持续武装';
  return '';
}

export function scanPresetButtons(s, action, {online=true}={}) {
  const reason = scanReadiness(s, action, online);
  const label = action === 'rescan' ? '重扫' : '扫描';
  return [3, 5].map(size => button(label + ' ' + size + '×' + size + ' mm',
    action, {size_mm:size}, size === 3 ? 'primary' : '', Boolean(reason), reason)).join('');
}

export function scanProgressHTML(scan) {
  if (!scan || !Number.isInteger(scan.total) || scan.total <= 0) return '';
  const done = Math.min(scan.total, Math.max(0, Number.isInteger(scan.done) ? scan.done : 0));
  const text = '扫描进度 ' + done + '/' + scan.total + ' 格 · 有效 '
    + (scan.successful || 0) + ' · 缺失 ' + (scan.missing || 0);
  return '<div class="scan-progress"><progress aria-label="扫描格进度" max="'+e(scan.total)+'" value="'+e(done)
    +'"></progress><p role="status">'+e(text)+'</p></div>';
}

export function panoramaScene(s,{decision=false,markMode=false}={}){
  const pano=s.panorama||{};
  const alt = decision ? 'Mock 复检全图，同坐标合成判定'
    : pano.evidence==='real_scan' ? '实机相机拼接全图'
    : pano.evidence==='mock_scan' ? 'MOCK 模拟拼接全图'
    : 'Mock 拼接全图，非实物效果';
  return '<div class="panorama-plane '+(markMode&&!decision?'mark-enabled':'')+'" data-panorama-plane data-action="panorama.add" data-evidence="'+e(pano.evidence)+'" data-physical-effect-verified="'+e(pano.physical_effect_verified)+'">'+
    '<img class="panorama-image" src="'+e(decision?(s.recheck_frame||pano.frame):pano.frame)+'" alt="'+alt+'" draggable="false">'+
    (decision ? '<mcv-safety></mcv-safety>' : scanSafetyHTML(s))+
    shapeOverlay(s,{decision,context:decision?'recheck':'review'})+legacyMarkersHTML(s,{decision})+
    (!decision&&markMode?'<span class="panorama-mark-hint">点全图空白处 · 补标记入桥账本</span>':'')+'</div>';
}

export function reviewHTML(s,{markMode=false,reviewMode=null,online=true}={}){
  if(!s.panorama)return '<section class="page panorama-review-view"><div class="page-head"><h1>全图审核</h1></div><div class="empty">'+(s.mode==='real'?'<h2>实机尚未扫描</h2>':'<span class="tag">MOCK</span><h2>还没有扫描全图</h2>')+'<p class="muted">在工作页打开相机后扫描。</p>'+button('前往工作页','nav',{id:'work'},'primary')+'</div></section>';
  if(reviewMode==='recheck'||!reviewMode&&s.phase==='recheck_decision')return recheckHTML(s);
  const pano=s.panorama,range=pano.range_mm||{},targets=s.targets||[],selected=targets.find(t=>t.id===s.selected);
  const disabled=s.busy||s.stopped||s.phase!=='review',readonly=s.phase!=='review';
  const real=s.mode==='real';
  const scanTiming=pano.evidence==='synthetic_ui_scenario'?'<p>脚本时长 '+reading(pano.duration_seconds)+' 秒 · 非实际耗时</p>'
    : pano.evidence==='real_scan'?'<p class="tag">REAL · 相机拼接</p>'
    : pano.evidence==='mock_scan'?'<p class="tag">MOCK · 模拟拼接</p>'
    : '<p>脚本时长 '+reading(pano.duration_seconds)+' 秒 · 非实际耗时</p>';
  const markButton=button(real?'添加人工形状':('点图补标：'+(markMode?'开':'关')),
    'panorama.mark-toggle',{},markMode?'selected':'ghost',disabled);
  const realRescanReason=real?scanReadiness(s,'rescan',online):'';
  const rescanRecovery=realRescanReason==='请启用持续武装'
    ? button('持续武装','arm',{mode:'session'},'ghost',disabled)
    : realRescanReason==='请建立人工零点' ? button('人工归零','zero',{},'ghost',disabled) : '';
  const rescan=real ? rescanRecovery + scanPresetButtons(s,'rescan',{online})
    : button('重新扫描','rescan',{},'ghost',disabled);
  const scanHint=real && !readonly && realRescanReason
    ? '<p class="muted" role="status">'+e(realRescanReason)+'</p>' : '';
  const next=real
    ? button('微调当前目标','adjust.enter',{},'primary',disabled||!selected?.included)
    : button('开始清洗 · '+reading(s.included_count)+' 个目标 →','clean',{},'primary',disabled||!s.included_count);
  return '<section class="loop-view panorama-review-view"><div class="loop-modebar">'+button('← 工作页','nav',{id:'work'},'text-button review-back')+'<strong>全图 · 目标审核</strong><span class="mode-description">'+(readonly?'只读清单 · 纳入名单已冻结':'点目标看详情，点空白处补标')+'</span></div><div class="loop-main panorama-main"><aside class="panorama-rail">'+
    '<section class="card review-target-list"><h3>目标清单 · '+(readonly?'只读查看':'点选纳入 / 排除')+'</h3>'+(!targets.length&&(real||pano.evidence==='mock_scan')?'<p class="muted">暂无识别结果，请在全图上添加人工形状。</p>':'')+targets.map(t=>readonly?'<div class="d8-review-readonly" data-target-id="'+e(t.id)+'"><button class="review-target '+(t.included?'included':'excluded')+'" data-action="target.select" data-args="'+e(JSON.stringify({id:t.id}))+'"><span>'+e(t.id)+' '+source(t)+'</span><span class="target-status">'+(t.included?'已纳入':'已排除')+'</span></button>'+button('详情 / 处理这个 →','treatment.open',{id:t.id,source:'review',mode:'review'},'d8-target-entry')+'</div>':'<button class="review-target '+(t.included?'included':'excluded')+'" data-target-id="'+e(t.id)+'" data-action="target.review" data-args="'+e(JSON.stringify({id:t.id,included:!t.included}))+'" aria-pressed="'+!!t.included+'" '+(disabled?'disabled':'')+'><span class="review-checkbox" aria-hidden="true">'+(t.included?'✓':'')+'</span><span>'+e(t.id)+' '+source(t)+'</span><span class="target-status">'+(t.included?'已纳入':'已排除')+'</span></button>'+manualEntry(t,pano,disabled,'ledger')).join('')+'</section>'+
    '<section class="card review-target-detail"><h3>选中目标</h3>'+(selected?'<strong>'+e(selected.id)+'</strong><p>全图坐标 X '+fixed(selected.gx)+' mm · Y '+fixed(selected.gy)+' mm</p><p class="muted">来源：'+source(selected)+' · 状态：'+(selected.included?'已纳入':'已排除')+'</p>'+(readonly?'':manualEntry(selected,pano,disabled,'detail')):'<p class="muted">点全图目标环查看坐标与来源</p>')+'</section>'+
    '<section class="card scan-information"><h3>本轮扫描</h3><p>范围 '+reading(range.width)+' × '+reading(range.height)+' mm · 拼图 '+reading(pano.frame_count)+' 帧</p>'+scanTiming+'<p class="muted">'+e(pano.coordinate_system)+'</p>'+scanHint+'</section>'+'</aside>'+panoramaScene(s,{markMode:markMode&&!disabled})+'</div><div class="loop-actionbar review-actionbar">'+
    (readonly?button('查看报告 →','nav',{id:'report'},'primary'):rescan+markButton+'<span class="grow"></span><span class="review-count"'+rollAttrs('review-included',s.included_count,{prefix:'已纳入 ',suffix:' / '+reading(s.target_count)+' 个目标'})+'>已纳入 '+reading(s.included_count)+' / '+reading(s.target_count)+' 个目标</span>'+next)+'</div></section>';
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
