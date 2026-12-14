"""Scan-origin focus, explicit skips and order compatibility, offline only."""

import json

import numpy as np
import pytest

from demo.web_bridge import Bridge, IntentError
from test_kiosk_integrity import action, offline, report_file
from test_scan_workflow import answer_until_idle, fixture_scan_plan, send
from test_workflow_focus import START_Z


@pytest.fixture
def station(tmp_path, offline, monkeypatch):
    fixture_scan_plan(monkeypatch)
    b = Bridge(tmp_path, tick=.01)
    try:
        assert b.snapshot()["scan_focus"] is None
        action(b, "camera.open")
        action(b, "zero")
        action(b, "arm", mode="session", scope="workflow")
        yield b
    finally:
        b.close()


def focus_start(b):
    state = action(b, "jog", direction="UP", steps=START_Z)
    assert not state["focus_requirements"]["preflight_reason"]
    before = len(b.serial.writes)
    send(b, "scan.focus")
    state, confirmations = answer_until_idle(b, timeout=45)
    wires = b.serial.writes[before:]
    assert len(confirmations) == 1 and sum(line.startswith(b"PULSEZ ") for line in wires) > 1
    assert not any(line.startswith(b"MOVEXY ") for line in wires)
    return state["scan_focus"]


def scan_to_decision(b, origin):
    before = len(b.serial.writes)
    state = action(b, "detect", size_mm=3, focus_first=True)
    w = state["workflow"]
    assert w["order"] == "focus_first" and w["page"] == 3 and w["scan_focus"] == origin
    assert state["position"]["z_steps"] == state["scan"]["fixed_z_steps"] == origin["z_steps"]
    manifest = json.loads((b.root / "scans" / w["run_id"] / "scan_manifest.json").read_bytes())
    assert manifest["fixed_z_steps"] == origin["z_steps"]
    assert manifest["scan_focus_id"] == origin["attempt_id"]
    assert manifest["scan_focus_status"] == origin["status"]
    assert manifest["frame_count"] == 35 and not manifest["missing_count"]
    assert action(b, "workflow.step", step=2)["workflow"]["page"] == 2
    with pytest.raises(IntentError, match="新一轮"):
        send(b, "rescan", {"size_mm": 3})
    assert action(b, "workflow.step", step=3)["workflow"]["page"] == 3
    state = action(b, "target.annotate", geometry={
        "shape": "rect", "points": [[20, 20], [40, 20], [40, 40], [20, 40]]})
    key = state["targets"][0]["id"]
    action(b, "target.review", id=key, included=True)
    action(b, "workflow.step", step=4)
    with pytest.raises(IntentError, match="顺序"):
        send(b, "target.focus", {"id": key})
    state = action(b, "target.position", id=key)
    assert state["target_focus"]["source"] == "scan_origin"
    assert state["target_focus"]["status"] == origin["status"]
    assert state["target_focus"]["scan_focus_id"] == origin["attempt_id"]
    assert state["target_focus"]["z_steps"] == origin["z_steps"]
    assert state["target_focus"]["Z_focus"] == origin["Z_focus"]
    assert not state["target_focus"]["samples"]
    assert all(state["position"][axis + "_steps"] == value for axis, value in
               zip("xy", state["target_focus"]["xy_target_steps"]))
    assert state["position"]["z_steps"] == origin["z_steps"]
    wires = b.serial.writes[before:]
    assert any(line.startswith(b"MOVEXY ") for line in wires)
    assert not any(line.startswith(b"PULSEZ ") for line in wires)
    action(b, "adjust.enter")
    action(b, "adjust.exit")
    state = action(b, "workflow.step", step=5)
    assert state["workflow"]["ready"] and state["arm_scope"] == "workflow"
    return key


