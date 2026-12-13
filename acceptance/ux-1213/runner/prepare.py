"""Create a neutral runtime-only copy. No development history or task instructions."""
import argparse, hashlib, json, re, shutil, subprocess, tempfile
from pathlib import Path
import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument("--repo", type=Path, default=HERE.parent / "mcv-kiosk-1213")
args = parser.parse_args()
repo = args.repo.resolve()
project = repo / "MicroCleaningVision"
target = Path(tempfile.mkdtemp(prefix="view-",dir=HERE))
public = target / "input"
app = public / "app"
app.mkdir(parents=True)
def git(*args):
    return subprocess.check_output(["git","--no-optional-locks","-C",str(project),*args]).decode("utf8")
def files():
    paths = git("ls-files","--cached","--others","--exclude-standard","-z")
    for name in paths.split("\0"):
        if not name: continue
        path = Path(name)
        if any(part.startswith(".") or part.lower() in ("qa","test","tests","docs","output","archive","evidence","data","logs","__pycache__") for part in path.parts):
            continue
        if name in ("tools/kiosk/config.py","scripts/xy_auto_calibration.py","firmware/system_config/calibration/mm_per_px.json","demo/autofocus_defaults.json","demo/autofocus_adaptive.json"):
            yield path
        elif path.parts[0] in ("microcleaning","demo") and path.suffix==".py":
            yield path
        elif path.parts[0]=="webui" and (path.suffix in (".html",".js",".css",".svg",".webp",".woff2",".png",".py") or path.name=="LICENSE"):
            if path.name in ("knob-test.html","knob-test.js") or path.name.startswith(("test-","verify-")): continue
            yield path

def digest(data): return hashlib.sha256(data).hexdigest()

def sample(folder):
    folder.mkdir()
    batch = dict(source="synthetic",ruler_id="SIM",method="ruler",pitch_um=100)
    y,x = np.ogrid[:160,:3088]
    for axis,sign in (("x",1),("y",-1)):
        batch[axis] = []
        for run in range(2):
            rng = np.random.default_rng(131217 + run*61 + sign)
            frames=[]
            for pulses in (-6,0,6):
                coord = x-1543.5-run*.44-sign*pulses*(1000/320/.2854)
                pitch = 100/.2854
                distance = np.abs(coord - np.rint(coord/pitch)*pitch)
                marks = np.clip(4.5-distance,0,1) * (np.abs(y-80)<40)
                image = (157-98*marks+rng.integers(-2,3,size=(160,3088))).astype(np.uint8)
                if axis=="y": image=image.T.copy()
                name=f"{axis}-{run}-{pulses}.png"
                (folder/name).write_bytes(cv2.imencode(".png",image)[1].tobytes())
                frames.append([pulses,name])
            batch[axis].append(frames)
    (folder/"batch.json").write_text(json.dumps(batch),encoding="utf8")
    (folder/"hardware.txt").write_text("SIM",encoding="utf8")
source_names=sorted(set(files()))
manifest={}
for rel in source_names:
    src, dst = project / rel, app / rel
    if not src.is_file(): continue
    if src.is_symlink() or not src.resolve().is_relative_to(project) or not dst.resolve().is_relative_to(app):
        raise RuntimeError(str(rel))
    data = src.read_bytes()
    dst.parent.mkdir(parents=True,exist_ok=True)
    dst.write_bytes(data)
    manifest[rel.as_posix()] = digest(data)
if sorted(set(files())) != source_names:
    raise RuntimeError("Source list changed")
for name,sha in manifest.items():
    if digest((project/name).read_bytes()) != sha or digest((app/name).read_bytes()) != sha:
        raise RuntimeError("Candidate drifted: "+name)
web = app/"webui"
for path in web.rglob("*"):
    if path.suffix not in (".js",".css",".html"): continue
    text = path.read_text(encoding="utf8")
    if path.suffix==".html": refs=re.findall(r'(?:src|href)="(/[^"]+)"',text)
    elif path.suffix==".js": refs=re.findall(r"""(?:from\s*|import\s*)['"](\.{1,2}/[^'"]+\.js)['"]""",text)
    else: refs=re.findall(r"""url\(['"]?((?:/|\./)[^)'"]+)""",text)
    for ref in refs:
        item=(web/ref[1:] if ref.startswith("/") else path.parent/ref).resolve()
        if not item.is_file() or not item.is_relative_to(web):
            raise RuntimeError(f"Missing static dependency in {path.name}: {ref}")
shutil.copyfile(HERE/"offline.py",public/"offline.py")
sample(public/"sample")
meta={"base_commit":git("rev-parse","HEAD").strip(),"files":manifest,
      "sample_files":{p.name:digest(p.read_bytes()) for p in sorted((public/"sample").iterdir())},
      "runtime_sha256":digest((public/"offline.py").read_bytes())}
fingerprint = digest(json.dumps(manifest,sort_keys=True).encode())
meta["app_content_sha256"]=fingerprint
(target/"version.json").write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding="utf8")
print(public, len(manifest), fingerprint)
