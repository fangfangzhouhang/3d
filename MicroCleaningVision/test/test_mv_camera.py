"""Offline MindVision and kiosk camera integration tests."""

import base64
from contextlib import contextmanager
import ctypes
import json
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import cv2
import numpy as np
import pytest

from demo import mv_camera
from demo.web_bridge import Bridge, IntentError, VERSION


class _Device:
    def GetProductName(self):
        return "MV-SUA630M"

    def GetFriendlyName(self):
        return "MV-SUA630M (test camera)"


class _CameraException(Exception):
    def __init__(self, error_code):
        self.error_code = error_code
        super().__init__(f"fake SDK error {error_code}")


class _SDK:
    """The subset of the installed mvsdk API used by the camera provider."""

    CameraException = _CameraException
    CAMERA_STATUS_SUCCESS = 0
    CAMERA_STATUS_TIME_OUT = -12
    CAMERA_MEDIA_TYPE_MONO8 = 0x01080001
    CAMERA_MEDIA_TYPE_BGR8 = 0x02180015
    width = 12
    height = 8
    handle = 43

    def __init__(self, *, present=True, process_status=0, open_error=None):
        self.devices = [_Device()] if present else []
        self.process_status = process_status
        self.open_error = open_error
        self.disconnect = threading.Event()
        self.buffer = ctypes.create_string_buffer(self.width * self.height)
        self.base_image = np.arange(self.width * self.height, dtype=np.uint8).reshape(self.height, self.width)
        self.allocations = {}
        self.calls = []
        self.received = 0

    def _record(self, name, *args):
        self.calls.append((name, threading.get_ident(), args))

    def args_for(self, name):
        return [args for operation, _, args in self.calls if operation == name]

    def CameraSdkInit(self, language):
        self._record("sdk_init", language)
        return 0

    def CameraEnumerateDevice(self, MaxCount=32):
        self._record("enumerate", MaxCount)
        return self.devices

    def CameraInit(self, device, emParamLoadMode=-1, emTeam=-1):
        self._record("init", device, emParamLoadMode, emTeam)
        if self.open_error is not None:
            raise self.open_error
        return self.handle

    def CameraGetCapability(self, handle):
        self._record("capability", handle)
        return SimpleNamespace(
            sIspCapacity=SimpleNamespace(bMonoSensor=True),
            sResolutionRange=SimpleNamespace(iWidthMax=self.width, iHeightMax=self.height),
            sExposeDesc=SimpleNamespace(uiAnalogGainMin=4, uiAnalogGainMax=32),
        )

    def CameraSetIspOutFormat(self, handle, pixel_format):
        self._record("format", handle, pixel_format)
        return 0

    def CameraSetTriggerMode(self, handle, mode):
        self._record("trigger", handle, mode)
        return 0

    def CameraSetAeState(self, handle, state):
        self._record("auto_exposure", handle, state)
        return 0

    def CameraGetExposureTimeRange(self, handle):
        self._record("exposure_range", handle)
        return 500.0, 100000.0, 10.0

    def CameraSetExposureTime(self, handle, exposure):
        self._record("exposure", handle, exposure)
        return 0

    def CameraSetAnalogGain(self, handle, gain):
        self._record("gain", handle, gain)
        return 0

    def CameraPlay(self, handle):
        self._record("play", handle)
        return 0

    def CameraGetImageBuffer(self, handle, timeout):
        if self.disconnect.wait(.008):
            self._record("disconnect", handle, timeout)
            raise self.CameraException(-19)
        self.received += 1
        pointer = ctypes.addressof(self.buffer)
        pattern = self.base_image + (self.received % 100)
        ctypes.memmove(pointer, pattern.tobytes(), pattern.size)
        self._record("read", handle, timeout, pointer)
        header = SimpleNamespace(iWidth=self.width, iHeight=self.height, uBytes=pattern.size,
                                 uiMediaType=self.CAMERA_MEDIA_TYPE_MONO8)
        return pointer, header

    def CameraImageProcess(self, handle, raw, output, header):
        self._record("process", handle, raw)
        if not self.process_status:
            ctypes.memmove(output, raw, header.uBytes)
        return self.process_status

    def CameraReleaseImageBuffer(self, handle, raw):
        self._record("release_source", handle, raw)
        return 0

    def CameraAlignMalloc(self, size, align=16):
        allocation = ctypes.create_string_buffer(size)
        pointer = ctypes.addressof(allocation)
        self.allocations[pointer] = allocation
        self._record("allocate", size, align, pointer)
        return pointer

    def CameraAlignFree(self, pointer):
        self._record("free", pointer)
        self.allocations.pop(pointer, None)

    def CameraStop(self, handle):
        self._record("stop", handle)
        return 0

    def CameraUnInit(self, handle):
        self._record("uninit", handle)
        return 0


