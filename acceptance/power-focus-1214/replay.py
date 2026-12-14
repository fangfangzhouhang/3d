"""Offline acceptance on a clean, isolated copy of the Git blobs. Python 3.12+, Node 24."""
from pathlib import Path
import argparse, hashlib, json, os, re, shutil, subprocess as sp, sys, tempfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
p = argparse.ArgumentParser()
p.add_argument('--repo', type=Path, default=HERE.parents[1])
p.add_argument('--index', action='store_true', help='Pre-commit use only. Default reads committed HEAD.')
p.add_argument('--part', choices=['python','browser','flow','precision','all'], default='all')
p.add_argument('--output', type=Path)
args = p.parse_args()
repo = args.repo.resolve()
out = args.output.resolve() if args.output else Path(tempfile.gettempdir()) / ('mcv-pf-' + os.urandom(5).hex())
out.mkdir(parents=True, exist_ok=False)
print('Offline evidence', out, flush=True)
def git(*argv, **kwargs):
    return sp.check_output(['git','--no-optional-locks',*argv], cwd=repo, **kwargs)
def sha(data):
    return hashlib.sha256(data).hexdigest()
def save(name, obj):
    (out/name).write_text(json.dumps(obj, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
def require(cond, msg):
    if not cond:
        raise SystemExit(msg)
head = git('rev-parse','HEAD').decode().strip()
if not args.index:
    sp.run([sys.executable, '-B', str(HERE/'verify.py')], cwd=repo, check=True)
tree = git('ls-files','--stage','-z','MicroCleaningVision') if args.index else git('ls-tree','-r','-z',head,'MicroCleaningVision')
objects = {}
for row in tree.rstrip(b'\0').split(b'\0'):
    meta, path = row.split(b'\t',1)
    mode, second, third = meta.split()
    name = path.decode().split('/',1)[1]
    if name.split('/')[0] not in ('demo','microcleaning','test','tools','data','webui','scripts','main.py','test_cam1.jpg') and not name.startswith('firmware/system_config/'):
        continue
    require(mode in (b'100644', b'100755') and (third==b'0' if args.index else second==b'blob'), 'Unsafe or unmerged input '+name)
    objects[name] = second if args.index else third
from io import BytesIO
stream = BytesIO(git('cat-file','--batch',input=b''.join(o+b'\n' for o in objects.values())))
source = out/'MicroCleaningVision'
files = {}
for name, oid in objects.items():
    check, kind, size = stream.readline().split()
    require(check==oid and kind==b'blob', 'Missing input '+name)
    data = stream.read(int(size))
    require(stream.read(1)==b'\n','bad batch')
    target = source/name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    files[name] = sha(data)
digest = sha(json.dumps(files, sort_keys=True, separators=(',',':')).encode())
save('inputs.json',dict(source_sha256=digest, files=files))
print('Application, fixtures and tests',len(files),digest,flush=True)
guard = out/'guard'
guard.mkdir()
shutil.copyfile(HERE/'sitecustomize.py',guard/'sitecustomize.py')
temp = out/'tmp'
temp.mkdir()
env = dict(os.environ, PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1', PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',
    PYTHONPATH=os.pathsep.join(map(str,[guard,source])), TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp),
    MCV_QA_PYTHON=sys.executable, MCV_LIVE_QA_OUTPUT=str(out/'screens'), MCV_Z_UI_OUTPUT=str(out/'screens'),
    MCV_MANUAL_OUTPUT=str(out/'manual'), MCV_DATA_DIR=str(out/'data'))
env.pop('PYTEST_ADDOPTS',None)
py = [sys.executable,'-X','utf8','-B']
sp.run(py+['-c','import serial, serial.tools.list_ports as ports, sitecustomize as g; assert serial.Serial.open is g.blocked and ports.comports is g.empty and not ports.comports()'],cwd=source,env=env,check=True)
record = dict(base=head, source='index' if args.index else 'HEAD', source_sha256=digest,
              started=datetime.now(timezone.utc).isoformat(), part=args.part, hardware='NOT_PERFORMED',
              python=sys.version, guard_sha256=sha((guard/'sitecustomize.py').read_bytes()), runs=[])
def run(name, cmd):
    print('Starting',name,flush=True)
    item = dict(name=name,argv=cmd[1:],status='running')
    record['runs'].append(item)
    save('run.json',record)
    with (out/name).open('wb') as log:
        rc = sp.call(cmd,cwd=source,env=env,stdout=log,stderr=sp.STDOUT)
    log = (out/name).read_text(encoding='utf-8',errors='replace')
    print(log[-650:],flush=True)
    item.update(exit_code=rc, status='failed' if rc else 'exited', sha256=sha((out/name).read_bytes()))
    save('run.json',record)
    require(rc==0, name+' failed')
    return item, log
if args.part in ('all','python'):
    spec = (HERE/'python-targets.txt').read_text(encoding='utf-8').splitlines()
    require(len(spec)==len(set(spec))==25,'Unexpected Python scope')
    item,log = run('python.log',py+['-m','pytest','-q','--disable-warnings','-p','no:cacheprovider','--tb=short',*spec,'--junitxml='+str(out/'python.xml')])
    suite = ET.parse(out/'python.xml').getroot().find('testsuite')
    require(suite is not None and all(int(suite.get(k))==0 for k in ('failures','errors','skipped')), 'Incomplete Python run')
    cases = [c.get('classname')+'::'+c.get('name') for c in suite.iter('testcase')]
    m = re.search(r'(\d+) passed, (\d+) subtests passed',log)
    require(m and int(m[1])==len(cases)==len(set(cases))
            and int(suite.get('tests'))==len(cases)+int(m[2]), 'Python count mismatch')
    old = set((HERE/'baseline-ids.txt').read_text(encoding='utf-8').splitlines())
    expanded = 'test.test_z_soft_limit::test_up_limit_on_last_pulse_is_not_recorded_as_success'
    require(len(old)==392 and expanded in old, 'Unexpected baseline')
    old.remove(expanded)
    old.update(f'{expanded}[{released}-{setting}]' for released in ('False','True') for setting in ('on','disabled','missing'))
    require(old<=set(cases), 'Missing baseline or expanded test '+str(old-set(cases)))
    extra = set(cases)-old
    distances = {'test.test_web_bridge.BridgeTests::test_manual_distance_' + name
                 for name in ('single_pulses', 'scale_and_warning')}
    require(distances <= extra and len(extra)==8 and all('test_unowned_z_motion_' in t or 'test_sampled_upper_' in t
            for t in extra - distances), 'Check new regression coverage')
    item.update(retained=391, expanded=6, new_tests=sorted(extra))
    item.update(tests=len(cases), subtests=int(m[2]),status='passed')
    save('run.json',record)
if args.part in ('all','precision'):
    item,log = run('precision.log',py+['-m','pytest','-q','--disable-warnings','-p','no:cacheprovider','--tb=short',
        'test/test_jog_panel.py','test/test_xy_scale_config.py','--junitxml='+str(out/'precision.xml')])
    suite = ET.parse(out/'precision.xml').getroot().find('testsuite')
    require(suite is not None and all(int(suite.get(k))==0 for k in ('failures','errors','skipped')),
            'Incomplete jog display or XY scale run')
    cases = list(suite.iter('testcase'))
    require(all(any(module in case.get('classname') for case in cases) for module in ('test_jog_panel','test_xy_scale_config')),
            'Missing jog display or XY scale tests')
    item.update(tests=len(cases),status='passed')
    save('run.json',record)
if args.part in ('all','browser','flow'):
    node = shutil.which('node')
    pw = Path(env.get('MCV_PLAYWRIGHT_PATH',repo/'MicroCleaningVision/node_modules/playwright')).resolve()
    require(node and (pw/'index.mjs').is_file(), 'Set MCV_PLAYWRIGHT_PATH to installed playwright')
    env['MCV_PLAYWRIGHT_PATH'] = str(pw)
    env.setdefault('MCV_QA_BROWSER',r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe')
    env.setdefault('MCV_IMAGE_BROWSER',r'C:\Program Files\Google\Chrome\Application\chrome.exe')
    record.update(node=sp.check_output([node,'-v']).decode().strip(),playwright=json.loads((pw/'package.json').read_bytes())['version'],browser=Path(env['MCV_QA_BROWSER']).name)
    if args.part in ('all','browser'):
        targets = ['webui/qa/test-'+s+'.mjs' for s in ('z-soft-limit','live-fullscreen','real-jog-console','ui-merge-live','scale-scan-nav','touch-knob','touch-knob-bridge')]
        item,log = run('browser.tap',[node,'--test','--test-reporter=tap','--test-concurrency=1',*targets])
        counts = {k:int(v) for k,v in re.findall(r'^# (tests|pass|fail|skipped|cancelled|todo) (\d+)',log,re.M)}
        require(len(counts)==6 and counts['pass']==counts['tests']>0 and sum(counts.values())==2*counts['pass'],'Incomplete Node run')
        item.update(counts,status='passed')
        save('run.json',record)
    if args.part in ('all','flow'):
        for mode in ('focus-first','legacy'):
            env['MCV_SIX_SCREENS'] = str(out/mode)
            item,log = run(mode+'.log',[node,'webui/qa/six-step.mjs']+(['--legacy'] if mode=='legacy' else []))
            item.update(status='passed')
            save('run.json',record)
require(all(sha((source/name).read_bytes())==h for name,h in files.items()),'Source changed during QA')
record.update(completed=datetime.now(timezone.utc).isoformat(),status='passed')
save('run.json',record)
print('PASS', args.part, digest)
