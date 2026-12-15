"""Integration checks using a fake board and synthetic pixels only."""
import json
from threading import Thread
from types import SimpleNamespace

import numpy as np
import pytest

from demo import calibration_wizard, xy_profile, xy_scan
from demo.web_bridge import IntentError
from test_calibration_wizard import ready, OPTIONS
from test_focus_run_authorization import focused_rig, rig, offline_only
from test_kiosk_integrity import action
from test_scan_workflow import send, answer_until_idle, fixture_scan_plan


@pytest.mark.parametrize("sx,sy", [(1, -1), (1, 1), (-1, 1), (-1, -1)])
def test_measured_signs_are_checked_for_both_axes(sx, sy):
    axes = {"x": {"direction": -sx}, "y": {"direction": -sy}}
    config = {"x_direction": sx, "y_direction": sy}
    xy_profile._check_directions(axes, config)
    for axis in "xy":
        bad = dict(axes, **{axis: {"direction": -axes[axis]["direction"]}})
        with pytest.raises(ValueError, match=axis.upper() + " 轴画面位移"):
            xy_profile._check_directions(bad, config)


def test_nonuniform_pitch_and_stage_scale_are_distinct(tmp_path):
    plan = xy_scan.plan_scan(1, 1, steps_per_mm=300, y_steps_per_mm=350,
                             field_width_mm=.5, field_height_mm=.4, frame_width_px=100,
                             frame_height_px=100, pixel_pitch_mm=.005, y_pixel_pitch_mm=.004)
    assert plan.tiles[1].x_steps == 120
    second = next(t for t in plan.tiles if t.row == 1)
    assert second.y_steps == 112 and second.top_px == 80
    result = xy_scan.execute_scan(plan, tmp_path, move_to=lambda t: True,
                                  capture=lambda t: np.zeros((100, 100), np.uint8),
                                  evidence="mock_scan", physical_effect_verified=False)
    assert result.manifest["canvas_origin_mm"] == {"x": -.25, "y": -.2}
    assert result.manifest["calibration"]["y_steps_per_mm"] == 350
    assert result.manifest["range_mm"]["height"] == plan.height_px * .004


def test_wizard_focus_is_not_sample_focus(ready):
    b, _ = ready
    with pytest.raises(IntentError):
        send(b, "scan.focus", {"calibration": False})
    assert b.snapshot()["calibration_focus"]
    with pytest.raises(IntentError, match="先结束标定"):
        send(b, "detect", {"size_mm": 3, "focus_first": True})
    send(b, "calibration.cancel")
    assert not b.snapshot()["armed"] and b.snapshot()["scan_focus"] is None


def test_profile_lifecycle_simulated_not_hardware(ready, monkeypatch):
    b, _ = ready
    # Exercise the real-data storage route solely inside this synthetic fixture.
    monkeypatch.setattr(calibration_wizard, "MindVisionFrames", type(b._camera_provider))
    action(b, "calibration.prepare", **OPTIONS)
    for axis in "xy":
        state = action(b, "calibration.capture", axis=axis)
    cal = state["calibration"]
    assert cal["status"] == "candidate", cal
    version = cal["candidate"]["version"]
    approval = dict(operator="synthetic-test", version=version, confirm=True)
    apply = dict(approval, hardware=OPTIONS["hardware"])
    with pytest.raises(IntentError):
        send(b, "calibration.apply", apply)
    action(b, "calibration.approve", **approval)
    assert b.snapshot()["xy_profile"] is None
    with pytest.raises(IntentError):
        send(b, "calibration.apply", dict(apply, hardware="different"))
    for asset in [b._cal_batch.folder / "x-validation.json", next(b._cal_batch.folder.glob("x-*.png"))]:
        original = asset.read_bytes()
        asset.write_bytes(original + b" ")
        with pytest.raises(IntentError):
            send(b, "calibration.apply", apply)
        assert not xy_profile._path(b).is_file()
        asset.write_bytes(original)
    config_bytes = b.config_path.read_bytes()
    for key, value in (("camera_gain", 101), ("camera_exposure_us", 54321),
                       ("camera_sdk_dir", "offline-other-sdk")):
        b.config_path.write_text(json.dumps(dict(json.loads(config_bytes), **{key: value})), encoding="utf8")
        assert xy_profile._configuration(b) != b.xy_startup_digest
        with pytest.raises(IntentError, match="配置"):
            send(b, "calibration.apply", apply)
        assert not xy_profile._path(b).exists()
        b.config_path.write_bytes(config_bytes)
    state = action(b, "calibration.apply", **apply)
    assert not state["armed"] and not state["position"]["known"]
    assert state["xy_profile"]["version"] == version and not state["scan_focus"]
    assert state["y_steps_per_mm"] == cal["candidate"]["axes"]["y"]["steps_per_mm"]
    b.config_path.write_text(json.dumps(dict(json.loads(config_bytes), camera_gain=101)), encoding="utf8")
    xy_profile.restore(b)
    assert b.xy_profile is None and b.xy_profile_error
    b.config_path.write_bytes(config_bytes)
    old = b._scan_config
    b._scan_config = dict(old, x_direction=-1)
    xy_profile.restore(b)
    assert b.xy_profile is None and b.xy_profile_error
    b._scan_config = old
    xy_profile.restore(b)
    assert b.xy_profile == state["xy_profile"]
    with pytest.raises(IntentError):
        send(b, "calibration.rollback", dict(approval, version="e"*24))
    path = b.root / "calibration" / "positioning.json"
    saved = path.read_bytes()
    path.write_bytes(b"[]")
    with pytest.raises(IntentError):
        send(b, "calibration.rollback", approval)
    path.write_bytes(saved)
    assert action(b, "calibration.rollback", **approval)["xy_profile"] is None
    assert [a["action"] for a in json.loads(path.read_bytes())] == ["apply", "rollback"]


