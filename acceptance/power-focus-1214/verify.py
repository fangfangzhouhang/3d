"""Verify the committed delivery and the one paired HEX/AXF. Never accesses hardware."""
import hashlib
import json
import re
from io import BytesIO
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

BASE = Path(__file__).resolve().parent
REPO = BASE.parents[1]
PREFIX = BASE.relative_to(REPO).as_posix() + "/"
FW = "MicroCleaningVision/firmware/"
QUERIES = {}
if sys.argv[1:] not in ([], ['--index']):
    raise SystemExit('usage: verify.py [--index]')
STAGED = '--index' in sys.argv
TREE = '' if STAGED else 'HEAD'
ANCHOR = 'fee6c5640b15300e0282ed507fa43ebb9b9d968a'
EXPECTED_HEX = 'c137d492a60bf147c1c752dae813fed95491759315eb9826b2cd4a754cad5d8c'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def blobs(files):
    paths = list(dict.fromkeys(files))
    if not paths:
        return
    spec = "".join(f"{TREE}:{name}\n" for name in paths).encode()
    out = BytesIO(subprocess.check_output(["git", "cat-file", "--batch"], cwd=REPO, input=spec))
    for name in paths:
        row = out.readline().split()
        if len(row) != 3 or row[1] != b"blob":
            raise SystemExit(f"Missing Git blob {name}")
        QUERIES[name] = out.read(int(row[2]))
        if out.read(1) != b"\n":
            raise SystemExit("Git stream ended unexpectedly")


def manifest(data):
    for line in data.decode("utf-8-sig").splitlines():
        yield line.split("  ", 1)


def require(ok, reason):
    if not ok:
        raise SystemExit(reason)


blobs([PREFIX + "SHA256SUMS"])
listed = list(manifest(QUERIES[PREFIX + "SHA256SUMS"]))
unique = {p for _, p in listed}
require(len(unique) == len(listed) > 0, 'Empty or duplicate manifest')
require(all(re.fullmatch('[a-f0-9]{64}', h) for h, _ in listed), 'Invalid hash format')
diff = ['git', '--no-optional-locks', 'diff', '--no-renames', '--name-only', '-z']
diff += ['--cached', ANCHOR] if STAGED else [ANCHOR, TREE]
paths = set(subprocess.check_output(diff, cwd=REPO).decode().strip(chr(0)).split(chr(0)))
require(paths == unique | {PREFIX + 'SHA256SUMS'}, 'Manifest scope differs from git diff: ' + str(paths ^ (unique | {PREFIX + 'SHA256SUMS'})))
blobs(p for _, p in listed)
for expected, name in listed:
    require(sha(QUERIES[name]) == expected, "Git digest mismatch " + name)
print("Verified", TREE or 'index', "changed files excluding SHA256SUMS", len(listed))
source = json.loads(QUERIES[PREFIX + 'logs/inputs.json'])
inputs = source['files']
identity = sha(json.dumps(inputs,sort_keys=True,separators=(',',':')).encode())
require(identity == source['source_sha256'], 'Invalid acceptance input manifest')
blobs('MicroCleaningVision/' + n for n in inputs if 'MicroCleaningVision/' + n not in QUERIES)
for name, expected in inputs.items():
    require(sha(QUERIES['MicroCleaningVision/' + name]) == expected, 'Untested input ' + name)
for group in ('python', 'browser', 'flow', 'precision'):
    path = PREFIX + 'logs/' + group + '/'
    run = json.loads(QUERIES[path + 'run.json'])
    require(run['part'] == group and run['status'] == 'passed' and run['source_sha256'] == identity, 'Wrong evidence ' + group)
    require(run['guard_sha256'] == sha(QUERIES[PREFIX + 'sitecustomize.py']), 'Guard mismatch')
    for item in run['runs']:
        require(item['exit_code']==0 and item['status']=='passed' and item['sha256']==sha(QUERIES[path + item['name']]), 'Incomplete log ' + item['name'])
independent=PREFIX+'audit/independent/'
audit_manifest=list(manifest(QUERIES[independent+'SHA256SUMS']))
require(len(audit_manifest)==39 and {independent+n for _,n in audit_manifest}=={n for n in unique if n.startswith(independent) and n!=independent+'SHA256SUMS'}, 'Incomplete independent archive')
for digest, name in audit_manifest:
    require(sha(QUERIES[independent+name])==digest,'Independent review mismatch '+name)
verdict=json.loads(QUERIES[independent+'round2/out/verdict.json'])
require(verdict['passed'] and all(verdict['checks'].values()) and verdict['bridge_sha256']=='139eb3492f4ad29807277e7bca84676cf311eb560a3a8b1270a9824cf72440db', 'Independent acceptance missing or stale')
require(verdict['input_sha256']==sha(QUERIES[independent+'round2/out/production.json']), 'Audit snapshot mismatch')
require(json.loads(QUERIES[independent+'proof/out/verdict.json'])==verdict, 'Independent replay differs')
# The unchanged original independent archive covers the pre-distance integration.
# Recheck the same probes on the final production snapshot and bind it to the UI audit.
current = PREFIX+'audit/current/'
final = json.loads(QUERIES[current+'verdict.json'])
prod = json.loads(QUERIES[current+'production.json'])
require(final['passed'] and final['checks']==verdict['checks'] and final['counts']==verdict['counts']
        and final['bridge_sha256']==inputs['demo/web_bridge.py']==prod['demo/web_bridge.py']
        and final['input_sha256']==sha(QUERIES[current+'production.json']), 'Current integration audit missing or stale')
