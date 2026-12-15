"""Offline XY registration for unmarked micrometers and textured surfaces."""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import json
import math
import os
import re
from pathlib import Path
from typing import Iterable, Sequence
from uuid import uuid4

import cv2
import numpy as np

from demo import xy_scale, xy_scan


# Provisional alias guards. These are not estimates of calibration accuracy.
OPTICAL_TOLERANCE = .08
STAGE_TOLERANCE = .25


def _optical_reference():
    return _positive(xy_scan.PIXEL_PITCH_MM * 1000)


def _check_optics(scale):
    if abs(scale / _optical_reference() - 1) > OPTICAL_TOLERANCE:
        raise ValueError("光学尺度超出参考值 ±8%，疑似隔条刻线漏检、格距填写错误或倍率变化")


def _check_stage(axes):
    nominal = xy_scale.xy_steps_per_mm()
    for axis in axes:
        for sweep in axis.sweeps:
            if abs(sweep.steps_per_mm / nominal - 1) > STAGE_TOLERANCE:
                raise ValueError("步/mm 超出名义值 ±25%，请核对脉冲记录、图像配准和机械传动")


@dataclass(frozen=True)
class Reading:
    tick_count: int
    pitch_px: float
    index_px: float
    tilt_deg: float
    tick_rms_px: float
    image_sha256: str

    def __post_init__(self):
        values = (self.pitch_px, self.index_px, self.tilt_deg, self.tick_rms_px)
        if (any(type(v) not in (float, int) or not math.isfinite(v) for v in values)
                or type(self.tick_count) is not int or self.tick_count < 5
                or self.pitch_px <= 0 or self.index_px < 0 or abs(self.tilt_deg) > 20
                or not 0 <= self.tick_rms_px <= 0.5
                or not re.fullmatch("[a-f0-9]{64}", self.image_sha256)):
            raise ValueError("invalid or low-quality tick reading")


@dataclass(frozen=True)
class TextureReading:
    index_px: float
    image_sha256: str

    def __post_init__(self):
        if (type(self.index_px) not in (float, int) or not math.isfinite(self.index_px)
                or self.index_px < 0 or not re.fullmatch("[a-f0-9]{64}", self.image_sha256)):
            raise ValueError("invalid texture reading")


@dataclass(frozen=True)
class Sweep:
    pulses: tuple[int, ...]
    readings: tuple[Reading | TextureReading, ...]
    pixels_per_step: float
    motion_rms_px: float
    um_per_pixel: float
    steps_per_mm: float


@dataclass(frozen=True)
class AxisScale:
    sweeps: tuple[Sweep, ...]
    um_per_pixel: float
    steps_per_mm: float
    direction: int
    pitch_cv: float | None
    steps_cv: float

    def steps_for_pixels(self, delta_px: float) -> float:
        """Signed, unrounded displacement for metrology only."""
        return self.direction * delta_px * self.um_per_pixel * self.steps_per_mm / 1000

    def pixels_for_steps(self, delta_steps: float) -> float:
        return delta_steps / self.steps_for_pixels(1.0)


@dataclass(frozen=True)
class Candidate:
    source: str
    ruler_id: str
    pitch_um: float | None
    x: AxisScale
    y: AxisScale
    method: str


@dataclass(frozen=True)
class RejectedSimulation:
    """Legacy synthetic stress measurements only. Cannot be saved as a candidate."""
    x: AxisScale
    y: AxisScale
    gate_error: str


