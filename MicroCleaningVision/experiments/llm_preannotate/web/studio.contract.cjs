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
   const body={items:[item,plastic],jobs:[],csrf:'test-session',capabilities:{sam:true,llm:false,local_regions:true},local:true};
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
   await click('theme');
   assert.equal(await page.locator('html').getAttribute('data-theme'),'dark');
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
   assert.equal(await model.inputValue(),'local');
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
   await click('approve');await page.fill('#reviewer','UI contract test');
   await page.check('#humanConfirm');await click('confirm');
   assert.equal(last.action,'approve');assert.equal(await page.locator('#polygon').isDisabled(),true);
   await click('next');await page.locator('#filename').filter({hasText:plastic.name}).waitFor({state:'attached'});
   assert.equal(await page.locator('#approve').isDisabled(),true);
   assert.deepEqual(errors,[]);await page.close();console.log(width+'px OK');
  }
 }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
