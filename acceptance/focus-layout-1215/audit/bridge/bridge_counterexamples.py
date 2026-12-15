"""Independent offline review for the kiosk focus bridge.

Run this file as a script. Only a scratch directory and the chosen JSON are
written. Use the repository's pre-import hardware lockout, then an isolated
fake-board pytest fixture. Every emitted value is explicitly whitelisted.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve()
OUTCOME = {}


def launch():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, default=Path("bridge-review.json"))
    args = parser.parse_args()
    root, out = args.repo.resolve(), args.output.resolve()
    guard = root / "acceptance" / "power-focus-1214"
    if not (guard / "sitecustomize.py").is_file() or not (root / "MicroCleaningVision").is_dir():
        parser.error("Pass the repository root with --repo")
    if out.exists():
        parser.error("Choose a fresh --output filename to preserve previous evidence")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="focus-bridge-", dir=out.parent) as tmp:
        env = dict(os.environ, PYTHONPATH=str(guard), PYTHONDONTWRITEBYTECODE="1",
                   PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTEST_ADDOPTS="", TEMP=tmp, TMP=tmp,
                   MCV_REVIEW_ROOT=str(root), MCV_REVIEW_RESULT=str(out))
        return subprocess.call([sys.executable, "-B", str(HERE), "--offline-worker"],
                               cwd=tmp, env=env)


def setup():
    import sitecustomize
    import serial
    import serial.tools.list_ports as ports
    root = Path(os.environ["MCV_REVIEW_ROOT"])
    guard = root / "acceptance" / "power-focus-1214" / "sitecustomize.py"
    if (Path(sitecustomize.__file__).resolve() != guard.resolve()
            or serial.Serial.open is not sitecustomize.blocked
            or ports.comports is not sitecustomize.empty
            or (hasattr(ports, "list_ports_windows")
                and ports.list_ports_windows.comports is not sitecustomize.empty)):
        raise RuntimeError("Offline lockout unavailable")
    source = root / "MicroCleaningVision"
    sys.path[:0] = [str(source), str(source / "test")]
    return source


if __name__ == "__main__" and sys.argv[1:] != ["--offline-worker"]:
    raise SystemExit(launch())


SOURCE = setup()
import cv2
import numpy as np
import pytest
from types import SimpleNamespace
from dataclasses import replace
from demo import web_bridge as wb
from demo.autofocus import FocusConfig, run_focus
from test_autofocus_scoring import SyntheticStack, curve
from test_focus_run_authorization import FocusBoard, focused_rig, offline_only, rig, _pulses
from test_scan_workflow import answer_until_idle, send
from test_z_soft_limit import _focus_target


def record(case, ok, **observation):
    OUTCOME[case] = dict(passed=bool(ok), **observation)


def noise(z, origin, rng, size=(96, 128)):
    # No subject or repeatable texture. Only noise bandwidth changes with Z.
    low = rng.integers(127, 130, size=size, dtype=np.uint8)
    return cv2.GaussianBlur(low, (0, 0), max(.1, abs(z - origin - 3) / 5))


def read_evidence(bridge, focus):
    if not focus.get("record"):
        return {}
    return json.loads((bridge.root / focus["record"]).read_bytes())


def test_noise_sweep():
    accepted = []
    config = FocusConfig.from_config(dict(search_mode="robust"))
    for seed in range(20):
        rng = np.random.default_rng(seed)
        r = run_focus(SyntheticStack(lambda z: noise(z, 400, rng)), config)
        if r["status"] == "focused" or r["z_focus_um"] is not None:
            accepted.append(seed)
    record("noise_20_seeds", not accepted, trials=20, false_positives=accepted)


@pytest.mark.parametrize("size", [(96, 128), (2064, 3088)])
def test_noise_bridge(focused_rig, size):
    b, board, _ = focused_rig
    rng = np.random.default_rng(0)
    seq = []
    def shot(**kw):
        seq.append(kw.get("full_resolution"))
        im = noise(b.sink.position().z_steps, 300, rng, size)
        return SimpleNamespace(frame=im, exposure_us=20000, gain=4, sequence=len(seq))
    b._camera_provider.refresh_capture_frame = shot
    send(b, "scan.focus")
    state, prompts = answer_until_idle(b, timeout=35)
    f = state["scan_focus"]
    disk = read_evidence(b, f)
    passes = b._same_scan_origin(b.sink.position(), f)
    checks = [row for row in f["samples"] if row["phase"] == "verify"]
    verify_zero = [not int(row["signature"], 16) for row in checks]
    record("noise_%dx%d" % (size[1], size[0]),
           f["status"] == "low_confidence" and f["Z_focus"] is None and not passes
           and disk.get("status") == "low_confidence" and len(prompts) == 1 and all(seq),
           seed=0, status=f["status"], z_um=f["Z_focus"], reason=f["reason"],
           confidence=f.get("confidence"), frame_count=len(seq), all_native=all(seq),
           verify_signatures_all_zero=verify_zero, scan_origin_accepted=passes,
           disk_status=disk.get("status"), prompts=len(prompts), moves=len(_pulses(board)))


def test_compatibility(rig):
    b, board = rig(board=FocusBoard())
    target = _focus_target(b)
    # Only the historical panorama and review context are fixtures.
    with b.lock:
        b.state["workflow"] = dict(stage="ready", page=3, run_id="c"*24, visits=[], decisions=[])
    switched = True
    try:
        send(b, "workflow.adaptive", {"enabled": True})
    except wb.IntentError:
        switched = False
    send(b, "arm", {"mode": "session"})
    mode = b.snapshot()["focus_requirements"]["strategy"]
    b._focus_config = replace(b._focus_config, settle_seconds=0)
    frames = []
    contrast = curve(306, 7)
    def shot(**kw):
        z = b.sink.position().z_steps
        frames.append((z, kw.get("full_resolution")))
        return SimpleNamespace(frame=contrast(z), exposure_us=20000, gain=4, sequence=len(frames))
    b._camera_provider.refresh_capture_frame = shot
    send(b, "target.focus", {"id": target})
    state, prompts = answer_until_idle(b, timeout=30)
    f = state["target_focus"]
    keep = read_evidence(b, f)
    record("contrast_compatibility",
           f["status"] == "low_confidence" and f["Z_focus"] is None
           and frames and frames[0][0] == 300 and all(x[1] for x in frames)
           and keep.get("status") == "low_confidence",
           toggle_accepted=switched, strategy=mode, status=f["status"], z_um=f["Z_focus"],
           reason=f["reason"], first_frame_um=frames[0][0] if frames else None,
           all_native=all(x[1] for x in frames), frame_count=len(frames),
           verify_frames=sum(row["phase"] == "verify" for row in f["samples"]),
           disk_status=keep.get("status"), prompts=len(prompts))


@pytest.mark.parametrize("fault", ["disarm", "stop"])
def test_record_publication(focused_rig, monkeypatch, fault):
    b, board, _ = focused_rig
    original = wb.evidence_store.digest
    cut = []
    def intercept(path, *a, **kw):
        if Path(path).parent == b.root / "focus" and not cut:
            cut.append(len(_pulses(board)))
            send(b, fault)
        return original(path, *a, **kw)
    monkeypatch.setattr(wb.evidence_store, "digest", intercept)
    send(b, "scan.focus")
    state, _ = answer_until_idle(b, timeout=30)
    f = state["scan_focus"]
    disk = read_evidence(b, f)
    passes = b._same_scan_origin(b.sink.position(), f)
    n = len(_pulses(board))
    record("during_digest_" + fault,
           cut == [n] and n > 0 and not passes and f["status"] in ("failed", "cancelled")
           and f["Z_focus"] is None and disk.get("status") == f["status"]
           and disk.get("z_focus_um") is None,
           injected=bool(cut), moves_at_event=cut[0] if cut else None, moves_at_end=n,
           armed=state["armed"], ui_status=f["status"], ui_z_um=f["Z_focus"],
           disk_status=disk.get("status"), disk_z_um=disk.get("z_focus_um"),
           scan_origin_accepted=passes)


class Collect:
    # pytest imports this file under its filename. Collect that module's data.
    def pytest_collection_finish(self, session):
        self.module = session.items[0].module if session.items else None


def worker():
    cv2.setNumThreads(1)
    plugin = Collect()
    rc = pytest.main(["-p", "no:terminal", "-p", "no:cacheprovider",
                      "--confcutdir=" + str(HERE.parent), str(HERE)], plugins=[plugin])
    rows = plugin.module.OUTCOME if getattr(plugin, "module", None) else {}
    names = ["demo/web_bridge.py", "demo/autofocus.py", "demo/autofocus_robust.py",
             "demo/focus_observation.py", "test/test_autofocus_scoring.py",
             "test/test_focus_run_authorization.py", "test/test_z_soft_limit.py"]
    result = dict(schema="offline-focus-bridge-v1", execution_exit=int(rc),
                  serial_and_enumeration_disabled=True, source_sha256={
                      k: hashlib.sha256((SOURCE/k).read_bytes()).hexdigest() for k in names},
                  python=".".join(map(str, sys.version_info[:3])), numpy=np.__version__,
                  opencv=cv2.__version__, checks=rows,
                  accepted=rc == 0 and len(rows) == 6 and all(r["passed"] for r in rows.values()))
    Path(os.environ["MCV_REVIEW_RESULT"]).write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print("Execution exit", int(rc), "checks", len(rows), "acceptance", result["accepted"])
    for key, row in rows.items():
        print("PASS" if row["passed"] else "FAIL", key)
    return 0 if result["accepted"] else 1 if not rc and len(rows) == 6 else 2


if __name__ == "__main__":
    raise SystemExit(worker())
