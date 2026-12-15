import json, time, tempfile
from pathlib import Path
from types import SimpleNamespace
import pytest, sitecustomize, serial, serial.tools.list_ports
assert serial.Serial.open is sitecustomize.blocked and serial.tools.list_ports.comports is sitecustomize.empty
from demo import calibration_wizard, xy_profile, xy_scan
from demo.web_bridge import IntentError
from test_calibration_wizard import ready, OPTIONS
from test_focus_run_authorization import focused_rig, rig, offline_only
from test_kiosk_integrity import action
from test_scan_workflow import send, answer_until_idle


@pytest.fixture
def tmp_path():
    from uuid import uuid4
    p=Path.cwd()/uuid4().hex
    p.mkdir(mode=0o777)
    return p

import cv2, numpy as np
def shifted(axis,offset,repeat,sign):
    # Generate original texture independent of the revised project's fixture.
    image=np.random.default_rng(913+repeat).integers(25,225,(256,256),dtype=np.uint8)
    dx=sign*offset*1000/(320*.2854)
    moved=cv2.warpAffine(image,np.float32([[1,0,dx],[0,1,0]]),(256,256),borderMode=cv2.BORDER_REFLECT)
    return moved if axis=='x' else moved.T.copy()

@pytest.mark.parametrize('case', ['x_wrong','y_wrong','correct'])
def test_external_pair(case,ready,monkeypatch):
    b,board=ready
    signs=(1 if case=='x_wrong' else -1, -1 if case=='y_wrong' else 1)
    monkeypatch.setattr(calibration_wizard,'_synthetic', lambda a,p,r,_:shifted(a,p,r,signs['xy'.index(a)]))
    monkeypatch.setattr(calibration_wizard,'MindVisionFrames',type(b._camera_provider))
    dx=cv2.phaseCorrelate(shifted('x',0,0,signs[0]).astype(np.float32),shifted('x',3,0,signs[0]).astype(np.float32))[0][0]
    action(b,'calibration.prepare',**OPTIONS)
    for a in 'xy':
        state=action(b,'calibration.capture',axis=a)
        cal=state['calibration']
        if case==a+'_wrong':
            print(case, 'dx3',round(dx,2),'status',cal['status'],'message',cal.get('error'),'armed',state['armed'],'remaining offset',b.sink.position().xy())
            assert cal['status']=='failed' and '画面位移' in cal['error']
            assert not state['armed'] and 'candidate' not in cal and not b.xy_profile and not xy_profile._path(b).exists()
            assert b.sink.position().xy()['xy'.index(a)]!=0
            return
    assert case=='correct' and cal['status']=='candidate'
    v=cal['candidate']['version']
    approval=dict(version=v,operator='INDEPENDENT-OFFLINE',confirm=True)
    apply=dict(**approval,hardware=OPTIONS['hardware'])
    action(b,'calibration.approve',**approval)
    assert b.xy_profile is None
    saved=b.config_path.read_bytes()
    altered={'camera_gain':23,'camera_exposure_us':40000,'camera_sdk_dir':'example-test-path'}
    for k,vv in [*altered.items(),('all',altered)]:
        cfg=json.loads(saved)
        cfg.update(vv if k=='all' else {k:vv})
        b.config_path.write_text(json.dumps(cfg))
        assert xy_profile._configuration(b)!=b.xy_startup_digest
        with pytest.raises(IntentError) as exc: send(b,'calibration.apply',apply)
        print('changed',k,'apply',exc.value.code)
        assert exc.value.code=='PROFILE_INVALID' and not xy_profile._path(b).exists()
    b.config_path.write_bytes(saved)
    state=action(b,'calibration.apply',**apply)
    assert state['xy_profile']['version']==v and not state['position']['known'] and not state['armed']
    print(case,'dx3',round(dx,2),'active',bool(b.xy_profile),'position known',state['position']['known'])
    with pytest.raises(IntentError) as exc: send(b,'arm')
    assert exc.value.code=='POSITION_UNKNOWN'
    xy_profile.restore(b)
    assert b.xy_profile['version']==v
    for k,vv in altered.items():
        cfg=json.loads(saved)
        cfg[k]=vv
        b.config_path.write_text(json.dumps(cfg))
        xy_profile.restore(b)
        assert not b.xy_profile and b.xy_profile_error
        with pytest.raises(IntentError) as exc: send(b,'arm')
        print('changed',k,'restore',bool(b.xy_profile),'arm',exc.value.code)
        assert exc.value.code=='PROFILE_INVALID'
    b.config_path.write_bytes(saved)
    xy_profile.restore(b)
    assert b.xy_profile['version']==v and not b.xy_profile_error
    assert not action(b,"calibration.rollback",**approval)["xy_profile"]
    xy_profile.restore(b)
    assert not b.xy_profile and not b.xy_profile_error and b._xy_steps_per_mm()==320
    print('rollback restored nominal 320')
