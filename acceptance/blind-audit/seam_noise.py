"""Supplement to 1B. Axis-aligned periodic seam with variable sensor-edge noise."""
from pathlib import Path
import json,tempfile
import numpy as np
from demo.xy_scan import execute_scan,plan_scan
from demo.stitch_alignment import rebuild
plan=plan_scan(.38,.1,overlap=.25,steps_per_mm=1000,pixel_pitch_mm=.001,
               field_width_mm=.480,field_height_mm=.304,frame_width_px=480,frame_height_px=304)
def run(period,noise,mode):
    rng=np.random.default_rng(263)
    world=rng.integers(72,185,(304,1000),dtype='uint8')
    motif=rng.integers(72,185,(304,period),dtype='uint8')
    for x in range(340,500+period):
        world[:,x]=motif[:,x%period]
    def capture(t):
        x=(360+period)*t.index
        frame=world[:,x:x+480].astype(float)
        # Same sensor, noise restricted to the left and right 30 pixel borders.
        frame[:,:30]+=rng.normal(0,noise,(304,30))
        frame[:,-30:]+=rng.normal(0,noise,(304,30))
        if mode=="seam":
            frame[:,90:120]+=rng.normal(0,noise,(304,30))
            frame[:,360:390]+=rng.normal(0,noise,(304,30))
        return np.rint(np.clip(frame,0,255)).astype('uint8')
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        scan=execute_scan(plan,root/'scan',move_to=lambda _:True,capture=capture)
        rep=rebuild(scan.manifest_path,root/'result')
        edge=rep['edges'][0]
        assert not rep['for_positioning']
        print(json.dumps(dict(period=period,mode=mode,noise_sd=noise,truth=360+period,dx=rep['tiles'][1]['left_px']-rep['tiles'][0]['left_px'],
            aligned=rep['alignment_succeeded'],score=round(edge['score'],4),reason=edge['reason'],
            self=round(edge.get('overlap_self_match',0.),4),min_local=round(min(edge.get('local_scores') or [0]),4))))
for p in [48,52,60]:
    for noise in [0,12,16,20,24,28,32]:
        for mode in ("sensor","seam"):
            run(p,noise,mode)
