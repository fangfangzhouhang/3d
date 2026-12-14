const path=require('node:path'),fs=require('node:fs'),os=require('node:os');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'C:/Users/ASUS/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const output=path.join(__dirname,'out'),web=path.join(__dirname,'src','webui');
const tmp=fs.mkdtempSync(path.join(output,'chrome-'));process.env.TMP=process.env.TEMP=tmp;
const rows=[],errors=[],unhandled=[];
const base={protocol:'mcv-web-v1',mode:'real',session:'isolated',revision:1,phase:'live',step:-1,frame:null,evidence:'mock',camera:true,stopped:false,armed:true,arm_mode:'session',arm_scope:null,arm_idle_remaining_s:535,position:{known:true,x_steps:1103,y_steps:-1010,z_steps:130,reference_epoch:'epo'},z_limit_fitted:{up:true,down:false},z_limits:{up:false},z_soft_limit:{enabled:true,ready:true,remaining_steps:113,max_down_steps:113,floor_steps:17,reason:''},motor_power_required:true,motor_power:true,motor_power_reason:'',logs:[],busy:false,confirmation:null,targets:[],rounds:[],adjustment:null,treatment:null,workflow:null,panorama:null,scan_focus:null,scan:null,recheck:null,light:{available:true,percent:42,enabled:true},dataset:{group:null},capture:{},focus_requirements:{},steps_per_mm:320,z_steps_per_mm:1000,max_steps:20000};
function save(){fs.writeFileSync(path.join(output,'distance-ui.json'),JSON.stringify({rows,errors,unhandled},null,2)+'\n');}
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
const bridge=JSON.parse(fs.readFileSync(path.join(output,'distance-bridge.json'),'utf8'));
const gear=async i=>{await p.locator('[data-gears] button').nth(i).click()};
const jog=async dir=>{const old=await p.evaluate(()=>__bus.length);await p.locator('.jog-console-'+dir).click();await p.waitForFunction(n=>__bus.length===n+1,old);return p.evaluate(()=>__bus.at(-1))};
const current=()=>p.evaluate(()=>{
 const t=q=>document.querySelector(q).textContent;
 const el=document.querySelector('.manual-control'),text=el.innerText;
 const nodes=[...el.querySelectorAll('button[data-action="jog.direction"],.manual-foot button:not([hidden]),.manual-distances b,[data-distance-receipt],.manual-control-heading button')].filter(n=>n.offsetWidth>0);
 const boxes=nodes.map(n=>n.getBoundingClientRect());
 const detail=boxes.filter(a=>a.height>0&&a.width>0);
 const overlap=detail.some((a,i)=>detail.some((b,j)=>i<j&&Math.min(a.right,b.right)-Math.max(a.left,b.left)>1&&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>1));
 const extended=nodes.filter(n=>n.scrollWidth>n.clientWidth+1||n.scrollHeight>n.clientHeight+1).map(n=>({text:n.textContent,w:n.scrollWidth-n.clientWidth,h:n.scrollHeight-n.clientHeight,x:getComputedStyle(n).overflowX,y:getComputedStyle(n).overflowY}));
 const overflow=extended.some(el=>(el.w>1&&el.x!=='visible')||(el.h>1&&el.y!=='visible'));
 const pageOk=document.documentElement.scrollWidth<=innerWidth&&document.documentElement.scrollHeight<=innerHeight&&boxes.every(b=>b.bottom<=innerHeight+1&&b.right<=innerWidth+1&&b.x>=-1&&b.y>=-1);
 return {xy:t('[data-distance-xy]'),z:t('[data-distance-z]'),receipt:t('[data-distance-receipt]'),label:el.querySelector('.manual-distances').innerText,xyWarning:/配置无效|名义|标定异常/.test(text),lower:el.querySelector('.jog-console-lower').disabled,blocked:el.querySelectorAll('[data-action="jog.direction"]:disabled').length,pageOk,overlap,overflow,extended};
});
const inject=async (req,receipt,diff={})=>update({...diff,logs:[{knob_jog:{...receipt,request_id:req.request_id}}]});
const layout=s=>s.pageOk&&!s.overlap&&!s.overflow;
await p.waitForTimeout(260);
await update({steps_per_mm:512});
const expected=[['1.95313 μm','1 μm'],['19.5313 μm','10 μm'],['195.313 μm','100 μm'],['1.95313 mm','1 mm'],['12.5 mm','6.4 mm']];
for(let i=0;i<5;i++){
 await gear(i);const s=await current();
 check(width+'-gear'+i,layout(s)&&s.xy.endsWith(expected[i][0])&&s.z.endsWith(expected[i][1])&&s.label.includes('预估')&&s.lower===(i>=3),s);
}
await gear(0);let q=await jog('right');
let s=await current();check(width+'-pending',s.receipt.includes('等待回执')&&!s.receipt.includes('μm')&&q.args.steps===1&&q.args.dx===1,s);
await inject({request_id:'alien'},bridge['512'].rows[0].reply);s=await current();check(width+'-unrelated-reply',s.receipt.includes('等待回执'),s);
await inject(q,bridge['512'].rows[0].reply,{steps_per_mm:400});s=await current();check(width+'-frozen-xy',s.xy.endsWith('2.5 μm')&&s.receipt.includes('X+')&&s.receipt.includes('1.95313 μm')&&layout(s),s);
await gear(4);s=await current();check(width+'-gear-keeps-receipt',s.xy.endsWith('16 mm')&&s.receipt.includes('1.95313 μm')&&layout(s),s);
await gear(1);q=await jog('raise');await inject(q,bridge['512'].rows[3].reply,{position:{...base.position,z_steps:20000}});s=await current();check(width+'-clip',s.receipt.includes('Z+')&&s.receipt.includes('削边')&&s.receipt.includes('3 步')&&s.receipt.includes('3 μm')&&!s.receipt.includes('10 μm')&&layout(s),s);await p.screenshot({path:path.join(output,'clipped-'+width+'.png')});
await update({position:base.position});q=await jog('raise');await inject(q,bridge['512'].rows[4].reply);s=await current();check(width+'-edge',s.receipt.includes('未执行')&&!s.receipt.includes('≈'),s);
q=await jog('lower');await inject(q,{requested_steps:10,actual_steps:9,outcome:'full'});s=await current();check(width+'-bad-full',s.receipt.includes('未确认')&&!s.receipt.includes('≈'),s);
q=await jog('left');await inject(q,{requested_steps:10,actual_steps:null,outcome:'rejected'});s=await current();check(width+'-rejected',s.receipt.includes('未确认')&&!s.receipt.includes('≈'),s);
q=await jog('down');await inject(q,{requested_steps:10,actual_steps:10,outcome:'full'});s=await current();check(width+'-negative-y',s.receipt.includes('Y−')&&s.receipt.includes('25 μm')&&layout(s),s);
await update({motor_power:false});s=await current();check(width+'-depower',s.receipt===''&&s.blocked===6,s);
await update({motor_power:true,z_limits:{up:true}});s=await current();check(width+'-limit',s.blocked===2&&s.lower,s);
await update({z_limits:{up:false},steps_per_mm:null,z_steps_per_mm:0});s=await current();check(width+'-invalid-state',s.xy.includes('—')&&s.z.includes('—'),s);
await update({steps_per_mm:bridge['0'].steps_per_mm,z_steps_per_mm:bridge['0'].z_steps_per_mm,xy_scale_warning:bridge['0'].xy_scale_warning});s=await current();check(width+'-fallback-visible',s.xy.includes('—')||s.xyWarning,s);
await p.screenshot({path:path.join(output,'fallback-'+width+'.png')});
await c.close();
}
}finally{await browser.close();save();}
if(rows.some(r=>!r.pass)||errors.length||unhandled.length)process.exitCode=1;
})().catch(e=>{console.error(e);save();process.exitCode=2;});
