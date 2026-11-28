// Compare Delta 4 full-suite logs and verify the source-boundary invariants.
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
const baselineLog='baseline-gaming-delta4.log';
const deliveryLog='full-tests-gaming-delta4.log';
const sourceFile='baseline-source-delta4.json';
const resultFile='test-comparison-delta4.json';
const expectedBase='e70cb66';
const expectedTrackedEntries=521;
const sha256=bytes=>createHash('sha256').update(bytes).digest('hex');
const git=(...args)=>execFileSync('git',args,{cwd:repoRoot,encoding:'utf8'}).trim();
const readText=async path=>{
 const bytes=await readFile(join(docs,path));
 // Windows PowerShell *> produces a UTF-16LE BOM; keep the original evidence
 // bytes untouched and decode the log according to that BOM.
 const encoding=bytes[0]===0xff&&bytes[1]===0xfe?'utf16le':'utf8';
 return bytes.toString(encoding).replace(/^\uFEFF/,'').replace(/\r/g,'');
};

function suite(text,label,inventory=null){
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
 const parsedIds=[];
 const testLine=/^(test_[^\s(]+\s+\([^\r\n)]+\))(?:\s+\.\.\..*)?\s*$/;
 for(const line of lines){
  const match=line.match(testLine);
  if(match)parsedIds.push(match[1]);
 }
 const testIds=inventory?[...inventory]:parsedIds;
 if(inventory)assert.equal(parsedIds.length,0,`${label}: inventory fallback is only valid for the nonverbose baseline log`);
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
 assert.equal(manifest.baseCommit,expectedBase,'baseline source commit differs from approved Delta4 seed');
 assert.equal(manifest.trackedEntries,expectedTrackedEntries,'baseline source manifest expected 521 tracked entries');
 assert.equal(manifest.trackedEntries,manifest.files.length,'baseline source manifest count mismatch');
 const treeBytes=execFileSync('git',['ls-tree','-r','-z','--full-tree',manifest.baseCommit],{cwd:repoRoot});
 const treeEntries=treeBytes.toString('utf8').split('\0').filter(Boolean).map(entry=>{
  const separator=entry.indexOf('\t');
  assert.notEqual(separator,-1,`Malformed git tree entry: ${entry}`);
  const [mode,kind,gitObject]=entry.slice(0,separator).split(' ');
  return {path:entry.slice(separator+1),mode,kind,gitObject};
 });
 assert.equal(treeEntries.length,expectedTrackedEntries,'seed Git tree must contain exactly 521 entries');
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
 const authorizedFont="font-family:'Times New Roman', Times, var(--font-serif)";
 const heroBlocks=[...currentCss.matchAll(/\.hero-copy p\s*\{([^}]*)\}/g)];
 const heroFonts=heroBlocks.flatMap(match=>[...match[1].matchAll(/font-family\s*:[^;}]+/g)]);
 assert.ok(heroFonts.length<=1,'Only one hero subtitle font-family addition is allowed');
 if(heroFonts.length)assert.equal(heroFonts[0][0],authorizedFont,'Hero subtitle must use the exact authorized Times fallback');
 if(!baselineOnly)assert.equal(heroFonts.length,1,'Delta4 requires the hero subtitle Times font fix');
 const withoutHeroFont=currentCss.replace(/(\.hero-copy p\s*\{)([^}]*)(\})/g,
  (whole,open,body,close)=>open+body.replace(authorizedFont+';','').replace(authorizedFont,'')+close);
 assert.deepEqual(fontDeclarations(withoutHeroFont),fontDeclarations(seedCss),'Other font-family declarations changed');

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


