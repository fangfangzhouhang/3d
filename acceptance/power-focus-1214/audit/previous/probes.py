"""Independent offline integration probes. No serial library or camera provider is loaded."""
from pathlib import Path
import sys, os, types, time, threading, json, hashlib, traceback, uuid, contextlib
BASE=Path(__file__).resolve().parent
OUT=BASE/'evidence'
OUT.mkdir(exist_ok=True)
APP=BASE/'copy'/'MicroCleaningVision'
sys.path.insert(0,str(APP))
os.environ['MCV_DATA_DIR']=str(OUT/'data')
sys.dont_write_bytecode=True
def forbidden(*a,**k):
    raise AssertionError('Device access forbidden')
s=types.ModuleType('serial')
s.Serial=forbidden
s.SerialException=OSError
s.tools=types.ModuleType('serial.tools')
s.tools.list_ports=types.ModuleType('serial.tools.list_ports')
s.tools.list_ports.comports=forbidden
sys.modules.update({'serial':s,'serial.tools':s.tools,'serial.tools.list_ports':s.tools.list_ports})
import cv2
cv2.VideoCapture=forbidden
from demo.web_bridge import Bridge, IntentError, VERSION
Bridge._start_camera_preview=forbidden
from demo.z_soft_limit import ZSoftLimit
from microcleaning.control_system.serial.stage2_protocol import parse_stage2_reply
from collections import deque
class Board:
    def __init__(self):
        self.boot='4C'*16
        self.power=True
        self.loss=7
        self.upper=False
        self.armed=False
        self.zcount=0
        self.fault=False
        self.active=False
        self.intercept=None
        self.log=[]
        self.queue=deque()
        self.last=None
        self.peer='new'
        self.wireclosed=False
    def open(self,**kw):
        assert kw['port']=='AUDIT_TEST_ONLY'
        self.wireclosed=False
        return self
    def close(self):
        self.wireclosed=True
    def flush(self):pass
    def reset_input_buffer(self):
        self.queue.clear()
    def readline(self):
        return self.queue.popleft() if self.queue else b''
    def write(self,b):
        assert not self.wireclosed
        q=b.decode('ascii').strip()
        self.log.append([q,None])
        if self.intercept:self.intercept(q)
        a=self.answer(q)
        self.log[-1][1]=a
        self.queue.append((a+'\r\n').encode())
        self.last=q
        return len(b)
    def answer(self,q):
        if q=='HELLO':return 'STEP_OK v0.3'
        if q=='MCV1|INFO':
            if self.peer=='f103':return 'ERR: BAD_CMD'
            return f'MCV1|INFO|FW=3.3.3|BOOT={self.boot}|CAPS=XYZ,ARM1,DISARM,FLUID_OFF'
        if q=='MCV1|STATUS':
            if self.peer=='f103':return 'MCV1|STATUS|ESTOP=0|PUMP=0'
            status='FAULT_LATCHED' if self.fault else 'DISARMED'
            fault='00000008' if self.fault else '00000000'
            return f'MCV1|STATUS|ESTOP=UNKNOWN|PUMP=NOT_ENABLED|SAFETY={status}|FAULTS={fault}|VALVE=NOT_ENABLED|FLUID=IDLE|LAST={fault}'
        if q=='READZ':
            if self.active:
                self.zcount=self.active
                self.active=False
            a=f'Z UP={int(self.upper)} DOWN=0 SENT={self.zcount} BUSY=0'
            if self.peer=='rc2':return a
            return a+f' POWER={int(self.power)} LOSS={self.loss}'
        if q=='ARM':
            if self.fault:return 'ERR: FAULT'
            if not self.power:return 'ERR: POWER_OFF'
            self.armed=True
            return 'ARMED'
        if q=='STOP':
            self.armed=False
            self.active=False
            return 'STEP_STOPPED'
        if q.startswith('PULSEZ '):
            if not self.armed:return 'ERR: ARM_REQUIRED'
            self.armed=False
            fields=q.split()
            self.active=int(fields[1])
            return f'STEPZ_START N={fields[1]} {fields[2]}'
        raise AssertionError(q)
    def moves(self):
        return [q for q,_ in self.log if q.startswith(('MOVEXY ','PULSEZ '))]
    def drop(self):
        self.power=False
        self.armed=False
        self.loss+=1
    def reboot(self):
        self.boot='AC'*16
        self.armed=False
        self.loss=0
def send(br,intent,**kw):
    return br.submit(dict(protocol=VERSION,request_id=uuid.uuid4().hex,intent=intent,args=kw))
def denied(br,intent,**kw):
    try:send(br,intent,**kw)
    except IntentError as e:return str(e)
    raise AssertionError(f'Unexpected acceptance: {intent} {kw}')