require(len(prod)==299, 'Incomplete production snapshot')
blobs('MicroCleaningVision/'+p for p in prod if 'MicroCleaningVision/'+p not in QUERIES)
for path, expected in prod.items():
    raw=QUERIES['MicroCleaningVision/'+path]
    lf=raw.replace(b'\r\n', b'\n')
    require(expected in {sha(raw),sha(lf),sha(lf.replace(b'\n', b'\r\n'))},'Unreviewed production source '+path)
distance = PREFIX+'audit/distance/'
checksums = list(manifest(QUERIES[distance+'SHA256SUMS']))
require(len(checksums)==26 and {distance+n for _,n in checksums}==
        {n for n in unique if n.startswith(distance) and n!=distance+'SHA256SUMS'}, 'Incomplete distance audit')
for digest, name in checksums:
    require(sha(QUERIES[distance+name])==digest, 'Distance audit mismatch '+name)
review=distance+'round2/out/'
detail=json.loads(QUERIES[review+'verdict.json'])
races=json.loads(QUERIES[review+'races.json'])['rows']
require(detail['passed'] and all(detail['checks'].values()) and detail['input_sha256']==final['input_sha256']
        and QUERIES[review+'production.json']==QUERIES[current+'production.json']
        and detail['browser_passed']==detail['browser_total']==36
        and len(detail['precision'])==6 and all(row['passed'] for row in detail['precision'])
        and len(races)==8 and all(row['pass'] for row in races),'Missing or stale distance checks')
report=json.loads(QUERIES[PREFIX+'result.json'])
require(report['source_sha256']==identity and report['independent']==final
        and report['manual_distance']['mechanical_measurement']=='NOT_PERFORMED', 'Release summary mismatch')
print('Verified current production and independent distance audit',final['input_sha256'])
for key, count in [('races',7),('upper',3)]:
    rows=json.loads(QUERIES[PREFIX+'audit/recheck/'+key+'.json'])
    require(len(rows)==count and all(x['passed'] is True for x in rows), 'Missing counterexample '+key)
print('Independent archive and repeat verdict verified')
from inventory import inventory
require(inventory(STAGED) == json.loads(QUERIES[PREFIX+'changes.json']), 'Change inventory mismatch')
print('Verified offline inputs', len(inputs), identity)
folder = PREFIX + "firmware/"
all_inputs = []
for name, prefix in [("host-input-sha256.txt", FW),
                     ("keil-power/input-sha256.txt", FW + "STM32F407ZGT6/")]:
    entries = list(manifest(QUERIES[folder + name]))
    require(len(entries) == (312 if name.startswith('host') else 136), 'Incomplete firmware input list')
    all_inputs.extend((expected, prefix + path) for expected, path in entries)
    print(name, len(entries))
blobs(name for _, name in all_inputs if name not in QUERIES)
for expected, name in all_inputs:
    raw = QUERIES[name]
    lf = raw.replace(b"\r\n", b"\n")
    require(expected in {sha(raw), sha(lf), sha(lf.replace(b"\n", b"\r\n"))},
            "Build input mismatch after line ending check " + name)
archives = [p for _, p in listed if p.startswith(folder) and p.endswith(".zip")]
require(len(archives) == 1, "Expected exactly one firmware package")
require(sha(QUERIES[archives[0]]) == 'a778f2bbf7ced7eeaa20d267ca8e241c513742338a52e575c9bd9b7db1fdd542','Not the approved firmware package')
with tempfile.TemporaryDirectory() as td:
    out = Path(td)
    with ZipFile(BytesIO(QUERIES[archives[0]])) as z:
        names = ["keil-power/MicroCleaningVision_F407_Stage332A." + ext for ext in ("hex", "axf")]
        require(sorted(z.namelist()) == sorted(names), "Unexpected archive contents")
        for name in names:
            dest = out / name
            dest.parent.mkdir(exist_ok=True)
            dest.write_bytes(z.read(name))
    require(sha((out/names[0]).read_bytes())==EXPECTED_HEX,'Unexpected HEX')
    for expected, name in manifest(QUERIES[folder + "evidence-power-sha256.txt"]):
        data = (out / name).read_bytes() if name in names else QUERIES[folder + name]
        require(sha(data) == expected, "Firmware digest mismatch " + name)
    check = out / "check-hex.py"
    check.write_bytes(QUERIES[folder + "check-hex.py"])
    subprocess.run([sys.executable, "-I", "-B", str(check), str(out / "keil-power")], check=True)
print("Verified original build inputs, archive checksums and loaded bytes. No device access.")
