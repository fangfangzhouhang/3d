from pathlib import Path
launcher=Path(__file__).resolve().parent/'isolated/offline.py'
source=launcher.read_text(encoding='utf-8')
assert source.count('tick=.01,timeout=30')==1
source=source.replace('tick=.01,timeout=30','tick=.01')
hook="""
import time
assert bridge.mode=='mock' and bridge._camera_provider is None and type(bridge.serial).__name__=='MockF103Serial'
assert bridge.timeout==bridge.confirm.timeout==20
(root/'runtime.json').write_text(json.dumps(dict(mode=bridge.mode,camera_provider=None,serial_class=type(bridge.serial).__name__,timeout=bridge.timeout,confirm_timeout=bridge.confirm.timeout,compact=not args.full_size)),encoding='utf-8')
original_write=bridge.serial.write
def observe(data):
    with (root/'writes.jsonl').open('a',encoding='utf-8') as stream:
        print(json.dumps(dict(at=time.time(),mock_write=data.decode('ascii').strip())),file=stream)
    return original_write(data)
bridge.serial.write=observe
"""
assert source.count('server = Server(')==1
source=source.replace('server = Server(',hook+'\nserver = Server(')
exec(compile(source,str(launcher),'exec'),{'__file__':str(launcher),'__name__':'__main__'})
