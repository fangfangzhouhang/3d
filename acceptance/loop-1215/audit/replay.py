"""Portable audit runner. Outputs JSON to stdout. --save also refreshes summary.json."""
import argparse
from contextlib import redirect_stdout
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
APP = HERE.parents[2] / "MicroCleaningVision"


def forbidden(*args, **kwargs):
    raise AssertionError("Physical device access disabled in offline audit")


class Results:
    def __init__(self):
        self.cases = {}

    def pytest_runtest_logreport(self, report):
        if report.when == "call" or not report.passed:
            case = self.cases.setdefault(report.nodeid.split("::")[-1], {})
            case["outcome"] = report.outcome
            case.update({k: v for k, v in report.user_properties if type(v) is int})


def run_python(temp):
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(APP), str(APP / "test")]
    os.environ.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", MCV_DATA_DIR=str(temp / "data"))
    for var in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS"):
        os.environ.pop(var, None)
    import serial
    import serial.tools.list_ports as ports
    import cv2

    serial.Serial.open = ports.comports = cv2.VideoCapture = forbidden
    if hasattr(ports, "list_ports_windows"):
        ports.list_ports_windows.comports = forbidden
    from demo.mv_camera import MindVisionFrames
    from microcleaning.control_system.serial import resource_lease
    MindVisionFrames.__init__ = forbidden
    resource_lease.DEFAULT_LOCK_DIR = temp / "locks"
    os.environ["MCV_ISOLATED_LOOP_AUDIT"] = "yes"

    import pytest
    results = Results()
    ini = temp / "pytest.ini"
    ini.write_text("[pytest]\n", encoding="utf8")
    with redirect_stdout(sys.stderr):
        code = pytest.main([
            "-q", "--tb=short", "-p", "no:cacheprovider", "-c", str(ini),
            "--confcutdir", str(HERE), "--basetemp", str(temp / "cases"),
            str(HERE / "checks.py"),
        ], plugins=[results])
    passed = sum(row["outcome"] == "passed" for row in results.cases.values())
    return {"passed": passed, "ok": code == 0 and len(results.cases) == passed == 33,
            "cases": results.cases}


def run_browser():
    proc = subprocess.run(["node", str(HERE / "screen.cjs")], cwd=APP,
                          stdout=subprocess.PIPE, encoding="utf8", timeout=90, check=True)
    sizes = [json.loads(line) for line in proc.stdout.splitlines() if line]
    return {"ok": [row["width"] for row in sizes] == [800, 1920], "sizes": sizes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", action="store_true", help="refresh audit/summary.json on success")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Audit requires Python assertions enabled")
    with tempfile.TemporaryDirectory(prefix="mcv-loop-audit-") as tmp:
        checked = run_python(Path(tmp))
    browser = run_browser()
    digest = {name: hashlib.sha256((HERE / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
              for name in ("replay.py", "checks.py", "screen.cjs")}
    report = dict(evidence="offline_only", physical_devices=False, synthetic_frames=True,
                  source_sha256_lf=digest, bridge=checked, browser=browser)
    content = json.dumps(report, indent=2, ensure_ascii=True) + "\n"
    print(content, end="")
    if not (checked["ok"] and browser["ok"]):
        return 1
    if args.save:
        (HERE / "summary.json").write_text(content, encoding="utf8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