// Independently validate the saved browser evidence at final acceptance time.
// The oracle below recomputes the pinned Mock areas; DOM/state/archive equality
// remains exact. Only independent mean arithmetic has a 1e-12 tolerance.
async function verifyQaArtifacts(){
 const lifecycleBytes=await readFile(join(docs,'lifecycle-delta4.json'));
 const metricsBytes=await readFile(join(docs,'viewport-metrics-delta4.json'));
 const lifecycle=JSON.parse(lifecycleBytes.toString('utf8'));
 const metrics=JSON.parse(metricsBytes.toString('utf8'));
 const productionFiles=['demo/web_bridge.py','webui/app.js','webui/components.js','webui/pages.js',
  'webui/adjust.js','webui/loop.js','webui/styles.css','webui/tokens.css'];
 for(const [name,artifact] of [['lifecycle',lifecycle],['viewport metrics',metrics]]){
  assert.equal(artifact.evidence,'synthetic_ui_scenario',`${name}: synthetic evidence is required`);
  assert.equal(artifact.physical_effect_verified,false,`${name}: physical evidence cannot be upgraded`);
  assert.deepEqual(Object.keys(artifact.sourceFiles||{}).sort(),[...productionFiles].sort(),`${name}: all eight production sources required`);
  for(const file of productionFiles)assert.equal(artifact.sourceFiles[file],sha256(await readFile(join(project,file))),
   `${name}: ${file} changed after browser capture; rerun browser QA`);
 }
 assert.deepEqual(lifecycle.pageErrors,[],'browser page errors must be empty');
 assert.deepEqual(lifecycle.sourceFiles,metrics.sourceFiles,'lifecycle and screenshots must identify the same source');
 const required={
  'cover-subtitle-1920x1080-delta4.png':[1920,1080],
  'recheck-decision-1920x1080-delta4.png':[1920,1080],
  'recheck-decision-1280x720-delta4.png':[1280,720],
  'report-1920x1080-delta4.png':[1920,1080],
 };
 const allowed={...required,'recheck-all-passed-1920x1080-delta4.png':[1920,1080],
  'report-summary-1920x1080-delta4.png':[1920,1080]};
 assert.ok(Array.isArray(metrics.captures),'screenshot metadata required');
 const names=metrics.captures.map(c=>c.capture);
 assert.equal(new Set(names).size,names.length,'duplicate screenshot capture');
 for(const name of Object.keys(required))assert.ok(names.includes(name),`required screenshot missing: ${name}`);
 const screenshots=[];
 for(const capture of metrics.captures){
  assert.ok(Object.hasOwn(allowed,capture.capture),`unexpected screenshot: ${capture.capture}`);
  assert.equal(capture.file,capture.capture,'screenshot file and capture names differ');
  assert.deepEqual(capture.viewport,allowed[capture.capture],`${capture.capture}: wrong viewport`);
  const bytes=await readFile(join(docs,capture.capture));
  assert.equal(bytes.subarray(0,8).toString('hex'),'89504e470d0a1a0a',`${capture.capture}: invalid PNG`);
  const pixels=[bytes.readUInt32BE(16),bytes.readUInt32BE(20)];
  assert.deepEqual(pixels,allowed[capture.capture],`${capture.capture}: PNG dimensions differ`);
  assert.equal(sha256(bytes),capture.sha256,`${capture.capture}: PNG SHA-256 differs`);
  assert.equal(capture.documentWidth,pixels[0],`${capture.capture}: document overflow`);
  assert.equal(capture.rootScrollWidth,capture.rootWidth,`${capture.capture}: root overflow`);
  assert.deepEqual(capture.horizontalOverflow,[],`${capture.capture}: horizontal overflow`);
  assert.deepEqual(capture.smallButtons,[],`${capture.capture}: controls below required size`);
  screenshots.push({file:capture.capture,pixels,sha256:capture.sha256});
 }
 const checkpoints=lifecycle.checkpoints;
 assert.ok(checkpoints&&typeof checkpoints==='object','browser checkpoints required');
 const cover=checkpoints.cover;
 assert.equal(cover.text,'微纳 3D 打印聚焦显影技术开拓者');
 assert.ok(cover.fontFamily.startsWith('"Times New Roman", Times,'),'subtitle Times fallback required');
 assert.equal(cover.fontStyle,'normal','subtitle must be upright');
 assert.ok(cover.fonts.some(f=>f.familyName==='Times New Roman'&&f.glyphCount>=2),'installed Times glyph evidence required');
 assert.ok(checkpoints.emptyReport.text.includes('本轮还没有结果'),'Delta2 empty report state required');
 const first=[['T1',120,0],['T2',86,3],['T3',210,122],['T5',64,0],['T6',150,98]];
 const second=[['T3',210,8],['T6',150,0]];
 const bare=[...first.slice(0,3),['T4',150,0],first[3]];
 const displayTarget=({id,rate,rate_display,passed})=>({id,rate,rate_display,passed});
 function checkRound(round,number,areas,display){
  assert.equal(round.round,number);
  assert.deepEqual(round.included_ids,areas.map(([id])=>id),'round included IDs differ from pinned script');
  const expected=areas.map(([id,area_before,area_after])=>{
   const rate=(1-area_after/area_before)*100;
   return {id,rate,rate_display:Math.floor(rate+.5),area_before,area_after,passed:rate>=90};
  });
  assert.deepEqual(round.per_target,expected,'round per-target areas/rates/status differ from pinned script');
  const expectedMean=expected.reduce((sum,t)=>sum+t.rate,0)/expected.length;
  assert.ok(Number.isFinite(round.mean_rate)&&Math.abs(round.mean_rate-expectedMean)<=1e-12,
   'independent mean oracle differs by more than 1e-12');
  assert.equal(round.mean_rate_display,Math.floor(expectedMean+.5));
  assert.equal(round.mean_rate_display,display,'pinned rounded mean differs');
  assert.equal(round.pass_rate,90,'pass threshold differs from 90');
  assert.deepEqual(round.below_ids,expected.filter(t=>!t.passed).map(t=>t.id));
  assert.equal(round.evidence,'synthetic_ui_scenario');assert.equal(round.physical_effect_verified,false);
 }
 function checkDecision(checkpoint,archiveRound){
  assert.ok(checkpoint?.state&&checkpoint.rendered,'decision checkpoint state and DOM required');
  const {state,rendered}=checkpoint;
  assert.equal(state.evidence,'synthetic_ui_scenario');assert.equal(state.physical_effect_verified,false);
  assert.equal(state.phase,'recheck_decision');assert.equal(state.report,null,'finish must be explicit');
  assert.deepEqual(state.recheck,archiveRound,'decision bridge snapshot differs from archive round');
  assert.deepEqual(state.rounds.at(-1),archiveRound,'latest bridge round differs from archive');
  assert.equal(rendered.meanDisplay,archiveRound.mean_rate_display,'DOM displayed mean differs from archive');
  assert.equal(rendered.meanRaw,archiveRound.mean_rate,'DOM raw mean differs from archive');
  assert.deepEqual(rendered.verdicts.map(displayTarget),archiveRound.per_target.map(displayTarget),
   'DOM target values differ from archive');
  rendered.verdicts.forEach((v,i)=>{
   const target=archiveRound.per_target[i];
   assert.ok(v.text.includes(`${target.rate_display}%`));
   assert.ok(v.text.includes(target.passed?'达标':'未达标'));
  });
  assert.deepEqual(rendered.markers,archiveRound.per_target.map(t=>({id:t.id,badge:t.passed?'✓':'!'})),
   'panorama badges must use check / warning per target');
  assert.equal(rendered.rewashDisabled,archiveRound.below_ids.length===0,'rewash disabled state differs');
  assert.ok(rendered.rewash.includes(archiveRound.below_ids.length?
   `仅未达标 ${archiveRound.below_ids.length} 个`:'全部达标'));
  assert.ok(rendered.text.includes('逐个目标按面积去除率计算'));
  assert.ok(rendered.text.includes('Mock 脚本面积 · 非实测去除率'));
  assert.ok(!rendered.text.includes('达标目标数 ÷'));
 }
 const scenarioSpecs={reviewed_two_rounds:{rounds:[[first,75],[second,98]],counts:[5,5,0],excluded:['T4'],warning:false},
  bare_early_finish:{rounds:[[bare,88]],counts:[5,5,1],excluded:[],warning:true}};
 assert.ok(Array.isArray(lifecycle.comparisons),'archive comparisons required');
 assert.deepEqual(lifecycle.comparisons.map(c=>c.scenario).sort(),Object.keys(scenarioSpecs).sort(),
  'both reviewed_two_rounds and bare_early_finish scenarios required exactly once');
 const archives=[];
 for(const comparison of lifecycle.comparisons){
  const spec=scenarioSpecs[comparison.scenario];
  assert.match(comparison.archive,/^report_[a-z0-9]+-delta4\.json$/,'archive must be a local Delta4 report filename');
  const bytes=await readFile(join(docs,comparison.archive));
  const digest=sha256(bytes);assert.equal(digest,comparison.sha256,'archive raw SHA-256 differs');
  const report=JSON.parse(bytes.toString('utf8'));
  assert.deepEqual(report,comparison.archiveReport,'archive JSON differs from lifecycle report snapshot');
  assert.equal(comparison.allReportFieldsMatch,true);
  assert.equal(report.evidence,'synthetic_ui_scenario');assert.equal(report.physical_effect_verified,false);
  assert.equal(report.pass_rate,90);assert.equal(report.area_evidence,'Mock 脚本面积 · 非实测去除率');
  assert.equal(report.rounds_count,spec.rounds.length);assert.equal(report.rounds.length,spec.rounds.length);
  report.rounds.forEach((r,i)=>checkRound(r,i+1,...spec.rounds[i]));
  assert.deepEqual([report.before,report.processed,report.residual],spec.counts);
  assert.deepEqual(report.excluded_ids,spec.excluded);
  const included=report.targets.filter(t=>t.included);
  assert.equal(included.length,report.before);assert.equal(included.filter(t=>t.cleaned).length,report.processed);
  assert.equal(included.filter(t=>!t.verdicts.length||!t.verdicts.at(-1).passed).length,report.residual);
  assert.deepEqual(report.targets.filter(t=>!t.included).map(t=>t.id),report.excluded_ids);
  for(const r of report.rounds)for(const targetResult of r.per_target){
   const target=report.targets.find(t=>t.id===targetResult.id);assert.ok(target?.included);
   assert.equal(target.area_before,targetResult.area_before,'original before-area changed');
   const verdict=target.verdicts.find(v=>v.round===r.round);assert.ok(verdict,'target verdict missing');
   for(const key of ['rate','rate_display','area_before','area_after','passed'])
    assert.equal(verdict[key],targetResult[key],`target verdict ${key} differs from round`);
  }
  const rendered=comparison.rendered;
  for(const field of ['conclusion','protocol','mode','evidence','physical_effect_verified','time'])
   assert.equal(rendered[field],report[field],`report DOM ${field} differs from archive`);
  assert.equal(rendered.isoTime,new Date(report.time*1000).toISOString());
  assert.deepEqual(rendered.counts,spec.counts,'report DOM topbar counts differ from archive');
  assert.equal(rendered.warning,spec.warning);assert.equal(rendered.roundsCount,report.rounds_count);
  assert.equal(rendered.rounds.length,report.rounds.length);
  for(const [i,round] of report.rounds.entries()){
   const dom=rendered.rounds[i];assert.equal(dom.round,round.round);
   assert.equal(dom.mean_rate,round.mean_rate,'report DOM raw mean must exactly equal archive');
   assert.equal(dom.mean_rate_display,round.mean_rate_display);
   assert.equal(dom.belowText,round.below_ids.length?round.below_ids.join('、'):'全部达标');
   assert.deepEqual(dom.per_target.map(displayTarget),round.per_target.map(displayTarget),
    'report DOM target rates/status differ from archive');
   dom.per_target.forEach(t=>{assert.ok(t.text.includes(`${t.rate_display}%`));assert.ok(t.text.includes(t.passed?'达标':'未达标'))});
  }
  assert.ok(rendered.roundsText.includes('Mock 脚本面积 · 非实测去除率'));
  if(comparison.scenario==='reviewed_two_rounds'){
   assert.ok(included.every(t=>t.verdicts.at(-1).passed),'all included targets must pass at final state');
   assert.ok(!report.conclusion.includes('仍有'),'all-passed report cannot warn about remaining targets');
   assert.ok(report.conclusion.includes('全部达标'));assert.equal(rendered.warning,false);
   assert.deepEqual(checkpoints.done.report,report,'final bridge report differs from archived JSON');
   assert.deepEqual(checkpoints.done.rounds,report.rounds,'final bridge rounds differ from archive');
   checkDecision(checkpoints.round1,report.rounds[0]);
   checkDecision(checkpoints.rewashCancelled,report.rounds[0]);
   checkDecision(checkpoints.round2,report.rounds[1]);
  }else{
   assert.ok(report.conclusion.includes('未达标'),'bare early finish must retain residual conclusion');
   checkDecision(checkpoints.bareRound1,report.rounds[0]);
  }
  archives.push({scenario:comparison.scenario,file:comparison.archive,sha256:digest,
   counts:spec.counts,rounds:report.rounds_count,meanDisplays:report.rounds.map(r=>r.mean_rate_display),
   roundsVerified:report.rounds.map(r=>({round:r.round,included_ids:r.included_ids,per_target:r.per_target,
    mean_rate:r.mean_rate,mean_rate_display:r.mean_rate_display,below_ids:r.below_ids}))});
 }
 return {available:true,evidence:'synthetic_ui_scenario',physical_effect_verified:false,pageErrors:[],
  lifecycle:{file:'lifecycle-delta4.json',sha256:sha256(lifecycleBytes)},
  viewportMetrics:{file:'viewport-metrics-delta4.json',sha256:sha256(metricsBytes)},
  sourceFiles:lifecycle.sourceFiles,screenshots,archives};
}

