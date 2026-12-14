"""New independent experiments. No real devices, network, or author fixtures."""
from pathlib import Path
import json, os, sys, types, logging, time, itertools, threading, tempfile
from contextlib import contextmanager
here=Path(__file__).resolve().parent
out=here/'out'
out.mkdir(exist_ok=True)
scratch=Path(tempfile.mkdtemp(prefix='trial-',dir=out))
os.chdir(scratch)
os.environ.update(MCV_DATA_DIR=str(scratch/'data'),OPENCV_OPENCL_RUNTIME='disabled')
sys.path.insert(0,str(here/'src'))
forbidden=[]
def deny(*args,**kwargs):
    forbidden.append('blocked')
    raise AssertionError('no hardware or network')
for name in ['serial','serial.tools','serial.tools.list_ports','mvsdk','demo.mv_camera']:
    sys.modules[name]=types.ModuleType(name)
ser=sys.modules['serial']
ser.Serial=ser.serial_for_url=deny
ser.tools=sys.modules['serial.tools']
ser.tools.list_ports=sys.modules['serial.tools.list_ports']
ser.tools.list_ports.comports=ser.tools.list_ports.grep=deny
sys.modules['demo.mv_camera'].MindVisionFrames=deny
sys.modules['mvsdk'].CameraEnumerateDevice=deny
def audit(event,args):
    if event in {'socket.connect','socket.bind','socket.getaddrinfo','subprocess.Popen','os.system'}: deny()
sys.addaudithook(audit)
import cv2, numpy as np
cv2.VideoCapture=deny
logging.disable(logging.CRITICAL)
from microcleaning.control_system.serial import serial_port as serial
serial.open_serial_port=serial.available_ports_message=deny
from demo.web_bridge import Bridge,IntentError,VERSION
from demo.z_soft_limit import ZSoftLimit
from microcleaning.control_system.planning.stage2_position import load_position
from microcleaning.control_system.serial.stage2_protocol import parse_stage2_reply,Stage2ProtocolError
from types import SimpleNamespace

rows=[]
def record(name,observed,condition):
    rows.append({'case':name,'pass':bool(condition),'observed':observed})
    print(name,bool(condition),flush=True)
    (out/'bridge.json').write_text(json.dumps(dict(python=sys.version,cv2=cv2.__version__,blocked=forbidden,rows=rows),ensure_ascii=False,indent=2)+'\n',encoding='utf8')
ids=itertools.count(1)
class Bus:
    def __init__(self):
        self.up=0;self.on=1;self.loss=9;self.boot='D1'*16
        self.fault=False;self.sent=0;self.trace=[];self.event=None;self.z=0;self.legacy=False
    def exchange(self,cmd):
        self.trace.append(cmd)
        if self.event: self.event(self,cmd)
        t=cmd.split()
        if cmd=='HELLO': return 'STEP_OK v0.3'
        if cmd=='MCV1|INFO': return 'MCV1|INFO|FW=3.3.3|BOOT='+self.boot+'|CAPS=XYZ,ARM1,DISARM,FLUID_OFF'
        if cmd=='READZ': return f'Z UP={self.up} DOWN=0 SENT={self.sent} BUSY=0'+('' if self.legacy else f' POWER={self.on} LOSS={self.loss}')
        if cmd=='ARM': return 'ARMED' if self.on else 'ERR: POWER_OFF'
        if t[0]=='PULSEZ':
            self.sent=int(t[1])
            self.z+=self.sent*(1 if t[2]=='UP' else -1)
            return 'STEPZ_START N='+t[1]+' '+t[2]
        if cmd=='MCV1|STATUS':
            state='FAULT_LATCHED|FAULTS=00000001' if self.fault else 'DISARMED|FAULTS=00000000'
            return 'MCV1|STATUS|ESTOP=UNKNOWN|PUMP=NOT_ENABLED|SAFETY='+state+'|VALVE=NOT_ENABLED|FLUID=IDLE|LAST=00000000'
        if cmd=='STOP':return 'STEP_STOPPED'
        raise AssertionError(cmd)
    def factory(self,port,*args,**kw):
        if port!='IN_MEMORY': deny()
        return Wire(self)
    def motion(self):return [s for s in self.trace if s.startswith(('PULSEZ','MOVEXY'))]
class Wire:
    def __init__(self,bus):self.bus=bus;self.q=[]
    def write(self,data):
        reply=self.bus.exchange(data.decode().strip())
        self.q.append((reply+'\r\n').encode());return len(data)
    def readline(self):return self.q.pop(0) if self.q else b''
    def flush(self):pass
    def reset_input_buffer(self):self.q=[]
    def close(self):pass

class Camera:
    def __init__(self,bus):self.bus=bus
    def preview(self):return np.zeros((48,72,3),dtype=np.uint8)
    def refresh_capture_frame(self,timeout):
        return SimpleNamespace(frame=self.preview(),exposure_us=1200,gain=1)
    def close(self):pass

