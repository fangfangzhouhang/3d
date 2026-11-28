// One exact component union; no browser/full-suite work is hidden in this runner.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {readFile,writeFile,mkdir,access} from 'node:fs/promises';
import {join} from 'node:path';
import {external,project,sha,productSources} from './qa-delta10.mjs';

const tests=['test-components-delta5.mjs','test-components-delta6.mjs','test-components-delta7.mjs','test-components-delta8.mjs','test-bench-components-delta8.mjs','test-components-delta9.mjs','test-components-delta10-pages.mjs','test-components-delta10-routing.mjs'].map(name=>'webui/docs/'+name);
await Promise.all(tests.map(name=>access(join(project,name))));
await mkdir(external,{recursive:true});
const before=await productSources(),files=Object.fromEntries(await Promise.all(tests.map(async name=>[name,sha(await readFile(join(project,name)))])));
const stdout=[],stderr=[],started=Date.now();
const child=spawn(process.execPath,['--test','--test-reporter=tap',...tests],{cwd:project,windowsHide:true,stdio:['ignore','pipe','pipe']});child.stdout.on('data',bytes=>stdout.push(bytes));child.stderr.on('data',bytes=>stderr.push(bytes));
const exitCode=await new Promise((resolve,reject)=>{child.once('error',reject);child.once('exit',resolve)});
const out=Buffer.concat(stdout),err=Buffer.concat(stderr),log=Buffer.concat([out,err]),tag=new Date(started).toISOString().replace(/[:.]/g,'-'),prefix=join(external,'components-'+tag);
await writeFile(prefix+'.stdout.log',out);await writeFile(prefix+'.stderr.log',err);await writeFile(prefix+'.log',log);
const text=out.toString('utf8'),summary=Object.fromEntries(['tests','pass','fail','cancelled','skipped','todo'].map(key=>[key,Number(text.match(new RegExp('^# '+key+' (\\d+)$','m'))?.[1]??-1)]));
const after=await productSources(),result={status:exitCode===0?'PASS':'FAIL',command:[process.execPath,'--test','--test-reporter=tap',...tests],cwd:project,exitCode,seconds:(Date.now()-started)/1000,summary,testNames:[...text.matchAll(/^# Subtest: (.+)$/gm)].map(match=>match[1]),sourceFiles:files,sourceIntegrity:{before,after,unchanged:JSON.stringify(before)===JSON.stringify(after)},log:prefix+'.log',logSha256:sha(log)};
await writeFile(prefix+'.json',JSON.stringify(result,null,2)+'\n');await writeFile(join(external,'components-delta10.json'),JSON.stringify(result,null,2)+'\n');
assert.deepEqual(after,before,'Production sources changed during component union');assert.equal(exitCode,0,text+err.toString('utf8'));assert.equal(summary.fail,0);console.log(JSON.stringify(result));
