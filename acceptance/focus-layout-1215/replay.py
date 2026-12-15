"""Verify a delivery from Git and run isolated tests. No live device arguments."""
from argparse import ArgumentParser
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from xml.etree import ElementTree

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
APP = ROOT / "MicroCleaningVision"
BASE = "4d4bae31555ceaa540dc0451566ad62359694a12"
MANIFEST = "acceptance/focus-layout-1215/SHA256SUMS"


def git(*args, data=None):
    return sp.check_output(["git", "--no-optional-locks", *args], cwd=ROOT, input=data)


def hashes(index):
    ref = "" if index else "HEAD"
    compare = ["--cached", BASE] if index else [BASE, ref]
    names = sorted(set(git("diff", "--no-renames", "--name-only", "-z", *compare)
                       .decode().rstrip("\0").split("\0")) - {MANIFEST})
    request = "".join(ref + ":" + name + "\n" for name in names)
    data = git("cat-file", "--batch", data=request.encode())
    pos = 0
    lines = []
    for name in names:
        stop = data.index(b"\n", pos)
        _, kind, size = data[pos:stop].split()
        if kind != b"blob":
            raise ValueError(name)
        start = stop + 1
        end = start + int(size)
        lines.append(hashlib.sha256(data[start:end]).hexdigest() + "  " + name)
        pos = end + 1
    return lines


def verify(index):
    expected = git("show", ("" if index else "HEAD") + ":" + MANIFEST).decode().splitlines()
    actual = hashes(index)
    if actual != expected:
        raise SystemExit("Changed files or SHA-256 mismatch")
    if not index and git("status", "--porcelain", "-uno"):
        raise SystemExit("Tracked files differ from HEAD")
    print("Verified", len(actual), "Git blobs against", BASE, flush=True)


def python_tests(env, folder, part):
    groups = json.loads((HERE / "python-targets.json").read_bytes())
    capacity = "test/test_focus_stack_capacity.py"
    if part == "focus":
        groups = {"focus": ["-k", "focus", "test"]}
    elif part == "core":
        groups = {"core": ["test/test_focus_recovery.py", "test/test_focus_kiosk_robust.py", capacity]}
    else:
        groups["capacity"] = [capacity]
    runner = """
import sys, pytest
from pathlib import Path
from microcleaning.control_system.serial import resource_lease
resource_lease.DEFAULT_LOCK_DIR = Path(sys.argv[1]) / 'locks'
raise SystemExit(pytest.main(sys.argv[2:]))
"""
    for group, files in groups.items():
        root = folder / group
        root.mkdir()
        xml = root / "pytest.xml"
        cmd = [sys.executable, "-B", "-X", "utf8", "-c", runner, str(root), "-q", "--tb=short",
               "-p", "no:cacheprovider", "--junitxml=" + str(xml),
               "--basetemp=" + str(root / "pytest"), *files]
        sp.run(cmd, env=dict(env, MCV_DATA_DIR=str(root / "data")), cwd=APP, check=True)
        suite = ElementTree.parse(xml).find("testsuite")
        if (not suite.findall("testcase")
                or any(int(suite.get(key)) for key in ("skipped", "errors", "failures"))):
            raise SystemExit("Missing or incomplete test results: " + group)
        if group in ("focus", "capacity"):
            expected = json.loads((HERE / "capacity.json").read_bytes())["tests"][group]
        elif group == "core":
            continue
        else:
            expected = json.loads((HERE / "python.json").read_bytes())["groups"][group]["passed"]
        if len(suite.findall("testcase")) != expected:
            raise SystemExit("Test selection differs from the delivery: " + group)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--index", action="store_true", help="only verify the staged Git snapshot")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--part", choices=("all", "python", "ui", "audit", "core", "focus"), default="all")
    args = parser.parse_args()
    verify(args.index)
    if args.verify_only or args.index:
        return
    folder = Path(tempfile.mkdtemp(prefix="mcv-focus-review-"))
    print("Offline evidence", folder, flush=True)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1",
               PYTHONPATH=str(HERE.parent / "power-focus-1214"), MCV_QA_PYTHON=sys.executable,
               PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", MCV_DATA_DIR=str(folder / "data"))
    for name in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONOPTIMIZE"):
        env.pop(name, None)
    env.setdefault("MCV_PLAYWRIGHT_PATH", str(APP / "node_modules/playwright"))
    py = [sys.executable, "-B", "-X", "utf8"]
    guard = ("import serial, serial.tools.list_ports as ports, sitecustomize as g; "
             "assert serial.Serial.open is g.blocked and ports.comports is g.empty")
    sp.run([*py, "-c", guard], cwd=APP, env=env, check=True)
    if args.part in ("all", "python", "core", "focus"):
        python_tests(env, folder, args.part)
    if args.part in ("all", "ui"):
        sp.run(["pwsh", "-NoProfile", "-File", str(HERE / "ui/replay.ps1"),
                "-Out", str(folder / "ui")],
               cwd=ROOT, env=env, check=True)
        # Verify index matches HEAD before using the old runner's extraction-only option.
        if git("diff", "--cached", "--name-only", "HEAD"):
            raise SystemExit("Index differs from HEAD")
        sp.run([*py, str(HERE.parent / "power-focus-1214/replay.py"), "--index",
                "--part", "browser", "--output", str(folder / "controls")],
               cwd=ROOT, env=env, check=True)
    if args.part in ("all", "audit"):
        sp.run([*py, str(HERE / "explain_6032.py")], env=env, cwd=ROOT, check=True)
        output = folder / "candidate.json"
        sp.run([*py, str(HERE / "audit/robust_replay.py"), "--repo", str(ROOT),
                "--expect-head", git("rev-parse", "HEAD").decode().strip(), "--out", str(output)],
               cwd=ROOT, env=env, check=True)
        expected = json.loads((HERE / "audit/candidate.json").read_bytes())
        observed = json.loads(output.read_bytes())
        if (observed["hardware"] or not observed["serial_guard_checked"]
                or observed["cases"] != expected["cases"] or len(observed["rows"]) != 48):
            raise SystemExit("Unexpected review setup")
        for row, prior in zip(observed["rows"], expected["rows"], strict=True):
            if (row["failed_checks"] or row["jogs_after_event"]
                    or any(row[key] != prior[key] for key in (
                        "id", "outcome", "status", "reason", "relative_end_um", "final_recapture",
                        "travel_um", "landing_error_um"))):
                raise SystemExit("Changed review result: " + row["id"])
        print("Reproduced 48 cases including 2 unresolved distant peaks.", flush=True)
        sp.run([*py, str(HERE / "audit/bridge/bridge_counterexamples.py"),
                "--repo", str(ROOT), "--output", str(folder / "bridge.json")],
               env=env, cwd=ROOT, check=True)
    print("Offline checks completed", args.part, flush=True)


if __name__ == "__main__":
    main()
