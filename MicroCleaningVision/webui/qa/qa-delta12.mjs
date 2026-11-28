// Delta 12 integration evidence. Real Edge/CDP, deterministic Mock bridge only.
// All run artifacts, including failed attempts, stay outside the repository.
import assert from 'node:assert/strict';
import {spawn,execFile} from 'node:child_process';
import {createHash,randomUUID} from 'node:crypto';
import {createRequire} from 'node:module';
import {createServer} from 'node:net';
import {tmpdir} from 'node:os';
import {dirname,join,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {mkdir,readFile,readdir,writeFile} from 'node:fs/promises';

export const qaDir=dirname(fileURLToPath(import.meta.url)),docs=resolve(qaDir,'../docs'),project=resolve(qaDir,'../..');
export const external=resolve(project,'../../delta12-evidence');
export const sha=bytes=>createHash('sha256').update(bytes).digest('hex');
export const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
export async function verifyPNG(path,python){
 const code='import json,sys;from PIL import Image;im=Image.open(sys.argv[1]).convert("RGB");colors=im.getcolors(im.width*im.height);print(json.dumps(dict(width=im.width,height=im.height,uniqueRGB=len(colors),nonGrayPixels=sum(n for n,c in colors if max(c)-min(c)>3),pixels=im.width*im.height)))';
 const stdout=await new Promise((resolve,reject)=>execFile(python,['-B','-c',code,path],{cwd:project,env:{...process.env,PYTHONUTF8:'1'},windowsHide:true},(error,stdout,stderr)=>error?reject(Error(stderr||error.message)):resolve(stdout)));
 const stats=JSON.parse(stdout);assert.ok(stats.uniqueRGB>=32,'INVALID_EMPTY_CAPTURE: '+JSON.stringify(stats));assert.ok(stats.nonGrayPixels>=100,'INVALID_EMPTY_CAPTURE: no substantial colored UI pixels '+JSON.stringify(stats));return stats;
}
export const redact=value=>JSON.parse(JSON.stringify(value,(key,item)=>/^(pin|token|csrf_token|session)$/i.test(key)?'[redacted]':item));
export function evidenceState(s){
 const {csrf_token,session,frame,...rest}=s;
 if(rest.panorama)rest.panorama={...rest.panorama,frame:undefined};
 if(rest.adjustment)rest.adjustment={...rest.adjustment,frame:undefined};
 return rest;
}
export async function productSources(){
 const names=['demo/web_bridge.py','demo/jog_panel.py','demo/manual_jog.py','demo/run_package.py','tools/dataset_pull.py',...(await readdir(join(project,'webui'))).filter(name=>/\.(?:js|css|html)$/.test(name)).map(name=>'webui/'+name)];
 return Object.fromEntries(await Promise.all(names.map(async name=>[name,sha(await readFile(join(project,name)))])));
}
export async function startQA(label,{viewport={width:1920,height:1080},launchArgs=[]}={}){
 const require=createRequire(import.meta.url);
 const {chromium}=require(process.env.MCV_PLAYWRIGHT_PATH||join(tmpdir(),'mcv-delta5-tools/node_modules/playwright'));
 const python=process.env.MCV_QA_PYTHON||'D:/大创/wt-web-kiosk/MicroCleaningVision/.venv/Scripts/python.exe';
 const executable=process.env.MCV_QA_BROWSER||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
 const output=join(external,'runtime',label+'-'+new Date().toISOString().replace(/[:.]/g,'-'));
 const bridgeRoot=join(output,'bridge-data');await mkdir(bridgeRoot,{recursive:true});
 const config=join(output,'kiosk.json'),testPin='062814';
 await writeFile(config,'{}\n');await writeFile(join(output,'kiosk.local.json'),JSON.stringify({pin:testPin})+'\n');
 const port=await new Promise((resolve,reject)=>{const server=createServer();server.on('error',reject);server.listen(0,'127.0.0.1',()=>{const value=server.address().port;server.close(()=>resolve(value))})});
 const base='http://127.0.0.1:'+port,phases=[],intents=[],requests=[],captures=[],pageErrors=[],bridgeRuns=[];
 let bridge,browser,runIndex=0;
 const sourceFiles=await productSources();
 const qaSourceFiles=Object.fromEntries(await Promise.all((await readdir(qaDir)).filter(name=>name.endsWith('-delta12.mjs')).map(async name=>[name,sha(await readFile(join(qaDir,name)))])));
 function launchBridge(){
  const record={index:++runIndex,startedAt:new Date().toISOString(),stdout:[],stderr:[]};bridgeRuns.push(record);
  bridge=spawn(python,['-B','-m','demo.web_bridge','--mock','--port',String(port),'--output-root',bridgeRoot,'--config',config],{cwd:project,env:{...process.env,PYTHONUTF8:'1',MCV_DATA_DIR:join(output,'dataset-data')},windowsHide:true,stdio:['ignore','pipe','pipe']});
  record.launcherPid=bridge.pid;
  bridge.stdout.on('data',bytes=>record.stdout.push(bytes));bridge.stderr.on('data',bytes=>record.stderr.push(bytes));
  bridge.once('exit',(code,signal)=>{record.exitCode=code;record.signal=signal});
 }
 async function state(){const response=await fetch(base+'/api/state');assert.equal(response.status,200);const s=await response.json();if(phases.at(-1)!==s.phase)phases.push(s.phase);return s}
 async function wait(predicate,timeout=30000){let last;const end=Date.now()+timeout;while(Date.now()<end){try{last=await state();if(predicate(last))return last}catch(error){if(bridge?.exitCode!==null&&bridge?.exitCode!==undefined)throw error}await pause(30)}throw Error('State timeout: '+JSON.stringify(evidenceState(last||{})))}
 async function post(path,payload){const s=await state();const response=await fetch(base+path,{method:'POST',headers:{'Content-Type':'application/json','X-MCV-Token':s.csrf_token,Origin:base},body:JSON.stringify(payload)});const text=await response.text();assert.equal(response.status,200,text);return JSON.parse(text)}
 async function intent(name,args={}){const result=await post('/api/intents',{protocol:'mcv-web-v1',request_id:randomUUID(),intent:name,args});intents.push({name,args:redact(args),source:'http'});return result}
 async function treatment(action,args={}){const result=await post('/api/treatment',{protocol:'mcv-treatment-v1',request_id:randomUUID(),action,args});requests.push({action,args:redact(args),source:'http',response:redact(result)});return result}
 async function ownedProcessIds(pid){
  assert.ok(Number.isInteger(pid)&&pid>0&&pid!==process.pid,'only the QA-owned bridge PID may be inspected');
  if(process.platform!=='win32')return [pid];
  // Enumerate identities only, never command lines or environment/credentials.
  const command='$owned=@('+pid+'); $all=Get-CimInstance Win32_Process; do { $next=@($all | Where-Object { $owned -contains $_.ParentProcessId -and $owned -notcontains $_.ProcessId } | ForEach-Object { $_.ProcessId }); $owned += $next } while ($next.Count); $owned | ConvertTo-Json -Compress';
  const output=await new Promise((resolve,reject)=>execFile('powershell.exe',['-NoProfile','-Command',command],{windowsHide:true},(error,stdout)=>error?reject(error):resolve(stdout)));
  const values=JSON.parse(output);return Array.isArray(values)?values:[values];
 }
 async function stopBridge(){
  if(!bridge)return null;const child=bridge,record=bridgeRuns.at(-1);record.ownedProcessIds=await ownedProcessIds(child.pid);
  if(child.exitCode===null){
   if(process.platform==='win32')await new Promise((resolve,reject)=>execFile('taskkill.exe',['/PID',String(child.pid),'/T','/F'],{windowsHide:true},error=>error&&child.exitCode===null?reject(error):resolve()));
   else child.kill();
   if(child.exitCode===null)await new Promise(resolve=>child.once('exit',resolve));
  }
  let listenerStopped=false;const deadline=Date.now()+6000;
  while(Date.now()<deadline){try{await fetch(base+'/api/state',{signal:AbortSignal.timeout(500)});await pause(50)}catch{listenerStopped=true;break}}
  assert.ok(listenerStopped,'QA-owned bridge listener is still alive after process-tree stop');record.listenerStopped=true;
  for(const item of bridgeRuns){await writeFile(join(output,'bridge-'+item.index+'.stdout.log'),Buffer.concat(item.stdout));await writeFile(join(output,'bridge-'+item.index+'.stderr.log'),Buffer.concat(item.stderr))}
  return {launcherPid:child.pid,ownedProcessIds:record.ownedProcessIds,listenerStopped:true};
 }
 async function restartBridge(){
  const previous=await state(),stopped=await stopBridge();launchBridge();
  const restarted=await wait(s=>s.session!==previous.session),newProcessIds=await ownedProcessIds(bridge.pid);
  assert.notEqual(bridge.pid,stopped.launcherPid);assert.ok(!newProcessIds.some(pid=>stopped.ownedProcessIds.includes(pid)),'new bridge must have new process identities');
  return {kind:'bridge process restart with the same persisted output directory',wholeMachineReboot:false,old:stopped,new:{launcherPid:bridge.pid,ownedProcessIds:newProcessIds},previousSessionSha256:sha(Buffer.from(previous.session)),newSessionSha256:sha(Buffer.from(restarted.session)),sessionChanged:true,state:evidenceState(restarted)};
 }
 async function close(){await browser?.close();await stopBridge()}
 launchBridge();
 try{
  await wait(()=>true);browser=await chromium.launch({executablePath:executable,headless:true,args:['--disable-gpu',...launchArgs]});
  const context=await browser.newContext({viewport,locale:'zh-CN',deviceScaleFactor:1});
  const page=await context.newPage();page.on('pageerror',error=>pageErrors.push(error.message));
  page.on('request',request=>{
   if(request.method()!=='POST')return;
   const path=new URL(request.url()).pathname;if(!['/api/intents','/api/treatment'].includes(path))return;
   const body=request.postDataJSON();if(path==='/api/intents')intents.push({name:body.intent,args:redact(body.args),source:'browser'});
   else requests.push({action:body.action,args:redact(body.args),source:'browser'});
  });
  await page.goto(base+'/#work');await page.waitForFunction(()=>!!document.querySelector('mcv-shell')?.state);
  async function sync(){const s=await state();await page.waitForFunction(revision=>document.querySelector('mcv-shell')?.state?.revision>=revision,s.revision);return s}
  async function answer(value=true){const pending=(await wait(s=>!!s.confirmation)).confirmation;await page.waitForFunction(id=>document.querySelector('mcv-shell')?.state?.confirmation?.id===id,pending.id);await page.locator('mcv-confirm').getByRole('button',{name:value?'确认':'取消',exact:true}).click();await wait(s=>!s.busy&&!s.confirmation);await sync()}
  async function choose(action,values={}){await sync();for(const button of await page.locator('button[data-action="'+action+'"]').filter({visible:true}).all()){const args=JSON.parse(await button.getAttribute('data-args')||'{}');if(Object.entries(values).every(([key,value])=>args[key]===value)){await button.click();return}}throw Error('Visible action missing: '+action+' '+JSON.stringify(values))}
  async function navigate(id){await page.evaluate(id=>document.querySelector('mcv-shell').navigate(id),id);await page.waitForFunction(id=>document.querySelector('mcv-shell')?.route===id,id)}
  async function capture(name,{formal=false}={}){await sync();await page.evaluate(()=>document.fonts.ready);await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));const path=join(formal?docs:output,name);const cdp=await context.newCDPSession(page);try{const result=await cdp.send('Page.captureScreenshot',{format:'png',fromSurface:true,captureBeyondViewport:false});await writeFile(path,Buffer.from(result.data,'base64'))}finally{await cdp.detach()}const bytes=await readFile(path),validation=await verifyPNG(path,python);captures.push({file:path,sha256:sha(bytes),viewport:[bytes.readUInt32BE(16),bytes.readUInt32BE(20)],captureMethod:'CDP Page.captureScreenshot fromSurface=true',validation});return path}
  return {page,context,base,output,bridgeRoot,python,executable,phases,intents,requests,captures,pageErrors,state,wait,intent,treatment,settle:()=>wait(s=>!s.busy),sync,answer,choose,click:choose,navigate,capture,restartBridge,unlockGallery:()=>intent('maintenance.unlock',{pin:testPin}),close,
   metadata:{evidence:'synthetic_ui_scenario',physical_effect_verified:false,browser:browser.version(),headless:true,launchArgs:['--disable-gpu',...launchArgs],deviceScaleFactor:1,python,executable,startedAt:new Date().toISOString(),sourceFiles,qaSourceFiles,captureMethod:'CDP Page.captureScreenshot fromSurface=true; raw viewport PNG; uniqueRGB>=32 and nonGrayPixels>=100'}};
 }catch(error){await close();throw error}
}