async function main(){
 const manifest=JSON.parse(await readFile(join(docs,sourceFile),'utf8'));
 const inventory=JSON.parse(await readFile(join(docs,'baseline-inventory-delta4.json'),'utf8'));
 assert.equal(inventory.baseCommit,expectedBase,'baseline inventory commit differs from approved seed');
 assert.equal(inventory.tests,882,'baseline discovery must contain the original 882 cases');
 assert.equal(inventory.tests,inventory.testIds.length,'inventory count mismatch');
 const protectedSources=verifyProtectedSources(manifest);
 const baseline=suite(await readText(baselineLog),'baseline',inventory.testIds);
 assert.equal(baseline.tests,882,'baseline run and untouched discovery inventory must match');
 const baselineBytes=await readFile(join(docs,baselineLog));
 const baselineLogMetadata={sha256:sha256(baselineBytes),encoding:'UTF-16LE with BOM',
  capture:'Windows PowerShell *> redirection',
  limitation:'Chinese process output was decoded with an incompatible console encoding before redirection. Original bytes are retained; ASCII unittest summary and failure IDs remain readable. Untouched discovery IDs are preserved separately in baseline-inventory-delta4.json.'};
 const output={baseCommit:manifest.baseCommit,baseCommitFull:manifest.baseCommitFull,
  sourceSnapshot:manifest.sourceSnapshot,mode:baselineOnly?'baseline-only':'final',
  finalAcceptance:baselineOnly?'NOT_RUN':'PASS',
  command:`${manifest.interpreter} -B -m unittest discover -s test -p 'test*.py'`,
  finalCommand:`${manifest.interpreter} -B -m unittest discover -s test -p 'test*.py' -v`,
  environment:{python:manifest.python,interpreter:manifest.interpreter,packages:manifest.packages,node:process.version},
  baselineInventory:'baseline-inventory-delta4.json',baselineLog,baselineLogMetadata,deliveryLog:baselineOnly?null:deliveryLog,
  protectedPathsUnchanged:true,baseline,protectedSources};
 if(!baselineOnly){
  const delivery=suite(await readText(deliveryLog),'Delta4');
  const baselineIds=new Set(baseline.testIds),deliveryIds=new Set(delivery.testIds);
  const missingTests=[...baselineIds].filter(id=>!deliveryIds.has(id)).sort();
  const addedTests=[...deliveryIds].filter(id=>!baselineIds.has(id)).sort();
  assert.deepEqual(missingTests,[],'All baseline testcase IDs must remain in Delta4');
  assert.deepEqual(addedTests.filter(id=>!bridgeTestId(id)),[],'Only test_web_bridge* tests may be added');
  const baselineFailures=new Set(baseline.failureSet);
  const addedFailures=delivery.failureSet.filter(item=>!baselineFailures.has(item));
  const removedFailures=baseline.failureSet.filter(item=>!delivery.failureSet.includes(item));
  assert.deepEqual(addedFailures,[],'Delta4 must introduce zero new FAIL/ERROR entries');
  assert.equal(delivery.tests,baseline.tests+addedTests.length,'Suite count must equal baseline plus allowed bridge tests');
  output.delta4=delivery;output.missingTests=missingTests;output.addedTests=addedTests;
  output.addedFailures=addedFailures;output.removedFailures=removedFailures;
  output.qa=await verifyQaArtifacts();
 }
 await writeFile(join(docs,resultFile),JSON.stringify(output,null,2)+'\n');
 console.log(JSON.stringify({baseline:{tests:baseline.tests,summary:baseline.summary,
  failureHeaders:baseline.failureSet.length,testcaseIds:baseline.testIds.length},
  delta4:output.delta4?{tests:output.delta4.tests,summary:output.delta4.summary,
   addedTests:output.addedTests.length,addedFailures:output.addedFailures.length}:undefined,
  protectedFiles:protectedSources.protectedTrackedFilesChecked,changedPaths:protectedSources.changedPaths,
  output:resultFile},null,2));
}
main().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
