"""Independent 1B. One shared scene, cropped by true offsets, no bridge/motion."""
import hashlib,json,tempfile
from pathlib import Path
import numpy as np
from demo.xy_scan import plan_scan, execute_scan
from demo.stitch_alignment import rebuild

def emit(case,**kw):
    print(json.dumps(dict(case=case,**kw),sort_keys=True))

def run(period,skew=0,vertical=False,seed=622):
    # Synthetic sensor model: 1 pulse per synthetic pixel, step plan 360.
    w,h=480,304
    config=dict(overlap=.25,steps_per_mm=1000,pixel_pitch_mm=.001,
                field_width_mm=.480,field_height_mm=.304,frame_width_px=w,frame_height_px=h)
    if vertical:
        config.update(field_width_mm=.304,field_height_mm=.480,frame_width_px=h,frame_height_px=w)
    plan=plan_scan(*((.1,.38) if vertical else (.38,.1)),**config)
    assert len(plan.tiles)==2 and plan.tiles[1].left_px+plan.tiles[1].top_px==360
    rng=np.random.default_rng(seed)
    delta=360+period if period else 369
    scene=rng.integers(36,225,(h,w+delta),dtype='uint8')
    if period:
        # A repeated patch only in the common strip and adjoining margins.
        # A row offset models adjacent rows of features on a slanted lattice.
        motif=rng.integers(36,225,(h,period),dtype='uint8')
        for x in range(354,w+period+6):
            k,i=divmod(x-360,period)
            scene[:,x]=np.roll(motif[:,i],k*skew)
    def capture(tile):
        x=delta*tile.index
        frame=scene[:,x:x+w]
        return np.ascontiguousarray(frame.T if vertical else frame)
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        scan=execute_scan(plan,root/'scan',move_to=lambda t:True,capture=capture,evidence='mock_scan')
        original=hashlib.sha256(scan.panorama_path.read_bytes()).hexdigest()
        report=rebuild(scan.manifest_path,root/'output')
        assert not report['for_positioning']
        assert original==hashlib.sha256(scan.panorama_path.read_bytes()).hexdigest()
        edge=report['edges'][0]
        dxy=[report['tiles'][1][key]-report['tiles'][0][key] for key in ('left_px','top_px')]
        truth=[0,delta] if vertical else [delta,0]
        ok=report['alignment_succeeded']
        if not ok:
            assert scan.panorama_path.read_bytes()==(root/'output/review.png').read_bytes()
        emit('lattice' if period else 'random',period=period,skew=skew,vertical=vertical,
             truth=truth,accepted=ok,displacement=dxy,wrong_accept=ok and dxy!=truth,
             score=round(edge['score'],5),margin=round(edge['margin'],5),seam=round(edge.get('overlap_self_match',0),5),
             reason=edge['reason'],radius=edge['radius_px'],for_positioning=report['for_positioning'])
        if not period:
            assert ok and dxy==truth
for v in (False,True):
    run(0,vertical=v)
    for s in [0,7]:
        for p in (48,52,60):
            run(p,skew=s,vertical=v)
