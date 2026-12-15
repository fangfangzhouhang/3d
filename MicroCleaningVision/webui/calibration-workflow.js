import {button as b,escape as e,motorPower} from './components.js';
import {focusPlot,fixedHeight,guideHidden} from './six-step.js';
import {cameraPreview} from './camera-view.js';
import {focusReason} from './pages.js';

const stages=['准备参照物','Z 自动对焦','采集 X 轴','采集 Y 轴','复核结果','应用与恢复'];
const labels={hardware:'设备编号',ruler_id:'参照物编号',pitch_um:'每格距离（µm）',operator:'确认人 / 工号'};
const number=(x,d=3)=>Number.isFinite(x)?String(Number(x.toFixed(d))):'—';
const step=(name,to,style='',disabled=false)=>b(name,'cal.page',{to},style,disabled);
const note=(title,body)=>'<details><summary>'+e(title)+'</summary><p>'+e(body)+'</p></details>';
const mark=(label,value)=>'<div class="cal-reading"><span>'+e(label)+'</span><strong>'+e(value)+'</strong></div>';
const canStart=s=>['idle','live'].includes(s.phase)&&!s.workflow&&!s.adjustment?.active&&!s.treatment?.active;
const ready=s=>s.calibration_focus&&fixedHeight(s)&&s.scan_focus?.status==='focused';
function drawing(axis,method){
  const surface=method==='texture';
  const bars=Array.from({length:13},(_,i)=>'<path d="M'+(44+i*16)+' 44v'+(i%3===0?48:30)+'"/>').join('');
  const dots=Array.from({length:40},(_,i)=>'<circle cx="'+(41+(i*31%212))+'" cy="'+(47+(i*i*47%63))+'" r="'+(1+i%3)+'"/>').join('');
  return '<svg class="cal-drawing '+(axis==='y'&&!surface?'vertical':'')+'" viewBox="0 0 288 160" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2">'+
    '<rect x="19" y="26" width="250" height="108" rx="10"/>'+(surface?dots:bars+'<path d="M44 110H236M55 103L44 110L55 117M225 103L236 110L225 117"/>')+'</svg>';
}
function comparison(c,old,verify){
  return '<div class="cal-comparison"><h2>核对两轴量测</h2><table><thead><tr><th>轴</th><th>原值 → 步/mm</th><th>µm/像素</th><th>复测差</th></tr></thead><tbody>'+
    ['x','y'].map(k=>'<tr><th>'+k.toUpperCase()+'</th><td>'+number(old?.[k]?.steps_per_mm,2)+' → '+number(c.axes[k].steps_per_mm,2)+'</td><td>'+
      number(c.axes[k].um_per_pixel,5)+'</td><td>'+number(verify?.[k]?.relative_error*100,4)+'%</td></tr>').join('')+
    '</tbody></table>'+['x','y'].map(k=>mark(k.toUpperCase()+' 轴步数波动',number(c.axes[k].steps_cv*100,3)+'%')).join('')+
    '<p class="muted">复测差来自独立采集，不能证明机械绝对精度。</p></div>';
}

