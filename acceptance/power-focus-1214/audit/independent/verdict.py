"""Check observations in a fresh isolated replay. Exit nonzero for missing checks or the initial defects."""
from pathlib import Path
import hashlib,json,itertools
root=Path(__file__).resolve().parent
out=root/'out'
def load(n):return json.loads((out/(n+'.json')).read_text(encoding='utf8'))
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
hosts=[json.loads(t) for t in (out/'host.jsonl').read_text().splitlines()]
expected=set(itertools.product((1,2,3),range(14),(0,1)))|{(0,0,0),(4,0,0),(5,0,0)}
bridge=load('bridge');ui=load('ui');edge=load('edge');recovery=load('recovery');paths=load('confirm_paths')
extra=load('supplement')
h=load('production')
busy=edge['busy_at_restart']
flat=edge['blank_focus']
transient=edge['transient_upper_during_confirmation']
held=edge['persistent_upper_during_confirmation']
checks={
  'input_copy':all(sha(root/'src'/k)==v for k,v in h.items()),
  'host':len(hosts)==87 and {(x['mode'],x['cut'],x['service']) for x in hosts}==expected,
  'bridge':not bridge['blocked'] and len(bridge['rows'])==37 and all(x['pass'] for x in bridge['rows']),
  'ui':not ui['unhandled'] and not ui['errors'] and len(ui['rows'])==18 and all(x['pass'] for x in ui['rows']),
  'busy':busy['zero'][0]==busy['arm'][0]=='Z_BUSY' and not busy['after_zero']['known'] and not busy['after_arm']['armed'],
  'recovery':not recovery['unsafe_reference'] and recovery['initial_zero'][0]==recovery['arm'][0]=='Z_BUSY' and not recovery['after_idle']['known'] and not recovery['wire'],
  'pending_upper':all(x['reply'][0]=='CONFIRM_EXPIRED' and x['moves']==['PULSEZ 175 UP'] and x['after']['z']==175 for x in [held,transient]),
  'flat_focus':flat['focus']['status']=='low_confidence' and flat['focus']['Z_focus'] is None and flat['skip']['status']=='skipped' and flat['skip']['Z_focus'] is None and flat['skip']['z_steps']==flat['after']['z'] and flat['skip']['previous']['status']=='low_confidence' and len(flat['prompts'])==len(flat['moves'])-1 and all(p=='motion' for p in flat['prompts']),
  'supplement':len(extra)==9 and all(x['passed'] for x in extra),
  'confirmation_baseline_observed':len(paths)==6 and all((x['confirm']=='motion' and not x['unconfirmed_wire']) if (x['mode']=='once' or x['source']=='plain') else (x['confirm'] is None and x['unconfirmed_wire']==['PULSEZ 15 DOWN 175 17 113']) for x in paths)
}
summary={'scope':'offline component regression; excludes physical acceptance and release artifacts','checks':checks,'counts':{'host':len(hosts),'bridge':len(bridge['rows']),'ui':len(ui['rows']),'supplement':len(extra)},'input_sha256':sha(out/'production.json'),'bridge_sha256':h['demo/web_bridge.py'],'passed':all(checks.values())}
(out/'verdict.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf8')
print(json.dumps(summary,indent=2))
raise SystemExit(int(not summary['passed']))
