"""Read-only MindVision Basic SDK frame provider. No vendor files are copied."""
from __future__ import annotations

import contextlib
import ctypes
import logging
import math
import os
import threading
import time
from contextlib import ExitStack
from pathlib import Path
from types import ModuleType
from typing import Any, Iterator

import cv2
import numpy as np

_LOG = logging.getLogger(__name__)
_TARGET_MODEL = "MV-SUA630M"
_PERIOD = 0.2
_TIMEOUT_MS = 250
_MAX_CONSECUTIVE_TIMEOUTS = 4
_CLOSE_WAIT = 2.0
_MAX_AXIS = 1024


def _root(sdk_dir: str | os.PathLike[str] | None) -> Path:
    roots = [Path(sdk_dir)] if sdk_dir is not None else [Path("C:/MindVision"), Path("D:/MindVision")]
    for root in roots:
        if (root / "Demo/Python/Basic/mvsdk.py").is_file():
            return root
    raise FileNotFoundError("MindVision Basic binding not found under: " + ", ".join(map(str, roots)))


@contextlib.contextmanager
def load_mvsdk(sdk_dir: str | os.PathLike[str] | None = None) -> Iterator[Any]:
    """Yield the installed Basic binding while its native DLL paths remain valid."""
    if os.name != "nt" or ctypes.sizeof(ctypes.c_void_p) != 8:
        raise OSError("MindVision preview requires 64-bit Python on Windows")
    root = _root(sdk_dir)
    binding = root / "Demo/Python/Basic/mvsdk.py"
    with ExitStack() as stack:
        sdk = root / "SDK"
        directories = (sdk / "X64", sdk)
        for directory in directories:
            if directory.is_dir():
                stack.enter_context(os.add_dll_directory(str(directory.resolve())))
        dll = next((d / "MVCAMSDK_X64.dll" for d in directories
                    if (d / "MVCAMSDK_X64.dll").is_file()), None)
        if dll is None:
            raise FileNotFoundError(f"MindVision MVCAMSDK_X64.dll not found below {sdk}")
        ctypes.WinDLL(str(dll.resolve()))
        # Compile source directly to avoid writing __pycache__ into the vendor tree.
        module = ModuleType("_mcv_mvsdk_basic")
        module.__file__ = str(binding)
        exec(compile(binding.read_bytes(), str(binding), "exec"), module.__dict__)
        yield module


