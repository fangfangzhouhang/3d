// No server or physical camera. Serve local files only, inject synthetic state events.
const fromApp = require('node:module').createRequire(require('node:path').resolve('webui/qa/test-kiosk-loop.mjs'));
const {chromium} = fromApp(process.env.MCV_PLAYWRIGHT_PATH || 'playwright');
const assert=require('node:assert/strict'),p=require('node:path');
(async()=>{
  const {DEFAULT_XY_STEPS_PER_MM:xy,Z_STEPS_PER_MM:z} =
    await import('../../../MicroCleaningVision/webui/xy-scale-constants.js');
  const browser=await chromium.launch({headless:true,executablePath:process.env.MCV_QA_BROWSER,args:['--disable-background-networking','--disable-gpu','--host-resolver-rules=MAP * ~NOTFOUND']});
  try {for(const [width,height] of [[800,480],[1920,1080]]) {
    const ctx=await browser.newContext({viewport:{width,height},hasTouch:true,locale:"zh-CN",serviceWorkers:'block'});
    const pg=await ctx.newPage();pg.setDefaultTimeout(5000);
    let errors=[];pg.on('pageerror',err=>errors.push(String(err)));
    const init={mode:'real',scan_focus:null,camera:true,phase:'live',session:'audit-only',step:1,busy:false,armed:true,arm_mode:'session',arm_scope:'workflow',
     revision:1,position:{x_steps:0,y_steps:0,z_steps:350,known:true,reference_epoch:'tmp'},frame:null,panorama:null,
     evidence:'camera',motor_power:true,motor_power_required:true,targets:[],logs:[],stopped:false,focus_requirements:{z_window_ready:true,armed_session:true,down_ready:true},z_limits:{up:false},z_limit_fitted:{up:true,down:false}};
    const root='http://127.0.0.1:17999';
    await ctx.addInitScript(()=>window.EventSource=class extends EventTarget{close(){}});
    await ctx.route('**/*',async r=>{
      const url=new URL(r.request().url()),f=url.pathname.slice(1)||'index.html';
      if (url.origin!==root||r.request().method()!=='GET') return r.abort();
      if(f==='api/state')return r.fulfill({json:init});
      if(f==='xy-scale-constants.js')return r.fulfill({body:`export const DEFAULT_XY_STEPS_PER_MM=${xy},Z_STEPS_PER_MM=${z}`,contentType:'text/javascript'});
      if(!/^(?:index\.html|[\w.-]+\.(?:js|css)|assets\/(?:icons\/)?[\w.-]+\.(svg|webp))$/.test(f))return r.abort();
      return r.fulfill({path:p.resolve('webui',f)});
    });
    await pg.goto(root+'/#work');await pg.locator('[data-action="scan.focus"]').waitFor();
    let revision=2;
    const put=async patch=>pg.evaluate(x=>document.querySelector('mcv-shell').events.dispatchEvent(new MessageEvent('state',{data:JSON.stringify(x)})),{...init,busy:true,revision:revision++,...patch});
    const samples=[],signal=[3,18,29,17,32,25,15],heights=[],chart=[];
    for (const score of signal){
      samples.push({score,z_um:300+samples.length*5,phase:'coarse'});
      const top=Math.max(...samples.map(e=>e.score));
      await put({scan_focus:{scope:'autofocus',phase:'coarse',stage:'coarse',status:'focusing',current_z_um:samples.at(-1).z_um,segment:samples.length,total_segments:8,best_z_um:samples.find(x=>x.score===top).z_um,samples}});
      const hit=await pg.evaluate(()=>{let el=document.querySelector('[data-focus-peak]'),f=el?.closest('figure'),b=f?.getBoundingClientRect();return [f?.querySelectorAll('circle').length,f?.innerText,b?.y,b?.bottom,el?.getAttribute('d')]});
      chart.push([hit[0],top,Math.round(hit[2]),Math.round(hit[3])]);
      assert.equal(hit[0],samples.length);assert.ok(hit[1].includes('峰值 '+top));assert.ok(hit[2]>=-1&&hit[3]<=height+1, JSON.stringify(hit));heights.push(hit[4]);
    }
    assert.equal(new Set(heights).size,4);
    const preview=await pg.evaluate(()=>['#bbb','#222'].map(color=>{const c=document.createElement('canvas');const g=c.getContext('2d');g.fillStyle=color;g.fillRect(0,0,300,150);return c.toDataURL('image/jpeg')}));
    const scanning={phase:'scanning',workflow:{run_id:'audit',stage:'ready',order:'focus_first',page:2},scan_focus:{status:'focused',Z_focus:320,z_steps:320,samples},
                   scan:{status:'scanning',done:3,successful:3,total:35,rows:7,columns:5,missing:0}};
    for(const src of preview){
      await put({...scanning,scan_preview:{source:'camera',src}});
      const image=pg.locator('[data-camera-frame]');await image.waitFor();
      assert.equal(await image.getAttribute('src'),src);
      const b=await image.boundingBox();assert.ok(b.width>100&&b.height>100);
    }
    await put({...scanning,scan_preview:null});assert.equal(await pg.locator('[data-camera-frame]').count(),0);
    await put({...scanning,scan_preview:{src:preview[1],source:'mock'}});assert.equal(await pg.locator('[data-camera-frame]').count(),0);
    assert.deepEqual(errors,[]);console.log(JSON.stringify({width,height,chart,peak_positions:new Set(heights).size,scan_frames:2,missing_mock_not_labeled:true}));await ctx.close();
  }}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
