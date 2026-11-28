// Same-set Python comparison, scope/AST protection and final evidence integrity.
import assert from 'node:assert/strict';
import {spawn,execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {readFile,writeFile,readdir,mkdir} from 'node:fs/promises';
import {dirname,join,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
const docs=dirname(fileURLToPath(import.meta.url)),project=resolve(docs,'../..'),root=resolve(project,'..'),external=resolve(root,'../delta9-evidence');
const python=resolve(root,'../wt-web-kiosk/MicroCleaningVision/.venv/Scripts/python.exe'),BASE='d832b26ac79076797d9b5dfbc610ce86906887ed';
const sha=b=>createHash('sha256').update(b).digest('hex'),json=async p=>JSON.parse(await readFile(p,'utf8'));
const git=(...args)=>execFileSync('git',['-c','core.quotepath=false',...args],{cwd:root,encoding:'utf8'}).trim();
const allowed=p=>p.startsWith('MicroCleaningVision/webui/')||p==='MicroCleaningVision/demo/web_bridge.py';
const runtime=['demo/web_bridge.py',...(await readdir(join(project,'webui'))).filter(n=>/\.(js|css|html)$/.test(n)).map(n=>'webui/'+n)];
const hashes=async()=>Object.fromEntries(await Promise.all(runtime.map(async p=>[p,sha(await readFile(join(project,p)))])));
function parse(bytes){
 const log=bytes.toString('utf8').replace(/\r/g,''),ran=[...log.matchAll(/^Ran (\d+) tests in ([\d.]+)s$/gm)].at(-1),summary=[...log.matchAll(/^(FAILED \([^\n]+\)|OK)\s*$/gm)].at(-1);
 assert.ok(ran&&summary,'full suite has no complete summary');
 const result={tests:+ran[1],seconds:+ran[2],summary:summary[1],failures:+(summary[1].match(/failures=(\d+)/)?.[1]||0),errors:+(summary[1].match(/errors=(\d+)/)?.[1]||0),skipped:+(summary[1].match(/skipped=(\d+)/)?.[1]||0),failureSet:[]};
 const lines=log.split('\n');for(let i=0;i<lines.length;i++)if(/^(FAIL|ERROR): /.test(lines[i])){let title=lines[i];for(let j=i+1;j<lines.length&&!/^-{20,}/.test(lines[j]);j++)title+=' '+lines[j];result.failureSet.push(title.replace(/\s+/g,' ').trim())}
 result.failureSet.sort();assert.equal(result.failureSet.length,result.failures+result.errors);return result;
}
const inventoryCode="import os,sys,unittest,json;sys.path.insert(0,os.getcwd());l=unittest.TestLoader();s=l.discover('test',pattern='test*.py');flat=lambda s:sum((flat(t) if isinstance(t,unittest.TestSuite) else [t.id()] for t in s),[]);print(json.dumps(dict(cwd=os.getcwd(),test_ids=flat(s),errors=l.errors)))";
const inventory=()=>JSON.parse(execFileSync(python,['-B','-c',inventoryCode],{cwd:project,encoding:'utf8',env:{...process.env,PYTHONUTF8:'1'}}));
await mkdir(external,{recursive:true});
if(process.argv.includes('--full')){
 const currentInventory=inventory();assert.deepEqual(currentInventory.errors,[]);assert.equal(currentInventory.test_ids.length,886);assert.equal(resolve(currentInventory.cwd),project);
 const before=await hashes(),args=['-B','-m','unittest','discover','-s','test','-p','test*.py','-v'],start=Date.now(),stdout=[],stderr=[];
 console.log(JSON.stringify({command:[python,...args],cwd:project,tests:886,capture:'separate stdout/stderr PIPE; UTF-8 raw bytes'}));
 const child=spawn(python,args,{cwd:project,env:{...process.env,PYTHONUTF8:'1'},windowsHide:true,stdio:['ignore','pipe','pipe']});
 child.stdout.on('data',x=>stdout.push(x));child.stderr.on('data',x=>stderr.push(x));
 const exitCode=await new Promise((resolve,reject)=>{child.on('error',reject);child.on('close',resolve)}),out=Buffer.concat(stdout),err=Buffer.concat(stderr),log=Buffer.concat([out,err]),tag=new Date(start).toISOString().replace(/[:.]/g,'-'),attempt=join(external,'full-delta9-'+tag+'.log');
 await writeFile(attempt,log);const metadata={command:[python,...args],cwd:project,exitCode,wallSeconds:(Date.now()-start)/1000,externalLog:attempt,logSha256:sha(log),inventory:currentInventory,sourceFiles:before};
 try{metadata.summary=parse(log)}catch(error){metadata.incompleteReason=error.message}
 assert.deepEqual(await hashes(),before,'production sources changed during full suite');
 await writeFile(join(external,'full-run-delta9-'+tag+'.json'),JSON.stringify(metadata,null,2)+'\n');
 assert.ok(metadata.summary,'incomplete attempt retained externally; do not count as PASS');
 assert.equal(metadata.summary.tests,886);await writeFile(join(docs,'full-tests-gaming-delta9-final.log'),log);await writeFile(join(external,'full-run-delta9-final.json'),JSON.stringify(metadata,null,2)+'\n');console.log(JSON.stringify(metadata.summary));
 process.exit(0);
}
const baselineBytes=await readFile(join(external,'baseline-gaming-delta9.log')),finalBytes=await readFile(join(docs,'full-tests-gaming-delta9-final.log')),baseline=parse(baselineBytes),final=parse(finalBytes);
const baselineMetadata=await json(join(external,'baseline-results-correct.json'));assert.equal(sha(baselineBytes),baselineMetadata.logSha256);assert.equal(resolve(baselineMetadata.cwd),project);assert.deepEqual(baseline.failureSet,baselineMetadata.failureSet);
const addedFailures=final.failureSet.filter(x=>!baseline.failureSet.includes(x)),removedFailures=baseline.failureSet.filter(x=>!final.failureSet.includes(x));assert.deepEqual(addedFailures,[]);assert.deepEqual(removedFailures,[]);assert.equal(baseline.tests,886);assert.equal(final.tests,886);
const originalInventory=await json(join(external,'baseline-inventory-correct.json')),finalInventory=inventory();assert.deepEqual(finalInventory.errors,[]);assert.deepEqual(finalInventory.test_ids,originalInventory.test_ids);assert.equal(finalInventory.test_ids.length,886);
const manifest=await json(join(external,'baseline-source-correct.json'));assert.equal(manifest.baseCommit,BASE);let protectedCount=0,oldEvidenceCount=0;
for(const item of manifest.entries.filter(x=>x.type==='blob')){
 if(!allowed(item.path)){assert.equal(sha(await readFile(join(root,item.path))),item.sha256,item.path);protectedCount++}
 if(item.path.startsWith('MicroCleaningVision/webui/docs/')&&!item.path.endsWith('/acceptance.md')){assert.equal(sha(await readFile(join(root,item.path))),item.sha256,'old evidence '+item.path);oldEvidenceCount++}
}
for(const file of ['styles.css','tokens.css','motion.js','annotation.js','annotation.css','shape-geometry.js','adjust.js','treatment.css','delta8.css','components.js','pages.js','loop.js','flow.js','target-shapes.js']){
 const path='MicroCleaningVision/webui/'+file;assert.equal(sha(await readFile(join(root,path))),manifest.entries.find(x=>x.path===path).sha256,path);
}
const changed=execFileSync('git',['-c','core.quotepath=false','status','--porcelain','-uall'],{cwd:root,encoding:'utf8'}).trimEnd().split(/\r?\n/).filter(Boolean).map(x=>x.slice(3));assert.ok(changed.every(allowed),'unapproved changed file');
assert.equal(git('branch','--show-current'),'feat/web-kiosk-ui-delta9');assert.equal(git('rev-parse','HEAD'),BASE,'comparison is generated before the sole final commit');
const app=await readFile(join(project,'webui/app.js'),'utf8'),oldApp=execFileSync('git',['show',BASE+':MicroCleaningVision/webui/app.js'],{cwd:root,encoding:'utf8'});
const slice=(s,start,end)=>s.replace(/\r/g,'').slice(s.replace(/\r/g,'').indexOf(start),s.replace(/\r/g,'').indexOf(end,s.replace(/\r/g,'').indexOf(start)+start.length));
assert.equal(slice(app,'// Views share one history entry.','let scale;'),slice(oldApp,'// Views share one history entry.','let scale;'));
assert.equal(slice(app,'openPin(){','\nshowOverlay(html){'),slice(oldApp,'openPin(){','\nshowOverlay(html){'));
const astCode=`import ast,json,pathlib,subprocess
old=ast.parse(subprocess.check_output(['git','show','${BASE}:MicroCleaningVision/demo/web_bridge.py'],encoding='utf-8'))
new=ast.parse(pathlib.Path('demo/web_bridge.py').read_text(encoding='utf-8'))
constant=[n for n in new.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='SPRAY_COVERAGE_RADIUS_MM' for t in n.targets)]
assert len(constant)==1 and ast.literal_eval(constant[0].value)==1.2
new.body.remove(constant[0]);removed=0
for n in ast.walk(new):
 if isinstance(n,ast.Call):
  removed+=sum(k.arg=='spray_coverage_radius_mm' for k in n.keywords)
  n.keywords=[k for k in n.keywords if k.arg!='spray_coverage_radius_mm']
assert removed==1 and ast.dump(old)==ast.dump(new)
print(json.dumps({'onlyCoverageConstantAndStateFieldChanged':True,'radius_mm':1.2}))`;
const bridgeProtection=JSON.parse(execFileSync(python,['-B','-c',astCode],{cwd:project,encoding:'utf8',env:{...process.env,PYTHONUTF8:'1'}}));
const nodeTests=['test-components-delta5.mjs','test-components-delta6.mjs','test-components-delta7.mjs','test-components-delta8.mjs','test-bench-components-delta8.mjs','test-components-delta9.mjs'];
async function check(name,exe,args){
 const start=Date.now(),stdout=[],stderr=[],child=spawn(exe,args,{cwd:project,env:{...process.env,PYTHONUTF8:'1'},windowsHide:true,stdio:['ignore','pipe','pipe']});child.stdout.on('data',x=>stdout.push(x));child.stderr.on('data',x=>stderr.push(x));const exitCode=await new Promise((resolve,reject)=>{child.on('error',reject);child.on('close',resolve)}),bytes=Buffer.concat([...stdout,...stderr]),path=join(external,name+'.log');await writeFile(path,bytes);assert.equal(exitCode,0,name);return {command:[exe,...args],exitCode,seconds:(Date.now()-start)/1000,externalLog:path,logSha256:sha(bytes),tests:+(bytes.toString('utf8').match(/(?:tests |Ran )(\d+)/)?.[1]||0)};
}
// Documentation/integrity-only refreshes can reuse checks bound to identical
// product bytes. This never reuses a result after a product source change.
const cached=process.argv.includes('--reuse-checks')?await json(join(docs,'test-comparison-delta9.json')):null;
if(cached)assert.deepEqual(await hashes(),cached.sources,'cannot reuse checks after production changes');
const checks=cached?.checks||{components:await check('components-delta9-final','node',['--test',...nodeTests.map(n=>'webui/docs/'+n)]),delta7:await check('bridge-geometry-delta7-final',python,['-B','-m','unittest','discover','-s','webui/docs','-p','test_*_delta7.py','-v']),delta8:await check('bridge-delta8-final',python,['-B','-m','unittest','discover','-s','webui/docs','-p','test_bridge_delta8.py','-v'])};
for(const name of ['components','delta7','delta8']){assert.equal(checks[name].exitCode,0);assert.equal(sha(await readFile(checks[name].externalLog)),checks[name].logSha256)}
const legacyBrowsers=await json(join(external,'delta9-browser-regressions.json'));
assert.equal(legacyBrowsers.restoration.status,'PASS');assert.deepEqual(legacyBrowsers.restoration.failures,[]);
for(const run of legacyBrowsers.runs){assert.equal(run.exitCode,0);assert.equal(sha(await readFile(run.log.path)),run.log.sha256)}
checks.legacyBrowsers={runs:legacyBrowsers.runs,restoration:legacyBrowsers.restoration,externalEvidence:join(external,'delta9-browser-regressions.json'),evidenceSha256:sha(await readFile(join(external,'delta9-browser-regressions.json')))};
const browser=await json(join(external,'slide-qa-delta9.json')),touch=await json(join(external,'touch-scroll-audit-delta9.json')),pixels=await json(join(external,'pixel-comparison-delta9.json'));
assert.equal(browser.status,'PASS');assert.deepEqual(browser.pageErrors,[]);assert.equal(touch.status,'PASS');assert.deepEqual(touch.pageErrors,[]);
for(const record of [browser,touch])for(const [path,hash] of Object.entries(record.sourceFiles||{}))assert.equal(sha(await readFile(join(project,path))),hash,'QA source changed '+path);
assert.deepEqual(pixels.sourcesBefore,pixels.sourcesAfter,'pixel sources changed during QA');assert.deepEqual(pixels.pageErrors,[]);
for(const [path,hash] of Object.entries(pixels.sourcesAfter))assert.equal(sha(await readFile(join(project,path))),hash,'pixel production source changed '+path);
for(const pair of pixels.pairs)for(const key of ['baseline','current','difference','dom'])assert.equal(sha(await readFile(pair[key])),pair.sha256[key],'pixel artifact changed '+pair.label+' '+key);
for(const capture of browser.captures){const bytes=await readFile(join(docs,capture.file));assert.equal(sha(bytes),capture.sha256,capture.file);assert.deepEqual([bytes.readUInt32BE(16),bytes.readUInt32BE(20)],[1920,1080])}
const result={baseCommit:BASE,branch:'feat/web-kiosk-ui-delta9',evidence:'synthetic_ui_scenario',physical_effect_verified:false,baseline:{...baseline,logSha256:sha(baselineBytes),externalLog:join(external,'baseline-gaming-delta9.log')},final:{...final,log:'full-tests-gaming-delta9-final.log',logSha256:sha(finalBytes),metadata:await json(join(external,'full-run-delta9-final.json'))},addedFailures,removedFailures,inventory:{identical:true,count:886,baseline:originalInventory.test_ids,final:finalInventory.test_ids},scope:{protectedCount,oldEvidenceCount,onlyApprovedPathsChanged:true,bridgeProtection,historyTrapAndPinPreserved:true},checks,browser,touch,pixels,screenshots:browser.captures,sources:await hashes(),pythonComparison:'PASS',pixelReview:pixels.pairs?.some(p=>p.status==='REVIEW_REQUIRED')?'REVIEW_REQUIRED':'PASS',humanTouchscreenAcceptance:'NOT_PERFORMED',hardwareAcceptance:'NOT_PERFORMED',evidencePolicy:'Only final acceptance/comparison/full log, five formal QA PNGs, product files and new test scripts are committed. Attempts and raw pixel pairs remain external.'};
assert.deepEqual(result.sources,result.final.metadata.sourceFiles,'production changed after the final full suite');
result.final.fullSuiteCompleted=true;result.inventory.missingTests=[];result.inventory.addedTests=[];result.finalAcceptance=result.pixelReview==='REVIEW_REQUIRED'?'REVIEW_REQUIRED':'PASS';
await writeFile(join(docs,'test-comparison-delta9.json'),JSON.stringify(result,null,2)+'\n');console.log(JSON.stringify({pythonComparison:result.pythonComparison,addedFailures,removedFailures,protectedCount,oldEvidenceCount,tests:{components:checks.components.tests,delta7:checks.delta7.tests,delta8:checks.delta8.tests},pixelReview:result.pixelReview},null,2));
