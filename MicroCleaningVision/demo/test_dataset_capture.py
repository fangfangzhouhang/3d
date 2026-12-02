"""Integration tests for the B1 bridge contract, with software substitutes only."""

import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
import shutil
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import cv2
import numpy as np
import pytest

from demo.capture_store import CaptureStore
from demo.web_bridge import Bridge, IntentError, VERSION


ROLES = ("pre_develop", "golden_clean", "post_spray", "recheck")
REQUIRED = {
    "part_id": "part-07",
    "design_id": "design-03",
    "batch_id": "print-09",
    "resin_batch": "resin-12",
}
OPTIONAL = {"operator", "calibration_id", "scale_um_per_px", "device", "notes"}
SIDECAR_KEYS = {
    "file", "role", "captured_at", "stage_x", "stage_y", "stage_z",
    "focus_score", "exposure_us", "gain", "light_percent", "source",
    "mean_gray", "p95_gray", "saturation_ratio",
}


def send(bridge, action, args=None, *, request_id=None):
    return bridge.submit({
        "protocol": VERSION,
        "request_id": request_id or str(uuid4()),
        "intent": action,
        "args": args or {},
    })


def wait_for(ready):
    deadline = monotonic() + 5
    while not ready():
        assert monotonic() < deadline, "Mock bridge did not reach the expected state"
        sleep(.015)


def answer(bridge):
    wait_for(lambda: bridge.snapshot()["confirmation"] is not None)
    confirmation = bridge.snapshot()["confirmation"]
    send(bridge, "confirm", {"id": confirmation["id"], "answer": True})
    wait_for(lambda: not bridge.snapshot()["busy"])


def open_group(bridge, **optional):
    assert send(bridge, "dataset.open", {**REQUIRED, **optional})["accepted"]
    return bridge.snapshot()["dataset"]["group"]["group_id"]


def open_camera(bridge):
    assert send(bridge, "camera.open")["accepted"]
    wait_for(lambda: bool(bridge.snapshot()["frame"]))


def capture_photo(bridge, group_id, role, **kwargs):
    return send(bridge, "dataset.capture", {"group_id": group_id, "role": role}, **kwargs)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest_directory(path):
    return {file.name: sha256(file.read_bytes()).hexdigest() for file in path.iterdir()}


@pytest.fixture
def make_bridge(tmp_path, monkeypatch, request):
    config = tmp_path / "kiosk.json"
    config.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("MCV_DATA_DIR", str(tmp_path / "workflow-data"))
    monkeypatch.setattr("demo.web_bridge.CaptureStore", partial(CaptureStore, retry_seconds=.03))

    def launch(*, mode="mock", **config_overrides):
        config.with_name("kiosk.local.json").write_text(json.dumps({
            "pin": "062814",
            "capture_dir": str(tmp_path / "local-captures"),
            "archive_dir": str(tmp_path / "archive"),
            **config_overrides,
        }), encoding="utf-8")
        bridge = Bridge(tmp_path / "output", config_path=config, tick=.01, mode=mode,
                        serial_port="COM987" if mode == "real" else None)
        request.addfinalizer(bridge.close)
        return bridge

    return launch


