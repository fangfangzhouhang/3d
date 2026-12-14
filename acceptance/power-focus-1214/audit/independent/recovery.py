"""A command dispatched by a prior bridge is still running at the new process's first poll."""
from bridge_probe import *
class Residual(Bus):
    def __init__(self):
        super().__init__()
        self.remaining=47;self.unowned=[];self.z=116
    def exchange(self,cmd):
        if cmd=='READZ' and self.remaining:
            self.trace.append(cmd);self.z-=1;self.sent+=1;self.remaining-=1
            reply=f'Z UP=0 DOWN=0 SENT={self.sent} BUSY=1 POWER=1 LOSS=9'
            self.unowned.append(reply)
            return reply
        return super().exchange(cmd)
    def finish_prior(self):
        self.z-=self.remaining;self.sent+=self.remaining;self.remaining=0

result={}
with fixture(Residual()) as (b,u):
    r=refused(b,'zero')
    if r[0]=='ACCEPTED':
        if b.worker_busy:
            p=answer(b);wait(b)
    result.update(initial_zero=r,at_zero=state(b),z_model_at_zero=u.z)
    result.update(arm=refused(b,'arm'),until_idle=state(b),busy_samples=u.unowned.copy())
    u.finish_prior()
    b.refresh_z_limits()
    result['after_idle']=state(b)
    if result['after_idle']['armed']:
        jog(b,'UP',23)
        if b.sink.position().known:
            send(b,'arm');jog(b,'DOWN',6)
    result['wire']=u.motion();result['end']=state(b)
    result['model_delta_since_zero']=u.z-result['z_model_at_zero']
    result['unsafe_reference']=bool(result['at_zero']['known'] and result['until_idle']['armed'] and result['wire'])
assert not forbidden
(out/'recovery.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
print(json.dumps(result,ensure_ascii=False))