from test_kiosk_exit_loop import hosted
from tools.kiosk import launcher
from unittest.mock import Mock
from demo.web_bridge import VERSION
import threading
from uuid import uuid4

def test_expired_then_busy_then_exit(hosted):
    b, thread, post, unlock, port=hosted
    assert post("maintenance.action",command="exit")[1]["error"]=="MAINTENANCE_LOCKED"
    unlock()
    b.maintenance_until=time.monotonic()-0.001
    assert post("maintenance.action",command="exit")[1]["error"]=="MAINTENANCE_LOCKED"
    assert thread.is_alive()
    unlock()
    with b._light_intent_lock:
        assert post("maintenance.action",command="exit")[1]["error"]=="BUSY"
    assert thread.is_alive()
    assert post("maintenance.action",command="exit")[1]["accepted"] is True
    thread.join(1)
    assert not thread.is_alive()
    assert b.snapshot()['maintenance'] is False
    for action in ("arm","maintenance.unlock","camera.capture","calibration.rollback"):
        with pytest.raises(IntentError) as exc:
            b.submit(dict(protocol=VERSION, request_id=uuid4().hex, intent=action))
        assert exc.value.code=="EXIT_PENDING"
    print("no unlock / expired / busy / released / new intents:", "locked locked busy HTTP200 shutdown blocked")

@pytest.mark.parametrize('scenario', ['code1','timeout','lives','closed'])
def test_managed_browser_close_error(hosted, tmp_path, monkeypatch,scenario):
    b,thread,post,unlock,port=hosted
    s=launcher.Supervisor({},tmp_path/"kiosk.json",tmp_path/"runtime",real=True,serial_port="FAKE")
    try:
        fakeBrowser=Mock(pid=8888)
        fakeBrowser.poll.return_value=None
        s.browser=fakeBrowser
        s.bridge=Mock()
        s.bridge.wait.return_value=0
        s.session=b.session
        s.owner="fake-owner"
        s._command_key=b"offline-process"
        monkeypatch.setenv("MCV_KIOSK_INSTANCE",s._command_key.decode())
        b.control_path=s.control
        fakeRun=Mock(return_value=SimpleNamespace(returncode=1 if scenario=='code1' else 0,stderr=b"synthetic failure"))
        if scenario=='timeout': fakeRun.side_effect=launcher.subprocess.TimeoutExpired("fake",4)
        if scenario=='closed': fakeBrowser.wait.side_effect=lambda timeout:setattr(fakeBrowser.poll,'return_value',22)
        monkeypatch.setattr(launcher.subprocess,"run",fakeRun)
        unlock()
        assert post("maintenance.action",command="exit")[1]["accepted"] is True
        thread.join(1)
        assert not thread.is_alive()
        assert not s.step()
        fakeRun.assert_called_once()
        log=(s.root/"launcher.log").read_text()
        ok='Maintenance exit: exit' in log
        print('browser',scenario,'tracked',s.browser is not None,'acknowledged success',ok)
        assert (s.browser is None)==(scenario=='closed')==ok
        if not ok: assert 'closure unconfirmed' in log and 'manually close' in log
        assert fakeRun.call_args.args[0]==['taskkill','/PID','8888','/T','/F']
    finally:
        s.log.close()
