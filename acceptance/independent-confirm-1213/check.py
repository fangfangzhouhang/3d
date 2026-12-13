"""Verify already collected offline evidence. No app imports or hardware use."""
from pathlib import Path
import json,hashlib
from collections import Counter
root=Path(__file__).resolve().parent
run=root/'normal02'
revoke=root/'revoke01'
def rows(path): return [json.loads(x) for x in path.read_text(encoding='utf-8').splitlines()]
def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()
events=rows(run/'events.jsonl')
boundary=rows(revoke/'events.jsonl')
assert events[-1]['kind']==boundary[-1]['kind']=='completed'
checks=[r for r in events if r['kind']=='checkpoint']
assert len(set(c['s']['session'] for c in checks))==1
assert all(c['ui']['visible'] for c in checks)
assert all(c['s']['armed'] and c['s']['scope']=='workflow' and c['ui']['label']=='流程已武装' for c in checks[:-1])
assert not checks[-1]['s']['armed'] and checks[-1]['ui']['label']=='未武装'
assert {c['ui']['step'] for c in checks}=={f'{i} / 6' for i in range(1,7)}
responses=[r for r in events if r['kind']=='response']
assert all(r['status']==200 for r in responses)
assert sum(r['intent']=='arm' for r in responses)==1
dialogs=[r for r in events if r['kind']=='confirm' and r['kindOfRequest']=='motion']
assert all(r['armed'] and r['scope']=='workflow' and r['ui']['visible'] and r['ui']['label']=='流程已武装' for r in dialogs)
d=dialogs[0]
assert 15000<d['ms']<20000 and d['remainingAtTap']>0
assert any(r['intent']=='confirm' and r['args'].get('id')==d['id'] and r['status']==200 and r['args']['answer'] for r in responses)
writes=rows(run/'writes.jsonl')
assert writes[0]['at']*1000>d['sentAt']
assert next(r['mock_write'] for r in writes if r['mock_write'].startswith('MOVEXY '))=='MOVEXY 226 FWD 0 FWD'
for folder in (run,revoke):
 runtime=json.loads((folder/'runtime.json').read_text())
 assert runtime['serial_class']=='MockF103Serial' and runtime['camera_provider']==None and runtime['mode']=='mock' and runtime['confirm_timeout']==20
end=checks[-1]['s']
assert end['stage']=='done' and len(end['visits'])==1 and end['visits'][0]['arrived']
t=end['targets'][0]
assert t['source']=='manual' and t['Z_focus']!=None and t['manual_adjustments'][-1]['outcome']=='committed'
r=next(x for x in boundary if x['kind']=='revocation')
assert r['d']['status']==200 and r['stale']['status']==409 and r['stale']['code']=='CONFIRM_EXPIRED' and not r['done']['armed'] and r['before']==r['after']==0
for ext in ('html','json'):
 assert digest(run/('fetched.'+ext))==digest(run/('report.'+ext))
summary=dict(session=end['session'],tiles=end['tiles'],target=t['id'],focus_um=t['Z_focus'],adjustment=t['manual_adjustments'][-1]['delta_steps'],visit=end['visits'][0]['result'],steps=[dict(name=c['name'],step=c['ui']['step'],label=c['ui']['label']) for c in checks],arms=1,motion_prompts=Counter(r['label'] for r in dialogs),delay_ms=d['ms'],left_at_tap_ms=d['remainingAtTap'],first_write_at=writes[0]['at'],before_revocation=r['before'],after_revocation=r['after'],stale=r['stale'],report_sha256={ext:digest(run/('report.'+ext)) for ext in ('html','json')})
print(json.dumps(summary,ensure_ascii=False,indent=2))

