"""Build a self-contained, side-by-side design review. Reads only committed images."""
import base64, json, subprocess, sys
from pathlib import Path
here=Path(__file__).resolve().parent
repo=Path(sys.argv[1]) if len(sys.argv)>1 else here.parents[1]
pin=json.loads((here/'baseline.json').read_text('utf8'))['commit']
pairs=[
 ('封面','00a-entry','00-封面','先试重点，或从头开始','把完整演练和不留档的体验分开。封面保留原设备示意图和品牌。'),
 ('自动对焦','01b-ready','01a-手动粗调','先对准样品，再让机器找焦点','起点页可点动 XYZ，滑动照明，双击放大画面。数据采集和单张照片分开操作。'),
 ('扫描全图','02a-plan','02-扫描','一次只选一个范围','确认后看蛇形进度。点原始分块核对来源，对齐预览不用于标点。'),
 ('人工标点','03c-marks','03-标点','先保护结构，再标待处理区','虚线盾牌代表 P1，实线准星代表 T1。进入范围预演可以调整半径与误差。'),
 ('人工微调','04b-adjust','04-微调','把手指从画面上移开','在左侧点动，右侧观察十字。中央切换步长，核对后逐团确认。'),
 ('模拟复检','05b-review','05-复检','先看断口，再看记录','保护区 P1 内有缺口，当前复检对象是 T1。原版已有回位记录，新版展示缺少下限位时的样例预览。'),
 ('保存报告','06a-report','06-报告','把可追溯性留给下一位操作者','查看记录和导出分别处理。无泵双帧、模拟回位和工艺结论各自独立。')]
def enc(b): return 'data:image/png;base64,'+base64.b64encode(b).decode('ascii')
rows=[]
for name,a,b,t,d in pairs:
    prev = subprocess.check_output(['git','-C',str(repo),'show',pin+':acceptance/focus-layout-1215/ui/after/'+a+'-800x480.png'])
    rows.append(dict(n=name,a=enc(prev),b=enc((here/'预览'/(b+'-800.png')).read_bytes()),t=t,d=d))
data=json.dumps(rows,ensure_ascii=False)
html="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>微觅智造 · 原版与原型对照</title><style>
*{box-sizing:border-box}body{margin:0 auto;max-width:1830px;padding:2.6vw;color:#f2f3f5;background:#060607;font:16px/1.7 'Noto Serif SC',Georgia,SimSun,serif}header,nav,figcaption,footer{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}header{padding-bottom:1.5em;border-bottom:1px solid #2c2e36}header strong{letter-spacing:.08em}h1{font-weight:550;font-size:clamp(1.55rem,2.3vw,2.4rem);margin:.9em 0 .25em}p{margin:0;color:#b5b8c0;max-width:58em}button,a{padding:.5em .95em;min-height:44px;font:inherit;border-radius:12px;border:1px solid #30313a;cursor:pointer;color:#dadbe1;background:#121317;text-decoration:none}button:hover{border-color:#aaa}button[aria-current],a{background:#f4f4f5;color:#060607}nav{margin:1.65em 0;justify-content:flex-start;gap:.6em}main{display:grid;grid-template-columns:1fr 1fr;gap:1.5vw}figure{margin:0;min-width:0}figcaption{color:#b8bbc2;margin-bottom:.7em}figcaption b{color:#fff}img{display:block;border-radius:12px;border:1px solid #30303b;width:100%;height:auto;cursor:zoom-in}footer{margin:1.5em 0;color:#9aa0ab;font-size:.9em}dialog{padding:0;border:none;max-width:98vw;background:#060607}dialog::backdrop{background:#000e}dialog img{width:min(1250px,94vw,146vh);cursor:zoom-out}dialog button{position:absolute;right:8px;bottom:8px;background:#121317c9}button:focus-visible,a:focus-visible{outline:2px solid white;outline-offset:3px}@media(max-width:940px){body{padding:18px;font-size:15px}main{grid-template-columns:1fr;gap:22px}nav{margin:1.3em 0}button{padding-inline:.8em}figure:last-child{grid-row:1}} </style>
<header><strong>MCV　/　六步界面对照</strong><a href="微觅智造-六步触屏.html">进入互动原型　→</a></header>
<nav aria-label="选择步骤"></nav><main><figure><figcaption><b>原版 · 5952fa7</b>仓内验收截图</figcaption><img width="800" height="480" alt="原版" tabindex="0" role="button"></figure><figure><figcaption><b>本轮 · 黑白灰</b>离线触屏演练</figcaption><img width="800" height="480" alt="本轮原型" tabindex="0" role="button"></figure></main>
<h1></h1><p></p><footer>800 × 480　·　点图放大　·　← → 切换步骤<span>用于对照信息布局。样片与流程状态不同，无法据此评价技术性能。</span></footer>
<dialog><img alt="放大预览"><button>关闭</button></dialog>
<script>const pages=__DATA__,q=s=>document.querySelector(s),pics=[...document.querySelectorAll('main img')];let i=1;
function show(j){i=(j+pages.length)%pages.length;const v=pages[i];q('h1').textContent=v.t;q('p').textContent=v.d;pics[0].src=v.a;pics[1].src=v.b;[...q('nav').children].forEach((b,x)=>b.toggleAttribute('aria-current',x===i))}
pages.forEach((v,x)=>{let b=document.createElement('button');b.textContent=(x?'0'+x+'　':'')+v.n;b.onclick=()=>show(x);q('nav').append(b)});
pics.forEach(pic=>{pic.onclick=()=>{q('dialog img').src=pic.src;q('dialog').showModal()};pic.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();pic.click()}}});q('dialog').onclick=()=>q('dialog').close();document.onkeydown=e=>{if(q('dialog').open)return;if(e.key==='ArrowLeft')show(i-1);if(e.key==='ArrowRight')show(i+1)};show(i)
</script></html>""".replace('__DATA__',data)
(here/'原版与新版对照.html').write_text(html,encoding='utf8')
print('Compared',len(rows),'screens with',pin[:7])