def test_prefocus_xy_scan_adjust_visit_and_saved_report(station, tmp_path):
    b = station
    origin = focus_start(b)
    assert origin["status"] == "focused" and origin["Z_focus"] == origin["z_steps"]
    assert origin["xy_target_steps"] == [0, 0]
    key = scan_to_decision(b, origin)
    action(b, "jog", dx=1, dy=0, steps=8)
    state = action(b, "workflow.visit", id=key)
    assert state["workflow"]["visits"][-1]["arrived"]
    action(b, "workflow.decide", id=key, choice="force")
    state = action(b, "workflow.finish")
    assert not state["armed"]
    path = report_file(tmp_path, state)
    report = json.loads(path.read_bytes())
    assert not report["warnings"]
    assert report["order"] == "focus_first" and report["scan_focus"]["result"]["status"] == "focused"
    assert report["targets"][0]["focus"]["result"]["scan_focus_id"] == origin["attempt_id"]
    assert report["scan"]["fixed_z_steps"] == origin["z_steps"]
    assert "扫描起点对焦" in path.with_suffix(".html").read_text(encoding="utf8")
    assert action(b, "reset")["scan_focus"] is None


def test_low_confidence_requires_explicit_skip_then_saved_report(station, tmp_path, monkeypatch):
    b = station
    monkeypatch.setattr(b.frames, "preview", lambda: np.full((100, 100), 112, np.uint8))
    failed = focus_start(b)
    assert failed["status"] == "low_confidence" and failed["Z_focus"] is None
    with pytest.raises(IntentError, match="跳过"):
        send(b, "detect", {"size_mm": 3, "focus_first": True})
    origin = action(b, "scan.skipFocus")["scan_focus"]
    assert origin["status"] == "skipped" and origin["previous"]["status"] == "low_confidence"
    assert origin["Z_focus"] is None
    key = scan_to_decision(b, origin)
    before = len(b.serial.writes)
    with pytest.raises(IntentError, match="跳过"):
        send(b, "workflow.visit", {"id": key})
    assert len(b.serial.writes) == before
    action(b, "workflow.decide", id=key, choice="skip")
    state = action(b, "workflow.finish")
    path = report_file(tmp_path, state)
    report = json.loads(path.read_bytes())
    assert report["scan_focus"]["result"]["previous"]["status"] == "low_confidence"
    assert report["targets"][0]["Z_focus"] is None and report["status"] == "incomplete"
    assert report["recheck"]["visits"] == [] and not report["warnings"]
    assert "人工跳过，未测得焦点" in path.with_suffix(".html").read_text(encoding="utf8")


def test_down_unavailable_does_not_issue_a_pulse_or_fake_focus(station, monkeypatch):
    b = station
    ready = b._focus_requirements()
    ready.update(lower_limit_fitted=False, down_ready=False, down_reason="尚未放行下行")
    monkeypatch.setattr(b, "_focus_requirements", lambda: ready)
    before = len(b.serial.writes)
    with pytest.raises(IntentError, match="尚未放行下行"):
        send(b, "scan.focus")
    assert b.snapshot()["focus_requirements"]["preflight_reason"] == "尚未放行下行"
    assert action(b, "scan.skipFocus")["scan_focus"]["Z_focus"] is None
    assert len(b.serial.writes) == before


@pytest.mark.parametrize("change", ["xy", "z", "reference"])
def test_origin_changes_require_new_choice_even_for_legacy_retry(station, change):
    b = station
    action(b, "scan.skipFocus")
    if change == "reference":
        action(b, "zero")
    elif change == "xy":
        action(b, "jog", dx=1, dy=0, steps=2)
    else:
        action(b, "jog", direction="UP", steps=2)
    before = len(b.serial.writes)
    for args in ({}, {"size_mm": 3}, {"size_mm": 3, "focus_first": True}):
        with pytest.raises(IntentError, match="人工确认跳过"):
            send(b, "detect", args)
    assert len(b.serial.writes) == before


def test_focus_first_cannot_implicitly_skip_or_accept_client_coordinates(station):
    b = station
    before = len(b.serial.writes)
    for intent, payload in (("detect", {"size_mm": 3, "focus_first": True}),
                            ("scan.skipFocus", {"z_steps": 0}), ("scan.focus", {"x": 0})):
        with pytest.raises(IntentError):
            send(b, intent, payload)
    assert b.snapshot()["scan_focus"] is None
    assert len(b.serial.writes) == before


