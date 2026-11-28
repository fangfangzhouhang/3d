// Delta 5 baseline/final unittest comparison. Baseline-only mode is safe to run
// before production edits; it records untouched IDs and the original run.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {readFile,writeFile} from 'node:fs/promises';
import {dirname,join,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

const docs=dirname(fileURLToPath(import.meta.url)), project=resolve(docs,'../..'), root=resolve(project,'..');
const only=process.argv.includes('--baseline-only');
const baselineLog='baseline-gaming-delta5.log', finalLog='full-tests-gaming-delta5.log';
const sourceFile='baseline-source-delta5.json', resultFile='test-comparison-delta5.json';
const sha=b=>createHash('sha256').update(b).digest('hex');
const git=(...a)=>execFileSync('git',a,{cwd:root,encoding:'utf8'}).trim();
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
 const lines=text.split('\n'), failures=[];
 for(let i=0;i<lines.length;i++){
  const h=lines[i].match(/^(FAIL|ERROR):\s+(test_[^\r\n]*)$/); if(!h)continue;
  let title=h[2].trim();
  for(let j=i+1;j<lines.length&&!/^-{20,}\s*$/.test(lines[j]);j++){
   assert.ok(!/^(FAIL|ERROR):\s+test_/.test(lines[j]),`${label}: malformed failure header`);
   title+=lines[j].trim();
  }
  const id=testIds.filter(x=>title.startsWith(x)).sort((a,b)=>b.length-a.length)[0];
  assert.ok(id,`${label}: unmatched failure heading ${title}`);
  const suffix=title.slice(id.length); assert.ok(!suffix||/^\s+\(.+\)$/.test(suffix));
  failures.push(`${h[1]}: ${id}${suffix}`);
 }
 failures.sort(); assert.equal(failures.length,counts.failures+counts.errors,`${label}: failure headings/count differ`);
 return {tests:+run[1],seconds:+run[2],summary,...counts,testIds,failureSet:failures};
}
function allowed(p){return p.startsWith('MicroCleaningVision/webui/')||p==='MicroCleaningVision/tools/kiosk/launcher.py'||p==='MicroCleaningVision/test/test_web_kiosk_launcher.py';}
function block(source,start,next){
 const i=source.search(start); assert.notEqual(i,-1,`missing source anchor ${start}`);
 const j=source.slice(i).search(next); return source.slice(i,j<0?undefined:i+j).trimEnd();
}
function fontDeclarations(s){return [...s.matchAll(/font-family\s*:[^;}]+[;}]/gi)].map(m=>m[0].replace(/\s+/g,' ').trim());}
function verifyInvariants(manifest){
 const seed=p=>git('show',`${manifest.baseCommit}:${p}`).replace(/\r/g,'');
 const current=p=>requireSync(join(project,p)).toString('utf8').replace(/\r/g,'');
 const appPath='webui/app.js', seedApp=seed(`MicroCleaningVision/${appPath}`), nowApp=current(appPath);
 for(const [a,b,label] of [
  [/^holdStart\(/m,/^openPin\(/m,'holdStart'],[/^openPin\(/m,/^showOverlay\(/m,'openPin'],
  [/^key\(/m,/\n\}\n\}\ncustomElements/,'key']]) assert.equal(block(nowApp,a,b),block(seedApp,a,b),`${label} changed`);
 const pinStart=/if\(action==='pin\.key'\)\{/;
 assert.equal(block(nowApp,pinStart,/if\(action==='scale'\)\{/),block(seedApp,pinStart,/if\(action==='scale'\)\{/),'PIN action branches changed');
 assert.equal(block(nowApp,/^async send\(/m,/^async click\(/m),block(seedApp,/^async send\(/m,/^async click\(/m),'send method changed');
 const cssPath='webui/styles.css', sCss=seed(`MicroCleaningVision/${cssPath}`), nCss=current(cssPath);
 assert.deepEqual(fontDeclarations(nCss),fontDeclarations(sCss),'font-family declarations changed');
 const token='webui/tokens.css'; assert.equal(sha(currentBytes(token)),manifest.files.find(x=>x.path===`MicroCleaningVision/${token}`).sha256,'tokens.css changed');
 const launch='tools/kiosk/launcher.py', sLaunch=seed(`MicroCleaningVision/${launch}`), nLaunch=current(launch);
 const additions=nLaunch.split('\n').filter(line=>line.trim()&&!sLaunch.split('\n').includes(line));
 assert.ok(additions.length===(only?0:1),'launcher must add exactly one approved argument in final mode');
 if(additions.length){assert.equal(additions[0].trim(),'"--overscroll-history-navigation=0",','launcher argument differs from approved value');
  assert.equal(nLaunch.replace(additions[0]+'\n','').trimEnd(),sLaunch.trimEnd(),'launcher changes extend beyond one added line');}
 return {appPinAndSendUnchanged:true,fontsUnchanged:true,tokensUnchanged:true,launcherOnlyOneArgument:true};
}
import {readFileSync as requireSync} from 'node:fs';
function currentBytes(p){return requireSync(join(project,p));}
async function verifyQa(){
 const bytes=await readFile(join(docs,'lifecycle-delta5.json')), qa=JSON.parse(bytes.toString('utf8'));
 assert.equal(qa.evidence,'synthetic_ui_scenario');assert.equal(qa.physical_effect_verified,false);assert.equal(qa.headless,true);
 assert.deepEqual(qa.pageErrors,[]);assert.deepEqual(Object.keys(qa.sourceFiles).sort(),['demo/web_bridge.py','webui/app.js','webui/components.js','webui/pages.js','webui/adjust.js','webui/loop.js','webui/styles.css','webui/tokens.css'].sort());
 for(const [p,digest] of Object.entries(qa.sourceFiles))assert.equal(sha(currentBytes(p)),digest,`${p} changed after browser capture`);
 const checks=qa.checks;assert.equal(checks.history.length,6);
 for(const h of checks.history){assert.equal(h.realBackCount,3);assert.equal(h.popstateObserved,true);for(const k of ['route','url','length'])assert.equal(h.before[k],h.after[k],`${h.label}: ${k} changed`);}
 const labels=['work left rail','panorama left rail','log drawer','completed report'];assert.deepEqual(checks.scrolling.map(x=>x.label),labels);
 for(const s of checks.scrolling){assert.equal(s.before.touchAction,'pan-y');assert.equal(s.before.overscroll,'none');assert.ok(s.afterScrollTop>s.before.scrollTop+20,`${s.label}: no native scroll`);}
 assert.deepEqual(checks.css,{html:'none',body:'none',root:'none'});
 assert.deepEqual(checks.longPress,{at3999ms:'no keypad',at4000ms:'PIN keypad visible',buttons:12,pinSubmitted:false,maintenanceMenuOpened:false});
 assert.equal(checks.contextMenu.defaultPrevented,true);assert.ok(!qa.intents.some(x=>x.name.startsWith('maintenance.')));
 const want='work-1920x1080-delta5.png', caps=qa.captures;assert.equal(caps.length,1);const c=caps[0];
 assert.equal(c.file,want);assert.equal(c.capture,want);assert.deepEqual(c.viewport,[1920,1080]);
 assert.equal(c.documentWidth,1920);assert.equal(c.rootScrollWidth,c.rootWidth);assert.deepEqual(c.horizontalOverflow,[]);assert.deepEqual(c.smallButtons,[]);
 const png=await readFile(join(docs,want));assert.equal(png.subarray(0,8).toString('hex'),'89504e470d0a1a0a');
 const pixels=[png.readUInt32BE(16),png.readUInt32BE(20)];assert.deepEqual(pixels,[1920,1080]);assert.equal(sha(png),c.sha256);
 return {available:true,evidence:'synthetic_ui_scenario',physical_effect_verified:false,file:'lifecycle-delta5.json',sha256:sha(bytes),screenshot:{file:want,pixels,sha256:c.sha256},checks};
}
async function main(){
 const manifest=JSON.parse(await readFile(join(docs,sourceFile),'utf8'));
 const inventory=JSON.parse(await readFile(join(docs,'baseline-inventory-delta5.json'),'utf8'));
 assert.equal(manifest.baseCommit,'59ffc6c'); assert.equal(manifest.baseCommitFull,'59ffc6c6d6494bbab01e50a762cda2ec009f554f');
 assert.equal(manifest.trackedEntries,556); assert.equal(manifest.files.length,556);
 const tree=execFileSync('git',['ls-tree','-r','-z','--full-tree',manifest.baseCommit],{cwd:root});
 const entries=tree.toString('utf8').split('\0').filter(Boolean).map(x=>{const i=x.indexOf('\t');assert.notEqual(i,-1);const [mode,kind,gitObject]=x.slice(0,i).split(' ');return {path:x.slice(i+1),mode,kind,gitObject};});
 assert.equal(entries.length,556);const treeMap=new Map(entries.map(x=>[x.path,x]));assert.equal(treeMap.size,556);
 assert.equal(new Map(manifest.files.map(x=>[x.path,x])).size,556);
 assert.deepEqual([...manifest.files].map(x=>x.path).sort(),[...treeMap.keys()].sort(),'manifest paths differ from baseline Git tree');
 for(const item of manifest.files){const t=treeMap.get(item.path);assert.equal(item.mode,t.mode,`${item.path}: mode mismatch`);assert.equal(item.kind,t.kind,`${item.path}: kind mismatch`);assert.equal(item.gitObject,t.gitObject,`${item.path}: Git object mismatch`);}
 assert.equal(inventory.baseCommit,'59ffc6c'); assert.equal(inventory.tests,886); assert.equal(inventory.testIds.length,886);
 const baselineBytes=await readFile(join(docs,baselineLog));
 // This non-verbose Windows run contains UTF-8 header, GBK child output, ASCII summary.
 // Preserve the raw file and decode as latin1 so summary/failure IDs stay parseable.
 const baseline=parseSuite(baselineBytes.toString('latin1'),'baseline',inventory.testIds);
 assert.equal(baseline.tests,886);
 const changed=git('diff','--name-only',manifest.baseCommit,'--').split('\n').filter(Boolean);
 const untracked=git('ls-files','--others','--exclude-standard').split('\n').filter(Boolean);
 const paths=[...new Set([...changed,...untracked])].sort();
 const forbidden=paths.filter(p=>!allowed(p)); assert.deepEqual(forbidden,[],'changes outside Delta 5 allowlist');
 const protectedMismatches=[];
 for(const item of manifest.files){
  if(allowed(item.path))continue;
  if(item.kind==='commit'){
   const head=git('rev-parse',`HEAD:${item.path}`), index=git('ls-files','-s','--',item.path).match(/^160000 ([0-9a-f]+) 0\t/)?.[1];
   if(head!==item.gitObject||index!==item.gitObject)protectedMismatches.push({path:item.path,reason:'gitlink differs from baseline'});
   continue;
  }
  try{if(sha(requireSync(join(root,item.path)))!==item.sha256)protectedMismatches.push({path:item.path,reason:'SHA-256 differs'});}
  catch(e){protectedMismatches.push({path:item.path,reason:`unreadable: ${e.message}`});}
 }
 assert.deepEqual(protectedMismatches,[],'tracked files outside allowlist changed');
 const invariants=verifyInvariants(manifest);
 const output={baseCommit:manifest.baseCommit,baseCommitFull:manifest.baseCommitFull,sourceSnapshot:manifest.sourceSnapshot,
  mode:only?'baseline-only':'final',finalAcceptance:only?'NOT_RUN':'PASS',baselineInventory:'baseline-inventory-delta5.json',baselineLog,
  command:`${manifest.interpreter} -B -m unittest discover -s test -p 'test*.py'`,
  finalCommand:`${manifest.interpreter} -B -m unittest discover -s test -p 'test*.py' -v`,
  baselineLogMetadata:{sha256:sha(baselineBytes),encoding:'UTF-8 header plus Windows GBK child bytes; parsed losslessly as latin1',
   capture:'Python subprocess stdout/stderr captured directly to file; original bytes retained',limitation:'Chinese diagnostic text is not decoded; ASCII unittest summary and testcase IDs remain readable.'},
  environment:{python:manifest.python,interpreter:manifest.interpreter,packages:manifest.packages,node:process.version},baseline,
  protectedPathsUnchanged:true,protectedTrackedFilesChecked:manifest.files.filter(x=>!allowed(x.path)).length,
  changedPaths:paths,invariants,deliveryLog:only?null:finalLog};
 if(!only){
  const bytes=await readFile(join(docs,finalLog)); const delivery=parseSuite(bytes.toString('utf8'),'Delta 5');
  const b=new Set(baseline.testIds),d=new Set(delivery.testIds);
  const missingTests=[...b].filter(x=>!d.has(x)).sort(), addedTests=[...d].filter(x=>!b.has(x)).sort();
  assert.deepEqual(missingTests,[],'baseline testcase IDs must remain');
  assert.deepEqual(addedTests.filter(x=>!(/\(.*test_web_kiosk_launcher\./.test(x))),[],'only launcher tests may be added');
  const baseFailures=new Set(baseline.failureSet), addedFailures=delivery.failureSet.filter(x=>!baseFailures.has(x));
  const removedFailures=baseline.failureSet.filter(x=>!delivery.failureSet.includes(x));
  assert.deepEqual(addedFailures,[],'new failures introduced');
  output.delta5=delivery; output.missingTests=missingTests; output.addedTests=addedTests;
  output.addedFailures=addedFailures; output.removedFailures=removedFailures;
  output.qa=await verifyQa();
 }
 await writeFile(join(docs,resultFile),JSON.stringify(output,null,2)+'\n');
 console.log(JSON.stringify({mode:output.mode,tests:baseline.tests,summary:baseline.summary,
  final:output.delta5?{tests:output.delta5.tests,summary:output.delta5.summary,addedFailures:output.addedFailures,
   missingTests:output.missingTests,addedTests:output.addedTests.length,protectedTrackedFilesChecked:output.protectedTrackedFilesChecked,
   qa:{available:output.qa.available,evidence:output.qa.evidence,physical_effect_verified:output.qa.physical_effect_verified}}:undefined,
  failures:baseline.failureSet.length,IDs:baseline.testIds.length,changedPaths:paths,output:resultFile},null,2));
}
main().catch(e=>{console.error(e.stack||e);process.exitCode=1;});
