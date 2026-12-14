"""Additional recovery and interlock hypotheses. Only imports the pre-guarded simulator."""
from bridge_probe import *
class BusyBoard(Bus):
    def __init__(self):super().__init__();self.busy=True
    def exchange(self,cmd):
        reply=super().exchange(cmd)
        if cmd=='READZ' and self.busy:
            self.sent+=1
            return f'Z UP=0 DOWN=0 SENT={self.sent} BUSY=1 POWER=1 LOSS=9'
        return reply
results={}
with fixture(BusyBoard()) as (b,u):
    t=refused(b,'zero')
    if t[0]=='ACCEPTED':answer(b);wait(b)
    s=state(b);arm=refused(b,'arm');a=state(b)
    results['busy_at_restart']={'zero':t,'after_zero':s,'arm':arm,'after_arm':a,'unowned_busy_samples':u.sent,'trace':u.trace.copy()}
    if a['armed']:
        u.busy=False
        jog(b,'UP',23)
        results['busy_at_restart']['after_idle_jog']=state(b)
        results['busy_at_restart']['moves']=u.motion()
with fixture() as (b,u):
    start(b);send(b,'arm');send(b,'jog',direction='DOWN',steps=59)
    p=wait(b,'prompt')
    u.up=1;b.refresh_z_limits();a=state(b)
    u.up=0;b.refresh_z_limits();r=refused(b,'confirm',id=p['id'],answer=True);wait(b)
    results['transient_upper_during_confirmation']={'reply':r,'while_triggered':a,'after':state(b),'moves':u.motion()}
with fixture() as (b,u):
    start(b);send(b,'arm');send(b,'jog',direction='DOWN',steps=58)
    p=wait(b,'prompt')
    u.up=1;b.refresh_z_limits();r=refused(b,'confirm',id=p['id'],answer=True);wait(b)
    results['persistent_upper_during_confirmation']={'reply':r,'after':state(b),'moves':u.motion()}
with fixture() as (b,u):
    start(b);send(b,'camera.open');send(b,'arm',mode='session',scope='workflow')
    send(b,'scan.focus')
    prompts=[]
    end=time.monotonic()+18
    while b.worker_busy and time.monotonic()<end:
        with b.lock:
            p=b.confirm.poll_request()
            if p:
                prompts.append(p['kind'])
                send(b,'confirm',id=p['id'],answer=True)
        time.sleep(.01)
    wait(b)
    info=b.state['scan_focus']
    results['blank_focus']={'prompts':prompts,'after':state(b),'moves':u.motion(),'focus':{k:info.get(k) for k in ['status','Z_focus','reason','message','z_steps']}}
    send(b,'scan.skipFocus')
    results['blank_focus']['skip']={k:b.state['scan_focus'].get(k) for k in ['status','Z_focus','reason','message','z_steps','previous']}
assert not forbidden
(out/'edge.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
print(json.dumps(results,ensure_ascii=False))
