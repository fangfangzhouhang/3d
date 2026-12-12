"""Independent 1C fixtures. Pixel truth is drawn before invoking any production metric."""
from pathlib import Path
import json, sqlite3, tempfile
import numpy as np
import cv2
from microcleaning.vision.recheck import recheck
from microcleaning.vision.recheck_ledger import read_ledger, record_round

def emit(case,**kw):
    print(json.dumps(dict(case=case,**kw),sort_keys=True))

roi={'A':[0,0,112,96]}
def specimen(kind='bar',substrate=125):
    gold=np.full((96,112),substrate,np.uint8)
    gold[8:12,12:100]=216
    if kind=='ring':
        gold[40:44,12:100]=216
        gold[8:44,12:16]=216
        gold[8:44,96:100]=216
    if kind=='island':
        gold[17:20,75:78]=216
    pre=gold.copy()
    pre[54:78,25:55]=62
    pre[76:78,25:55]=31
    post=gold.copy()
    post[76:78,25:55]=31
    return gold,pre,post

def measure(name,pre,post,gold):
    result=recheck(pre,post,gold,roi,comparable=True)[0]
    emit(name,**{k:result[k] for k in ('area_passed','gold_passed','structure_iou_after','decision','reasons','before_px','after_px','removal_rate','background_mae')})
    return result
for d in [8,12,20]:
    gold,pre,post=specimen()
    result=measure(f'uniform_plus_{d}',pre,pre+d,gold)
    assert result['decision']!='pass'
for kind in ['bar','ring','island']:
    gold,pre,post=specimen(kind)
    ok=measure('intact_'+kind,pre,post,gold)
    assert ok['decision']=='pass'
    broken=post.copy()
    broken[8:12,55:(57 if kind=="island" else 58)]=125
    if kind=='island':
        broken[17:20,75:78]=125
    def topology(arr):
        mask=(arr>=180).astype(np.uint8)
        return [cv2.connectedComponents(mask,connectivity=4)[0]-1,cv2.connectedComponents(1-mask,connectivity=8)[0]-2]
    emit('cut_'+kind+'_components_and_holes',before=topology(gold),after=topology(broken),
          severed_pixels=int(np.count_nonzero((gold>=180)&(broken<180))))
    cut=measure('cut_'+kind,pre,broken,gold)
    if kind=='bar':
        assert cut['gold_passed'] is False
for d in [8,12,20]:
    gold,pre,post=specimen('bar',substrate=80)
    # Vary illumination over a compact region, including clear substrate.
    local=pre.copy()
    local[50:83,21:59]+=d
    measure(f'local_plus_{d}_no_removal',pre,local,gold)

gold,pre,post=specimen()
with tempfile.TemporaryDirectory() as td:
    path=Path(td)/'reopen.sqlite'
    def record(seq,img,run='run-A'):
        return record_round(path,run_id=run,capture_id=f'id-{seq}',before=pre,after=img,
                    gold=gold,targets=roi,comparable=True,evidence='synthetic')
    first=record(1,pre+8)
    second=record(2,post)
    try:
        record(31,(pre+8).tolist())
    except ValueError as exc:
        emit('nonadjacent_identical_pixels_different_id',rejected=str(exc))
        assert 'after image reused' in str(exc)
    else:
        raise AssertionError('replayed pixels accepted')
    old=read_ledger(path,'run-A')
    assert old==[first,second] and old[-1]['previous_sha256']==old[0]['sha256']
    emit('reopen',count=len(old),linked=True,recomputed=True,physical=[row['physical_effect_verified'] for row in old])
    try:
        dup=record(41,(pre+8).tolist(),run='run-B')
        emit('different_run_id',reused_accepted=dup['after_sha256']==first['after_sha256'])
    except ValueError as exc:
        emit('different_run_id',rejected=str(exc))