def wait(br, confirm=True):
    start=time.monotonic()
    with br.changed:
        while time.monotonic()-start < 6:
            s=br.snapshot()
            if not s['busy']:return s
            c=s['confirmation']
            if c:
                if not confirm:return c
                send(br,'confirm',id=c['id'],answer=True)
            br.changed.wait(.05)
    raise AssertionError('worker timeout')
def start(root,board):
    cfg=dict(z_upper_limit_fitted=True,z_lower_limit_fitted=False,run_archive_dir=None,
             light_port=None,z_soft_limit=dict(enabled=True,floor_steps=33,max_down_steps=49))
    path=root/'settings.json'
    path.write_text(json.dumps(cfg),encoding='utf8')
    s.Serial=board.open
    return Bridge(root/'data',mode='real',config_path=path,serial_port='AUDIT_TEST_ONLY',timeout=4,tick=.01,light_serial_factory=forbidden)
def setup(br):
    send(br,'zero')
    assert wait(br)['position']['known']
    send(br,'arm')
    send(br,'jog',direction='UP',steps=82)
    cur=wait(br)
    assert cur['position']['z_steps']==82, cur.get('error')
    return cur
def down(br,n=49):
    send(br,'arm')
    send(br,'jog',direction='DOWN',steps=n)
    return wait(br)
def verify_unknown(st):
    assert not st['position']['known'] and not st['armed'] and not st['confirmation'],str(st.get('error'))
def safe_denial(br,b):
    assert not any(q.startswith('PULSEZ ') or q=='ARM' for q,_ in b.log)
def sample(st):
    return {k:st.get(k) for k in ('armed','arm_mode','busy','error','position','z_soft_limit','motor_power','motor_power_reason','z_limits','z_limit_fitted')}
