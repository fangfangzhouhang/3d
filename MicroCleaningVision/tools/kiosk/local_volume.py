"""Reject redirected capture roots before any filesystem traversal or creation."""
import ctypes
from ctypes import wintypes
import ntpath
import os
import re


_WINDOWS = os.name == "nt"
_FIXED = 3  # DRIVE_FIXED
_ERROR = "采集目录须位于可确认的本机固定磁盘，不能使用网络盘或映射路径"


def _query_dos_device(drive):
    # Query only the local DOS-device namespace. The result may contain older
    # targets after a NUL; the first entry is the effective mapping.
    query = ctypes.windll.kernel32.QueryDosDeviceW
    query.argtypes = (wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD)
    query.restype = wintypes.DWORD
    result = ctypes.create_unicode_buffer(32768)
    return result.value if query(drive, result, len(result)) else ""


def _drive_type(root):
    get_type = ctypes.windll.kernel32.GetDriveTypeW
    get_type.argtypes = (wintypes.LPCWSTR,)
    get_type.restype = wintypes.UINT
    return get_type(root)


def require_local_volume(path):
    """Validate a local output volume using only its mapping, never the directory.

    This is for private capture and runtime paths. The configured archive is
    allowed to be remote and is accessed separately by the publishing worker.
    """
    raw = os.fsdecode(path).replace("/", "\\")
    if raw.startswith(("\\\\", "\\??\\")) or "\0" in raw:
        raise ValueError(_ERROR)
    if not _WINDOWS:
        return
    drive, tail = ntpath.splitdrive(raw)
    if not drive:
        drive, _ = ntpath.splitdrive(os.getcwd())
    if not re.fullmatch("[A-Za-z]:", drive) or ":" in tail:
        raise ValueError(_ERROR)
    # Never call GetDriveTypeW on a potential redirector. Fail closed for
    # MUP/Lanman/WebDAV, SUBST (\??\...), unknown drivers and missing mappings.
    try:
        target = _query_dos_device(drive)
        if (not re.fullmatch(r"\\Device\\HarddiskVolume[0-9]+", target, re.ASCII | re.IGNORECASE)
                or _drive_type(drive + "\\") != _FIXED):
            raise ValueError(_ERROR)
    except OSError as exc:
        raise ValueError(_ERROR) from exc
