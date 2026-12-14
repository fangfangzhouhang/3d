"""Independent origin-focus and fixed-height scan on intercepted, simulated wire only."""
from probes import *
from dataclasses import replace
import numpy as np
from demo import xy_scan
from types import SimpleNamespace
class Combined(Board):
    def answer(self,q):
        if q.startswith('MOVEXY '):
            assert self.armed and self.power and not self.active
            self.armed=False
            _,nx,dx,ny,dy=q.split()
            self.xy=(int(nx),int(ny))
            return f'STEP2_START X={nx} {dx} Y={ny} {dy}'
        if q=='READXY':
            x,y=self.xy
            return f'STEP2 X={x} BX=0 Y={y} BY=0'
        return super().answer(q)
def complete(br):
    deadline=time.monotonic()+45
    answered=[]
    with br.changed:
        while time.monotonic()<deadline:
            state=br.snapshot()
            if not state['busy']:return state,answered
            c=state['confirmation']
            if c and c['id'] not in answered:
                send(br,'confirm',id=c['id'],answer=True)
                answered.append(c['id'])
            br.changed.wait(.05)
    raise AssertionError('timeout')
def main():
    out=OUT/'focus-synthetic'/uuid.uuid4().hex[:8]
    out.mkdir(parents=True)
    plan=xy_scan.plan_scan(3,3,frame_width_px=64,frame_height_px=43,pixel_pitch_mm=0.01375)
    xy_scan.plan_scan=lambda w,h,**kw:plan
    world=xy_scan.MockScanCamera(plan)
    b=Combined()
    s.Serial=b.open
    cfg=out/'settings.json'
    cfg.write_text(json.dumps(dict(z_upper_limit_fitted=True,z_lower_limit_fitted=False,light_port=None,
        run_archive_dir=None,z_soft_limit=dict(enabled=True,floor_steps=37,max_down_steps=100))),encoding='utf8')
    br=Bridge(out/'data',mode='real',config_path=cfg,serial_port='AUDIT_TEST_ONLY',timeout=5,tick=.01,light_serial_factory=forbidden)
    info={'boundary':'All images and serial responses synthetic. Field names of the real route do not establish hardware evidence.',
          'path':out.relative_to(OUT).as_posix(),'scan_xyz':[],'focus_z':[]}
    tex=np.random.default_rng(64239).integers(0,256,(218,293),dtype=np.uint8)
    def capture(**kw):
        p=br.sink.position()
        if kw.get('full_resolution'):
            tile=plan.tiles[len(info['scan_xyz'])]
            xyz=[*p.xy(),p.z_steps]
            info['scan_xyz'].append(xyz)
            assert xyz==[tile.x_steps,-tile.y_steps,info['focus']['z_steps']]
            frame=world.capture(tile)
        else:
            info['focus_z'].append(p.z_steps)
            frame=cv2.GaussianBlur(tex,(0,0),max(.1,abs(p.z_steps-152)/17))
        return SimpleNamespace(frame=frame,exposure_us=13000,gain=5)
    try:
        with br.lock:
            br._camera_provider=SimpleNamespace(preview=lambda:tex,refresh_capture_frame=capture,close=lambda:None,
               capture_settings=lambda:(13000,5))
            br.state.update(phase='live',camera=True,evidence='camera')
            br._focus_config=replace(br._focus_config,settle_seconds=0.0)
        send(br,'zero')
        assert wait(br)['position']['known']
        send(br,'arm',mode='session',scope='workflow')
        send(br,'jog',direction='UP',steps=136)
        state=wait(br)
        info['short_by_one']=denied(br,'scan.focus')
        assert '99 步' in info['short_by_one']
        send(br,'jog',direction='UP',steps=1)
        state=wait(br)
        assert state['z_soft_limit']['remaining_steps']==100
        info['before_choice']=denied(br,'detect',size_mm=3,focus_first=True)
        start=len(b.moves())
        send(br,'scan.focus')
        state,answers=complete(br)
        info['focus']=state['scan_focus']
        moves=b.moves()[start:]
        info['focus_confirmations']=len(answers)
        assert len(answers)==len(moves)>0 and all(q.startswith('PULSEZ ') for q in moves)
        assert all(q.endswith(' 37 100') for q in moves if 'DOWN' in q)
        assert info['focus']['status']=='focused',info['focus']['message']
        assert info['focus']['xy_target_steps']==[0,0]
        assert min(info['focus_z'])>=37
        start=len(b.moves())
        send(br,'detect',size_mm=3,focus_first=True)
        state,answers=complete(br)
        info['scan_confirmations']=len(answers)
        info['scan']=state['scan']
        info['order']=state['workflow']['order']
        info['page']=state['workflow']['page']
        assert len(answers)==len(b.moves()[start:])==34
        assert all(q.startswith('MOVEXY ') for q in b.moves()[start:])
        assert len(info['scan_xyz'])==35 and info['page']==3 and info['order']=='focus_first'
        assert state['scan']['fixed_z_steps']==info['focus']['z_steps']
        info['passed']=True
        print('PASS focus and scan',len(info['focus_z']),info['focus']['z_steps'],len(info['scan_xyz']),info['focus_confirmations'],info['scan_confirmations'])
    except Exception:
        info['error']=traceback.format_exc()
        info['status']=br.snapshot().get('error')
        raise
    finally:
        br.close()
        info['wire']=b.log
        (OUT/'origin.json').write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf8')
if __name__=='__main__':main()

