from bridge_probe import *
obs={}
for scale in (512,0):
    root=scratch/f'bridge-{scale}'
    root.mkdir()
    config=root/'isolated.json'
    config.write_text(json.dumps({'xy_steps_per_mm':scale,'light_port':None,'mock_run_archive_dir':None}),encoding='utf8')
    b=Bridge(root,mode='mock',config_path=config,timeout=3,tick=.002,light_serial_factory=deny)
    try:
        zero(b);s=b.snapshot()
        rows=[]
        for args in [dict(dx=1,dy=0,steps=1),dict(direction='UP',steps=1),dict(direction='UP',steps=19996),dict(direction='UP',steps=10),dict(direction='UP',steps=10)]:
            send(b,'arm');send(b,'jog',**args,source='knob')
            p=None
            deadline=time.monotonic()+3
            while b.worker_busy and time.monotonic()<deadline:
                with b.lock:
                    q=b.confirm.poll_request()
                    if q:
                        p=q['lines']
                        send(b,'confirm',id=q['id'],answer=True)
                time.sleep(.005)
            wait(b);snap=b.snapshot()
            log=[x for x in snap['logs'] if 'knob_jog' in x][-1]
            rows.append(dict(args=args,confirm=p,reply=log['knob_jog'],message=log['operator_message'],z=snap['position']['z_steps']))
        obs[str(scale)]=dict(steps_per_mm=s['steps_per_mm'],z_steps_per_mm=s['z_steps_per_mm'],xy_scale_warning=s.get('xy_scale_warning'),rows=rows)
    finally:b.close()
assert not forbidden
(out/'distance-bridge.json').write_text(json.dumps(obs,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
print(json.dumps(obs['512']['rows'][:2],ensure_ascii=False))
print(obs['0']['xy_scale_warning'])
