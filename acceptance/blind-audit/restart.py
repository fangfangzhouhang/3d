"""Mock only, isolated in a temporary directory. Use the public scan intent and a 1-tile plan."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from contextlib import ExitStack
from uuid import uuid4
import json, time
from demo import xy_scan
from demo.web_bridge import Bridge,VERSION

def request(bridge,name,args=None):
    assert bridge.mode=='mock'
    bridge.submit(dict(protocol=VERSION,request_id=str(uuid4()),intent=name,args=args or {}))
    deadline=time.monotonic()+5
    answered=set()
    while time.monotonic()<deadline:
        state=bridge.snapshot()
        if not state['busy']:
            return state
        c=state.get('confirmation')
        if c and c['id'] not in answered:
            assert name=='zero'
            answered.add(c['id'])
            bridge.submit(dict(protocol=VERSION,request_id=str(uuid4()),intent='confirm',args={'id':c['id'],'answer':True}))
        time.sleep(.005)
    raise AssertionError('timeout '+name)

plan=xy_scan.plan_scan(.1,.1,field_width_mm=.48,field_height_mm=.304,frame_width_px=480,
                       frame_height_px=304,pixel_pitch_mm=.001,steps_per_mm=1000)
assert plan.total==1 and plan.tiles[0].x_steps==0 and plan.tiles[0].y_steps==0
def run(case):
    with TemporaryDirectory() as td,patch.object(xy_scan,'plan_scan',return_value=plan):
        root=Path(td)
        def start():
            return Bridge(root/'output',mode='mock',timeout=3,tick=.01,config_path=root/'kiosk.json')
        bridge=start()
        try:
            request(bridge,'camera.open')
            request(bridge,'zero')
            request(bridge,'arm',{'mode':'session'})
            good=request(bridge,'detect',{'size_mm':3})
            assert good['phase']=='review' and good['panorama']['evidence']=='mock_scan'
            old=good['panorama']['artifact_id']
            with ExitStack() as failures:
                if case=='panorama_write':
                    failures.enter_context(patch.object(xy_scan,'_write_panorama',side_effect=OSError('offline panorama ENOSPC')))
                if case=='first_and_second_checkpoint':
                    failures.enter_context(patch.object(bridge,'_save_session',side_effect=OSError('offline session ENOSPC')))
                if case=='publish_checkpoint':
                    original=bridge._save_session
                    def fault():
                        if bridge.state['phase']=='review':
                            raise OSError('offline publish ENOSPC')
                        return original()
                    failures.enter_context(patch.object(bridge,'_save_session',side_effect=fault))
                if case=='camera_empty':
                    failures.enter_context(patch.object(xy_scan.MockScanCamera,'capture',return_value=None))
                failed=request(bridge,'rescan',{'size_mm':3})
            assert not bridge.serial.writes, 'unexpected mock motion'
        finally:
            bridge.close()
        reopened=start()
        try:
            new=reopened.snapshot()
            def view(s):
                return dict(phase=s['phase'],step=s['step'],has_panorama=bool(s['panorama']),
                    old_visible=(s.get('panorama') or {}).get('artifact_id')==old,has_frame=bool(s['frame']),
                    status=(s.get('scan') or {}).get('status'),error=s['error'])
            print(json.dumps(dict(case=case,runtime=view(failed),reopened=view(new)),ensure_ascii=False,sort_keys=True))
            if case=='panorama_write':
                assert new['phase']=='live' and not new['panorama'] and new['error'] and new['scan']['status']=='failed'
        finally:
            reopened.close()
for case in ['panorama_write','publish_checkpoint','first_and_second_checkpoint','camera_empty']:
    run(case)
