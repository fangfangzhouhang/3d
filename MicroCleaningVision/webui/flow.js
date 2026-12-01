import {button,escape as e} from './components.js';

export function workStep(state={}){
  return ['planning','cleaning'].includes(state.phase)?3:['rechecking','recheck_decision'].includes(state.phase)?4:state.phase==='done'?5:state.phase==='review'?2:1;
}

// Navigation presents the workflow; it never starts an operation or rewrites a phase.
export function flowHTML(state={}, {step=workStep(state),compact=false}={}){
  const current=workStep(state);
  const hasRecheck=!!state.recheck?.per_target?.length;
  const reached=Math.max(current,state.panorama?2:1,state.current_round?3:1,hasRecheck?4:1,state.report?5:1);
  const reasons=[
    '',
    '完成扫描后可查看',
    '开始清洗后可查看',
    '尚无复检数据：完成一轮清洗与复检后可查看',
    '生成报告后可查看',
  ];
  const destinations=[['扫描','work',null],['审核','review','review'],['清洗','work',null],['复检','review','recheck'],['报告','report',null]];
  const lockedSteps=[];
  const steps=destinations.map(([label,id,mode],index)=>{
    const number=index+1,disabled=number>reached||number===4&&!hasRecheck,reason=disabled?reasons[index]:'';
    const name=number+' '+label;
    if(compact&&disabled)lockedSteps.push('<li><strong>'+e(name)+'</strong><span class="d8-flow-reason">'+e(reason)+'</span></li>');
    return '<div class="d8-flow-item">'+button(name,'flow.nav',{id,...(mode?{mode}:{}),step:number},number===step?'selected':'',disabled,reason)
      .replace('data-action=',(number===step?'aria-current="step" ':'')+'data-action=')+(disabled&&!compact?'<small class="d8-flow-reason">'+e(reason)+'</small>':'')+'</div>';
  }).join('');
  const help=lockedSteps.length?'<details class="d8-flow-help"><summary aria-label="流程说明" title="流程说明"><span class="d8-flow-help-icon" aria-hidden="true">?</span><span class="d8-flow-help-label">流程说明</span></summary><ul class="d8-flow-help-panel" aria-label="未开放步骤">'+lockedSteps.join('')+'</ul></details>':'';
  return '<nav class="d8-flow" aria-label="清洗流程" data-current-step="'+e(step)+'">'+steps+help+'</nav>';
}
