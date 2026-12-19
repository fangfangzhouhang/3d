// A deterministic, synthetic relief target. No camera, no network, no sample supplied by an operator.
const opt=(()=>{
  const N=1200,cache={},cuts=new Map();
  function canvas(w=N,h=N){const c=document.createElement("canvas");c.width=w;c.height=h;return c}
  const frame=(kind='a')=>{
    if(cache[kind])return cache[kind];
    const reference=kind==='gold', c=canvas(),m=c.getContext("2d",{willReadFrequently:true});
    function wire(d,w=12,col='white'){
      m.strokeStyle=col;m.lineWidth=w;m.lineCap='round';m.lineJoin='round';m.stroke(new Path2D(d));
    }
    function ring(x,y,r,w=10){m.lineWidth=w;m.strokeStyle='white';m.beginPath();m.arc(x,y,r,0,Math.PI*2);m.stroke()}
    function box(x,y,w,h,r,stroke=12){m.beginPath();m.roundRect(x,y,w,h,r);m.lineWidth=stroke;m.strokeStyle="white";m.stroke()}
    for(let x of [82,1118])for(let y of [82,1118]){
      wire(`M${x-28} ${y}h56 M${x} ${y-28}v56`,5);ring(x,y,17,4);
    }
    for(let x of [42,1158])for(let i=0;i<23;i++)wire(`M${x} ${174+39*i}h${(x<100?1:-1)*(i%5?11:23)}`,3);
    for(let y of [46,1154])for(let i=0;i<23;i++)wire(`M${174+39*i} ${y}v${(y<100?1:-1)*(i%5?11:23)}`,3);
    for(let i=0;i<3;i++){
      const x=240+i*350;
      for(const y of [197,1003]){
        ring(x,y,84,15);ring(x,y,62,6);ring(x,y,26,10);
        for(let a=0;a<8;a++){const dx=Math.cos(a*Math.PI/4),dy=Math.sin(a*Math.PI/4);wire(`M${x+dx*29} ${y+dy*29}l${dx*27} ${dy*27}`,4)}
      }
      wire(`M${x} 281v48q0 24 24 24h48q24 0 24 24v24 M${x} 919v-55q0-18 18-18h28`,13);
    }
    for(let y of [395,785])wire(`M102 ${y}H438l38 ${y===395?28:-28}h208l38 ${y===395?-28:28}H1098`,9);
    for(let j=0;j<2;j++){
      const x=160+759*j;
      for(let i=0;i<5;i++)wire(`M${x+i*26} 461v${i%2?202:241}`,9);
      wire(`M${x-17} 726H${x+122}q18 0 18-18V452q0-20-20-20H${x-17}q-18 0-18 20V708q0 18 18 18`,9);
    }
    box(402,468,276,196,31,19);
    if(!reference)m.clearRect(530,449,19,36);
    for(let i=0;i<4;i++)wire(`M456 ${516+i*33}H624`,5);
    wire("M308 555H369 M308 576H369 M301 623h66 M706 612h121q18 0 18-18v-91q0-20 20-20h23 M346 696h118l28 24h135l28-24h145",10);
    ring(770,566,17,6);ring(720,566,9,6);
    for(let x=145;x<1070;x+=37)for(const y of [307,889])if(Math.abs((x-240+350)%350-175)<125)ring(x,y,6,3);
    const mask=m.getImageData(0,0,N,N).data, dest=m.createImageData(N,N),data=dest.data;
    let seed=74341;function rand(){seed=(Math.imul(1664525,seed)+1013904223)>>>0;return seed/4294967296}
    const at=j=>mask[4*j+3]||0;
    for(let y=0;y<N;y++)for(let x=0;x<N;x++){
      const i=x+y*N,dx=x-568,dy=y-514,grad=22-(dx*dx+dy*dy)*.000046;
      const h=at(i),side=(at(i+N+1)-at(i-N-1))*.27+(at(i+N*3+2)-at(i-N*3-2))*.13;
      let v=91+grad+h*.277+side+(rand()+rand()-1)*24+Math.sin(x*.034+y*.025)*1.8+Math.sin(y*.86)*1.7+Math.cos(x*.19)*1.4;
      if(kind==='b')v+=2+Math.sin(x*.013)*1.6;
      data[i*4]=data[i*4+1]=data[i*4+2]=v;data[i*4+3]=255;
    }
    m.putImageData(dest,0,0);
    for(let i=0;i<420;i++){
      const x=rand()*N,y=rand()*N;m.fillStyle=rand()<.48?'#ffffff35':'#00000028';
      m.beginPath();m.arc(x,y,rand()*2.1+.2,0,Math.PI*2);m.fill()
    }
    if(!reference)for(const [x,y,r] of [[745,490,31],[862,675,18],[361,460,14],[337,751,14],[272,835,25],[851,245,12],[670,855,8],[769,511,12],[716,474,7],[101,623,9]]){
      m.save();m.translate(x,y);m.rotate(.4);m.scale(1.15,.91);m.shadowColor='#000a';m.shadowBlur=6;
      let g=m.createRadialGradient(-r*.25,-r*.3,2,0,0,r*1.04);
      g.addColorStop(0,'#373737');g.addColorStop(.7,'#282828');g.addColorStop(.9,'#161616');g.addColorStop(1,'#575757');
      m.fillStyle=g;m.beginPath();for(let i=0;i<52;i++){
        const u=2*Math.PI*i/52,d=r*(.96+.07*Math.sin(u*5+1)+.04*Math.cos(u*7)+rand()*.05);
        m.lineTo(d*Math.cos(u),d*Math.sin(u));
      }m.closePath();m.fill();m.shadowBlur=0;m.strokeStyle='#d5d5d5a6';m.lineWidth=1.5;m.stroke();m.restore()
    }
    cache[kind]=c;return c;
  };
  function crop(kind,center=[600,600],width=1200,height=1200,pixels=800){
    const key=[kind,...center,width,height,pixels].join('/');
    if(cuts.has(key))return cuts.get(key);
    const scale=pixels/width,c=canvas(pixels,Math.round(height*scale)),ctx=c.getContext('2d');
    ctx.fillStyle='#101114';ctx.fillRect(0,0,c.width,c.height);ctx.imageSmoothingQuality='high';
    ctx.drawImage(frame(kind),(width/2-center[0])*scale,(height/2-center[1])*scale,N*scale,N*scale);
    const data=c.toDataURL("image/jpeg",.93);if(cuts.size>32)cuts.delete(cuts.keys().next().value);cuts.set(key,data);return data;
  }
  function center(g){
    if(g.shape==='circle')return [g.cx,g.cy];
    const pts=g.points;let c=0,x=0,y=0;
    pts.forEach((a,i)=>{const b=pts[(i+1)%pts.length],s=a[0]*b[1]-a[1]*b[0];c+=s;x+=(a[0]+b[0])*s;y+=(a[1]+b[1])*s});
    return [x/(3*c),y/(3*c)]
  }
  function perimeter(g){
    if(g.shape==='circle')return null;
    if(g.shape!=='ellipse')return g.points;
    const b=geometryBounds(g);return Array.from({length:144},(_,j)=>[b.x+b.width*(1+Math.cos(Math.PI*j/72))/2,b.y+b.height*(1+Math.sin(Math.PI*j/72))/2]);
  }
  function clearance(p,g){
    if(containsPoint(g,p))return 0;
    if(g.shape==='circle')return Math.max(0,distance(p,[g.cx,g.cy])-g.r);
    const a=perimeter(g);
    return Math.min(...a.map((v,i)=>segmentDistance(p,v,a[(i+1)%a.length])));
  }
  return {N,frame,crop,center,clearance};
})();
