import base64
from pathlib import Path
import shutil
from threading import Event, Thread
from time import monotonic, sleep
from unittest.mock import patch

import pytest

from demo.capture_store import CaptureStore
from demo.dataset_capture import new_group
from demo.run_package import DatasetError, export_image


PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+Z2xkAAAAASUVORK5CYII="
)
RETRY_SECONDS = 0.03


def photo(number, source="mock"):
    return f"{source}-20261201T023405Z-{number:010x}.png"


def wait_for(predicate, seconds=3):
    deadline = monotonic() + seconds
    while not predicate():
        assert monotonic() < deadline, "background photo archive did not settle"
        sleep(0.005)


def test_default_capture_preserves_bytes_without_archive(tmp_path):
    default = tmp_path / "camera-captures"
    store = CaptureStore(default)
    try:
        frame = "data:image/png;base64," + base64.b64encode(PNG).decode()
        assert store.save(frame, photo(1)) == (default / photo(1), False)
        assert (default / photo(1)).read_bytes() == PNG
        assert list(default.iterdir()) == [default / photo(1)]
        assert store.snapshot() == {
            "dir_active": str(default),
            "archive_enabled": False,
            "archive_ready": False,
            "archive_pending": 0,
        }
    finally:
        store.close()


def test_capture_uses_configured_directory_and_reports_actual_path(tmp_path):
    default = tmp_path / "camera-captures"
    configured = tmp_path / "local-volume" / "camera"
    store = CaptureStore(default, capture_dir=configured)
    try:
        assert store.snapshot()["dir_active"] == str(default)
        assert store.save(PNG, photo(2, "camera")) == (configured / photo(2, "camera"), False)
        assert (configured / photo(2, "camera")).read_bytes() == PNG
        assert store.snapshot()["dir_active"] == str(configured)
        assert not default.exists()
    finally:
        store.close()


def test_capture_falls_back_when_configured_directory_cannot_be_created(tmp_path):
    default = tmp_path / "camera-captures"
    obstruction = tmp_path / "unavailable"
    obstruction.write_bytes(b"existing user file")
    store = CaptureStore(default, capture_dir=obstruction / "photos")
    try:
        assert store.save(PNG, photo(3)) == (default / photo(3), True)
        assert (default / photo(3)).read_bytes() == PNG
        assert obstruction.read_bytes() == b"existing user file"
        assert store.snapshot()["dir_active"] == str(default)
    finally:
        store.close()


def test_capture_falls_back_when_configured_write_fails(tmp_path):
    default = tmp_path / "camera-captures"
    configured = tmp_path / "read-only"

    def fail_configured_write(frame, destination):
        if destination.parent == configured:
            destination.write_bytes(b"partial photo")
            raise PermissionError(13, "fixture made configured path unwritable")
        return export_image(frame, destination)

    store = CaptureStore(default, capture_dir=configured, export=fail_configured_write)
    try:
        assert store.save(PNG, photo(4)) == (default / photo(4), True)
        assert (default / photo(4)).read_bytes() == PNG
        assert list(configured.iterdir()) == []
        assert store.snapshot()["dir_active"] == str(default)
    finally:
        store.close()


def test_export_format_error_never_falls_back(tmp_path):
    default = tmp_path / "camera-captures"
    configured = tmp_path / "photos"
    store = CaptureStore(default, capture_dir=configured)
    try:
        with pytest.raises(DatasetError):
            store.save("data:image/png,not-base64", photo(5))
        assert list(configured.iterdir()) == []
        assert not default.exists()
    finally:
        store.close()


def test_standalone_capture_stays_local_when_archive_returns(tmp_path):
    default = tmp_path / "camera-captures"
    archive = tmp_path / "archive"
    store = CaptureStore(default, archive_dir=archive, retry_seconds=RETRY_SECONDS)
    try:
        assert store.save(PNG, photo(6)) == (default / photo(6), False)
        assert (default / photo(6)).read_bytes() == PNG
        assert store.snapshot()["archive_pending"] == 0
        assert not store.snapshot()["archive_ready"]
        assert not archive.exists()

        archive.mkdir()
        wait_for(lambda: store.dataset_snapshot()["archive_ready"])
        assert not store.snapshot()["archive_enabled"]
        assert list(archive.iterdir()) == []
        assert (default / photo(6)).read_bytes() == PNG
    finally:
        store.close()


def test_restart_never_publishes_flat_photos_from_either_local_directory(tmp_path):
    default = tmp_path / "camera-captures"
    configured = tmp_path / "local-volume"
    archive = tmp_path / "archive"
    obstruction = configured
    obstruction.write_bytes(b"fixture makes configured path unavailable")
    initial = CaptureStore(default, capture_dir=configured, archive_dir=archive, retry_seconds=RETRY_SECONDS)
    try:
        assert initial.save(PNG, photo(7))[1]
        obstruction.unlink()
        assert not initial.save(PNG, photo(8, "camera"))[1]
        assert not initial.save(PNG, photo(9))[1]
        assert initial.snapshot()["archive_pending"] == 0
    finally:
        initial.close()

    archive.mkdir()
    already_archived = archive / photo(9)
    already_archived.write_bytes(PNG)
    untouched = already_archived.stat().st_mtime_ns
    (configured / "notes.png").write_bytes(PNG)
    (default / ".interrupted.tmp").write_bytes(b"fixture incomplete file")
    resumed = CaptureStore(default, capture_dir=configured, archive_dir=archive, retry_seconds=RETRY_SECONDS)
    try:
        wait_for(lambda: resumed.dataset_snapshot()["archive_ready"] and not resumed.snapshot()["archive_pending"])
        assert set(path.name for path in archive.iterdir()) == {photo(9)}
        assert already_archived.stat().st_mtime_ns == untouched
        assert all(path.read_bytes() == PNG for path in archive.iterdir())
        assert (default / photo(7)).read_bytes() == PNG
        assert (configured / photo(8, "camera")).read_bytes() == PNG
        assert (configured / photo(9)).read_bytes() == PNG
        assert (default / ".interrupted.tmp").read_bytes() == b"fixture incomplete file"
    finally:
        resumed.close()


