"""Save photographs locally. Publish only selections explicitly submitted by the operator."""

from contextlib import contextmanager, suppress
from hashlib import file_digest
import json
from functools import wraps
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import threading

from demo.dataset_capture import CATEGORY_DIRS, DATASET_INBOX, FILENAME_FIELDS, GROUP_ID, dataset_filename
from demo.run_package import export_image
from tools.kiosk.local_volume import require_local_volume
from demo.capture_selection import (
    SelectionQueue, change, chosen, freeze, metadata_path, read_json, read_selection, require,
    safe, same_names,
)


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
    group = read_json(manifest)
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
        if not safe(photo).is_file():
            raise FileNotFoundError(str(photo))
        sidecar = photo.with_suffix(".json")
        if not safe(sidecar).is_file():
            raise FileNotFoundError(str(sidecar))
        members.extend((photo, sidecar))
    return members


def _sha256(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").digest()


def _local_dataset(method):
    @wraps(method)
    def locked(self, *args, **kwargs):
        with self._local:
            return method(self, *args, **kwargs)
    return locked


def _local_root(path, archive):
    # Never place a camera-*.png or the mutable group tree under the shared root.
    # Use lexical checks here: resolving a disconnected share may block for minutes.
    require_local_volume(path)
    local = Path(os.path.abspath(path))
    if archive is not None:
        remote = Path(os.path.abspath(archive))
        require(not local.is_relative_to(remote) and not remote.is_relative_to(local),
                "本机采集目录与工作台共享目录须分开")
    for part in (*reversed(local.parents), local):
        safe(part)
    return path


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
        self._export = export
        self._lock = threading.Lock()
        self._local = threading.RLock()
        self._active = self._default
        self._closed = threading.Event()
        _local_root(self._default, self._archive)
        self._forced_fallback = False
        if self._configured is not None:
            try:
                _local_root(self._configured, self._archive)
            except ValueError:
                # Exclude the unsafe root from discovery and restart recovery as
                # well as writes. Keep the verified local fallback available.
                self._configured = None
                self._forced_fallback = True
        self._queue = SelectionQueue(self._dataset_roots(), self._archive, self._local,
                                     _write_json, self._notify, retry_seconds)

    def snapshot(self):
        with self._lock:
            return {
                "dir_active": str(self._active),
                "archive_enabled": False,  # Ordinary photos never enter the workbench.
                "archive_ready": False,
                "archive_pending": 0,
            }

    def save(self, frame, name):
        """Return the actual path and whether the configured directory failed."""
        if _CAPTURE_NAME.fullmatch(name) is None:
            raise ValueError("invalid camera capture filename")

        directory = self._configured or self._default
        fallback = self._forced_fallback
        try:
            destination = self._save_local(frame, directory / name)
        except OSError:
            if directory == self._default:
                raise
            destination = self._save_local(frame, self._default / name)
            fallback = True

        with self._lock:
            changed = destination.parent != self._active
            self._active = destination.parent
        if changed:
            self._notify()
        return destination, fallback

    def dataset_snapshot(self):
        return self._queue.snapshot()

    def _dataset_roots(self):
        return tuple(root / DATASET_INBOX for root in dict.fromkeys((self._default, self._configured))
                     if root is not None)

    @_local_dataset
    def recover_open_dataset(self):
        """Recover a session after restart without publishing an unfinished group."""
        groups = []
        for root in self._dataset_roots():
            require_local_volume(root)
            try:
                markers = [path for path in safe(root).iterdir() if path.name.endswith(".open")]
            except (FileNotFoundError, NotADirectoryError):
                continue
            for marker in markers:
                group_id = marker.name.removeprefix(".").removesuffix(".open")
                if not GROUP_ID.fullmatch(group_id) or not marker.is_file():
                    continue
                directory = safe(root / group_id)
                try:
                    _, group = _read_dataset(directory)
                except FileNotFoundError:
                    continue  # Interrupted before open finished; no photos could have been accepted.
                groups.append((directory, group))
        if len(groups) > 1:
            raise ValueError("发现多个未关闭的本机样本组，请检查采集目录")
        return groups[0] if groups else (None, None)

    def _open_local_dataset(self, root, group):
        require_local_volume(root)
        if root == self._archive:
            raise ValueError("本机采集目录与归档目录须分开")
        group_id = group.get("group_id")
        if not isinstance(group_id, str) or not GROUP_ID.fullmatch(group_id):
            raise ValueError("样本组编号无效")
        if "category" in group and (not isinstance(group["category"], str) or group["category"] not in CATEGORY_DIRS):
            raise ValueError("样本组分类无效")
        inbox = safe(root / DATASET_INBOX)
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

    @_local_dataset
    def open_dataset(self, group):
        root = self._configured or self._default
        try:
            return self._open_local_dataset(root, group), self._forced_fallback
        except OSError:
            if root == self._default:
                raise
            return self._open_local_dataset(self._default, group), True

    @_local_dataset
    def save_dataset_photo(self, directory, frame, sidecar):
        require_local_volume(directory)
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

    @_local_dataset
    def close_dataset(self, directory, group):
        require_local_volume(directory)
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
        # Closing only seals the originals. It is never permission to publish.
        marker.unlink()

    def _save_local(self, frame, destination):
        require_local_volume(destination)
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

    def _find_group(self, group_id):
        require(isinstance(group_id, str) and GROUP_ID.fullmatch(group_id), "样本组号无效")
        found = []
        for root in self._dataset_roots():
            require_local_volume(root)
            candidate = safe(safe(root) / group_id)
            if candidate.is_dir():
                found.append(candidate)
        require(len(found) == 1, "本机样本组不存在或编号重复")
        return found[0]

    @staticmethod
    def _load(directory):
        manifest, group = _read_dataset(directory)
        data = read_selection(directory)
        originals = {}
        for path in _dataset_members(directory, manifest, group)[1::2]:
            record = read_json(path.with_suffix(".json"))
            require(record.get("file") == path.name, "照片配套登记与原件不匹配")
            originals[path.name] = record
        return group, originals, data

    @staticmethod
    def _row(directory, group, originals, data):
        submission = data.get("submission", {}).get("group", {}).get("workbench")
        sent = {item["file"] for item in submission["photos"]} if submission else None
        rows = []
        for name, record in originals.items():
            changes = data["edits"].get(name, {})
            photo = {k: record.get(k) for k in ("file", "focus_score", "light_percent", "source", "captured_at")}
            photo.update(role=changes.get("role", record.get("role")),
                         notes=changes.get("notes", record.get("notes") or ""),
                         selected=name in sent if sent is not None else changes.get("selected", True),
                         removed=changes.get("removed", False), retake=changes.get("retake", False))
            rows.append(photo)
        # The capture timestamp, not the random suffix, determines the order in the picker.
        rows.sort(key=lambda p: (str(p["captured_at"] or ""), p["file"]))
        return dict(group_id=directory.name, category=data.get("category", group.get("category")),
                    design_id=group.get("design_id"), batch_id=group.get("batch_id"),
                    resin_batch=group.get("resin_batch"), created_at=group.get("created_at"),
                    closed=not _open_marker(directory).is_file(), photos=rows,
                    state=data["state"], submission_id=submission["submission_id"] if submission else None,
                    received_at=data.get("receipt", {}).get("received_at"), reason=data.get("reason", ""))

    def selection_list(self):
        """Read only the local disk. A single damaged folder cannot hide other groups."""
        rows = []
        with self._local:
            for root in self._dataset_roots():
                require_local_volume(root)
                try:
                    candidates = list(safe(root).iterdir())
                except (FileNotFoundError, NotADirectoryError):
                    continue
                for directory in candidates:
                    if not GROUP_ID.fullmatch(directory.name):
                        continue
                    try:
                        if safe(directory).is_dir():
                            rows.append(self._row(directory, *self._load(directory)))
                    except (OSError, ValueError, TypeError, KeyError):
                        rows.append(dict(group_id=directory.name, category=None, design_id="", batch_id="",
                                         closed=True, photos=[], state="issue", submission_id=None,
                                         received_at=None, reason="本机组文件不完整，请核对原件和登记"))
        rows.sort(key=lambda row: (str(row.get("created_at") or ""), row["group_id"]), reverse=True)
        return dict(groups=rows, archive_enabled=self._archive is not None)

    def selection_image(self, group_id, file):
        with self._local:
            directory = self._find_group(group_id)
            _, group = _read_dataset(directory)
            require(_dataset_photo(group, file), "照片名称无效")
            photo = safe(directory / file)
            require(read_json(photo.with_suffix(".json")).get("file") == file, "照片未登记")
            require(photo.is_file() and photo.stat().st_size <= 64 * 1024 ** 2, "照片不存在或尺寸异常")
            return photo.read_bytes()

    def selection_edit(self, group_id, file, **fields):
        with self._local:
            directory = self._find_group(group_id)
            group, originals, data = self._load(directory)
            require(isinstance(file, str) and file in originals, "请选择该组中的照片")
            change(data, file, fields)
            _write_json(metadata_path(directory), data)
            return self._row(directory, group, originals, data)

    def selection_send(self, group_id, files):
        """Freeze only the operator-confirmed set. No archive I/O on this thread."""
        with self._local:
            directory = self._find_group(group_id)
            group, originals, data = self._load(directory)
            row = self._row(directory, group, originals, data)
            require(row["closed"], "请先关闭采集组")
            selected = chosen(row["photos"])
            same_names(files, selected)
            if data["state"] != "local":
                return row  # Double tap / request replay: never mint another ID.
            freeze(directory, group, originals, data, selected, self._archive)
            _write_json(metadata_path(directory), data)
            self._queue.enqueue(directory)
            row = self._row(directory, group, originals, data)
        self._notify()
        return row

    def selection_retry(self, group_id):
        with self._local:
            directory = self._find_group(group_id)
            group, originals, data = self._load(directory)
            require(data["state"] != "local", "没有可重试的提交")
            if data["state"] != "received":
                require(self._archive is not None, "未配置工作台共享目录")
                data.update(retry=True, state="published" if data.get("published") else "queued", reason="")
                _write_json(metadata_path(directory), data)
                self._queue.enqueue(directory)
            return self._row(directory, group, originals, data)

    def close(self):
        self._closed.set()
        self._queue.close()
