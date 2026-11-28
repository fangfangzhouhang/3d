// Compare Delta 3 full-suite logs and verify the source-boundary invariants.
// --baseline-only validates and records the untouched baseline without requiring
// delivery logs or browser QA artifacts to exist yet.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {readFile,writeFile} from 'node:fs/promises';
import {dirname,join,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

const docs=dirname(fileURLToPath(import.meta.url));
const project=resolve(docs,'../..');
const repoRoot=resolve(project,'..');
const baselineOnly=process.argv.includes('--baseline-only');
const baselineLog='baseline-gaming-delta3.log';
const deliveryLog='full-tests-gaming-delta3.log';
const sourceFile='baseline-source-delta3.json';
const resultFile='test-comparison-delta3.json';
const expectedBase='ea3e4f4ea3e455b61dc3810da09b3cd7c661dc07';
const expectedTrackedEntries=481;
const sha256=bytes=>createHash('sha256').update(bytes).digest('hex');
const git=(...args)=>execFileSync('git',args,{cwd:repoRoot,encoding:'utf8'}).trim();
const readText=async path=>(await readFile(join(docs,path),'utf8')).replace(/\r/g,'');

function suite(text,label){
 const normalized=text.replace(/\r/g,'').replace(/\u001b\[[0-?]*[ -/]*[@-~]/g,'');
 const lines=normalized.split('\n');
 const run=[...normalized.matchAll(/^Ran (\d+) tests in ([\d.]+)s\s*$/gm)].at(-1);
 assert.ok(run,`${label}: missing complete unittest summary`);
 const summary=[...normalized.matchAll(/^(FAILED \([^\n]*\)|OK(?: \([^\n]*\))?)\s*$/gm)].at(-1)?.[1];
 assert.ok(summary,`${label}: missing OK/FAILED summary`);
 const counts={failures:Number(summary.match(/failures=(\d+)/)?.[1]||0),
  errors:Number(summary.match(/errors=(\d+)/)?.[1]||0),
  skipped:Number(summary.match(/skipped=(\d+)/)?.[1]||0)};

 // unittest's verbose line can be split by test stdout: the full ID is on a
 // line by itself, and the following diagnostic line ends with "... ok".
 // Capture the ID whether or not that same line contains the status suffix.
 const testIds=[];
 const testLine=/^(test_[^\s(]+\s+\([^\r\n)]+\))(?:\s+\.\.\..*)?\s*$/;
 for(const line of lines){
  const match=line.match(testLine);
  if(match)testIds.push(match[1]);
 }
 assert.equal(testIds.length,Number(run[1]),`${label}: parsed testcase ID count must match Ran count`);
 const duplicateIds=testIds.filter((id,index)=>testIds.indexOf(id)!==index);
 assert.deepEqual(duplicateIds,[],`${label}: duplicate testcase IDs make the run ambiguous`);

 // Failure summaries wrap long names at the console width. Join only lines
 // inside a FAIL/ERROR heading, stopping before unittest's dashed traceback
 // separator. Preserve the parent ID and any trailing subTest label.
 const failureSet=[];
 for(let i=0;i<lines.length;i++){
  const head=lines[i].match(/^(FAIL|ERROR):\s+(test_[^\r\n]*)$/);
  if(!head)continue;
  let title=head[2].trim();
  for(let j=i+1;j<lines.length&&!/^-{20,}\s*$/.test(lines[j]);j++){
   assert.ok(!/^(?:FAIL|ERROR):\s+test_/.test(lines[j]),`${label}: malformed wrapped failure header`);
   assert.ok(!/^Ran \d+ tests in /.test(lines[j]),`${label}: unterminated failure header`);
   title+=lines[j].trim();
  }
  const base=testIds.filter(id=>title.startsWith(id)).sort((a,b)=>b.length-a.length)[0];
  assert.ok(base,`${label}: failure header did not match a parsed testcase ID: ${title}`);
  const suffix=title.slice(base.length);
  assert.ok(suffix===''||/^\s+\(.+\)$/.test(suffix),`${label}: unexpected failure suffix: ${suffix}`);
  failureSet.push(`${head[1]}: ${base}${suffix}`);
 }
 failureSet.sort();
 assert.equal(failureSet.length,counts.failures+counts.errors,
  `${label}: FAIL/ERROR headers must account for every summary failure/error, including subtests`);
 return {tests:Number(run[1]),seconds:Number(run[2]),summary, ...counts,testIds,failureSet};
}

function allowedPath(path){
 return path==='MicroCleaningVision/demo/web_bridge.py'||
  /^MicroCleaningVision\/test\/test_web_bridge[^/]*\.py$/.test(path)||
  (path.startsWith('MicroCleaningVision/webui/')&&path!=='MicroCleaningVision/webui/tokens.css');
}
function bridgeTestId(id){
 return /\((?:[A-Za-z0-9_]+\.)*test_web_bridge[^.]*\.[A-Za-z_][\w]*\./.test(id);
}
function blockAfter(source,anchor,nextAtSameIndent=null){
 const lines=source.split('\n');
 const start=lines.findIndex(line=>anchor.test(line));
 assert.notEqual(start,-1,`Protected source block not found: ${anchor}`);
 let end=lines.length;
 if(nextAtSameIndent)for(let i=start+1;i<lines.length;i++)if(nextAtSameIndent.test(lines[i])){end=i;break;}
 return lines.slice(start,end).join('\n').trimEnd();
}
function matchingLine(source,regex,label){
 const matches=source.split('\n').filter(line=>regex.test(line));
 assert.ok(matches.length,`Protected source invariant missing: ${label}`);
 return matches;
}
function fontDeclarations(source){
 return [...source.matchAll(/font-family\s*:[^;}]+[;}]/gi)].map(match=>match[0].replace(/\s+/g,' ').trim());
}
function verifyProtectedSources(manifest){
 assert.equal(manifest.baseCommit,expectedBase,'baseline source commit differs from approved Delta3 seed');
 assert.equal(manifest.trackedEntries,expectedTrackedEntries,'baseline source manifest expected 481 tracked entries');
 assert.equal(manifest.trackedEntries,manifest.files.length,'baseline source manifest count mismatch');
 const treeBytes=execFileSync('git',['ls-tree','-r','-z','--full-tree',manifest.baseCommit],{cwd:repoRoot});
 const treeEntries=treeBytes.toString('utf8').split('\0').filter(Boolean).map(entry=>{
  const separator=entry.indexOf('\t');
  assert.notEqual(separator,-1,`Malformed git tree entry: ${entry}`);
  const [mode,kind,gitObject]=entry.slice(0,separator).split(' ');
  return {path:entry.slice(separator+1),mode,kind,gitObject};
 });
 assert.equal(treeEntries.length,expectedTrackedEntries,'seed Git tree must contain exactly 481 entries');
 const treeByPath=new Map(treeEntries.map(item=>[item.path,item]));
 assert.equal(treeByPath.size,treeEntries.length,'seed Git tree contains duplicate paths');
 const manifestByPath=new Map(manifest.files.map(item=>[item.path,item]));
 assert.equal(manifestByPath.size,manifest.files.length,'baseline manifest contains duplicate paths');
 assert.deepEqual([...manifestByPath.keys()].sort(),[...treeByPath.keys()].sort(),
  'baseline manifest paths differ from the seed Git tree');
 for(const item of manifest.files){
  const tree=treeByPath.get(item.path);
  assert.equal(item.gitObject,tree.gitObject,`manifest Git object mismatch for ${item.path}`);
  assert.equal(item.kind,tree.kind,`manifest object kind mismatch for ${item.path}`);
  if(item.mode!==undefined)assert.equal(item.mode,tree.mode,`manifest mode mismatch for ${item.path}`);
 }
 execFileSync('git',['merge-base','--is-ancestor',manifest.baseCommit,'HEAD'],{cwd:repoRoot,stdio:'ignore'});
 const changed=git('diff','--name-only',manifest.baseCommit,'--').split('\n').filter(Boolean);
 const untracked=git('ls-files','--others','--exclude-standard').split('\n').filter(Boolean);
 const changedPaths=[...new Set([...changed,...untracked])].sort();
 const forbidden=changedPaths.filter(path=>!allowedPath(path));
 assert.deepEqual(forbidden,[],'Changes outside approved web bridge/tests/webui paths');

 const protectedMismatches=[];
 for(const item of manifest.files){
  if(allowedPath(item.path))continue;
  if(item.kind==='commit'){
   const headObject=git('rev-parse',`HEAD:${item.path}`);
   const indexLine=git('ls-files','-s','--',item.path);
   const indexObject=indexLine.match(/^160000 ([0-9a-f]+) 0\t/)?.[1];
   if(headObject!==item.gitObject||indexObject!==item.gitObject)
    protectedMismatches.push({path:item.path,reason:'gitlink differs from seed HEAD or index'});
   continue;
  }
  try{
   const bytes=awaitReadSync(join(repoRoot,item.path));
   if(sha256(bytes)!==item.sha256)protectedMismatches.push({path:item.path,reason:'SHA-256 differs from seed manifest'});
  }catch(error){protectedMismatches.push({path:item.path,reason:`unreadable: ${error.message}`});}
 }
 assert.deepEqual(protectedMismatches,[],'Protected tracked files changed or disappeared');

 const readSeed=path=>git('show',`${manifest.baseCommit}:${path}`).replace(/\r/g,'');
 const seedBridge=readSeed('MicroCleaningVision/demo/web_bridge.py');
 const currentBridge=awaitReadSync(join(project,'demo/web_bridge.py')).toString('utf8').replace(/\r/g,'');
 const serverStart=/^class Server\(/;
 const seedHttp=blockAfter(seedBridge,serverStart);
 const currentHttp=blockAfter(currentBridge,serverStart);
 assert.equal(currentHttp,seedHttp,'HTTP Server/Handler/main implementation changed');
 const tokenLine=/^\s*self\.token\s*=.*$/;
 assert.deepEqual(matchingLine(currentBridge,tokenLine,'session token creation'),
  matchingLine(seedBridge,tokenLine,'session token creation'),'session token creation changed');
 const seedPin=blockAfter(seedBridge,/^\s{12}elif action == "maintenance\.unlock":/,
  /^\s{12}(?:elif\b|else\s*:)/);
 const currentPin=blockAfter(currentBridge,/^\s{12}elif action == "maintenance\.unlock":/,
  /^\s{12}(?:elif\b|else\s*:)/);
 assert.equal(currentPin,seedPin,'Bridge PIN validation/rate-limit branch changed');

 const seedApp=readSeed('MicroCleaningVision/webui/app.js');
 const currentApp=awaitReadSync(join(project,'webui/app.js')).toString('utf8').replace(/\r/g,'');
 const protectedAppLines=[
  [/^holdStart\(/,'PIN long-press entry'],
  [/^openPin\(/,'PIN modal'],
  [/^key\(/,'keyboard PIN entry'],
  [/if\(action==='pin\.key'\)\{/,'PIN keypad action'],
  [/if\(action==='pin\.submit'\)\{/,'PIN submit action'],
 ];
 for(const [regex,label] of protectedAppLines)
  assert.deepEqual(matchingLine(currentApp,regex,label),matchingLine(seedApp,regex,label),`${label} changed`);
 assert.equal(blockAfter(currentApp,/^async send\(/,/^async click\(/),
  blockAfter(seedApp,/^async send\(/,/^async click\(/),'app.js send method changed');

 const seedCss=readSeed('MicroCleaningVision/webui/styles.css');
 const currentCss=awaitReadSync(join(project,'webui/styles.css')).toString('utf8').replace(/\r/g,'');
 assert.deepEqual(fontDeclarations(currentCss),fontDeclarations(seedCss),'font-family declaration changed');

 const tokensPath=join(project,'webui/tokens.css');
 const tokenManifest=manifest.files.find(item=>item.path==='MicroCleaningVision/webui/tokens.css');
 assert.ok(tokenManifest,'tokens.css missing from baseline manifest');
 assert.equal(sha256(awaitReadSync(tokensPath)),tokenManifest.sha256,'design tokens file changed');
 return {baseCommit:manifest.baseCommit,sourceSnapshot:manifest.sourceSnapshot,
  trackedEntries:manifest.trackedEntries,changedPaths,forbiddenPaths:forbidden,
  protectedTrackedFilesChecked:manifest.files.filter(item=>!allowedPath(item.path)).length,
  tokensSha256:tokenManifest.sha256,invariants:{httpServerHandlerMain:true,sessionTokenCreation:true,
   bridgePinBranch:true,appSendAndPinInteraction:true,fontFamilyDeclarations:true}};
}

// Synchronous file read is used inside invariant checks to keep those checks
// straightforward; all reads remain confined to the repository.
import {readFileSync as awaitReadSync} from 'node:fs';

async function verifyQaArtifacts(){
 const lifecyclePath=join(docs,'lifecycle-delta3.json');
 const metricsPath=join(docs,'viewport-metrics-delta3.json');
 const checks={available:false};
 try{
  const [lifecycleBytes,metricsBytes]=await Promise.all([readFile(lifecyclePath),readFile(metricsPath)]);
  const lifecycle=JSON.parse(lifecycleBytes.toString('utf8'));
  const metrics=JSON.parse(metricsBytes.toString('utf8'));
  const adjustment=JSON.parse(await readFile(join(docs,'adjust-lifecycle-delta3.json'),'utf8'));
  const productionFiles=['demo/web_bridge.py','webui/app.js','webui/components.js','webui/pages.js',
   'webui/adjust.js','webui/loop.js','webui/styles.css','webui/tokens.css'];
  for(const evidence of [lifecycle,adjustment]){
   assert.equal(evidence.evidence,'synthetic_ui_scenario');assert.equal(evidence.physical_effect_verified,false);
   assert.deepEqual(evidence.pageErrors,[]);
   assert.deepEqual(Object.keys(evidence.sourceFiles||{}).sort(),[...productionFiles].sort(),
    'Browser QA must identify every production file used by the capture');
   for(const file of productionFiles)assert.equal(evidence.sourceFiles[file],sha256(await readFile(join(project,file))),
    `${file}: production source changed after browser QA; recapture required`);
  }
  const resolutions=['1920x1080','1280x720'];
  const expectedCaptures=new Set(resolutions.flatMap(size=>[
   `adjust-align-${size}-delta3.png`,`adjust-confirm-${size}-delta3.png`,
   `panorama-review-${size}-delta3.png`,`recheck-decision-${size}-delta3.png`]));
  const actualCaptures=metrics.captures.map(capture=>capture.capture);
  assert.equal(actualCaptures.length,8,'Delta3 viewport metrics must describe eight PNG captures');
  assert.deepEqual([...actualCaptures].sort(),[...expectedCaptures].sort(),
   'Delta3 viewport screenshot names do not match the required eight-capture set');
  const screenshots=[];
  for(const capture of metrics.captures){
   assert.match(capture.sha256||' ',/^[0-9a-f]{64}$/i,`${capture.capture}: required SHA-256 missing or invalid`);
   const bytes=await readFile(join(docs,capture.capture));
   assert.equal(bytes.subarray(0,8).toString('hex'),'89504e470d0a1a0a',`${capture.capture}: invalid PNG signature`);
   const pixels=[bytes.readUInt32BE(16),bytes.readUInt32BE(20)];
   assert.deepEqual(pixels,capture.viewport,`${capture.capture}: PNG dimensions mismatch`);
   const digest=sha256(bytes);
   assert.equal(digest,capture.sha256.toLowerCase(),`${capture.capture}: SHA-256 mismatch`);
   screenshots.push({file:capture.capture,pixels,sha256:digest});
  }
  assert.ok(Array.isArray(lifecycle.comparisons)&&lifecycle.comparisons.length>0,
   'Delta3 lifecycle must contain at least one report comparison');
  const archives=[];
  for(const comparison of lifecycle.comparisons){
   assert.equal(typeof comparison.archive,'string');assert.ok(comparison.archive.length>0,'report archive path required');
   assert.match(comparison.sha256||' ',/^[0-9a-f]{64}$/i,`${comparison.archive}: required SHA-256 missing or invalid`);
   assert.ok(comparison.archiveReport&&typeof comparison.archiveReport==='object',`${comparison.archive}: archiveReport required`);
   assert.equal(typeof comparison.rounds,'number',`${comparison.archive}: numeric rounds count required`);
   const bytes=await readFile(join(docs,comparison.archive));
   const digest=sha256(bytes);
   assert.equal(digest,comparison.sha256.toLowerCase(),`${comparison.archive}: SHA-256 mismatch`);
   const archive=JSON.parse(bytes.toString('utf8'));
   assert.deepEqual(archive,comparison.archiveReport,`${comparison.archive}: archived report differs from lifecycle record`);
   assert.equal(archive.rounds_count,2,`${comparison.archive}: rounds_count must be 2`);
   assert.ok(Array.isArray(archive.rounds),`${comparison.archive}: archive rounds array required`);
   assert.equal(archive.rounds.length,comparison.rounds,`${comparison.archive}: round count mismatch`);
   assert.equal(archive.rounds_count,comparison.rounds,`${comparison.archive}: rounds metadata mismatch`);
   const expectedRounds=[
    {round:1,included_ids:['T1','T2','T3','T5','T6'],cleared_ids:['T1','T2','T5'],residual_ids:['T3','T6'],rate:60},
    {round:2,included_ids:['T3','T6'],cleared_ids:['T3','T6'],residual_ids:[],rate:100},
   ];
   const actualRounds=archive.rounds.map(round=>({round:round.round,included_ids:round.included_ids,
    cleared_ids:round.cleared_ids,residual_ids:round.residual_ids,rate:round.rate}));
   assert.deepEqual(actualRounds,expectedRounds,`${comparison.archive}: round IDs/rates/partitions mismatch`);
   for(const round of actualRounds){
    const all=[...round.cleared_ids,...round.residual_ids];
    assert.equal(new Set(all).size,all.length,`${comparison.archive}: round ${round.round} partitions overlap`);
    assert.deepEqual([...all].sort(),[...round.included_ids].sort(),
     `${comparison.archive}: round ${round.round} partition does not match included IDs`);
    assert.equal(round.rate,round.included_ids.length?100*round.cleared_ids.length/round.included_ids.length:0,
     `${comparison.archive}: round ${round.round} rate does not match IDs`);
   }
   archives.push({file:comparison.archive,sha256:digest,rounds:archive.rounds_count,roundsVerified:actualRounds});
  }
  checks.available=true;checks.screenshots=screenshots;checks.archives=archives;
  return checks;
 }catch(error){
  if(error.code==='ENOENT')throw new Error(`Delta3 QA artifacts are incomplete: ${error.message}`);
  throw error;
 }
}

async function main(){
 const manifest=JSON.parse(await readFile(join(docs,sourceFile),'utf8'));
 const protectedSources=verifyProtectedSources(manifest);
 const baseline=suite(await readText(baselineLog),'baseline');
 assert.equal(baseline.tests,865,
  'Baseline test count differs from the completed Delta3 baseline run (865); verify discovery scope');
 const output={baseCommit:manifest.baseCommit,sourceSnapshot:manifest.sourceSnapshot,
  mode:baselineOnly?'baseline-only':'final',finalAcceptance:baselineOnly?'NOT_RUN':'PASS',
  command:`${manifest.interpreter} -B -m unittest discover -s test -p 'test*.py' -v`,
  environment:{python:manifest.python,interpreter:manifest.interpreter,packages:manifest.packages,node:process.version},
  protectedPathsUnchanged:true,
  baseline,protectedSources};
 if(!baselineOnly){
  const delivery=suite(await readText(deliveryLog),'Delta3');
  const baselineIds=new Set(baseline.testIds),deliveryIds=new Set(delivery.testIds);
  const missingTests=[...baselineIds].filter(id=>!deliveryIds.has(id)).sort();
  const addedTests=[...deliveryIds].filter(id=>!baselineIds.has(id)).sort();
  assert.deepEqual(missingTests,[],'All baseline testcase IDs must remain in Delta3');
  const disallowedAddedTests=addedTests.filter(id=>!bridgeTestId(id));
  assert.deepEqual(disallowedAddedTests,[],'Only test_web_bridge* tests may be added');
  const baselineFailures=new Set(baseline.failureSet);
  const addedFailures=delivery.failureSet.filter(item=>!baselineFailures.has(item));
  const removedFailures=baseline.failureSet.filter(item=>!delivery.failureSet.includes(item));
  assert.deepEqual(addedFailures,[],'Delta3 must introduce zero new FAIL/ERROR entries');
  assert.equal(delivery.tests,baseline.tests+addedTests.length,'Suite count must equal baseline plus allowed bridge tests');
  output.delta3=delivery;output.missingTests=missingTests;output.addedTests=addedTests;
  output.addedFailures=addedFailures;output.removedFailures=removedFailures;
  output.qa=await verifyQaArtifacts();
 }
 await writeFile(join(docs,resultFile),JSON.stringify(output,null,2)+'\n');
 console.log(JSON.stringify({baseline:{tests:baseline.tests,summary:baseline.summary,
  failureHeaders:baseline.failureSet.length,testcaseIds:baseline.testIds.length},
  delta3:output.delta3?{tests:output.delta3.tests,summary:output.delta3.summary,
   addedTests:output.addedTests.length,addedFailures:output.addedFailures.length}:undefined,
  protectedFiles:protectedSources.protectedTrackedFilesChecked,changedPaths:protectedSources.changedPaths,
  output:resultFile},null,2));
}

main().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