def cfg(floor=17,cap=113):return dict(z_upper_limit_fitted=True,z_lower_limit_fitted=False,z_soft_limit=dict(enabled=True,floor_steps=floor,max_down_steps=cap),light_port=None,run_archive_dir=None,xy_steps_per_mm=320)
@contextmanager
def fixture(bus=None,root=None,**kwargs):
    bus=bus or Bus();root=root or scratch/str(next(ids));root.mkdir(exist_ok=True)
    config=root/'isolated.json';config.write_text(json.dumps(cfg(**kwargs)),encoding='utf8')
    serial.open_serial_port=bus.factory
    b=Bridge(root,mode='real',timeout=3,tick=.002,config_path=config,serial_port='IN_MEMORY',light_serial_factory=deny)
    b._camera_provider=Camera(bus)
    try:yield b,bus
    finally:
        b.close()
        serial.open_serial_port=deny
def send(b,action,**kw):return b.submit(dict(protocol=VERSION,request_id='q'+str(next(ids)),intent=action,args=kw))
def refused(b,action,**kw):
    try:send(b,action,**kw)
    except IntentError as exc: return (exc.code,str(exc))
    return ('ACCEPTED','')
def wait(b,mode='idle',timeout=3.5):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        with b.lock:
            if mode=='idle' and not b.worker_busy:return
            if mode=='prompt':
                p=b.confirm.poll_request()
                if p:return p
                if not b.worker_busy:break
        time.sleep(.005)
    raise AssertionError((mode,b.state['error'],b.state['logs'][-1:]))
def answer(b,yes=True):
    prompt=wait(b,'prompt')
    send(b,'confirm',id=prompt['id'],answer=yes)
    return prompt
def zero(b):send(b,'zero');answer(b);wait(b)
def jog(b,d,n):
    send(b,'jog',direction=d,steps=n)
    answer(b);wait(b)
def start(b,n=175):
    zero(b)
    send(b,'arm');jog(b,'UP',n)
    assert b.sink.position().z_steps==n,(b.state['error'],b.state['logs'][-2:])
def state(b):
    s=b.snapshot()
    return dict(armed=s['armed'],known=s['position']['known'],z=s['position']['z_steps'],power=s['motor_power'],reason=s['motor_power_reason'],error=s['error'],up=s.get('z_limits',{}).get('up'),margin=s['z_soft_limit']['remaining_steps'])
def safety():
    with fixture() as (b,u):
        record('cold-start',state(b),not b.sink.position().known)
        start(b,130);send(b,'arm')
        cap=refused(b,'jog',direction='DOWN',steps=114)
        record('both-floor-and-cap',cap,cap[0]=='Z_SOFT_FLOOR' and '113' in cap[1] and len(u.motion())==1)
        send(b,'arm');jog(b,'DOWN',113);a=state(b)
        record('exact-floor-cap',dict(state=a,wire=u.motion()),a['z']==17 and a['margin']==0 and u.motion()[-1]=='PULSEZ 113 DOWN 130 17 113')
        send(b,'arm');t=refused(b,'jog',direction='DOWN',steps=1)
        record('one-past-floor',t,t[0]=='Z_SOFT_FLOOR' and '余量0' in t[1])
        send(b,'arm');jog(b,'UP',199)
        send(b,'arm');t=refused(b,'jog',direction='DOWN',steps=114)
        record('one-past-cap',t,t[0]=='Z_SOFT_CAP' and '199' in t[1] and '113' in t[1])
        root=b.root
    with fixture(root=root) as (b,u):
        t=refused(b,'arm')
        record('restart-after-success',dict(state=state(b),reply=t),not b.sink.position().known and t[0]=='POSITION_UNKNOWN')
    for stimulus in ['power-off','legacy-no-signal','changed-loss','changed-boot','changed-loss-and-boot','wire-error']:
        with fixture() as (b,u):
            start(b);send(b,'arm');send(b,'jog',direction='DOWN',steps=9);p=wait(b,'prompt')
            if stimulus=='power-off':u.on=0
            elif stimulus=='legacy-no-signal':u.legacy=True
            elif stimulus=='wire-error':
                def cut(bus,cmd):raise TimeoutError('synthetic dropout')
                u.event=cut
            else:
                if 'loss' in stimulus:u.loss+=1
                if 'boot' in stimulus:u.boot='AA'*16
            b.refresh_z_limits()
            fail=refused(b,'confirm',id=p['id'],answer=True);wait(b);a=state(b)
            u.event=None;u.on=1;u.legacy=False
            arm=refused(b,'arm')
            record('during-confirm-'+stimulus,dict(state=a,confirm=fail,arm=arm,wire=u.motion()),not a['known'] and not a['armed'] and len(u.motion())==1 and fail[0]=='CONFIRM_EXPIRED' and arm[0]!='ACCEPTED')
            zero(b);r=state(b)
            record('recovered-'+stimulus,r,r['known'] and not r['armed'] and r['z']==0)
    for stimulus in ['after-arm-loss','after-arm-up','after-arm-disarm','during-down-loss','during-down-wire-error','last-edge-fault']:
        with fixture() as (b,u):
            start(b);send(b,'arm')
            def event(bus,cmd):
                if cmd=='ARM' and stimulus.startswith('after-arm'):
                    if stimulus=='after-arm-loss':bus.loss+=1
                    elif stimulus=='after-arm-up':bus.up=1
                if cmd=='READZ' and stimulus=='after-arm-disarm' and bus.trace[-3:-1]==['ARM','MCV1|INFO']:b.controller.disarm('injected withdrawal')
                if cmd.startswith('PULSEZ'):
                    if stimulus=='during-down-loss':bus.loss+=1
                    if stimulus=='last-edge-fault':bus.fault=True
                if cmd=='READZ' and len(bus.motion())==2 and stimulus=='during-down-wire-error':raise TimeoutError('synthetic wire loss')
            u.event=event
            jog(b,'DOWN',33);a=state(b)
            count=1 if stimulus.startswith('after-arm') else 2
            record(stimulus,dict(state=a,wire=u.motion(),stop=u.trace.count('STOP')),not a['armed'] and (not a['known'] or stimulus=='after-arm-disarm' and a['z']==175) and len(u.motion())==count and 'STOP' in u.trace)
    with fixture() as (b,u):
        start(b);send(b,'arm');send(b,'jog',direction='DOWN',steps=31);p=wait(b,'prompt')
        t=refused(b,'disarm');confirm=refused(b,'confirm',id=p['id'],answer=True);wait(b)
        record('explicit-revoke-one-shot',dict(revoke=t,confirm=confirm,wire=u.motion()),confirm[0]=='CONFIRM_EXPIRED' and len(u.motion())==1)
    with fixture() as (b,u):
        start(b);send(b,'arm');send(b,'jog',direction='DOWN',steps=31);p=wait(b,'prompt')
        send(b,'stop');confirm=refused(b,'confirm',id=p['id'],answer=True);wait(b)
        record('stop-beats-confirm',dict(reply=confirm,wire=u.motion(),state=state(b)),confirm[0]=='CONFIRM_EXPIRED' and len(u.motion())==1 and not b.sink.position().known)

