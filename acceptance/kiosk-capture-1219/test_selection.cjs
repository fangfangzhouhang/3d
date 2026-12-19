const fs=require('node:fs'),p=require('node:path'),{pathToFileURL}=require('node:url'),assert=require('node:assert/strict');
let pw;try{pw=require('playwright')}catch{pw=require('C:/Users/ASUS/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright')}
const file=pathToFileURL(p.join(__dirname,'微觅智造-六步触屏.html')).href;
const errors=[],network=[],checks=[],sizes=[],dir=p.join(__dirname,'预览');
fs.mkdirSync(dir,{recursive:true});
(async()=>{
 const browser=await pw.chromium.launch({channel:'chrome',headless:true});
 try{
 const page=await browser.newPage({offline:true,hasTouch:true,locale:'zh-CN',viewport:{width:800,height:480},reducedMotion:'reduce'});
 page.setDefaultTimeout(4500);
 page.on('pageerror',e=>{console.error(e.message,e.stack?.slice(0,420));errors.push(e.message)});
 page.on('request',r=>{if(/^https?:/.test(r.url()))network.push(r.url())});
 const hit=async(a,extra='')=>{let x=page.locator('[data-action="'+a+'"]'+extra+':visible').last();await x.tap()};
 const yes=async(a)=>{await hit(a);await hit('yes')};
 const has=async(t)=>{await page.getByText(t,{exact:false}).first().waitFor({state:'visible'})};
 const body=async()=>await page.locator('body').innerText();
 const step=async(n)=>assert.equal(await page.locator('.step-count').innerText(),n+' / 6');
 const snap=async(n,save=true)=>{
  await page.waitForTimeout(95);
  const color=await page.evaluate(()=>{let t=getComputedStyle(document.documentElement);return ['--bg','--ink','--card','--card2','--accent','--stop'].map(k=>t.getPropertyValue(k).trim())});assert.deepEqual(color,['#060607','#f2f3f5','#1b1d23','#23252d','#f4f4f5','#b72b35']);
  const h=await page.evaluate(()=>({rail:[...document.querySelectorAll('.p-rail,.p-foot,.p-head,.p-content,.p-screen,.p-sheet,.annotation-view,.annotation-toolbar,.p-dialog,.p-dbody')].map(t=>[t.className,t.scrollWidth-t.clientWidth,t.scrollHeight-t.clientHeight]).filter(t=>t[1]>2||t[2]>2),
  clipped:[...document.querySelectorAll('button,summary')].filter(b=>{const r=b.getBoundingClientRect();return r.width>0&&(r.left<-.1||r.right>innerWidth+.1||r.top<-.1||r.bottom>innerHeight+.1||b.scrollWidth>b.clientWidth+3)}).map(b=>b.innerText),
  tiny:[...document.querySelectorAll('button,summary')].filter(b=>{const r=b.getBoundingClientRect();return r.width>0&&(r.width<43.8||r.height<43.8)}).map(b=>b.innerText)}));
  if(n==='05c-滑动'||n==='05-复检'){const distortion=await page.locator('.p-holder img').evaluateAll(imgs=>imgs.map(im=>Math.abs((im.width/im.height)/(im.naturalWidth/im.naturalHeight)-1)));assert(distortion.every(d=>d<.012),JSON.stringify(distortion));}
  if(n==='05c-滑动'){const pic=await page.locator('.p-holder').boundingBox(),slider=await page.locator('[name=wipe]').boundingBox();assert(Math.abs(pic.width-slider.width)<1 && Math.abs(pic.x-slider.x)<1,'wipe width');}
  const width=page.viewportSize().width;sizes.push({width,n,...h});if(h.rail.length||h.clipped.length||h.tiny.length)console.log(n,width,JSON.stringify(h).slice(0,300));
  if(save)await page.screenshot({path:p.join(dir,n+'-'+width+'.png')});
 };
 const scene=async(id)=>{await hit('scenes');await hit('scene','[data-id="'+id+'"]');if(await page.locator('[data-action=yes]').count())await hit('yes')};
 const jog=dir=>hit('coarse','[data-dir="'+dir+'"]');
 const startFocus=async()=>{await yes('zero');await yes('arm');await jog('raise');await yes('focus')};
 const doScan=async()=>{await has('焦点已确认');await hit('next');await yes('scan');await has('拼接完成');await hit('next')};
 const baseRun=async()=>{await startFocus();await doScan();await hit('example');await hit('next');await yes('locate');await yes('finishAdjust');await hit('next')};
 const getReport=async(kind)=>{
  const [d]=await Promise.all([page.waitForEvent('download'),hit('download','[data-args*="'+kind+'"]')]);
  return fs.readFileSync(await d.path(),'utf8')
 };
 const fileOK=r=>{assert.equal(r.removal_rate,null);assert.equal(r.physical_effect_verified,false);assert.equal(r.pump_connected,false);assert.equal(r.fluid_delivered,false);assert.equal(r.armed,false)};
 try{

 const runpy=(...args)=>{
   const r=require('node:child_process').spawnSync(process.env.MCV_PYTHON||'python',['-B','-X','utf8','touch_exchange.py',...args],{encoding:'utf8',cwd:__dirname});
   if(r.status)throw Error('exchange failed: '+r.stdout.slice(0,500)+' '+r.stderr.slice(0,300));return JSON.parse(r.stdout)
 };
 const temp=fs.mkdtempSync(p.join(require('node:os').tmpdir(),'mcv-5to3-'));
 const report={test:'synthetic browser to isolated review Store',real_device:false,real_archive:false};
 const index=k=>'[data-index="'+k+'"]';
 const dbl=async()=>{await page.locator('[data-preview]').dblclick()};
 const inputReceipt=async(obj)=>{
   const src=page.locator('[data-receipt]');await src.setInputFiles({name:'proof.json',mimeType:'application/json',buffer:Buffer.from(typeof obj==='string'?obj:JSON.stringify(obj))});await page.waitForTimeout(320)
 };
 await page.goto(file);await hit('start');await yes('zero');await yes('arm');await jog('raise');
 await hit('dataset');await hit('createSet');await hit('exampleSet');await hit('submitSet');await hit('chooseRole','[data-args*=pre_develop]');await hit('close');
 await dbl();await has('显影前');for(const n of [53,68,58,49,66]){await page.locator('[name=lamp]').fill(String(n));await hit('photo')}
 await hit('exitFull');await hit('dataset');await has('本机选片');await snap('07-本机选片');
 const films=await page.locator('.v-film').evaluateAll(list=>list.map(v=>{
   const rail=v.parentElement.getBoundingClientRect(),r=v.getBoundingClientRect(),check=v.querySelector('.v-check').getBoundingClientRect();
   return r.top>=rail.top-1&&r.bottom<=rail.bottom+1&&r.left>=rail.left-1&&r.right<=rail.right+1&&check.width>=44&&check.height>=44
 }));
 assert.deepEqual(films,[true,true,true,true,true],'选片区必须一屏显示五张与独立勾选区');report.five_visible=films.every(Boolean);
 await hit('pick',index(0));await hit('inspect');await hit('viewZoom');await hit('viewRotate');await page.locator('[name=viewLight]').fill('140');await hit('viewRotate');await hit('viewRotate');await hit('viewRotate');await snap('07b-原片对照');await hit('dataset');
 await hit('pick',index(2));await hit('metadata');await page.locator('[name=noteEdit]').fill('合成样片 C');await hit('saveMeta');
 await hit('tick',index(1));await hit('pick',index(3));await hit('softRemove');await hit('softRemove');await hit('softRemove');
 await has('核对选片 3 / 5');await snap('07c-选三张');await hit('confirmBatch');await snap('07d-发送前');
 const [zip]=await Promise.all([page.waitForEvent('download'),hit('sendBatch')]);
 const saved=p.join(temp,'selection.zip');await zip.saveAs(saved);assert(zip.suggestedFilename().startsWith('SIM-ONLY-'));await has('等待同步');await snap('07e-等待同步');
 await page.reload();await hit('start');await hit('dataset');await has('等待同步');await hit('resumeSet',index(0));await has('3 / 5 张');
 const [zip2]=await Promise.all([page.waitForEvent('download'),hit('retry')]);assert.equal(zip.suggestedFilename(),zip2.suggestedFilename());assert(fs.readFileSync(saved).equals(fs.readFileSync(await zip2.path())));
 const dest=p.join(temp,'shared'),repo=process.argv[2]||process.env.MCV_REVIEW_REPO||(fs.existsSync(p.resolve(__dirname,'../../.git'))?p.resolve(__dirname,'../..'):'D:/翻墙ai/codex/worktrees/mcv-review-integration-1216/3d');
 const params=['--root',dest,'--packet',saved];const proof=runpy(...params,'--publish-only');assert.equal(proof.count,3);assert.equal(proof.receipt,'waiting');
 await inputReceipt(JSON.parse(fs.readFileSync(proof.delivery_path,'utf8')));await has('等工作台确认');await snap('07f-送达目录');
 const result=runpy(...params,'--review',repo);assert.equal(result.ingest.added,3);assert.equal(result.receipt,'received');
 const received=JSON.parse(fs.readFileSync(p.join(dest,'dataset_receipts',proof.submission_id+'.json'),'utf8'));
 const catalog=JSON.parse(fs.readFileSync(p.join(dest,'cured_uncured_v1','catalog.json'),'utf8'));
 const rows=Object.values(catalog.images);assert.equal(rows.length,3);assert(rows.every(r=>r.group===proof.group_id&&r.status==='pending'&&!r.human_verified&&!r.train_allowed));
 assert.deepEqual(rows.map(r=>r.metadata.sidecar.light_percent).sort(),[53,58,66]);assert(rows.some(r=>r.metadata.sidecar.notes==='合成样片 C'));
 assert.deepEqual(rows.map(r=>r.name+' '+r.sha256).sort(),received.photos.map(r=>r.file+' '+r.sha256).sort());assert.deepEqual(proof.photos.map(r=>r.file+' '+r.sha256).sort(),received.photos.map(r=>r.file+' '+r.sha256).sort());
 report.receiver=result.ingest.head;report.store_sha256=result.ingest.store_sha256;report.selection_manifest=proof.photos;
 const retry=runpy(...params,'--review',repo);assert.equal(retry.ingest.added,0);assert.equal(retry.ingest.skipped,3);
 await inputReceipt('{"status":"rejected",'+JSON.stringify(received).slice(1));await has('重复字段');
 await inputReceipt(JSON.stringify(received).replace('"file":','"f\\u0069le":"冲突.png","file":'));await has('重复字段');
 checks.push('拒绝冲突状态与嵌套等价键');
 const bad=structuredClone(received);bad.photos[0].sha256='0'.repeat(64);await inputReceipt(bad);await has('需处理');await snap('07g-回执不符');
 await inputReceipt({...received,status:'rejected',reason:'独立拒收测试'});await has('工作台拒收');
 received.photos.reverse();await inputReceipt(received);await has('工作台已接收');await snap('07h-工作台已接收');assert.equal(await page.locator('[data-action=retry]').count(),0);
 await page.reload();await hit('start');await hit('dataset');await has('工作台已接收');await hit('resumeSet',index(0));await has('尚未人工审核');
 report.group_id=proof.group_id;report.submission_id=proof.submission_id;report.selected=[1,3,5];report.selected_light=[53,58,66];report.catalog=rows.map(v=>({name:v.name,hash:v.sha256,status:v.status,group:v.group,brightness:v.metadata.sidecar.light_percent}));report.receipt=received;report.replay_added=retry.ingest.added;report.receipt.photos.reverse();
 assert.deepEqual(rows.map(r=>r.metadata.sidecar.ordinal).sort(),[1,3,5]);
 require('node:child_process').execFileSync(process.env.MCV_PYTHON||'python',['-B','-X','utf8','run_demo.py',saved,'--root',dest,'--review',repo],{cwd:__dirname});
 const sideBySide=p.join(__dirname,'选片与入库对照.html');
 fs.copyFileSync(p.join(dest,'compare-'+proof.submission_id+'.html'),sideBySide);
 const view=await browser.newPage({offline:true,viewport:{width:1100,height:850},locale:'zh-CN'});
 await view.goto(pathToFileURL(sideBySide).href);
 assert.deepEqual(await view.locator('h2').allTextContents(),[1,3,5].map(i=>'第 '+i+' 张 逐字节一致'));
 const paired=await view.locator('section img').evaluateAll(async imgs=>{
  await Promise.all(imgs.map(im=>im.decode()));
  return imgs.length===6&&imgs.every((im,i)=>im.naturalWidth===900&&im.naturalHeight===600&&im.src===imgs[i^1].src)
 });
 assert(paired);await view.screenshot({path:p.join(dir,'07j-两端原件-1100.png')});await view.close();report.raw_bytes_identical=true;
 fs.writeFileSync('paired_evidence.json',JSON.stringify(report,null,2));
 checks.push('HTML 拍五选三、未选和删除隔离、下载包重启后重试字节一致、工作台固定版本 055bd59 入库与回执、重复零新增、错误哈希与拒收、逆序核对、重启回读');
 await hit('groups');await hit('createSet');await hit('exampleSet');await page.locator('[name=batch_id]').fill('B-RETAKE');await hit('submitSet');await hit('chooseRole','[data-args*=pre_develop]');await hit('datasetPhoto');await has('本机选片');await hit('retake');await page.locator('[name=lamp]').fill('78');await hit('photo');await has('重拍对照');await snap('07i-重拍');await hit('takeNew');await has('核对选片 1 / 2');await hit('metadata');await page.locator('[name=classEdit]').selectOption({label:'已固化的标准件'});await hit('saveMeta');await has('干净参考');
 await hit('groups');await hit('resumeSet',index(1));await has('工作台已接收');checks.push('重拍不覆盖原图、选用新片、类别切换、跨组查看已收回执');
 await hit('close');await scene('signal');await has('无相机信号');assert(await page.locator('[data-action=photo]').isDisabled());await hit('full');assert(await page.locator('[data-action=photo]').isDisabled());await hit('exitFull');checks.push('无信号不补图，不拍照');
 console.log('passed',checks.length,'selection flow cases');
 assert.deepEqual(errors,[]);assert.deepEqual(network,[]);
 }catch(err){console.error('screen:',(await body()).slice(0,500));await page.screenshot({path:p.join(dir,'failure.png')});throw err}
 finally{fs.writeFileSync('selection_checks.json',JSON.stringify({checks,sizes,errors,network},null,2))}
 }finally{await browser.close()}
})().catch(e=>{console.error(String(e).slice(0,800),e.stack?.slice(-320));process.exitCode=1});
