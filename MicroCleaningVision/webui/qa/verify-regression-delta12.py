"""Run Delta 12's single full suite and compare it with the fixed 886-test Delta 11 baseline."""
from __future__ import annotations
import datetime as dt
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

QA = Path(__file__).resolve().parent
PROJECT = QA.parents[1]
ROOT = PROJECT.parent
DOCS = PROJECT / "webui" / "docs"
EVIDENCE = ROOT.parent / "delta12-evidence"
BASELINE = DOCS / "test-comparison-delta11.json"
BASE = "8c1c1e09f883fba4aed7699760655c838ea0076c"
PYTHON = os.environ.get("MCV_QA_PYTHON", str(ROOT.parent / "wt-web-kiosk/MicroCleaningVision/.venv/Scripts/python.exe"))


def load_baseline():
    value = json.loads(BASELINE.read_text(encoding="utf-8"))
    history = value.get("historicalInventory", {})
    ids = history.get("test_ids")
    expected = value.get("baseline", {})
    if history.get("count") != 886 or not isinstance(ids, list) or len(ids) != 886:
        raise RuntimeError("Delta 11 comparison does not contain the fixed 886-test inventory")
    if (expected.get("tests"), expected.get("failures"), expected.get("errors"), expected.get("skipped")) != (886, 6, 1, 0):
        raise RuntimeError("Delta 11 baseline is not the required 886 / 6F / 1E / 0S")
    return value, ids, sorted(expected["failureSet"])


