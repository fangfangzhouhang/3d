// Local synthetic browser QA. No page-state injection and no hardware entry point.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {createHash,randomUUID} from 'node:crypto';
import {createRequire} from 'node:module';
import {createServer} from 'node:net';
import {tmpdir} from 'node:os';
import {dirname,join,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {mkdir,readFile,writeFile} from 'node:fs/promises';

export const docs=dirname(fileURLToPath(import.meta.url)),project=resolve(docs,'../..');
export const sha=bytes=>createHash('sha256').update(bytes).digest('hex');
export const save=(name,value)=>writeFile(join(docs,name),JSON.stringify(value,null,2)+'\n');
export const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const safeArgs=args=>JSON.parse(JSON.stringify(args, (key,value)=>/^(pin|token|csrf_token|session)$/i.test(key)?'[redacted]':value));
export function evidenceState(s){
 const {csrf_token,session,frame,...rest}=s;
 if(rest.panorama)rest.panorama={...rest.panorama,frame:undefined};
 if(rest.adjustment)rest.adjustment={...rest.adjustment,frame:undefined};
 return rest;
}
export async function startQA(label){
 const require=createRequire(import.meta.url);
 const {chromium}=require(process.env.MCV_PLAYWRIGHT_PATH||join(tmpdir(),'mcv-delta5-tools/node_modules/playwright'));
 const python=process.env.MCV_QA_PYTHON||'D:/大创/wt-web-kiosk/MicroCleaningVision/.venv/Scripts/python.exe';
 const executable=process.env.MCV_QA_BROWSER||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
 const output=join(project,'output/web_kiosk_delta7',label+'-'+new Date().toISOString().replace(/[:.]/g,'-'));
 await mkdir(output,{recursive:true});
 const port=await new Promise((resolve,reject)=>{const s=createServer();s.on('error',reject);s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>resolve(p))})});
 const base='http://127.0.0.1:'+port;
 const bridge=spawn(python,['-B','-m','demo.web_bridge','--mock','--port',String(port),'--output-root',output],
  {cwd:project,env:{...process.env,PYTHONUTF8:'1'},windowsHide:true,stdio:['ignore','pipe','pipe']});
 let serverLog='',browser;
 bridge.stdout.on('data',chunk=>serverLog+=chunk);bridge.stderr.on('data',chunk=>serverLog+=chunk);
 const phases=[],intents=[],captures=[],pageErrors=[];
 const sourceFiles={};
 for(const name of ['demo/web_bridge.py','webui/index.html','webui/app.js','webui/components.js','webui/pages.js','webui/adjust.js','webui/loop.js','webui/styles.css','webui/tokens.css','webui/motion.js','webui/shape-geometry.js','webui/annotation.js','webui/annotation.css','webui/shape_bridge.py']){
  try{sourceFiles[name]=sha(await readFile(join(project,name)))}catch(error){if(error.code!=='ENOENT')throw error}
 }
 async function state(){const r=await fetch(base+'/api/state');assert.equal(r.status,200);const s=await r.json();if(phases.at(-1)!==s.phase)phases.push(s.phase);return s}
 async function wait(predicate,timeout=30000){let last;const end=Date.now()+timeout;while(Date.now()<end){try{last=await state();if(predicate(last))return last}catch(e){if(bridge.exitCode!==null)throw e}await pause(30)}throw Error('State timeout: '+JSON.stringify(evidenceState(last||{})))}
 async function intent(name,args={}){const s=await state();const r=await fetch(base+'/api/intents',{method:'POST',headers:{'Content-Type':'application/json','X-MCV-Token':s.csrf_token,Origin:base},body:JSON.stringify({protocol:'mcv-web-v1',request_id:randomUUID(),intent:name,args})});assert.equal(r.status,200,await r.text());intents.push({name,args:safeArgs(args),source:'http'});}
 async function settle(){return wait(s=>!s.busy)}
 async function close(){await browser?.close();bridge.kill();await new Promise(resolve=>{if(bridge.exitCode!==null)resolve();else bridge.once('exit',resolve)});await writeFile(join(output,'bridge.log'),serverLog)}
 try{
  await wait(s=>s.phase==='idle');
  browser=await chromium.launch({executablePath:executable,headless:true,args:['--disable-gpu']});
  const context=await browser.newContext({viewport:{width:1920,height:1080},locale:'zh-CN',deviceScaleFactor:1});
  const page=await context.newPage();page.on('pageerror',e=>pageErrors.push(e.message));
  page.on('request',request=>{
   if(request.method()==='POST'&&request.url()===base+'/api/intents'){
    const body=request.postDataJSON();intents.push({name:body.intent,args:safeArgs(body.args),source:'browser'});
   }
  });
  await page.goto(base+'/#work');await page.waitForFunction(()=>document.querySelector('mcv-shell')?.state?.phase==='idle');
  async function sync(){const s=await state();await page.waitForFunction(revision=>document.querySelector('mcv-shell')?.state?.revision>=revision,s.revision);return s}
  async function answer(value=true){await wait(s=>!!s.confirmation);await page.locator('mcv-confirm').getByRole('button',{name:value?'确认':'取消',exact:true}).click();}
  async function click(action){await sync();await page.locator('button[data-action="'+action+'"]').filter({visible:true}).first().click();}
  async function capture(rootSelector,width,height,name){
   await sync();await page.setViewportSize({width,height});await page.locator(rootSelector).waitFor();
   await page.locator(rootSelector).evaluate(async root=>{await Promise.all([...root.querySelectorAll('img')].map(img=>img.decode()))});
   const m=await page.locator(rootSelector).evaluate(root=>{
    const rect=root.getBoundingClientRect(),shown=el=>{const r=el.getBoundingClientRect();if(!r.width||!r.height)return false;let p=el.parentElement;while(p&&p!==root){const q=p.getBoundingClientRect();if(/auto|scroll|hidden/.test(getComputedStyle(p).overflowY)&&(r.bottom<=q.top||r.top>=q.bottom))return false;p=p.parentElement}return r.bottom>0&&r.top<innerHeight};
    return {viewport:[innerWidth,innerHeight],documentWidth:document.documentElement.scrollWidth,rootWidth:root.clientWidth,rootScrollWidth:root.scrollWidth,
     horizontalOverflow:[...root.querySelectorAll('*')].filter(el=>{const r=el.getBoundingClientRect();return shown(el)&&(r.left<rect.left-1||r.right>rect.right+1)}).map(el=>el.tagName+'.'+el.className),
     smallButtons:[...document.querySelectorAll('button')].filter(el=>shown(el)&&el.getBoundingClientRect().height<43.9).map(el=>({text:el.textContent,height:el.getBoundingClientRect().height})),
     navigationCount:root.querySelectorAll('nav').length,rootBounds:{top:rect.top,bottom:rect.bottom},
     localTimeZone:Intl.DateTimeFormat().resolvedOptions().timeZone};
   });
   assert.equal(m.documentWidth,width);assert.equal(m.rootScrollWidth,m.rootWidth);assert.deepEqual(m.horizontalOverflow,[]);assert.deepEqual(m.smallButtons,[]);
   await page.screenshot({path:join(docs,name)});const bytes=await readFile(join(docs,name));assert.deepEqual([bytes.readUInt32BE(16),bytes.readUInt32BE(20)],[width,height]);
   captures.push({file:name,capture:name,...m,sha256:sha(bytes)});return m;
  }
  return {page,base,output,python,executable,phases,intents,captures,pageErrors,state,wait,intent,settle,sync,answer,click,capture,close,
   metadata:{evidence:'synthetic_ui_scenario',physical_effect_verified:false,browser:browser.version(),headless:true,launchArgs:['--disable-gpu'],deviceScaleFactor:1,python,executable,startedAt:new Date().toISOString(),sourceFiles}};
 }catch(error){await close();throw error}
}
