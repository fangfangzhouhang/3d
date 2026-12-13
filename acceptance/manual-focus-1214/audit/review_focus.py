"""Offline independent checks only. Simulators, no device enumeration."""
import json,sys,os
from dataclasses import replace
from pathlib import Path
import pytest
sys.path[:0]=[str(Path(__file__).parent/'MicroCleaningVision'),str(Path(__file__).parent/'MicroCleaningVision'/'test')]
from test_kiosk_integrity import offline, action, report_file
from test_scan_workflow import send,fixture_scan_plan,answer_until_idle
from test_scan_origin_focus import focus_start,scan_to_decision
from demo.web_bridge import Bridge,IntentError
from demo.xy_scan import MockScanCamera
from microcleaning.control_system.planning import stage2_position

@pytest.fixture
def machine(tmp_path,offline,monkeypatch):
    plan=fixture_scan_plan(monkeypatch)
    b=Bridge(tmp_path,mode='mock',tick=.01)
    assert b.mode=='mock'
    try:
        action(b,'camera.open')
        action(b,'zero')
        action(b,'arm',mode='session',scope='workflow')
        yield b,plan
    finally:
        b.close()

def test_last_frame_z_change(machine,monkeypatch):
    b,plan=machine
    origin=action(b,'scan.skipFocus')['scan_focus']
    original=MockScanCamera.capture
    captures=[]
    def disturb(c,t):
        captures.append(t.index)
        if t.index==plan.total-1:
            p=b.sink.position()
            stage2_position._write(b.position_path,replace(p,z_steps=p.z_steps+1))
        return original(c,t)
    monkeypatch.setattr(MockScanCamera,'capture',disturb)
    result=action(b,'detect',size_mm=3,focus_first=True)
    print('LAST_TILE',len(captures),result['phase'],result['scan']['stopped'],result['scan']['fixed_z_steps'],result['position']['z_steps'])
    assert len(captures)==plan.total
    assert result['phase']=='live' and result['scan']['stopped']
    before=len(b.serial.writes)
    with pytest.raises(IntentError) as err:
        send(b,'detect',{'size_mm':3})
    assert err.value.code=='STALE_SCAN_FOCUS' and len(b.serial.writes)==before

def test_legacy_order(machine):
    b,plan=machine
    s=action(b,'detect',size_mm=3)
    print("LEGACY",s['phase'],s['workflow']['page'],s['workflow'].get('order'),s['scan_focus'])
    assert s['workflow']['page']==2 and not s['workflow'].get('scan_focus') and s['scan_focus'] is None

def test_nonzero_origin_report(machine,tmp_path):
    b,plan=machine
    action(b,'jog',dx=1,dy=0,steps=73)
    action(b,'jog',dx=0,dy=-1,steps=38)
    origin=focus_start(b)
    assert origin['xy_target_steps']==[73,-38] and origin['status']=='focused'
    target=scan_to_decision(b,origin)
    action(b,'jog',dx=1,dy=0,steps=6)
    s=action(b,'workflow.visit',id=target)
    assert s['workflow']['visits'][-1]['arrived']
    action(b,'workflow.decide',id=target,choice='force')
    s=action(b,'workflow.finish')
    path=report_file(tmp_path,s); report=json.loads(path.read_bytes())
    print('NONZERO',origin['xy_target_steps'],origin['z_steps'],report['scan']['fixed_z_steps'],report['order'],path)
    assert report['scan']['fixed_z_steps']==origin['z_steps'] and report['order']=='focus_first'
    assert not report['warnings'] and not s['armed']

