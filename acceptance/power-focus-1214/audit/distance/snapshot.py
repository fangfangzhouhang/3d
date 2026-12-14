"""Make an isolated, byte-verifiable production copy without author test cases."""
from pathlib import Path
import sys, shutil, hashlib, json, subprocess

work=Path(__file__).resolve().parent
source=Path(sys.argv[1]).resolve()
if source.name != 'MicroCleaningVision': raise ValueError("Point at MicroCleaningVision")
dst=work/'src'
dst.mkdir(exist_ok=True)
hashes={}
for root in ['demo','microcleaning','configs','tools/kiosk','firmware/system_config','webui',
             'firmware/STM32F407ZGT6/USER','firmware/STM32F407ZGT6/Core/Inc','firmware/STM32F407ZGT6/Tests/motion/mock']:
    for f in (source/root).rglob('*'):
        key=f.relative_to(source)
        if not f.is_file() or any(n in key.parts for n in ('qa','test','tests','node_modules','__pycache__')): continue
        if f.suffix not in {'.py','.js','.css','.json','.h','.c','.html'} or '.local.' in f.name: continue
        if root=='tools/kiosk' and f.name not in ('__init__.py','kiosk.json','config.py'): continue
        raw=f.read_bytes()
        target=dst/key
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(raw)
        assert raw==target.read_bytes()==f.read_bytes()
        hashes[key.as_posix()]=hashlib.sha256(raw).hexdigest()
out=work/'out'
out.mkdir(exist_ok=True)
(out/'production.json').write_text(json.dumps(hashes,sort_keys=True,indent=2)+'\n',encoding='utf8')
print(len(hashes),hashlib.sha256((out/'production.json').read_bytes()).hexdigest())
