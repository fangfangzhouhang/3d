// Optional screenshots for a separate, offline layout audit. No application writes.
import {execFileSync} from 'node:child_process';
import {mkdir,writeFile} from 'node:fs/promises';
import {join,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
const out=process.env.MCV_LAYOUT_DIR;
const assets=new Map();
const base='4d4bae31555ceaa540dc0451566ad62359694a12';
export const layoutEnabled=!!out;
export async function layoutAssets(page){
  if(!out || process.env.MCV_LAYOUT_BASELINE!=='1')return;
  // Read only static UI assets from the exact baseline. The current simulator
  // and test scenarios serve both views. Generated scale constants stay dynamic.
  await page.route('**/*',async route=>{
    const url=new URL(route.request().url());
    if(url.hostname!=='127.0.0.1'||route.request().method()!=='GET')return route.fallback();
    const asset=url.pathname==='/'?'index.html':url.pathname.slice(1);
    if(!/^(index\.html|[\w-]+\.(?:js|css))$/.test(asset)||asset==='xy-scale-constants.js')return route.fallback();
    const type=asset.endsWith('.js')?'text/javascript':asset.endsWith('.css')?'text/css':'text/html';
    if(!assets.has(asset))assets.set(asset,execFileSync('git',['show',base+':MicroCleaningVision/webui/'+asset],{cwd:dirname(fileURLToPath(import.meta.url)),windowsHide:true}));
    const body=assets.get(asset);
    return route.fulfill({body,contentType:type+'; charset=utf-8'});
  });
}
export async function layoutShot(page,name,both=true){
  if(!out)return;
  const previous=page.viewportSize();
  await mkdir(out,{recursive:true});
  for(const {width,height} of both?[{width:800,height:480},{width:1920,height:1080}]:[previous]){
    if(!both&&![800,1920].includes(width))continue;
    if(both)await page.setViewportSize({width,height});
    const stem=join(out,name+'-'+width+'x'+height);
    await page.evaluate(async()=>{
      await document.fonts.ready;
      await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    });
    // Animated ledger values in the adjustment preview must have settled.
    if(name.startsWith('04'))await page.waitForFunction(()=>!document.querySelector('.d6-rolling'));
    await page.screenshot({path:stem+'.png',animations:'disabled'});
    const geometry=await page.evaluate(()=>{
      const round=n=>Math.round(n*10)/10;
      const label=n=>n.className?.baseVal||n.className||n.id||n.tagName;
      const top=document.querySelector('dialog[open],#modal [role=dialog],#modal .dialog')||document.body;
      const visible=n=>n.checkVisibility({visibilityProperty:true,contentVisibilityAuto:true})&&n.getClientRects().length&&
        n.getBoundingClientRect().width>0&&!n.closest('details:not([open])>*:not(summary)');
      const rect=n=>{const {x,y,width,height}=n.getBoundingClientRect();return [x,y,width,height].map(round)};
      const all=s=>[...top.querySelectorAll(s)].filter(visible);
      const controls=all('button,input,summary,a[href]').map(n=>{
        const [x,y,w,h]=rect(n);
        const hit=document.elementFromPoint(x+w/2,y+h/2);
        return {label:(n.innerText||n.getAttribute('aria-label')||n.type||n.dataset.action||'').trim().slice(0,35),
          rect:[x,y,w,h],disabled:!!n.disabled,hit:!!hit&&n.contains(hit),
          clipped:x<-.5||y<-.5||x+w>innerWidth+.5||y+h>innerHeight+.5||n.scrollHeight>n.clientHeight+2||n.scrollWidth>n.clientWidth+2};
      });
      const scroll=all('*').filter(n=>!(n instanceof SVGElement)&&
        ((/auto|scroll/.test(getComputedStyle(n).overflowY)&&n.scrollHeight>n.clientHeight+2)||
        (/auto|scroll/.test(getComputedStyle(n).overflowX)&&n.scrollWidth>n.clientWidth+2)))
        .map(n=>({name:label(n),excess:[n.scrollWidth-n.clientWidth,n.scrollHeight-n.clientHeight]}));
      const images=all('img,canvas[data-editor-canvas]').map(n=>{
        const [x,y,w,h]=rect(n),src=[n.naturalWidth||n.width,n.naturalHeight||n.height];
        const fit=getComputedStyle(n).objectFit;
        const scale=Math.min(w/src[0],h/src[1]);
        const painted=fit==='contain'?src.map(v=>round(scale*v)):[w,h];
        return {name:label(n),src,fit,rect:[x,y,w,h],painted,
          ratioError:Math.abs(painted[0]/painted[1]-src[0]/src[1])};
      });
      const panels=all('.work .stage,.work .rail,.work .deck,.panorama-rail,.six-plane,.six-history,.six-compare,.adjust-frame,.adjust-console,.manual-preview,.manual-axes,.cal-stage,.cal-controls,.focus-plot,.scan-grid,.annotation-editor').map(n=>({name:label(n),rect:rect(n)}));
      const chart=top.querySelector('.focus-plot svg');
      const canvas=top.querySelector('mcv-annotation')||document.querySelector('mcv-annotation');
      const editor=canvas?.editor?.view;
      const sourceFit=editor?{zoom:editor.scale,offset:[editor.x,editor.y],source:canvas.dimensions()}:null;
      return {viewport:[innerWidth,innerHeight],images,panels,scroll,controls,chart:chart&&visible(chart)?rect(chart):null,sourceFit};
    });
    await writeFile(stem+'.json',JSON.stringify(geometry,null,2)+'\n');
  }
  if(both)await page.setViewportSize(previous);
}
