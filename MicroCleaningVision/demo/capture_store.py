"""Persist preview captures locally, then reconcile an optional archive in the background."""

from contextlib import contextmanager, suppress
from hashlib import file_digest
import json
import logging
from pathlib import Path
import re
import secrets
import shutil
from tempfile import NamedTemporaryFile
import threading

from demo.dataset_capture import CATEGORY_DIRS, DATASET_INBOX, FILENAME_FIELDS, GROUP_ID, dataset_filename
from demo.run_package import export_image


_LOG = logging.getLogger(__name__)
_CAPTURE_NAME = re.compile(r"(?:camera|mock)-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{10}\.png")


@contextmanager
def _atomic_destination(destination):
    """Publish the final name only after all bytes reach a sibling file."""
    # Close the placeholder before reopening it. Windows cannot replace an
    # open NamedTemporaryFile, and export_image writes its own file handle.
    with NamedTemporaryFile(
        dir=destination.parent, prefix=f".{destination.stem}-", suffix=".tmp", delete=False
    ) as placeholder:
        temporary = Path(placeholder.name)
    try:
        yield temporary
        temporary.replace(destination)
    finally:
        with suppress(OSError):
            temporary.unlink(missing_ok=True)


def _photos(directory):
    return {
        path.name: path
        for path in directory.iterdir()
        if _CAPTURE_NAME.fullmatch(path.name) and path.is_file()
    }


def _write_json(destination, data):
    with _atomic_destination(destination) as temporary:
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                             encoding="utf-8")


def _open_marker(directory):
    # The marker is local bookkeeping, outside the group's data contract.
    return directory.with_name(f".{directory.name}.open")


def _manifest_paths(directory):
    return [
        path for path in directory.iterdir()
        if (path.name == "group.json" or path.name.endswith("__group.json")) and path.is_file()
    ]


def _read_dataset(directory):
    manifests = _manifest_paths(directory)
    if not manifests:
        raise FileNotFoundError(f"样本组登记缺失：{directory}")
    if len(manifests) != 1:
        raise ValueError("同一样本组存在多个登记文件")
    manifest = manifests[0]
    group = json.loads(manifest.read_text(encoding="utf-8"))
    if (not isinstance(group, dict) or group.get("group_id") != directory.name
            or manifest.name != dataset_filename(group, "group.json")):
        raise ValueError("本机样本组登记与目录编号或文件名不一致")
    if "category" in group and (not isinstance(group["category"], str) or group["category"] not in CATEGORY_DIRS):
        raise ValueError("本机样本组登记包含无效分类")
    return manifest, group


def _dataset_photo(group, name):
    prefix = dataset_filename(group, "")
    return (isinstance(name, str) and name.startswith(prefix)
            and _CAPTURE_NAME.fullmatch(name[len(prefix):]) is not None)


def _dataset_members(directory, manifest, group):
    members = [manifest]
    for photo in sorted(directory.glob("*.png")):
        if not _dataset_photo(group, photo.name):
            if "category" in group:
                raise ValueError("样本组图像名与开组登记不一致")
            continue
        if not photo.is_file():
            raise FileNotFoundError(str(photo))
        sidecar = photo.with_suffix(".json")
        if not sidecar.is_file():
            raise FileNotFoundError(str(sidecar))
        members.extend((photo, sidecar))
    return members


