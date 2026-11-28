// Compare the immutable Delta 7 baseline to the final testcase inventory and
// enforce protected-path plus interaction-shell/style invariants.
// Usage: node webui/docs/compare-tests-delta7.mjs [--baseline-only]
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {readFile,writeFile} from 'node:fs/promises';
import {dirname,join,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

const docs=dirname(fileURLToPath(import.meta.url)),project=resolve(docs,'../..'),root=resolve(project,'..');
const only=process.argv.includes('--baseline-only');
const BASE='64e0283',BASE_FULL='64e028395e8047c1822466b90899e7f7ae42862f';
const baselineLog='baseline-gaming-delta7.log',finalLog='full-tests-gaming-delta7-final.log';
const BRIDGE_PATH='MicroCleaningVision/demo/web_bridge.py';
const sha=b=>createHash('sha256').update(b).digest('hex');
const git=(...args)=>execFileSync('git',args,{cwd:root,encoding:'utf8'}).trim();
const gitBytes=(...args)=>execFileSync('git',args,{cwd:root});
const decode=b=>b[0]===255&&b[1]===254?b.toString('utf16le').replace(/^\uFEFF/,''):b.toString('utf8').replace(/^\uFEFF/,'');
function parseSuite(text,label,inventory){
 text=text.replace(/\r/g,'').replace(/\u001b\[[0-?]*[ -/]*[@-~]/g,'');
 const run=[...text.matchAll(/^Ran (\d+) tests in ([\d.]+)s\s*$/gm)].at(-1);
 assert.ok(run,`${label}: missing unittest summary`);
 const summary=[...text.matchAll(/^(FAILED \([^\n]*\)|OK(?: \([^\n]*\))?)\s*$/gm)].at(-1)?.[1];
 assert.ok(summary,`${label}: missing terminal summary`);
 const counts={failures:+(summary.match(/failures=(\d+)/)?.[1]||0),errors:+(summary.match(/errors=(\d+)/)?.[1]||0),skipped:+(summary.match(/skipped=(\d+)/)?.[1]||0)};
 const ids=[...text.matchAll(/^(test_[^\s(]+\s+\([^\r\n)]+\))(?:\s+\.\.\..*)?\s*$/gm)].map(m=>m[1]);
 const testIds=inventory||ids;
 assert.equal(testIds.length,+run[1],`${label}: IDs do not match Ran count`);
 assert.equal(new Set(testIds).size,testIds.length,`${label}: duplicate IDs`);
 const lines=text.split('\n'),failures=[];
 for(let i=0;i<lines.length;i++){
  const h=lines[i].match(/^(FAIL|ERROR):\s+(test_[^\r\n]*)$/);if(!h)continue;
  let title=h[2].trim();
  for(let j=i+1;j<lines.length&&!/^-{20,}\s*$/.test(lines[j]);j++)title+=lines[j].trim();
  const id=testIds.filter(x=>title.startsWith(x)).sort((a,b)=>b.length-a.length)[0];
  assert.ok(id,`${label}: unmatched failure heading ${title}`);
  failures.push(`${h[1]}: ${id}${title.slice(id.length)}`);
 }
 failures.sort();assert.equal(failures.length,counts.failures+counts.errors,`${label}: failure headings/count differ`);
 return {tests:+run[1],seconds:+run[2],summary,...counts,testIds,failureSet:failures};
}
const allowed=p=>p.startsWith('MicroCleaningVision/webui/')||p===BRIDGE_PATH;
function method(source,name,next){const start=source.indexOf(name);assert.notEqual(start,-1,name);const end=source.indexOf(next,start+name.length);assert.notEqual(end,-1,next);return source.slice(start,end);}
async function invariants(manifest){
 const base=`${BASE}:MicroCleaningVision/webui/`;
 const seed=git('show',`${base}app.js`).replace(/\r/g,''),app=(await readFile(join(project,'webui/app.js'),'utf8')).replace(/\r/g,'');
 // Delta 5 browser history interception is preserved verbatim from Delta 6.
 const historyStart='// Views share one history entry.';
 assert.equal(method(app,historyStart,'let scale;'),method(seed,historyStart,'let scale;'));
 assert.match(app,/window\.removeEventListener\('popstate',this\.historyTrap\)/);
 assert.equal(method(app,'openPin(){','\nshowOverlay(html){'),method(seed,'openPin(){','\nshowOverlay(html){'));
 assert.match(app,/this\.holdTimer=setTimeout\([\s\S]*?4000\)/);
 assert.match(app,/Math\.hypot\([^\n]+>12/);
 // Legacy global visual files remain byte-identical. The editor must scope its
 // additions in new files so untouched views retain the baseline cascade.
 for(const file of ['styles.css','tokens.css']){
  const path=`MicroCleaningVision/webui/${file}`,entry=manifest.files.find(f=>f.path===path);
  assert.ok(entry,`${file}: missing pre-edit checkout hash`);
  const current=await readFile(join(project,'webui',file));
  assert.equal(sha(current),entry.sha256,`${file} raw bytes changed since baseline checkout`);
  assert.equal(git('rev-parse',`HEAD:${path}`),git('rev-parse',`${BASE}:${path}`),`${file} Git blob changed from ${BASE}`);
  const original=gitBytes('show',`${base}${file}`).toString('utf8').replace(/\r\n/g,'\n');
  assert.equal(current.toString('utf8').replace(/\r\n/g,'\n'),original,`${file} content changed from ${BASE}`);
 }
 return {historyTrapByteSliceUnchanged:true,popstateCleanupPresent:true,pinOpenLogicByteSliceUnchanged:true,
  holdDuration4000ms:true,movementGuard12px:true,stylesCssRawBytesAndGitBlobUnchanged:true,tokensCssRawBytesAndGitBlobUnchanged:true};
}
async function bridgeInvariants(){
 const base=git('show',`${BASE}:${BRIDGE_PATH}`).replace(/\r/g,'');
 const current=(await readFile(join(root,BRIDGE_PATH),'utf8')).replace(/\r/g,'');
 const blocks=[
  ['Mock area table and verdict','PASS_RATE =','class IntentError('],
  ['adjustment entry','    def _adjust_enter(self):','    def _adjust_delta('],
  ['adjustment delta ledger','    def _adjust_delta(self, dx, dy):','    def _adjust_finish('],
  ['adjustment finalization','    def _adjust_finish(self, outcome):','    def _adjust_action('],
  ['adjustment actions','    def _adjust_action(self, action):','    def _frame(self):'],
  ['zero position operation','    def _zero(self, generation):','    def _jog(self, generation, intent, *, rollback=False):'],
  ['jog worker','    def _jog(self, generation, intent, *, rollback=False):','    @staticmethod\n    def _target('],
  ['stop and confirm dispatch','            if action == "stop":','            elif action == "maintenance.unlock":'],
  ['PIN authentication and rate limit','            elif action == "maintenance.unlock":','            elif action == "maintenance.action":'],
  ['maintenance command gate','            elif action == "maintenance.action":','            else:\n                if self.worker_busy:'],
  ['zero/arm/disarm/jog dispatch','                if action == "zero":','                elif action == "camera.open":'],
  ['legacy coordinate-only manual target dispatch','                elif action == "target.add":','                elif action == "target.close":'],
  ['clean dispatch','                elif action == "clean":','                elif action == "recheck.rewash":'],
  ['HTTP origin/token guard','    def _allowed(self, *, write=False):','    def _headers(self, status, mime):'],
  ['HTTP security headers','    def _headers(self, status, mime):','    def _json(self, status, payload):'],
  ['HTTP GET routes','    def do_GET(self):','    def do_POST(self):'],
  ['HTTP POST routes','    def do_POST(self):','\ndef main():'],
 ];
 const protectedBlocks=[];
 for(const [name,start,end] of blocks){
  const original=method(base,start,end),actual=method(current,start,end);
  assert.equal(actual,original,`approved bridge exception changed protected block: ${name}`);
  protectedBlocks.push({name,sha256:sha(Buffer.from(actual))});
 }
 return {path:BRIDGE_PATH,allowedOnlyAsShapeAdapter:true,protectedBlocks};
}
async function main(){
 const manifest=JSON.parse(await readFile(join(docs,'baseline-source-delta7.json'),'utf8'));
 const baselineInventory=JSON.parse(await readFile(join(docs,'baseline-inventory-delta7.json'),'utf8'));
 assert.equal(manifest.baseCommit,BASE);assert.equal(manifest.baseCommitFull,BASE_FULL);
 assert.equal(baselineInventory.baseCommitFull,BASE_FULL);
 const tree=execFileSync('git',['ls-tree','-r','-z','--full-tree',BASE],{cwd:root,encoding:'utf8'}).split('\0').filter(Boolean);
 assert.equal(tree.length,manifest.trackedEntries);assert.equal(manifest.files.length,tree.length);
 const manifestFiles=new Map(manifest.files.map(f=>[f.path,f]));
 for(const record of tree){const [header,path]=record.split('\t'),[mode,kind,objectId]=header.split(' '),entry=manifestFiles.get(path);assert.ok(entry,path);assert.equal(entry.gitObject,objectId,path);assert.equal(entry.mode,mode,path);assert.equal(entry.kind,kind,path);}
 const changed=git('diff','--name-only',BASE,'--').split('\n').filter(Boolean);
 const untracked=git('ls-files','--others','--exclude-standard').split('\n').filter(Boolean);
 const paths=[...new Set([...changed,...untracked])].sort();assert.deepEqual(paths.filter(p=>!allowed(p)),[],'changes outside webui and the single approved bridge file');
 const protectedFiles=manifest.files.filter(x=>!allowed(x.path));
 for(const item of protectedFiles){
  if(item.kind==='commit'){assert.equal(git('rev-parse',`HEAD:${item.path}`),item.gitObject);continue;}
  assert.equal(sha(await readFile(join(root,item.path))),item.sha256,`${item.path}: protected bytes changed`);
 }
 const baselineBytes=await readFile(join(docs,baselineLog));
 const baseline=parseSuite(decode(baselineBytes),'baseline',baselineInventory.testIds);
 const output={baseCommit:BASE,baseCommitFull:BASE_FULL,sourceSnapshot:manifest.sourceSnapshot,
  mode:only?'baseline-only':'final',finalAcceptance:only?'NOT_RUN':'PASS',baselineInventory:'baseline-inventory-delta7.json',baselineLog,
  command:`${manifest.interpreter} -B -m unittest discover -s test -p 'test*.py'`,
  finalCommand:`${manifest.interpreter} -B -m unittest discover -s test -p 'test*.py'`,
  baselineLogMetadata:{sha256:sha(baselineBytes),encoding:'UTF-8 bytes captured from the test process',rawLogPreserved:true},
  environment:{python:manifest.python,interpreter:manifest.interpreter,packages:manifest.packages,node:process.version},
  protectedPathsUnchanged:true,protectedTrackedFilesChecked:protectedFiles.length,
  pathPolicy:{allowedRoot:'MicroCleaningVision/webui/',approvedSingleBridgeException:BRIDGE_PATH,
   bridgeProtectedBlocks:'byte-identical to 64e0283, including area table/verdict, PASS_RATE, motion/jog/PIN and HTTP guards'},changedPaths:paths};
 assert.deepEqual(baseline.failureSet,JSON.parse(await readFile(join(docs,'baseline-results-delta7.json'),'utf8')).failureSet.sort(),'baseline failure set differs from captured result');
 output.baseline=baseline;
 output.invariants=await invariants(manifest);
 output.bridgeInvariants=await bridgeInvariants();
 if(!only){
  const finalInventory=JSON.parse(await readFile(join(docs,'final-inventory-delta7.json'),'utf8'));
  assert.equal(finalInventory.tests,baselineInventory.tests,'final discovered testcase count changed');
  assert.equal(finalInventory.testIds.length,baselineInventory.testIds.length);
  const bytes=await readFile(join(docs,finalLog)),raw=decode(bytes);
  const completed=/^Ran \d+ tests in [\d.]+s\s*$/m.test(raw.replace(/\r/g,''));
  const delivery=completed?parseSuite(raw,'Delta 7',finalInventory.testIds):null;
  output.finalInventory='final-inventory-delta7.json';output.deliveryLog=finalLog;output.deliveryLogMetadata={sha256:sha(bytes),encoding:bytes[0]===255?'UTF-16LE':'UTF-8'};
  const b=new Set(baseline.testIds),d=new Set(finalInventory.testIds);
  output.missingTests=[...b].filter(x=>!d.has(x)).sort();output.addedTests=[...d].filter(x=>!b.has(x)).sort();
  assert.deepEqual(output.missingTests,[]);assert.deepEqual(output.addedTests,[]);
  output.testInventoryComparison='PASS';output.fullSuiteCompleted=completed;
  output.addedFailures=delivery?delivery.failureSet.filter(x=>!baseline.failureSet.includes(x)):null;
  output.removedFailures=delivery?baseline.failureSet.filter(x=>!delivery.failureSet.includes(x)):null;
  output.delta7=delivery;output.pythonComparison=delivery?'PASS':'INCOMPLETE';
  const optionalJson=async file=>{try{return JSON.parse(await readFile(join(docs,file),'utf8'))}catch(error){if(error.code==='ENOENT')return null;throw error}};
  if(!delivery){
   output.reason='A complete final unittest summary is missing; failure-set comparison is unavailable, not an empty set.';
   const runs=await optionalJson('full-tests-runs-delta7.json');
   output.fullSuiteAttempts=runs?.attempts||[];
  }
  const editor=await optionalJson('editor-lifecycle-delta7.json');
  const lifecycle=await optionalJson('lifecycle-delta7.json');
  const pixels=await optionalJson('pixel-comparison-delta7.json');
  const integrity=await optionalJson('evidence-integrity-delta7.json');
  const integrityMismatches=[];
  if(!integrity)integrityMismatches.push({kind:'missing_manifest',file:'evidence-integrity-delta7.json'});
  for(const binding of integrity?.sourceBindings||[]){
   const actual=sha(await readFile(join(project,binding.file)));
   if(actual!==binding.sha256)integrityMismatches.push({kind:'source_hash',file:binding.file,evidence:binding.evidence,expected:binding.sha256,actual});
  }
  for(const capture of integrity?.captures||[]){
   const actual=sha(await readFile(join(docs,capture.file)));
   if(actual!==capture.sha256)integrityMismatches.push({kind:'capture_hash',file:capture.file,expected:capture.sha256,actual});
  }
  output.evidenceIntegrity={manifest:integrity?.integrity||'MISSING',sourceBindingsChecked:integrity?.sourceBindings?.length||0,
   capturesChecked:integrity?.captures?.length||0,mismatches:integrityMismatches};
  output.integrationEvidence={
   editorLifecycle:{file:'editor-lifecycle-delta7.json',available:!!editor,integration:editor?.integration||'NOT_RUN'},
   lifecycle:{file:'lifecycle-delta7.json',available:!!lifecycle,pageErrors:lifecycle?.pageErrors||null},
   pixels:{file:'pixel-comparison-delta7.json',available:!!pixels,strictAcceptance:pixels?.strictAcceptance||'NOT_RUN'}
  };
  const integrationPass=editor?.integration==='PASS'&&lifecycle&&Array.isArray(lifecycle.pageErrors)&&lifecycle.pageErrors.length===0;
  const failureSetPass=delivery&&Array.isArray(output.addedFailures)&&output.addedFailures.length===0;
  const nonPixelGatesPass=!!delivery&&failureSetPass&&integrationPass&&integrity?.integrity==='PASS'&&integrityMismatches.length===0;
  output.pixelReviewAllowedForAcceptance=true;
  output.finalAcceptance=!nonPixelGatesPass?'INCOMPLETE':pixels?.strictAcceptance==='PASS'?'PASS':pixels?.strictAcceptance==='REVIEW_REQUIRED'?'REVIEW_REQUIRED':'INCOMPLETE';
 }
 await writeFile(join(docs,'test-comparison-delta7.json'),JSON.stringify(output,null,2)+'\n');
 console.log(JSON.stringify({mode:output.mode,finalAcceptance:output.finalAcceptance,pythonComparison:output.pythonComparison,
  baseline:{tests:baseline.tests,summary:baseline.summary,failureSet:baseline.failureSet},
  final:output.delta7?{tests:output.delta7.tests,summary:output.delta7.summary,addedFailures:output.addedFailures,missingTests:output.missingTests,addedTests:output.addedTests}:undefined,
  fullSuiteCompleted:output.fullSuiteCompleted,addedFailures:output.addedFailures,fullSuiteAttempts:output.fullSuiteAttempts,
  protectedTrackedFilesChecked:output.protectedTrackedFilesChecked,pathPolicy:output.pathPolicy,
  bridgeInvariants:output.bridgeInvariants,changedPaths:paths,invariants:output.invariants,
  integrationEvidence:output.integrationEvidence,evidenceIntegrity:output.evidenceIntegrity,output:'test-comparison-delta7.json'},null,2));
 if(!only&&!['PASS','REVIEW_REQUIRED'].includes(output.finalAcceptance))process.exitCode=1;
}
main().catch(error=>{console.error(error.stack||error);process.exitCode=1});
