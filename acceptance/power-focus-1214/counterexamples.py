"""Recheck the two historic counterexamples on exactly the input set used for this run."""
import hashlib, json, shutil, subprocess, sys
from pathlib import Path

def run(src, out, scripts):
    base = out / 'counterexamples'
    base.mkdir()
    inputs = json.loads((out/'inputs.json').read_bytes())
    for name, digest in inputs['files'].items():
        data = (src/name).read_bytes()
        if hashlib.sha256(data).hexdigest()!=digest:
            raise SystemExit('Different probe input '+name)
        target = base/'copy'/'MicroCleaningVision'/name
        target.parent.mkdir(exist_ok=True,parents=True)
        target.write_bytes(data)
    for name in ['probes.py','origin.py','races.py','upper.py']:
        shutil.copyfile(scripts/name, base/name)
    for name, count in [('races',7),('upper',3)]:
        with (base/(name+'.log')).open('wb') as log:
            subprocess.run([sys.executable,'-X','utf8','-B',str(base/(name+'.py'))],cwd=base, stdout=log,stderr=subprocess.STDOUT,check=True)
        cases = json.loads((base/'evidence'/(name+'.json')).read_bytes())
        if len(cases)!=count or not all(c['passed'] is True for c in cases):
            raise SystemExit('Counterexample failure '+name)
        print(name, count, 'passed',inputs['source_sha256'],flush=True)

if __name__=='__main__':
    out = Path(sys.argv[1]).resolve()
    run(out/'MicroCleaningVision',out,Path(sys.argv[2]).resolve() if len(sys.argv)>2 else Path(__file__).resolve().parent/'audit'/'previous')
