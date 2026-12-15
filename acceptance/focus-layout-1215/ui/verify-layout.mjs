// Geometry audit of Chromium snapshots, without opening a bridge or a browser.
import {readFile,writeFile} from 'node:fs/promises';
import {resolve,join,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
const root=resolve(process.argv[2]||dirname(fileURLToPath(import.meta.url)));
const variant=process.argv[3]||'after';
if(!['before','after'].includes(variant))throw Error('Expected before or after');
const shared='00a-entry 01a-origin 01b-ready 01c-confirm 01d-progress 01e-finished 01f-low 01g-restart 01h-stop 02a-plan 02b-scan 02c-compare 02d-failed 03a-start 03b-editor 03c-marks 04a-locate 04b-adjust 04c-checked 04d-real-adjust 04e-real-confirm 05a-ready 05b-review 06a-report 07a-manual 07b-fullscreen 07c-manual-live 08-menu 08a-prepare 08b-focus-ready 08c-plan-X 08d-plan-Y 08e-verify 08f-apply 08g-applied 08h-exit'.split(' ');
const added='09a-reverse 09b-recover 09c-verify 09d-low-confidence 09e-flat'.split(' ');
const results=[];
for(const code of variant==='before'?shared:[...shared,...added])for(const size of ['800x480','1920x1080']){
  const name=code+'-'+size,base=join(root,variant,name),data=JSON.parse(await readFile(base+'.json','utf8'));
  const file=await readFile(base+'.png');
  if(data.viewport.join('x')!==size||[file.readUInt32BE(16),file.readUInt32BE(20)].join('x')!==size)throw Error('Size mismatch '+name);
  const active=data.controls.filter(c=>!c.disabled);
  const failures=[];
  const minimum=active.length?Math.min(...active.map(c=>Math.min(c.rect[2],c.rect[3]))):null;
  for(const c of active){
    if(!c.hit||c.clipped)failures.push('不可直接操作或文案截断 '+c.label);
    if(Math.min(...c.rect.slice(2))<43.95)failures.push('触控边长不足 44 px '+c.label);
  }
  for(const s of data.scroll)failures.push('默认滚动溢出 '+s.name+' '+s.excess.join('×'));
  for(const img of data.images){
    if(img.name==='CANVAS'){
      // A canvas backing store is rounded to device pixels. The editor
      // transforms the source with one uniform scale in CSS pixels.
      const fit=data.sourceFit;
      if(!fit||fit.zoom<=0||fit.offset.some(v=>v<-.5)||
         fit.offset[0]+fit.source.width*fit.zoom>img.rect[2]+.5||
         fit.offset[1]+fit.source.height*fit.zoom>img.rect[3]+.5)failures.push('编辑器原图越界');
    }else if(!img.src.every(v=>v>0)||!Number.isFinite(img.ratioError)||img.ratioError>.002)failures.push('图像比例异常 '+img.name);
  }
  if(code==='07b-fullscreen'){
    const img=data.images[0];
    const all=data.controls.map(c=>c.label);
    if(all.length!==3||!all.includes('退出')||!all.includes('拍照')||!all.includes('range'))failures.push('全屏入口异常');
    const [x,y,w,h]=img.rect,[pw,ph]=img.painted;
    for(const c of data.controls){
      const [cx,cy,cw,ch]=c.rect;
      const ix=x+(w-pw)/2,iy=y+(h-ph)/2;
      if(ix<cx+cw&&cx<ix+pw&&iy<cy+ch&&cy<iy+ph)failures.push('全屏工具覆盖图面 '+c.label);
    }
  }
  results.push({name,sha256:createHash('sha256').update(file).digest('hex'),active:active.length,min_active_px:minimum,
    chart_px:data.chart?.slice(2)||null,images_px:data.images.map(i=>i.painted),scroll:data.scroll,failures});
}
const report={variant,screens:results.length,affected:results.filter(v=>v.failures.length).length,
  controls:results.reduce((n,r)=>n+r.active,0),min_active_px:Math.min(...results.map(r=>r.min_active_px??Infinity)),results};
await writeFile(join(root,'geometry-'+variant+'.json'),JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify({...report,results:results.filter(v=>v.failures.length).map(v=>[v.name,v.failures])},null,2));
if(variant==='after'&&report.affected)process.exitCode=1;