def focus():
    for z,cap in [(116,113),(117,99),(117,100)]:
        with fixture(cap=cap) as (b,u):
            start(b,z);send(b,'camera.open');send(b,'arm',mode='session',scope='workflow')
            s=b.snapshot()['focus_requirements'];t=refused(b,'scan.focus')
            if z<117 or cap<100:
                record(f'window-{z}-{cap}',dict(reply=t,preflight=s),t[0]=='SCAN_FOCUS_BLOCKED' and '余量' in t[1] and len(u.motion())==1)
            else:
                assert t[0]=='ACCEPTED', t
                p=answer(b,False);wait(b)
                record('window-exact-user-cancel',dict(kind=p['kind'],result=b.state['scan_focus']['status'],wire=u.motion()),p['kind']=='motion' and len(u.motion())==1 and b.state['scan_focus']['status']!='focused')
            send(b,'scan.skipFocus');f=b.state['scan_focus'];stored=json.loads((b.root/f['record']).read_text(encoding='utf8'))
            record(f'skip-record-{z}-{cap}',{k:stored[k] for k in ['status','reason','z_steps','Z_focus','preflight_reason']},stored['status']=='skipped' and stored['z_steps']==z and stored['Z_focus'] is None and not stored['samples'])
            if not b.controller.armed:send(b,'arm',mode='session',scope='workflow')
            jog(b,'UP',1);r=refused(b,'detect',size_mm=3,focus_first=True)
            record(f'origin-shift-{z}-{cap}',dict(reply=r,z=b.sink.position().z_steps),r[0]=='STALE_SCAN_FOCUS' and b.sink.position().z_steps==z+1)
def other():
    n=0;bad=[]
    for floor,cap,z,step,up,known,pending in itertools.product([0,17,19999],[1,127,20000],[0,1,16,17,18,144,19999,20000],[1,2,126,127,128,20000],[None,True,False],[False,True],[None,{}]):
        policy=ZSoftLimit.from_config(cfg(floor,cap),lambda:up)
        pos=dict(known=known,status='READY',pending_motion=pending,reference_epoch='1',z_steps=z)
        allowed=policy.check(pos,step)[0] is None
        expected=known and pending is None and up is False and z-step>=floor and step<=cap
        if allowed != expected:bad.append([floor,cap,z,step,up,known,pending])
        n+=1
    record('grid-invariants',dict(total=n,mismatches=bad[:10]),not bad)
    bad=[]
    for tail in [' POWER=1',' LOSS=0',' POWER=1 LOSS=4294967296',' POWER=1 LOSS=-1',' POWER=0 LOSS=2 POWER=1 LOSS=3',' POWER=1 LOSS=1X']:
        try:parse_stage2_reply('Z UP=0 DOWN=0 SENT=1 BUSY=0'+tail);bad.append(tail)
        except Stage2ProtocolError:pass
    record('damaged-wire-frames',dict(total=6,bad=bad),not bad)
if __name__=='__main__':
    other();safety();focus()
    assert not forbidden
    print('total',len(rows),'failed',[r['case'] for r in rows if not r['pass']])
    sys.exit(int(not all(r['pass'] for r in rows)))
