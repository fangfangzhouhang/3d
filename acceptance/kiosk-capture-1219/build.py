"""从指定 Git 快照只读构建演练版，禁止将输出写进产品目录。"""
import base64, hashlib, json, re, subprocess, sys
from pathlib import Path
OUT = Path(__file__).resolve().parent
ROOT = Path(sys.argv[1]).resolve() if len(sys.argv)>1 else OUT.parents[1]
PIN = "5952fa76a82c6f4b57af5668f66851782b508e64"
if OUT.is_relative_to(ROOT/"MicroCleaningVision"): raise SystemExit("禁止写入产品目录")
sources={}
def fetch(path):
    name="MicroCleaningVision/"+path
    b=subprocess.check_output(["git","-C",str(ROOT),"show",PIN+":"+name])
    sources[name]=hashlib.sha256(b).hexdigest()
    return b
def read(path): return fetch("webui/"+path).decode("utf8").replace("\r\n","\n")
def part(s,start,stop): return s[s.index(start):s.index(stop,s.index(start)+len(start))]
def simple(s): return re.sub(r"(?m)^export ","",s)
def local(f): return (OUT/f).read_text(encoding="utf8")
six, pages, components=map(read,["six-step.js","pages.js","components.js"])
home=part(pages,"<section class=\"home\">","</section>")+"</section>"
home=home.replace("'+button('开始','flow.nav',{id:'work',step:1},'primary home-start')+'",'<div class="cover-buttons"><button class="btn primary home-start" data-action="start">开始</button><button class="btn home-start" data-action="features">重点体验</button></div><button class="p-history" data-action="history">历史记录　›</button>')
home=home.replace('title="长按 4 秒进入维护" aria-label="微觅智造，长按 4 秒进入维护"','data-action="hardware" title="查看设备接入说明" aria-label="微觅智造，查看接口说明"')
home=home.replace('<div class="caption">','<div class="cover-note">离线演练　·　注射泵采购中　·　不连接设备</div><div class="caption">')
assert 'data-action="start"' in home
home=home.replace('/assets/home.webp','data:image/webp;base64,'+base64.b64encode(fetch("webui/assets/home.webp")).decode())
styles="\n".join(read(f) for f in ["tokens.css","styles.css","annotation.css"])+local("prototype.css")+"\n"+local("preparation.css")
js=simple(part(components,"export const escape", "export function icon")+part(components,"class View extends", "const register="))
js+="\nconst e=escape, btn=button;\n"+simple(read("shape-geometry.js"))+"\n"+simple(read("motion.js"))+"\n"
js+=simple(part(six,"const legacyLabels","const picture=")+part(six,"const stageNames=", "function curve("))
js+=simple(part(pages,"function scanRoute(","function scanFocus")) if "function scanFocus" in pages[pages.index("function scanRoute("):] else part(pages,"function scanRoute(","\n}\n")+"\n}\n"
js+=simple(part(read("target-shapes.js"),"export function geometryNode","function visibleTargets"))
ann=read("annotation.js")
ann=simple(ann[ann.index("const tools="):]).replace("只圈未固化区域，避开已固化结构。","在原图描画，完成后可调整。").replace("完成 → 全图审核","保存轮廓").replace("← 全图审核","← 返回标点").replace("补标形状编辑器","轮廓编辑器")
js+="\n"+ann+"\n"
scale=fetch("demo/xy_scale.py").decode("utf-8")
cal={k:float(re.search("^"+k+r"\s*=\s*([\d.]+)",scale,re.M).group(1)) for k in ["STEPS_PER_MM","Z_STEPS_PER_MM"]}
params=fetch("demo/xy_scan.py").decode("utf-8")
for k in ["FIELD_WIDTH_MM","FIELD_HEIGHT_MM"]:
    cal[k]=float(re.search("^"+k+r"\s*=\s*([\d.]+)",params,re.M).group(1))
limits=fetch("microcleaning/control_system/planning/stage2_position.py").decode()
for k in ["Z_MIN_STEPS","Z_MAX_STEPS"]:
    cal[k]=int(re.search("^"+k+r"\s*=\s*([\d]+)",limits,re.M).group(1))
manual=read("manual-control.js")
panel=read("dataset-capture-panel.js")
js+="\nconst preset="+json.dumps(cal)+";\n"
js+="const mcvManual=(()=>{\n"+part(manual,"const presets =","export class ManualControlPage")+"return {presets,directions,distance,zGuard};})();\n"
js+="const mcvForms=(()=>{\n"+part(panel,"const required =", "class DatasetCapturePanel")+"return {required,identifiers,optional,categories,roles,field};})();\n"
js+=simple(part(read("light-controls.js"),"export function makeLightQueue","export function captureStatus"))+"\n"
js+="\n".join(local(x) for x in ["optics.js","workbench-port.js","preparation.js","selection.js","workflow.js"])
assert not any(i in js for i in ["fetch(","XMLHttpRequest","WebSocket(",".serial.","EventSource(","getUserMedia(","/api/","</script>"])
html="""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="color-scheme" content="dark"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data: blob:; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'none'; form-action 'none'; base-uri 'none'"><title>微觅智造 · 手动粗调与六步采集</title><style>"""+styles+"""</style></head><body><template id="cover">"""+home+"""</template><div id="app"></div><div id="popup"></div><div role="status" aria-live="polite" id="message" hidden></div><noscript>请在浏览器中启用 JavaScript。</noscript><script>(()=>{'use strict';\n"""+js+"\n})();</script></body></html>"
(OUT/"微觅智造-六步触屏.html").write_text(html,encoding="utf-8")
(OUT/"baseline.json").write_text(json.dumps({"commit":PIN,"source_sha256":sources,"nominal_parameters":cal,"standalone":True,"review_commit":"055bd599a0c6953447c6c9efd2717fd24ca53b8e","controller":None,"pump_installed":False},ensure_ascii=False,indent=2),encoding="utf-8")
print("Built standalone HTML from",PIN[:7],"with",len(sources),"pinned sources.")
