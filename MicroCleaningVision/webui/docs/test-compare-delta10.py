"""Delta 10 same-collection full regression and evidence comparison (Mock only).

--full runs the changed suite, never the accepted pre-change baseline.
The default comparison is generated before the sole delivery commit.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time

DOCS = Path(__file__).resolve().parent
PROJECT = DOCS.parents[1]
ROOT = PROJECT.parent
EXTERNAL = ROOT.parent / "delta10-evidence"
BASE = "180ee22819ac50a568213d95d0322efc99a2fb1e"
PYTHON = os.environ.get("MCV_QA_PYTHON", str(ROOT.parent / "wt-web-kiosk/MicroCleaningVision/.venv/Scripts/python.exe"))
ENV = dict(os.environ, PYTHONUTF8="1")

def sha(data):
    return hashlib.sha256(data).hexdigest()

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")

def sources():
    paths = [PROJECT/"demo/web_bridge.py", PROJECT/"demo/jog_panel.py", PROJECT/"demo/manual_jog.py"]
    paths += sorted(path for path in (PROJECT/"webui").iterdir() if path.suffix in (".js", ".css", ".html"))
    return {path.relative_to(PROJECT).as_posix(): sha(path.read_bytes()) for path in paths}

def inventory():
    code = "import os,sys,json,unittest;sys.path.insert(0,os.getcwd());l=unittest.TestLoader();s=l.discover('test',pattern='test*.py');f=lambda s:sum((f(t) if isinstance(t,unittest.TestSuite) else [t.id()] for t in s),[]);print(json.dumps(dict(cwd=os.getcwd(),test_ids=f(s),errors=l.errors)))"
    return json.loads(subprocess.check_output([PYTHON,"-B","-c",code], cwd=PROJECT, env=ENV))

def parse(data):
    log = data.decode("utf-8").replace("\r", "")
    ran = re.findall(r"^Ran (\d+) tests in ([\d.]+)s$", log, re.M)
    summary = re.findall(r"^(FAILED \([^\n]+\)|OK)\s*$", log, re.M)
    if not ran or not summary:
        raise ValueError("INCOMPLETE: full suite has no complete unittest summary")
    counts = {key:int((re.search(key+r"=(\d+)",summary[-1]) or [None,"0"])[1]) for key in ("failures","errors","skipped")}
    lines = log.split("\n")
    failures = []
    for i,line in enumerate(lines):
        if re.match(r"^(FAIL|ERROR): ",line):
            title = line
            for continuation in lines[i+1:]:
                if re.match(r"^-{20,}",continuation): break
                title += " "+continuation
            failures.append(re.sub(r"\s+"," ",title).strip())
    assert len(failures) == counts["failures"]+counts["errors"]
    return dict(tests=int(ran[-1][0]),seconds=float(ran[-1][1]),summary=summary[-1],failureSet=sorted(failures),**counts)

def run_full():
    ids = inventory()
    original = read(EXTERNAL/"baseline-inventory.json")
    assert ids["errors"] == [] and ids["test_ids"] == original["test_ids"] and len(ids["test_ids"]) == 886
    before = sources()
    directory = EXTERNAL/("full-"+time.strftime("%Y%m%d-%H%M%S"))
    directory.mkdir()
    command = [PYTHON,"-B","-m","unittest","discover","-s","test","-p","test*.py","-v"]
    print(json.dumps(dict(status="RUNNING_CHANGED_SUITE",command=command,cwd=str(PROJECT),directory=str(directory))),flush=True)
    started = time.monotonic()
    process = subprocess.run(command,cwd=PROJECT,env=ENV,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    streams = {"stdout.log":process.stdout,"stderr.log":process.stderr,"combined.log":process.stdout+process.stderr}
    for name,data in streams.items(): (directory/name).write_bytes(data)
    record = dict(command=command,cwd=str(PROJECT),exitCode=process.returncode,wallSeconds=time.monotonic()-started,
        sourceFiles=before,inventory=ids,directory=str(directory),capture="separate stdout/stderr PIPE; raw UTF-8 bytes; PYTHONUTF8=1",
        logs={name:dict(sha256=sha(data),bytes=len(data)) for name,data in streams.items()})
    try: record.update(parse(streams["combined.log"]))
    except ValueError as error: record.update(status="INCOMPLETE",reason=str(error))
    save(directory/"results.json",record)
    assert sources() == before, "Product sources changed during full suite"
    if record.get("status") == "INCOMPLETE":
        print(json.dumps(record));return 2
    assert record["tests"] == 886
    baseline = read(EXTERNAL/"baseline-results.json")
    record["addedFailures"] = sorted(set(record["failureSet"])-set(baseline["failureSet"]))
    record["removedFailures"] = sorted(set(baseline["failureSet"])-set(record["failureSet"]))
    save(directory/"results.json",record)
    save(EXTERNAL/"final-results.json",record)
    (DOCS/"full-tests-delta10-final.log").write_bytes(streams["combined.log"])
    assert record["addedFailures"] == record["removedFailures"] == []
    print(json.dumps({key:record[key] for key in ("tests","seconds","failures","errors","addedFailures","removedFailures")}),flush=True)
    return 0

def compare():
    baseline, final = read(EXTERNAL/"baseline-results.json"),read(EXTERNAL/"final-results.json")
    original = read(EXTERNAL/"baseline-inventory.json")
    assert final["inventory"]["test_ids"] == original["test_ids"] == inventory()["test_ids"]
    assert len(original["test_ids"]) == baseline["tests"] == final["tests"] == 886
    assert baseline["failureSet"] == final["failureSet"] and final["addedFailures"] == final["removedFailures"] == []
    assert sources() == final["sourceFiles"]
    assert sha((DOCS/"full-tests-delta10-final.log").read_bytes()) == final["logs"]["combined.log"]["sha256"]
    checks = {key:read(EXTERNAL/name) for key,name in dict(components="components-delta10.json",related_python="related-python-final.json",interface="interface-delta10.json",
        interaction="interaction-delta10.json",touch="touch-scroll-audit-delta10.json",pixels="pixel-comparison-delta10.json").items()}
    assert all(value["status"] == "PASS" for value in checks.values()), {key:value["status"] for key,value in checks.items()}
    for name,value in checks.items():
        captured = value.get("sourceIntegrity",{}).get("after") or value.get("sourcesBefore") or value.get("sourceFiles",{})
        required = {path:digest for path,digest in sources().items() if name != "interface" or path in ("demo/web_bridge.py","webui/app.js")}
        assert all(captured.get(path) == digest for path,digest in required.items()), "Evidence source mismatch: "+name
        if name == "interface":
            for path in ("webui/docs/interface-delta10.md","webui/docs/test_interface_delta10.py"):
                assert captured[path] == sha((PROJECT/path).read_bytes()), "Contract/schema changed after validation: "+path
    pixels = checks["pixels"]
    assert pixels["channelTolerance"] == 0 and all(pair["changedPixels"] == 0 for pair in pixels["pairs"])
    assert pixels["captureValidation"]["captures"] and all(item["uniqueRGB"] >= 32 and item["nonGrayPixels"] >= 100 for item in pixels["captureValidation"]["captures"])
    for item in pixels["newBaselines"]:
        assert sha(Path(item["file"]).read_bytes()) == item["sha256"]
    manifest = read(EXTERNAL/"baseline-source.json")["files"]
    controls = read(EXTERNAL/"controls-delta10.json")
    assert controls["status"] == "PASS" and controls["matches"] == []
    assert all(view["retiredControlCount"] == 0 for view in checks["touch"]["views"])
    allowed = lambda path:path.startswith("MicroCleaningVision/webui/") or path == "MicroCleaningVision/demo/web_bridge.py"
    protected = [path for path,h in manifest.items() if not allowed(path)]
    assert all(sha((ROOT/path).read_bytes()) == manifest[path] for path in protected)
    revised_docs = {"acceptance.md","test-components-delta6.mjs","test-components-delta8.mjs","test-components-delta9.mjs","test-bench-components-delta8.mjs",
        "test-slide-align-delta9.mjs","test-slide-align-delta91.mjs","test-touch-scroll-delta9.mjs","test-touch-scroll-delta91.mjs","test-treatment-delta8.mjs"}
    old_evidence = [path for path in manifest if path.startswith("MicroCleaningVision/webui/docs/") and Path(path).name not in revised_docs]
    assert all(sha((ROOT/path).read_bytes()) == manifest[path] for path in old_evidence), "Historical evidence was overwritten"
    changed = subprocess.check_output(["git","-c","core.quotepath=false","status","--porcelain","-uall"],cwd=ROOT).decode("utf-8").splitlines()
    assert all(allowed(line[3:]) for line in changed), changed
    record = dict(baseCommit=BASE,branch="feat/web-kiosk-ui-delta10",baseline=baseline,final=final,
        addedFailures=[],removedFailures=[],inventory=dict(count=886,identical=True,missingTests=[],addedTests=[],test_ids=original["test_ids"]),
        checks=checks,controls=controls,formalEvidence=read(EXTERNAL/"formal-evidence-delta10.json"),
        scope=dict(protectedFiles=len(protected),unchanged=True,historicalEvidenceFiles=len(old_evidence),historicalEvidenceUnchanged=True),sourceFiles=sources(),
        acceptance="PASS",evidence="synthetic_ui_scenario",physical_effect_verified=False,
        baselinePolicy="First complete 886/6F+1E run accepted by user's continuation ruling; two native-crash retries remain INCOMPLETE, not global PASS.",
        wholeMachineReboot="NOT_PERFORMED",hardwareAcceptance="NOT_PERFORMED")
    save(DOCS/"test-comparison-delta10.json",record)
    print(json.dumps(dict(status="PASS",tests=886,addedFailures=[],removedFailures=[],protectedFiles=len(protected))))

if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full",action="store_true")
    args=parser.parse_args()
    EXTERNAL.mkdir(exist_ok=True)
    if args.full: sys.exit(run_full())
    compare()
