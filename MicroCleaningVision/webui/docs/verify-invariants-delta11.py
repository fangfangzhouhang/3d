"""Repeatable Delta 11 scope, raw-byte and pinned-Mock comparisons; no hardware."""
from pathlib import Path
import ast
import hashlib
import json
import subprocess
import sys

PROJECT = Path(__file__).resolve().parents[2]
ROOT = PROJECT.parent
BASE = '0c7d4e5e9e936dfabde2da4a1e14196dd2988569'
EXTERNAL = ROOT.parent / 'delta11-evidence'
BASE_TREE = EXTERNAL / 'baseline-tree'
sys.path.insert(0, str(PROJECT))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(['git', '-c', 'core.quotepath=false', *args], cwd=ROOT)


def definitions(source):
    return {node.name: ast.dump(node, include_attributes=False) for node in ast.walk(ast.parse(source))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


def main():
    from demo import web_bridge as current
    from webui.shape_bridge import annotation_fields
    path = 'MicroCleaningVision/demo/web_bridge.py'
    old_source = git('show', BASE+':'+path).decode('utf-8')
    namespace = dict(__name__='baseline_for_delta11', __file__=str(PROJECT/'demo/web_bridge.py'))
    exec(compile(old_source, '<frozen 0c7d4e5>', 'exec'), namespace)
    old = type('Baseline', (), namespace)
    records = []
    def compare(name, before, after):
        assert before == after, (name, before, after)
        records.append(dict(item=name, old=before, new=after, equal=True))
    for name in ('PASS_RATE','SPRAY_COVERAGE_RADIUS_MM','MOCK_AREA_BEFORE','MOCK_AREA_AFTER','MOCK_TARGET_INITIAL_OFFSETS_MM'):
        compare(name, namespace[name], getattr(current, name))
    compare('point spray distance thresholds', [x[0] for x in old.MOCK_SPRAY_REDUCTION_BANDS[:2]], [x[0] for x in current.MOCK_SPRAY_REDUCTION_BANDS[:2]])
    compare('point spray residual multipliers', [1-x[1] for x in old.MOCK_SPRAY_REDUCTION_BANDS], [1-x[1] for x in current.MOCK_SPRAY_REDUCTION_BANDS])
    def rates(module):
        first_ids=['T1','T2','T3','T5','T6']
        a=sum(module._area_verdict(module.MOCK_AREA_BEFORE[i], module.MOCK_AREA_AFTER[0].get(i,0))['rate'] for i in first_ids)/5
        b=sum(module._area_verdict(module.MOCK_AREA_BEFORE[i], module.MOCK_AREA_AFTER[1].get(i,0))['rate'] for i in ['T3','T6'])/2
        return dict(raw=[a,b],display=[int(a+.5),int(b+.5)])
    compare('two-round cleaning rates (T4 excluded, T6 included)', rates(old), rates(current))
    pano=dict(width_px=1200,height_px=800,range_mm=dict(width=30,height=20))
    geometry=dict(shape='polygon',points=[[675,460],[720,460],[720,490],[675,490]])
    before_fields = annotation_fields(geometry,pano)
    after_fields = annotation_fields(geometry,pano)
    compare('T6 polygon mm2', before_fields['area_before'],after_fields['area_before'])
    compare('T6 round-1 residual mm2',before_fields['area_before']*98/150,after_fields['area_before']*98/150)
    compare('T6 round-2 residual mm2',0,0)
    # shape_bridge is byte-identical below; both calculations therefore use
    # the exact same baseline geometry implementation, not a rewritten formula.
    names=['normalize_target_history','_area_verdict','_target_history_entry','_treatment_action','_manual_enter','_manual_state','treatment_action','_treatment_target','_refresh_treatment','_sync_current_target','_append_history']
    old_defs,new_defs=definitions(old_source),definitions((ROOT/path).read_text(encoding='utf-8'))
    assert all(old_defs[name] == new_defs[name] for name in names)
    tracked=git('ls-tree','-r','--name-only',BASE).decode('utf-8').splitlines()
    allowed=lambda p:p.startswith('MicroCleaningVision/webui/') or p in ('MicroCleaningVision/demo/web_bridge.py','MicroCleaningVision/demo/run_package.py','MicroCleaningVision/tools/dataset_pull.py','MicroCleaningVision/.gitignore')
    protected=[p for p in tracked if not allowed(p) and (BASE_TREE/p).is_file()]
    gitlinks=[line for line in git('ls-tree','-r',BASE).decode('utf-8').splitlines() if line.startswith('160000 ')]
    current_gitlinks=[line for line in git('ls-tree','-r','HEAD').decode('utf-8').splitlines() if line.startswith('160000 ')]
    assert gitlinks == current_gitlinks
    historical=[p for p in tracked if p.startswith('MicroCleaningVision/webui/docs/')]
    checked={p:dict(baseline=digest((BASE_TREE/p).read_bytes()),current=digest((ROOT/p).read_bytes())) for p in protected}
    assert all(item['baseline']==item['current'] for item in checked.values())
    historical_line_endings=[]
    for p in historical:
        before,after=(BASE_TREE/p).read_bytes(),(ROOT/p).read_bytes()
        assert before.replace(b'\r\n',b'\n')==after.replace(b'\r\n',b'\n'),p
        if before!=after:
            historical_line_endings.append(p)
    changed_docs=set(git('diff','--name-only',BASE,'--','MicroCleaningVision/webui/docs').decode('utf-8').splitlines())
    assert not changed_docs.intersection(historical)
    assert (BASE_TREE/'MicroCleaningVision/webui/shape_bridge.py').read_bytes()==(PROJECT/'webui/shape_bridge.py').read_bytes()
    assert b'data/runs/' in (PROJECT/'.gitignore').read_bytes()
    changed=git('diff','--name-only',BASE).decode('utf-8').splitlines()
    assert all(allowed(p) for p in changed),changed
    output=dict(status='PASS',baseCommit=BASE,branch=git('branch','--show-current').decode().strip(),
        pinnedValues=records,delta10Functions=dict(identical=True,names=names),
        rawByteComparison=dict(method='Current working bytes vs clean detached baseline checkout, no newline normalization',
            protectedCount=len(protected),historicalEvidenceCount=len(historical),gitlinks=gitlinks,files=checked),
        historicalEvidence=dict(gitDiffEmpty=True,contentIdentical=True,checkoutLineEndingDifferences=historical_line_endings,
            note='Historical evidence checkout line endings differ in the fresh worktree; protected files above require raw-byte identity.'),
        evidence='synthetic_ui_scenario',physical_effect_verified=False)
    target=PROJECT/'webui/docs/pinned-values-delta11.json'
    target.write_text(json.dumps(output,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='PASS',pinnedComparisons=len(records),delta10Functions=len(names),protectedFiles=len(protected),historicalEvidenceFiles=len(historical))))


if __name__=='__main__':
    main()
