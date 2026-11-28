// Run the unchanged Delta 5–8 browser regressions and preserve historical docs.
// All new logs, byte backups and overwritten evidence stay outside the repository.
import assert from 'node:assert/strict';
import {spawn,execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {readFile,writeFile,mkdir} from 'node:fs/promises';
import {dirname,join,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

const docs=dirname(fileURLToPath(import.meta.url)),project=resolve(docs,'../..'),root=resolve(project,'..');
const external=resolve(root,'../delta91-evidence'),tag=new Date().toISOString().replace(/[:.]/g,'-');
const output=join(external,'legacy-'+tag),sha=bytes=>createHash('sha256').update(bytes).digest('hex');
const gitFiles=execFileSync('git',['ls-files','-z','--','MicroCleaningVision/webui/docs'],{cwd:root,encoding:'utf8'}).split('\0').filter(Boolean);
// Capture the current bytes, including any authorized Delta 9.1 test revisions.
// Restoring HEAD here would incorrectly discard those revisions.
const backups=new Map(await Promise.all(gitFiles.map(async path=>[path,await readFile(join(root,path))])));
const manifest=JSON.parse(await readFile(join(external,'baseline-source.json'),'utf8'));
const core=['MicroCleaningVision/demo/jog_panel.py','MicroCleaningVision/demo/manual_jog.py'];
const runtime=manifest.entries.filter(item=>item.type==='blob'&&(core.includes(item.path)||item.path==='MicroCleaningVision/demo/web_bridge.py'||/^MicroCleaningVision\/webui\/[^/]+\.(?:js|css|html)$/.test(item.path))).map(item=>item.path);
const sourceHashes=async()=>Object.fromEntries(await Promise.all(runtime.map(async path=>[path,sha(await readFile(join(root,path)))])));
const sourceFiles=await sourceHashes(),runs=[],rewritten=[],failures=[];
await mkdir(output,{recursive:true});
for(const [path,bytes] of backups){const target=join(output,'original',path);await mkdir(dirname(target),{recursive:true});await writeFile(target,bytes)}
await writeFile(join(output,'original-docs.json'),JSON.stringify([...backups].map(([path,bytes])=>({path,bytes:bytes.length,sha256:sha(bytes)})),null,2)+'\n');

async function run(name,args){
 const started=Date.now(),stdout=[],stderr=[];
 const env={...process.env,PYTHONUTF8:'1'};delete env.MCV_EDITOR_ONLY;
 const child=spawn(process.execPath,args,{cwd:project,env,windowsHide:true,stdio:['ignore','pipe','pipe']});
 child.stdout.on('data',bytes=>stdout.push(bytes));child.stderr.on('data',bytes=>stderr.push(bytes));
 let exitCode,launchError;
 try{exitCode=await new Promise((resolve,reject)=>{child.once('error',reject);child.once('close',resolve)})}catch(error){exitCode=null;launchError=error.message;stderr.push(Buffer.from(error.stack+'\n'))}
 const bytes=Buffer.concat([...stdout,...stderr]),path=join(output,name+'.log');await writeFile(path,bytes);
 const entry={name,command:[process.execPath,...args],cwd:project,exitCode,seconds:(Date.now()-started)/1000,log:{path,sha256:sha(bytes)},...(launchError?{launchError}:{})};
 runs.push(entry);console.log(JSON.stringify({name,exitCode,seconds:entry.seconds,log:path}));
 return entry;
}

let executionError=null;
try{
 for(const [name,args] of [
  ['treatment-delta8',['--test','webui/docs/test-treatment-delta8.mjs']],
  ['editor-delta7',['--test','webui/docs/test-editor-delta7.mjs']],
  ['gestures-delta5-6-7',['webui/docs/verify-gestures-delta7.mjs']],
 ])await run(name,args);
}catch(error){executionError={message:error.message,stack:error.stack}}
finally{
 for(const [path,original] of backups){
  try{
   let current;try{current=await readFile(join(root,path))}catch(error){if(error.code!=='ENOENT')throw error}
   if(!current||!current.equals(original)){
    const saved=join(output,'rewritten',path);await mkdir(dirname(saved),{recursive:true});
    if(current)await writeFile(saved,current);
    rewritten.push({path,originalSha256:sha(original),rewrittenSha256:current?sha(current):null,rewrittenCopy:current?saved:null,missingBeforeRestore:!current});
    await writeFile(join(root,path),original);
   }
  }catch(error){failures.push({path,error:error.message})}
 }
 for(const [path,original] of backups){try{assert.equal(sha(await readFile(join(root,path))),sha(original),path)}catch(error){failures.push({path,error:error.message})}}
}
let sourcesAfter;
try{sourcesAfter=await sourceHashes();assert.deepEqual(sourcesAfter,sourceFiles,'Product sources changed during legacy browser regression')}catch(error){failures.push({path:'production sources',error:error.message})}
const restoration={status:failures.length?'FAIL':'PASS',checkedFiles:backups.size,failures,rewritten};
const result={status:!executionError&&runs.length===3&&runs.every(run=>run.exitCode===0)&&restoration.status==='PASS'?'PASS':'FAIL',evidence:'synthetic_ui_scenario',physical_effect_verified:false,output,runs,restoration,sourceFiles,sourcesAfter,executionError};
await writeFile(join(output,'delta91-browser-regressions.json'),JSON.stringify(result,null,2)+'\n');
await writeFile(join(external,'delta91-browser-regressions.json'),JSON.stringify(result,null,2)+'\n');
console.log(JSON.stringify({status:result.status,restoredDocs:restoration.checkedFiles,rewrittenDocs:rewritten.length,failures}));
if(result.status!=='PASS')process.exitCode=1;
