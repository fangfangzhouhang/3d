"""Compare confirmation behavior for manual-source tags. Does not use author tests."""
from bridge_probe import *
results=[]
for mode in ('once','session','workflow'):
    for source in ('knob','plain'):
        with fixture() as (b,u):
            start(b)
            if mode=='workflow':send(b,'camera.open')
            send(b,'arm',**({} if mode=='once' else {'mode':'session',**({'scope':'workflow'} if mode=='workflow' else {})}))
            before=len(u.motion())
            send(b,'jog',direction='DOWN',steps=15,**({'source':'knob'} if source=='knob' else {}))
            deadline=time.monotonic()+2
            prompt=None
            while time.monotonic()<deadline:
                with b.lock:
                    prompt=b.confirm.poll_request()
                    if prompt:
                        send(b,'confirm',id=prompt['id'],answer=False)
                        break
                    if not b.worker_busy:break
                time.sleep(.005)
            wait(b)
            results.append({'mode':mode,'source':source,'confirm':prompt['kind'] if prompt else None,'unconfirmed_wire':u.motion()[before:],'after':state(b)})
assert not forbidden
(out/'confirm_paths.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
print([(x['mode'],x['source'],x['confirm'],x['unconfirmed_wire']) for x in results])
