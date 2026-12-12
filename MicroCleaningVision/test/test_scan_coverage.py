"""Offline regressions for audit S3 and API-3, using public bridge intents."""

import json
import threading

from demo.web_bridge import Bridge
from demo.xy_scan import plan_scan
from test_scan_workflow import answer_until_idle, send


def _ready(tmp_path):
    bridge = Bridge(tmp_path / "output", config_path=tmp_path / "kiosk.json", tick=.01)
    send(bridge, "zero")
    answer_until_idle(bridge)
    send(bridge, "camera.open")
    send(bridge, "arm", {"mode": "session"})
    return bridge


def test_scan_directory_failure_allows_explicit_retry_and_marks_incomplete(tmp_path, monkeypatch):
    bridge = _ready(tmp_path)
    blocker = bridge.root / "scans"
    try:
        blocker.touch()
        writes = list(bridge.serial.writes)
        send(bridge, "detect", {"size_mm": 3})
        state, approvals = answer_until_idle(bridge)
        assert state["error"] and not state["busy"] and state["phase"] == "live"
        assert state["scan"]["status"] == "failed" and not state["scan"].get("artifact_id")
        assert not state["panorama"] and not state["armed"]
        assert not approvals and bridge.serial.writes == writes
        blocker.rename(tmp_path / "saved-blocker")
        small = plan_scan(.2, .2, frame_width_px=64, frame_height_px=43, pixel_pitch_mm=.01375)
        monkeypatch.setattr("demo.xy_scan.plan_scan", lambda *a, **kw: small)
        send(bridge, "arm", {"mode": "session"})
        send(bridge, "detect", {"size_mm": 3})
        state, _ = answer_until_idle(bridge)
        assert state["phase"] == "review" and state["panorama"]["frame_count"] == 1
    finally:
        bridge.close()


def test_scan_error_cannot_restore_live_after_stop(tmp_path, monkeypatch):
    started = threading.Event()
    finish = threading.Event()

    def fail(*args, **kwargs):
        started.set()
        assert finish.wait(5)
        raise OSError("write failed after stop")

    bridge = _ready(tmp_path)
    try:
        monkeypatch.setattr("demo.xy_scan.execute_scan", fail)
        send(bridge, "detect", {"size_mm": 3})
        assert started.wait(5)
        send(bridge, "stop")
        finish.set()
        state, _ = answer_until_idle(bridge)
        assert state["phase"] == "stopped" and state["stopped"]
    finally:
        finish.set()
        bridge.close()


def test_full_capture_with_quantization_gap_is_partial(tmp_path, monkeypatch):
    plan = plan_scan(.1, 1.3, overlap=0, frame_width_px=386, frame_height_px=258,
                     pixel_pitch_mm=8 * .0002854)
    assert plan.row_offsets_px == (0, 257, 516)
    monkeypatch.setattr("demo.xy_scan.plan_scan", lambda *a, **kw: plan)
    bridge = _ready(tmp_path)
    try:
        send(bridge, "detect", {"size_mm": 3})
        state, _ = answer_until_idle(bridge)
        run = state["scan"]["artifact_id"]
        manifest = json.loads((bridge.root / "scans" / run / "scan_manifest.json").read_text("utf-8"))
        assert manifest["missing_count"] == 0 and manifest["uncovered_pixel_count"] == 386
        send(bridge, "workflow.finish")
        answer_until_idle(bridge)
        scan = json.loads((bridge.root / "workflow-runs" / run / "report.json").read_text("utf-8"))["scan"]
        assert scan["status"] == "partial" and scan["uncovered_pixel_count"] == 386
        assert manifest["coverage_complete"] is False
    finally:
        bridge.close()