def _fit(x, y):
    """Least squares in centered coordinates. Return slope, intercept and RMS."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    if not np.isfinite(x).all() or not np.isfinite(y).all() or not np.ptp(x):
        raise ValueError("invalid or degenerate regression inputs")
    dx = x - x.mean()
    slope = (dx @ (y - y.mean())) / (dx @ dx)
    residual = y - y.mean() - slope * dx
    return float(slope), float(y.mean() - slope * x.mean()), float(np.sqrt(np.mean(residual**2)))


def _gray(image, axis):
    if axis not in ("x", "y"):
        raise ValueError("expected x or y")
    if (not isinstance(image, np.ndarray) or image.ndim != 2 or image.dtype != np.uint8
            or min(image.shape) < 64):
        raise ValueError("expected a grayscale uint8 ruler frame, minimum side 64 px")
    return image if axis == "x" else image.T


def _tick_features(image, axis, *, indexed=False):
    gray = _gray(image, axis)
    h, w = gray.shape
    # Suppress smooth field shading without spreading the index into other marks.
    smooth = cv2.GaussianBlur(gray, (5, 5), 1)
    ink = cv2.morphologyEx(smooth, cv2.MORPH_BLACKHAT, np.ones((1, 31), np.uint8))
    threshold, _ = cv2.threshold(ink, 0, 255, cv2.THRESH_OTSU)
    mask = (ink > max(16, threshold)).astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    ticks = []
    for label in np.flatnonzero(stats[:, cv2.CC_STAT_HEIGHT] >= 0.18 * h):
        x, y, width, height, _ = stats[label]
        # Clipped marks near an edge cannot establish the identity of the index.
        if label == 0 or x <= 1 or x + width >= w - 1 or (indexed and (y <= 1 or y + height >= h - 1)):
            continue
        rows, cols = np.nonzero(labels[y:y+height, x:x+width] == label)
        mass = ink[y+rows, x+cols].astype(float)
        centers = np.bincount(rows, weights=(cols+x) * mass) / np.bincount(rows, weights=mass)
        slope, center, error = _fit(np.arange(height) + y - (h-1)/2, centers)
        if error <= 0.8 and abs(slope) <= math.tan(math.radians(20)):
            ticks.append((center, math.degrees(math.atan(slope)), int(height)))
    if len(ticks) < 5:
        raise ValueError("too few separated ruler ticks，刻线不足，请检查刻线漏检或放大倍率")
    centers, angles, lengths = np.array(sorted(ticks)).T
    index = int(lengths.argmax())
    unique = lengths[index] >= 1.25 * np.partition(lengths, -2)[-2]
    if indexed and not unique:
        raise ValueError("ambiguous periodic ruler: need a unique long index")
    if np.ptp(angles) > 0.5:
        raise ValueError("tick angles disagree")
    # Intercepts on the centre line track translation along the camera axis.
    # The certified distance is measured perpendicular to the engraved lines.
    projected, origin, rms = _fit(np.arange(len(centers)) - index, centers)
    if projected < 12 or rms > 0.5:
        raise ValueError("irregular or unresolved ruler spacing")
    tilt = float(np.median(angles))
    pitch = projected * math.cos(math.radians(tilt))
    reading = Reading(len(ticks), pitch, origin, tilt, rms, sha256(image.tobytes()).hexdigest())
    return reading, centers, unique


def read_ticks(image: np.ndarray, axis: str) -> Reading:
    """Compatibility API for a single indexed ruler image."""
    return _tick_features(image, axis, indexed=True)[0]


def _profile(centers, width):
    # Paint the measured line centres at subpixel resolution. A cropped
    # line cannot shift the correlation peak by weighting one long line.
    pixels = np.zeros(width, dtype=np.float32)
    for center in centers:
        start = max(0, int(center) - 8)
        stop = min(width, int(center) + 10)
        if start < stop:
            x = np.arange(start, stop)
            pixels[start:stop] += np.exp(-.5 * ((x - center) / 2)**2)
    return pixels


def _check_period(profile, projected):
    # Non-circular autocorrelation. Confirm the proposed pitch is the first
    # supported period, then use the multi-line fit for subpixel precision.
    spectrum = np.fft.rfft(profile, n=2 * len(profile))
    corr = np.fft.irfft(spectrum * np.conj(spectrum))
    peaks, = np.nonzero((corr[1:-1] >= corr[:-2]) & (corr[1:-1] > corr[2:])
                        & (corr[1:-1] > .45 * corr[0]))
    if not len(peaks) or abs(peaks[0] + 1 - projected) > 1:
        raise ValueError("刻线周期不明确，请检查刻线漏检或对比度")


def _subpixel(values, i):
    a, b, c = (float(v) for v in values[i-1:i+2])
    return i + .5 * (a-c) / (a - 2*b + c) if b > max(a, c) else float(i)


def _ruler_readings(features, width, pulses, pitch_um):
    readings = []
    index = width / 2
    previous = None
    for i, (reading, centers, _) in enumerate(features):
        _check_optics(pitch_um / reading.pitch_px)
        period = reading.pitch_px / math.cos(math.radians(reading.tilt_deg))
        profile = _profile(centers, width)
        _check_period(profile, period)
        if previous is not None:
            # Without an index the wrapped displacement has many solutions.
            # Even the largest plausible shift must fit strictly within half a tick.
            max_um = 1000 * abs(pulses[i] - pulses[i-1]) / (
                xy_scale.xy_steps_per_mm() * (1 - STAGE_TOLERANCE))
            if max_um >= .45 * pitch_um:
                raise ValueError("相邻帧可能存在整格歧义，请使用间隔更小的已记录帧")
            radius = int(.48 * period)
            scores = cv2.matchTemplate(profile[None, :], previous[None, radius:-radius],
                                       cv2.TM_CCOEFF_NORMED)[0]
            best = int(np.argmax(scores))
            if not 0 < best < len(scores)-1 or scores[best] < .75:
                raise ValueError("相邻帧刻线配准失败，请检查整格歧义或图像质量")
            index += _subpixel(scores, best) - radius
        readings.append(replace(reading, index_px=index))
        previous = profile
    return readings


def _texture_readings(frames, axis):
    readings = []
    previous = None
    for _, image in frames:
        gray = _gray(image, axis)
        h, w = gray.shape
        current = cv2.GaussianBlur(gray.astype(np.float32), (5, 5), 1)
        current -= cv2.GaussianBlur(current, (0, 0), 5)
        if previous is None:
            index = w / 2
        else:
            # Reject repetitive textures by requiring an isolated 2-D peak.
            dx, dy = min(w // 3, 512), min(h // 5, 48)
            template = previous[dy:-dy, dx:-dx]
            if template.std() < 2 or current.std() < 2:
                raise ValueError("表面纹理不足")
            scores = cv2.matchTemplate(current, template, cv2.TM_CCOEFF_NORMED)
            _, score, _, (x, y) = cv2.minMaxLoc(scores)
            if not (0 < x < 2*dx and 0 < y < 2*dy and score > .65):
                raise ValueError("纹理配准失败，请检查图像重叠和清晰度")
            shift = _subpixel(scores[y], x) - dx
            drift = _subpixel(scores[:, x], y) - dy
            scores[max(y-3,0):y+4, max(x-3,0):x+4] = -1
            if score - float(scores.max()) < .1:
                raise ValueError("纹理重复，无法唯一配准")
            if abs(drift) > max(1., .03 * abs(shift)):
                raise ValueError("横向漂移过大，请检查相机方向和轴间耦合")
            index += shift
        readings.append(TextureReading(index, sha256(image.tobytes()).hexdigest()))
        previous = current
    return readings


def _sweep(pulses, readings, pitch_um):
    if (len(readings) != len(pulses) or len(pulses) < 3
            or any(type(v) is not int for v in pulses)
            or len(set(pulses)) != len(pulses)):
        raise ValueError("need at least three distinct integer pulse positions")
    slope, _, error = _fit(pulses, [r.index_px for r in readings])
    if pitch_um is not None and np.ptp([r.tilt_deg for r in readings]) > 0.2:
        raise ValueError("ruler rotated during the sweep")
    if abs(slope) * (max(pulses) - min(pulses)) < 32 or error > 0.4:
        raise ValueError("insufficient motion or excessive motion residual")
    scale = (_optical_reference() if pitch_um is None else
             _positive(pitch_um / float(np.mean([r.pitch_px for r in readings]))))
    steps = _positive(1000 / _positive(abs(slope) * scale))
    return Sweep(tuple(pulses), tuple(readings), slope, error, scale, steps)


def _cv(values):
    return float(np.std(values, ddof=1) / np.mean(values))


def _axis(sweeps):
    if len(sweeps) < 2:
        raise ValueError("repeat each axis sweep at least twice")
    hashes = [r.image_sha256 for s in sweeps for r in s.readings]
    if len(set(hashes)) != len(hashes):
        raise ValueError("repeated frame: independent observations required")
    if any(s.pixels_per_step * sweeps[0].pixels_per_step <= 0 for s in sweeps):
        raise ValueError("inconsistent stage direction")
    pitches = [r.pitch_px for s in sweeps for r in s.readings if isinstance(r, Reading)]
    scales = [s.steps_per_mm for s in sweeps]
    pitch_cv, steps_cv = _cv(pitches) if pitches else None, _cv(scales)
    if (pitch_cv is not None and pitch_cv > 0.005) or steps_cv > 0.01:
        raise ValueError("poor scale repeatability")
    return AxisScale(tuple(sweeps), float(np.mean([s.um_per_pixel for s in sweeps])),
                     float(np.mean(scales)), 1 if sweeps[0].pixels_per_step > 0 else -1,
                     pitch_cv, steps_cv)


def _positive(value):
    if type(value) not in (float, int) or not math.isfinite(value) or value <= 0:
        raise ValueError("expected a finite positive number")
    return float(value)


def _metadata(source, ruler_id, pitch_um, method):
    if source not in ("synthetic", "bench") or not isinstance(ruler_id, str) or not ruler_id.strip():
        raise ValueError("specify source (synthetic or bench) and ruler ID")
    if method == "texture":
        if pitch_um is not None:
            raise ValueError("texture mode requires pitch_um=null")
        return source, ruler_id, None
    if method not in (None, "ruler", "indexed"):
        raise ValueError("unsupported method")
    return source, ruler_id, _positive(pitch_um)


Series = Iterable[Sequence[tuple[int, np.ndarray]]]


def measure_sweep(axis, frames, *, source, pitch_um, selected):
    """One recorded axis sweep, shared by offline and live batch capture."""
    if (not all(isinstance(image, np.ndarray) for _, image in frames)
            or len({image.shape for _, image in frames}) != 1):
        raise ValueError("inconsistent frame dimensions")
    pulses = [p for p, _ in frames]
    if any(type(p) is not int for p in pulses) or len(set(pulses)) != len(pulses):
        raise ValueError("need distinct integer pulse positions")
    if selected == "texture":
        readings = _texture_readings(frames, axis)
    else:
        features = [_tick_features(image, axis) for _, image in frames]
        if selected is None:
            # Preserve historical indexed synthetic experiments only.
            selected = ("indexed" if source == "synthetic" and all(f[2] for f in features)
                        else "ruler")
        if selected == "indexed":
            if not all(f[2] for f in features):
                raise ValueError("ambiguous indexed fixture")
            readings = [f[0] for f in features]
            for r in readings:
                _check_optics(pitch_um / r.pitch_px)
        else:
            readings = _ruler_readings(features, _gray(frames[0][1], axis).shape[1],
                                       pulses, pitch_um)
    return _sweep(pulses, readings, pitch_um), selected


def verify_sweeps(sweeps):
    """Fit the first two. Check a disjoint third without including it in the fit."""
    if len(sweeps) != 3:
        raise ValueError("需要两遍独立量测和一遍验证")
    fitted = _axis(sweeps[:2])
    _check_stage([_axis(sweeps)])
    holdout = sweeps[-1]
    deviation = abs(holdout.steps_per_mm / fitted.steps_per_mm - 1)
    if deviation > .01:
        raise ValueError("独立验证偏差超过 1%，请检查参照物和传动后重测")
    return fitted, dict(steps_per_mm=holdout.steps_per_mm, relative_error=deviation,
                        direction=fitted.direction)


def calibrate(*, x: Series, y: Series, ruler_id: str, pitch_um: float | None,
              source: str = "synthetic", method: str | None = None) -> Candidate | RejectedSimulation:
    """Register independent sweeps of (relative pulse position, grayscale image)."""
    if method not in (None, "ruler", "texture"):
        raise ValueError("expected ruler or texture")
    meta = _metadata(source, ruler_id, pitch_um, method)
    selected = method
    axes = []
    for axis, series in (("x", x), ("y", y)):
        sweeps = []
        for frames in series:
            sweep, selected = measure_sweep(axis, frames, source=source, pitch_um=meta[2],
                                              selected=selected)
            sweeps.append(sweep)
        axes.append(_axis(sweeps))
    try:
        _check_stage(axes)
    except ValueError as exc:
        if source == "synthetic" and selected == "indexed":
            return RejectedSimulation(*axes, str(exc))
        raise
    return Candidate(*meta, *axes, selected)


def _canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _record(candidate):
    if not isinstance(candidate, Candidate):
        raise ValueError(getattr(candidate, "gate_error", "invalid candidate"))
    measurement = asdict(candidate)
    schema = "mcv-xy-candidate-v2"
    if candidate.method == "indexed":
        # Preserve hashes of archived v1 files, including bench comparisons.
        schema = "mcv-xy-candidate-v1"
        measurement.pop("method")
    body = dict(schema=schema, feeds_action_request=False,
                status="offline_only", measurement=measurement)
    return {**body, "sha256": sha256(_canonical(body)).hexdigest()}


def save_candidate(path: Path, candidate: Candidate) -> None:
    """Atomic, isolated artifact. Never write a motor calibration or kiosk file."""
    path = Path(path)
    if not path.name.endswith(".xy-candidate.json"):
        raise ValueError("use a separate .xy-candidate.json file")
    _decode(_record(candidate))
    tmp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        tmp.write_bytes(_canonical(_record(candidate)) + b"\n")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _check_fields(stored, rebuilt, fields):
    # BLAS reduction order can vary between CPUs. Preserve the original
    # numbers and their checksum when arithmetic agrees within rounding noise.
    for key in fields:
        value = getattr(stored, key)
        if key == "pitch_cv" and value is None and rebuilt.pitch_cv is None:
            continue
        near_zero = key in ("motion_rms_px", "pitch_cv", "steps_cv")
        if (type(value) not in (int, float) or (near_zero and value < 0)
                or not math.isclose(value, getattr(rebuilt, key), rel_tol=1e-10,
                                    abs_tol=1e-12 if near_zero else 0)):
            raise ValueError(f"inconsistent derived value: {key}")


def _decode(record):
    try:
        body = dict(record)
        digest = body.pop("sha256")
        if digest != sha256(_canonical(body)).hexdigest():
            raise ValueError("candidate integrity check failed")
        raw = body["measurement"]
        method = "indexed" if body["schema"] == "mcv-xy-candidate-v1" else raw["method"]
        if method not in ("ruler", "texture", "indexed"):
            raise ValueError("unsupported candidate method")
        meta = _metadata(raw["source"], raw["ruler_id"], raw["pitch_um"], method)
        axes = []
        for axis in ("x", "y"):
            axis_data = dict(raw[axis])
            sweeps = []
            for entry in axis_data.pop("sweeps"):
                values = dict(entry)
                cls = TextureReading if method == "texture" else Reading
                readings = tuple(cls(**r) for r in values.pop("readings"))
                if method != "texture":
                    for r in readings:
                        _check_optics(meta[2] / r.pitch_px)
                s = Sweep(tuple(values.pop("pulses")), readings, **values)
                _check_fields(s, _sweep(s.pulses, readings, meta[2]),
                              ("pixels_per_step", "motion_rms_px", "um_per_pixel", "steps_per_mm"))
                sweeps.append(s)
            stored = AxisScale(tuple(sweeps), **axis_data)
            rebuilt = _axis(sweeps)
            if type(stored.direction) is not int or stored.direction != rebuilt.direction:
                raise ValueError("inconsistent direction")
            _check_fields(stored, rebuilt, ("um_per_pixel", "steps_per_mm", "pitch_cv", "steps_cv"))
            axes.append(stored)
        _check_stage(axes)
        result = Candidate(*meta, *axes, method)
        if _canonical(_record(result)) != _canonical(record):
            raise ValueError("unexpected candidate schema or metadata")
        return result
    except (TypeError, KeyError, OverflowError, ZeroDivisionError) as exc:
        raise ValueError("malformed XY candidate") from exc


def load_candidate(path: Path) -> Candidate:
    """Verify the original checksum, schema, quality and derived values."""
    return _decode(json.loads(Path(path).read_bytes()))


def compare_on_bench(candidate: Candidate, *, reference_id: str,
                     x: tuple[int, float], y: tuple[int, float]) -> dict:
    """Compare independent (pulse count, measured travel in µm) per axis.

    Return metrology evidence only. The caller remains responsible for provenance
    and physical review. No code here can enable the candidate for positioning.
    """
    if (not isinstance(candidate, Candidate) or candidate.source != "bench"
            or not isinstance(reference_id, str) or not reference_id.strip()):
        raise ValueError("bench captures and independent reference ID required")
    _decode(_record(candidate))
    result = {"candidate_sha256": _record(candidate)["sha256"], "reference_id": reference_id,
              "feeds_action_request": False}
    for key, scale, (steps, travel_um) in (("x", candidate.x, x), ("y", candidate.y, y)):
        if type(steps) is not int or steps <= 0:
            raise ValueError("expected a positive pulse count")
        measured = 1000 * steps / _positive(travel_um)
        result[key] = dict(steps=steps, travel_um=travel_um, reference_steps_per_mm=measured,
                           relative_error=scale.steps_per_mm / measured - 1)
    return result
