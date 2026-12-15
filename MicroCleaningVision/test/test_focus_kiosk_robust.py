"""No camera, no serial ports. End-to-end from kiosk actions to a simulated board."""
from hashlib import sha256
import json
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from demo.autofocus import FocusConfig, FocusSourceError, _peak
from demo.focus_observation import FocusFrames, low_confidence_message
from demo.web_bridge import IntentError
from test_focus_run_authorization import (
    focused_rig, offline_only, rig, _failed, _finish, _pulses, _reply, _request,
)
from test_scan_workflow import answer_until_idle, send


def test_original_edge_case_is_a_band_not_a_one_point_maximum():
    # A score-only observation. Never interpolate this into a synthetic ground truth.
    cfg = FocusConfig.from_config()
    rows = [dict(z_um=z, score=s) for z, s in zip(
        (105, 125, 150, 175, 200, 225, 250, 275, 300),
        (13.4, 13.8, 12., 11.9, 11.9, 11.8, 11.8, 11.8, 11.9))]
    assert max(rows, key=lambda r: r["score"])["z_um"] == 125
    assert 13.8 * cfg.peak_band_fraction == pytest.approx(13.386)
    assert _peak(rows, cfg) == (None, 13.8, 0., "peak_at_sweep_edge")


@pytest.mark.parametrize("archive", [False, True])
def test_first_frame_precedes_movement_and_final_height_is_verified(focused_rig, archive, monkeypatch):
    # This is the success path. Keep real PNG writes and verify every file,
    # without requiring the host's temporary volume to have 1 GiB to spare.
    monkeypatch.setattr("demo.focus_observation._disk_free", lambda folder: 2 * 1024**3)
    b, board, _ = focused_rig
    assert b.snapshot()["focus_requirements"]["strategy"] == "robust"
    assert not b._save_focus_stack
    b._save_focus_stack = archive
    capture = b._camera_provider.refresh_capture_frame
    positions = []

    def read(**kw):
        assert kw["full_resolution"] is True
        positions.append(b.sink.position().z_steps)
        frame = capture(**kw)
        frame.sequence = 2 * len(positions)
        return frame

    b._camera_provider.refresh_capture_frame = read
    origin = b.sink.position().z_steps
    token = _request(b)
    assert positions == [origin] and not _pulses(board)
    _reply(b, token)
    state = _finish(b)
    focus = state["scan_focus"]
    assert focus["status"] == "focused", (focus["message"], focus["reason"])
    assert focus["Z_focus"] == focus["current_z_um"] == state["position"]["z_steps"]
    assert positions[-2:] == [focus["Z_focus"]] * 2
    record = json.loads((b.root / focus["record"]).read_bytes())
    assert record["confirmation_count"] == 1 and record["run_approved"]
    assert record["travel_um"] <= 600
    assert record["samples"][0]["phase"] == "origin"
    assert record["samples"][-1]["phase"] == focus["activity"] == "verify"
    assert focus["peak_z_um"] in positions
    details = record["observations"]
    assert [m["z_steps"] for m in details["frames"]] == positions
    assert not details["warning"] and details["save_requested"] is archive
    folder = b.root / "focus-stacks" / record["attempt_id"]
    assert folder.exists() is archive
    for i, frame in enumerate(details["frames"]):
        assert frame["sequence"] == 2 * (i+1)
        if archive:
            content = (folder / frame["file"]).read_bytes()
            assert sha256(content).hexdigest() == frame["sha256"]
            assert list(cv2.imdecode(np.frombuffer(content, np.uint8), 0).shape[::-1]) == frame["frame_size"]
        else:
            assert "file" not in frame


@pytest.mark.parametrize("case", ["stale", "size", "camera", "lost", "gain"])
def test_no_reflex_motion_when_input_is_invalid(focused_rig, case):
    b, board, _ = focused_rig
    capture = b._camera_provider.refresh_capture_frame
    shots = []

    def read(**kw):
        shot = capture(**kw)
        shots.append(len(_pulses(board)))
        shot.sequence = 1 if case == "stale" else len(shots)
        if len(shots) == 2 and case == "size":
            shot.frame = shot.frame[1:]
        return shot

    b._camera_provider.refresh_capture_frame = read
    token = _request(b)
    if case == "camera":
        b._camera_provider = SimpleNamespace(**vars(b._camera_provider))
    if case == "lost":
        board.on_arm = lambda: setattr(b._camera_provider, "preview", lambda: None)
    if case == "gain":
        board.on_arm = lambda: setattr(b._camera_provider, "capture_settings", lambda: (20000, 5))
    _reply(b, token)
    state = _finish(b)
    _failed(state)
    if case in ("stale", "size"):
        assert len(shots) == 2 and shots[-1] > 0 and len(_pulses(board)) == shots[-1]
    else:
        assert not _pulses(board)
    assert not state["scan_focus"].get("recovery_z_um")


def test_flat_cannot_unlock_scanning_and_recovers_only_once(focused_rig):
    b, board, _ = focused_rig
    origin = b.sink.position().z_steps
    b._camera_provider.refresh_capture_frame = lambda **kw: SimpleNamespace(
        frame=np.full((96, 128), 112, np.uint8), exposure_us=20000, gain=4)
    send(b, "scan.focus")
    state, prompts = answer_until_idle(b)
    f = state["scan_focus"]
    assert f["status"] == "low_confidence" and f["Z_focus"] is None
    assert f["recovery_target"] == "origin" and f["recovery_z_um"] == origin
    assert state["position"]["z_steps"] == origin and "起点" in f["message"]
    assert len(prompts) == 1
    assert len(_pulses(board)) <= 100
    with pytest.raises(IntentError):
        send(b, "detect", {"size_mm": 3, "focus_first": True})


