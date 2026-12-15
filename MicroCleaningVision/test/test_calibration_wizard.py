"""Only synthetic frames and fake boards. Never open or enumerate device ports."""
from dataclasses import replace
import json
from types import SimpleNamespace

import numpy as np
import pytest

from demo import calibration_wizard as wizard
from demo import kiosk_evidence
from demo.web_bridge import IntentError
from scripts.xy_auto_calibration import measure_file
from test_focus_run_authorization import focused_rig, offline_only, rig  # noqa: F401
from test_kiosk_integrity import action
from test_scan_workflow import answer_until_idle, send

OPTIONS = dict(hardware="fixture-xy", ruler_id="simulation", pitch_um=None, method="texture")


@pytest.fixture
def ready(focused_rig, monkeypatch):
    b, board, _ = focused_rig
    b.pin = "12345678"
    action(b, "maintenance.unlock", pin=b.pin)
    assert action(b, "scan.focus", calibration=True)["scan_focus"]["status"] == "focused"
    board.transfers.clear()
    monkeypatch.setattr(wizard.xy_scan, "FRAME_HEIGHT_PX", 256)
    monkeypatch.setattr(wizard.xy_scan, "FRAME_WIDTH_PX", 256)
    sequence = 0

    def capture(*, timeout, full_resolution):
        nonlocal sequence
        assert full_resolution
        sequence += 1
        w = b.state["calibration"]["wizard"]
        axis = w["axis"]
        offset = b.sink.position().xy()["xy".index(axis)]
        repeat = w["frames"] // w["plan"]["frames_per_sweep"]
        image = wizard._synthetic(axis, offset, repeat, None)
        return SimpleNamespace(frame=image, exposure_us=20000, gain=4, sequence=sequence)

    b._camera_provider.refresh_capture_frame = capture
    return b, board


def _commands(board):
    return [line for _, line in board.transfers if line.startswith(("MOVEXY", "PULSEZ"))]


def _start(b, axis):
    send(b, "calibration.capture", {"axis": axis})
    with b.changed:
        assert b.changed.wait_for(lambda: b.snapshot()["confirmation"] or not b.worker_busy, timeout=6)
        state = b.snapshot()
        prompt = state["confirmation"]
        assert prompt and prompt["scope"] == "calibration", state.get("calibration")
        return prompt["id"]


def test_automatic_capture_uses_existing_focus_and_never_activates_synthetic(ready):
    b, board = ready
    before = b.sink.position()
    folder = b.root / "calibration" / "inbox"
    folder.mkdir(parents=True)
    (folder / "hardware.txt").write_text("other", encoding="utf8")
    action(b, "calibration.prepare", **OPTIONS)
    for axis in "xy":
        before_moves = _commands(board)
        _start(b, axis)
        assert _commands(board) == before_moves
        state, prompts = answer_until_idle(b)
        assert len(prompts) == 1
        w = state["calibration"]["wizard"]
        assert w["status"] == ("x_done" if axis == "x" else "verified"), w["message"]
        assert w["verification"][axis]["relative_error"] < .01
        assert w["frames"] == w["total"] == 3 * w["plan"]["frames_per_sweep"]
        assert b.sink.position().xy() == before.xy()
        assert b.sink.position().z_steps == before.z_steps
        assert b.sink.position().reference_epoch == before.reference_epoch
    assert not state["armed"] and state["scan_focus"] is None
    moves = _commands(board)
    assert len(moves) == 2 * w["total"] and all(cmd.startswith("MOVEXY") for cmd in moves)
    assert sum(cmd == "ARM" for _, cmd in board.transfers) == len(moves)
    candidate = state["calibration"]["candidate"]
    assert candidate["version"] == w["version"] and candidate["source"] == "synthetic"
    assert kiosk_evidence.candidate_hardware(b.root, candidate) == OPTIONS["hardware"]
    assert kiosk_evidence.hardware(b.root) == "other"
    root = b.root / "calibration" / "captures" / candidate["capture_id"]
    assert candidate["asset_hashes"] == {p.name: kiosk_evidence.digest(p) for p in root.iterdir()}
    assert {"x-validation.json", "y-validation.json", "batch.json", "hardware.txt"} <= set(candidate["asset_hashes"])
    assert len(candidate["asset_hashes"]) == 2 * w["total"] + 4
    replay = measure_file(root / "batch.json", b.root / "replay.xy-candidate.json")
    for axis in "xy":
        assert getattr(replay, axis).steps_per_mm == pytest.approx(candidate["axes"][axis]["steps_per_mm"])
        report = json.loads((root / (axis + "-validation.json")).read_bytes())
        assert report["result"] == w["verification"][axis]
        assert len(report["frames"]) == w["plan"]["frames_per_sweep"]
    with pytest.raises(IntentError):
        send(b, "calibration.approve", dict(version=w["version"], operator="test", confirm=True))
    assert not kiosk_evidence.approved(b.root)


