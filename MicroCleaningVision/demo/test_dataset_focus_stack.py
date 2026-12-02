"""Bridge regression for gated focus scanning with Mock motion and camera."""

from pathlib import Path
import json

import cv2
import numpy as np
import pytest

from demo.dataset_acquisition import AcquisitionError, focus_plan
from demo.dataset_exposure import acquisition_config
from demo.test_dataset_capture import (
    SIDECAR_KEYS, answer, capture_photo, digest_directory, make_bridge, open_camera, open_group,
    read_json, send, wait_for,
)
from demo.web_bridge import IntentError


def start_focused_bridge(make_bridge):
    bridge = make_bridge()
    open_camera(bridge)
    send(bridge, "zero")
    answer(bridge)
    send(bridge, "arm", {"mode": "session"})
    send(bridge, "jog", {"direction": "UP", "steps": 100})
    answer(bridge)
    assert bridge.snapshot()["position"]["z_steps"] == 100
    assert bridge.snapshot()["arm_mode"] == "session"
    return bridge


def pending_confirmation(bridge, last_id=None):
    def pending():
        state = bridge.snapshot()
        confirm = state["confirmation"]
        if confirm is not None and confirm["id"] != last_id:
            return confirm
        assert state["dataset"]["scan"]["status"] == "running", state["dataset"]["scan"]
        return None

    wait_for(pending)
    return pending()


