// Compare the untouched Delta 6 Python baseline with the exact final testcase set.
// Usage: node webui/docs/compare-tests-delta6.mjs [--baseline-only]
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {readFile,writeFile} from 'node:fs/promises';
import {dirname,join,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

const docs=dirname(fileURLToPath(import.meta.url)),project=resolve(docs,'../..'),root=resolve(project,'..');
const only=process.argv.includes('--baseline-only');
const baselineLog='baseline-gaming-delta6.log',finalLog='full-tests-gaming-delta6.log';
const sha=b=>createHash('sha256').update(b).digest('hex');
const git=(...args)=>execFileSync('git',args,{cwd:root,encoding:'utf8'}).trim();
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
const allowed=p=>p.startsWith('MicroCleaningVision/webui/');
function method(source,name,next){const start=source.indexOf(name);assert.notEqual(start,-1,name);const end=source.indexOf(next,start+name.length);assert.notEqual(end,-1,next);return source.slice(start,end).trimEnd();}
async function invariants(){
 const seed=git('show','ca67322:MicroCleaningVision/webui/app.js').replace(/\r/g,'');
 const app=(await readFile(join(project,'webui/app.js'),'utf8')).replace(/\r/g,'');
 // Gesture-history code must remain byte-for-byte after newline normalization.
 const historyStart="// Views share one history entry.";
 assert.equal(method(app,historyStart,'let scale;'),method(seed,historyStart,'let scale;'));
 assert.match(app,/window\.removeEventListener\('popstate',this\.historyTrap\)/);
 assert.equal(method(app,'openPin(){','\nshowOverlay(html){').replace(/\s+/g,' '),method(seed,'openPin(){','\nshowOverlay(html){').replace(/\s+/g,' '),'PIN opening logic changed');
 // Hold timer and movement guard remain exactly 4 s / 12 px in the shell.
 assert.match(app,/this\.holdTimer=setTimeout\([\s\S]*?4000\)/);
 assert.match(app,/Math\.hypot\([^\n]+>12/);
 const oldCss=git('show','ca67322:MicroCleaningVision/webui/styles.css').replace(/\r/g,'');
 const css=(await readFile(join(project,'webui/styles.css'),'utf8')).replace(/\r/g,'');
 assert.ok(css.startsWith(oldCss),'original static CSS must remain verbatim');
 const oldTokens=git('show','ca67322:MicroCleaningVision/webui/tokens.css');
 const tokens=await readFile(join(project,'webui/tokens.css'),'utf8');
 const declarations=text=>new Map([...text.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)].map(m=>[m[1],m[2].trim()]));
 const current=declarations(tokens);for(const [name,value] of declarations(oldTokens))assert.equal(current.get(name),value,'legacy token changed: '+name);
 return {historyTrapUnchanged:true,popstateCleanupPresent:true,pinOpenLogicUnchanged:true,holdDuration4000ms:true,movementGuard12px:true,originalStaticCssUnchanged:true,legacyTokenValuesUnchanged:true};
}
async function main(){
 const manifest=JSON.parse(await readFile(join(docs,'baseline-source-delta6.json'),'utf8'));
 const inventory=JSON.parse(await readFile(join(docs,'baseline-inventory-delta6.json'),'utf8'));
 assert.equal(manifest.baseCommit,'ca67322');assert.equal(manifest.baseCommitFull,'ca6732221cf8c7632baade7c52dc69a029c17244');
 const tree=execFileSync('git',['ls-tree','-r','-z','--full-tree','ca67322'],{cwd:root,encoding:'utf8'}).split('\0').filter(Boolean);
 assert.equal(tree.length,manifest.trackedEntries);
 assert.equal(manifest.files.length,tree.length);
 for(const record of tree){const [header,path]=record.split('\t'),[mode,kind,gitObject]=header.split(' ');const entry=manifest.files.find(f=>f.path===path);assert.ok(entry,path);assert.equal(entry.gitObject,gitObject,path);assert.equal(entry.mode,mode,path);assert.equal(entry.kind,kind,path);}
 const changed=git('diff','--name-only','ca67322','--').split('\n').filter(Boolean);
 const untracked=git('ls-files','--others','--exclude-standard').split('\n').filter(Boolean);
 const paths=[...new Set([...changed,...untracked])].sort();assert.deepEqual(paths.filter(p=>!allowed(p)),[],'changes outside webui');
 const protectedFiles=manifest.files.filter(x=>!allowed(x.path));
 for(const item of protectedFiles){
  if(item.kind==='commit'){assert.equal(git('rev-parse',`HEAD:${item.path}`),item.gitObject);continue;}
  assert.equal(sha(await readFile(join(root,item.path))),item.sha256,`${item.path}: protected bytes changed`);
 }
 const baselineBytes=await readFile(join(docs,baselineLog));
 const baseline=parseSuite(decode(baselineBytes),'baseline',inventory.testIds);
 const output={baseCommit:manifest.baseCommit,baseCommitFull:manifest.baseCommitFull,sourceSnapshot:manifest.sourceSnapshot,
  mode:only?'baseline-only':'final',finalAcceptance:only?'NOT_RUN':'PASS',baselineInventory:'baseline-inventory-delta6.json',baselineLog,
  command:`${manifest.interpreter} -B -m unittest discover -s test -p 'test*.py'`,
  finalCommand:`${manifest.interpreter} -B -m unittest discover -s test -p 'test*.py'`,
  baselineLogMetadata:{sha256:sha(baselineBytes),encoding:baselineBytes[0]===255?'UTF-16LE PowerShell capture':'UTF-8',capture:'Original baseline file preserved; terminal summary and testcase IDs parsed; Chinese child output may contain prior shell decoding replacement characters'},
  environment:{python:manifest.python,interpreter:manifest.interpreter,packages:manifest.packages,node:process.version},baseline,
  protectedPathsUnchanged:true,protectedTrackedFilesChecked:protectedFiles.length,changedPaths:paths,deliveryLog:only?null:finalLog};
 if(!only){
  const finalInventory=JSON.parse(await readFile(join(docs,'final-inventory-delta6.json'),'utf8'));
  const bytes=await readFile(join(docs,finalLog)),delivery=parseSuite(decode(bytes),'Delta 6',finalInventory.testIds);
  output.finalInventory='final-inventory-delta6.json';
  const b=new Set(baseline.testIds),d=new Set(delivery.testIds);
  output.missingTests=[...b].filter(x=>!d.has(x)).sort();output.addedTests=[...d].filter(x=>!b.has(x)).sort();
  assert.deepEqual(output.missingTests,[]);assert.deepEqual(output.addedTests,[]);
  output.addedFailures=delivery.failureSet.filter(x=>!baseline.failureSet.includes(x));
  output.removedFailures=baseline.failureSet.filter(x=>!delivery.failureSet.includes(x));
  assert.deepEqual(output.addedFailures,[],'new Python failures');
  output.delta6=delivery;output.deliveryLogMetadata={sha256:sha(bytes),encoding:bytes[0]===255?'UTF-16LE PowerShell capture':'UTF-8'};output.invariants=await invariants();
  const interaction=JSON.parse(await readFile(join(docs,'interactions-delta6.json'),'utf8'));
  const gestures=JSON.parse(await readFile(join(docs,'lifecycle-delta6.json'),'utf8'));
  const pixels=JSON.parse(await readFile(join(docs,'pixel-comparison-delta6.json'),'utf8'));
  for(const qa of [interaction,gestures]){
   assert.deepEqual(qa.pageErrors,[]);assert.equal(qa.evidence,'synthetic_ui_scenario');assert.equal(qa.physical_effect_verified,false);
   for(const [path,hash] of Object.entries(qa.sourceFiles))assert.equal(sha(await readFile(join(project,path))),hash,'QA source mismatch: '+path);
  }
  for(const capture of [...interaction.screenshots,...gestures.captures])assert.equal(sha(await readFile(join(docs,capture.file))),capture.sha256,'screenshot changed: '+capture.file);
  assert.equal(pixels.screens.length,7);assert.equal(pixels.layout_styles_copy_equal,true);
  output.qa={available:true,evidence:'synthetic_ui_scenario',physical_effect_verified:false,pageErrors:[],
   interactions:'interactions-delta6.json',gestures:'lifecycle-delta6.json',pixels:'pixel-comparison-delta6.json',
   comparedScreens:7,screenshotHashesVerified:interaction.screenshots.length+gestures.captures.length,
   strictPixelAcceptance:pixels.strictAcceptance,remainingPixelDifferences:pixels.unexpected_pixels};
  output.pythonComparison='PASS';if(pixels.strictAcceptance!=='PASS')output.finalAcceptance='REVIEW_REQUIRED';
 }
 await writeFile(join(docs,'test-comparison-delta6.json'),JSON.stringify(output,null,2)+'\n');
 console.log(JSON.stringify({mode:output.mode,finalAcceptance:output.finalAcceptance,pythonComparison:output.pythonComparison,baseline:{tests:baseline.tests,summary:baseline.summary,failureSet:baseline.failureSet},
  final:output.delta6?{tests:output.delta6.tests,summary:output.delta6.summary,addedFailures:output.addedFailures,missingTests:output.missingTests,addedTests:output.addedTests}:undefined,
  protectedTrackedFilesChecked:output.protectedTrackedFilesChecked,qa:output.qa,output:'test-comparison-delta6.json'},null,2));
 if(!only&&output.finalAcceptance!=='PASS')process.exitCode=1;
}
main().catch(error=>{console.error(error.stack||error);process.exitCode=1});
