// Reproducible final comparison and scope gate. Run after the full suite and QA.
import assert from 'node:assert/strict';
import {execFileSync,spawnSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {readFile,writeFile,readdir} from 'node:fs/promises';
import {dirname,join,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
const docs=dirname(fileURLToPath(import.meta.url)),project=resolve(docs,'../..'),root=resolve(project,'..'),external=resolve(root,'../delta8-evidence');
const python='D:/大创/wt-web-kiosk/MicroCleaningVision/.venv/Scripts/python.exe',BASE='f85ab0486dca49a973fa8edccd30c0000528f224';
const sha=b=>createHash('sha256').update(b).digest('hex'),read=p=>readFile(p,'utf8'),json=async p=>JSON.parse(await read(p));
const allowed=p=>p.startsWith('MicroCleaningVision/webui/')||p==='MicroCleaningVision/demo/web_bridge.py';
function parse(log){
 log=log.replace(/\r/g,'');const ran=[...log.matchAll(/^Ran (\d+) tests in ([\d.]+)s$/gm)].at(-1),summary=[...log.matchAll(/^(FAILED \([^\n]+\)|OK)\s*$/gm)].at(-1);
 assert.ok(ran&&summary,'incomplete full test log');const counts={tests:+ran[1],seconds:+ran[2],failures:+(summary[1].match(/failures=(\d+)/)?.[1]||0),errors:+(summary[1].match(/errors=(\d+)/)?.[1]||0)};
 const lines=log.split('\n'),failureSet=[];for(let i=0;i<lines.length;i++)if(/^(FAIL|ERROR): /.test(lines[i])){let title=lines[i];for(let j=i+1;j<lines.length&&!/^-{20,}/.test(lines[j]);j++)title+=' '+lines[j];failureSet.push(title.replace(/\s+/g,' ').trim())}
 assert.equal(failureSet.length,counts.failures+counts.errors);return {...counts,summary:summary[1],failureSet:failureSet.sort()};
}
const baselineLog=await readFile(join(external,'baseline-gaming-delta8.log')),finalLog=await readFile(join(docs,'full-tests-gaming-delta8-final.log')),baseline=parse(baselineLog.toString('utf8')),final=parse(finalLog.toString('utf8'));
const addedFailures=final.failureSet.filter(x=>!baseline.failureSet.includes(x)),removedFailures=baseline.failureSet.filter(x=>!final.failureSet.includes(x));
assert.equal(baseline.tests,886);assert.equal(final.tests,886);assert.deepEqual(addedFailures,[]);
const originalInventory=await json(join(external,'baseline-inventory-delta8.json'));
const inventoryCode="import os,sys,unittest,json;sys.path.insert(0,os.getcwd());l=unittest.TestLoader();s=l.discover('test',pattern='test*.py');flat=lambda s:sum((flat(t) if isinstance(t,unittest.TestSuite) else [t.id()] for t in s),[]);print(json.dumps(dict(test_ids=flat(s),errors=l.errors)))";
const inventory=JSON.parse(execFileSync(python,['-B','-c',inventoryCode],{cwd:project,encoding:'utf8',env:{...process.env,PYTHONUTF8:'1'}}));assert.deepEqual(inventory.errors,[]);assert.deepEqual(inventory.test_ids,originalInventory.test_ids);assert.equal(inventory.test_ids.length,886);
const manifest=await json(join(external,'baseline-source-delta8.json'));let protectedCount=0;
for(const item of manifest.entries.filter(x=>x.type==='blob'&&!allowed(x.path))){assert.equal(sha(await readFile(join(root,item.path))),item.sha256,item.path);protectedCount++}
const oldDocs=manifest.entries.filter(x=>x.type==='blob'&&x.path.startsWith('MicroCleaningVision/webui/docs/')&&!x.path.endsWith('/acceptance.md'));
for(const item of oldDocs)assert.equal(sha(await readFile(join(root,item.path))),item.sha256,'old evidence changed: '+item.path);
const changed=execFileSync('git',['status','--porcelain','-uall'],{cwd:root,encoding:'utf8'}).trimEnd().split(/\r?\n/).filter(Boolean).map(x=>x.slice(3).replace(/^"|"$/g,''));
assert.ok(changed.every(allowed),'file outside approved scope');
const slice=(s,start,end)=>s.slice(s.indexOf(start),s.indexOf(end,s.indexOf(start)+start.length));
const oldApp=execFileSync('git',['show',BASE+':MicroCleaningVision/webui/app.js'],{cwd:root,encoding:'utf8'}).replace(/\r/g,''),app=(await read(join(project,'webui/app.js'))).replace(/\r/g,'');
assert.equal(slice(app,'// Views share one history entry.','let scale;'),slice(oldApp,'// Views share one history entry.','let scale;'));
assert.equal(slice(app,'openPin(){','\nshowOverlay(html){'),slice(oldApp,'openPin(){','\nshowOverlay(html){'));
for(const file of ['styles.css','tokens.css','motion.js','annotation.js','annotation.css','shape-geometry.js','adjust.js']){
 const path='MicroCleaningVision/webui/'+file,entry=manifest.entries.find(x=>x.path===path);assert.equal(sha(await readFile(join(root,path))),entry.sha256,file);
}
const astCode="import ast,json,subprocess,pathlib;old=ast.parse(subprocess.check_output(['git','show','"+BASE+":MicroCleaningVision/demo/web_bridge.py'],text=True,encoding='utf-8'));new=ast.parse(pathlib.Path('demo/web_bridge.py').read_text(encoding='utf-8'));names={'PASS_RATE','MOCK_AREA_BEFORE','MOCK_AREA_AFTER'};f=lambda m:{**{n.targets[0].id:ast.dump(n.value) for n in m.body if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and n.targets[0].id in names},**{n.name:ast.dump(n) for n in ast.walk(m) if isinstance(n,ast.FunctionDef) and n.name in {'_area_verdict','_jog','_allowed','do_GET','do_POST'}}};assert f(old)==f(new);print(json.dumps(list(f(old))))";
const astPreserved=JSON.parse(execFileSync(python,['-B','-c',astCode],{cwd:project,encoding:'utf8'}));
function run(name,exe,args){const r=spawnSync(exe,args,{cwd:project,encoding:'utf8',env:{...process.env,PYTHONUTF8:'1'},windowsHide:true}),output=(r.stdout||'')+(r.stderr||'');return writeFile(join(external,name+'.log'),output).then(()=>{assert.equal(r.status,0,name);return {command:[exe,...args],exitCode:r.status,tests:+(output.match(/(?:ℹ tests |Ran )(\d+)/)?.[1]||0),log:join(external,name+'.log'),logSha256:sha(Buffer.from(output))}})}
const components=await run('components-delta8-final','node',['--test',...['test-components-delta5.mjs','test-components-delta6.mjs','test-components-delta7.mjs','test-components-delta8.mjs','test-bench-components-delta8.mjs'].map(x=>'webui/docs/'+x)]);
const bridgeTests=await run('bridge-delta8-final',python,['-B','-m','unittest','discover','-s','webui/docs','-p','test_bridge_delta8.py','-v']);
const pixels=await json(join(external,'pixel-comparison-delta8.json'));
const qaDirs=(await readdir(join(project,'output/web_kiosk_delta7'),{withFileTypes:true})).filter(x=>x.isDirectory()&&x.name.startsWith('delta8-treatment-')).map(x=>x.name).sort().reverse();let browser;
for(const dir of qaDirs){try{browser=await json(join(project,'output/web_kiosk_delta7',dir,'test-treatment-delta8.json'));break}catch{}}
assert.equal(browser?.status,'PASS');
for(const capture of browser.captures)assert.equal(sha(await readFile(join(docs,capture.file))),capture.sha256,capture.file+' does not match the final browser run');
for(const [path,hash] of Object.entries(browser.sourceFiles||{}))assert.equal(sha(await readFile(join(project,path))),hash,'browser source changed: '+path);
for(const pair of pixels.pairs)assert.equal(sha(await readFile(pair.current)),pair.sha256.current,'pixel screenshot changed: '+pair.label);
const screenshots=await Promise.all((await readdir(docs)).filter(x=>/^qa-delta8-.*\.png$/.test(x)).sort().map(async file=>{const bytes=await readFile(join(docs,file));assert.deepEqual([bytes.readUInt32BE(16),bytes.readUInt32BE(20)],[1920,1080]);return {file,sha256:sha(bytes)}}));
const productFiles=['demo/web_bridge.py','webui/app.js','webui/index.html','webui/loop.js','webui/pages.js','webui/target-shapes.js','webui/flow.js','webui/delta8.css','webui/treatment.js','webui/treatment.css'];
const sources=Object.fromEntries(await Promise.all(productFiles.map(async p=>[p,sha(await readFile(join(project,p)))])));
const attempts=await Promise.all(['full-tests-delta8-attempt1-tcl-crash.log','full-tests-delta8-attempt2-tcl-crash.log','full-tests-delta8-attempt3-tcl-crash.log','full-tests-delta8-attempt4-env-alignment.log','full-tests-delta8-attempt5-tcl-crash.log'].map(async (name,index)=>{const bytes=await readFile(join(external,name));return {externalLog:join(external,name),sha256:sha(bytes),exitCode:index===3?4294967295:2147483651,completeSummary:false,reason:index===3?'Agent stopped this 56.288s incomplete run to align UTF-8 environment with the baseline':'Tcl_AsyncDelete: async handler deleted by the wrong thread'}}));
const result={baseCommit:BASE,branch:'feat/web-kiosk-ui-delta8',evidence:'synthetic_ui_scenario',physical_effect_verified:false,baseline:{...baseline,logSha256:sha(baselineLog),externalLog:join(external,'baseline-gaming-delta8.log'),metadata:await json(join(external,'baseline-results-delta8.json'))},final:{...final,command:[python,'-B','-m','unittest','discover','-s','test','-p','test*.py','-v'],environment:{PYTHONUTF8:'1'},capture:'Separate stdout/stderr PIPE, raw UTF-8 bytes, same as baseline',log:'full-tests-gaming-delta8-final.log',logSha256:sha(finalLog)},attempts,addedFailures,removedFailures,inventory:{baseline:originalInventory.test_ids,final:inventory.test_ids,identical:true,count:886},scope:{protectedFilesChecked:protectedCount,onlyApprovedPathsChanged:true,preserved:['historyTrap','PIN opening','styles.css','tokens.css','motion.js','annotation editor','adjustment UI',...astPreserved]},checks:{components,bridgeTests,browser,delta7Editor:{status:'PASS',externalLog:join(external,'test-editor-delta7-final.log')},delta7Gestures:{status:'PASS',externalLog:join(external,'verify-gestures-delta7-final.log')}},pixels,screenshots,sources,evidencePolicy:'Only acceptance, comparison, final full log, formal screenshots, new tests and product files are committed. Intermediate logs/baselines remain outside repo.'};
await writeFile(join(docs,'test-comparison-delta8.json'),JSON.stringify(result,null,2)+'\n');console.log(JSON.stringify({baselineTests:baseline.tests,finalTests:final.tests,addedFailures,removedFailures,protectedCount,pixelReview:pixels.pairs.filter(x=>x.status==='REVIEW_REQUIRED').map(x=>x.label)},null,2));
