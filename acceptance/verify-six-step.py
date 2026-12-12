"""Offline six-step acceptance. See README-six-step.md. No device discovery."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from xml.etree import ElementTree

HERE = Path(__file__).resolve().parent
BASELINE_SHA = "d60a25d3c0b8fc661b66c4a1499b32f38704c7835d4764ce4896e5978ca63a13"
PY = sys.executable

# Inherited by pytest, its Python subprocesses and all Python browser fixtures.
GUARD = """
import sys
try:
    import serial, serial.tools.list_ports
    def blocked(*args, **kwargs):
        raise AssertionError("Physical serial access disabled for offline acceptance")
    def empty(*args, **kwargs):
        return []
    serial.Serial.open = blocked
    serial.tools.list_ports.comports = empty
except Exception as error:
    sys.exit("Serial guard failed: " + str(error))
"""
PROBE = """
import sys, sitecustomize, serial, serial.tools.list_ports
if (serial.Serial.open is not sitecustomize.blocked or
        serial.tools.list_ports.comports is not sitecustomize.empty or not __debug__):
    sys.exit("Serial guard or Python assertions disabled")
import cv2, pytest, PIL, numpy, matplotlib
if int(pytest.__version__.split('.')[0]) < 9:
    sys.exit("pytest >= 9 required for subtest counts")
print("Python", sys.version.split()[0])
for module in (pytest, serial, cv2, PIL, numpy, matplotlib):
    print(module.__name__, module.__version__)
