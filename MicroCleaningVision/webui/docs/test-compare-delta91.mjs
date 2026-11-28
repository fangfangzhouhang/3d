// Same-set Python comparison and strict evidence/scope integrity for Delta 9.1.
// Browser scenarios run separately; --full must run with those browsers closed.
import assert from 'node:assert/strict';
import {spawn,execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {readFile,writeFile,readdir,mkdir} from 'node:fs/promises';
import {dirname,join,resolve,sep} from 'node:path';
import {fileURLToPath} from 'node:url';

const docs=dirname(fileURLToPath(import.meta.url)),project=resolve(docs,'../..'),root=resolve(project,'..'),external=resolve(root,'../delta91-evidence');
const BASE='7ae8fe871574a3de57b43db1fe1a61700474868b',BRANCH='feat/web-kiosk-ui-delta91';
const python=process.env.MCV_QA_PYTHON||resolve(root,'../wt-web-kiosk/MicroCleaningVision/.venv/Scripts/python.exe');
const sha=bytes=>createHash('sha256').update(bytes).digest('hex'),json=async path=>JSON.parse(await readFile(path,'utf8'));
const git=(...args)=>execFileSync('git',['-c','core.quotepath=false',...args],{cwd:root,encoding:'utf8'}).trim();
// The user explicitly approved these two input-adapter extensions for unequal
// axis counts; all other core files remain outside this task's write scope.
const approvedCore=['MicroCleaningVision/demo/jog_panel.py','MicroCleaningVision/demo/manual_jog.py'];
const allowed=path=>path.startsWith('MicroCleaningVision/webui/')||path==='MicroCleaningVision/demo/web_bridge.py'||approvedCore.includes(path);
const revisedOldDocs=new Set(['acceptance.md','test-components-delta9.mjs','test-slide-align-delta9.mjs']);
const runtime=['MicroCleaningVision/demo/web_bridge.py',...approvedCore,...(await readdir(join(project,'webui'))).filter(name=>/\.(?:js|css|html)$/.test(name)).map(name=>'MicroCleaningVision/webui/'+name)];
const hashes=async()=>Object.fromEntries(await Promise.all(runtime.map(async path=>[path,sha(await readFile(join(root,path)))])));
function parse(bytes){
 const log=bytes.toString('utf8').replace(/\r/g,''),ran=[...log.matchAll(/^Ran (\d+) tests in ([\d.]+)s$/gm)].at(-1),summary=[...log.matchAll(/^(FAILED \([^\n]+\)|OK)\s*$/gm)].at(-1);
 assert.ok(ran&&summary,'Full suite has no complete summary; retain the attempt without counting it as PASS');
 const result={tests:+ran[1],seconds:+ran[2],summary:summary[1],failures:+(summary[1].match(/failures=(\d+)/)?.[1]||0),errors:+(summary[1].match(/errors=(\d+)/)?.[1]||0),skipped:+(summary[1].match(/skipped=(\d+)/)?.[1]||0),failureSet:[]};
 const lines=log.split('\n');for(let i=0;i<lines.length;i++)if(/^(FAIL|ERROR): /.test(lines[i])){let title=lines[i];for(let j=i+1;j<lines.length&&!/^-{20,}/.test(lines[j]);j++)title+=' '+lines[j];result.failureSet.push(title.replace(/\s+/g,' ').trim())}
 result.failureSet.sort();assert.equal(result.failureSet.length,result.failures+result.errors);return result;
}
const inventoryCode="import os,sys,unittest,json;sys.path.insert(0,os.getcwd());l=unittest.TestLoader();s=l.discover('test',pattern='test*.py');flat=lambda s:sum((flat(t) if isinstance(t,unittest.TestSuite) else [t.id()] for t in s),[]);print(json.dumps(dict(cwd=os.getcwd(),test_ids=flat(s),errors=l.errors)))";
const inventory=()=>JSON.parse(execFileSync(python,['-B','-c',inventoryCode],{cwd:project,encoding:'utf8',env:{...process.env,PYTHONUTF8:'1'}}));
await mkdir(external,{recursive:true});
if(process.argv.includes('--full')){
 const currentInventory=inventory();assert.deepEqual(currentInventory.errors,[]);assert.equal(currentInventory.test_ids.length,886);assert.equal(resolve(currentInventory.cwd),project);
 const before=await hashes(),args=['-B','-m','unittest','discover','-s','test','-p','test*.py','-v'],started=Date.now(),stdout=[],stderr=[];
 console.log(JSON.stringify({command:[python,...args],cwd:project,tests:886,capture:'separate stdout/stderr PIPE; UTF-8 raw bytes'}));
 const child=spawn(python,args,{cwd:project,env:{...process.env,PYTHONUTF8:'1'},windowsHide:true,stdio:['ignore','pipe','pipe']});
 child.stdout.on('data',bytes=>stdout.push(bytes));child.stderr.on('data',bytes=>stderr.push(bytes));
 const exitCode=await new Promise((resolve,reject)=>{child.once('error',reject);child.once('close',resolve)}),bytes=Buffer.concat([...stdout,...stderr]),tag=new Date(started).toISOString().replace(/[:.]/g,'-'),path=join(external,'full-delta91-'+tag+'.log');
 await writeFile(path,bytes);const metadata={command:[python,...args],cwd:project,exitCode,wallSeconds:(Date.now()-started)/1000,externalLog:path,logSha256:sha(bytes),inventory:currentInventory,sourceFiles:before};
 let summary;try{summary=parse(bytes);Object.assign(metadata,summary)}catch(error){metadata.incompleteReason=error.message}
 await writeFile(join(external,'full-run-delta91-'+tag+'.json'),JSON.stringify(metadata,null,2)+'\n');
 assert.deepEqual(await hashes(),before,'Production sources changed during full suite');assert.ok(summary,'Incomplete attempt retained externally');assert.equal(summary.tests,886);
 await writeFile(join(external,'final-gaming-delta91.log'),bytes);await writeFile(join(docs,'full-tests-gaming-delta91-final.log'),bytes);
 await writeFile(join(external,'final-results.json'),JSON.stringify(metadata,null,2)+'\n');await writeFile(join(external,'final-inventory.json'),JSON.stringify(currentInventory,null,2)+'\n');
 console.log(JSON.stringify(summary));process.exit(0);
}

const baselinePath=join(external,'baseline-gaming-delta91.log'),finalPath=join(docs,'full-tests-gaming-delta91-final.log');
const baselineBytes=await readFile(baselinePath),finalBytes=await readFile(finalPath),baseline=parse(baselineBytes),final=parse(finalBytes);
const baselineMetadata=await json(join(external,'baseline-results.json')),finalMetadata=await json(join(external,'final-results.json'));
for(const [summary,metadata,bytes] of [[baseline,baselineMetadata,baselineBytes],[final,finalMetadata,finalBytes]]){
 assert.equal(sha(bytes),metadata.logSha256);assert.equal(resolve(metadata.cwd),project);assert.deepEqual(summary.failureSet,metadata.failureSet);assert.equal(summary.tests,metadata.tests);assert.equal(summary.summary,metadata.summary);
}
assert.equal(sha(await readFile(join(external,'final-gaming-delta91.log'))),sha(finalBytes),'Final raw external/committed logs must be byte-identical');
const addedFailures=final.failureSet.filter(title=>!baseline.failureSet.includes(title)),removedFailures=baseline.failureSet.filter(title=>!final.failureSet.includes(title));
assert.deepEqual(addedFailures,[]);assert.deepEqual(removedFailures,[]);assert.equal(baseline.tests,886);assert.equal(final.tests,886);
const originalInventory=await json(join(external,'baseline-inventory.json')),finalInventory=await json(join(external,'final-inventory.json')),liveInventory=inventory();
for(const item of [originalInventory,finalInventory,liveInventory]){assert.deepEqual(item.errors,[]);assert.equal(item.test_ids.length,886);assert.equal(resolve(item.cwd),project)}
assert.deepEqual(finalInventory.test_ids,originalInventory.test_ids);assert.deepEqual(liveInventory.test_ids,originalInventory.test_ids);assert.deepEqual(finalMetadata.inventory.test_ids,finalInventory.test_ids);
const missingTests=originalInventory.test_ids.filter(id=>!finalInventory.test_ids.includes(id)),addedTests=finalInventory.test_ids.filter(id=>!originalInventory.test_ids.includes(id));
assert.deepEqual(missingTests,[]);assert.deepEqual(addedTests,[]);
const manifest=await json(join(external,'baseline-source.json'));assert.equal(manifest.baseCommit,BASE);let protectedCount=0,oldEvidenceCount=0;
for(const item of manifest.entries.filter(item=>item.type==='blob')){
 if(!allowed(item.path)){assert.equal(sha(await readFile(join(root,item.path))),item.sha256,item.path);protectedCount++}
 if(item.path.startsWith('MicroCleaningVision/webui/docs/')&&!revisedOldDocs.has(item.path.split('/').at(-1))){assert.equal(sha(await readFile(join(root,item.path))),item.sha256,'Historical evidence changed: '+item.path);oldEvidenceCount++}
}
for(const path of runtime.filter(path=>![...approvedCore,'MicroCleaningVision/demo/web_bridge.py','MicroCleaningVision/webui/app.js','MicroCleaningVision/webui/slide-align.js','MicroCleaningVision/webui/slide-align.css'].includes(path))){const original=manifest.entries.find(item=>item.path===path);assert.ok(original,'Unexpected pre-existing-page asset '+path);assert.equal(sha(await readFile(join(root,path))),original.sha256,path)}
assert.doesNotMatch(await readFile(join(docs,'acceptance.md'),'utf8'),/PLACEHOLDER/,'Acceptance has unfinished result fields');
const oldAcceptance=execFileSync('git',['show',BASE+':MicroCleaningVision/webui/docs/acceptance.md'],{cwd:root,encoding:'utf8'}).replace(/\r/g,'');
assert.ok((await readFile(join(docs,'acceptance.md'),'utf8')).replace(/\r/g,'').startsWith(oldAcceptance),'Acceptance must append Delta 9.1 without rewriting past decisions');
const changed=execFileSync('git',['-c','core.quotepath=false','status','--porcelain','-uall'],{cwd:root,encoding:'utf8'}).trimEnd().split(/\r?\n/).filter(Boolean).map(line=>line.slice(3));assert.ok(changed.every(allowed),'Unapproved changed file: '+changed.filter(path=>!allowed(path)).join(', '));
assert.equal(git('branch','--show-current'),BRANCH);assert.equal(git('rev-parse','HEAD'),BASE,'Generate comparison before the sole final commit');
const app=await readFile(join(project,'webui/app.js'),'utf8'),oldApp=execFileSync('git',['show',BASE+':MicroCleaningVision/webui/app.js'],{cwd:root,encoding:'utf8'});
function slice(source,start,end){source=source.replace(/\r/g,'');const from=source.indexOf(start),to=source.indexOf(end,from+start.length);assert.ok(from>=0&&to>from,'Protected code markers missing');return source.slice(from,to)}
assert.equal(slice(app,'// Views share one history entry.','let scale;'),slice(oldApp,'// Views share one history entry.','let scale;'));
assert.equal(slice(app,'openPin(){','\nshowOverlay(html){'),slice(oldApp,'openPin(){','\nshowOverlay(html){'));
// Construct the only approved additions from the immutable baseline AST. The
// entire resulting modules must match, including every existing safety branch,
// callback, once-only arm consumption, cap, dispatch and confirmation path.
const astCode=`import ast,copy,json,pathlib,subprocess,textwrap
BASE='${BASE}'
def statements(source): return ast.parse(textwrap.dedent(source)).body
def dump(node): return ast.dump(node,include_attributes=False)
def module(path): return ast.parse(subprocess.check_output(['git','show',BASE+':MicroCleaningVision/'+path],encoding='utf-8'))
def member(tree,class_name,method_name=None):
    matches=[n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==class_name]
    assert len(matches)==1, class_name
    if method_name is None: return matches[0]
    methods=[n for n in matches[0].body if isinstance(n,ast.FunctionDef) and n.name==method_name]
    assert len(methods)==1, (class_name,method_name)
    return methods[0]
def replace_once(tree,source,replacement):
    wanted=statements(source)
    assert len(wanted)==1
    target=dump(wanted[0]);count=0
    for node in list(ast.walk(tree)):
        for field,value in ast.iter_fields(node):
            if isinstance(value,list):
                for index,item in list(enumerate(value)):
                    if isinstance(item,ast.stmt) and dump(item)==target:
                        value[index:index+1]=copy.deepcopy(statements(replacement));count+=1
    assert count==1, (source,count)
def append_after_once(body,source,addition):
    target=dump(statements(source)[0]);indices=[i for i,node in enumerate(body) if dump(node)==target]
    assert len(indices)==1, source
    body[indices[0]+1:indices[0]+1]=statements(addition)
def verify(path,expected):
    current=ast.parse(pathlib.Path(path).read_text(encoding='utf-8'))
    assert dump(current)==dump(expected), 'Unapproved AST change: '+path

panel=module('demo/jog_panel.py')
intent=member(panel,'JogIntent')
append_after_once(intent.body,'steps: int','axis_steps: tuple[int, int] | None = None')
member(panel,'JogIntent','__post_init__').body.extend(statements('''
if self.axis_steps is not None:
    if (not isinstance(self.axis_steps, tuple) or len(self.axis_steps) != 2
            or any(isinstance(n, bool) or not isinstance(n, int) or n < 0 for n in self.axis_steps)
            or max(self.axis_steps) != self.steps
            or any((n > 0) != (direction != 0)
                for n, direction in zip(self.axis_steps, (self.dx, self.dy)))):
        raise ValueError("每轴步数须为非负整数，匹配方向，且最大值等于 steps")
'''))
replace_once(member(panel,'ControllerJogSink','jog'),
    'self.last_result = self._controller.jog(dx_dir, dy_dir, intent.steps)', '''
if intent.axis_steps is None:
    self.last_result = self._controller.jog(dx_dir, dy_dir, intent.steps)
else:
    self.last_result = self._controller.jog(dx_dir, dy_dir, intent.steps, axis_steps=intent.axis_steps)
''')
verify('demo/jog_panel.py',panel)

manual=module('demo/manual_jog.py')
jog=member(manual,'JogController','jog')
new_arg=statements('def signature(*, axis_steps: tuple[int, int] | None = None): pass')[0].args
assert not jog.args.kwonlyargs and not jog.args.kw_defaults
jog.args.kwonlyargs=new_arg.kwonlyargs;jog.args.kw_defaults=new_arg.kw_defaults
tries=[node for node in jog.body if isinstance(node,ast.Try)]
assert len(tries)==1
append_after_once(tries[0].body, '''
if dx_dir is None and dy_dir is None:
    return self._denied("JOG_NO_AXIS", "至少选择一个运动轴")
''', '''
x_steps, y_steps = steps if dx_dir is not None else 0, steps if dy_dir is not None else 0
if axis_steps is not None:
    if (not isinstance(axis_steps, tuple) or len(axis_steps) != 2
            or any(isinstance(n, bool) or not isinstance(n, int) or n < 0 for n in axis_steps)
            or max(axis_steps) != steps
            or any((n > 0) != (direction is not None)
                for n, direction in zip(axis_steps, (dx_dir, dy_dir)))):
        return self._denied("JOG_INVALID_AXIS_STEPS", "每轴步数须为非负整数，匹配方向，且最大值等于 steps")
    x_steps, y_steps = axis_steps
''')
dispatches=[node for node in ast.walk(jog) if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='single_move_dispatch']
assert len(dispatches)==1
dispatch=dispatches[0]
expected_call=statements('single_move_dispatch(steps if dx_dir is not None else 0, dx_dir or "FWD", steps if dy_dir is not None else 0, dy_dir or "FWD", budget=MAX_PULSE_STEPS)')[0].value
assert dump(dispatch)==dump(expected_call)
dispatch.args[0]=ast.Name(id='x_steps',ctx=ast.Load());dispatch.args[2]=ast.Name(id='y_steps',ctx=ast.Load())
verify('demo/manual_jog.py',manual)

bridge=module('demo/web_bridge.py')
replace_once(member(bridge,'Bridge','_jog'),
    'action = f"向 {direction} 点动 {intent.steps} 步"', '''
action = f"向 {direction} 点动 {intent.steps} 步"
if intent.axis_steps is not None:
    action = f"合成点动 · X {intent.dx * intent.axis_steps[0]:+d} 步 / Y {intent.dy * intent.axis_steps[1]:+d} 步"
''')
replace_once(bridge,
    'intent = JogIntent(args.get("dx"), args.get("dy"), args.get("steps"))', '''
axis_steps = args.get("axis_steps")
if axis_steps is not None:
    if (not isinstance(axis_steps, list) or adjustment is not None
            or not (self.state["treatment"] or {}).get("active")):
        raise ValueError("每轴步数仅接受处理台的双元素列表")
    axis_steps = tuple(axis_steps)
intent = JogIntent(args.get("dx"), args.get("dy"), args.get("steps"), axis_steps=axis_steps)
''')
verify('demo/web_bridge.py',bridge)
print(json.dumps({'status':'PASS','comparison':'Entire modules equal baseline plus the exact approved AST additions','approvedModules':['demo/jog_panel.py','demo/manual_jog.py','demo/web_bridge.py'],'originalArmCapConfirmationAndExecutorASTPreserved':True,'unequalAxisValidationAdded':True,'bridgeOnlyAllowsTreatmentContext':True}))`;
const bridgeProtection=JSON.parse(execFileSync(python,['-B','-c',astCode],{cwd:project,encoding:'utf8',env:{...process.env,PYTHONUTF8:'1'}}));

const nodeTests=['test-components-delta5.mjs','test-components-delta6.mjs','test-components-delta7.mjs','test-components-delta8.mjs','test-bench-components-delta8.mjs','test-components-delta9.mjs'];
async function check(name,exe,args){
 const started=Date.now(),stdout=[],stderr=[],child=spawn(exe,args,{cwd:project,env:{...process.env,PYTHONUTF8:'1'},windowsHide:true,stdio:['ignore','pipe','pipe']});child.stdout.on('data',bytes=>stdout.push(bytes));child.stderr.on('data',bytes=>stderr.push(bytes));
 const exitCode=await new Promise((resolve,reject)=>{child.once('error',reject);child.once('close',resolve)}),bytes=Buffer.concat([...stdout,...stderr]),path=join(external,name+'.log');await writeFile(path,bytes);assert.equal(exitCode,0,name);
 return {command:[exe,...args],exitCode,seconds:(Date.now()-started)/1000,externalLog:path,logSha256:sha(bytes),tests:+(bytes.toString('utf8').match(/(?:tests |Ran )(\d+)/)?.[1]||0)};
}
const cached=process.argv.includes('--reuse-checks')?await json(join(docs,'test-comparison-delta91.json')):null;
if(cached)assert.deepEqual(await hashes(),cached.sources,'Cannot reuse checks after production changes');
const checkNames=['components','delta7','delta8','jogAxes'];
const checks=cached?.checks||{components:await check('components-delta91-final',process.execPath,['--test',...nodeTests.map(name=>'webui/docs/'+name)]),delta7:await check('bridge-geometry-delta91-final',python,['-B','-m','unittest','discover','-s','webui/docs','-p','test_*_delta7.py','-v']),delta8:await check('bridge-delta8-delta91-final',python,['-B','-m','unittest','discover','-s','webui/docs','-p','test_bridge_delta8.py','-v']),jogAxes:await check('jog-axes-delta91-final',python,['-B','-m','unittest','discover','-s','webui/docs','-p','test_jog_axes_delta91.py','-v'])};
for(const name of checkNames){assert.equal(checks[name].exitCode,0);assert.equal(sha(await readFile(checks[name].externalLog)),checks[name].logSha256)}
const legacyPath=join(external,'delta91-browser-regressions.json'),legacy=await json(legacyPath);assert.equal(legacy.status,'PASS');assert.equal(legacy.restoration.status,'PASS');assert.deepEqual(legacy.restoration.failures,[]);assert.equal(legacy.runs.length,3);
for(const run of legacy.runs){assert.equal(run.exitCode,0);assert.equal(sha(await readFile(run.log.path)),run.log.sha256)}
for(const [path,hash] of Object.entries(legacy.sourceFiles))assert.equal(sha(await readFile(join(root,path))),hash,'Legacy regression source changed: '+path);
checks.legacyBrowsers={runs:legacy.runs,restoration:legacy.restoration,externalEvidence:legacyPath,evidenceSha256:sha(await readFile(legacyPath))};
const browser=await json(join(external,'slide-qa-delta91.json')),touch=await json(join(external,'touch-scroll-audit-delta91.json')),pixels=await json(join(external,'pixel-comparison-delta91.json'));
assert.equal(browser.status,'PASS');assert.deepEqual(browser.pageErrors,[]);assert.equal(touch.status,'PASS');assert.deepEqual(touch.pageErrors,[]);assert.deepEqual(touch.violations,[]);
const resolveEvidenceSource=path=>path.startsWith('MicroCleaningVision/')?join(root,path):join(project,path);
for(const record of [browser,touch])for(const [path,hash] of Object.entries(record.sourceFiles||{}))assert.equal(sha(await readFile(resolveEvidenceSource(path))),hash,'QA source changed: '+path);
assert.equal(pixels.baseCommit,BASE);assert.equal(pixels.channelTolerance,0);assert.equal(pixels.status,'PASS');assert.deepEqual(pixels.unstableControls,[]);assert.equal(pixels.pairs.length,13);for(const pair of pixels.pairs){assert.equal(pair.changedPixels,0,pair.label);assert.equal(pair.outsideApprovedPixels,0,pair.label);assert.equal(pair.maximumChannelDelta,0,pair.label);assert.deepEqual(pair.approvedRegions,[]);for(const control of Object.values(pair.control||{})){assert.equal(control.changedPixels,0,pair.label+' repeatability');for(const key of ['baseline','repeatedBaseline','difference'])assert.equal(sha(await readFile(control[key])),control.sha256[key],pair.label+' control artifact')}}assert.deepEqual(pixels.sourcesBefore,pixels.sourcesAfter);assert.deepEqual(pixels.pageErrors,[]);
for(const [path,hash] of Object.entries(pixels.sourcesAfter))assert.equal(sha(await readFile(resolveEvidenceSource(path))),hash,'Pixel source changed: '+path);
for(const pair of pixels.pairs)for(const key of ['baseline','current','difference','dom'])assert.equal(sha(await readFile(pair[key])),pair.sha256[key],'Pixel artifact changed: '+pair.label+' '+key);
const formalNames=['qa-delta91-slide-dual-drag.png','qa-delta91-slide-pending.png','qa-delta91-slide-sprayed.png'];
assert.deepEqual(browser.captures.map(capture=>capture.file).sort(),formalNames.sort());
for(const capture of browser.captures){const bytes=await readFile(join(docs,capture.file));assert.equal(sha(bytes),capture.sha256,capture.file);assert.deepEqual([bytes.readUInt32BE(16),bytes.readUInt32BE(20)],[1920,1080])}
const sources=await hashes();assert.deepEqual(sources,finalMetadata.sourceFiles,'Production changed after the final full suite');

const relocationPath=join(external,'runtime-output-relocation.json'),relocation=await json(relocationPath);
assert.equal(relocation.status,'PASS');let relocatedFiles=0;
for(const entry of relocation.relocations){
 assert.ok(resolve(entry.from).startsWith(resolve(project,'output/web_kiosk_delta7')+sep));
 assert.ok(resolve(entry.to).startsWith(resolve(external,'runtime-output')+sep));
 for(const file of entry.files){assert.equal(sha(await readFile(join(entry.to,file.relative))),file.sha256);relocatedFiles++}
}
assert.equal(relocatedFiles,relocation.fileCount);
const fullAttempts=[];
for(const name of (await readdir(external)).filter(name=>/^full-run-delta91-\d{4}-.*\.json$/.test(name)).sort()){
 const path=join(external,name),bytes=await readFile(path),attempt=JSON.parse(bytes);
 assert.equal(resolve(attempt.cwd),project);assert.deepEqual(attempt.sourceFiles,sources,'Attempt source binding');
 assert.equal(sha(await readFile(attempt.externalLog)),attempt.logSha256);
 fullAttempts.push({metadata:path,metadataSha256:sha(bytes),externalLog:attempt.externalLog,logSha256:attempt.logSha256,exitCode:attempt.exitCode,wallSeconds:attempt.wallSeconds,complete:!!(attempt.tests&&attempt.summary),...(attempt.tests?{tests:attempt.tests,summary:attempt.summary}:{}),...(attempt.incompleteReason?{incompleteReason:attempt.incompleteReason}:{})});
}
assert.ok(fullAttempts.some(attempt=>attempt.complete&&attempt.logSha256===sha(finalBytes)));

const pixelReview=pixels.pairs.some(pair=>pair.status==='REVIEW_REQUIRED')?'REVIEW_REQUIRED':'PASS';
const result={baseCommit:BASE,branch:BRANCH,evidence:'synthetic_ui_scenario',physical_effect_verified:false,baseline:{...baseline,logSha256:sha(baselineBytes),externalLog:baselinePath,metadata:baselineMetadata},final:{...final,log:'full-tests-gaming-delta91-final.log',logSha256:sha(finalBytes),metadata:finalMetadata,fullSuiteCompleted:true},addedFailures,removedFailures,inventory:{identical:true,count:886,baseline:originalInventory.test_ids,final:finalInventory.test_ids,missingTests,addedTests},fullAttempts,evidenceRelocation:{metadata:relocationPath,metadataSha256:sha(await readFile(relocationPath)),directories:relocation.directoryCount,files:relocatedFiles,allHashesVerified:true},scope:{protectedCount,oldEvidenceCount,onlyApprovedPathsChanged:true,approvedCore,bridgeProtection,historyTrapAndPinPreserved:true,revisedOldDocs:[...revisedOldDocs]},checks,browser,touch,pixels,screenshots:browser.captures,sources,pythonComparison:'PASS',slideInteraction:'PASS',touchScrollAudit:'PASS',legacyRegressions:'PASS',pixelReview,finalAcceptance:pixelReview==='PASS'?'PASS':'REVIEW_REQUIRED',humanTouchscreenAcceptance:'NOT_PERFORMED',hardwareAcceptance:'NOT_PERFORMED',evidencePolicy:'Only final acceptance/comparison/full log, three formal QA PNGs, product files and new/revised scripts are committed. Baselines, attempts, intermediate logs, old-doc backups and raw pixel pairs stay external.'};
await writeFile(join(docs,'test-comparison-delta91.json'),JSON.stringify(result,null,2)+'\n');
console.log(JSON.stringify({pythonComparison:result.pythonComparison,addedFailures,removedFailures,missingTests,addedTests,protectedCount,oldEvidenceCount,pixelReview,tests:Object.fromEntries(checkNames.map(name=>[name,checks[name].tests]))},null,2));
