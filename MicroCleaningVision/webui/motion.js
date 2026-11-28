// Presentation only: these helpers never derive device values or send intents.
const defaults={micro:120,short:220,long:420};
export function motionDuration(name='long'){
  const raw=typeof getComputedStyle==='function'&&globalThis.document?.documentElement
    ?getComputedStyle(document.documentElement).getPropertyValue('--dur-'+name).trim():'';
  const value=parseFloat(raw);
  return Number.isFinite(value)?value*(raw.endsWith('ms')?1:1000):(defaults[name]||defaults.long);
}
export const reducedMotion=()=>!!globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
const motionEasing=direction=>typeof getComputedStyle==='function'&&globalThis.document?.documentElement
  ?getComputedStyle(document.documentElement).getPropertyValue('--ease-'+direction).trim()||'ease-'+(direction==='enter'?'out':'in')
  :'ease-'+(direction==='enter'?'out':'in');
const numberAnimations=new WeakMap();
const readValue=el=>{
  let text=String(el.textContent),d=el.dataset||{};
  if(d.rollPrefix&&text.startsWith(d.rollPrefix))text=text.slice(d.rollPrefix.length);
  if(d.rollSuffix&&text.endsWith(d.rollSuffix))text=text.slice(0,-d.rollSuffix.length);
  const numeric=text.match(/[+-]?[\d,]+(?:\.\d+)?/);
  return numeric?Number(numeric[0].replace(/,/g,'')):Number(d.rollValue);
};
function renderNumber(el,value){
  const d=el.dataset||{},decimals=Number(d.rollDecimals||0);
  const number=d.rollGrouped==='true'
    ?value.toLocaleString(undefined,{minimumFractionDigits:decimals,maximumFractionDigits:decimals})
    :value.toFixed(decimals);
  return (d.rollPrefix||'')+(d.rollSigned==='true'&&value>0?'+':'')+number+(d.rollSuffix||'');
}
export function rollNumber(el,from,to,dur=motionDuration('long')*5/3){
  numberAnimations.get(el)?.();
  const exact=el.textContent;
  if(!Number.isFinite(from)||!Number.isFinite(to)||from===to)return ()=>{};
  if(reducedMotion()){
    // Reduced motion presents the exact authoritative value immediately, then fades it.
    el.animate?.([{opacity:0},{opacity:1}],{duration:motionDuration('micro')*1.25,easing:motionEasing('enter')});
    return ()=>{};
  }
  if(typeof requestAnimationFrame!=='function')return ()=>{};
  let frame,stopped=false,start;
  const cancel=()=>{stopped=true;if(frame!==undefined)cancelAnimationFrame(frame);numberAnimations.delete(el);el.classList?.remove('d6-rolling')};
  numberAnimations.set(el,cancel);
  el.classList?.add('d6-rolling');
  const tick=time=>{
    if(stopped)return;
    if(start===undefined)start=time;
    const progress=Math.min(1,Math.max(0,(time-start)/dur));
    const value=from+(to-from)*(1-Math.pow(1-progress,3));
    el.textContent=progress===1?exact:renderNumber(el,value);
    if(progress<1)frame=requestAnimationFrame(tick);
    else{numberAnimations.delete(el);el.classList?.remove('d6-rolling')}
  };
  frame=requestAnimationFrame(tick);
  return cancel;
}
export function snapshotNumbers(root){
  return new Map([...(root?.querySelectorAll?.('[data-roll-key][data-roll-value]')||[])]
    .map(el=>[el.dataset.rollKey,readValue(el)]));
}
export function stopNumberAnimations(root){
  for(const el of root?.querySelectorAll?.('[data-roll-key][data-roll-value]')||[])numberAnimations.get(el)?.();
}
export function animateNumbers(root,previous=new Map()){
  const current=new Map();
  for(const el of root?.querySelectorAll?.('[data-roll-key][data-roll-value]')||[]){
    const key=el.dataset.rollKey,to=Number(el.dataset.rollValue),from=previous.has(key)?previous.get(key):0;
    current.set(key,to);
    const requested=el.dataset.rollDuration;
    const duration=requested==='--dur-recheck'?motionDuration('long')*5/3:
      requested==='--dur-number'?motionDuration('long')*20/21:Number(requested)||motionDuration('long')*20/21;
    if(from!==to)rollNumber(el,from,to,duration);
  }
  return current;
}
const holdAnimations=new WeakMap();
export function decorateHoldTargets(root){
  for(const target of root?.querySelectorAll?.('[data-logo]')||[]){
    if(target.querySelector('.d6-hold-ring'))continue;
    target.insertAdjacentHTML('beforeend','<svg class="d6-hold-ring" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><circle cx="50" cy="50" r="50" pathLength="1" vector-effect="non-scaling-stroke"></circle></svg>');
  }
}
export function startHoldVisual(target,elapsed=0){
  if(!target)return;
  holdAnimations.get(target)?.cancel();holdAnimations.delete(target);
  target.classList?.remove('d6-hold-return');
  const circle=target.querySelector?.('.d6-hold-ring circle');
  // Restart only the visual; the shell remains the owner of its original 4 second timer.
  if(circle){circle.style.strokeDashoffset='1';circle.style.animationDelay=-Math.max(0,elapsed)+'ms';void circle.getBoundingClientRect();}
  target.classList?.add('d6-holding');
}
export function stopHoldVisual(target){
  if(!target?.classList?.contains('d6-holding'))return;
  const circle=target.querySelector?.('.d6-hold-ring circle');
  const offset=circle&&typeof getComputedStyle==='function'?getComputedStyle(circle).strokeDashoffset:'1';
  target.classList?.remove('d6-holding');
  if(!circle)return;
  target.classList.add('d6-hold-return');
  if(reducedMotion()){
    const animation=circle.animate?.([{opacity:1},{opacity:0}],{duration:motionDuration('micro')*1.25,easing:motionEasing('exit')});
    animation?.finished.then(()=>target.classList.remove('d6-hold-return')).catch(()=>{});
    return;
  }
  const animation=circle.animate?.([{strokeDashoffset:offset,opacity:1},{strokeDashoffset:'1',opacity:0}],
    {duration:motionDuration('long')*200/21*.65,easing:motionEasing('exit')});
  if(animation){holdAnimations.set(target,animation);animation.finished.then(()=>{holdAnimations.delete(target);target.classList.remove('d6-hold-return')}).catch(()=>{})}
  else target.classList.remove('d6-hold-return');
}
export function setPendingButton(button,pending){
  if(!button)return;
  const tracked=Object.prototype.hasOwnProperty.call(button.dataset,'d6WasDisabled');
  if(!pending&&!tracked)return;
  button.classList?.toggle('d6-loading',pending);
  if(pending){
    if(!tracked)button.dataset.d6WasDisabled=String(!!button.disabled);
    button.disabled=true;button.setAttribute('aria-busy','true');
    if(!button.querySelector('.d6-spinner'))button.insertAdjacentHTML('beforeend','<span class="d6-spinner" aria-hidden="true"></span>');
  }else{
    button.disabled=button.dataset.d6WasDisabled==='true';button.removeAttribute('aria-busy');
    button.querySelector('.d6-spinner')?.remove();delete button.dataset.d6WasDisabled;
  }
}
export function closeOverlay(host,onClosed=()=>{}){
  const overlay=host?.querySelector?.('.overlay');
  if(!overlay){onClosed();return}
  if(overlay.classList.contains('d6-closing'))return;
  overlay.classList.add('d6-closing');
  const done=()=>{
    clearTimeout(timer);overlay.removeEventListener('animationend',finished);
    if(overlay.parentNode===host){overlay.remove();onClosed()}
  };
  const finished=event=>{if(event.target===overlay)done()};
  const timer=setTimeout(done,reducedMotion()?motionDuration('micro')*1.25:motionDuration('long')*.65);
  overlay.addEventListener('animationend',finished);
}
export function createStepRepeater(step,clock={}){
  const schedule=clock.setTimeout||globalThis.setTimeout,cancel=clock.clearTimeout||globalThis.clearTimeout;
  let timer,held=false,suppress=false,inFlight=false,generation=0;
  function stop(){held=false;generation++;if(timer!==undefined)cancel(timer);timer=undefined}
  function run(args,id){
    if(!held||id!==generation||inFlight)return;
    try{
      const result=step(args);
      if(result===false){stop();return}
      if(result?.then){inFlight=true;Promise.resolve(result).then(value=>{if(value===false&&id===generation)stop()},()=>{if(id===generation)stop()}).finally(()=>{inFlight=false})}
    }catch{stop()}
  }
  function repeat(args,id){
    if(!held||id!==generation)return;
    run(args,id);
    if(held&&id===generation)timer=schedule(()=>repeat(args,id),motionDuration('micro')*.75);
  }
  return {
    start(args){stop();held=true;suppress=true;const id=generation;run(args,id);if(held)timer=schedule(()=>repeat(args,id),motionDuration('long')*20/21)},
    stop,
    consumeClick(){const value=suppress;suppress=false;return value},
    dispose(){stop();suppress=false},
  };
}
