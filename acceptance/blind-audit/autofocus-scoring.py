"""Independent 1D probe. Two spatially separate structures at two focal planes."""
import copy,json,math,tempfile
from pathlib import Path
import numpy as np
from demo.autofocus import FocusConfig,run_focus,save_focus,score_gray

def emit(case,**kw):
    print(json.dumps(dict(case=case,**kw),sort_keys=True))

class Scene:
    grain=np.random.default_rng(6218).choice([-1,1],(72,80))
    def __init__(self,z=390,sigma=2.5,single=False):
        self.z=z
        self.sigma=sigma
        self.single=single
    def position_um(self):
        return self.z
    def move_to(self,z_um):
        self.z=z_um
        return self.z
    def image(self,z):
        a=108*math.exp(-.25*((z-415)/self.sigma)**2)
        b=0 if self.single else 90*math.exp(-.25*((z-370)/8.)**2)
        return np.concatenate([np.rint(127+g*self.grain).astype('uint8') for g in (a,b)],axis=1)
    def capture_gray(self,settle_seconds):
        return self.image(self.z)

config=FocusConfig.from_config({'search_mode':'adaptive'})
for sig in [3.,2.55,2.,1.8,1.6,1.5]:
    scene=Scene(sigma=sig)
    dense={z:score_gray(scene.image(z),config) for z in range(330,456)}
    assert max(dense,key=dense.get)==415 and dense[415]>dense[370]
    rows=[]
    for start in range(390,396):
        r=run_focus(Scene(start,sig),config,target_id='T17')
        coarse=[s for s in r['samples'] if s['phase']=='coarse']
        shoulder=max((s['score'] for s in coarse if 406<=s['z_um']<=425),default=0)
        ratio=round(shoulder/max(s['score'] for s in coarse),4)
        rows.append([start,r['status'],r['z_focus_um'],r['reason'],ratio])
        if r['status']=='focused' and r['z_focus_um']==370:
            emit('wrong_focus',sigma=sig,start=start,coarse_near_main=[[x['z_um'],round(x['score'],2)] for x in coarse if 404<=x['z_um']<=426],
                 confidence=r['confidence'],peak=r['peak_score'],verify=r['samples'][-1])
    emit('dual_peak',sigma=sig,score_fwhm_um=round(2.355*sig,2),grid_truth=415,
         ratio_true_secondary_to_main=round(dense[370]/dense[415],4),
         start_status_z_reason_ratio=rows)
good=run_focus(Scene(400,4.,single=True),config,target_id='T17')
assert good['status']=='focused' and good['z_focus_um']==415
def try_save(name,mutator,target='T17'):
    r=copy.deepcopy(good)
    mutator(r)
    with tempfile.TemporaryDirectory() as td:
        f=Path(td)/'candidate.json'
        try:
            save_focus(f,target,r,evidence='synthetic')
        except ValueError as e:
            assert not f.exists()
            emit(name,rejected=str(e))
            return False
        saved=json.loads(f.read_text())
        emit(name,accepted=True,saved_id=saved['target_id'],final_phase=saved['samples'][-1]['phase'],
             final_score=saved['samples'][-1]['score'],peak_score=saved['peak_score'])
        return True
assert try_save('unaltered',lambda r:None)
assert not try_save('wrong_argument',lambda r:None,'T18')
assert not try_save('removed_verify',lambda r:r['samples'].pop())
assert not try_save('removed_verify_and_mismatch',lambda r:r['samples'].pop(),'T18')
try_save('removed_target_rebound',lambda r:r.pop('target_id'),'T18')
try_save('changed_target_both_fields',lambda r:r.update(target_id='T18'),'T18')
try_save('impossible_verify_score',lambda r:r['samples'][-1].update(score=1e12))
try_save('dropped_first_coarse_sample',lambda r:r['samples'].pop(0))
def downgrade(r):
    r.pop('target_id')
    r['settings']['search_mode']='frozen'
    r.pop('refinements')
    r['samples']=[s for s in r['samples'] if s['phase'] in ('coarse','fine')]
try_save('mode_changed_verify_removed_and_rebound',downgrade,'T18')
# An intensity texture of width 2.55 um (sigma) gives a narrower gradient-power
# response. Shift the start by a single pitch, with no scoring or peak mocks.
class IntensityCurve(Scene):
    def image(self,z):
        a=89*math.exp(-.5*((z-415)/2.55)**2)
        b=84*math.exp(-.5*((z-370)/5.5)**2)
        return np.rint(126+self.grain*(a+b)).astype('uint8')
for method in ('tenengrad','laplacian_variance'):
    cfg=FocusConfig.from_config({'search_mode':'adaptive','score_method':method})
    dense={z:score_gray(IntensityCurve().image(z),cfg) for z in range(330,456)}
    assert max(dense,key=dense.get)==415
    rows=[]
    for z in range(390,396):
        r=run_focus(IntensityCurve(z),cfg,target_id='T17')
        rows.append([z,r['status'],r['z_focus_um'],r['reason']])
    emit('amplitude_sigma_2.55',method=method,peak_score=dense[415],secondary_score=dense[370],start_status_z_reason=rows)
