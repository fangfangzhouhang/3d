"""Test the same upper-edge fault with and without a configured soft lower limit."""
from probes import *
def main():
    rows=[]
    for mode in ('on','disabled','missing'):
        path=OUT/'upper'/mode/uuid.uuid4().hex[:8]
        path.mkdir(parents=True)
        cfg=dict(z_upper_limit_fitted=True,z_lower_limit_fitted=False,light_port=None,run_archive_dir=None)
        if mode!='missing':cfg['z_soft_limit']=dict(enabled=mode=='on',floor_steps=0,max_down_steps=100)
        cp=path/'settings.json'
        cp.write_text(json.dumps(cfg),encoding='utf8')
        b=Board()
        s.Serial=b.open
        br=Bridge(path/'data',mode='real',config_path=cp,serial_port='AUDIT_TEST_ONLY',timeout=4,tick=.01,light_serial_factory=forbidden)
        try:
            send(br,'zero');wait(br)
            send(br,'arm')
            def edge(q):
                if q=='READZ' and b.active:
                    # Last requested pulse coincides with a latched UP fault. By READZ the
                    # physical switch has released. The F407 STATUS still records the fault.
                    b.fault=True
            b.intercept=edge
            send(br,'jog',direction='UP',steps=1)
            st=wait(br)
            assert b.fault
            rows.append(dict(mode=mode,wire=b.log,final=sample(st),passed=not st['position']['known'] and not st['armed']))
            print(mode,st['position']['known'],st['position']['z_steps'],st['error'])
        finally:br.close()
    (OUT/'upper.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf8')
    return int(not all(i['passed'] for i in rows))
if __name__=='__main__':raise SystemExit(main())
