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
 for (const [width,height] of [[800,480],[1920,1080]]){
   await page.setViewportSize({width,height});await page.goto(file);await snap('00-封面');await hit('start');await step(1);await snap('01-起点');
   await hit('hardware');await snap('01b-能力');await hit('close');await yes('zero');await yes('arm');await jog('raise');await snap('01a-手动粗调');await yes('focus');await has('焦点已确认');await snap('01c-焦点');
   await hit('next');await step(2);await snap('02-扫描');await yes('scan');await page.waitForTimeout(510);await snap('02b-采集');await has('拼接完成');
   await hit('tiles');await hit('tiles','[data-args*="1"]');await hit('close');await hit('aligned');await snap('02c-全图');
   await hit('next');await step(3);await snap('03a-待标点');await hit('example');await snap('03-标点');
   await hit('range');await snap('03b-范围');await hit('applyRange');await snap('03c-叠加');
   await hit('next');await step(4);await yes('locate');await snap('04-微调');await hit('nudge','[data-args*="x&quot;:1"]'.replace('&quot;','\\"'));await yes('finishAdjust');await hit('next');await step(5);
   await snap('05-复检');assert.equal(await page.locator('[data-action=visit]').count(),0);
   await hit('finding');await snap('05b-结构');await hit('close');await hit('mode','[data-args*=wipe]');await snap('05c-滑动');
   await hit('decision');await hit('setDecision','[data-args*="0"]');await yes('end');await step(6);await snap('06-报告');
   const r=JSON.parse(await getReport('json'));fileOK(r);assert.equal(r.evidence[0].source,'no_return');assert.equal(r.evidence[0].human,'需复核');assert.equal(r.history.length,0);assert((await getReport('html')).includes('未回位'));
   checks.push(width+'×'+height+' 触屏六步、预演、分块、缺限位不回位、读回 JSON 和 HTML');
   console.log('passed',width);
 }

 await page.setViewportSize({width:800,height:480});await page.reload();await hit('history');await hit('past','[data-index="0"]');await has('演练详情');await hit('close');checks.push('重载后可打开本地历史记录');
 await hit('start');await scene('ready');await startFocus();await doScan();
 const draw=async(kind,dx,dy)=>{
  await hit('add','[data-args*="'+kind+'"]');
  const can=page.locator('[data-editor-canvas]');await can.waitFor();await page.waitForTimeout(250);
  const {x,y,width:w,height:h}=await can.boundingBox(),cx=x+w/2+dx,cy=y+h/2+dy;
  await page.mouse.move(cx,cy);await page.mouse.down();await page.mouse.move(cx+39,cy+32,{steps:7});await page.mouse.up();
  if(kind==='P'){await snap('03d-绘制');await page.locator('[data-editor-action=undo]').tap();await page.locator('[data-editor-action=redo]').tap()}
  await page.locator('[data-editor-action=save]').tap();
 };
 await draw('P',-60,-60);await draw('T',30,15);await draw('T',-25,45);await has('T2');
 await hit('edit','[data-args*=T2]');await hit('include');await has('已排除');await hit('edit','[data-args*=T2]');await hit('include');
 await hit('next');await yes('locate');await yes('finishAdjust');assert.equal(await page.locator('[data-action=next]').count(),0);
 await yes('locate');await hit('stride');await hit('setstep','[data-args*="5"]');await page.locator('[aria-label="向左"]').tap();await yes('finishAdjust');await hit('next');
 assert.equal(await page.locator('[data-action=visit]').count(),0);await yes('away');await yes('visit');await has('复检 '+ (await page.locator('.p-strip .selected').innerText()).split(' ')[0]+' · 模拟回位');await snap('05d-模拟回位');
 await hit('decision');await hit('setDecision','[data-args*="3"]');await hit('yes');await yes('end');
 const saved=JSON.parse(await getReport('json'));fileOK(saved);assert.equal(saved.items.length,3);assert.equal(saved.history.length,1);const actual=saved.evidence.find(q=>q.id===saved.history[0].id),other=saved.evidence.find(q=>q.id!==actual.id);assert.equal(other.human,'自动跳过');assert.equal(actual.human,'强制继续');assert.equal(actual.source,'synthetic_return_pair');
 assert((await getReport('html')).includes('data:image/jpeg'));checks.push('原编辑器手绘保护矩形与两个圆、撤销重做、排除纳入、多团检查、非零微调、先离位后回位、强制继续未改结论');
 await hit('again');await scene('missing');await baseRun();await yes('away');await yes('visit');assert.equal(await page.locator('[data-action=mode]').count(),1);
 await has('缺少合格参照');await hit('back');await hit('back');await hit('edit','[data-args*=P1]');await hit('remove');await hit('yes');await hit('next');assert.equal(await page.locator('[data-action=next]').count(),0);await hit('end');await hit('yes');const invalid=JSON.parse(await getReport('json'));fileOK(invalid);assert.equal(invalid.history[0].historical,true);assert.equal(invalid.evidence[0].source,'no_return');checks.push('缺参照不显示合格示例，标注变化作废旧终点、历史回位与当前证据分离');
 await hit('again');await scene('low');await startFocus();await has('清晰度不足');await page.locator('[name=lamp]').fill('80');await yes('focus');await has('焦点已确认');checks.push('低置信、调光、重试对焦');
 await scene('ready');await yes('zero');await yes('arm');await yes('skipfocus');await hit('next');await hit('size','[data-args*="5"]');await yes('scan');await has('拼接完成');await hit('next');await hit('example');await hit('range');await page.locator('[name=radius]').fill('200');await has('触及保护区');await hit('applyRange');await hit('next');await yes('locate');await yes('finishAdjust');await hit('next');await has('未确认焦点');
 assert.equal(await page.locator('[data-action=away]').count(),0);await yes('end');const skipped=JSON.parse(await getReport('json'));fileOK(skipped);assert.equal(skipped.frames,88);assert.equal(skipped.focus,'skipped');checks.push('跳过对焦、5 mm 88 幅、预演越界提示、禁止自动回位');
 await hit('again');await scene('power');assert.equal(await page.locator('[data-action=zero]').count(),0);await yes('end');fileOK(JSON.parse(await getReport('json')));checks.push('电机电源未知，锁定模拟运动，允许保存未完成记录');
 await hit('again');await scene('current');await yes('zero');await yes('arm');await jog('raise');await hit('focus');await page.locator('.p-head [data-action=stop]').tap();await has('保存已有记录');assert.equal(await page.locator('[data-action=yes]').count(),0);await yes('end');const stopped=JSON.parse(await getReport('json'));fileOK(stopped);assert(stopped.stop);assert.equal(stopped.samples.length,0);
 await hit('again');await startFocus();await page.waitForTimeout(240);await page.locator('.p-head [data-action=stop]').tap();await page.waitForTimeout(1900);await has('保存已有记录');await yes('end');const partial=JSON.parse(await getReport('json'));fileOK(partial);assert(partial.stop&&partial.samples.length<21);checks.push('确认窗口及采样中均可停止，撤销武装，旧确认不能复活');
 console.log('passed all',checks.length);

 await hit('home');await hit('features');await snap('00b-重点体验');await hit('tour','[data-id="0"]');await has('本轮能做到哪一步');await hit('tour');await has('样例预览');await hit('range');await page.locator('[name=radius]').fill('150');await has('触及保护区');await hit('applyRange');await snap('03e-预演冲突');await hit('tourNext');await has('P1 内有缺口');await hit('mode','[data-args*=wipe]');await page.locator('[name=wipe]').fill('26');assert.equal(await page.locator('.p-divider').evaluate(e=>e.style.left),'26%');await hit('magnify');await snap('05e-放大滑动');await hit('tourBack');await hit('leaveTour');await hit('start');
 await page.locator('.step-menu summary').tap();await snap('01d-步骤指引');await page.locator('.workflow-steps li button').nth(4).tap();await has('第 5 步');await hit('close');await step(1);checks.push('重点体验、误差越界、滑动分隔线、放大、跨步骤阅读指引且流程位置不变');
 await page.setViewportSize({width:1024,height:600});await snap('01-起点');await hit('home');await hit('features');await hit('tour','[data-id="2"]');await snap('05-复检');await hit('mode','[data-args*=wipe]');await snap('05c-滑动');await hit('leaveTour');
 await page.setViewportSize({width:390,height:844});await snap('00-封面');await hit('start');await snap('01-起点');await hit('home');await hit('features');await hit('tour','[data-id="1"]');await snap('03-标点');await hit('tourNext');await snap('05-复检');await hit('mode','[data-args*=wipe]');await snap('05c-滑动');
 assert.equal(sizes.flatMap(v=>v.clipped).length,0,'clipped control');assert.equal(sizes.flatMap(v=>v.tiny).length,0,'small control');
 checks.push('1024×600 横屏与 390×844 竖屏抽检，图像长宽比偏差低于 1.2%');
 console.log('total',checks.length);

 assert.deepEqual(errors,[]);assert.deepEqual(network,[]);
 }catch(err){console.error('screen:',(await body()).slice(0,500));await page.screenshot({path:p.join(dir,'failure.png')});throw err}
 finally{fs.writeFileSync('checks.json',JSON.stringify({checks,sizes,errors,network},null,2))}
 }finally{await browser.close()}
})().catch(e=>{console.error(String(e).slice(0,800),e.stack?.slice(-320));process.exitCode=1});