"""


def baseline():
    data = HERE.joinpath("baseline-b748f3d.txt").read_text(encoding="utf-8")
    names = set(data.splitlines())
    if len(names) != 974 or hashlib.sha256(data.encode()).hexdigest() != BASELINE_SHA:
        raise ValueError("b748f3d identity list missing or changed")
    return names


def check_junit(path, required=(), minimum=(1, 0)):
    suite, = ElementTree.parse(path).findall("testsuite")
    names = [t.attrib["classname"] + "::" + t.attrib["name"] for t in suite.findall("testcase")]
    subtests = int(suite.attrib["tests"]) - len(names)
    if any(int(suite.attrib[key]) for key in ("failures", "errors", "skipped")):
        raise ValueError("Failed, skipped or errored tests")
    if len(names) != len(set(names)):
        raise ValueError("Duplicate test identities")
    missing = set(required).difference(names)
    if missing:
        raise ValueError("Missing baseline cases: " + ", ".join(sorted(missing)))
    if len(names) < minimum[0] or subtests < minimum[1]:
        raise ValueError(f"Insufficient coverage: {len(names)} + {subtests}, expected >= {minimum}")
    return dict(main=len(names), subtests=subtests, baseline_retained=len(required))


def check_web(log):
    counts = {key: int(value) for key, value in re.findall(
        r"^# (tests|pass|fail|cancelled|skipped|todo) (\d+)$", log, re.M)}
    if counts != {"tests": 49, "pass": 49, "fail": 0, "cancelled": 0, "skipped": 0, "todo": 0}:
        raise ValueError(f"Expected all 49 historical Web cases: {counts}")
    return counts


def check_synthetic(log):
    if not re.search(r"SYNTHETIC n=120 .* correct=120/120", log) or "optical=" not in log:
        raise ValueError("Missing recheck or XY results")
    for method in ("tenengrad", "laplacian_variance"):
        metrics = json.loads(re.search(method + r" (\{.*\})", log)[1])
        if [metrics[model]["n"] for model in ("defocus", "gaussian")] != [18, 18]:
            raise ValueError(f"Incomplete 72-case focus run: {method}")
    focused = re.findall(r"width=[\d.]+, focused=(\d+)/130,", log)
    if len(focused) != 4:
        raise ValueError("Missing 520-case focus sweep")
    return dict(recheck=120, focus_main=72, focus_sweep=520, focused=sum(map(int, focused)))


def check_stress(log):
    rows = [json.loads(line) for line in log.splitlines() if line.startswith('{"kind"')]
    if [row["aligned"] for row in rows] != [10, 10, 10, 10]:
        raise ValueError("Missing 40 aligned stress cases")
    return dict(aligned=40, groups=rows)


def output(*args, **kw):
    return subprocess.check_output(args, encoding="utf-8", **kw).strip()


def environment(temp, project, results):
    guard = temp / "guard"
    guard.mkdir()
    (guard / "sitecustomize.py").write_text(GUARD, encoding="utf-8")
    scratch = temp / "tmp"
    scratch.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("MCV_", "PYTEST_"))}
    for key in ("PYTHONOPTIMIZE", "PYTHONHOME", "NODE_OPTIONS", "MICROCLEANING_DATA_ROOT"):
        env.pop(key, None)
    env.update(TMPDIR=str(scratch), TMP=str(scratch), TEMP=str(scratch),
               PYTHONPATH=os.pathsep.join((str(guard), str(project))),
               PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", MPLCONFIGDIR=str(temp/"mpl"),
               OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", OPENCV_FOR_THREADS_NUM="1",
               MCV_QA_PYTHON=PY, MCV_SIX_SCREENS=str(results / "screens"),
               NO_PROXY="localhost,127.0.0.1,::1", no_proxy="localhost,127.0.0.1,::1")
    pw = os.environ.get("MCV_PLAYWRIGHT_PATH") or output(
        "node", "-p", "require('path').dirname(require.resolve('playwright'))", env=env)
    env["MCV_PLAYWRIGHT_PATH"] = str(Path(pw).resolve())
    if not Path(pw, "index.mjs").is_file():
        raise ValueError("Set MCV_PLAYWRIGHT_PATH to a Playwright package with index.mjs")
    node = "const pw=process.env.MCV_PLAYWRIGHT_PATH;"
    browser = os.environ.get("MCV_QA_BROWSER") or output(
        "node", "-p", node + "require(pw).chromium.executablePath()", env=env)
    executable = Path(browser).resolve()
    if not executable.is_file() or not os.access(executable, os.X_OK):
        raise ValueError("Set MCV_QA_BROWSER to an installed Chromium executable")
    env.update(MCV_QA_BROWSER=str(executable), MCV_IMAGE_BROWSER=str(executable))
    versions = [
        output("git", "--version"),
        output(PY, "-c", PROBE, cwd=temp, env=env),
        output("node", "-p", node + "require(pw); 'Node '+process.version+' Playwright '+"
               "require(pw+'/package.json').version", env=env),
        executable.name,
    ]
    return env, "\n".join(versions)


def snapshot(repo, target):
    """Copy tracked content only. Keep Web evidence writes and .git inside the sandbox."""
    def git(*args):
        return output("git", "--no-optional-locks", "-C", str(repo), *args)

    head = git("rev-parse", "HEAD")
    if git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Run from a clean checkout (tracked changes found)")
    for record in git("ls-files", "--stage", "-z").rstrip("\0").split("\0"):
        info, name = record.split("\t", 1)
        if info.startswith("160000 "):  # unrelated gitlink, never fetch
            continue
        src = repo / name
        if src.is_symlink() or not src.resolve().is_relative_to(repo):
            raise ValueError(f"Unexpected link: {name}")
        dst = target / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    if git("rev-parse", "HEAD") != head or git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Checkout changed during snapshot")
    output("git", "init", "-q", str(target))
    return head


def run_all(project, results, env, names, report, save):
    def run(stage, command, validate=None):
        print(stage, flush=True)
        log = results / (stage + ".log")
        row = report["stages"][stage] = {"status": "running"}
        save()
        try:
            with log.open("wb") as stream:
                proc = subprocess.run(command, cwd=project, env=env, stdout=stream,
                                      stderr=subprocess.STDOUT, timeout=1800)
            row["returncode"] = proc.returncode
            if proc.returncode:
                raise ValueError(f"Exit {proc.returncode}")
            if validate:
                row.update(validate(log.read_text(encoding="utf-8", errors="replace")))
            row["status"] = "passed"
        except Exception as exc:
            row.update(status="failed", error=str(exc))
            report.setdefault("first_failure", stage)
            print(stage, "FAILED", exc, flush=True)
        if log.is_file():
            row["sha256"] = hashlib.sha256(log.read_bytes()).hexdigest()
        save()

    pytest = [PY, "-m", "pytest", "-q", "--tb=short"]
    full, http, synthetic = [results / f"{stage}.xml" for stage in ("python", "http", "synthetic")]
    run("python", [*pytest, "test", f"--junitxml={full}"],
        lambda _: check_junit(full, names, (1121, 412)))
    run("http", [*pytest, "webui/qa/test_dataset_status_delta12.py", f"--junitxml={http}"],
        lambda _: check_junit(http, minimum=(4, 7)))
    run("synthetic", [*pytest, "-s", "test/vision/test_xy_calibration.py",
                      "test/vision/test_xy_registration.py", "test/vision/test_recheck_ledger.py",
                      "test/test_autofocus_scoring.py", "test/test_stitch_alignment.py",
                      f"--junitxml={synthetic}"],
        lambda log: {**check_junit(synthetic), **check_synthetic(log)})
    run("stitch-stress", [PY, "test/stitch_stress.py"], check_stress)
    run("stitch-fullsize", [PY, "test/stitch_fullsize.py"])
    files = sorted(str(p.relative_to(project)) for p in (project/"webui/qa").glob("test-*.mjs"))
    if not files:
        raise ValueError("No historical Web suites")
    run("web", ["node", "--test", "--test-concurrency=1", "--test-reporter=tap", *files], check_web)
    run("six-step", ["node", "webui/qa/six-step.mjs"])
    screens = Path(env["MCV_SIX_SCREENS"])
    report["screens_sha256"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in sorted(screens.glob("*.png"))}
    for failure in Path(env["TMPDIR"]).glob("mcv-six-*/failure.png"):
        shutil.copyfile(failure, results / "failure.png")
    save()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="preflight only, no test or server launch")
    parser.add_argument("--repo", type=Path, default=HERE.parent, help="clean Git checkout")
    parser.add_argument("--output-parent", type=Path, default=Path(tempfile.gettempdir()),
                        help="existing writable directory outside any Git checkout")
    args = parser.parse_args()
    repo, parent = args.repo.resolve(), args.output_parent.resolve()
    if not args.check and any((p / ".git").exists() for p in [parent, *parent.parents]):
        parser.error("--output-parent has a .git ancestor; use another location for archive tests")
    results = Path(tempfile.mkdtemp(dir=parent, prefix="mcv-"))
    print("Evidence:", results, flush=True)
    report = {"mode": "check" if args.check else "mock", "status": "running", "stages": {}}

    def save():
        (results / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    save()
    try:
        with tempfile.TemporaryDirectory(dir=results, prefix="isolation-") as tmp:
            temp = Path(tmp)
            target = temp / "copy"
            project = target / "MicroCleaningVision"
            names = baseline()
            env, versions = environment(temp, project, results)
            print(versions, "\nBaseline:", len(names), flush=True)
            report.update(versions=versions.splitlines(), baseline_sha256=BASELINE_SHA)
            report["commit"] = snapshot(repo, target)
            print("Commit:", report["commit"], flush=True)
            output("node", "--check", "webui/qa/six-step.mjs", cwd=project, env=env)
            if not args.check:
                run_all(project, results, env, names, report, save)
    except Exception as exc:
        report.setdefault("first_failure", "setup-or-cleanup")
        report["error"] = str(exc)
        print(exc, file=sys.stderr)
    failed = "first_failure" in report
    report["status"] = "failed" if failed else "passed"
    save()
    print(report["mode"], report["status"], results / "summary.json")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