def run(name,br,b,path,note):
    if name in ('f103','rc2','bad_boot','loss_overflow','cold_off'):
        if name=='cold_off': b.power=False
        elif name=='bad_boot': b.boot='UNAVAILABLE'
        elif name=='loss_overflow': b.loss=2**32
        else: b.peer=name
        note['reason']=denied(br,'arm')
        note['zero_denial']=denied(br,'zero')
        safe_denial(br,b)
        verify_unknown(br.snapshot())
        assert br.snapshot()['motor_power'] is not True
        return
    cur=setup(br)
    note['setup']=sample(cur)
    if name=='limit_at_33':
        (OUT/'on.json').write_text(json.dumps(cur,ensure_ascii=False),encoding='utf8')
        state=down(br)
        assert b.moves()==['PULSEZ 82 UP','PULSEZ 49 DOWN 82 33 49']
        assert state['position']['z_steps']==33 and state['z_soft_limit']['remaining_steps']==0
        send(br,'arm')
        note['denial']=denied(br,'jog',direction='DOWN',steps=1)
        assert '余量0 步' in note['denial'] and len(b.moves())==2
    elif name=='cap_reserved':
        send(br,'arm')
        send(br,'jog',direction='UP',steps=18)
        assert wait(br)['position']['z_steps']==100
        send(br,'arm',mode='session')
        note['denial']=denied(br,'jog',direction='DOWN',steps=50,source='knob')
        assert '49 步' in note['denial'] and '67 步' in note['denial'] and len(b.moves())==2
    elif name=='restart':
        br.close()
        tmp=start(path,b)
        try:
            verify_unknown(tmp.snapshot())
            note['new']=sample(tmp.snapshot())
            note['denial']=denied(tmp,'arm')
            assert '归零' in note['denial'] and b.moves()==['PULSEZ 82 UP']
        finally:tmp.close()
    elif name=='zero_reboot':
        send(br,'zero')
        c=wait(br,False)
        b.reboot()
        send(br,'confirm',id=c['id'],answer=True)
        verify_unknown(wait(br))
    elif name=='power_cut_confirm':
        send(br,'arm')
        send(br,'jog',direction='DOWN',steps=13)
        c=wait(br,False)
        b.drop()
        br.refresh_z_limits()
        st=wait(br)
        verify_unknown(st)
        note['off']=sample(st)
        (OUT/'off.json').write_text(json.dumps(st,ensure_ascii=False),encoding='utf8')
        assert '电机电源未接通' in denied(br,'arm')
        assert denied(br,'confirm',id=c['id'],answer=True)
        b.power=True
        assert '归零' in denied(br,'arm')
        send(br,'zero')
        st=wait(br)
        assert st['position']['known'] and not st['armed']
        assert '武装' in denied(br,'jog',direction='UP',steps=11)
        assert b.moves()==['PULSEZ 82 UP']
    elif name in ('idle_glitch','idle_reboot','adjustment_loss'):
        if name=='adjustment_loss':send(br,'adjust.enter')
        send(br,'arm',mode='session')
        if name=='idle_reboot':b.reboot()
        else:b.drop(); b.power=True
        br.refresh_z_limits(before_arm=True)
        st=br.snapshot()
        verify_unknown(st)
        if name=='adjustment_loss':
            assert st['adjustment']['invalidated'] and not st['adjustment']['provisional_position']['known']
        note['denial']=denied(br,'arm')
        assert '归零' in note['denial']
    elif name=='focus_and_skip':
        with br.lock:
            br.state.update(phase='live',camera=True)
        note['focus_denial']=denied(br,'scan.focus')
        assert '余量' in note['focus_denial']
        send(br,'scan.skipFocus')
        r=br.snapshot()['scan_focus']
        assert r['status']=='skipped' and r['Z_focus'] is None and r['z_steps']==82 and r['reason']=='operator_skip'
        assert hashlib.sha256((br.root/r['record']).read_bytes()).hexdigest()==r['record_sha256']
        note['skip']=r
        send(br,'arm')
        send(br,'jog',direction='UP',steps=1)
        wait(br)
        note['scan_denial']=denied(br,'detect',size_mm=3)
        assert '起点' in note['scan_denial']
    elif name=='soft_policy_grid':
        pos=cur['position']
        p=br.z_soft_limit
        counts=[0,0]
        for z in [-1,0,31,32,33,34,50,81,82,83,19999,20000,20001]:
            for n in [1,2,47,48,49,50,51,19999]:
                for known in (True,False):
                    ledger={**pos,'known':known,'z_steps':z}
                    code,_,_=p.check(ledger,n)
                    allow=known and 0<=z<=20000 and n<=min(49,z-33)
                    assert (code is None)==allow,(z,n,known,code)
                    counts[int(allow)]+=1
        note['reject_accept']=counts
    else:
        injected=[]
        def intercept(q):
            if injected:return
            if q=='READZ' and b.armed and not b.active:
                if name=='revoke_before_move':br.controller.disarm('AUDIT')
                elif name=='upper_before_move':b.upper=True
                elif name=='reboot_after_arm':b.reboot()
                elif name=='loss_after_arm':b.drop(); b.power=True
                elif name=='old_peer_after_arm':b.peer='rc2'
                else:return
            elif q=='READZ' and b.active:
                if name=='last_edge_power':b.drop()
                elif name=='last_edge_restored':b.drop(); b.power=True
                elif name=='last_edge_upper':b.upper=True; b.fault=True
                elif name=='last_edge_latch':b.fault=True
                elif name=='last_edge_reboot':b.reboot()
                elif name=='disconnect':injected.append(q);raise OSError('offline injected cable break')
                else:return
            else:return
            injected.append(q)
        b.intercept=intercept
        st=down(br,17)
        assert injected
        note['injected']=injected
        assert any(q=='STOP' for q,_ in b.log)
        if name in ('revoke_before_move','upper_before_move','reboot_after_arm','loss_after_arm','old_peer_after_arm'):
            assert b.moves()==['PULSEZ 82 UP'], b.moves()
        else:assert b.moves()==['PULSEZ 82 UP','PULSEZ 17 DOWN 82 33 49']
        if name!='revoke_before_move':verify_unknown(st)
        else: assert not st['armed']
cases='cold_off f103 rc2 bad_boot loss_overflow limit_at_33 cap_reserved restart zero_reboot power_cut_confirm idle_glitch idle_reboot adjustment_loss focus_and_skip soft_policy_grid revoke_before_move upper_before_move reboot_after_arm loss_after_arm old_peer_after_arm last_edge_power last_edge_restored last_edge_upper last_edge_latch last_edge_reboot disconnect'.split()
def main():
    all_results=[]
    for name in cases:
        board=Board()
        path=OUT/name/uuid.uuid4().hex[:8]
        path.mkdir(parents=True)
        note=dict(test=name,path=path.relative_to(OUT).as_posix())
        br=None
        try:
            br=start(path,board)
            run(name,br,board,path,note)
            note.update(pass_=True)
        except Exception:
            note.update(pass_=False,traceback=traceback.format_exc())
        finally:
            if br:
                note['final']=sample(br.snapshot())
                br.close()
            note['wire']=board.log
            all_results.append(note)
        print(name,note['pass_'],note.get('traceback',''),flush=True)
        (OUT/'probes.json').write_text(json.dumps(all_results,ensure_ascii=False,indent=2),encoding='utf8')
        if not note['pass_'] and not board.log:break
    print('PASS',sum(i['pass_'] for i in all_results),'of',len(cases))
    return int(len(all_results)!=len(cases) or any(not i['pass_'] for i in all_results))
if __name__=='__main__':raise SystemExit(main())
