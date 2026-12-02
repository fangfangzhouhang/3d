"""Offline SDK tests for applying dataset capture settings and obtaining fresh pixels."""

import ctypes
import threading
from contextlib import contextmanager
from types import SimpleNamespace

import numpy as np
import pytest

from demo import mv_camera


class _SDK:
    CAMERA_MEDIA_TYPE_MONO8 = 0x01080001

    def __init__(self):
        self.calls = []
        self.exposure = 0
        self.gain = 0
        self.previous = None
        self.stale_on_next_read = None
        self.flush_status = 0
        self.on_set_exposure = lambda: None
        self.raw = ctypes.create_string_buffer(4)
        self.output = ctypes.create_string_buffer(4)

    def _record(self, name, *args):
        self.calls.append((name, threading.get_ident(), args))

    def recorded(self, name):
        return [args for operation, _, args in self.calls if operation == name]

    def CameraSdkInit(self, language):
        self._record("init", language)

    def CameraEnumerateDevice(self):
        return [SimpleNamespace(GetProductName=lambda: "MV-SUA630M")]

    def CameraInit(self, device, load_mode, team):
        return 1

    def CameraGetCapability(self, handle):
        return SimpleNamespace(
            sIspCapacity=SimpleNamespace(bMonoSensor=True),
            sResolutionRange=SimpleNamespace(iWidthMax=2, iHeightMax=2),
            sExposeDesc=SimpleNamespace(uiAnalogGainMin=4, uiAnalogGainMax=32),
        )

    def CameraSetTriggerMode(self, handle, mode):
        self._record("trigger_mode", mode)

    def CameraSetIspOutFormat(self, handle, pixel_format):
        self._record("pixel_format", pixel_format)

    def CameraSetAeState(self, handle, enabled):
        self._record("auto_exposure", enabled)

    def CameraGetExposureTimeRange(self, handle):
        return 500, 100000, 10

    def CameraSetExposureTime(self, handle, exposure):
        self._record("set_exposure", exposure)
        self.on_set_exposure()
        self.previous = self.exposure, self.gain
        self.exposure = round(exposure / 10) * 10

    def CameraSetAnalogGain(self, handle, gain):
        self._record("set_gain", gain)
        self.gain = gain

    def CameraGetExposureTime(self, handle):
        self._record("get_exposure")
        return self.exposure

    def CameraGetAnalogGain(self, handle):
        self._record("get_gain")
        return self.gain

    def CameraGetAnalogGainX(self, handle):
        self._record("get_gain_ratio")
        return self.gain / 4

    def CameraPlay(self, handle):
        self._record("play")

    def CameraAlignMalloc(self, length, alignment):
        self._record("allocate")
        return ctypes.addressof(self.output)

    def CameraClearBuffer(self, handle):
        self._record("clear")
        self.stale_on_next_read, self.previous = self.previous, None
        return self.flush_status

    def CameraGetImageBuffer(self, handle, timeout):
        exposure, gain = self.stale_on_next_read or (self.exposure, self.gain)
        self.stale_on_next_read = None
        self._record("read", exposure, gain)
        address = ctypes.addressof(self.raw)
        ctypes.memset(address, gain, 4)
        return address, SimpleNamespace(iWidth=2, iHeight=2, uBytes=4, uiExpTime=exposure,
                                        fAnalogGain=gain / 4, uiMediaType=self.CAMERA_MEDIA_TYPE_MONO8)

    def CameraImageProcess(self, handle, raw, output, head):
        ctypes.memmove(output, raw, head.uBytes)

    def CameraReleaseImageBuffer(self, handle, raw):
        self._record("release")

    def CameraAlignFree(self, output):
        self._record("free")

    def CameraStop(self, handle):
        self._record("stop")

    def CameraUnInit(self, handle):
        self._record("uninit")


@pytest.fixture
def provider(monkeypatch):
    sdk = _SDK()

    @contextmanager
    def loader(_):
        yield sdk

    monkeypatch.setattr(mv_camera, "_PERIOD", .01)
    camera = mv_camera.MindVisionFrames(sdk_loader=loader)
    try:
        # Wait for initialization before the first explicit capture request.
        for _ in range(200):
            if camera.capture_sample() is not None:
                break
            threading.Event().wait(.005)
        else:
            pytest.fail(camera.error or "SDK fixture did not publish a preview")
        yield camera, sdk
    finally:
        camera.close()
        assert sdk.recorded("free") == [()]
        assert sdk.recorded("uninit") == [()]
        assert len(sdk.recorded("read")) == len(sdk.recorded("release"))
        owners = {thread for _, thread, _ in sdk.calls}
        assert len(owners) == 1 and threading.get_ident() not in owners


def test_apply_waits_for_matching_pixels_and_reports_effective_settings(provider):
    camera, sdk = provider
    initial = camera.capture_sample()
    assert camera.capture_limits() == {"exposure_us": (500, 100000), "gain": (4, 32)}
    sdk.previous = None
    sample = camera.apply_capture_settings(30254, 12)
    assert (sample.exposure_us, sample.gain) == (30250, 12)
    assert sample.sequence > initial.sequence
    assert not sample.frame.flags.writeable
    np.testing.assert_array_equal(sample.frame, np.full((2, 2, 3), 12, dtype=np.uint8))
    assert camera.capture_settings() == (30250, 12)
    cleared_at = next(i for i, (name, _, _) in enumerate(sdk.calls) if name == "clear")
    reads = [args for name, _, args in sdk.calls[cleared_at:] if name == "read"]
    assert reads[:2] == [(20000, 4), (30250, 12)]

    refreshed = camera.refresh_capture_frame()
    assert refreshed.sequence > sample.sequence
    assert (refreshed.exposure_us, refreshed.gain) == (30250, 12)
    assert sdk.recorded("clear") == [(), ()]
    assert sdk.recorded("set_exposure") == [(20000,), (30254,)]
    assert sdk.recorded("set_gain") == [(4,), (12,)]


@pytest.mark.parametrize("exposure,gain", [(499, 4), (float("nan"), 4), (20000, 33), (20000, True)])
def test_out_of_range_request_leaves_camera_running(provider, exposure, gain):
    camera, sdk = provider
    with pytest.raises(ValueError, match="SDK range"):
        camera.apply_capture_settings(exposure, gain)
    assert camera.capture_settings() == (20000, 4)
    assert camera.error is None
    assert sdk.recorded("set_exposure") == [(20000,)]
    assert sdk.recorded("set_gain") == [(4,)]


def test_sdk_failure_invalidates_sample_and_cancels_requests(provider):
    camera, sdk = provider
    sdk.flush_status = -1
    with pytest.raises(RuntimeError, match="flush capture queue"):
        camera.refresh_capture_frame()
    assert camera.preview() is None
    assert camera.capture_sample() is None
    assert camera.capture_limits() is None
    with pytest.raises(RuntimeError, match="flush capture queue"):
        camera.apply_capture_settings(30000, 8)


def test_timeout_during_sdk_write_prevents_late_frame_and_gain_write(provider):
    camera, sdk = provider
    started = threading.Event()
    release = threading.Event()

    def block_exposure():
        started.set()
        release.wait(2)

    sdk.on_set_exposure = block_exposure
    try:
        with pytest.raises(TimeoutError):
            camera.apply_capture_settings(30000, 12, timeout=.2)
        assert started.is_set()
        assert camera.preview() is None and camera.capture_sample() is None
        assert "timed out" in camera.error
    finally:
        release.set()
    camera.close()
    assert camera.preview() is None
    assert sdk.recorded("set_gain") == [(4,)]
