"""Independent 1A. Draw a strip from an analytic field, sample in both camera directions."""
import json, tempfile, math
from pathlib import Path
import cv2
import numpy as np
from demo import xy_scan,xy_scale
from microcleaning.vision.xy_calibration import Candidate,calibrate,save_candidate,load_candidate
um=xy_scan.PIXEL_PITCH_MM*1000
nom=xy_scale.xy_steps_per_mm()
def emit(case,**kw):
    print(json.dumps(dict(case=case,**kw),ensure_ascii=False,sort_keys=True))
def ruler(seed,sign=1,dim=False,nominal=nom):
    rng=np.random.default_rng(seed)
    width=3976 if dim else 2952
    pitch=100/um
    frames=[]
    for p in [-8,-4,0,4,8]:
        u=(np.arange(width)-87.4-7.6*seed-sign*p*1000/(nominal*um))/pitch
        distance=(u-np.rint(u))*pitch
        ink=145*np.exp(-.5*(distance/2.4)**2)
        if dim: ink[np.rint(u)%2!=0]*=.04
        frame=np.full((228,width),193.,dtype=float)
        frame[33:191]-=ink
        frame+=rng.normal(0,1.2,size=frame.shape)
        frames.append((p,np.rint(frame).astype(np.uint8)))
    return frames
def texture(seed,sign=1,alias=False):
    rng=np.random.default_rng(seed)
    width=1020
    scene=rng.integers(20,235,(182,659 if alias else 2053),dtype=np.uint8)
    scene=cv2.GaussianBlur(scene,(5,5),.68)
    y,x=np.indices((182,width),np.float32)
    frames=[]
    for p in ([0,32,64] if alias else [-14,-7,0,7,14]):
        dx=sign*p*1000/(nom*um)
        img=cv2.remap(scene,x-dx+211.,y,cv2.INTER_CUBIC,borderMode=cv2.BORDER_WRAP)
        frames.append((p,img))
    return frames
def combo(fn,**kw):
    return dict(x=[fn(1,1,**kw),fn(3,1,**kw)],
                y=[[(p,img.T.copy()) for p,img in fn(k,-1,**kw)] for k in (2,4)],
                ruler_id='audit-field',pitch_um=100 if fn==ruler else None,method='ruler' if fn==ruler else 'texture',source='synthetic')
def evaluate(case,data,expect=None):
    try:
        c=calibrate(**data)
    except ValueError as exc:
        emit(case,rejected=str(exc))
        if expect=='ok': raise
        return None
    assert isinstance(c,Candidate)
    rows=[]
    for axis in (c.x,c.y):
        rows.append(dict(scale=axis.um_per_pixel,direction=axis.direction,steps=axis.steps_per_mm,
                     steps_cv=axis.steps_cv,error_pct=round(100*abs(axis.steps_per_mm/nom-1),6)))
    emit(case,accepted=True,x=rows[0],y=rows[1])
    if expect=='ok':
        assert all(r['error_pct']<.5 and abs(r['scale']/um-1)<.005 for r in rows)
        assert c.x.direction==1 and c.y.direction==-1
    if expect=='reject': raise AssertionError('expected refusal '+case)
    return c
emit('config_truth',nominal=nom,um_per_px=um)
c=evaluate('unmarked',combo(ruler),'ok')
evaluate('random_grain',combo(texture),'ok')
evaluate('alternate_marks_under_threshold',combo(ruler,dim=True),'reject')
evaluate('double_steps',combo(ruler,nominal=2*nom),'reject')
for case in ('single_sweep','reused_frame','sign','poor_cv'):
    inputs=combo(ruler)
    if case=='single_sweep':
        inputs['x'].pop()
    if case=='reused_frame':
        inputs['x'][1]=inputs['x'][0]
    if case=='sign':
        inputs['x'][1]=ruler(5,-1)
    if case=='poor_cv':
        inputs['x'][1]=ruler(5,nominal=nom*1.08)
    evaluate(case,inputs,'reject')
with tempfile.TemporaryDirectory() as d:
    path=Path(d)/'measure.xy-candidate.json'
    save_candidate(path,c)
    obj=json.loads(path.read_text())
    assert load_candidate(path)==c and obj['feeds_action_request'] is False
    machine=Path(d)/'kiosk.json'
    try:
        save_candidate(machine,c)
    except ValueError as exc:
        emit('candidate',status=obj['status'],feeds_action_request=obj['feeds_action_request'],forbidden=str(exc),machine_absent=not machine.exists())
    else:
        raise AssertionError('machine destination allowed')
# An ambiguity outside the finite texture registration radius. The true shift
# is negative and larger than the horizontal search extent of 340 px.
alias=combo(texture,alias=True)
alias['x']=[texture(i,-1,alias=True) for i in [5,7]]
emit('periodic_texture_truth',period_px=659,shift_px=-32*1000/(nom*um),search_radius_px=340)
evaluate('periodic_texture_alias',alias)
# A shared centre frame across axes. Each sweep is internally unique.
def shared_origin(seed,axis):
    rng=np.random.default_rng(seed)
    field=cv2.GaussianBlur(rng.integers(20,235,(512,512),dtype='uint8'),(5,5),.7)
    y,x=np.indices((512,512),np.float32)
    return [(p,cv2.remap(field,x-(p*1000/(nom*um) if axis=='x' else 0),
                               y-(p*1000/(nom*um) if axis=='y' else 0),
                               cv2.INTER_CUBIC,borderMode=cv2.BORDER_WRAP)) for p in (-6,0,6)]
dup=combo(texture)
dup['x']=[shared_origin(k,'x') for k in (7,9)]
dup['y']=[shared_origin(k,'y') for k in (7,11)]
assert np.array_equal(dup['x'][0][1][1],dup['y'][0][1][1])
cross=evaluate('same_origin_reused_across_axes',dup)
if cross:
    hashes=[r.image_sha256 for axis in (cross.x,cross.y) for sweep in axis.sweeps for r in sweep.readings]
    emit('cross_axis_hashes',observations=len(hashes),unique=len(set(hashes)))