def parse_output(raw: bytes) -> dict:
    # Reuse Delta 11's tested unittest summary/failure-ID parser without importing its runner.
    source = DOCS / "verify-regression-delta11.py"
    spec = importlib.util.spec_from_file_location("delta11_parser", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.parse(raw)


def flatten(suite):
    result = []
    for item in suite:
        result.extend(flatten(item) if isinstance(item, unittest.TestSuite) else [item.id()])
    return result


def inventory(env):
    code = ("import os,sys,unittest;sys.path.insert(0,os.getcwd());"
            "l=unittest.TestLoader();s=l.discover('test',pattern='test*.py');"
            "f=lambda x:sum((f(y) if isinstance(y,unittest.TestSuite) else [y.id()] for y in x),[]);"
            "import json;print(json.dumps({'ids':f(s),'errors':l.errors}))")
    return json.loads(subprocess.check_output([PYTHON, "-B", "-c", code], cwd=PROJECT, env=env, stderr=subprocess.STDOUT))


def source_hashes():
    paths = [PROJECT / "demo" / "web_bridge.py", PROJECT / "demo" / "jog_panel.py",
             PROJECT / "demo" / "manual_jog.py", PROJECT / "demo" / "run_package.py",
             PROJECT / "tools" / "dataset_pull.py"]
    paths += [p for p in (PROJECT / "webui").iterdir() if p.suffix in {".js", ".css", ".html"}]
    return {p.relative_to(PROJECT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}


def main():
    if not Path(PYTHON).is_file():
        raise RuntimeError(f"QA Python interpreter missing: {PYTHON}")
    baseline, expected_ids, expected_failures = load_baseline()
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    lock_path = EVIDENCE / "verify-regression-delta12.lock"
    with lock_path.open("a+b") as lock:
        if lock.tell() == 0:
            lock.write(b"0"); lock.flush()
        import msvcrt
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise RuntimeError("Another Delta 12 full-suite run is active") from error
        env = dict(os.environ, PYTHONUTF8="1")
        runtime = EVIDENCE / "runtime-regression-data"
        runtime.mkdir(parents=True, exist_ok=True)
        env["MCV_DATA_DIR"] = str(runtime)
        found = inventory(env)
        if found["errors"] or found["ids"] != expected_ids:
            raise RuntimeError("The discovered 886-test inventory differs from Delta 11 baseline: " +
                               json.dumps({"count": len(found["ids"]), "loaderErrors": found["errors"]}, ensure_ascii=False))
        stamp = dt.datetime.now().astimezone().strftime("%Y%m%d-%H%M%S-%f")
        run = EVIDENCE / f"full-delta12-{stamp}"
        run.mkdir()
        before = source_hashes()
        command = [PYTHON, "-B", "-m", "unittest", "discover", "-s", "test", "-p", "test*.py", "-v"]
        (run / "command.json").write_text(json.dumps({"command": command, "cwd": str(PROJECT), "baseCommit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()}, indent=2)+"\n", encoding="utf-8")
        start = time.monotonic()
        with (run / "stdout.log").open("wb") as out, (run / "stderr.log").open("wb") as err:
            completed = subprocess.run(command, cwd=PROJECT, env=env, stdout=out, stderr=err)
        elapsed = time.monotonic() - start
        stdout, stderr = tuple((run / name).read_bytes() for name in ("stdout.log", "stderr.log"))
        combined = stdout + stderr
        (run / "combined.log").write_bytes(combined)
        parsed = parse_output(combined)
        after = source_hashes()
        added = sorted(set(parsed["failureSet"]) - set(expected_failures))
        removed = sorted(set(expected_failures) - set(parsed["failureSet"]))
        stable = before == after
        result = {"status": "COMPLETE_BASELINE_FAILURES_REPORTED" if stable else "SOURCE_CHANGED_DURING_RUN",
                  "baseCommit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                  "branch": subprocess.check_output(["git", "branch", "--show-current"], cwd=ROOT, text=True).strip(),
                  "command": command, "cwd": str(PROJECT), "exitCode": completed.returncode, "wallSeconds": elapsed,
                  "tests": parsed["tests"], "failures": parsed["failures"], "errors": parsed["errors"], "skipped": parsed["skipped"],
                  "failureSet": parsed["failureSet"], "inventoryCount": len(found["ids"]), "inventoryMatchesDelta11": True,
                  "sourceIntegrity": {"unchanged": stable, "before": before, "after": after}, "directory": str(run),
                  "baseline": {"tests": 886, "failures": 6, "errors": 1, "skipped": 0, "failureSet": expected_failures,
                               "report": str(BASELINE), "baseEvidenceCommit": baseline.get("baseCommit")},
                  "comparison": {"addedFailures": added, "removedFailures": removed,
                                 "failureSetIdentical": not added and not removed, "fullSuitePass": False},
                  "logs": {name: {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                           for name, data in (("stdout.log", stdout), ("stderr.log", stderr), ("combined.log", combined))}}
        (run / "results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        (EVIDENCE / "test-comparison-delta12.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        print(json.dumps({"status": result["status"], "tests": result["tests"], "failures": result["failures"],
                          "errors": result["errors"], "skipped": result["skipped"], "addedFailures": added,
                          "removedFailures": removed, "report": str(EVIDENCE / "test-comparison-delta12.json")}, ensure_ascii=False))
        return 0 if stable and parsed["tests"] == 886 and parsed["skipped"] == 0 and not added else 2


def compare(run: Path) -> int:
    baseline, expected_ids, expected_failures = load_baseline()
    run = run.resolve()
    record = json.loads((run / "results.json").read_text(encoding="utf-8"))
    stdout, stderr = tuple((run / name).read_bytes() for name in ("stdout.log", "stderr.log"))
    streams = {"stdout.log": stdout, "stderr.log": stderr, "combined.log": stdout + stderr}
    for name, data in streams.items():
        expected = record.get("logs", {}).get(name, {})
        actual = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        if actual != expected:
            raise RuntimeError(f"Retained raw log does not match results.json: {name}")
    parsed = parse_output(streams["combined.log"])
    current = source_hashes()
    before = record["sourceIntegrity"]["before"]
    after = record["sourceIntegrity"]["after"]
    if record.get("inventoryCount") != 886:
        raise RuntimeError("Retained run does not have the fixed 886-test inventory")
    if not record.get("inventoryMatchesDelta11"):
        raise RuntimeError("Retained run inventory differs from the Delta 11 inventory")
    if not record.get("sourceIntegrity", {}).get("unchanged") or before != after or after != current:
        raise RuntimeError("Production source hashes changed during or after the retained run")
    added = sorted(set(parsed["failureSet"]) - set(expected_failures))
    removed = sorted(set(expected_failures) - set(parsed["failureSet"]))
    report = {
        "baseCommit": record["baseCommit"], "branch": record["branch"],
        "baseline": {"tests": 886, "failures": 6, "errors": 1, "skipped": 0,
                     "failureSet": expected_failures, "report": str(BASELINE),
                     "baseEvidenceCommit": baseline.get("baseCommit")},
        "final": {"tests": parsed["tests"], "failures": parsed["failures"],
                  "errors": parsed["errors"], "skipped": parsed["skipped"],
                  "seconds": parsed["reportedSeconds"], "wallSeconds": record["wallSeconds"],
                  "exitCode": record["exitCode"],
                  "failureSet": parsed["failureSet"], "directory": str(run),
                  "rawLogs": {name: {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "file": name}
                              for name, data in streams.items()},
                  "sourceIntegrity": record["sourceIntegrity"]},
        "historicalInventory": {"count": 886, "identicalToDelta11": True, "test_ids": expected_ids},
        "comparison": {"failureSetIdentical": not added and not removed,
                       "addedFailures": added, "removedFailures": removed,
                       "noNewFailures": not added, "fullSuitePass": False},
        "conclusion": "NO_NEW_FAILURES; the baseline had 6 failures and 1 error; this run had "
                      f"{parsed['failures']} failure(s) and {parsed['errors']} error(s). "
                      f"{len(removed)} baseline failures were absent; the full suite is not a pass.",
    }
    target = EVIDENCE / "test-comparison-delta12.json"
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "NO_NEW_FAILURES", "tests": parsed["tests"],
                      "failures": parsed["failures"], "errors": parsed["errors"],
                      "skipped": parsed["skipped"], "addedFailures": added,
                      "removedFailures": removed, "fullSuitePass": False,
                      "report": str(target)}, ensure_ascii=False))
    return 0 if parsed["tests"] == 886 and parsed["skipped"] == 0 and not added else 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path,
                        help="Re-parse a retained full-delta12 run; does not execute tests")
    arguments = parser.parse_args()
    raise SystemExit(compare(arguments.compare) if arguments.compare else main())