def test_deauthorization_during_origin_confirmation_blocks_motion_and_retry(station):
    b = station
    action(b, "jog", direction="UP", steps=START_Z)
    before = len(b.serial.writes)
    send(b, "scan.focus")
    with b.changed:
        assert b.changed.wait_for(lambda: b.snapshot()["confirmation"] is not None, timeout=5)
        pending = b.snapshot()["confirmation"]
        send(b, "disarm")
        with pytest.raises(IntentError) as exc:
            send(b, "confirm", {"id": pending["id"], "answer": True})
        assert exc.value.code == "CONFIRM_EXPIRED"
        # A rejected confirmation must not be auto-answered by our test helper.
        assert b.changed.wait_for(lambda: not b.worker_busy, timeout=5)
    state = b.snapshot()
    assert state["scan_focus"]["status"] in ("failed", "cancelled")
    assert state["scan_focus"]["Z_focus"] is None
    assert not any(line.startswith(b"PULSEZ ") for line in b.serial.writes[before:])
    assert not state["armed"]
    with pytest.raises(IntentError, match="武装"):
        send(b, "scan.focus")
    action(b, "arm", mode="session", scope="workflow")
    assert action(b, "scan.skipFocus")["scan_focus"]["previous"]["status"] in ("failed", "cancelled")


def test_unknown_position_cannot_be_skipped_and_rezero_is_explicit(station):
    b = station
    action(b, "stop")
    action(b, "reset")
    action(b, "camera.open")
    with pytest.raises(IntentError, match="归零"):
        send(b, "scan.skipFocus")
    action(b, "zero")
    assert action(b, "scan.skipFocus")["scan_focus"]["status"] == "skipped"
    assert not b.snapshot()["armed"]


def test_scan_aborts_if_ledger_changes_z_during_capture(station, monkeypatch):
    from demo.xy_scan import MockScanCamera
    from microcleaning.control_system.planning import stage2_position
    b = station
    action(b, "scan.skipFocus")
    capture = MockScanCamera.capture
    seen = []

    def changed_z(camera, tile):
        seen.append(tile.index)
        ledger = b.sink.position()
        from dataclasses import replace
        stage2_position._write(b.position_path, replace(ledger, z_steps=ledger.z_steps + 1))
        return capture(camera, tile)

    monkeypatch.setattr(MockScanCamera, "capture", changed_z)
    before = len(b.serial.writes)
    state = action(b, "detect", size_mm=3, focus_first=True)
    assert seen == [0] and state["phase"] == "live" and state["scan"]["stopped"]
    assert not any(line.startswith(b"MOVEXY ") for line in b.serial.writes[before:])


def test_prefocus_origin_record_mismatch_is_not_certified(station, tmp_path):
    b = station
    origin = action(b, "scan.skipFocus")["scan_focus"]
    action(b, "detect", size_mm=3, focus_first=True)
    (tmp_path / origin["record"]).write_text("{}", encoding="utf8")
    state = action(b, "workflow.finish")
    payload = json.loads(report_file(tmp_path, state).read_bytes())
    assert payload["status"] == "incomplete"
    assert any("扫描起点" in warning for warning in payload["warnings"])
    assert "result" not in payload["scan_focus"]


def test_manual_session_cannot_be_promoted_by_new_order(station):
    b = station
    action(b, "jog", direction="UP", steps=START_Z)
    action(b, "disarm")
    state = action(b, "arm", mode="session")
    assert not state["arm_scope"]
    before = len(b.serial.writes)
    with pytest.raises(IntentError, match="流程武装"):
        send(b, "scan.focus")
    action(b, "scan.skipFocus")
    with pytest.raises(IntentError, match="流程武装"):
        send(b, "detect", {"size_mm": 3, "focus_first": True})
    assert not b.snapshot()["arm_scope"]
    assert len(b.serial.writes) == before

def test_decline_stops_this_scan_without_requesting_the_next_tile(station):
    b = station
    action(b, "scan.skipFocus")
    before = len(b.serial.writes)
    send(b, "detect", {"size_mm": 3, "focus_first": True})
    with b.changed:
        assert b.changed.wait_for(lambda: b.snapshot()["confirmation"] is not None, timeout=5)
        pending = b.snapshot()["confirmation"]
        send(b, "confirm", {"id": pending["id"], "answer": False})
        assert b.changed.wait_for(lambda: not b.worker_busy, timeout=8)
    s = b.snapshot()
    assert s["phase"] == "live" and s["confirmation"] is None
    assert "中断" in s["error"] and s["position"]["x_steps"] == 0
    assert not any(row.startswith(b"MOVEXY ") for row in b.serial.writes[before:])
    assert action(b, "detect", size_mm=3, focus_first=True)["phase"] == "review"
