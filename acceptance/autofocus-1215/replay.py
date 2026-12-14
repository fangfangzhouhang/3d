"""Validate the delivery snapshot and replay only offline autofocus dependencies."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from xml.etree import ElementTree

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
APP = ROOT / "MicroCleaningVision"
BASE = "4d4da3623d7668d1587b06564af96a61ea4d3b57"
MANIFEST = "acceptance/autofocus-1215/SHA256SUMS"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def verify(index):
    ref = "" if index else "HEAD"
    compare = ["--cached", BASE] if index else [BASE, ref]
    paths = git("diff", "--no-renames", "--name-only", "-z", *compare)
    names = set(paths.decode().strip("\0").split("\0"))
    names.remove(MANIFEST)
    expected = git("show", ref + ":" + MANIFEST).decode().splitlines()
    actual = [hashlib.sha256(git("show", ref + ":" + n)).hexdigest() + "  " + n
              for n in sorted(names)]
    if expected != actual:
        raise SystemExit("Delivery manifest mismatch")
    if not index and git("status", "--porcelain", "-uno"):
        raise SystemExit("Tracked working files differ from the delivery")
    print("Verified", len(actual), "changed Git blobs against", BASE, flush=True)


def python_tests(args, folder, env):
    targets = (HERE / "python-targets.txt").read_text(encoding="utf8").splitlines()
    if args.core:
        targets = [p for p in targets if Path(p).stem in
                   {"test_focus_progress", "test_focus_run_authorization"}]
    # Separate fake device namespaces across runs. Keep mutual exclusion inside each run.
    runner = """
import sys, serial, serial.tools.list_ports, pytest
from pathlib import Path
from microcleaning.control_system.serial import resource_lease
if serial.Serial.open.__module__ != 'sitecustomize' or serial.tools.list_ports.comports.__module__ != 'sitecustomize':
    raise RuntimeError('Offline guard missing')
resource_lease.DEFAULT_LOCK_DIR = Path(sys.argv[1]) / 'locks'
raise SystemExit(pytest.main(sys.argv[2:]))
"""
    xml = folder / "pytest.xml"
    result = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", runner, str(folder),
                             "-p", "no:cacheprovider", "-q", "--tb=short",
                             "--basetemp=" + str(folder / "temp"), "--junitxml=" + str(xml),
                             *targets], cwd=APP, env=env)
    result.check_returncode()
    suite = ElementTree.parse(xml).find("testsuite")
    cases = [{"class": t.get("classname"), "test": t.get("name"), "seconds": float(t.get("time"))}
             for t in suite.iter("testcase")]
    if not cases or any(int(suite.get(k)) for k in ("skipped", "errors", "failures")):
        raise SystemExit("Missing or incomplete results")
    report = dict(mode="isolated offline", modules=len(targets), passed=len(cases),
                  seconds=float(suite.get("time")), failures=0, errors=0, skipped=0, cases=cases)
    (folder / "python.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                         encoding="utf8")


def save_examples(folder):
    """Export only the motion and sampling facts, without host paths or device IDs."""
    examples = {}
    patterns = {"single_consent": "test_single_consent*", "fifth_arm": "test_fifth_arm*",
                "guard_change": "test_guard_changes*"}
    for label, pattern in patterns.items():
        rows = []
        for path in sorted((folder / "temp").glob(pattern + "/isolated/focus/*.json")):
            raw = json.loads(path.read_text(encoding="utf8"))
            fields = ("authorization", "run_approved", "confirmation_count", "segments_attempted",
                      "status", "reason", "motion_reason", "start_z_um", "z_focus_um", "moves",
                      "samples", "physical_effect_verified")
            row = {key: raw[key] for key in fields if key in raw}
            row["completed"] = sum(m.get("z_um") is not None for m in raw["moves"])
            receipts = []
            for intent in (path.parents[1] / "jog").glob("*/stage2_intent.json"):
                motion = json.loads(intent.read_text(encoding="utf8"))
                if motion.get("focus_run_id") != raw["attempt_id"]:
                    continue
                info = {"segment": motion["focus_segment"], "human_confirmed": motion["human_confirmed"]}
                receipt = intent.with_name("stage2_receipt.json")
                if receipt.exists():
                    error = json.loads(receipt.read_text(encoding="utf8")).get("error") or {}
                    code = (error.get("detail") or "").partition(":")[0]
                    if code in ("MOTOR_POWER_LOST", "MOTOR_BOARD_RESTART"):
                        info["detail"] = code
                receipts.append(info)
            row["intents"] = sorted(receipts, key=lambda x: x["segment"])
            rows.append(row)
        examples[label] = rows
    if not all(examples.values()):
        raise SystemExit("Missing simulated focus traces")
    (folder / "examples.json").write_text(
        json.dumps({"scope": "fake board and synthetic frames", **examples},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    for name in ("verify-only", "index", "core", "python-only", "browser-only"):
        mode.add_argument("--" + name, action="store_true")
    args = parser.parse_args()
    verify(args.index)
    if args.verify_only or args.index:
        return
    folder = Path(tempfile.mkdtemp(prefix="mcv-focus-"))
    print("Offline results", folder, flush=True)
    env = dict(os.environ, PYTHONPATH=str(HERE.parent / "power-focus-1214"),
               MCV_DATA_DIR=str(folder / "data"), PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
               PYTHONDONTWRITEBYTECODE="1", MCV_QA_PYTHON=sys.executable,
               MCV_FOCUS_SCREEN_DIR=str(folder / "screens"))
    if not args.browser_only:
        python_tests(args, folder, env)
        save_examples(folder)
    if args.core or args.python_only:
        return
    for name, flags in [("test-autofocus-run", []), ("six-step", []), ("six-step", ["--legacy"])]:
        env["MCV_SIX_SCREENS"] = str(folder / ("legacy" if flags else "six"))
        subprocess.run(["node", "webui/qa/" + name + ".mjs", *flags], cwd=APP, env=env, check=True)


if __name__ == "__main__":
    main()