@pytest.mark.parametrize("pitch", [10, 20, 50, 100])
def test_synthetic_ruler_plan_prevents_whole_tick_alias_and_uses_disjoint_holdout(pitch):
    plan = wizard._plan("ruler", pitch)
    assert plan["step_steps"] * 1000 / (320 * .75) < .45 * pitch
    for axis, sign in (("x", 1), ("y", -1)):
        sweeps = []
        for repeat in range(3):
            offsets = [sign * i * plan["step_steps"] for i in range(plan["frames_per_sweep"])]
            raw = [(p, wizard._synthetic(axis, p, repeat, pitch)) for p in offsets]
            sweep, _ = wizard.metrology.measure_sweep(
                axis, raw, source="synthetic", pitch_um=pitch, selected="ruler")
            sweeps.append(sweep)
        scale, independent = wizard.metrology.verify_sweeps(sweeps)
        assert len(scale.sweeps) == 2 and independent["relative_error"] < .01
        assert scale.direction == independent["direction"] == -sign
        # A single recycled image among otherwise unrelated readings must fail.
        copied = replace(sweeps[2], readings=(sweeps[0].readings[0], *sweeps[2].readings[1:]))
        with pytest.raises(ValueError, match="repeated frame"):
            wizard.metrology.verify_sweeps([*sweeps[:2], copied])
        with pytest.raises(ValueError):
            wizard.metrology.verify_sweeps([*sweeps[:2], replace(sweeps[2], steps_per_mm=640.)])


@pytest.mark.parametrize("axis,sign", [("x", 1), ("y", -1)])
@pytest.mark.parametrize("pitch", [None, 20])
@pytest.mark.parametrize("mirrored", [False, True])
def test_image_direction_tracks_signed_pulses_and_rejects_reversed_bench(axis, sign, pitch, mirrored):
    method = "texture" if pitch is None else "ruler"
    plan = wizard._plan(method, pitch)
    offsets = [sign * i * plan["step_steps"] for i in range(plan["frames_per_sweep"])]
    sweeps = []
    for repeat in range(3):
        frames = [(p, wizard._synthetic(axis, -p if mirrored else p, repeat, pitch)) for p in offsets]
        sweep, _ = wizard.metrology.measure_sweep(
            axis, frames, source="synthetic", pitch_um=pitch, selected=method)
        # Relative to the image, advancing to the next tile moves a fixed feature
        # left/up, even on Y where the signed motor ledger decreases.
        assert (sweep.readings[-1].index_px > sweep.readings[0].index_px) == mirrored
        sweeps.append(sweep)
    scale, verification = wizard.metrology.verify_sweeps(sweeps)
    assert scale.direction == verification["direction"] == (sign if mirrored else -sign)
    matching = -sign if mirrored else sign
    wizard._check_image_direction("bench", axis, matching, scale.direction)
    with pytest.raises(ValueError, match=f"{axis.upper()} 轴画面位移与扫描方向不符"):
        wizard._check_image_direction("bench", axis, -matching, scale.direction)


