const fs=require('fs'),path=require('path'),cp=require('child_process'),assert=require('assert/strict');
const {chromium}=require(path.join(require('node:os').homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
const dir=path.resolve(process.argv[2]);fs.mkdirSync(dir);
const file=n=>path.join(dir,n),log=(kind,obj={})=>fs.appendFileSync(file('events.jsonl'),JSON.stringify({at:Date.now(),kind,...obj})+'\n');
const nap=n=>new Promise(r=>setTimeout(r,n));let p,browser,server,url;
const act=(a)=>p.locator('[data-action="'+a+'"]:visible').first(),button=n=>p.getByRole('button',{name:n,exact:true}).first();
async function tap(a){let el=typeof a==='string'?act(a):a;await el.tap();await nap(90)}
async function state(){return p.evaluate(async()=>{let s=await (await fetch('/api/state')).json();return {mode:s.mode,phase:s.phase,session:s.session,armed:s.armed,scope:s.arm_scope,idle:s.arm_idle_remaining_s,busy:s.busy,c:s.confirmation,stopped:s.stopped,error:s.error,pos:s.position,stage:s.workflow?.stage,step:s.workflow?.page,scan:s.scan?.status,tiles:s.panorama?.frame_count,selected:s.selected,targets:s.targets,focus:s.focus_requirements,adjust:s.adjustment,visits:s.workflow?.visits,report:s.workflow?.report}})}
async function until(fn,limit=8000){let start=Date.now();while(Date.now()-start<limit){let s=await state();if(fn(s))return s;await nap(65)}throw Error('timeout: '+fn.toString())}
async function status(){return p.evaluate(()=>{let el=document.querySelector('[data-arm-status]'),r=el?.getBoundingClientRect();return {step:document.querySelector('.step-count')?.innerText,label:el?.innerText,visible:!!(el&&el.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})&&r.width&&r.height&&r.top>=0&&r.bottom<=innerHeight&&r.left>=0&&r.right<=innerWidth),rect:r?.toJSON()}})}
async function shot(name){await nap(180);const s=await state(),ui=await status();log('checkpoint',{name,s,ui});console.log(name,s.phase,s.stage,s.armed,ui.label);await p.screenshot({path:file(name+'.png')})}
async function dialogs(label,pause=false){
 let start=Date.now(),i=0,prev=null;
 while(Date.now()-start<105000){
  let s=await state();
  if(s.c&&prev!==s.c.id){
   let loc=p.locator('mcv-confirm .primary:visible');await loc.waitFor();const t=Date.now(),id=s.c.id;prev=id;
   let ui=await status(),remaining=s.c.expires_at*1000-t;
   if(pause&&!i){await shot('delay-start');await nap(16000);let delayed=await state();assert.equal(delayed.c?.id,id);await shot('delay-over15');assert(await loc.isEnabled());}
   let ms=Date.now()-t;log('confirm',{label,id,ms,remaining,ui,sentAt:Date.now(),kindOfRequest:s.c.kind,lines:s.c.lines,armed:s.armed,scope:s.scope,remainingAtTap:s.c.expires_at*1000-Date.now()});
   await loc.tap();i++;await nap(34);continue;
  }
  if(!s.busy&&!s.c&&i){log('settled',{label,i,s});console.log(label,i,s.error);return s}
  if(!s.busy&&!s.c&&!i&&Date.now()-start>1800)throw Error('no dialog '+label);
  await nap(40)
 }throw Error('too slow '+label)
}
async function post(intent,args){return p.evaluate(async({intent,args})=>{let s=await(await fetch('/api/state')).json();let r=await fetch('/api/intents',{method:'POST',headers:{'Content-Type':'application/json','X-MCV-Token':s.csrf_token},body:JSON.stringify({protocol:'mcv-web-v1',request_id:crypto.randomUUID(),intent,args})});let body=await r.json();return {status:r.status,code:body.error,message:body.message}}, {intent,args})}
async function main(){
 server=cp.spawn('python',['-B','runner.py','--data',file('data')],{windowsHide:true,stdio:['ignore','pipe','pipe']});
 server.stderr.on('data',x=>fs.appendFileSync(file('bridge.log'),x));url=await new Promise((resolve,reject)=>{server.once('exit',()=>reject(Error('bridge exited')));server.stdout.once('data',x=>resolve(JSON.parse(x.toString()).url))});assert(url.startsWith('http://127.0.0.1:'));
 browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true,args:['--disable-background-networking','--disable-sync','--disable-component-update','--no-first-run','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']});
 let ctx=await browser.newContext({hasTouch:true,viewport:{width:1280,height:800},serviceWorkers:'block',acceptDownloads:false});
 await ctx.route('**/*',r=>r.request().url().startsWith(url)?r.continue():r.abort());p=await ctx.newPage();p.setDefaultTimeout(4500);
 p.on('pageerror',e=>log('js-error',{error:String(e)}));p.on('response',r=>{if(r.url().endsWith('/api/intents')){let {intent,args}=r.request().postDataJSON();log('response',{status:r.status(),intent,args})}});
 await p.goto(url);await tap('flow.nav');await tap('camera.open');await until(s=>s.phase==='live');await tap('zero');await dialogs('zero');await tap('arm');await until(s=>s.armed&&s.scope==='workflow');await shot('01-armed');
 await tap('detect');
 if(process.argv[3]==='revoke'){
  let s=await until(s=>s.c?.kind==='motion');await shot('pending');let writes=()=>fs.existsSync(file('data/writes.jsonl'))?fs.readFileSync(file('data/writes.jsonl'),'utf8').trim().split('\n').length:0;
  let before=writes(),d=await post('disarm',{}),stale=await post('confirm',{id:s.c.id,answer:true}),done=await until(s=>!s.busy&&!s.armed&&!s.c);await nap(1550);let after=writes();log('revocation',{id:s.c.id,before,after,d,stale,done});await shot('revoked');assert.equal(before,after);assert.equal(d.status,200);assert(stale.status>=400);return
 }
 let scanned=await dialogs('scan',true);assert(scanned.tiles>1);await shot('01-scanned');
 if(scanned.step!==2)await tap(button('在原图标点 →'));await tap('panorama.mark-toggle');await tap(button('矩形'));let canvas=p.locator('[data-editor-canvas]');await nap(350);let box=await canvas.boundingBox();
 await p.mouse.move(box.x+box.width*.46,box.y+box.height*.46);await p.mouse.down();await p.mouse.move(box.x+box.width*.54,box.y+box.height*.54,{steps:8});await p.mouse.up();await tap(p.locator('[data-editor-action=save]'));await until(s=>s.targets?.length===1);await shot('02-marked');
 await tap(button('去对焦 →'));await shot('03-before');for(let n=0;n<8&&!(await state()).focus.z_window_ready;n++){await tap(button('Z+500'));await dialogs('coarse')};
 await tap('target.focus');let focused=await dialogs('focus');assert(focused.targets[0].Z_focus!=null);await shot('03-focused');await tap(button('检查微调 →'));await tap('adjust.enter');await shot('04-adjust');await tap('slide.open');
 let track=p.locator('.slide-axis-track[data-axis=x]');await track.waitFor();await nap(300);let rect=await track.boundingBox();await track.tap({position:{x:rect.width*.53,y:rect.height/2}});await shot('04-preview');await tap(p.locator('[data-slide-local=submit]'));await dialogs('adjust');await tap('slide.close');await tap('adjust.next');await shot('04-correction');await tap('adjust.commit');await until(s=>!!s.targets[0]?.manual_adjustments?.length);await shot('04-adjusted');await tap(button('去复检 →'));await shot('05-before');
 await tap(button('手动点动'));await p.locator('[data-direction-fold] summary').tap();await tap(p.locator('[data-xy-directions] button:enabled').first());await until(s=>!s.busy&&!s.c&&s.pos.y_steps!==focused.pos.y_steps);await shot('05-away');await tap('tool.back');await tap('workflow.visit');let visited=await dialogs('return');assert(visited.visits.at(-1).arrived);await shot('05-visited');await tap('workflow.finish');let done=await until(s=>s.stage==='done'&&!s.armed);await shot('06-report');assert(done.report?.links?.json);
 for(let ext of ['json','html']){let href=done.report.links[ext];assert(href.startsWith('/workflow-runs/'));const res=await fetch(new URL(href,url));assert.equal(res.status,200);const buf=Buffer.from(await res.arrayBuffer());fs.writeFileSync(file('fetched.'+ext),buf)}
}
main().then(()=>log('completed')).catch(async e=>{console.error(e);log('failure',{error:String(e)});if(p){console.error((await p.locator('body').innerText()).slice(-1000));await shot('failure')}process.exitCode=1}).finally(async()=>{await browser?.close();server?.kill()});
