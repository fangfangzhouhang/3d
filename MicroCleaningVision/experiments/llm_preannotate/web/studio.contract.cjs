/* Browser-only contract test. No network, production images, keys or user data. */
const assert=require('node:assert/strict'),path=require('node:path');
const {chromium}=require('playwright');
(async()=>{
 const browser=await chromium.launch({headless:true,channel:process.env.MCV_TEST_BROWSER||'chrome'});
 try{
  for (const width of [1440,1024,390,320]){
   const page=await browser.newPage({viewport:{width,height:width>700?900:844}});
   const errors=[];page.on('pageerror',e=>errors.push(e.message));
   const item={id:'a'.repeat(64),name:'probe-contract-0001.png',source:'legacy',material:'resin',status:'pending',width:640,height:480,group:'TEST',count:0,revision:0,instances:[]};
   const plastic={...item,id:'b'.repeat(64),material:'plastic',name:'plastic.png'};
   const body={items:[item,plastic],jobs:[],csrf:'test-session',capabilities:{sam:true,llm:false,local_regions:true,export_yolo:true,workflow:2},local:true};
   const data='<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480"><rect width="640" height="480" fill="#647484"/><path d="M230 200 h200 v112 h-200Z" fill="#aabbcd"/></svg>';
   let last=null,conflict=false,authorized=width!==320;
   await page.route('**/*',async route=>{
    const q=route.request(),u=new URL(q.url()).pathname;
    if(u==='/')return route.fulfill({path:path.join(__dirname,'index.html')});
    if(['/studio.js','/studio.css'].includes(u))return route.fulfill({path:path.join(__dirname,u.slice(1))});
    if(u==='/api/login'){
     assert.equal(q.postDataJSON().token,'temporary-fixture');authorized=true;
     return route.fulfill({json:{ok:true}});
    }
    if(!authorized)return route.fulfill({status:401,json:{error:'配对'}});
    if(u==='/api/state')return route.fulfill({json:body});
    if(u.startsWith('/api/image/'))return route.fulfill({body:data,contentType:'image/svg+xml'});
    if(u.startsWith('/api/item/'))return route.fulfill({json:u.endsWith(item.id)?item:plastic});
    if(q.method()==='POST')assert.equal(q.headers()['x-csrf'],body.csrf);
    if(u==='/api/export'){
     const opts=q.postDataJSON();
     if(!opts.dry_run){assert.equal(opts.lighting,true);assert.equal(opts.rotation,true);}
     return route.fulfill({json:{eligible:3,train:2,val:1,augmented:opts.dry_run?0:10,ready:true,skipped:{},issues:[],path:opts.dry_run?'':'fixture/data.yaml'}});
    }
    if(u==='/api/contours')return route.fulfill({json:{issues:[{id:q.postDataJSON().instances[0].id,reason:'单个实例有孔洞'}]}});
    if(u==='/api/brush'){
     const {strokes,instance}=q.postDataJSON();assert.ok(strokes[0].points.length);
     assert.ok(['add','erase'].includes(strokes[0].mode));
     return route.fulfill({json:{instance:{...instance,origin:'human_brush',polygon:[[300,200],[340,215],[330,270]]}}});
    }
    if(u==='/api/tidy'){
     return route.fulfill({json:{instance:{...q.postDataJSON().instance,origin:'human_tidy',polygon:[[280,220],[350,220],[350,265]]},removed:12,filled:4}});
    }
    if(u==='/api/review'){
     if(conflict)return route.fulfill({status:409,json:{error:'conflict'}});
     last=q.postDataJSON();Object.assign(item,{...last,status:last.action==='approve'?'verified':'draft',count:last.instances.length,revision:item.revision+1});
     return route.fulfill({json:item});
    }
    if(u==='/api/segment')return route.fulfill({json:{instances:[{id:'t1',cls:1,box:[220,170,320,280],origin:'test'}]}});
    if(u==='/api/process'){assert.deepEqual(q.postDataJSON().ids,[item.id]);assert.equal(q.postDataJSON().mode,'v2.1');return route.fulfill({json:{queued:1}});}
    return route.fulfill({status:404});
   });
   page.setDefaultTimeout(5000);
   await page.goto('http://localhost:9988/');
   if(width===320){await page.fill('#token','temporary-fixture');await page.locator('#confirm').click();}
   await page.locator('#editMode:enabled').waitFor();
   const click=id=>page.locator('#'+id).click();
   if(process.env.MCV_TEST_SCREENSHOTS)await page.screenshot({path:path.join(process.env.MCV_TEST_SCREENSHOTS,'contract-'+width+'.png'),fullPage:true});
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),width);
   assert.equal(await page.locator('#polygon').isVisible(),false);
   assert.equal(await page.locator('html').getAttribute('data-theme'),'dark');
   await click('theme');assert.equal(await page.locator('html').getAttribute('data-theme'),'light');await click('theme');
   assert.equal(await page.locator('#reference').isVisible(),false);
   await click('split');await page.locator('#reference').waitFor();
   assert.equal(await page.locator('#split').getAttribute('aria-pressed'),'true');
   const paired=await page.locator('#reference,#canvas').evaluateAll(list=>list.map(el=>[el.clientWidth,el.clientHeight]));
   assert.deepEqual(paired[0],paired[1]);await click('overlay');
   assert.equal(await page.locator('#reference').isVisible(),false);
   await click('exportSet');await page.locator('#exportCounts').filter({hasText:'符合条件'}).waitFor();
   await page.check('#lighting');await page.check('#rotation');
   assert.match(await page.locator('#exportCounts').innerText(),/13 张/);
   await click('confirm');await page.getByText('fixture/data.yaml').waitFor();await click('confirm');
   await click('detailOpen');assert.equal(await page.locator('#filename').innerText(),item.name);
   await click('detailBack');
   await click('queueOpen');
   await page.fill('#search','plastic');
   assert.equal(await page.locator('#queue button').count(),1);
   await page.keyboard.press('Escape');
   assert.equal(await page.locator('#search').inputValue(),'');
   await click('queueOpen');
   const overflow=await page.locator('#queue button').evaluateAll(rows=>rows.some(row=>row.scrollHeight>row.clientHeight+1));
   assert.equal(overflow,false,'library grid content overlaps another row');
   assert.equal(await page.locator('#progressText').innerText(),'已通过 0 / 可审 1');
   await click('batch');
   const model=page.locator('select:has(option[value="v2.1"])');
   assert.equal(await model.inputValue(),'v2.1');
   await model.selectOption('v2.1');await click('confirm');
   await page.locator('#queuePanel').waitFor({state:'hidden'});await click('editMode');
   await click('polygon');
   const draw=async(x,y)=>page.locator('#canvas').click({position:{x,y}});
   const box=await page.locator('#canvas').boundingBox(),x=box.width/2,y=box.height/2;
   await draw(x-30,y-25);await draw(x+44,y);await draw(x,y+32);await click('finish');
   assert.equal(await page.locator('#objCount').innerText(),'1');
   const fitScale=await page.locator('#scale').textContent();
   assert.equal(await page.locator('#guides').getAttribute('aria-pressed'),'true');
   await page.locator('.objname').first().click();
   const zoom=await page.locator('#scale').textContent();
   assert.ok(parseInt(zoom)>parseInt(fitScale));
   const exact=()=>page.locator('#canvas').evaluate(el=>el.toDataURL());
   const beforePeek=await exact();
   await page.keyboard.down('m');assert.notEqual(await exact(),beforePeek);await page.keyboard.up('m');
   assert.equal(await page.locator('#scale').textContent(),zoom);assert.equal((await exact())===beforePeek,true);
   await click('queueOpen');await click('queueClose');assert.equal((await exact())===beforePeek,true);
   await page.locator('.objname').first().click();
   assert.equal(await page.locator('#scale').textContent(),fitScale);
   const painted=()=>page.locator('#canvas').evaluate(el=>el.toDataURL());
   const guides=await painted();await click('guides');assert.notEqual(await painted(),guides);
   await click('raw');assert.ok(await page.locator('#guides').isDisabled());
   await click('overlay');await click('guides');
   if(process.env.MCV_TEST_SCREENSHOTS)await page.screenshot({path:path.join(process.env.MCV_TEST_SCREENSHOTS,'guides-'+width+'.png'),fullPage:true});
   await click('geometry');await page.locator('.issue').click();await click('tidy');
   await page.locator('#finish').filter({hasText:'采用修整'}).waitFor();await click('cancelEdit');
   assert.equal(await page.locator('#currentEdit').isVisible(),false);
   await click('tidy');await page.locator('#finish').filter({hasText:'采用修整'}).waitFor();await click('finish');await click('undo');
   await click('add');await draw(x,y);await page.locator('#erase:enabled').waitFor();await click('erase');await draw(x+3,y);
   await page.locator('#add:enabled').waitFor();await click('undo');await click('undo');
   await click('fit');
   await page.locator('#instances select').selectOption('0');
   await click('undo');await click('save');await click('confirm');
   assert.equal(last.instances[0].cls,1);assert.equal(last.instances[0].polygon.length,3);
   assert.ok(last.seconds>=0);
   await click('positive');await draw(x,y);await click('negative');await draw(x+23,y-20);await click('finish');
   await page.locator('#instances .objrow').nth(1).waitFor();
   const second=page.locator('#instances .objrow').nth(1);
   await second.locator('select').scrollIntoViewIfNeeded();
   assert.ok(await second.evaluate(r=>r.getBoundingClientRect().right<=innerWidth&&r.getBoundingClientRect().left>=0));
   assert.equal(await page.locator('#approve').isDisabled(),true);
   await click('undo');
   conflict=true;await click('save');await click('confirm');
   await page.locator('#dialogError').filter({hasText:'版本冲突'}).waitFor();
   await click('cancel');assert.equal(await page.locator('#approve').isDisabled(),true);
   await page.reload();await page.locator('#editMode:enabled').waitFor();conflict=false;
   assert.equal(await page.locator('html').getAttribute('data-theme'),'dark');
   await click('theme');await click('focusView');assert.equal(await page.locator('.inspector').isVisible(),false);
   await page.keyboard.press('Escape');assert.equal(await page.locator('.inspector').isVisible(),true);
   await click('reject');await click('confirm');
   await page.locator('#modal').waitFor({state:'hidden'});assert.equal(last.action,'reject');assert.equal(last.reviewer,'');assert.equal(last.note,'');
   await click('approve');assert.equal(await page.locator('#confirmBase').isChecked(),false);
   await page.check('#confirmBase');await click('confirm');await page.locator('#modal').waitFor({state:'hidden'});
   assert.equal(last.reviewer,'');assert.equal(last.confirm_substrate,true);
   assert.equal(last.action,'approve');assert.equal(await page.locator('#polygon').isDisabled(),true);
   await click('next');await page.locator('#filename').filter({hasText:plastic.name}).waitFor({state:'attached'});
   assert.equal(await page.locator('#approve').isDisabled(),true);
   body.items.push(...[1,2,3,4].map((n)=>({...item,source:'inbox',id:String(n).repeat(64),status:'pending',
    name:'camera-20261219T08130'+n+'Z.png',group:n===1?'grp-A-01':'grp-A-010',imported_at:'2026-12-19T08:13:0'+n+'Z',
    capture:{batch_id:n===1?'早批':'本次测试',part_id:'打印件-7',role:'pre_develop',notes:'注意沟槽'}})));
   body.receiver={watch_active:true,ready:true,last_scan:'2026-12-19T08:13:06Z'};
   body.ingest={errors:[{name:'grp-A-010',reason:'已入库，回执待自动重试'},{name:'grp-X',reason:'文件未齐'}]};
   await page.goto('http://localhost:9988/?inbox=1');
   await page.locator('#deliveryTitle').filter({hasText:'最新 3 张'}).waitFor({timeout:5000});
   assert.equal(await page.locator('#queue button').count(),4);
   assert.equal(await page.locator('#deliveryStack img').count(),3);
   assert.match(await page.locator('#deliveryTitle').innerText(),/自动收件中/);
   assert.match(await page.locator('#deliveryErrors').innerText(),/文件未齐/);
   assert.match(await page.locator('#deliveryNote').innerText(),/回执待核对/);
   assert.ok(await page.locator('.library').evaluate(e=>e.scrollWidth<=e.clientWidth+1));
   await click('onlyDelivery');
   assert.equal(await page.locator('#queue button').count(),3);
   await page.fill('#search','沟槽');assert.equal(await page.locator('#queue button').count(),3);
   await page.selectOption('#source','group:grp-A-01');assert.equal(await page.locator('#queue button').count(),1);
   await click('onlyDelivery');assert.equal(await page.locator('#queue button').count(),4);
   await page.selectOption('#source','all');assert.equal(await page.locator('#queue button').count(),6);
   assert.deepEqual(errors,[]);await page.close();console.log(width+'px OK');
  }
 }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
