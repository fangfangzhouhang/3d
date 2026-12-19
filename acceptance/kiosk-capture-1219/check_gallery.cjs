const {pathToFileURL}=require('node:url'),p=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict');
let pw;try{pw=require('playwright')}catch{pw=require('C:/Users/ASUS/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright')}
(async()=>{const browser=await pw.chromium.launch({channel:'chrome',headless:true});try{
const page=await browser.newPage({offline:true,hasTouch:true,viewport:{width:1280,height:800},locale:'zh-CN'}),err=[];
page.on('pageerror',e=>err.push(e.message));await page.goto(pathToFileURL(p.join(__dirname,'原版与新版对照.html')).href);
for(let i=0;i<7;i++){await page.locator('nav button').nth(i).tap();assert(await page.evaluate(async()=>{const imgs=[...document.querySelectorAll('main img')];await Promise.all(imgs.map(im=>im.decode()));return imgs.every(im=>im.naturalWidth===800&&im.naturalHeight===480)}));if(i===1)await page.screenshot({path:'预览/原版与新版对照-1280.png'})}
await page.locator('main img').nth(1).tap();await page.locator('dialog button').tap();await page.locator('header a').tap();await page.locator('[data-action=features]').waitFor({timeout:5000});assert.deepEqual(err,[]);console.log('7 pairs / 14 images / zoom / local link passed.');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exitCode=1})
