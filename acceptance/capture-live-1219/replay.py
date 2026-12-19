"""Targeted offline replay on an isolated copy of the product (from the current checkout)."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
FILES = ("demo", "microcleaning", "tools", "test", "firmware/system_config", "webui",
         "data", "main.py", "test_cam1.jpg")
TARGETS = ("capture_live", "capture_selection", "capture_store", "capture_categories",
           "web_bridge_capture", "scan_workflow", "web_bridge_light", "recheck_preview",
           "mv_camera", "kiosk_workflow_arm", "web_bridge_arm_session", "z_soft_limit",
           "z_guarded_wire", "jog_stop", "web_kiosk_launcher", "web_kiosk_config")


def git(*args):
    return sp.check_output(["git", "-C", str(ROOT), *args])


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--out", type=Path, required=True, help="new evidence directory outside the checkout")
    args.add_argument("--receiver", help="verified local workbench Git commit with metadata_sha256 support")
    args.add_argument("--http-only", action="store_true")
    options = args.parse_args()
    out = options.out.resolve()
    if out.is_relative_to(ROOT):
        args.error("evidence must be outside the checkout")
    out.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="mcv-live-offline-") as tmp:
        temp = Path(tmp)
        source = temp / "MicroCleaningVision"
        guard = ROOT / "acceptance/power-focus-1214"
        names = git("ls-files", "-z", "--cached", "--others", "--exclude-standard", "--",
                    *["MicroCleaningVision/" + f for f in FILES]).decode("utf8").split("\0")
        hashes = {}
        for n in sorted(filter(None, names)):
            path = ROOT / n
            if not path.is_file() or n.endswith(".local.json") or "/node_modules/" in n:
                continue
            assert path.resolve().is_relative_to(ROOT / "MicroCleaningVision")
            target = temp / n
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(path, target)
            if "/demo/" in n or "/test/test_capture_" in n or "/webui/" in n:
                hashes[n] = hashlib.sha256(target.read_bytes()).hexdigest()
        env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
                   PYTHONPATH=os.pathsep.join(map(str, [guard, source])), TEMP=tmp, TMP=tmp, TMPDIR=tmp,
                   MCV_DATA_DIR=str(temp / "localdata"), MCV_REVIEW_REPO=str(ROOT))
        env.pop("PYTEST_ADDOPTS", None)
        env.pop("MCV_RECEIVER_COMMIT", None)
        env.pop("MCV_LIVE_PROOF", None)
        if options.receiver:
            env["MCV_RECEIVER_COMMIT"] = options.receiver
            env["MCV_LIVE_PROOF"] = str(out / "exchange.json")
        # The source tree under test is an exact copy. Replace environment-bound
        # dependencies before test collection. SDK fixtures inject their own loader.
        bootstrap = """
import sitecustomize as guard
import cv2, serial, serial.tools.list_ports as ports
assert serial.Serial.open is guard.blocked and ports.comports is guard.empty
from demo import mv_camera, web_bridge
mv_camera.load_mvsdk = cv2.VideoCapture = guard.blocked
web_bridge.DEFAULT_RUN_ARCHIVE_DIR = None
import pytest, sys
sys.exit(pytest.main(sys.argv[1:]))
"""
        targets = ["test/test_" + n + ".py" for n in (("capture_live",) if options.http_only else TARGETS)]
        result = sp.run([sys.executable, "-B", "-X", "utf8", "-c", bootstrap, "-p", "no:cacheprovider",
                         "-q", "--tb=short", "--junitxml=" + str(temp / "result.xml"), *targets],
                        cwd=source, env=env, text=True, encoding="utf8", errors="replace",
                        stdout=sp.PIPE, stderr=sp.STDOUT, timeout=540)
        (out / "pytest.log").write_text(result.stdout, encoding="utf8")
        print(result.stdout[-1800:])
        if (temp / "result.xml").is_file():
            suite = ET.parse(temp / "result.xml").getroot().find("testsuite")
            report = dict(hardware="NOT_PERFORMED", serial="blocked", enumeration="stub_empty",
                          sdk="blocked_until_injection", real_archive=None, files=targets, inputs=hashes,
                          exit_code=result.returncode, counts=suite.attrib,
                          checkout_base=git("rev-parse", "HEAD").decode().strip(),
                          cases=[dict(name=c.get("name"), suite=c.get("classname"),
                                      result=next((e.tag for e in c if e.tag in ("failure", "error", "skipped")), "passed"))
                                 for c in suite.iter("testcase")])
            (out / "bridge.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
        return result.returncode


if __name__ == "__main__":
    sys.exit(main())