def test_four_roles_keep_contract_originals_and_local_info_after_archive_restart(make_bridge, tmp_path):
    # The nonexistent archive directory models an unavailable share.
    bridge = make_bridge(dataset_focus_threshold=1_000_000)
    group_id = open_group(bridge, operator="测试操作员")
    assert group_id.startswith("grp-")
    date_text, part_and_sequence = group_id[4:].split("-", 1)
    datetime.strptime(date_text, "%Y%m%d")
    assert part_and_sequence.startswith(REQUIRED["part_id"] + "-")
    assert part_and_sequence.removeprefix(REQUIRED["part_id"] + "-").isdecimal()
    local = tmp_path / "local-captures" / "dataset_inbox" / group_id
    archive_root = tmp_path / "archive"
    archive = archive_root / "dataset_inbox" / group_id
    assert not archive.exists()

    with pytest.raises(IntentError):
        open_group(bridge)
    with pytest.raises(IntentError):
        capture_photo(bridge, group_id, ROLES[0])
    open_camera(bridge)
    with pytest.raises(IntentError):
        capture_photo(bridge, group_id, "invalid-role")
    with pytest.raises(IntentError):
        capture_photo(bridge, "wrong-group", ROLES[0])

    preview = base64.b64decode(bridge.snapshot()["frame"].split(",", 1)[1])
    photos = []
    for role in ROLES:
        request_id = str(uuid4())
        assert capture_photo(bridge, group_id, role, request_id=request_id)["accepted"]
        assert capture_photo(bridge, group_id, role, request_id=request_id)["duplicate"]
        state = bridge.snapshot()["dataset"]
        assert state["focus_threshold"] == 1_000_000
        last = state["last_photo"]
        assert last["role"] == role
        assert last["qualified"] is False, "threshold warns without blocking capture"
        photo = local / last["file"]
        photos.append(photo)
        assert photo.read_bytes() == preview
        record = read_json(photo.with_suffix(".json"))
        assert record.keys() == SIDECAR_KEYS
        assert record["file"] == photo.name
        assert record["role"] == role
        assert record["source"] == "mock"
        assert all(record[key] is None for key in
                   ("stage_x", "stage_y", "stage_z", "exposure_us", "gain"))
        assert datetime.fromisoformat(record["captured_at"]).tzinfo is not None
        gray = cv2.imdecode(np.frombuffer(photo.read_bytes(), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        assert gray is not None
        expected_focus = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        assert record["focus_score"] == pytest.approx(expected_focus, abs=.05)
        assert record["focus_score"] == last["focus_score"]
        assert record["mean_gray"] == pytest.approx(float(gray.mean()))
        assert record["p95_gray"] == pytest.approx(float(np.percentile(gray, 95)))
        assert record["saturation_ratio"] == pytest.approx(float((gray == 255).mean()))

    close = {"group_id": group_id, "calibration_id": "cal-05", "scale_um_per_px": .2854,
             "device": "test station", "notes": "synthetic fixture"}
    request_id = str(uuid4())
    assert send(bridge, "dataset.close", close, request_id=request_id)["accepted"]
    assert send(bridge, "dataset.close", close, request_id=request_id)["duplicate"]
    assert bridge.snapshot()["dataset"]["group"] is None
    manifest = read_json(local / "group.json")
    assert manifest.keys() == REQUIRED.keys() | OPTIONAL | {"group_id", "created_at", "group_type"}
    assert manifest["group_type"] == "process"
    assert {name: manifest[name] for name in REQUIRED} == REQUIRED
    assert {name: manifest[name] for name in close} == close
    assert manifest["operator"] == "测试操作员"
    assert datetime.fromisoformat(manifest["created_at"]).tzinfo is not None
    local_files = digest_directory(local)
    assert len(set(photos)) == len(ROLES)
    assert set(local_files) == {"group.json"} | {photo.name for photo in photos} | {
        photo.with_suffix(".json").name for photo in photos
    }
    with pytest.raises(IntentError):
        capture_photo(bridge, group_id, ROLES[0])
    assert digest_directory(local) == local_files
    assert bridge.snapshot()["dataset"]["archive_pending"] == 1
    assert not archive.exists()

    bridge.close()
    resumed = make_bridge(dataset_focus_threshold=1_000_000)
    wait_for(lambda: resumed.snapshot()["dataset"]["archive_pending"] == 1)
    assert resumed.snapshot()["dataset"]["group"] is None
    assert not archive.exists()
    archive_root.mkdir()
    wait_for(lambda: archive.is_dir() and resumed.snapshot()["dataset"]["archive_pending"] == 0)
    assert digest_directory(local) == digest_directory(archive) == local_files
    assert open_group(resumed) != group_id
    assert digest_directory(local) == local_files


def test_dataset_registration_rejects_missing_invalid_and_unsafe_values(make_bridge):
    bridge = make_bridge()
    for args in (
        {key: value for key, value in REQUIRED.items() if key != "part_id"},
        {**REQUIRED, "resin_batch": "    "},
        {**REQUIRED, "part_id": "../out-of-scope"},
        {**REQUIRED, "scale_um_per_px": -1},
        {**REQUIRED, "scale_um_per_px": True},
    ):
        with pytest.raises(IntentError):
            send(bridge, "dataset.open", args)
        assert bridge.snapshot()["dataset"]["group"] is None


def test_dataset_metadata_uses_mock_position_and_written_light_setting(make_bridge, tmp_path):
    bridge = make_bridge()
    send(bridge, "zero")
    answer(bridge)
    send(bridge, "arm")
    send(bridge, "jog", {"dx": 1, "dy": -1, "steps": 32})
    answer(bridge)
    send(bridge, "arm")
    send(bridge, "jog", {"direction": "UP", "steps": 10})
    answer(bridge)
    send(bridge, "light.set", {"percent": 65})

    group_id = open_group(bridge)
    open_camera(bridge)
    assert capture_photo(bridge, group_id, ROLES[0])["accepted"]
    file = bridge.snapshot()["dataset"]["last_photo"]["file"]
    record = read_json((tmp_path / "local-captures" / "dataset_inbox" / group_id / file).with_suffix(".json"))
    assert (record["stage_x"], record["stage_y"], record["stage_z"]) == (.1, -.1, .01)
    assert record["light_percent"] == 65


def test_real_mode_keeps_camera_settings_separate_from_mock_fallback(
        make_bridge, monkeypatch, tmp_path):
    disconnected = Event()
    pixels = np.random.default_rng(12).integers(0, 256, (40, 64, 3), dtype=np.uint8)

    class CameraFixture:
        def __init__(self, *, sdk_dir, exposure_us, gain):
            self.settings = (exposure_us, 17 if gain is None else gain)

        def preview(self):
            return None if disconnected.is_set() else pixels

        @property
        def error(self):
            return "fixture camera disconnected" if disconnected.is_set() else None

        def capture_settings(self):
            return self.settings

        def close(self):
            disconnected.set()

    def reject_serial(*args, **kwargs):
        pytest.fail("dataset metadata fixture must never open a physical serial port")

    monkeypatch.setattr("demo.mv_camera.MindVisionFrames", CameraFixture)
    monkeypatch.setattr("serial.Serial", reject_serial)
    bridge = make_bridge(mode="real", camera_exposure_us=17250, camera_gain=None)
    group_id = open_group(bridge)
    open_camera(bridge)
    wait_for(lambda: bridge.snapshot()["evidence"] == "camera")
    assert capture_photo(bridge, group_id, ROLES[0])["evidence"] == "camera"
    local = tmp_path / "local-captures" / "dataset_inbox" / group_id
    file = bridge.snapshot()["dataset"]["last_photo"]["file"]
    live = read_json((local / file).with_suffix(".json"))
    assert (live["source"], live["exposure_us"], live["gain"], live["light_percent"]) == (
        "camera", 17250, 17, None)
    assert (live["stage_x"], live["stage_y"], live["stage_z"]) == (None, None, None)
    assert {key for key in SIDECAR_KEYS if key not in live} == set()

    disconnected.set()
    wait_for(lambda: bridge.snapshot()["evidence"] == "mock")
    assert capture_photo(bridge, group_id, ROLES[1])["evidence"] == "mock"
    file = bridge.snapshot()["dataset"]["last_photo"]["file"]
    fallback = read_json((local / file).with_suffix(".json"))
    assert (fallback["source"], fallback["exposure_us"], fallback["gain"]) == ("mock", None, None)


def test_dataset_open_falls_back_to_default_capture_directory(make_bridge, tmp_path):
    obstruction = tmp_path / "not-a-directory"
    obstruction.write_bytes(b"existing unrelated file")
    bridge = make_bridge(capture_dir=str(obstruction))
    group_id = open_group(bridge)
    open_camera(bridge)
    assert capture_photo(bridge, group_id, ROLES[0])["accepted"]
    assert send(bridge, "dataset.close", {"group_id": group_id})["accepted"]
    local = tmp_path / "output" / "camera-captures" / "dataset_inbox" / group_id
    assert len(digest_directory(local)) == 3
    assert obstruction.read_bytes() == b"existing unrelated file"
    assert any("回退本机默认目录" in line["message"] for line in bridge.snapshot()["logs"])


def test_restart_resumes_open_group_and_archive_publishes_complete_directory(
        make_bridge, monkeypatch, tmp_path):
    archive_root = tmp_path / "archive"
    archive_root.mkdir()
    first = make_bridge()
    group_id = open_group(first)
    open_camera(first)
    assert capture_photo(first, group_id, ROLES[0])["accepted"]
    local = tmp_path / "local-captures" / "dataset_inbox" / group_id
    first.close()

    resumed = make_bridge()
    wait_for(lambda: resumed.snapshot()["dataset"]["archive_ready"])
    assert resumed.snapshot()["dataset"]["group"]["group_id"] == group_id
    assert resumed.snapshot()["dataset"]["archive_pending"] == 0
    published = archive_root / "dataset_inbox" / group_id
    assert not published.exists()
    assert len(digest_directory(local)) == 3
    open_camera(resumed)
    assert capture_photo(resumed, group_id, ROLES[1])["accepted"]

    writing, release = Event(), Event()
    copy_file = shutil.copyfile

    def block_archive_copy(source, destination):
        if Path(source).parent == local and not writing.is_set():
            # The first entry is copied into staging while the inbox is probed.
            result = copy_file(source, destination)
            writing.set()
            assert release.wait(5), "the fixture copy was never released"
            return result
        return copy_file(source, destination)

    monkeypatch.setattr("demo.capture_store.shutil.copyfile", block_archive_copy)
    assert send(resumed, "dataset.close", {"group_id": group_id})["accepted"]
    try:
        assert writing.wait(2)
        assert resumed.snapshot()["dataset"]["archive_pending"] == 1
        assert not published.exists()
        assert list((archive_root / "dataset_inbox").iterdir()) == []
    finally:
        release.set()
    wait_for(lambda: published.is_dir() and resumed.snapshot()["dataset"]["archive_pending"] == 0)
    assert digest_directory(published) == digest_directory(local)
    assert len(digest_directory(published)) == 5


def test_failed_png_does_not_leave_a_sidecar_and_can_retry_same_request(
        make_bridge, monkeypatch, tmp_path):
    bridge = make_bridge()
    group_id = open_group(bridge)
    open_camera(bridge)
    export = bridge.capture_store._export

    def fail_save(frame, destination):
        destination.write_bytes(b"interrupted test write")
        raise PermissionError("fixture denies PNG write")

    monkeypatch.setattr(bridge.capture_store, "_export", fail_save)
    request_id = str(uuid4())
    with pytest.raises(IntentError):
        capture_photo(bridge, group_id, ROLES[0], request_id=request_id)
    directory = tmp_path / "local-captures" / "dataset_inbox" / group_id
    assert set(digest_directory(directory)) == {"group.json"}
    assert bridge.snapshot()["dataset"]["last_photo"] is None
    monkeypatch.setattr(bridge.capture_store, "_export", export)
    assert capture_photo(bridge, group_id, ROLES[0], request_id=request_id)["accepted"]
    assert len(digest_directory(directory)) == 3


def test_slow_dataset_photo_keeps_stop_and_mock_jog_responsive(make_bridge, monkeypatch):
    bridge = make_bridge()
    group_id = open_group(bridge)
    open_camera(bridge)
    send(bridge, "zero")
    answer(bridge)
    send(bridge, "arm")
    entered, release = Event(), Event()
    export = bridge.capture_store._export

    def block_save(frame, destination):
        entered.set()
        assert release.wait(5), "the fixture write was never released"
        return export(frame, destination)

    monkeypatch.setattr(bridge.capture_store, "_export", block_save)
    with ThreadPoolExecutor(max_workers=3) as pool:
        shot = pool.submit(capture_photo, bridge, group_id, ROLES[0])
        try:
            assert entered.wait(2)
            request = pool.submit(send, bridge, "jog", {"dx": 1, "dy": 0, "steps": 32})
            assert request.result(timeout=2)["accepted"]
            pool.submit(answer, bridge).result(timeout=2)
            assert pool.submit(bridge.snapshot).result(timeout=2)["position"]["x_steps"] == 32
            assert pool.submit(send, bridge, "stop").result(timeout=2)["accepted"]
            assert pool.submit(bridge.snapshot).result(timeout=2)["stopped"]
            assert not shot.done()
            close = pool.submit(send, bridge, "dataset.close", {"group_id": group_id})
            assert not close.done()
        finally:
            release.set()
        assert shot.result(timeout=2)["accepted"]
        assert close.result(timeout=2)["accepted"]
