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
BASE = "31b454be70e52b61bb4de90e4b07102e1b676f7a"
MANIFEST = "acceptance/loop-1215/SHA256SUMS"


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


def python_tests(env, folder, core):
    groups = json.loads((HERE / "python-targets.json").read_bytes())
    if core:
        groups = {"core": ["test/test_loop_integration.py", "test/test_kiosk_exit_loop.py"]}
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


def release_checks(env, folder):
    """Repeat the second independent review without an application or field data directory."""
    pypath = os.pathsep.join([env["PYTHONPATH"], str(APP), str(APP / "test")])
    runner = """
import sys, pytest
from pathlib import Path
from microcleaning.control_system.serial import resource_lease
resource_lease.DEFAULT_LOCK_DIR = Path.cwd() / 'isolated-review-locks'
raise SystemExit(pytest.main(sys.argv[1:]))
"""
    xml = folder / "review.xml"
    target = HERE / "audit/release_checks.py"
    sp.run([sys.executable, "-B", "-X", "utf8", "-c", runner, "-q", "-W", "error",
            "-p", "no:cacheprovider", "--tb=short", "--confcutdir=" + str(target.parent),
            "--basetemp=" + str(folder / "release"), "--junitxml=" + str(xml), str(target)],
           cwd=folder, env=dict(env, PYTHONPATH=pypath, MCV_DATA_DIR=str(folder / "review-data")),
           check=True)
    suite = ElementTree.parse(xml).find("testsuite")
    if (len(suite.findall("testcase")) != 8
            or any(int(suite.get(key)) for key in ("failures", "errors", "skipped"))):
        raise SystemExit("Incomplete second independent review")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--index", action="store_true", help="only verify the staged Git snapshot")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--part", choices=("all", "python", "ui", "audit", "core"), default="all")
    args = parser.parse_args()
    verify(args.index)
    if args.verify_only or args.index:
        return
    folder = Path(tempfile.mkdtemp(prefix="mcv-loop-review-"))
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
    if args.part in ("all", "python", "core"):
        python_tests(env, folder, args.part == "core")
    if args.part in ("all", "ui"):
        sp.run(["pwsh", "-NoProfile", "-File", str(HERE / "ui/replay.ps1")],
               cwd=ROOT, env=env, check=True)
        # Verify index matches HEAD before using the old runner's extraction-only option.
        if git("diff", "--cached", "--name-only", "HEAD"):
            raise SystemExit("Index differs from HEAD")
        sp.run([*py, str(HERE.parent / "power-focus-1214/replay.py"), "--index",
                "--part", "browser", "--output", str(folder / "controls")],
               cwd=ROOT, env=env, check=True)
    if args.part in ("all", "audit"):
        with (folder / "audit.json").open("w", encoding="utf8") as out:
            sp.run([*py, str(HERE / "audit/replay.py")], cwd=ROOT, env=env, check=True, stdout=out)
        release_checks(env, folder)
    print("Offline checks completed", args.part, flush=True)


if __name__ == "__main__":
    main()
