"""Adapt the frozen B1 focus recipe to the workflow's guarded Z and camera calls."""

from __future__ import annotations

from fractions import Fraction
from math import ceil, floor, isfinite
from time import monotonic, sleep
from typing import Callable

import cv2
import numpy as np

from demo.autofocus import FocusConfig, FocusSourceError
from microcleaning.control_system.planning.stage2_axes import MAX_PULSE_STEPS
from microcleaning.control_system.planning.stage2_position import Z_MAX_STEPS, Z_MIN_STEPS


class WorkflowFocusSource:
    """Read actual Z pulses and request movement only through the supplied controller."""

    def __init__(
        self,
        config: FocusConfig,
        *,
        get_z_steps: Callable[[], int | None],
        jog_z: Callable[[str, int], object],
        capture: Callable[[], np.ndarray] | None,
        cancelled: Callable[[], bool],
        steps_per_mm: float = 1000,
        mock_frame: np.ndarray | None = None,
    ) -> None:
        if (type(steps_per_mm) not in (int, float)
                or not isfinite(steps_per_mm) or steps_per_mm <= 0):
            raise ValueError("Z steps per mm must be a finite positive number")
        if capture is None and mock_frame is None:
            raise ValueError("A camera capture callback or a mock frame is required")
        self.config = config
        self._get_z_steps = get_z_steps
        self._jog_z = jog_z
        self._capture = capture
        self._cancelled = cancelled
        self._um_per_pulse = Fraction(1000) / Fraction(str(steps_per_mm))
        self._seed_gray = None if mock_frame is None else _grayscale(mock_frame).copy()
        self._origin_um: float | None = None

    def _check_running(self) -> None:
        if self._cancelled():
            raise FocusSourceError("stop_requested", "Autofocus was stopped")

    def _read_z_steps(self) -> int:
        self._check_running()
        steps = self._get_z_steps()
        if type(steps) is not int or not Z_MIN_STEPS <= steps <= Z_MAX_STEPS:
            raise FocusSourceError("invalid_z_readback", "Z position must be known before autofocus")
        if self._origin_um is None:
            center = steps * self._um_per_pulse
            half = Fraction(str(self.config.search_half_window_um))
            if not (Z_MIN_STEPS * self._um_per_pulse <= center - half
                    and center + half <= Z_MAX_STEPS * self._um_per_pulse):
                raise FocusSourceError("AUTOFOCUS_Z_WINDOW", "The configured focus window exceeds Z travel")
            self._origin_um = float(center)
        return steps

    def _pulse(self, z_um: float) -> int:
        return round(Fraction(str(z_um)) / self._um_per_pulse)

    def _um(self, pulses: int) -> float:
        return float(pulses * self._um_per_pulse)

    def position_um(self) -> float:
        return self._um(self._read_z_steps())

    def quantize_um(self, z_um: float) -> float:
        return self._um(self._pulse(z_um))

    def quantize_within_um(self, z_um: float, lower_um: float, upper_um: float) -> float:
        low = max(Z_MIN_STEPS, ceil(Fraction(str(lower_um)) / self._um_per_pulse))
        high = min(Z_MAX_STEPS, floor(Fraction(str(upper_um)) / self._um_per_pulse))
        if low > high:
            raise FocusSourceError("insufficient_z_resolution", "No pulse lies inside the autofocus window")
        return self._um(max(low, min(high, self._pulse(z_um))))

    def move_to(self, z_um: float) -> float:
        before = self._read_z_steps()
        target = self._pulse(z_um)
        delta = target - before
        if (not Z_MIN_STEPS <= target <= Z_MAX_STEPS or abs(delta) > MAX_PULSE_STEPS
                or abs(delta) * self._um_per_pulse > self.config.max_move_um):
            raise FocusSourceError("AUTOFOCUS_Z_LIMIT", "Focus movement exceeds Z travel or the single-step limit")
        if not delta:
            return self._um(before)
        self._check_running()
        try:
            result = self._jog_z("UP" if delta > 0 else "DOWN", abs(delta))
        except FocusSourceError:
            raise
        except (ValueError, OSError, RuntimeError) as error:
            reason = (getattr(error, "reason", None) or getattr(error, "reason_code", None)
                      or getattr(error, "code", None) or "z_move_failed")
            raise FocusSourceError(reason, str(error)) from error
        status = getattr(result, "status", "sent")
        if result is False or status != "sent":
            reasons = getattr(result, "reason_codes", ())
            raise FocusSourceError(next(iter(reasons), "z_move_failed"), getattr(result, "message", None))
        return self._um(self._read_z_steps())

    def _settle(self, seconds: float) -> None:
        deadline = monotonic() + seconds
        while True:
            self._check_running()
            remaining = deadline - monotonic()
            if remaining <= 0:
                return
            sleep(min(remaining, 0.02))

    def capture_gray(self, settle_seconds: float) -> np.ndarray:
        self._settle(settle_seconds)
        if self._seed_gray is not None:
            current = self.position_um()
            peak = self._origin_um + self.config.mock_peak_offset_um
            sigma = abs(current - peak) / self.config.mock_blur_scale_um
            gray = cv2.GaussianBlur(self._seed_gray, (0, 0), sigma) if sigma else self._seed_gray
        else:
            try:
                frame = self._capture()
            except TimeoutError as error:
                raise FocusSourceError("frame_timeout", str(error)) from error
            gray = _grayscale(frame)
        self._check_running()
        return gray


def _grayscale(frame: np.ndarray) -> np.ndarray:
    if not isinstance(frame, np.ndarray) or frame.dtype != np.uint8 or not frame.size:
        raise FocusSourceError("invalid_frame", "Autofocus requires a nonempty 8-bit camera frame")
    if frame.ndim == 2:
        return frame
    if frame.ndim == 3 and frame.shape[2] == 1:
        return frame[:, :, 0]
    if frame.ndim == 3 and frame.shape[2] == 3:
        return cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    raise FocusSourceError("invalid_frame", "Autofocus frames must be monochrome or BGR")