def _sha256(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").digest()


class CaptureStore:
    """Local save and archive worker share only a short metadata lock."""

    def __init__(
        self,
        default_dir,
        *,
        capture_dir=None,
        archive_dir=None,
        on_change=None,
        retry_seconds=5,
        export=export_image,
    ):
        self._default = Path(default_dir)
        self._configured = Path(capture_dir) if capture_dir is not None else None
        self._archive = Path(archive_dir) if archive_dir is not None else None
        self._on_change = on_change
        self._retry_seconds = retry_seconds
        self._export = export
        self._lock = threading.Lock()
        self._active = self._default
        self._pending = {}
        self._ready = False
        self._dataset_pending = {}
        self._dataset_ready = False
        self._last_warning = None
        self._last_dataset_warning = None
        self._wake = threading.Event()
        self._closed = threading.Event()
        self._worker = None
        if self._archive is not None:
            self._worker = threading.Thread(target=self._archive_loop, name="capture-archive", daemon=True)
            self._worker.start()

    def snapshot(self):
        with self._lock:
            return {
                "dir_active": str(self._active),
                "archive_enabled": self._archive is not None,
                "archive_ready": self._ready,
                "archive_pending": len(self._pending),
            }

    def save(self, frame, name):
        """Return the actual path and whether the configured directory failed."""
        if _CAPTURE_NAME.fullmatch(name) is None:
            raise ValueError("invalid camera capture filename")

        directory = self._configured or self._default
        fallback = False
        try:
            destination = self._save_local(frame, directory / name)
        except OSError:
            if directory == self._default:
                raise
            destination = self._save_local(frame, self._default / name)
            fallback = True

        with self._lock:
            changed = destination.parent != self._active or self._archive is not None
            self._active = destination.parent
            if self._archive is not None:
                self._pending[name] = destination
        if self._archive is not None:
            self._wake.set()
        if changed:
            self._notify()
        return destination, fallback

    def dataset_snapshot(self):
        with self._lock:
            return {
                "archive_enabled": self._archive is not None,
                "archive_ready": self._dataset_ready,
                "archive_pending": len(self._dataset_pending),
            }

    def _dataset_roots(self):
        return tuple(root / DATASET_INBOX for root in dict.fromkeys((self._default, self._configured))
                     if root is not None)

    def recover_open_dataset(self):
        """Recover a session after restart without publishing an unfinished group."""
        groups = []
        for root in self._dataset_roots():
            try:
                markers = [path for path in root.iterdir() if path.name.endswith(".open")]
            except (FileNotFoundError, NotADirectoryError):
                continue
            for marker in markers:
                group_id = marker.name.removeprefix(".").removesuffix(".open")
                if not GROUP_ID.fullmatch(group_id) or not marker.is_file():
                    continue
                directory = root / group_id
                try:
                    _, group = _read_dataset(directory)
                except FileNotFoundError:
                    continue  # Interrupted before open finished; no photos could have been accepted.
                groups.append((directory, group))
        if len(groups) > 1:
            raise ValueError("发现多个未关闭的本机样本组，请检查采集目录")
        return groups[0] if groups else (None, None)

    def _open_local_dataset(self, root, group):
        if root == self._archive:
            raise ValueError("本机采集目录与归档目录须分开")
        group_id = group.get("group_id")
        if not isinstance(group_id, str) or not GROUP_ID.fullmatch(group_id):
            raise ValueError("样本组编号无效")
        if "category" in group and (not isinstance(group["category"], str) or group["category"] not in CATEGORY_DIRS):
            raise ValueError("样本组分类无效")
        inbox = root / DATASET_INBOX
        directory = inbox / group_id
        manifest_name = dataset_filename(group, "group.json")
        inbox.mkdir(parents=True, exist_ok=True)
        marker = _open_marker(directory)
        if directory.exists():
            raise ValueError("样本组编号已存在，请重新开组")
        try:
            marker.touch(exist_ok=False)
        except FileExistsError as exc:
            raise ValueError("样本组编号已存在，请重新开组") from exc
        created = False
        try:
            directory.mkdir()
            created = True
            _write_json(directory / manifest_name, group)
        except (OSError, ValueError):
            with suppress(OSError):
                if created:
                    directory.rmdir()
                marker.unlink()
            raise
        return directory

    def open_dataset(self, group):
        root = self._configured or self._default
        try:
            return self._open_local_dataset(root, group), False
        except OSError:
            if root == self._default:
                raise
            return self._open_local_dataset(self._default, group), True

    def save_dataset_photo(self, directory, frame, sidecar):
        if not _open_marker(directory).is_file():
            raise ValueError("样本组未开组或已关闭")
        _, group = _read_dataset(directory)
        name = sidecar["file"]
        if not _dataset_photo(group, name):
            raise ValueError("invalid dataset photo filename")
        photo = directory / name
        metadata = photo.with_suffix(".json")
        if photo.exists() or metadata.exists():
            raise FileExistsError(str(photo))
        # A visible PNG implies that its sidecar was already written. After
        # an interrupted save, close can discard any sidecar without its PNG.
        _write_json(metadata, sidecar)
        try:
            return self._save_local(frame, photo)
        except (OSError, ValueError):
            with suppress(OSError):
                metadata.unlink()
            raise

    def close_dataset(self, directory, group):
        marker = _open_marker(directory)
        if not marker.is_file():
            raise ValueError("样本组未开组或已关闭")
        manifest, opened = _read_dataset(directory)
        identity = ("group_id", "category") + (FILENAME_FIELDS if "category" in opened else ())
        if any(group.get(field) != opened.get(field) for field in identity):
            raise ValueError("关组登记不能改变组编号、分类或文件名编号")
        _dataset_members(directory, manifest, group)
        for sidecar in directory.glob("*.json"):
            photo = sidecar.with_suffix(".png")
            if _dataset_photo(group, photo.name) and not photo.is_file():
                sidecar.unlink()
        _write_json(manifest, group)
        # The original directory is immutable once the marker is removed.
        marker.unlink()
        if self._archive is not None:
            with self._lock:
                self._dataset_pending[directory.name] = directory
            self._wake.set()
            self._notify()

    def _startup_datasets(self):
        found = {}
        complete = True
        for root in self._dataset_roots():
            try:
                for directory in root.iterdir():
                    if (GROUP_ID.fullmatch(directory.name) and directory.is_dir()
                            and not _open_marker(directory).is_file() and _manifest_paths(directory)):
                        found[directory.name] = directory
            except (FileNotFoundError, NotADirectoryError):
                continue
            except OSError as exc:
                self._warn_dataset(exc)
                complete = False
        with self._lock:
            changed = any(name not in self._dataset_pending for name in found)
            for name, directory in found.items():
                self._dataset_pending.setdefault(name, directory)
        if changed:
            self._notify()
        return complete

    def _warn_dataset(self, error):
        warning = (type(error).__name__, getattr(error, "errno", None))
        if warning != self._last_dataset_warning:
            self._last_dataset_warning = warning
            _LOG.warning("Dataset archive unavailable (%s); local groups retained", warning[0])

    def _archive_dataset(self, source):
        manifest, group = _read_dataset(source)
        members = _dataset_members(source, manifest, group)
        inbox = self._archive / DATASET_INBOX
        destination = inbox / source.name
        category_dir = CATEGORY_DIRS[group["category"]] if "category" in group else None
        if destination.exists():
            published = destination
            if category_dir is not None:
                if {path.name for path in destination.iterdir()} != {category_dir}:
                    raise FileExistsError(f"Conflicting dataset archive: {destination}")
                published = destination / category_dir
            if ({path.name for path in published.iterdir()} != {path.name for path in members}
                    or any(_sha256(path) != _sha256(published / path.name) for path in members)):
                raise FileExistsError(f"Conflicting dataset archive: {destination}")
            return
        inbox.mkdir(exist_ok=True)
        # Keep the staging directory outside B2's watched inbox. The final
        # rename publishes a complete directory within the same archive root.
        unpublished = self._archive / f".dataset-copy-{secrets.token_hex(12)}"
        unpublished.mkdir()
        staging = unpublished / category_dir if category_dir is not None else unpublished
        try:
            if staging != unpublished:
                staging.mkdir()
            for member in members:
                shutil.copyfile(member, staging / member.name)
            unpublished.rename(destination)
        finally:
            for member in members:
                with suppress(OSError):
                    (staging / member.name).unlink(missing_ok=True)
            if staging != unpublished:
                with suppress(OSError):
                    staging.rmdir()
            with suppress(OSError):
                unpublished.rmdir()

    def _reconcile_datasets(self, local_scan_complete):
        if not self._archive.is_dir():
            return
        with self._lock:
            pending = list(self._dataset_pending.values())
        completed = []
        for source in pending:
            if self._closed.is_set():
                break
            try:
                self._archive_dataset(source)
            except (OSError, ValueError) as exc:
                self._warn_dataset(exc)
            else:
                completed.append(source.name)
        with self._lock:
            changed = bool(completed) or (local_scan_complete and not self._dataset_ready)
            for name in completed:
                self._dataset_pending.pop(name, None)
            self._dataset_ready = self._dataset_ready or local_scan_complete
        if changed:
            self._notify()
        if local_scan_complete and len(completed) == len(pending):
            self._last_dataset_warning = None

    def _save_local(self, frame, destination):
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            raise FileExistsError(str(destination))
        with _atomic_destination(destination) as temporary:
            if not self._export(frame, temporary):
                raise ValueError("missing camera capture")
        return destination

    def _notify(self):
        if self._on_change is not None and not self._closed.is_set():
            self._on_change()

    def _startup_photos(self):
        complete = True
        found = {}
        for directory in dict.fromkeys((self._default, self._configured)):
            if directory is None:
                continue
            try:
                found.update(_photos(directory))
            except (FileNotFoundError, NotADirectoryError):
                # A save may create a new directory later. Its path is queued
                # immediately, so there is nothing to recover in it now.
                continue
            except OSError as exc:
                self._warn("local directory", exc)
                complete = False
        with self._lock:
            changed = any(name not in self._pending for name in found)
            for name, path in found.items():
                self._pending.setdefault(name, path)
        if changed:
            self._notify()
        return complete

    def _warn(self, stage, error):
        warning = (stage, type(error).__name__, error.errno)
        if warning != self._last_warning:
            self._last_warning = warning
            _LOG.warning("Photo archive %s unavailable (%s); local originals retained", *warning[:2])

    def _reconcile(self, local_scan_complete):
        with self._lock:
            pending = list(self._pending.values())
        try:
            archived = _photos(self._archive)
        except OSError as exc:
            self._warn("destination", exc)
            return

        completed = []
        failed = False
        for source in pending:
            if self._closed.is_set():
                break
            if source.name not in archived:
                try:
                    with _atomic_destination(self._archive / source.name) as temporary:
                        shutil.copyfile(source, temporary)
                except OSError as exc:
                    self._warn("copy", exc)
                    failed = True
                    continue
            completed.append(source)

        with self._lock:
            changed = bool(completed) or (local_scan_complete and not self._ready)
            for source in completed:
                self._pending.pop(source.name, None)
            self._ready = self._ready or local_scan_complete
        if changed:
            self._notify()
        if local_scan_complete and not failed:
            self._last_warning = None

    def _archive_loop(self):
        scanned = False
        datasets_scanned = False
        while not self._closed.is_set():
            self._wake.clear()
            if not scanned:
                scanned = self._startup_photos()
            self._reconcile(scanned)
            if not datasets_scanned:
                datasets_scanned = self._startup_datasets()
            try:
                self._reconcile_datasets(datasets_scanned)
            except OSError as exc:
                self._warn_dataset(exc)
            with self._lock:
                retry = not self._ready or bool(self._pending) or not self._dataset_ready or bool(self._dataset_pending)
            self._wake.wait(self._retry_seconds if retry else None)

    def close(self):
        self._closed.set()
        self._wake.set()
        if self._worker is not None:
            # A disconnected SMB share may block in the OS. The daemon does
            # not sit on the capture lock or hold up bridge shutdown.
            self._worker.join(timeout=0.1)
