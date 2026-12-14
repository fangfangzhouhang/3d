"""One-shot contention, explicit withdrawal and persistent wire loss."""
from probes import *
from origin import Combined,complete
def main():
    cases=['busy_z_then_xy','busy_xy_then_z','busy_then_disarm','busy_then_loss','disconnect_no_stop','xy_revoked','xy_loss_on_final']
    result=[]
    for case in cases:
        out=OUT/'races'/case/uuid.uuid4().hex[:8]
        out.mkdir(parents=True)
        b=Combined()
        br=start(out,b)
        rec=dict(case=case,path=out.relative_to(OUT).as_posix())
        try:
            setup(br)
            send(br,'arm')
            if case in ('busy_xy_then_z','xy_revoked','xy_loss_on_final'):
                send(br,'jog',dx=1,dy=0,steps=7)
            else:
                send(br,'jog',direction='DOWN',steps=17)
            c=wait(br,False)
            if case.startswith('busy'):
                if case=='busy_xy_then_z':result2=br.controller.jog_z('DOWN',13)
                else:result2=br.controller.jog('FWD',None,5)
                assert result2.reason_codes==('JOG_BUSY',)
                rec['nested']=result2.reason_codes
                if case=='busy_then_disarm':br.controller.disarm('EXPLICIT')
                elif case=='busy_then_loss':b.drop();br.refresh_z_limits()
                if case in ('busy_then_loss','busy_then_disarm'):
                    rec['stale_reason']=denied(br,'confirm',id=c['id'],answer=True)
                    with br.changed:
                        assert br.changed.wait_for(lambda:not br.worker_busy,timeout=5)
                    st=br.snapshot()
                    assert b.moves()==['PULSEZ 82 UP'] and not st['armed']
                else:
                    send(br,'confirm',id=c['id'],answer=True)
                    st=wait(br)
                    assert len(b.moves())==2 and st['position']['known'] and not st['armed']
                    if case=='busy_xy_then_z': assert st['position']['x_steps']==7
                    else: assert st['position']['z_steps']==65
            elif case=='disconnect_no_stop':
                # Keep the physical link unavailable, even for cleanup. The next idle
                # polling interval must not be necessary to clear stale telemetry.
                def intercept(q):
                    if b.active:raise OSError('synthetic persistent disconnection')
                b.intercept=intercept
                send(br,'confirm',id=c['id'],answer=True)
                st=wait(br)
                verify_unknown(st)
                assert st['motor_power'] is None
                rec['immediate']=sample(st)
                br.refresh_z_limits(before_arm=True)
                rec['after_poll']=sample(br.snapshot())
                assert st['z_limits']['up'] is None,'stale UP shown as clear until next poll'
            elif case in ('xy_revoked','xy_loss_on_final'):
                def intercept(q):
                    if case=='xy_revoked' and q=='READZ' and b.armed:br.controller.disarm('EXPLICIT')
                    if case=='xy_loss_on_final' and q=='READXY':b.drop();b.power=True
                b.intercept=intercept
                send(br,'confirm',id=c['id'],answer=True)
                st=wait(br)
                if case=='xy_revoked':
                    assert b.moves()==['PULSEZ 82 UP'] and st['motor_power'] is True and not st['armed']
                else:
                    verify_unknown(st)
                    assert len(b.moves())==2
            rec['passed']=True
        except Exception:
            rec['passed']=False
            rec['error']=traceback.format_exc()
        finally:
            rec['wire']=b.log
            rec['final']=sample(br.snapshot())
            br.close()
        result.append(rec)
        print(case,rec['passed'],rec.get('error',''),flush=True)
        (OUT/'races.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    return int(not all(r['passed'] for r in result))
if __name__=='__main__':raise SystemExit(main())