def assert_photo_measurements(record, photo):
    gray = cv2.imdecode(np.frombuffer(photo.read_bytes(), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    assert gray is not None
    assert record["focus_score"] == round(float(cv2.Laplacian(gray, cv2.CV_64F).var()), 1)
    assert record["mean_gray"] == pytest.approx(gray.mean())
    assert record["p95_gray"] == pytest.approx(np.percentile(gray, 95))
    assert record["saturation_ratio"] == pytest.approx((gray == 255).mean())


def test_mock_21_point_scan_confirms_each_move_and_publishes_complete_group(make_bridge, tmp_path):
    bridge = start_focused_bridge(make_bridge)
    group_id = open_group(bridge, group_type="focus_stack")
    local = tmp_path / "local-captures" / "dataset_inbox" / group_id
    archive_root = tmp_path / "archive"
    archive_root.mkdir()
    archive = archive_root / "dataset_inbox" / group_id
    before_writes = len(bridge.serial.writes)

    assert send(bridge, "dataset.scan", {"group_id": group_id})["accepted"]
    previous = None
    for index in range(21):
        pending = pending_confirmation(bridge, previous)
        previous = pending["id"]
        assert pending["kind"] == "motion"
        assert len(list(local.glob("*.png"))) == index
        assert not archive.exists()
        send(bridge, "confirm", {"id": previous, "answer": True})
    wait_for(lambda: bridge.snapshot()["dataset"]["scan"]["status"] != "running")

    state = bridge.snapshot()["dataset"]
    assert state["scan"]["status"] == "complete", state["scan"]
    assert state["scan"]["captured"] == state["scan"]["total"] == 21
    assert state["exposure"]["status"] == "qualified"
    assert 1 <= len(state["exposure"]["frames"]) <= 5
    assert state["scan"]["settings"] == state["exposure"]["settings"]
    assert state["archive_pending"] == 0
    assert not archive.exists()
    assert [line for line in bridge.serial.writes[before_writes:] if line.startswith(b"PULSEZ ")] == (
        [b"PULSEZ 50 DOWN\r\n"] + [b"PULSEZ 5 UP\r\n"] * 20)
    assert read_json(local / "group.json")["group_type"] == "focus_stack"
    local_hashes = digest_directory(local)
    assert len(local_hashes) == 43
    photos = sorted((read_json(sidecar) for sidecar in local.glob("mock-*.json")),
                    key=lambda photo: photo["stage_z"])
    assert len(photos) == 21
    assert [photo["stage_z"] for photo in photos] == pytest.approx([z / 1000 for z in range(50, 151, 5)])
    for photo in photos:
        assert set(photo) == SIDECAR_KEYS
        assert (photo["role"], photo["source"]) == ("focus_frame", "mock")
        assert (photo["stage_x"], photo["stage_y"]) == (0, 0)
        assert {key: photo[key] for key in state["scan"]["settings"]} == state["scan"]["settings"]
        assert_photo_measurements(photo, local / photo["file"])

    assert send(bridge, "dataset.close", {"group_id": group_id})["accepted"]
    wait_for(lambda: archive.is_dir() and bridge.snapshot()["dataset"]["archive_pending"] == 0)
    assert digest_directory(archive) == digest_directory(local) == local_hashes


def test_stop_preserves_partial_scan_locally_and_keeps_it_out_of_archive(make_bridge, tmp_path):
    bridge = start_focused_bridge(make_bridge)
    group_id = open_group(bridge, group_type="focus_stack")
    local_root = tmp_path / "local-captures"
    local = local_root / "dataset_inbox" / group_id
    archive_root = tmp_path / "archive"
    archive_root.mkdir()

    scan = {"group_id": group_id}
    send(bridge, "dataset.scan", scan)
    first = pending_confirmation(bridge)["id"]
    send(bridge, "confirm", {"id": first, "answer": True})
    second = pending_confirmation(bridge, first)["id"]
    with pytest.raises(IntentError) as error:
        send(bridge, "dataset.close", scan)
    assert error.value.code == "FOCUS_SCAN_BUSY"
    with pytest.raises(IntentError):
        send(bridge, "light.set", {"percent": 60})
    assert send(bridge, "stop")["accepted"]
    wait_for(lambda: bridge.snapshot()["dataset"]["scan"]["status"] != "running")
    dataset = bridge.snapshot()["dataset"]
    assert dataset["scan"]["status"] == "cancelled"
    assert dataset["scan"]["captured"] == 1
    with pytest.raises(IntentError):
        send(bridge, "confirm", {"id": second, "answer": True})

    original = digest_directory(local)
    assert len(original) == 3
    closed = send(bridge, "dataset.close", scan)
    retained = local_root / "dataset_aborted" / group_id
    assert Path(closed["retained_locally"]) == retained
    assert digest_directory(retained) == original
    assert not local.exists()
    assert not (archive_root / "dataset_inbox" / group_id).exists()
    assert bridge.snapshot()["dataset"]["archive_pending"] == 0
    assert read_json(local_root / "dataset_reports" / group_id / "focus-scan.json")["status"] == "cancelled"


def test_real_scan_plan_requires_measured_calibration_and_derives_stride_from_config():
    position = {"known": True, "x_steps": -3, "y_steps": 15, "z_steps": 1000}
    defaults = acquisition_config("dataset_focus_stack")
    with pytest.raises(AcquisitionError, match="z_pulses_per_mm") as error:
        focus_plan(defaults, "real", position)
    assert error.value.code == "FOCUS_CONFIG_INVALID"

    config = {**defaults, "z_pulses_per_mm": 2400}
    real = focus_plan(config, "real", position)
    mock = focus_plan(config, "mock", position)
    assert real.positions == range(880, 1121, 12)
    assert mock.positions == range(950, 1051, 5)
    assert real.xy == (-3, 15) and real.pulses_per_mm == 2400
    with pytest.raises(AcquisitionError) as error:
        focus_plan(config, "real", {**position, "z_steps": 0})
    assert error.value.code == "FOCUS_Z_RANGE"


def test_process_dark_mock_frame_tunes_before_saving_and_keeps_frame_audit(make_bridge, tmp_path):
    bridge = make_bridge()
    group_id = open_group(bridge)
    assert bridge.snapshot()["dataset"]["group"]["group_type"] == "process"
    open_camera(bridge)
    send(bridge, "light.set", {"percent": 0})
    gray = np.tile(np.arange(20, 61, dtype=np.uint8), (10, 1))
    dark_frame, focus = bridge._encode_frame(cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR))
    with bridge.lock:
        bridge.state.update(frame=dark_frame, focus=focus)

    saved = capture_photo(bridge, group_id, "pre_develop")
    assert saved["accepted"] and saved["evidence"] == "mock"
    photo = Path(saved["path"])
    sidecar = read_json(photo.with_suffix(".json"))
    assert sidecar["mean_gray"] == 140 and sidecar["light_percent"] == 50
    assert_photo_measurements(sidecar, photo)
    report = bridge.snapshot()["dataset"]["exposure"]
    assert report["status"] == "qualified"
    assert [(sample["decision"], sample["statistics"]["mean_gray"]) for sample in report["frames"]] == (
        [("increase", 40), ("qualified", 140)])
    diagnostics = tmp_path / "local-captures" / "dataset_reports" / group_id
    assert list(diagnostics.glob("*.exposure.json"))
    assert read_json(next(diagnostics.glob("*.exposure.json"))) == report


def test_process_exposure_failure_does_not_publish_a_photo(make_bridge, tmp_path):
    bridge = make_bridge()
    group_id = open_group(bridge)
    open_camera(bridge)
    frame, score = bridge._encode_frame(np.zeros((20, 20, 3), dtype=np.uint8))
    with bridge.lock:
        bridge.state.update(frame=frame, focus=score)

    with pytest.raises(IntentError) as error:
        capture_photo(bridge, group_id, "pre_develop")
    assert error.value.code == "EXPOSURE_FAILED"
    local = tmp_path / "local-captures"
    assert set(digest_directory(local / "dataset_inbox" / group_id)) == {"group.json"}
    report = bridge.snapshot()["dataset"]["exposure"]
    assert report["status"] == "exposure_failed" and 1 <= len(report["frames"]) <= 5
    assert read_json(next((local / "dataset_reports" / group_id).glob("*.exposure.json"))) == report


def test_open_group_without_group_type_recovers_as_process(make_bridge, tmp_path):
    first = make_bridge()
    group_id = open_group(first)
    first.close()
    manifest = tmp_path / "local-captures" / "dataset_inbox" / group_id / "group.json"
    legacy = read_json(manifest)
    del legacy["group_type"]
    manifest.write_text(json.dumps(legacy), encoding="utf-8")
    bridge = make_bridge()
    assert bridge.snapshot()["dataset"]["group"] == {**legacy, "group_type": "process"}
    open_camera(bridge)
    assert capture_photo(bridge, group_id, "golden_clean")["accepted"]
