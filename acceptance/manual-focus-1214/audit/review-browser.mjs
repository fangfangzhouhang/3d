import {createRequire} from 'node:module';
import {readFile,writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {DEFAULT_XY_STEPS_PER_MM, Z_STEPS_PER_MM} from './MicroCleaningVision/webui/xy-scale-constants.js';
const {chromium}=createRequire(import.meta.url)(process.env.MCV_PLAYWRIGHT_PATH);
const browser=await chromium.launch({headless:true,executablePath:process.env.MCV_QA_BROWSER,args:['--disable-background-networking','--disable-gpu','--host-resolver-rules=MAP * ~NOTFOUND']});
const out=[];
try {
for(const width of [800,1920]){
const height=width===800?480:1080;
const context=await browser.newContext({viewport:{width,height},hasTouch:true,locale:'zh-CN',deviceScaleFactor:1,serviceWorkers:'block'});
const page=await context.newPage(); page.setDefaultTimeout(5000);
const m={width,height,errors:[],posts:[],blocked:[]}; out.push(m);
page.on('pageerror',e=>m.errors.push(String(e)));
const png=await page.evaluate(()=>{const c=document.createElement('canvas');c.width=450;c.height=300;const x=c.getContext('2d');x.fillStyle='#28353a';x.fillRect(0,0,c.width,c.height);x.fillStyle='#efefef';x.font='24px sans-serif';x.fillText('离线审核 · 非实拍',106,151);return c.toDataURL()});
const s={mode:'real',phase:'live',camera:true,evidence:'camera',frame:png,targets:[],logs:[],panorama:null,workflow:null,scan_focus:null,busy:false,stopped:false,revision:1,session:'audit',light:{available:true,enabled:true,percent:40,restore_percent:40},capture:{archive_enabled:false},dataset:{group:null},position:{known:true,x_steps:-29300,y_steps:29500,z_steps:13540,reference_epoch:'test'},z_limits:{up:false},armed:true,arm_scope:'',arm_mode:'session',motor_power:true,focus_requirements:{lower_limit_fitted:false,armed_session:true,z_window_ready:true,preflight_reason:'Z 下限位未装，下行尚未放行。可人工跳过对焦'}};
const origin='http://127.0.0.1:38513';
await context.route('**/*',async r=>{
 const req=r.request(),url=new URL(req.url()),k=url.pathname;
 if(url.origin===origin){
 if(k==='/api/state')return r.fulfill({json:s});
 if(k==='/api/intents'&&req.method()==='POST'){
 const {intent,args}=req.postDataJSON();m.posts.push({intent,args});
 if(intent==='light.set'){s.light.percent=args.percent;s.revision++;await new Promise(r=>setTimeout(r,450));return r.fulfill({json:{accepted:true}})}
 return r.fulfill({status:403,json:{error:'offline audit blocked'}})}
 if(k==='/xy-scale-constants.js')return r.fulfill({contentType:'text/javascript',body:'export const DEFAULT_XY_STEPS_PER_MM='+DEFAULT_XY_STEPS_PER_MM+',Z_STEPS_PER_MM='+Z_STEPS_PER_MM+';'});
 if(k==='/'||/^\/(?:[\w-]+\.(?:js|css)|assets\/(?:icons\/)?[\w.-]+\.(?:svg|webp))$/.test(k))return r.fulfill({path:join(process.cwd(),'MicroCleaningVision','webui',k==='/'?'index.html':k.slice(1))});
 if(k==='/favicon.ico')return r.fulfill({status:204})}
 m.blocked.push(k);return r.abort('blockedbyclient');
});
await context.addInitScript(()=>{window.EventSource=class extends EventTarget{close(){}}});
const send=async patch=>{Object.assign(s,patch);s.revision++;await page.evaluate(v=>document.querySelector('mcv-shell').events.dispatchEvent(new MessageEvent('state',{data:JSON.stringify(v)})),s)};
const nav=async id=>page.evaluate(x=>document.querySelector('mcv-shell').navigate(x),id);
const cam=page.locator('[data-manual-camera]'),dialog=page.locator('[data-live-dialog]');
await page.goto(origin+'/#jog');
await page.waitForFunction(()=>!!document.querySelector('mcv-shell')?.state?.session);
await nav('jog');await cam.waitFor();await page.waitForTimeout(400);
m.layout=await page.evaluate(()=>{
 const rect=node=>{const r=node.getBoundingClientRect();return [r.x,r.y,r.width,r.height].map(Math.round)};
 const ds=[...document.querySelectorAll('.manual-control button,.manual-control [data-readings],.manual-control [data-arm-status],.manual-control [data-manual-upper], .manual-control .manual-limits span,.manual-control .light-percent')].filter(n=>n.getBoundingClientRect().width>0&&!n.closest("details:not([open]) .manual-popover"));
 const data=ds.map(n=>({label:n.textContent.trim(),rect:rect(n),overflow:n.scrollWidth>n.clientWidth+1||n.scrollHeight>n.clientHeight+1}));
 const dr=[...document.querySelectorAll('[data-action="jog.direction"]')].map(n=>rect(n));
 const intersects=(a,b)=>a[0]<b[0]+b[2]&&b[0]<a[0]+a[2]&&a[1]<b[1]+b[3]&&b[1]<a[1]+a[3];
 return {scroll:[document.documentElement.scrollWidth,document.documentElement.scrollHeight],dirs:dr,minDirectionSize:Math.min(...dr.flatMap(x=>x.slice(2))),overflow:data.filter(n=>n.overflow),overlap:data.flatMap((n,i)=>data.slice(i+1).filter(v=>intersects(n.rect,v.rect)).map(v=>[n.label,v.label])),outside:data.filter(n=>n.rect[0]<0||n.rect[1]<0||n.rect[0]+n.rect[2]>innerWidth||n.rect[1]+n.rect[3]>innerHeight)};
});
await page.screenshot({path:'manual-'+width+'.png'});
const pt=await cam.boundingBox(), x=Math.round(pt.x+pt.width/2), y=Math.round(pt.y+pt.height/2);
await page.touchscreen.tap(x,y);await page.touchscreen.tap(x+38,y);
m.farTapOpened=await dialog.isVisible();await page.waitForTimeout(420);
await page.touchscreen.tap(x,y);await page.touchscreen.tap(x+10,y+5);
await dialog.waitFor({state:'visible'});m.nearTapOpened=true;
await send({z_limits:{up:true}});await dialog.waitFor({state:'detached'});
m.limitNotice=await page.locator('#toast').innerText();await send({z_limits:{up:false}});
await send({frame:'data:image/png;base64,iVBORw0KGgoBROKEN'});
await page.waitForTimeout(140);
m.corrupt=await cam.evaluate(n=>({signalText:n.innerText,decoded:n.querySelector('img')?.naturalWidth,alt:n.querySelector('img')?.alt,hasNoSignal:!!n.querySelector('[data-no-signal]')}));
await send({frame:png});await page.waitForTimeout(450);
const range=page.locator('[data-manual-light] input');
await range.press('PageUp');await range.press('PageUp');m.lightBeforeExit=await range.inputValue();await page.locator('.manual-exit').tap();
await page.waitForTimeout(900);m.exitedTo=await page.evaluate(()=>document.querySelector('mcv-shell').route);await nav('jog');await cam.waitFor();
m.lightAfterExit=await page.locator('[data-manual-light] input').inputValue();
m.lastRequestedLight='60';
await nav('work');await page.waitForTimeout(400);
const wcam=page.locator('mcv-work img[data-camera-source="camera"]');await wcam.scrollIntoViewIfNeeded();
const wr=await wcam.boundingBox();const wx=Math.round(wr.x+wr.width/2),wy=Math.round(wr.y+wr.height/2);
await page.mouse.move(wx,wy);
m.workHit=await page.evaluate(([x,y])=>document.elementFromPoint(x,y)?.outerHTML.slice(0,90),[wx,wy]);
await page.mouse.dblclick(wx,wy);m.mouseWithoutFrame=await dialog.isVisible();
if(m.mouseWithoutFrame)await page.locator('[data-live-exit]').click();
await page.waitForTimeout(440);
await page.mouse.move(wx,wy);
for(let j=0;j<2;j++){
 await page.mouse.down();await page.waitForTimeout(14);await send({frame:png});await page.waitForTimeout(10);await page.mouse.up();
}
m.mouseAcrossFrame=await dialog.isVisible();
if(m.mouseAcrossFrame)await page.locator('[data-live-exit]').click();
await page.waitForTimeout(430);
const client=await context.newCDPSession(page);
for(let j=0;j<2;j++){
 await client.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:wx,y:wy}]});await page.waitForTimeout(10);
 await send({frame:png});await page.waitForTimeout(10);
 await client.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
}
m.touchAcrossFrame=await dialog.isVisible();
await context.close();
}
}finally{await browser.close();await writeFile('browser-observations.json',JSON.stringify(out,null,2));console.log(JSON.stringify(out))}

