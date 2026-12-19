"""Offline checks of B1 sample grouping, category archives and native camera refresh."""

from hashlib import sha256
import json

import numpy as np
import pytest

from demo.capture_store import CaptureStore
from demo.dataset_capture import complete_group, dataset_filename, new_group
from demo.mv_camera import MindVisionFrames
from test_capture_store import PNG, wait_for
from test_mv_camera import _SDK, _assert_released, _loader, _until


REGISTRATION = {"design_id": "D1", "batch_id": "B1", "resin_batch": "R1"}
B1_PHOTO = "mock-20261203T093000Z-0123456789.png"


def _hashes(directory):
    return {path.name: sha256(path.read_bytes()).hexdigest() for path in directory.iterdir()}


@pytest.mark.parametrize(
    ("category", "archive_class", "identifiers", "prefix"),
    [
        ("已固化的标准件", "cured_standard", {}, ""),
        ("未固化", "uncured", {"part_id": "件01", "device": "MV01", "setup_id": "S-02"},
         "part-件01__device-MV01__setup-S-02__"),
        ("未固化", "uncured", {"part_id": "", "device": "", "setup_id": ""}, ""),
    ],
)
def test_open_capture_close_and_publish_one_category(tmp_path, category, archive_class, identifiers, prefix):
    local = tmp_path / "local"
    archive = tmp_path / "archive"
    archive.mkdir()
    store = CaptureStore(local, archive_dir=archive, retry_seconds=0.025)
    try:
        group = new_group({**REGISTRATION, **identifiers, "category": category})
        directory, fallback = store.open_dataset(group)
        assert not fallback
        assert directory == local / "dataset_inbox" / group["group_id"]
        source_file = B1_PHOTO.replace("mock-", "camera-")
        filename = dataset_filename(group, source_file)
        assert filename.encode("utf-8") == (prefix + source_file).encode("utf-8")
        metadata = {"file": filename, "role": "pre_develop", "source": "camera"}
        assert store.save_dataset_photo(directory, PNG, metadata) == directory / filename
        destination = archive / "dataset_inbox" / group["group_id"]
        wait_for(lambda: store.dataset_snapshot()["archive_ready"])
        assert not destination.exists()
        assert store.recover_open_dataset() == (directory, group)

        finished = complete_group(group, {"notes": "offline fixture"})
        store.close_dataset(directory, finished)
        categorized = destination / archive_class
        assert not destination.exists()
        assert not store.dataset_snapshot()["archive_pending"]
        store.selection_send(group["group_id"], [filename])
        wait_for(lambda: store.selection_list()["groups"][0]["state"] == "published")
        assert set(destination.iterdir()) == {categorized}
        sidecar_name = filename.removesuffix(".png") + ".json"
        manifest_name = prefix + "group.json"
        assert set(path.name for path in directory.iterdir()) == {filename, sidecar_name, manifest_name}
        assert set(_hashes(directory)) == set(_hashes(categorized))
        assert (directory / filename).read_bytes() == (categorized / filename).read_bytes() == PNG
        assert json.loads((categorized / sidecar_name).read_text(encoding="utf-8")) == metadata
        published = json.loads((categorized / manifest_name).read_text(encoding="utf-8"))
        submission = published.pop("workbench")
        assert submission["photos"] == [dict(file=filename, sha256=sha256(PNG).hexdigest())]
        assert published == finished
        assert finished["category"] == category
        assert store.recover_open_dataset() == (None, None)
    finally:
        store.close()


def test_unsubmitted_group_is_preserved_locally_on_restart_after_archive_outage(tmp_path):
    local = tmp_path / "local"
    archive = tmp_path / "archive"
    group = new_group({**REGISTRATION, "category": "未固化", "device": "MV02"})
    filename = dataset_filename(group, B1_PHOTO)
    store = CaptureStore(local, archive_dir=archive, retry_seconds=0.025)
    try:
        directory, _ = store.open_dataset(group)
        store.save_dataset_photo(directory, PNG, {"file": filename, "role": "golden_clean"})
        store.close_dataset(directory, group)
        assert store.dataset_snapshot()["archive_pending"] == 0
        before = _hashes(directory)
    finally:
        store.close()

    archive.mkdir()
    restarted = CaptureStore(local, archive_dir=archive, retry_seconds=0.025)
    try:
        destination = archive / "dataset_inbox" / group["group_id"] / "uncured"
        wait_for(lambda: restarted.dataset_snapshot()["archive_ready"])
        assert not destination.exists()
        assert before == _hashes(directory)
        restored = restarted.selection_list()["groups"][0]
        assert restored["state"] == "local" and restored["category"] == "未固化"
    finally:
        restarted.close()


