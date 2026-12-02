"""Autofocus acceptance tests with the production bridge and substituted hardware."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import monotonic, sleep
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from demo.autofocus import FocusConfig, run_focus
from demo.autofocus_bridge import BridgeFocusSource, Optics, _targets
from demo.autofocus_recognition import recognition_output_path
from demo.dataset_capture import preview_gray
from demo.test_dataset_capture import answer, digest_directory, make_bridge, open_camera, open_group, read_json, send, wait_for
from demo.web_bridge import IntentError


def ready_bridge(make_bridge):
    bridge = make_bridge(autofocus={"settle_seconds": 0})
    open_camera(bridge)
    send(bridge, "zero")
    answer(bridge)
    send(bridge, "arm", {"mode": "session"})
    send(bridge, "jog", {"direction": "UP", "steps": 500})
    answer(bridge)
    return bridge


def confirm_until(bridge, done, *, last_id=None):
    deadline = monotonic() + 25
    confirmations = []
    while not done():
        assert monotonic() < deadline, "autofocus did not reach its expected checkpoint"
        pending = bridge.snapshot()["confirmation"]
        if pending is not None and pending["id"] != last_id:
            assert pending["kind"] == "motion"
            send(bridge, "confirm", {"id": pending["id"], "answer": True})
            last_id = pending["id"]
            confirmations.append(last_id)
        sleep(.01)
    return confirmations


def submit_batch(bridge, group_id, xs):
    args = {"group_id": group_id, "role": "pre_develop", "targets": [
        {"id": f"field-{n + 1}", "x_pulses": x, "y_pulses": 0} for n, x in enumerate(xs)]}
    result = send(bridge, "dataset.autofocus", args)
    assert result["accepted"]
    return result["batch_id"]


def batch_state(bridge):
    return bridge.snapshot()["dataset"]["autofocus"]


def batch_ended(bridge):
    return batch_state(bridge)["status"] != "running"


def test_three_views_skip_exposure_failed_keep_two_photos_and_recognize(make_bridge, monkeypatch, tmp_path):
    bridge = ready_bridge(make_bridge)
    group_id = open_group(bridge)
    archive_root = tmp_path / "archive"
    archive_root.mkdir()
    original = bridge._dataset_photo_context
    black, _ = bridge._encode_frame(np.zeros((48, 64, 3), dtype=np.uint8))

    def view_frame(*args, **kwargs):
        frame, sidecar = original(*args, **kwargs)
        return (black if bridge.position_cache["x_steps"] == 32 else frame), sidecar

    monkeypatch.setattr(bridge, "_dataset_photo_context", view_frame)
    template = [{"id": "i1", "label": "uncured_target", "mask": "masks/a.png", "confidence": .81},
                {"id": "i2", "label": "cured_structure", "mask": "masks/b.png", "confidence": .95}]

    def recognize(path, sidecar):
        assert path.is_file()
        assert sidecar["file"] == path.name
        return template

    monkeypatch.setattr(bridge, "_autofocus_recognizer", recognize)
    batch_id = submit_batch(bridge, group_id, [0, 32, 64])
    confirmations = confirm_until(bridge, lambda: batch_ended(bridge))
    assert confirmations
    assert batch_state(bridge)["status"] == "complete", batch_state(bridge)
    assert batch_state(bridge)["completed"] == 2
    root = tmp_path / "local-captures"
    group = root / "dataset_inbox" / group_id
    report = read_json(root / "dataset_reports" / group_id / f"{batch_id}.json")
    assert [row["status"] for row in report["views"]] == ["focused", "exposure_failed", "focused"]
    assert [row["x_pulses"] for row in report["views"]] == [0, 32, 64]
    assert len(list(group.glob("*.png"))) == 2
    recognized = []
    for row in report["views"]:
        if row["status"] == "exposure_failed":
            assert row["reason"] and row["z_focus_um"] is None and row["photo"] is None
            assert len(row["exposure"]["frames"]) <= 5
            continue
        assert row["z_focus_um"] is not None and row["confidence"] > 0
        assert {sample["phase"] for sample in row["focus"]["samples"]} == {"coarse", "fine"}
        assert row["recognition"] == "connected" and row["instance_count"] == 2
        photo = group / row["photo"]
        recognized.append(recognition_output_path(photo))
        assert read_json(recognized[-1]) == template
        sidecar = read_json(photo.with_suffix(".json"))
        assert sidecar["stage_z"] * 1000 == pytest.approx(row["z_focus_um"])
        assert sidecar["role"] == "pre_develop" and sidecar["source"] == "mock"
    assert len(set(recognized)) == 2
    destination = archive_root / "dataset_inbox" / group_id
    assert not destination.exists()
    send(bridge, "dataset.close", {"group_id": group_id})
    wait_for(lambda: destination.is_dir() and bridge.snapshot()["dataset"]["archive_pending"] == 0)
    assert len(digest_directory(destination)) == 5
    assert all((group / name).read_bytes() == (destination / name).read_bytes() for name in digest_directory(destination))


def test_stop_keeps_already_completed_view_and_empty_recognition(make_bridge, tmp_path):
    bridge = ready_bridge(make_bridge)
    group_id = open_group(bridge)
    batch_id = submit_batch(bridge, group_id, [0, 64, 96])
    confirm_until(bridge, lambda: batch_state(bridge)["completed"] == 1 or batch_ended(bridge))
    assert batch_state(bridge)["completed"] == 1, batch_state(bridge)
    assert send(bridge, "stop")["accepted"]
    wait_for(lambda: batch_ended(bridge))
    assert batch_state(bridge)["status"] == "cancelled"
    root = tmp_path / "local-captures"
    report = read_json(root / "dataset_reports" / group_id / f"{batch_id}.json")
    assert report["views"][0]["status"] == "focused"
    assert report["views"][0]["recognition"] == "not_connected"
    assert all(row["photo"] is None for row in report["views"][1:])
    group = root / "dataset_inbox" / group_id
    photo, = group.glob("*.png")
    assert read_json(recognition_output_path(photo)) == []
    send(bridge, "dataset.close", {"group_id": group_id})
    assert photo.is_file()


def test_camera_frame_source_with_mock_motion_scores_fresh_camera_samples(make_bridge, monkeypatch, tmp_path):
    bridge = ready_bridge(make_bridge)
    group_id = open_group(bridge)
    send(bridge, "light.set", {"percent": 40})
    original = bridge._dataset_photo_context
    seed = np.tile(np.linspace(115, 190, 64, dtype=np.uint8), (64, 1))
    seed[18:45, 18:45] = 208
    sampled_at = []

    class CameraSubstitute:
        def refresh_capture_frame(self, *, timeout):
            assert timeout > 0
            z = bridge.position_cache["z_steps"]
            sampled_at.append(z)
            sigma = abs(z - 515) / 17
            gray = cv2.GaussianBlur(seed, (0, 0), sigma) if sigma else seed
            return SimpleNamespace(frame=cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR), exposure_us=20000, gain=0)

        def close(self):
            pass

    def camera_context(*args, **kwargs):
        frame, sidecar = original(*args, **kwargs)
        sidecar.update(source="camera", exposure_us=20000, gain=0,
                       file=sidecar["file"].replace("mock-", "camera-", 1))
        return frame, sidecar

    monkeypatch.setattr(bridge, "_camera_provider", CameraSubstitute())
    monkeypatch.setattr(bridge, "_dataset_photo_context", camera_context)
    config = FocusConfig.from_config({"settle_seconds": 0})
    source = BridgeFocusSource(bridge, config, Optics(1000, 20000, 0), bridge.generation, camera=True)
    directory = tmp_path / "local-captures" / "dataset_inbox" / group_id
    assert source.prepare(directory, "pre_develop")["status"] == "qualified"
    with ThreadPoolExecutor(max_workers=1) as pool:
        request = pool.submit(run_focus, source, config)
        confirm_until(bridge, request.done)
        focus = request.result()
    assert focus["status"] == "focused", focus
    assert abs(focus["z_focus_um"] - 515) <= config.fine_step_um
    assert len(sampled_at) == len(focus["samples"]) + 1  # Fresh exposure frame plus fresh focus frames.
    photo, sidecar = source.save(directory, "pre_develop")
    assert Path(photo).is_file() and sidecar["source"] == "camera"
    assert sampled_at[-1] == focus["z_focus_um"]


def test_grid_is_serpentine_and_route_budget_rejects_before_motion(make_bridge):
    targets = _targets({"grid": {"x_pulses": [0, 32, 64], "y_pulses": [16, 32]}}, 6)
    assert [(target.x_pulses, target.y_pulses) for target in targets] == [(0, 16), (32, 16), (64, 16),
                                                                         (64, 32), (32, 32), (0, 32)]
    bridge = ready_bridge(make_bridge)
    group_id = open_group(bridge)
    before = list(bridge.serial.writes)
    with pytest.raises(IntentError) as error:
        submit_batch(bridge, group_id, [5000])
    assert error.value.code == "AUTOFOCUS_XY_LIMIT"
    assert bridge.serial.writes == before