def test_observation_is_optional_and_cannot_reuse_a_stale_frame(tmp_path, monkeypatch):
    frames = FocusFrames(tmp_path / "archive")
    shot = SimpleNamespace(frame=np.zeros((96,128),np.uint8), gain=0, exposure_us=200000, sequence=3)
    monkeypatch.setattr("demo.focus_observation._disk_free", lambda folder: 10)
    frames.observe(shot, 200)
    assert frames.summary()["warning"] and not list(tmp_path.rglob("*.png"))
    for seq in (2, 3, None, True):
        shot.sequence = seq
        with pytest.raises(FocusSourceError) as err:
            frames.observe(shot, 200)
        assert err.value.reason == "FOCUS_FRAME_STALE"
    assert len(frames.trace) == 1


def test_low_score_never_claims_focus_or_unverified_hardware():
    note = low_confidence_message(dict(reason="coarse_peak_at_sweep_edge",
        recovery_target="candidate", recovery_z_um=125, recovery_verified=False))
    assert "候选" in note and "边界" in note and "未核实" in note and "已对焦" not in note


@pytest.mark.parametrize("fault", ["stop", "capture"])
def test_never_move_if_initial_snapshot_is_interrupted(focused_rig, fault):
    from threading import Event

    b, board, _ = focused_rig
    entered, release = Event(), Event()
    original = b._camera_provider.refresh_capture_frame

    def freeze(**kw):
        entered.set()
        assert release.wait(6)
        if fault == "capture":
            raise TimeoutError("offline camera interruption")
        return original(**kw)

    b._camera_provider.refresh_capture_frame = freeze
    send(b, "scan.focus")
    try:
        assert entered.wait(4)
        assert not b.snapshot()["confirmation"] and not _pulses(board)
        if fault == "stop":
            send(b, "stop")
    finally:
        release.set()
    state = _finish(b)
    _failed(state)
    assert not _pulses(board) and not any(c == "ARM" for _, c in board.transfers)
    assert not state["scan_focus"].get("recovery_target")


def test_stop_during_optical_retreat_must_not_send_followup(focused_rig):
    b, board, _ = focused_rig
    # Trigger cancellation at the start of the actual recovery, not on the first sweep.
    import demo.autofocus as af
    from unittest.mock import patch

    initial = b.sink.position().z_steps
    b._camera_provider.refresh_capture_frame = lambda **kw: SimpleNamespace(
        frame=np.full((96, 128), 112, np.uint8), exposure_us=20000, gain=4)
    real_move = af._FocusRun.move
    cut = []

    def stop_at_recovery(run, target, phase):
        if phase in ("focus_setup", "focus_approach") and run.report["status"] == "low_confidence":
            cut.append(len(_pulses(board)))
            send(b, "stop")
        return real_move(run, target, phase)

    with patch.object(af._FocusRun, "move", stop_at_recovery):
        send(b, "scan.focus")
        state, prompts = answer_until_idle(b, timeout=20)
    assert initial is not None and len(prompts) == 1
    assert cut == [len(_pulses(board))] and cut[0] > 0
    _failed(state)
    assert not state["armed"] and state["stopped"] and not state["scan_focus"].get("recovery_target")


@pytest.mark.parametrize("event", ["stop", "disarm", "timeout", "lost_preview"])
def test_recheck_before_focus_record_is_published(focused_rig, monkeypatch, event):
    from demo import web_bridge as wb

    b, board, now = focused_rig
    digest = wb.evidence_store.digest
    seen = []

    def interrupt(path):
        if path.parent == b.root / "focus" and not seen:
            assert not list(path.parent.glob("*.json"))
            seen.append(len(_pulses(board)))
            if event == "timeout":
                now[0] += 3600
            elif event == "lost_preview":
                b._camera_provider.preview = lambda: None
            else:
                send(b, event)
        return digest(path)

    monkeypatch.setattr(wb.evidence_store, "digest", interrupt)
    _reply(b, _request(b))
    state = _finish(b)
    _failed(state)
    f = state["scan_focus"]
    path = b.root / f["record"]
    disk = json.loads(path.read_bytes())
    assert f["record_sha256"] == digest(path)
    assert seen == [len(_pulses(board))]
    assert disk["status"] == f["status"] and disk["reason"] == f["reason"]
    assert disk["z_focus_um"] is None and not b._same_scan_origin(b.sink.position(), f)


def test_real_workflow_refuses_legacy_adaptive_override(rig):
    from test_focus_run_authorization import FocusBoard
    from test_z_soft_limit import _focus_target

    b, board = rig(board=FocusBoard())
    _focus_target(b)
    with b.lock:
        b.state["workflow"] = dict(stage="ready", page=3, run_id="c"*24, visits=[], decisions=[])
    with pytest.raises(IntentError) as err:
        send(b, "workflow.adaptive", {"enabled": True})
    assert err.value.code == "FOCUS_STRATEGY" and b._focus_config.search_mode == "robust"