def _loader(sdk, *, directories=None, error=None):
    @contextmanager
    def load(sdk_dir=None):
        if directories is not None:
            directories.append(sdk_dir)
        if error is not None:
            raise error
        yield sdk

    return load


def _until(check, *, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = check()
        if result is not None:
            return result
        time.sleep(.008)
    pytest.fail("camera fixture did not reach the expected state")


def _new_frame(camera, previous):
    frame = camera.preview()
    if frame is not None and (previous is None or not np.array_equal(frame, previous)):
        return frame
    return None


def _assert_released(sdk):
    assert sdk.args_for("uninit") == [(sdk.handle,)]
    assert not sdk.allocations
    assert sdk.args_for("release_source") == [
        (handle, pointer) for handle, _, pointer in sdk.args_for("read")
    ]
    owner_ids = {thread_id for _, thread_id, _ in sdk.calls}
    assert len(owner_ids) == 1
    assert threading.get_ident() not in owner_ids


def test_provider_publishes_readonly_mono_bgr_frames_at_a_limited_rate():
    sdk = _SDK()
    camera = mv_camera.MindVisionFrames(sdk_loader=_loader(sdk))
    try:
        first = _until(lambda: _new_frame(camera, None))
        first_pixels = first.copy()
        started = time.monotonic()
        second = _until(lambda: _new_frame(camera, first))
        third = _until(lambda: _new_frame(camera, second))
        assert time.monotonic() - started >= .29, "publication must be limited to about 5 fps"
        assert first.shape == (sdk.height, sdk.width, 3)
        assert first.dtype == np.uint8
        assert not first.flags.writeable
        np.testing.assert_array_equal(first[:, :, 0], first[:, :, 1])
        np.testing.assert_array_equal(first[:, :, 1], first[:, :, 2])
        np.testing.assert_array_equal(first, first_pixels, err_msg="SDK scratch reuse must not mutate published pixels")
        assert not np.array_equal(third, first)
        assert camera.error is None
    finally:
        camera.close()
        camera.close()

    assert sdk.args_for("format") == [(sdk.handle, sdk.CAMERA_MEDIA_TYPE_MONO8)]
    assert sdk.args_for("exposure") == [(sdk.handle, 20000)]
    assert sdk.args_for("gain") == [(sdk.handle, 4)]
    _assert_released(sdk)


@pytest.mark.parametrize("failure", ["missing_sdk", "no_devices", "open_failure"])
def test_provider_exposes_startup_failure_and_never_publishes_a_frame(failure):
    sdk = _SDK(present=failure != "no_devices",
               open_error=_CameraException(-1) if failure == "open_failure" else None)
    missing = FileNotFoundError("test MindVision SDK missing") if failure == "missing_sdk" else None
    camera = mv_camera.MindVisionFrames(sdk_loader=_loader(sdk, error=missing))
    try:
        assert _until(lambda: camera.error)
        assert camera.preview() is None
    finally:
        camera.close()

    assert not sdk.args_for("play")
    assert not sdk.args_for("read")
    assert not sdk.args_for("uninit"), "failed CameraInit had no camera handle to release"


def test_provider_releases_every_source_buffer_when_processing_fails():
    sdk = _SDK(process_status=-1)
    camera = mv_camera.MindVisionFrames(sdk_loader=_loader(sdk))
    try:
        assert _until(lambda: camera.error)
        assert camera.preview() is None
    finally:
        camera.close()

    assert sdk.args_for("process")
    _assert_released(sdk)


@pytest.fixture
def _offline_bridge(monkeypatch, tmp_path):
    monkeypatch.setenv("MCV_DATA_DIR", str(tmp_path / "dataset"))
    serial = Mock(side_effect=AssertionError("camera tests must not open a serial port"))
    monkeypatch.setattr("serial.Serial", serial)
    # Real mode now polls power at startup and while idle. Isolate only
    # these unrelated reads. Arm/zero calls with keywords must still fail.
    monkeypatch.setattr(Bridge, "refresh_z_limits", lambda self: None)
    bridges = []

    def start(mode, config=None):
        config_path = tmp_path / "kiosk.json"
        config_path.write_text(json.dumps(config or {}), encoding="utf-8")
        bridge = Bridge(tmp_path / "bridge", mode=mode, config_path=config_path,
                        serial_port="COM987" if mode == "real" else None)
        bridges.append(bridge)
        return bridge

    yield start

    for bridge in reversed(bridges):
        bridge.close()
    serial.assert_not_called()


def _open_camera(bridge):
    return bridge.submit(dict(protocol=VERSION, request_id=str(uuid4()), intent="camera.open", args={}))


def _snapshot_matching(bridge, predicate):
    snapshot = bridge.snapshot()
    return snapshot if predicate(snapshot) else None


def _image_from_snapshot(state):
    uri = state["frame"]
    assert uri.startswith("data:image/") and ";base64," in uri
    encoded = np.frombuffer(base64.b64decode(uri.split(",", 1)[1]), dtype=np.uint8)
    image = cv2.imdecode(encoded, cv2.IMREAD_UNCHANGED)
    assert image is not None
    return image


def test_real_bridge_passes_camera_config_and_publishes_live_pixels(monkeypatch, tmp_path, _offline_bridge):
    sdk = _SDK()
    directories = []
    monkeypatch.setattr(mv_camera, "load_mvsdk", _loader(sdk, directories=directories))
    configured_path = str(tmp_path / "installed-camera-sdk")
    bridge = _offline_bridge("real", dict(camera_sdk_dir=configured_path, camera_exposure_us=17250, camera_gain=12))
    assert not sdk.calls, "SDK initialization should be lazy"
    _open_camera(bridge)
    live = _until(lambda: _snapshot_matching(bridge, lambda s: s["evidence"] == "camera" and bool(s["frame"])))
    assert live["camera"] is True
    assert live["physical_effect_verified"] is False
    assert _image_from_snapshot(live).shape[:2] == (sdk.height, sdk.width)
    assert len(directories) == 1 and str(directories[0]) == configured_path
    assert sdk.args_for("exposure") == [(sdk.handle, 17250)]
    assert sdk.args_for("gain") == [(sdk.handle, 12)]
    first_frame = live["frame"]
    later = _until(lambda: _snapshot_matching(bridge, lambda s: s["evidence"] == "camera" and
                                               bool(s["frame"]) and s["frame"] != first_frame))
    assert later["revision"] > live["revision"]
    assert later["logs"], "camera source must use the existing operator log"


@pytest.mark.parametrize("failure", ["missing_sdk", "no_devices", "open_failure", "disconnect"])
def test_real_bridge_falls_back_with_truthful_frame_evidence(monkeypatch, _offline_bridge, failure):
    sdk = _SDK(present=failure != "no_devices",
               open_error=_CameraException(-1) if failure == "open_failure" else None)
    missing = FileNotFoundError("test MindVision SDK missing") if failure == "missing_sdk" else None
    monkeypatch.setattr(mv_camera, "load_mvsdk", _loader(sdk, error=missing))
    bridge = _offline_bridge("real")
    initial = bridge.snapshot()
    _open_camera(bridge)
    if failure == "disconnect":
        live = _until(lambda: _snapshot_matching(bridge, lambda s: s["evidence"] == "camera" and bool(s["frame"])))
        sdk.disconnect.set()
        initial = live

    fallback = _until(lambda: _snapshot_matching(bridge, lambda s: s["evidence"] == "mock" and bool(s["frame"])))
    assert fallback["mode"] == "real"
    assert fallback["camera"] is True
    assert fallback["physical_effect_verified"] is False
    assert fallback["revision"] > initial["revision"]
    assert len(fallback["logs"]) > len(initial["logs"])
    assert _image_from_snapshot(fallback).shape[:2] == (240, 320)
    if failure == "disconnect":
        _until(lambda: True if sdk.args_for("uninit") else None)
        _assert_released(sdk)


@pytest.mark.parametrize("capture", ["camera.capture", "dataset.capture"])
def test_real_capture_rejects_fallback_after_disconnect(monkeypatch, _offline_bridge, capture):
    """The SDK and serial transport are isolated by the same fixture as preview tests."""
    sdk = _SDK()
    monkeypatch.setattr(mv_camera, "load_mvsdk", _loader(sdk))
    bridge = _offline_bridge("real")
    _open_camera(bridge)
    _until(lambda: _snapshot_matching(bridge, lambda s: s["evidence"] == "camera" and s["frame"]))

    def submit(intent, **args):
        return bridge.submit(dict(protocol=VERSION, request_id=str(uuid4()), intent=intent, args=args))

    args = {}
    if capture == "dataset.capture":
        group = submit("dataset.open", design_id="DES", batch_id="TEST", resin_batch="R", category="未固化")
        args = dict(group_id=group["group_id"], role="pre_develop")
    assert submit(capture, **args)["evidence"] == "camera"
    sdk.disconnect.set()
    _until(lambda: _snapshot_matching(bridge, lambda s: s["evidence"] == "mock" and s["frame"]))
    with pytest.raises(IntentError) as error:
        submit(capture, **args)
    assert error.value.code == "NO_PREVIEW_FRAME"


def test_mock_camera_does_not_try_the_sdk_or_change_evidence(monkeypatch, _offline_bridge):
    sdk_loader = Mock(side_effect=AssertionError("Mock must not initialize MindVision"))
    monkeypatch.setattr(mv_camera, "load_mvsdk", sdk_loader)
    bridge = _offline_bridge("mock", dict(camera_sdk_dir="must-not-be-opened"))
    initial = bridge.snapshot()
    _open_camera(bridge)
    active = bridge.snapshot()
    assert initial["mode"] == active["mode"] == "mock"
    assert active["camera"] is True
    assert active["evidence"] == initial["evidence"]
    assert active["physical_effect_verified"] is False
    assert _image_from_snapshot(active).shape[:2] == (240, 320)
    sdk_loader.assert_not_called()

def test_provider_downsamples_nominal_sensor_resolution():
    class FullSizeSDK(_SDK):
        width = 3088
        height = 2064

    sdk = FullSizeSDK()
    camera = mv_camera.MindVisionFrames(sdk_loader=_loader(sdk))
    try:
        image = _until(camera.preview)
        assert image.shape == (684, 1024, 3)
        assert image.dtype == np.uint8
        assert not image.flags.writeable
    finally:
        camera.close()
    _assert_released(sdk)


def test_preview_returns_before_blocked_vendor_read_finishes():
    entered = threading.Event()
    resume = threading.Event()

    class BlockingSDK(_SDK):
        def CameraGetImageBuffer(self, handle, timeout):
            entered.set()
            if not resume.wait(3):
                raise TimeoutError("fixture timeout")
            return super().CameraGetImageBuffer(handle, timeout)

    sdk = BlockingSDK()
    camera = mv_camera.MindVisionFrames(sdk_loader=_loader(sdk))
    try:
        assert entered.wait(4)
        start = time.monotonic()
        assert camera.preview() is None
        assert time.monotonic() - start < 1.0
    finally:
        resume.set()
        camera.close()
    _assert_released(sdk)


def test_repeated_vendor_timeouts_invalidate_the_previous_frame():
    class TimeoutSDK(_SDK):
        def CameraGetImageBuffer(self, handle, timeout):
            if self.disconnect.is_set():
                self._record("timeout", handle, timeout)
                raise self.CameraException(self.CAMERA_STATUS_TIME_OUT)
            return super().CameraGetImageBuffer(handle, timeout)

    sdk = TimeoutSDK()
    camera = mv_camera.MindVisionFrames(sdk_loader=_loader(sdk))
    try:
        assert _until(camera.preview) is not None
        sdk.disconnect.set()
        assert "4 consecutive" in _until(lambda: camera.error)
        assert camera.preview() is None
    finally:
        camera.close()
    assert len(sdk.args_for("timeout")) == 4
    _assert_released(sdk)
