"""Persist preview captures locally, then reconcile an optional archive in the background."""

from contextlib import contextmanager, suppress
import logging
from pathlib import Path
import re
import shutil
from tempfile import NamedTemporaryFile
import threading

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
        self._last_warning = None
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
        while not self._closed.is_set():
            self._wake.clear()
            if not scanned:
                scanned = self._startup_photos()
            self._reconcile(scanned)
            with self._lock:
                retry = not self._ready or bool(self._pending)
            self._wake.wait(self._retry_seconds if retry else None)

    def close(self):
        self._closed.set()
        self._wake.set()
        if self._worker is not None:
            # A disconnected SMB share may block in the OS. The daemon does
            # not sit on the capture lock or hold up bridge shutdown.
            self._worker.join(timeout=0.1)