@pytest.mark.parametrize("axis,opposite", [("x", -1), ("y", 1)])
def test_wrong_bench_direction_stops_before_return_or_candidate(ready, monkeypatch, axis, opposite):
    b, board = ready
    # Isolate the live-only guard on a fake camera and a temporary data root.
    monkeypatch.setattr(wizard, "MindVisionFrames", type(b._camera_provider))
    b._scan_config[axis + "_direction"] = opposite
    action(b, "calibration.prepare", **OPTIONS)
    if axis == "y":
        assert action(b, "calibration.capture", axis="x")["calibration"]["status"] == "x_done"
        board.transfers.clear()
    state = action(b, "calibration.capture", axis=axis)
    cal = state["calibration"]
    assert cal["status"] == "failed" and "candidate" not in cal
    assert f"{axis.upper()} 轴画面位移与扫描方向不符" in cal["error"]
    assert not state["armed"] and state["scan_focus"] is None
    assert len(_commands(board)) == cal["wizard"]["plan"]["frames_per_sweep"] - 1
    assert b._scan_config[axis + "_direction"] == opposite


def test_axis_bounds_pin_order_and_origin_rejection(ready):
    b, board = ready
    b._scan_config["xy_travel_box_steps"] = [0, 1, -30, 30]
    with pytest.raises(IntentError, match="行程"):
        send(b, "calibration.prepare", OPTIONS)
    b._scan_config.clear()
    with pytest.raises(IntentError, match="格距"):
        send(b, "calibration.prepare", {**OPTIONS, "method": "ruler", "pitch_um": 1})
    action(b, "calibration.prepare", **OPTIONS)
    with pytest.raises(IntentError, match="顺序"):
        send(b, "calibration.capture", {"axis": "y"})
    with pytest.raises(IntentError):
        send(b, "calibration.capture", {"axis": "x", "steps": 1000})
    b.maintenance_until = 0
    with pytest.raises(IntentError, match="PIN"):
        send(b, "calibration.capture", {"axis": "x"})
    action(b, "maintenance.unlock", pin=b.pin)
    action(b, "calibration.cancel")
    assert not b.snapshot()["armed"] and b.snapshot()["scan_focus"] is None and not _commands(board)


def test_reject_skip_and_stale_focus(ready):
    b, board = ready
    prior = b.state["scan_focus"]
    b.state["scan_focus"] = {**prior, "status": "skipped"}
    with pytest.raises(IntentError, match="自动对焦"):
        send(b, "calibration.prepare", OPTIONS)
    b.state["scan_focus"] = prior
    action(b, "calibration.prepare", **OPTIONS)
    b.state["scan_focus"] = {**prior, "attempt_id": "another"}
    with pytest.raises(IntentError, match="焦点"):
        send(b, "calibration.capture", {"axis": "x"})
    assert not _commands(board)


@pytest.mark.parametrize("fault", ["declined", "stopped", "power", "frame", "frozen", "exposure"])
def test_revoke_or_stale_frame_never_causes_automatic_return(ready, fault):
    b, board = ready
    action(b, "calibration.prepare", **OPTIONS)
    token = _start(b, "x")
    first = b._camera_provider.refresh_capture_frame
    if fault == "power":
        def revoke():
            if _commands(board):
                board.power_loss_count += 1
        board.on_arm = revoke
    if fault in ("frame", "frozen", "exposure", "stopped"):
        def interrupted(**kwargs):
            if fault == "stopped":
                send(b, "stop")
            if fault == "frame":
                raise TimeoutError
            sample = first(**kwargs)
            if fault == "frozen":
                sample.sequence = 1
            if fault == "exposure":
                sample.exposure_us *= 2
            return sample
        b._camera_provider.refresh_capture_frame = interrupted
    send(b, "confirm", {"id": token, "answer": fault != "declined"})
    state, more = answer_until_idle(b)
    assert not more and not state["armed"] and not state["scan_focus"]
    assert state["calibration"]["status"] == "failed"
    assert len(_commands(board)) == (0 if fault == "declined" else 1)
    assert "candidate" not in state["calibration"]
    if fault in ("power", "stopped"):
        assert not state["position"]["known"]