def _submit_one(store, index):
    group = new_group(dict(design_id="D", batch_id="B", resin_batch="R", category="未固化"))
    directory, _ = store.open_dataset(group)
    filename = photo(index, "camera")
    store.save_dataset_photo(directory, PNG, dict(file=filename, source="camera", role="pre_develop"))
    store.close_dataset(directory, group)
    store.selection_send(group["group_id"], [filename])
    return group["group_id"], directory / filename


def test_archive_copy_is_atomic_and_never_blocks_another_local_save(tmp_path):
    default = tmp_path / "camera-captures"
    archive = tmp_path / "archive"
    archive.mkdir()
    copying = Event()
    release = Event()
    second_saved = Event()
    real_copy = shutil.copyfile
    errors = []

    def slow_copy(source, destination):
        if source.name == photo(10, "camera"):
            Path(destination).write_bytes(PNG[:8])
            copying.set()
            if not release.wait(3):
                raise TimeoutError("fixture was not released")
        return real_copy(source, destination)

    def save_second():
        try:
            store.save(PNG, photo(11))
        except Exception as exc:
            errors.append(exc)
        finally:
            second_saved.set()

    with patch("demo.capture_selection.shutil.copyfile", side_effect=slow_copy):
        store = CaptureStore(default, archive_dir=archive, retry_seconds=RETRY_SECONDS)
        try:
            gid, original = _submit_one(store, 10)
            assert copying.wait(3)
            assert not (archive / "dataset_inbox" / gid).exists()
            assert len(list(archive.glob(".mcv-stage-*"))) == 1
            assert store.dataset_snapshot()["archive_pending"] == 1
            assert store.selection_list()["groups"][0]["state"] == "queued"
            assert store.selection_image(gid, original.name) == PNG

            job = Thread(target=save_second)
            job.start()
            assert second_saved.wait(1), "local save is blocked by background archive copy"
            job.join(timeout=1)
            assert not errors
            assert (default / photo(11)).read_bytes() == PNG
            assert store.dataset_snapshot()["archive_pending"] == 1
        finally:
            release.set()
            try:
                wait_for(lambda: store.selection_list()["groups"][0]["state"] == "published")
            finally:
                store.close()

    target = archive / "dataset_inbox" / gid / "uncured" / original.name
    assert target.read_bytes() == original.read_bytes() == PNG
    assert not (archive / photo(11)).exists()
    assert not list(archive.glob(".mcv-stage-*"))


def test_archive_copy_error_keeps_pending_and_retries_own_temporary_file(tmp_path):
    default = tmp_path / "camera-captures"
    archive = tmp_path / "archive"
    archive.mkdir()
    retry_started = Event()
    release = Event()
    real_copy = shutil.copyfile
    attempted = []

    def fail_first(source, destination):
        path = Path(destination)
        attempted.append(path)
        if len(attempted) == 1:
            path.write_bytes(PNG[:8])
            raise OSError(5, "fixture archive write was interrupted")
        retry_started.set()
        if not release.wait(3):
            raise TimeoutError("fixture was not released")
        return real_copy(source, destination)

    with patch("demo.capture_selection.shutil.copyfile", side_effect=fail_first):
        store = CaptureStore(default, archive_dir=archive, retry_seconds=RETRY_SECONDS)
        try:
            gid, original = _submit_one(store, 12)
            assert retry_started.wait(3)
            assert not attempted[0].exists()
            assert not (archive / "dataset_inbox" / gid).exists()
            assert store.dataset_snapshot()["archive_pending"] == 1
            assert original.read_bytes() == PNG
        finally:
            release.set()
            try:
                wait_for(lambda: store.selection_list()["groups"][0]["state"] == "published")
            finally:
                store.close()
    assert not list(archive.glob(".mcv-stage-*"))
    assert (archive / "dataset_inbox" / gid / "uncured" / original.name).read_bytes() == PNG


def test_unreachable_archive_does_not_block_close(tmp_path):
    default = tmp_path / "camera-captures"
    archive = tmp_path / "archive"
    archive.mkdir()
    entered = Event()
    release = Event()
    closed = Event()
    def block_share(*args):
        entered.set()
        if not release.wait(3):
            raise TimeoutError("fixture was not released")
        raise OSError("disconnected share")

    def close_store():
        store.close()
        closed.set()

    with patch("demo.capture_selection._publish", side_effect=block_share):
        store = CaptureStore(default, archive_dir=archive, retry_seconds=RETRY_SECONDS)
        try:
            _submit_one(store, 13)
            assert entered.wait(3)
            job = Thread(target=close_store)
            job.start()
            assert closed.wait(1), "bridge close is blocked by the archive filesystem"
            job.join(timeout=1)
        finally:
            release.set()
            store.close()
            store._queue.worker.join(3)
            assert not store._queue.worker.is_alive()