def test_historic_b1_group_keeps_original_names_without_automatic_archiving(tmp_path):
    archive = tmp_path / "archive"
    archive.mkdir()
    legacy = {**REGISTRATION, "group_id": "grp-20261202-P99-1234", "part_id": "P99",
              "created_at": "2026-12-02T12:00:00+08:00", "device": "Prior camera description"}
    store = CaptureStore(tmp_path / "local", archive_dir=archive, retry_seconds=0.025)
    try:
        directory, _ = store.open_dataset(legacy)
        assert store.recover_open_dataset() == (directory, legacy)
        assert dataset_filename(legacy, B1_PHOTO) == B1_PHOTO
        store.save_dataset_photo(directory, PNG, {"file": B1_PHOTO, "role": "recheck"})
        finished = complete_group(legacy, {"device": "Historical B1 permits a late device description"})
        store.close_dataset(directory, finished)
        destination = archive / "dataset_inbox" / legacy["group_id"]
        wait_for(lambda: store.dataset_snapshot()["archive_ready"])
        assert not destination.exists()
        assert store.selection_list()["groups"][0]["photos"][0]["file"] == B1_PHOTO
        archived = json.loads((directory / "group.json").read_text(encoding="utf-8"))
        assert archived == finished
        assert "category" not in archived
    finally:
        store.close()


def test_category_is_required_and_open_filename_identity_is_immutable(tmp_path):
    with pytest.raises(ValueError, match="category"):
        new_group(REGISTRATION)
    with pytest.raises(ValueError, match="请选择"):
        new_group({**REGISTRATION, "category": "uncured"})
    with pytest.raises(ValueError, match="setup_id"):
        new_group({**REGISTRATION, "category": "未固化", "setup_id": "../other"})
    group = new_group({**REGISTRATION, "category": "未固化", "part_id": "P01"})
    with pytest.raises(ValueError):
        complete_group(group, {"part_id": "P02"})

    store = CaptureStore(tmp_path / "local")
    try:
        directory, _ = store.open_dataset(group)
        with pytest.raises(ValueError, match="filename"):
            store.save_dataset_photo(directory, PNG, {"file": B1_PHOTO, "role": "pre_develop"})
        with pytest.raises(ValueError, match="关组登记"):
            store.close_dataset(directory, {**group, "category": "已固化的标准件"})
        assert store.recover_open_dataset() == (directory, group)
    finally:
        store.close()


def test_native_refresh_does_not_replace_bounded_preview_or_alias_sdk_memory():
    class NativeSDK(_SDK):
        width, height = 3088, 2064

        def CameraSetExposureTime(self, handle, exposure):
            self.exposure = exposure
            return super().CameraSetExposureTime(handle, exposure)

        def CameraSetAnalogGain(self, handle, gain):
            self.gain = gain
            return super().CameraSetAnalogGain(handle, gain)

        def CameraGetExposureTime(self, handle):
            self._record("read_exposure", handle)
            return self.exposure

        def CameraGetAnalogGain(self, handle):
            self._record("read_gain", handle)
            return self.gain

        def CameraGetAnalogGainX(self, handle):
            self._record("read_gain_ratio", handle)
            return self.gain / 4

        def CameraClearBuffer(self, handle):
            self._record("clear_capture", handle)
            return 0

        def CameraGetImageBuffer(self, handle, timeout):
            pointer, head = super().CameraGetImageBuffer(handle, timeout)
            head.uiExpTime = self.exposure
            head.fAnalogGain = self.gain / 4
            return pointer, head

    sdk = NativeSDK()
    camera = MindVisionFrames(sdk_loader=_loader(sdk))
    try:
        first = _until(camera.capture_sample)
        assert first.frame.shape == (684, 1024, 3)
        native = camera.refresh_capture_frame(timeout=3, full_resolution=True)
        assert native.sequence > first.sequence
        assert native.frame.shape == (2064, 3088, 3)
        assert not native.frame.flags.writeable
        assert (native.exposure_us, native.gain) == (20000, 4)
        preview = camera.capture_sample()
        assert preview.sequence >= native.sequence
        assert preview.frame.shape == first.frame.shape
        retained_pixels = native.frame.copy()

        bounded = camera.refresh_capture_frame(timeout=3)
        assert bounded.sequence > native.sequence
        assert bounded.frame.shape == first.frame.shape
        assert np.array_equal(native.frame, retained_pixels)
        assert sdk.args_for("clear_capture") == [(sdk.handle,), (sdk.handle,)]
    finally:
        camera.close()
    _assert_released(sdk)