def test_blank_frame_fails_before_motion_prompt(ready):
    b, board = ready
    action(b, "calibration.prepare", **OPTIONS)
    b._camera_provider.refresh_capture_frame = lambda **_: SimpleNamespace(
        frame=np.zeros((256, 256), np.uint8), exposure_us=20000, gain=4, sequence=1)
    send(b, "calibration.capture", {"axis": "x"})
    state, prompts = answer_until_idle(b)
    assert not prompts and not _commands(board)
    assert "纹理" in state["calibration"]["error"]


def test_expired_pin_cannot_release_waiting_movement_or_revive_after_unlock(ready):
    b, board = ready
    action(b, "calibration.prepare", **OPTIONS)
    token = _start(b, "x")
    b.maintenance_until = 0
    send(b, "confirm", {"id": token, "answer": True})
    state, prompts = answer_until_idle(b)
    assert not prompts and not _commands(board)
    assert state["calibration"]["status"] == "failed"
    assert "维护" in state["calibration"]["error"]
    assert not state["armed"] and not state["scan_focus"]
    action(b, "maintenance.unlock", pin=b.pin)
    with pytest.raises(IntentError):
        send(b, "confirm", {"id": token, "answer": True})
    with pytest.raises(IntentError):
        send(b, "calibration.capture", {"axis": "x"})
    action(b, "calibration.cancel")
    assert not _commands(board) and not b.snapshot()["calibration_focus"]


@pytest.mark.parametrize("change", ["reading", "png"])
def test_never_rebaseline_damaged_x_files_during_y(ready, change):
    b, board = ready
    action(b, "calibration.prepare", **OPTIONS)
    assert action(b, "calibration.capture", axis="x")["calibration"]["status"] == "x_done"
    root = b._cal_batch.folder
    if change == "reading":
        path = root / "x-validation.json"
        proof = json.loads(path.read_bytes())
        proof.update(reading={}, frames=[])
        path.write_text(json.dumps(proof), encoding="utf8")
    else:
        (root / "x-1-1.png").unlink()
    movements = _commands(board)
    send(b, "calibration.capture", {"axis": "y"})
    state, prompts = answer_until_idle(b)
    assert not prompts and _commands(board) == movements
    assert state["calibration"]["status"] == "failed"
    assert "candidate" not in state["calibration"]


@pytest.mark.parametrize("when", ["prompt", "after_arm"])
@pytest.mark.parametrize("fault", ["box", "direction", "mode", "camera", "signal"])
def test_calibration_rechecks_live_authorization_before_xy_write(ready, when, fault):
    b, board = ready
    b._scan_config["xy_travel_box_steps"] = [-10, 10, -10, 10]
    action(b, "calibration.prepare", **OPTIONS)
    token = _start(b, "x")
    original = b._camera_provider

    def change():
        if fault == "box":
            b._scan_config["xy_travel_box_steps"][:] = [-1, 1, -1, 1]
        elif fault == "direction":
            b._scan_config["x_direction"] = -1
        elif fault == "mode":
            b.mode = "mock"
        elif fault == "camera":
            b._camera_provider = SimpleNamespace(preview=original.preview)
        else:
            original.preview = lambda: None

    if when == "after_arm":
        board.on_arm = change
    else:
        change()
    try:
        send(b, "confirm", {"id": token, "answer": True})
        state, prompts = answer_until_idle(b)
        assert not prompts and not _commands(board)
        assert not state["armed"] and not state["scan_focus"]
        assert state["calibration"]["status"] == "failed"
        assert ("行程" if fault in ("box", "direction") else "相机") in state["calibration"]["error"]
        assert sum(m == "ARM" for _, m in board.transfers) == int(when == "after_arm")
    finally:
        b.mode = "real"
        b._camera_provider = original
