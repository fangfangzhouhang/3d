"""Tests added after the first review. All I/O remains pre-intercepted by bridge_probe."""
from bridge_probe import *
from dataclasses import replace
from microcleaning.control_system.planning import stage2_position as ledger
import demo.xy_scan as scan
from types import SimpleNamespace
class NoCamera:
    def __init__(self,*args,**kw):deny()
sys.modules['demo.mv_camera'].MindVisionFrames=NoCamera
result=[]
def check(case,ok,**evidence):
    result.append(dict(case=case,passed=bool(ok),**evidence))
    (out/'supplement.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    print(case,ok,flush=True)
class Busy(Bus):
    busy=False
    own_transition=False
    sightings=0
    def exchange(self,cmd):
        reply=super().exchange(cmd)
        if cmd.startswith('PULSEZ ') and self.own_transition:self.busy=True
        if cmd=='READZ' and self.busy:
            self.sightings+=1
            if self.own_transition:self.busy=False
            return f'Z UP={self.up} DOWN=0 SENT=1 BUSY=1 POWER={self.on} LOSS={self.loss}'
        return reply
with fixture(Busy()) as (b,u):
    send(b,'zero');p=wait(b,'prompt');u.busy=True;send(b,'confirm',id=p['id'],answer=True);wait(b)
    observed=state(b)
    check('busy-starts-after-zero-dialog',not observed['known'] and not observed['armed'] and '运动' in observed['reason'],observed=observed,seen=u.sightings)
    u.busy=False;b.refresh_z_limits()
    reply=refused(b,'arm');now=state(b)
    check('idle-does-not-restore-reference',reply[0]!='ACCEPTED' and not now['known'] and not now['armed'],reply=reply,observed=now)
    zero(b);now=state(b)
    check('fresh-human-zero-only',now['known'] and now['z']==0 and not now['armed'],observed=now)
with fixture(Busy()) as (b,u):
    start(b);send(b,'arm',mode='session')
    send(b,'jog',direction='DOWN',steps=16);p=wait(b,'prompt');u.busy=True;b.refresh_z_limits()
    u.busy=False;b.refresh_z_limits();r=refused(b,'confirm',id=p['id'],answer=True);wait(b)
    now=state(b);check('unowned-busy-during-pending',not now['known'] and not now['armed'] and len(u.motion())==1 and r[0]=='CONFIRM_EXPIRED',reply=r,observed=now,moves=u.motion())
with fixture(Busy()) as (b,u):
    u.own_transition=True;start(b);send(b,'arm');jog(b,'DOWN',38);a=state(b)
    check('owned-busy-is-normal',u.sightings==2 and a['z']==137 and a['known'] and not a['armed'],seen=u.sightings,observed=a,moves=u.motion())
    reply=refused(b,'home_z');check('lower-absent-no-homing',reply[0]=='Z_HOME_NOT_ENABLED' and len(u.motion())==2,reply=reply)
with fixture() as (b,u):
    start(b);u.on=0;r=refused(b,'arm');a=state(b)
    check('power-off-before-arm',r[0]=='MOTOR_POWER_LOST' and '电机电源未接通' in r[1] and not a['armed'] and not a['known'],reply=r,observed=a)
with fixture() as (b,u):
    start(b);send(b,'arm');send(b,'jog',direction='DOWN',steps=57);p=wait(b,'prompt')
    sent=threading.Event();resume=threading.Event()
    def gate(bus,cmd):
        if cmd=='READZ' and not sent.is_set():
            sent.set()
            if not resume.wait(2):raise TimeoutError('fixture scheduling timeout')
            bus.up=1
    u.event=gate
    t=threading.Thread(target=b.refresh_z_limits);t.start()
    assert sent.wait(1)
    r=refused(b,'confirm',id=p['id'],answer=True)
    resume.set();t.join(2);wait(b);u.up=0;u.event=None;b.refresh_z_limits();a=state(b)
    check('upper-poll-in-flight-when-confirmed',len(u.motion())==1 and not a['armed'],reply=r,moves=u.motion(),observed=a)
# In mock mode deliberately change only Z by one pulse between first capture and next tile.
# Use the production scan planner/loop while making no real frames or serial transmissions.
root=scratch/'mock';root.mkdir(exist_ok=True);config=root/'isolated.json';config.write_text(json.dumps({'xy_steps_per_mm':320,'light_port':None,'mock_run_archive_dir':None}),encoding='utf8')
b=Bridge(root,mode='mock',config_path=config,timeout=3,tick=.002,light_serial_factory=deny)
try:
    zero(b);send(b,'camera.open');send(b,'arm',mode='session',scope='workflow');send(b,'scan.skipFocus')
    old=scan.MockScanCamera.capture
    indices=[]
    def change_z(camera,tile):
        indices.append(tile.index)
        before=b.sink.position()
        ledger._write(b.position_path,replace(before,z_steps=before.z_steps+1))
        return old(camera,tile)
    scan.MockScanCamera.capture=change_z
    send(b,'detect',size_mm=3,focus_first=True)
    wait(b,timeout=50)
    moves=[t.decode().strip() for t in b.serial.writes if t.startswith((b'PULSEZ',b'MOVEXY'))]
    scan_result=b.state['scan'];phase=b.state['phase']
    check('one-pulse-drift-mid-mock-scan',indices==[0] and not moves and phase=='live' and '中断' in (b.state['error'] or ''),captures=indices,moves=moves,phase=phase,error=b.state['error'],planned=scan_result.get('total'),fixed_z=scan_result.get('fixed_z_steps'),current_z=b.sink.position().z_steps)
finally:
    scan.MockScanCamera.capture=old
    b.close()
assert not forbidden
sys.exit(int(not all(x['passed'] for x in result)))
