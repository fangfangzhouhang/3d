/* Read only the disposable HTTP server provisioned by verify_capture.py. */
const assert = require('node:assert/strict');
const {chromium} = require('playwright');
(async()=>{
 const port=Number(process.argv[2]);
 assert.ok(Number.isInteger(port)&&port>0&&port<65536);
 const browser=await chromium.launch({headless:true,channel:process.env.MCV_TEST_BROWSER||'chrome'});
 try{
  const page=await browser.newPage({viewport:{width:1280,height:800}});
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://127.0.0.1:'+port+'/?inbox=1');
  await page.getByText('触屏收件 · 最新 3 张').waitFor({timeout:6000});
  await page.locator('#onlyDelivery').click();
  assert.equal(await page.locator('#queue button').count(),3);
  await page.waitForFunction(()=>[...document.querySelectorAll('#queue img,#deliveryStack img')].every(x=>x.complete&&x.naturalWidth));
  await page.screenshot({path:process.argv[3],animations:'disabled'});
  await page.locator('#queue button').nth(1).click();
  await page.getByText('查看采集备注').click({timeout:6000});
  assert.match(await page.locator('#fileInfo').innerText(),/A17/);
  assert.match(await page.locator('#processInfo').innerText(),/演练样本 03/);
  assert.equal(await page.locator('#badge').innerText(),'未处理');
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