class MindVisionFrames:
    """Keep a readonly, Python-owned BGR snapshot from one worker-owned camera."""

    def __init__(self, *, sdk_dir=None, exposure_us=20000, gain=None, sdk_loader=None):
        self._sdk_dir = sdk_dir
        self._exposure_us = exposure_us
        self._gain = gain
        self._loader = sdk_loader or load_mvsdk
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._frame = None
        self._capture_settings = (None, None)
        self._error = None
        self._closed = False
        self._worker = threading.Thread(target=self._run, name="MindVisionFrames", daemon=True)
        self._worker.start()

    @property
    def error(self):
        with self._lock:
            return self._error

    def preview(self):
        """Read only cached state; never call the SDK or the encoder."""
        with self._lock:
            return self._frame

    def capture_settings(self):
        """Return the applied exposure (µs) and analog gain without an SDK call."""
        with self._lock:
            return self._capture_settings

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._frame = None
        self._stop.set()
        if threading.current_thread() is not self._worker:
            self._worker.join(_CLOSE_WAIT)
            if self._worker.is_alive():
                self._fail("worker shutdown timed out; SDK cleanup remains on its owner thread")

    def _fail(self, message):
        with self._lock:
            self._frame = None
            if self._error is not None:
                return
            self._error = str(message)
        _LOG.warning("MindVision frame provider: %s", message)

    @staticmethod
    def _check(result, operation):
        if result is not None and int(result) != 0:
            raise RuntimeError(f"{operation} failed (SDK status {int(result)})")

    @staticmethod
    def _device_name(device):
        values = []
        for method in ("GetProductName", "GetFriendlyName"):
            getter = getattr(device, method, None)
            if callable(getter):
                try:
                    value = str(getter()).strip()
                    if value and value not in values:
                        values.append(value)
                except Exception:
                    pass
        return " / ".join(values)

    def _run(self):
        try:
            with self._loader(self._sdk_dir) as sdk:
                camera = 0
                playing = False
                try:
                    # Validation happens here so failures surface through `error`.
                    exposure = self._exposure_us
                    requested_gain = self._gain
                    if type(exposure) not in (int, float) or not math.isfinite(exposure) or exposure <= 0:
                        raise ValueError("camera_exposure_us must be a positive number")
                    if requested_gain is not None and (type(requested_gain) is not int or requested_gain < 0):
                        raise ValueError("camera_gain must be a non-negative integer or null")
                    self._check(sdk.CameraSdkInit(1), "initialize SDK")
                    devices = list(sdk.CameraEnumerateDevice())
                    enum_status = sdk.GetLastError() if callable(getattr(sdk, "GetLastError", None)) else 0
                    if enum_status == getattr(sdk, "CAMERA_STATUS_NO_DEVICE_FOUND", -16):
                        devices = []
                    elif enum_status not in (None, 0):
                        raise RuntimeError(f"device enumeration failed (SDK status {enum_status})")
                    matching = [device for device in devices
                                if _TARGET_MODEL.casefold() in self._device_name(device).casefold()]
                    if not matching:
                        raise RuntimeError(f"no {_TARGET_MODEL} camera found (enumerated {len(devices)})")
                    if len(matching) != 1:
                        raise RuntimeError(f"multiple {_TARGET_MODEL} cameras found; refusing ambiguous selection")
                    device = matching[0]
                    name = self._device_name(device)
                    camera = sdk.CameraInit(device, -1, -1)
                    if not camera:
                        raise RuntimeError(f"CameraInit returned an invalid handle for {name}")
                    cap = sdk.CameraGetCapability(camera)
                    if not cap.sIspCapacity.bMonoSensor:
                        raise RuntimeError(f"{name} does not report a monochrome sensor")
                    width_max = int(cap.sResolutionRange.iWidthMax)
                    height_max = int(cap.sResolutionRange.iHeightMax)
                    if not (0 < width_max <= 8192 and 0 < height_max <= 8192):
                        raise RuntimeError(f"invalid SDK frame bounds {width_max}x{height_max}")
                    self._check(sdk.CameraSetTriggerMode(camera, 0), "set continuous trigger")
                    self._check(sdk.CameraSetIspOutFormat(camera, sdk.CAMERA_MEDIA_TYPE_MONO8), "set MONO8")
                    self._check(sdk.CameraSetAeState(camera, False), "disable auto exposure")
                    lo, hi, _step = sdk.CameraGetExposureTimeRange(camera)
                    if not float(lo) <= exposure <= float(hi):
                        raise ValueError(f"exposure {exposure} us outside SDK range {lo}..{hi} us")
                    self._check(sdk.CameraSetExposureTime(camera, exposure), "set exposure")
                    gain_min = int(cap.sExposeDesc.uiAnalogGainMin)
                    gain_max = int(cap.sExposeDesc.uiAnalogGainMax)
                    selected_gain = gain_min if requested_gain is None else requested_gain
                    if not gain_min <= selected_gain <= gain_max:
                        raise ValueError(f"gain {selected_gain} outside SDK range {gain_min}..{gain_max}")
                    self._check(sdk.CameraSetAnalogGain(camera, selected_gain), "set analog gain")
                    self._check(sdk.CameraPlay(camera), "start streaming")
                    playing = True
                    with self._lock:
                        self._capture_settings = (exposure, selected_gain)
                    self._capture(sdk, camera, width_max, height_max)
                except Exception as exc:
                    if not self._stop.is_set():
                        self._fail(f"{type(exc).__name__}: {getattr(exc, 'message', None) or exc}")
                finally:
                    if camera:
                        if playing:
                            try:
                                self._check(sdk.CameraStop(camera), "stop streaming")
                            except Exception as exc:
                                self._fail(f"CameraStop cleanup failed: {exc}")
                        try:
                            self._check(sdk.CameraUnInit(camera), "uninitialize camera")
                        except Exception as exc:
                            self._fail(f"CameraUnInit cleanup failed: {exc}")
        except Exception as exc:
            if not self._stop.is_set():
                self._fail(f"{type(exc).__name__}: {getattr(exc, 'message', None) or exc}")

    def _capture(self, sdk, camera, max_width, max_height):
        max_bytes = max_width * max_height
        output = sdk.CameraAlignMalloc(max_bytes, 16)
        if not output:
            raise MemoryError(f"CameraAlignMalloc({max_bytes}) failed")
        consecutive_timeouts = 0
        next_at = time.monotonic()
        try:
            while not self._stop.is_set():
                delay = max(0, next_at - time.monotonic())
                if self._stop.wait(delay):
                    break
                next_at = time.monotonic() + _PERIOD
                try:
                    frame = self._read_frame(sdk, camera, output, max_bytes)
                except Exception as exc:
                    if getattr(exc, "error_code", None) != getattr(sdk, "CAMERA_STATUS_TIME_OUT", -12):
                        raise
                    consecutive_timeouts += 1
                    if consecutive_timeouts >= _MAX_CONSECUTIVE_TIMEOUTS:
                        raise TimeoutError(f"{consecutive_timeouts} consecutive MindVision frame timeouts") from exc
                    continue

                consecutive_timeouts = 0
                with self._lock:
                    if not self._closed:
                        self._frame = frame
        finally:
            sdk.CameraAlignFree(output)

    def _read_frame(self, sdk, camera, output, capacity):
        raw, head = sdk.CameraGetImageBuffer(camera, _TIMEOUT_MS)
        if not raw:
            raise RuntimeError("MindVision returned a null raw buffer")
        try:
            if not (head.iWidth > 0 and head.iHeight > 0 and head.iWidth * head.iHeight <= capacity):
                raise RuntimeError("MindVision frame exceeds the camera buffer capacity")
            self._check(sdk.CameraImageProcess(camera, raw, output, head), "process MONO8 frame")
        finally:
            self._check(sdk.CameraReleaseImageBuffer(camera, raw), "release source frame")

        width, height = int(head.iWidth), int(head.iHeight)
        size = width * height
        if (head.uiMediaType != sdk.CAMERA_MEDIA_TYPE_MONO8 or width <= 0 or height <= 0
                or size > capacity or head.uBytes < size):
            raise RuntimeError("MindVision returned invalid processed MONO8 metadata")
        mono = np.ctypeslib.as_array((ctypes.c_uint8 * size).from_address(output)).reshape(height, width)
        longest = max(width, height)
        if longest > _MAX_AXIS:
            scale = _MAX_AXIS / longest
            dimensions = (max(1, round(width * scale)), max(1, round(height * scale)))
            mono = cv2.resize(mono, dimensions, interpolation=cv2.INTER_AREA)
        frame = cv2.cvtColor(mono, cv2.COLOR_GRAY2BGR)
        frame.setflags(write=False)
        return frame
