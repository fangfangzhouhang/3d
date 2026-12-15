"""Independent offline checks. Collect through replay.py only."""
import os
if os.environ.get("MCV_ISOLATED_LOOP_AUDIT") != "yes":
    raise RuntimeError("Run replay.py to install the offline guards first")

import json
import secrets
import time
from threading import Thread
from types import SimpleNamespace

import numpy as np
import pytest

from demo import calibration_wizard, xy_profile
from demo.web_bridge import Bridge, IntentError
from demo.xy_scan import MockScanCamera
from microcleaning.control_system.planning.stage2_position import mark_unknown
from test_calibration_wizard import OPTIONS, ready  # noqa: F401
from test_focus_run_authorization import focused_rig, offline_only, rig  # noqa: F401
from test_kiosk_integrity import action
from test_scan_workflow import answer_until_idle, fixture_scan_plan, send


def denied(b, intent, *codes, **args):
    with pytest.raises(IntentError) as exc:
        send(b, intent, args)
    assert exc.value.code in codes


def await_prompt(b, scope):
    with b.changed:
        assert b.changed.wait_for(lambda: b.snapshot()["confirmation"] or not b.worker_busy, timeout=6)
        prompt = b.snapshot()["confirmation"]
        assert prompt and prompt["scope"] == scope


def moves(board):
    return sum(v.startswith("MOVEXY ") for _, v in board.transfers)


def arm_count(board):
    return sum(v == "ARM" for _, v in board.transfers)


def test_isolation_after_bad_focus(ready):
    b, _ = ready
    action(b, "calibration.prepare", **OPTIONS)
    denied(b, "detect", "CALIBRATION_ACTIVE", size_mm=3)
    denied(b, "scan.focus", "CALIBRATION_ACTIVE", "FOCUS_PHASE", calibration=False)
    state = b.snapshot()
    assert state["calibration_focus"] and state["calibration"]["wizard"]
    denied(b, "detect", "CALIBRATION_ACTIVE", size_mm=3)


def test_isolation_after_both_axes(tmp_path):
    b = Bridge(tmp_path, mode="mock", tick=.01, config_path=tmp_path / "kiosk.json")
    try:
        b.pin = "".join(secrets.choice("0123456789") for _ in range(8))
        action(b, "zero")
        action(b, "camera.open")
        action(b, "arm", mode="session", scope="workflow")
        action(b, "jog", direction="UP", steps=300)
        action(b, "maintenance.unlock", pin=b.pin)
        assert action(b, "scan.focus", calibration=True)["scan_focus"]["status"] == "focused"
        action(b, "calibration.prepare", **OPTIONS)
        action(b, "calibration.capture", axis="x")
        state = action(b, "calibration.capture", axis="y")
        assert state["calibration"]["status"] == "candidate"
        denied(b, "detect", "CALIBRATION_ACTIVE")
    finally:
        b.close()


@pytest.mark.parametrize("fault", [
    "expired", "new_session", "bounds", "signal", "bounds_arm", "signal_arm",
    "focus_arm", "direction_arm", "second_arm",
])
def test_calibration_guard(ready, fault, record_property):
    b, board = ready
    action(b, "calibration.prepare", **OPTIONS)
    send(b, "calibration.capture", {"axis": "x"})
    await_prompt(b, "calibration")
    assert moves(board) == 0

    def inject():
        if fault == "expired":
            b.maintenance_until = time.monotonic() - 1
        elif fault == "new_session":
            b.maintenance_until += 40
        elif fault in ("bounds", "bounds_arm"):
            b._scan_config["xy_travel_box_steps"] = [-1, 1, -1, 1]
        elif fault == "direction_arm":
            b._scan_config["x_direction"] = -1
        elif fault == "focus_arm":
            b.state["scan_focus"]["attempt_id"] = "changed"
        elif fault != "second_arm" or arm_count(board) == 2:
            b._camera_provider.preview = lambda: None

    if fault.endswith("_arm"):
        board.on_arm = inject
    else:
        inject()
    state, ids = answer_until_idle(b)
    record_property("moves", moves(board))
    assert len(ids) == 1 and state["calibration"]["status"] == "failed"
    assert moves(board) == int(fault == "second_arm")