export class Calibration {
  constructor(shell){
    this.shell=shell;
    const {calibration:cal={},xy_profile:profile}=shell.state;
    const w=cal.wizard;
    this.page=w?.status==='verified'?4:w?.status==='x_done'?3:w?.axis==='y'?3:w?.axis==='x'?2:0;
    this.form={hardware:w?.hardware||profile?.hardware||'',ruler_id:w?.ruler_id||'',
      method:w?.method||'ruler',pitch_um:w?.pitch_um?String(w.pitch_um):'',operator:''};
    this.guide=!guideHidden(shell.state,'xy');
    this.active=!!w||!!shell.state.calibration_focus;
    if(!w&&this.active)this.page=1;
    this.shell.querySelector('#header').replaceChildren();
    this.shell.querySelector('#content').innerHTML='<section class="cal-work" aria-label="XY 标定工作台">'+
      '<header></header><main><div class="cal-stage"></div><div class="cal-controls"></div></main><footer></footer></section>';
    this.host=shell.querySelector('.cal-work');
    this.render();
  }
  profile(){
    const p=this.shell.state.xy_profile;
    return p?mark('在用设备',p.hardware)+mark('版本',p.version)+
      mark('X 轴',number(p.x_steps_per_mm)+' 步/mm')+mark('Y 轴',number(p.y_steps_per_mm)+' 步/mm'):
      '<p>当前使用原始定位配置。</p>';
  }
  keypad(key){
    const numeric=key==='pitch_um';
    this.editing=key;
    this.shell.overlay='cal-keyboard';
    const keys=(numeric?'1234567890.':'1234567890ABCDEFGHIJKLMNOPQRSTUVWXYZ-_.').split('');
    this.shell.showOverlay('<section class="dialog cal-keyboard" role="dialog" aria-label="'+e(labels[key])+'"><label>'+e(labels[key])+
      '<input id="cal-input" maxlength="'+(numeric?12:64)+'" autocomplete="off" value="'+e(this.form[key])+'"></label>'+
      '<div class="cal-keys '+(numeric?'numbers':'')+'">'+keys.map(k=>b(k,'cal.key',{k})).join('')+'</div>'+
      '<div class="row">'+b('取消','overlay.close')+b('清空','cal.key',{k:'清空'})+b('退格','cal.key',{k:'退格'})+
      b('确定','cal.accept',{},'primary')+'</div></section>');
    this.shell.querySelector('#cal-input').select();
  }
  editButton(key){
    const value=this.form[key];
    return b(labels[key]+'　'+(value||'请填写'),'cal.edit',{key},'cal-value',this.shell.state.busy);
  }
  setup(s,locked){
    const f=this.form,ruler=f.method==='ruler',valid=f.hardware&&f.ruler_id&&(!ruler||Number(f.pitch_um)>0);
    const choose=(method,name)=>b(name,'cal.method',{method},f.method===method?'chosen':'',locked);
    const overview='<div class="cal-instructions">'+drawing('x',f.method)+'<h2>'+(ruler?'测微尺 · 竖放刻线':'选择独特细纹')+'</h2>'+
      (this.guide?'<p>'+(ruler?'看清至少五条完整刻线，按尺上标记填写格距。':'选择不反光、不重复的平面纹理。沿用光学配置，不能独立验证像素尺度。')+'</p>':b('查看提示','cal.show'))+'</div>';
    const form='<div class="row">'+choose('ruler','测微尺')+choose('texture','自然纹理')+'</div>'+this.editButton('hardware')+this.editButton('ruler_id')+
      (ruler?'<div class="cal-pitches">'+[10,20,50,100].map(value=>b(value+' µm','cal.pitch',{value},Number(f.pitch_um)===value?'chosen':'',locked)).join('')+'</div>'+
        b(f.pitch_um?'每格 '+f.pitch_um+' µm · 修改':'自定义格距','cal.edit',{key:'pitch_um'},'cal-value',locked):'')+
      note('为什么需要编号？','设备编号用于绑定镜头、相机与平台组合。每次请核对，参照物编号用于追溯测量来源。')+
      (this.guide?b('不再提示','cal.hide',{},'text-button'):'');
    return [overview,form,b('离线导入','cal.import',{},'',locked)+(s.xy_profile?step('当前版本',5,'',locked):''),
      !canStart(s)?'请先保存当前任务，再开始标定。':!valid?'请核对设备、参照物和格距。':'确认信息无误后，进入对焦。',step('去对焦',1,'primary',locked||!valid||!canStart(s))];
  }
  focus(s,locked,online){
    const f=s.calibration_focus?s.scan_focus:null,run=f?.status==='focusing'&&s.busy,power=motorPower(s,online);
    const problem=focusReason(s,online),done=ready(s);
    const needSignal=s.camera&&s.mode==='real'&&s.evidence!=='camera';
    const arm=s.armed?b('解除武装','disarm',{},'',locked):
      b('持续武装','arm',{mode:'session',scope:'workflow'},'',locked||!s.position?.known||!s.camera||power.blocked);
    const controls=run?'<section class="focus-run" aria-label="标定对焦进度">'+focusPlot(f)+'</section>':
      '<div class="row">'+(!s.camera||needSignal?b(needSignal?'重连相机':'打开相机',needSignal?'camera.restart':'camera.open',{},'primary',locked):'')+
      b('人工归零','zero',{},'',locked||power.blocked)+arm+'</div>'+
      mark('Z 位置',s.position?.known?s.position.z_steps+' 步':'待归零')+
      '<div class="row">'+b('手动调 Z','cal.manual',{},'',locked)+b(done?'重新对焦':'自动对焦','scan.focus',{},done?'':'primary',!!problem||locked,problem)+'</div>'+
      (done?mark('最佳焦点',number(f.Z_focus)+' µm'):'')+
      (f?.samples?.length?'<details><summary>回看焦点曲线</summary>'+focusPlot(f)+'</details>':'')+
      note('怎么准备？','打开相机，核对位置后人工归零。若 Z 没有足够上下行程，进入手动控制。回到这里后重新核实并持续武装。');
    const msg=run?'自动对焦中，可随时停止。':problem||(!done&&f?.message)||'焦点稳定后，核对本次标定计划。';
    return [null,controls,step('上一步',0,'',locked),msg,b('准备 X 轴','calibration.prepare',{},'primary',locked||!done||!!problem)];
  }
  capture(s,locked,axis){
    const w=s.calibration?.wizard||{},plan=w.plan||{},name=axis.toUpperCase();
    const running=w.status==='capturing'&&s.busy;
    const done=axis==='x'?w.status==='x_done':w.status==='verified';
    const label=w.method==='texture'?'保持参照物不动':axis==='x'?'确认刻线竖放':'将刻线改为横放';
    const p=motorPower(s,this.shell.online);
    const current=w.axis===axis?Number(w.frames||0):0;
    const total=w.total||plan.frames_per_sweep*plan.sweeps;
    const info=running?'<h2>采集 '+name+' 轴</h2><progress max="'+e(total||1)+'" value="'+e(current)+'"></progress>'+mark('记录进度',current+' / '+(total||'—')+' 张'):
      '<div class="cal-placement">'+drawing(axis,w.method)+'<strong>'+label+'</strong></div>'+
      mark('重复采集',(plan.sweeps||'—')+' 遍 × '+(plan.frames_per_sweep||'—')+' 张')+
      mark('预计单程',number(plan.extent_steps,0)+' 步')+
      note('采集注意事项','只调整参照物方向，不要移动平台或更改倍率。每轴确认一次，程序会自动采集、核验和回位。中止后请核实设备位置。');
    const blocked=p.blocked||!s.position?.known||!s.armed||!s.camera||s.arm_scope!=='workflow'||s.stopped;
    const message=p.blocked?p.label:w.message||'确认行程和参照物方向，检查画面清晰度。';
    return [null,info,b('重新准备','cal.restart',{},'',locked),message,
      done?step(axis==='x'?'去 Y 轴':'复核结果',this.page+1,'primary',locked):
      b('采集 '+name+' 轴','calibration.capture',{axis},'primary',locked||blocked)];
  }
  verify(s,locked){
    const cal=s.calibration||{},c=cal.candidate;
    if(!c)return [null,'请重新采集两轴数据。',step('重新标定',0),'',''];
    const approved=cal.status==='approved'&&cal.active?.version===c.version;
    const info=mark('设备',c.hardware)+mark('来源',c.source==='bench'?'实拍':'合成 · 仅演练')+
      (c.source!=='bench'?'':approved?mark('确认人',cal.active.operator):this.editButton('operator'))+
      note('确认后会发生什么？','仅记录本次量测，定位参数保持不变。只有单独确认应用后，设备才使用新值。');
    return [comparison(c,cal.old,cal.wizard?.verification),info,b('重新标定','cal.restart',{},'',locked),
      approved?'量测已确认，定位配置未改变。':c.source==='bench'?'请核对硬件与独立复测结果。':'演练结果不能应用到设备。',
      c.source!=='bench'?b('完成演练','cal.close',{},'primary',locked):approved?step('核对应用',5,'primary',locked):b('确认量测','calibration.approve',{version:c.version},'primary',locked||c.source!=='bench'||!this.form.operator)];
  }
  apply(s,locked){
    const cal=s.calibration||{},c=cal.candidate,p=s.xy_profile;
    const eligible=s.mode==='real'&&cal.status==='approved'&&cal.wizard?.status==='verified'&&c?.source==='bench'&&
      c.version===cal.active?.version&&p?.version!==c.version;
    const info=(eligible?mark('待应用设备',c.hardware)+mark('X / Y 步/mm',number(c.axes.x.steps_per_mm)+' / '+number(c.axes.y.steps_per_mm)):'')+
      this.editButton('operator')+(p?.can_rollback?b('恢复上一版','cal.check',{op:'rollback',version:p.version},'',locked||!this.form.operator):'')+
      note('切换版本的影响','服务器将撤销武装和旧位置参考。确认切换后，请重新核实设备位置、人工归零并武装。');
    return ['<div class="cal-comparison"><h2>当前定位参数</h2>'+this.profile()+'</div>',info,
      step('回到准备',0,'',locked),this.result||'切换后需要重新归零和武装。',
      eligible?b('核对并应用','cal.check',{op:'apply',version:c.version},'primary',locked||!this.form.operator):
        b('完成','cal.close',{},'primary',locked)];
  }
  render(){
    const {state:s,online}=this.shell;
    const locked=s.busy||!!s.confirmation||!online||s.stopped;
    const [left,right,previous,message,next]=this.page===0?this.setup(s,locked):this.page===1?this.focus(s,locked,online):
      this.page<4?this.capture(s,locked,this.page===2?'x':'y'):this.page===4?this.verify(s,locked):this.apply(s,locked);
    this.host.dataset.page=this.page;
    const replace=(sel,markup)=>{
      const node=this.host.querySelector(sel);
      if(node._html===markup)return;
      const open=node.querySelector('details[open] summary')?.textContent;
      node.innerHTML=markup;node._html=markup;
      if(open)for(const d of node.querySelectorAll('details'))if(d.querySelector('summary')?.textContent===open)d.open=true;
    };
    const power=motorPower(s,online);
    replace('header',b('退出标定','cal.close',{},'',s.busy)+
      '<h1>XY 标定 <span>'+ (this.page+1)+' / '+stages.length+'</span>　'+stages[this.page]+'</h1>'+
      '<span class="grow"></span><small>'+e(s.mode==='mock'?'模拟':power.label)+' · '+(s.armed?'已武装':'未武装')+'</small>'+b('停止','stop',{},'danger'));
    if(left===null){
      replace('.cal-stage','<img alt="标定相机画面"><p class="cal-camera-label"></p>');
      const video=this.host.querySelector('img'),preview=online&&cameraPreview(s);
      const ok=preview&&(s.mode!=='real'||preview.source==='camera');
      video.hidden=!ok;
      if(ok&&video.getAttribute('src')!==preview.src)video.src=preview.src;
      this.host.querySelector('.cal-camera-label').textContent=ok?preview.label:
        !online?'连接中断':s.camera?'等待有效相机画面':'打开相机后在此观察';
    }else replace('.cal-stage',left);
    replace('.cal-controls',right);
    const needPin=!s.maintenance&&this.page>0&&!s.busy;
    const status=!online?'连接中断，请核对现场':s.stopped?'已停止。请核对位置并复位后重试。':
      needPin?'维护授权已过期，请重新输入 PIN。':s.calibration?.error&&this.page>1?s.calibration.error:message;
    replace('footer',previous+'<p role="status">'+e(status)+'</p>'+
      (s.stopped?b('复位重开','cal.reset',{},'primary',s.busy||!online):
      needPin?b('重新解锁','cal.pin',{},'primary'):next));
  }
  async cancel(){
    const sh=this.shell;
    if(sh.state.busy)return false;
    if(this.active){
      if(!await sh.send('calibration.cancel'))return false;
      if(sh.state.armed&&this.touched&&!await sh.send('disarm'))return false;
      this.active=false;
    }else if(sh.state.armed&&this.touched&&!await sh.send('disarm'))return false;
    return true;
  }
  async click(action,args,node){
    const sh=this.shell,s=sh.state;
    if(action==='cal.close'){
      if(!await this.cancel())return;
      sh.calUI=null;sh.renderedRoute=null;sh.renderPage();return;
    }
    if(action==='cal.manual'){
      sh.savedCal={...this.form};sh.calUI=null;sh.renderedRoute=null;
      await sh.navigate('jog');return;
    }
    if(action==='cal.pin'){sh.openPin();return}
    if(action==='cal.reset'){
      if(!await sh.send('reset',{},node))return;
      this.page=0;this.active=false;
    }else if(action==='cal.page')this.page=args.to;
    else if(action==='cal.hide'){await sh.hideGuide('xy');this.guide=false}
    else if(action==='cal.show')this.guide=true;
    else if(action==='cal.method')this.form.method=args.method;
    else if(action==='cal.pitch')this.form.pitch_um=String(args.value);
    else if(action==='cal.edit'){this.keypad(args.key);return}
    else if(action==='cal.key'){
      const field=sh.querySelector('#cal-input');
      field.value=args.k==='清空'?'':args.k==='退格'?field.value.slice(0,-1):(field.value+args.k).slice(0,field.maxLength);
      return;
    }else if(action==='cal.accept'){
      const value=sh.querySelector('#cal-input').value.trim();
      if(this.editing==='pitch_um'&&(!/^\d+(\.\d+)?$/.test(value)||!(Number(value)>0)))return sh.notify('格距必须是大于零的数值');
      this.form[this.editing]=value;sh.overlay=null;sh.closeModal(false);
    }else if(action==='cal.restart'){
      if(!await this.cancel())return;
      this.page=0;this.result='';
    }else if(action==='cal.check'){
      sh.overlay='cal-apply';
      const c=s.calibration?.candidate,back=args.op==='rollback';
      sh.showOverlay('<section role="dialog" aria-modal="true" class="dialog stack"><h2>'+(back?'恢复上一版定位参数？':'应用本次定位参数？')+'</h2>'+
        mark('请核对现场设备',back?s.xy_profile?.hardware:c?.hardware)+mark('确认人',this.form.operator)+
        (back?mark('将撤回版本',args.version):mark('X / Y 步/mm',number(c.axes.x.steps_per_mm)+' / '+number(c.axes.y.steps_per_mm)))+
        '<p>操作后解除武装，旧位置参考失效。下一轮请先核实位置并重新归零。</p><div class="row">'+
        b('取消','overlay.close')+b(back?'确认恢复':'确认应用','cal.switch',args,'primary')+'</div></section>');
      return;
    }else if(action==='cal.switch'){
      const data={version:args.version,operator:this.form.operator,confirm:true};
      if(args.op==='apply')data.hardware=s.calibration?.candidate?.hardware;
      if(!await sh.send('calibration.'+args.op,data,node))return;
      sh.overlay=null;sh.closeModal(false);this.active=false;this.result='已切换，请重新核实位置并归零。';
    }else if(action==='calibration.prepare'){
      const {hardware,ruler_id,method,pitch_um}=this.form;
      if(!await sh.send(action,{hardware,ruler_id,method,pitch_um:method==='texture'?null:Number(pitch_um)},node))return;
      this.active=true;this.page=2;
    }else if(action==='calibration.capture'){
      await sh.send(action,args,node);
    }else if(action==='calibration.approve'){
      await sh.send(action,{...args,operator:this.form.operator,confirm:true},node);
    }else if(['scan.focus','arm','zero','camera.open','camera.restart','disarm'].includes(action)){
      if(await sh.send(action,action==='scan.focus'?{calibration:true}:args,node)){
        this.touched=true;
        if(action==='scan.focus')this.active=true;
      }
    }else return;
    this.render();
  }
}
