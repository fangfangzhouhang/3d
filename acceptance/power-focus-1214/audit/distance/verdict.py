"""Read production bridge frames and browser observations from this same isolated run."""
from pathlib import Path
import json,hashlib,re,math,sys
root=Path(__file__).resolve().parent; out=root/'out'
def read(stem):return json.loads((out/(stem+'.json')).read_text(encoding='utf8'))
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
state=read('distance-bridge')
ui=read('distance-ui')
inputs=read('production')
def as_um(text):
    match=re.search(r'(?<![\d.])(\d+(?:\.\d+)?)\s*(mm|μm|µm|um|毫米|微米)',text)
    if not match:return None
    return float(match.group(1))*(1000 if match.group(2) in ('mm','毫米') else 1)
measurements=[]
for i,expect in [(0,1000/512),(1,1),(3,3)]:
    row=state['512']['rows'][i]
    for kind,txt in [('dialog','\n'.join(row['confirm'] or [])),('operator-log',row['message'])]:
        readback=as_um(txt)
        measurements.append(dict(sample=i,kind=kind,expected_um=expect,observed_um=readback,
            passed=readback is not None and math.isclose(readback,expect,rel_tol=1e-5,abs_tol=1e-9)))
wire=state['512']['rows']
conditions={
    'copy':all(digest(root/'src'/key)==v for key,v in inputs.items()),
    'valid-scale':state['512']['steps_per_mm']==512 and state['512']['z_steps_per_mm']==1000,
    'invalid-scale-probed':bool(state['0']['xy_scale_warning']),
    'full-clip-noop':[r['reply']['outcome'] for r in wire]==['full','full','full','clipped','at_boundary'] and wire[3]['reply']['actual_steps']==3 and wire[4]['reply']['actual_steps']==0,
    'dialog-log-coherence':all(m['passed'] for m in measurements),
    'browser':len(ui['rows'])==36 and all(row['pass'] for row in ui['rows']) and not ui['errors'] and not ui['unhandled']
}
report={'input_sha256':digest(out/'production.json'),'source_count':len(inputs),'browser_passed':sum(1 for r in ui['rows'] if r['pass']),
        'browser_total':len(ui['rows']),'browser_failed':[r['name'] for r in ui['rows'] if not r['pass']],
        'checks':conditions,'precision':measurements,'passed':all(conditions.values())}
(out/'verdict.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
print(json.dumps(report,ensure_ascii=False,indent=2))
sys.exit(0 if report['passed'] else 1)