def test_axes_and_synthetic_rejection(ready, record_property):
    b, board = ready
    action(b, "calibration.prepare", **OPTIONS)
    origin = b.sink.position()
    for axis in "xy":
        board.transfers.clear()
        send(b, "calibration.capture", {"axis": axis})
        await_prompt(b, "calibration")
        assert moves(board) == 0
        state, ids = answer_until_idle(b)
        record_property(axis + "_prompts", len(ids))
        record_property(axis + "_moves", moves(board))
        record_property(axis + "_arms", arm_count(board))
        assert len(ids) == 1 and moves(board) == arm_count(board) == 9
        assert b.sink.position().xy() == origin.xy() and b.sink.position().z_steps == origin.z_steps
    candidate = state["calibration"]["candidate"]
    assert not b.controller.armed and candidate["source"] == "synthetic"
    denied(b, "calibration.approve", "CALIBRATION_FAILED", version=candidate["version"],
           operator="synthetic-control", confirm=True)


@pytest.mark.parametrize("change", ["validation", "deleted_frame", "primary", "settings", "rollback"])
def test_profile(ready, monkeypatch, change):
    b, _ = ready
    # Exercise the positive path only inside this temporary fake-device fixture.
    # All frames originate from _synthetic. No candidate can reach a field data directory.
    monkeypatch.setattr(calibration_wizard, "MindVisionFrames", type(b._camera_provider))
    action(b, "calibration.prepare", **OPTIONS)
    action(b, "calibration.capture", axis="x")
    c = action(b, "calibration.capture", axis="y")["calibration"]["candidate"]
    approved = dict(operator="offline-audit", confirm=True, version=c["version"])
    action(b, "calibration.approve", **approved)
    folder = b._cal_batch.folder
    assert folder.resolve().is_relative_to(b.root.resolve())
    if change == "deleted_frame":
        next(folder.glob("x-*.png")).unlink()
    elif change == "validation":
        proof = folder / "x-validation.json"
        data = json.loads(proof.read_bytes())
        data.update(reading={}, frames=[])
        proof.write_text(json.dumps(data), encoding="utf8")
    elif change == "primary":
        (folder.parents[1] / (c["version"] + ".xy-candidate.json")).write_text("{}", encoding="utf8")

    apply = dict(**approved, hardware=c["hardware"])
    if change in ("deleted_frame", "validation", "primary"):
        denied(b, "calibration.apply", "PROFILE_INVALID", **apply)
        assert b.xy_profile is None
        return

    send(b, "calibration.apply", apply)
    assert b.xy_profile["version"] == c["version"]
    assert not b.sink.position().known and not b.controller.armed
    if change == "settings":
        cfg = json.loads(b.config_path.read_bytes())
        cfg["scan"] = {"x_direction": -1, "y_direction": 1}
        b.config_path.write_text(json.dumps(cfg), encoding="utf8")
        xy_profile.restore(b)
        assert not b.xy_profile and b.xy_profile_error
    else:
        action(b, "calibration.rollback", **approved)
        assert b.xy_profile is None and not b.sink.position().known and not b.controller.armed


