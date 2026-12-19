/* Product pages and real HTTP. No fulfilled routes, UI state injection or manual imports. */
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const {join} = require('node:path');
const [touchPort,deskPort,output]=process.argv.slice(2);
const address=p=>{
 assert.ok(/^\d+$/.test(p)&&Number(p)>0&&Number(p)<65536);
 return 'http://127.0.0.1:'+p;
};
const endpoints=[address(touchPort),address(deskPort)];
(async()=>{
 const browser=await chromium.launch({headless:true,channel:process.env.MCV_TEST_BROWSER||'chrome'});
 const touch=await browser.newPage({viewport:{width:1280,height:800},hasTouch:true});
 const desk=await browser.newPage({viewport:{width:1280,height:800}});
 const errors=[],intents=[],deskWrites=[];
 const grab=(page,name)=>page.screenshot({path:join(output,name+'.png'),animations:'disabled'});
 try{
  for(const page of [touch,desk]){
   page.setDefaultTimeout(14000);
   page.on('pageerror',error=>errors.push(error.message));
   // Allow the fixture services only. Never let the test visit a deployed server.
   await page.route('**/*',route=>{
    const req=route.request(),url=new URL(req.url());
    if(!endpoints.includes(url.origin))return route.abort();
    if(req.method()==='POST'){
     if(page===desk)deskWrites.push(url.pathname);
     if(page===touch&&url.pathname==='/api/intents'){
      const intent=req.postDataJSON().intent;
      intents.push(intent);
      // The live component asks for light status once. Its serial port is disabled and blocked in Python.
      if(!['light.probe','camera.open','dataset.open','dataset.capture','dataset.edit','dataset.send'].includes(intent)){
       errors.push('unexpected intent '+intent);
       return route.abort();
      }
     }
    }
    return route.continue();
   });
  }
  const node=s=>touch.locator(s);
  const tap=s=>node(s).tap();
  const pick=(key,i)=>tap('[data-pick="'+key+'"]'+(i===undefined?'':'[data-index="'+i+'"]'));
  const wait=t=>touch.getByText(t,{exact:false}).first().waitFor();
  await desk.goto(endpoints[1]+'/?inbox=1');
  await desk.locator('#deliveryTitle').filter({hasText:'自动收件中'}).waitFor();
  assert.equal(await desk.locator('#queue button').count(),0);
  await touch.goto(endpoints[0]+'/#capture',{waitUntil:'domcontentloaded'});
  await node('[data-open-picker]').waitFor();
  await touch.waitForFunction(()=>document.querySelector('mcv-shell')?.state?.mode==='real');
  const panel='mcv-dataset-capture-panel ';
  await node(panel+'select[name=category]').selectOption('未固化');
  for(const [name,value] of Object.entries({design_id:'合成测试',batch_id:'双端联调',resin_batch:'SIM'}))
   await node(panel+'input[name='+name+']').fill(value);
  await tap('[data-dataset-open]');
  await node('[data-dataset-capture]').waitFor();
  await node('select[name=role]').selectOption('pre_develop');
  assert(await node('[data-dataset-capture]').isDisabled(),'no photo before camera');
  await touch.getByRole('button',{name:'打开相机',exact:true}).first().tap();
  let previous='';
  for(let i=1;i<=5;i++){
   await touch.waitForFunction(last=>{
    const s=document.querySelector('mcv-shell')?.state;
    return s?.evidence==='camera'&&s.frame&&s.frame!==last&&!document.querySelector('[data-dataset-capture]').disabled;
   },previous);
   previous=await touch.locator('mcv-shell').evaluate(el=>el.state.frame);
   const prior=await node('mcv-shell').evaluate(el=>el.state.dataset.last_photo?.file||'');
   await tap('[data-dataset-capture]');
   await touch.waitForFunction(old=>{
    const next=document.querySelector('mcv-shell').state.dataset.last_photo?.file;
    return next&&next!==old;
   },prior);
  }
  await tap('[data-open-picker]');
  await node('[data-cp-screen=tray]').waitFor();
  assert.equal(await node('.cp-film').count(),5);
  await pick('photo',2);await pick('edit');
  await node('[name=cpRole]').selectOption('recheck');
  await node('[name=cpNotes]').fill('合成测试 03 · 检查边缘');
  await pick('save');await node('[data-cp-screen=tray]').waitFor();
  await pick('tick',1);await wait('核对选片 4 / 5');
  await pick('photo',3);await pick('remove');await wait('核对选片 3 / 5');
  await pick('review');await node('[data-pick=submit]').waitFor();
  await touch.waitForFunction(()=>[...document.querySelectorAll('.cp-batch img')].every(i=>i.naturalWidth));
  assert.equal(await node('.cp-batch figure').count(),3);
  assert.equal(await desk.locator('#queue button').count(),0);
  const code=(await node('.cp-batch-id strong').innerText()).match(/#[0-9]{1,6}$/)?.[0];
  assert.ok(code,'missing group code on the submission preview');
  await grab(touch,'01-before-send');
  const start=Date.now();
  await pick('submit');
  const [touchMs,deskMs]=await Promise.all([
   wait('尚未人工审核').then(()=>Date.now()-start),
   desk.locator('#deliveryTitle').filter({hasText:'最新 3 张'}).waitFor().then(()=>Date.now()-start)
  ]);
  assert.ok((await node('.cp-batch-id strong').innerText()).endsWith(code));
  assert.ok((await desk.locator('#deliveryNote').innerText()).includes(code));
  const when=await node('.cp-sheet time').evaluate(t=>({utc:t.dateTime,local:t.innerText}));
  const local=new Date(when.utc);
  assert.equal(when.local.slice(-8),[local.getHours(),local.getMinutes(),local.getSeconds()]
   .map(n=>String(n).padStart(2,'0')).join(':'));
  assert.ok((await desk.locator('#deliveryNote').innerText()).includes(when.local.slice(-8,-3)));
  assert.equal(await node('[data-pick=retry]').count(),0);
  await touch.waitForFunction(()=>[...document.querySelectorAll('.cp-batch img')].every(i=>i.naturalWidth));
  await grab(touch,'03-acknowledged');
  await desk.waitForFunction(()=>document.querySelectorAll('#queue button').length===3&&
   [...document.querySelectorAll('#queue img,#deliveryStack img')].every(i=>i.naturalWidth));
  await grab(desk,'02-inbox');
  assert.equal(await desk.locator('#queue button').count(),3);
  assert.deepEqual(deskWrites,[]);
  assert.deepEqual(errors,[]);
  assert.equal(intents.filter(x=>x==='dataset.send').length,1);
  assert.equal(intents.filter(x=>x==='dataset.capture').length,5);
  process.stdout.write(JSON.stringify({pages:2,selected:[1,3,5],excluded:[2,4],captures:5,send_taps:1,
   acknowledgement_visible_ms:touchMs,workbench_visible_ms:deskMs,matching_batch_code:code,local_time_matches:true,
   light_status_requests:intents.filter(x=>x==='light.probe').length,
   workbench_posts:deskWrites.length,manual_imports:0,browser_errors:0}));
 }catch(error){
  await grab(touch,'failure-touch');await grab(desk,'failure-desk');
  console.error(JSON.stringify({intents,deskWrites,errors}));
  throw error;
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