def test_scan_live_preview_and_abort_on_second_arm(focused_rig, monkeypatch):
    b, board, _ = focused_rig
    plan = fixture_scan_plan(monkeypatch)
    world = xy_scan.MockScanCamera(plan)
    images = [np.zeros((72, 96, 3), dtype=np.uint8)]
    b._camera_provider.preview = lambda: images[0]
    b._camera_provider.error = None
    tiles = iter(plan.tiles)
    b._camera_provider.refresh_capture_frame = lambda **kw: SimpleNamespace(frame=world.capture(next(tiles)))
    def trip():
        if sum(line == "ARM" for _, line in board.transfers) == 2:
            board.up = True
    board.on_arm = trip
    action(b, "scan.skipFocus")
    send(b, "detect", {"size_mm": 3, "focus_first": True})
    with b.changed:
        assert b.changed.wait_for(lambda: b.snapshot()["confirmation"], timeout=6)
        assert b.snapshot()["confirmation"]["scope"] == "scan"
        b._camera_publisher = Thread(target=b._publish_camera_preview, daemon=True)
        b._camera_publisher.start()
        assert b.changed.wait_for(lambda: b.snapshot().get("scan_preview"), timeout=4)
        first = b.snapshot()["scan_preview"]
        assert first["source"] == "camera" and first["src"].startswith("data:image/jpeg")
        images[0] = np.full((72, 96, 3), 200, dtype=np.uint8)
        assert b.changed.wait_for(lambda: b.snapshot().get("scan_preview") != first, timeout=4)
        images[0] = None
        assert b.changed.wait_for(lambda: b.snapshot().get("scan_preview") is None, timeout=4)
        images[0] = np.full((72, 96, 3), 80, dtype=np.uint8)
    state, prompts = answer_until_idle(b)
    assert len(prompts) == 1 and sum(s.startswith("MOVEXY") for _, s in board.transfers) == 1
    assert not state.get("scan_preview") and not state["armed"] and state["phase"] != "review"
    record = json.loads((b.root / "scans" / state["scan"]["artifact_id"] / "scan_manifest.json").read_bytes())
    assert record["confirmation_count"] == 1 and record["segments_attempted"] == 2


@pytest.mark.parametrize("case", ["first_capture", "camera_lost", "travel_box", "arm_revoked",
                                  "arm_camera", "arm_box", "mode_changed"])
def test_scan_preconditions_still_required_after_consent(focused_rig, monkeypatch, case):
    b, board, now = focused_rig
    fixture_scan_plan(monkeypatch)
    captures = []

    def capture(**kw):
        captures.append(1)
        if case == "first_capture":
            raise TimeoutError("first frame timeout")
        return SimpleNamespace(frame=np.full((43, 64), 50, np.uint8))

    b._camera_provider.refresh_capture_frame = capture
    action(b, "scan.skipFocus")
    send(b, "detect", {"size_mm": 3, "focus_first": True})
    with b.changed:
        assert b.changed.wait_for(lambda: b.snapshot()["confirmation"] or not b.worker_busy, timeout=6)
        prompt = b.snapshot()["confirmation"]
        if case == "first_capture":
            assert not prompt
        else:
            assert prompt["scope"] == "scan"
            if case == "camera_lost":
                b._camera_provider.preview = lambda: None
            if case == "travel_box":
                b._scan_config["xy_travel_box_steps"] = [0, 1, 0, 1]
            if case == "mode_changed":
                monkeypatch.setattr(b, "mode", "mock")
            if case == "arm_camera":
                board.on_arm = lambda: setattr(b._camera_provider, "preview", lambda: None)
            if case == "arm_box":
                board.on_arm = lambda: b._scan_config.update(xy_travel_box_steps=[0, 1, 0, 1])
            if case == "arm_revoked":
                # The callback is inside the simulated serial write. Advance
                # the clock here; the controller checks it before XY dispatch.
                board.on_arm = lambda: now.__setitem__(0, now[0] + 601)
            send(b, "confirm", {"id": prompt["id"], "answer": True})
        assert b.changed.wait_for(lambda: not b.worker_busy, timeout=8)
    assert len(captures) == 1 and b.snapshot()["phase"] != "review"
    if case in ("arm_camera", "arm_box", "mode_changed"):
        error = b.snapshot()["error"] or ""
        assert ("相机" if case == "arm_camera" else "行程") in error, error
        assert "JOG_AUTHORIZATION_REVOKED" not in error
    assert not [x for _, x in board.transfers if x.startswith("MOVEXY")]