@pytest.mark.parametrize("fault", [
    "first_frame", "upper", "position", "supply", "bounds", "stop", "normal",
    "signal_arm", "second_arm", "bounds_arm", "signal", "mode_arm",
])
def test_scan(focused_rig, monkeypatch, fault, record_property):
    b, board, _ = focused_rig
    plan = fixture_scan_plan(monkeypatch)
    scanner = MockScanCamera(plan)
    live = np.zeros((60, 80, 3), np.uint8)
    captures = 0

    def capture(**kwargs):
        nonlocal live, captures
        captures += 1
        if fault == "first_frame":
            live = None
            raise TimeoutError("synthetic first-frame loss")
        return SimpleNamespace(frame=scanner.capture(plan.tiles[captures - 1]), sequence=captures)

    def on_arm():
        nonlocal live
        if arm_count(board) == 1:
            if fault == "mode_arm":
                monkeypatch.setattr(b, "mode", "mock")
            if fault == "signal_arm":
                live = None
            if fault == "bounds_arm":
                b._scan_config["xy_travel_box_steps"] = [-1, 1, -1, 1]
        elif arm_count(board) == 2:
            if fault == "second_arm":
                live = None
            if fault == "upper":
                board.up = True
            if fault == "supply":
                board.power_loss_count += 1

    b._camera_provider.preview = lambda: live
    b._camera_provider.refresh_capture_frame = capture
    b._camera_provider.error = None
    b._camera_publisher = Thread(target=b._publish_camera_preview, daemon=True)
    b._camera_publisher.start()
    action(b, "scan.skipFocus")
    board.on_arm = on_arm
    send(b, "detect", {"size_mm": 3, "focus_first": True})
    if fault != "first_frame":
        await_prompt(b, "scan")
        assert moves(board) == 0
    if fault == "normal":
        with b.changed:
            def preview():
                return (b.snapshot().get("scan_preview") or {}).get("src")

            assert b.changed.wait_for(preview, timeout=3)
            first = preview()
            live = np.full((60, 80, 3), 170, np.uint8)
            assert b.changed.wait_for(lambda: preview() and preview() != first, timeout=3)
            live = None
            assert b.changed.wait_for(lambda: not preview(), timeout=3)
            live = np.full((60, 80, 3), 190, np.uint8)
    elif fault == "bounds":
        b._scan_config["xy_travel_box_steps"] = [-1, 1, -1, 1]
    elif fault == "signal":
        live = None
    elif fault == "position":
        mark_unknown(b.position_path, run_id=b.session, reason="audit")
    elif fault == "stop":
        send(b, "stop")
    state, ids = answer_until_idle(b, timeout=25)
    for key, number in [("prompts", len(ids)), ("moves", moves(board)),
                        ("captures", captures), ("arms", arm_count(board))]:
        record_property(key, number)
    if fault == "normal":
        assert len(ids) == 1 and captures == plan.total == 35
        assert arm_count(board) == moves(board) == 34
        assert state["phase"] == "review" and not state.get("scan_preview")
    elif fault in ("upper", "supply", "second_arm"):
        assert len(ids) == moves(board) == 1 and captures == 2
        if fault == "upper":
            assert "中止扫描" in state["error"]
    else:
        assert moves(board) == 0 and captures == 1
        assert len(ids) == int(fault not in ("stop", "first_frame"))
    if fault in ("signal_arm", "second_arm", "bounds_arm", "mode_arm"):
        assert "JOG_AUTHORIZATION_REVOKED" not in state["error"]
        assert ("相机" if fault in ("signal_arm", "second_arm") else "行程") in state["error"]


@pytest.mark.parametrize("change", ["camera", "power", "mode", "bounds"])
def test_preflight_change(focused_rig, monkeypatch, change, record_property):
    b, board, _ = focused_rig
    fixture_scan_plan(monkeypatch)
    action(b, "scan.skipFocus")
    launch = b._launch

    def intercept(operation):
        # Between the request preflight and its worker, replace exactly one input.
        if change == "camera":
            monkeypatch.setattr(b, "_camera_provider", SimpleNamespace(**vars(b._camera_provider)))
        elif change == "power":
            monkeypatch.setattr(b, "_power_identity", ("fake-restart", 1))
        elif change == "mode":
            monkeypatch.setattr(b, "mode", "mock")
        else:
            b._scan_config["xy_travel_box_steps"] = [-1, 1, -1, 1]
        launch(operation)

    monkeypatch.setattr(b, "_launch", intercept)
    send(b, "detect", {"size_mm": 3, "focus_first": True})
    state, ids = answer_until_idle(b)
    record_property("moves", moves(board))
    record_property("prompts", len(ids))
    assert not ids and not moves(board) and not arm_count(board)
    assert not state["armed"] and "重新武装" in state["error"]
