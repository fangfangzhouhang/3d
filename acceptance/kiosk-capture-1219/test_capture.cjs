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
   await page.setViewportSize({width,height});await page.goto(file);await hit('start');await step(1);await snap('01-起点');
   assert.equal(await page.locator('[data-action=coarse]:enabled').count(),0);
   await yes('zero');await yes('arm');assert(await page.locator('[data-action=focus]').isDisabled());assert(await page.locator('[data-dir=lower]').isDisabled());
   await jog('right');await jog('up');await jog('raise');await snap('01a-手动粗调');await hit('gear');await snap('01f-步长');await hit('setGear','[data-args*="10}"]');
   await jog('lower');assert(await page.locator('[data-action=focus]').isDisabled());await jog('raise');
   const glow=page.locator('[name=lamp]');await glow.fill('0');assert(await page.locator('[data-action=focus]').isDisabled());await glow.fill('41');
   await page.locator('[data-preview]').dblclick();await has('仅照片');await has('点动已锁定');assert.equal(await page.locator('[data-action=coarse]').count(),0);await snap('01g-全屏');
   assert.equal(await glow.inputValue(),'41');await glow.fill('76');await hit('exitFull');await step(1);assert.equal(await glow.inputValue(),'76');
   await hit('full');await page.locator('[data-preview]').tap();await page.locator('[data-preview]').tap();await step(1);
   const [plain]=await Promise.all([page.waitForEvent('download'),hit('photo')]);assert(plain.suggestedFilename().startsWith('mock-'));assert.equal(fs.readFileSync(await plain.path()).readUInt32BE(16),900);
   await hit('dataset');await hit('createSet');await snap('01h-开组');await hit('exampleSet');await hit('submitSet');await snap('01i-数据采集');await hit('close');
   await yes('focus');await has('焦点已确认');await snap('01c-焦点');await hit('next');await step(2);await snap('02-扫描');
   checks.push('手动和全屏验证 '+width);
 }
 assert.deepEqual(errors,[]);assert.deepEqual(network,[]);
 }catch(err){console.error('screen:',(await body()).slice(0,500));await page.screenshot({path:p.join(dir,'failure.png')});throw err}
 finally{fs.writeFileSync('capture_checks.json',JSON.stringify({checks,sizes,errors,network},null,2))}
 }finally{await browser.close()}
})().catch(e=>{console.error(String(e).slice(0,800),e.stack?.slice(-320));process.exitCode=1});
