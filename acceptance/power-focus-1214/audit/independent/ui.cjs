const path=require('node:path'),fs=require('node:fs'),os=require('node:os');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'C:/Users/ASUS/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const output=path.join(__dirname,'out'),web=path.join(__dirname,'src','webui');
const tmp=fs.mkdtempSync(path.join(output,'chrome-'));process.env.TMP=process.env.TEMP=tmp;
const rows=[],errors=[],unhandled=[];
const base={protocol:'mcv-web-v1',mode:'real',session:'isolated',revision:1,phase:'live',step:-1,frame:null,evidence:'mock',camera:true,stopped:false,armed:true,arm_mode:'session',arm_scope:null,arm_idle_remaining_s:535,position:{known:true,x_steps:1103,y_steps:-1010,z_steps:130,reference_epoch:'epo'},z_limit_fitted:{up:true,down:false},z_limits:{up:false},z_soft_limit:{enabled:true,ready:true,remaining_steps:113,max_down_steps:113,floor_steps:17,reason:''},motor_power_required:true,motor_power:true,motor_power_reason:'',logs:[],busy:false,confirmation:null,targets:[],rounds:[],adjustment:null,treatment:null,workflow:null,panorama:null,scan_focus:null,scan:null,recheck:null,light:{available:true,percent:42,enabled:true},dataset:{group:null},capture:{},focus_requirements:{},steps_per_mm:320,z_steps_per_mm:1000,max_steps:20000};
function save(){fs.writeFileSync(path.join(output,'ui.json'),JSON.stringify({rows,errors,unhandled},null,2)+'\n');}
function check(name,pass,observed){rows.push({name,pass:!!pass,observed});console.log(name,!!pass);save();}
(async()=>{
const browser=await chromium.launch({headless:true,executablePath:process.env.BROWSER_EXE||'C:/Program Files/Google/Chrome/Application/chrome.exe',args:['--disable-background-networking','--disable-gpu','--disable-sync','--disable-component-update','--disable-default-apps','--disable-breakpad','--no-first-run','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND','--use-fake-device-for-media-stream','--disable-features=WebUSB,WebBluetooth,WebSerial']});
try{
for(const [width,height] of [[800,480],[1920,1080]]){
const c=await browser.newContext({viewport:{width,height},offline:true,serviceWorkers:'block',hasTouch:true});
await c.route('**/*',async route=>{
  const url=new URL(route.request().url()),name=url.pathname.slice(1)||'index.html';
  if(url.hostname!=='audit.invalid'||!/^[A-Za-z0-9._-]+\.(css|js|html)$/.test(name)||!fs.existsSync(path.join(web,name))){
    if(name!=='favicon.ico')unhandled.push(name);return route.abort();
  }
  if(name==='xy-scale-constants.js'){
    const src=fs.readFileSync(path.join(web,'..','demo','xy_scale.py'),'utf8');
    const xy=src.match(/^STEPS_PER_MM\s*=\s*([0-9.]+)/m)[1],z=src.match(/^Z_STEPS_PER_MM\s*=\s*([0-9.]+)/m)[1];
    return route.fulfill({contentType:'text/javascript',body:'export const DEFAULT_XY_STEPS_PER_MM='+xy+'; export const Z_STEPS_PER_MM='+z+';'});
  }
  return route.fulfill({path:path.join(web,name)});
});
const p=await c.newPage();p.setDefaultTimeout(5000);
p.on('pageerror',e=>{errors.push(e.message);console.error(e.message);save();});
await p.addInitScript(initial=>{
window.__sim=initial;window.__bus=[];
window.EventSource=class {addEventListener(){} close(){}};
window.fetch=async (url,opt)=>{
 if(url==='/api/state')return new Response(JSON.stringify(__sim));
 if(url==='/api/intents'){const payload=JSON.parse(opt.body);__bus.push({intent:payload.intent,args:payload.args});return new Response(JSON.stringify({accepted:true}));}
 throw Error('Unexpected call '+url);
};
for(const key of ['serial','usb','bluetooth','mediaDevices','hid'])Object.defineProperty(navigator,key,{get(){throw Error('Disabled device '+key);}});
},base);
await p.goto('https://audit.invalid/index.html#jog');
await p.waitForSelector('.manual-control .jog-console-lower');
const update=diff=>p.evaluate(diff=>{Object.assign(__sim,diff);__sim.revision++;document.querySelector('mcv-shell').accept(structuredClone(__sim));},diff);
const measure=()=>p.evaluate(()=>{
 const page=document.querySelector('.manual-control'),buttons=[...page.querySelectorAll('[data-action="jog.direction"]')];
 const boxes=buttons.map(n=>{const r=n.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height,disabled:n.disabled};});
 const overlap=boxes.some((a,i)=>boxes.some((b,j)=>i!==j&&a.x<b.x+b.w&&a.x+a.w>b.x&&a.y<b.y+b.h&&a.y+a.h>b.y));
 const text=page.innerText;
 return {width:innerWidth,height:innerHeight,w:document.documentElement.scrollWidth,h:document.documentElement.scrollHeight,blocked:buttons.filter(e=>e.disabled).length,dirs:buttons.length,minHit:Math.min(...boxes.flatMap(e=>[e.h,e.w])),overlap,power:(text.match(/电机电源/g)||[]).length,upper:(text.match(/Z 上限位/g)||[]).length,lower:(text.match(/Z 下限位/g)||[]).length,xy:/[XY] 限位/.test(text),lowerDisabled:page.querySelector('.jog-console-lower').disabled,lowerTitle:page.querySelector('.jog-console-lower').title,reason:page.querySelector('[data-manual-reason]').innerText,signal:page.querySelector('[data-no-signal]')?.innerText,light:page.querySelector('#manual-light-range').value,limits:page.querySelector('[data-z-limit-indicators]').innerText,powerText:page.querySelector('[data-motor-power]').textContent,overflow:[...page.querySelectorAll('[data-readings],[data-arm-status],[data-manual-reason],[data-motor-power],[data-z-limit-indicators],.manual-control-heading,.manual-direction-grid,.manual-foot')].filter(n=>n.scrollWidth>n.clientWidth+1||n.scrollHeight>n.clientHeight+1).map(n=>n.className||n.outerHTML.slice(0,44))};
});
await p.waitForTimeout(300);
let m=await measure();
check(width+'-page',m.dirs===6&&m.blocked===0&&m.w<=width&&m.h<=height&&m.minHit>=44&&!m.overlap&&!m.overflow.length&&m.upper===1&&m.lower===1&&m.power===1&&!m.xy&&m.limits.includes('软件限位保护中')&&m.signal.includes('无信号'),m);
await p.screenshot({path:path.join(output,'manual-'+width+'.png')});
await p.locator('[data-gears] button').nth(3).click();
m=await measure();check(width+'-cap-margin',m.lowerDisabled&&m.reason.includes('113')&&m.reason.includes('单次')&&!m.overflow.length,m);
await p.locator('[data-gears] button').nth(0).click();
await update({motor_power:false});m=await measure();check(width+'-off',m.powerText==='电机电源未接通'&&m.blocked===6&&!m.overflow.length,m);
await update({motor_power:null});m=await measure();check(width+'-unknown',m.powerText==='电机电源未知'&&m.blocked===6,m);
await update({motor_power:true,z_limits:{up:true}});m=await measure();check(width+'-upper',m.lowerDisabled&&m.blocked===2&&m.limits.includes('已触发'),m);
await update({z_limits:{up:false},z_soft_limit:{enabled:true,ready:false,remaining_steps:0,max_down_steps:113,floor_steps:17,reason:'当前低于软件下界 17 步，请核对零点和配置；下行余量0 步'},position:{known:true,x_steps:0,y_steps:0,z_steps:0,reference_epoch:'epo'}});m=await measure();
check(width+'-below-floor',m.lowerDisabled&&m.reason.includes('0 步')&&m.reason.includes('软件下界')&&!m.overflow.length,m);
await p.screenshot({path:path.join(output,'floor-'+width+'.png')});
await update({position:base.position,z_soft_limit:base.z_soft_limit});
const pad=p.locator('[data-manual-camera]'),rect=await pad.boundingBox();
const x=rect.x+rect.width*.23,y=rect.y+rect.height*.22;
await p.touchscreen.tap(x,y);await p.touchscreen.tap(x+14,y+3);await p.waitForSelector('[data-live-dialog]');
const modal=await p.locator('[data-live-dialog]').evaluate(el=>({buttons:[...el.querySelectorAll('button')].map(e=>e.textContent),actions:el.querySelectorAll('[data-action]').length,absent:el.querySelector('[data-live-signal]').textContent,photoDisabled:el.querySelector('[data-live-capture]').disabled,light:el.querySelector('input').value}));
check(width+'-fullscreen',modal.actions===0&&modal.buttons.join(',')==='退出,拍照'&&modal.absent.includes('无信号')&&modal.photoDisabled&&modal.light==='42',modal);
await update({motor_power:false,armed:false});
const alert=await p.evaluate(()=>({open:!!document.querySelector('[data-live-dialog]'),msg:document.querySelector('#toast').innerText,requests:window.__bus}));
check(width+'-full-power-interrupt',!alert.open&&alert.msg.includes('电机电源')&&!alert.requests.some(q=>['jog','arm','detect'].includes(q.intent)),alert);
const legacy=await p.evaluate(async()=>{let mod=await import('./six-step.js');let s=window.__sim;let old={...s,workflow:{order:'legacy'}};let current={...s,scan_focus:{status:'skipped',z_steps:130,reference_epoch:'epo',xy_target_steps:[1103,-1010]}};return [mod.steps(s).includes('当前第 1 步，自动对焦'),mod.steps(old).includes('当前第 1 步，扫描全图'),mod.stepOf(current),mod.stepOf({...current,position:{...s.position,z_steps:129}})];});
check(width+'-order',legacy.join(',')==='true,true,2,1',legacy);
await c.close();
}
}finally{await browser.close();save();}
if(rows.some(r=>!r.pass)||errors.length||unhandled.length)process.exitCode=1;
})().catch(e=>{console.error(e);save();process.exitCode=2;});
