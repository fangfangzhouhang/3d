// Node.js + Playwright. The original package stays read-only. Every service has
// its own copy and loopback-only Mock bridge with the normal 20 second dialog.
const assert=require('node:assert/strict'), fs=require('node:fs'), path=require('node:path');
const {spawn}=require('node:child_process'), {once}=require('node:events');
const {createHash}=require('node:crypto'), os=require('node:os');
const deps=path.join(os.homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules');
const {chromium}=require(path.join(deps,'playwright')), {PNG}=require(path.join(deps,'pngjs'));
const source=path.resolve(__dirname,'../independent-confirm-1213');
const input=path.resolve(process.argv[2]||path.join(__dirname,'../../../mcv-ux-qa/view-hz372r25/input'));
const sheet=path.resolve(__dirname,'../../MicroCleaningVision/webui/styles.css');
const output=fs.mkdtempSync(path.join(__dirname,'pair-'));
const write=(name,obj)=>fs.writeFileSync(name,JSON.stringify(obj,null,2)+'\n');
const sha=bytes=>createHash('sha256').update(bytes).digest('hex');
const files=JSON.parse(fs.readFileSync(path.join(source,'input-hashes.json')));
for (const item of files) assert.equal(sha(fs.readFileSync(path.join(input,item.name))),item.Hash.toLowerCase(),item.name);
const original=fs.readFileSync(path.join(input,'app/webui/styles.css')), updated=fs.readFileSync(sheet);
assert.equal(sha(original),'de25528f48dea2e04ac12ba00929cb8281a633906f2364bc191311be6efda251');
assert.equal(updated.toString().replace(/^mcv-shell:has\(#modal \.overlay\) \.kiosk-header \[data-arm-status\].*\r?\n/gm,''),original.toString());
const summary={verifiedInputFiles:files.length,original:sha(original),updated:sha(updated),runner:sha(fs.readFileSync(path.join(source,'runner.py'))),cases:[]};
console.log(output);
function measure(bytes,rect){
  const {width,data}=PNG.sync.read(bytes), lights=[];
  for(let y=Math.ceil(rect.top)+3;y<Math.floor(rect.bottom)-3;y++)
    for(let x=Math.ceil(rect.left)+4;x<Math.floor(rect.right)-4;x++){
      const pos=(y*width+x)*4;
      const linear=c=>{const t=c/255;return t<=.04045?t/12.92:((t+.055)/1.055)**2.4};
      lights.push(linear(data[pos])*.2126+linear(data[pos+1])*.7152+linear(data[pos+2])*.0722);
    }
  lights.sort((a,b)=>a-b);
  const lower=lights[Math.floor(lights.length*.01)],upper=lights[Math.floor(lights.length*.99)];
  return {pixels:lights.length,lower,upper,contrast:+((upper+.05)/(lower+.05)).toFixed(2)};
}
async function run(browser,width,height,version){
  const dir=path.join(output,version+'-'+width+'x'+height);
  fs.mkdirSync(dir);
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'mcv-arm-view-'));
  fs.cpSync(input,path.join(tmp,'isolated'),{recursive:true,filter:file=>path.basename(file)!=='output'});
  fs.copyFileSync(path.join(source,'runner.py'),path.join(tmp,'runner.py'));
  const target=path.join(tmp,'isolated/app/webui/styles.css');
  if(version==='after') fs.copyFileSync(sheet,target);
  const data=path.join(tmp,'data');
  const child=spawn('python',['-I','-B','runner.py','--data',data],{cwd:tmp,windowsHide:true,stdio:['ignore','pipe','pipe']});
  const end=once(child,'exit');
  child.stderr.on('data',data=>fs.appendFileSync(path.join(dir,'bridge.log'),data));
  const ctx=await browser.newContext({hasTouch:true,viewport:{width,height},serviceWorkers:'block',deviceScaleFactor:1});
  const record={width,height,version,images:{},intents:[],errors:[]};
  try {
    const {url,mode}=await Promise.race([once(child.stdout,'data').then(([data])=>JSON.parse(data)),end.then(()=>{throw Error('offline bridge did not start')})]);
    assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/$/); assert.equal(mode,'mock');
    record.runtime=JSON.parse(fs.readFileSync(path.join(data,'runtime.json')));
    assert.equal(record.runtime.serial_class,'MockF103Serial');
    assert.equal(record.runtime.confirm_timeout,20);
    await ctx.route('**/*',r=>r.request().url().startsWith(url)?r.continue():r.abort());
    const p=await ctx.newPage();p.setDefaultTimeout(6500);
    p.on('pageerror',e=>record.errors.push(e.message));
    p.on('response',r=>{
      if(r.url()===url+'api/intents'){
        let {intent,args}=r.request().postDataJSON();
        record.intents.push({intent,answer:args?.answer,status:r.status()});
      }
    });
    const action=name=>p.locator('[data-action="'+name+'"]:visible').first();
    const shot=async name=>{
      await p.evaluate(()=>document.fonts.ready);
      await p.waitForTimeout(450);
      const observed=await p.evaluate(async()=>{
        const s=await (await fetch('/api/state')).json();
        const status=document.querySelector('[data-arm-status]');
        const info={armed:s.armed,scope:s.arm_scope,stopped:s.stopped,dialog:s.confirmation?.kind,label:status.innerText,
          pointer:getComputedStyle(status).pointerEvents,rect:status.getBoundingClientRect().toJSON(),hit:{}};
        const selectors={logo:'.kiosk-header .logo',steps:'.step-menu summary',mode:'.mode-menu summary',
          tools:'.tools-menu summary',arm:'[data-arm-status]',stop:'.global-stop',
          confirm:'mcv-confirm .primary',cancel:'mcv-confirm button:not(.primary)'};
        for(const [key,selector] of Object.entries(selectors)){
          const el=document.querySelector(selector);
          if(!el)continue;
          const r=el.getBoundingClientRect(),hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
          info.hit[key]=el.contains(hit)?'control':hit.matches('#modal .overlay')?'scrim':hit.tagName;
        }
        return info;
      });
      const bytes=await p.screenshot({path:path.join(dir,name+'.png')});
      observed.pixels=measure(bytes,observed.rect);
      observed.sha256=sha(bytes);
      record.images[name]=observed;
      console.log(version,width,name,observed.label,observed.pixels.contrast);
      assert.equal(observed.label,observed.armed?'流程已武装':'未武装');
      if(observed.dialog){
        for(const k of ['mode','tools','steps','logo','arm'])assert.equal(observed.hit[k],'scrim',k);
        for(const k of ['stop','confirm','cancel'])assert.equal(observed.hit[k],'control',k);
        if(version==='after')assert.equal(observed.pointer,'none');
      }
      return observed;
    };
    const css=p.waitForResponse(r=>new URL(r.url()).pathname==='/styles.css');
    await p.goto(url);
    record.loadedCss=sha(await (await css).body());
    assert.equal(record.loadedCss,sha(fs.readFileSync(target)));
    await action('flow.nav').tap();
    await action('camera.open').tap();
    await p.waitForFunction(()=>document.querySelector('mcv-shell').state?.phase==='live');
    await action('zero').tap();
    const confirm=p.locator('mcv-confirm .primary');
    await confirm.waitFor();
    assert.equal((await shot('01-zero')).dialog,'zero');
    await confirm.tap();
    await action('arm').tap();
    await p.waitForFunction(()=>document.querySelector('mcv-shell').state?.arm_scope==='workflow');
    assert.equal((await shot('02-armed')).armed,true);
    await action('detect').tap();
    await confirm.waitFor();
    const pending=await shot('03-pending');
    assert.equal(pending.dialog,'motion');assert.equal(pending.armed,true);
    for(const control of ['.tools-menu summary','.mode-menu summary','[data-arm-status]']){
      const b=await p.locator(control).first().boundingBox();
      await p.touchscreen.tap(b.x+b.width/2,b.y+b.height/2);
      assert.equal(await p.locator('.kiosk-menu[open]').count(),0);
      assert.ok(await confirm.isVisible());
    }
    await p.locator('.global-stop').tap();
    await p.waitForFunction(()=>{const s=document.querySelector('mcv-shell').state;return s.stopped&&!s.armed&&!s.confirmation});
    await confirm.waitFor({state:'hidden'});
    assert.equal((await shot('04-stopped')).armed,false);
    assert.equal(record.intents.filter(i=>i.intent==='stop'&&i.status===200).length,1);
    assert.equal(record.intents.filter(i=>i.intent==='confirm'&&i.answer&&i.status===200).length,1);
    assert.deepEqual(record.errors,[]);
    summary.cases.push(record);
  } finally {
    write(path.join(dir,'record.json'),record);
    await ctx.close();
    child.kill();await end;
    if(path.dirname(fs.realpathSync(tmp))===fs.realpathSync(os.tmpdir())&&path.basename(tmp).startsWith('mcv-arm-view-'))
      fs.rmSync(tmp,{recursive:true,force:true});
  }
}
async function main(){
  const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true,
    args:['--disable-background-networking','--disable-sync','--disable-component-update','--no-first-run','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']});
  summary.browser=browser.version();
  try{
    for(const [width,height] of [[1280,800],[800,480]]){
      for(const version of ['before','after'])await run(browser,width,height,version);
      const [old,next]=summary.cases.slice(-2).map(c=>c.images);
      for(const name of Object.keys(old)){
        assert.deepEqual(old[name].rect,next[name].rect,'status changed position');
        assert.deepEqual(old[name].hit,next[name].hit,'click target changed');
        if(old[name].dialog){
          assert.ok(old[name].pixels.contrast<4.5,'original issue not reproduced');
          assert.ok(next[name].pixels.contrast>=7,'status still obscured');
        }else assert.equal(old[name].pixels.contrast,next[name].pixels.contrast,'non-modal style changed');
      }
    }
    summary.passed=true;
  }finally{await browser.close()}
}
main().catch(error=>{summary.passed=false;summary.failure=String(error);console.error(error);process.exitCode=1})
  .finally(()=>write(path.join(output,'summary.json'),summary));
