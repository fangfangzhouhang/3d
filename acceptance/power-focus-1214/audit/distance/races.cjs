const path=require('node:path'),fs=require('node:fs'),os=require('node:os');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'C:/Users/ASUS/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const output=path.join(__dirname,'out'),web=path.join(__dirname,'src','webui');
const tmp=fs.mkdtempSync(path.join(output,'chrome-'));process.env.TMP=process.env.TEMP=tmp;
const rows=[],errors=[],unhandled=[];
const base={protocol:'mcv-web-v1',mode:'real',session:'isolated',revision:1,phase:'live',step:-1,frame:null,evidence:'mock',camera:true,stopped:false,armed:true,arm_mode:'session',arm_scope:null,arm_idle_remaining_s:535,position:{known:true,x_steps:1103,y_steps:-1010,z_steps:130,reference_epoch:'epo'},z_limit_fitted:{up:true,down:false},z_limits:{up:false},z_soft_limit:{enabled:true,ready:true,remaining_steps:113,max_down_steps:113,floor_steps:17,reason:''},motor_power_required:true,motor_power:true,motor_power_reason:'',logs:[],busy:false,confirmation:null,targets:[],rounds:[],adjustment:null,treatment:null,workflow:null,panorama:null,scan_focus:null,scan:null,recheck:null,light:{available:true,percent:42,enabled:true},dataset:{group:null},capture:{},focus_requirements:{},steps_per_mm:320,z_steps_per_mm:1000,max_steps:20000};
function save(){fs.writeFileSync(path.join(output,'races.json'),JSON.stringify({rows,errors,unhandled},null,2)+'\n');}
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
 if(url==='/api/intents'){const payload=JSON.parse(opt.body);__bus.push(payload);return new Response(JSON.stringify({accepted:true}));}
 throw Error('Unexpected call '+url);
};
for(const key of ['serial','usb','bluetooth','mediaDevices','hid'])Object.defineProperty(navigator,key,{get(){throw Error('Disabled device '+key);}});
},base);
await p.goto('https://audit.invalid/index.html#jog');
await p.waitForSelector('.manual-control .jog-console-lower');
const update=diff=>p.evaluate(diff=>{Object.assign(__sim,diff);__sim.revision++;document.querySelector('mcv-shell').accept(structuredClone(__sim));},diff);
await p.evaluate(()=>{
const fallback=window.fetch;
window.fetch=async(url,opt)=>{
 if(url==='/api/intents'){
  const payload=JSON.parse(opt.body);__bus.push(payload);
  return new Promise((resolve,reject)=>{window.__fail=()=>reject(Error('synthetic late disconnect'));window.__accept=()=>resolve(new Response(JSON.stringify({accepted:true})));});
 }
 return fallback(url,opt);
};
});
const move=async d=>{
 const n=await p.evaluate(()=>__bus.length);
 await p.locator('.jog-console-'+d).click();
 await p.waitForFunction(x=>__bus.length>x,n);
 return p.evaluate(()=>__bus.at(-1));
};
const result=async()=>p.locator('[data-distance-receipt]').textContent();
const receipt=(q,n=1)=>[{knob_jog:{request_id:q.request_id,requested_steps:q.args.steps,actual_steps:n,outcome:n===q.args.steps?'full':'clipped'}}];
await p.locator('[data-gears] button').nth(0).click();
let q=await move('up');
await update({logs:receipt(q)});await p.evaluate(()=>__fail());await p.waitForTimeout(80);
let r=await result();check(width+'-sse-before-http-failure',r.includes('Y+')&&r.includes('3.125 μm'),r);
await update({logs:[{knob_jog:{request_id:q.request_id,requested_steps:1,actual_steps:null,outcome:'rejected'}}]});
r=await result();check(width+'-duplicate-ignored',r.includes('Y+')&&r.includes('3.125 μm'),r);
q=await move('lower');await update({session:'different',revision:11,logs:[]});await p.evaluate(()=>__accept());await update({logs:receipt(q)});
r=await result();check(width+'-new-session-old-receipt',!r,r);
await p.locator('[data-gears] button').nth(4).click();
r=await p.locator('.manual-distances').innerText();check(width+'-nominal-max',r.includes('20 mm')&&r.includes('6.4 mm'),r);
await c.close();
}
}finally{await browser.close();save();}
if(rows.some(r=>!r.pass)||errors.length||unhandled.length)process.exitCode=1;
})().catch(e=>{console.error(e);save();process.exitCode=2;});
