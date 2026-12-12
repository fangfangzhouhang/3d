"""Measure XY scale from labelled grayscale micrometer sweeps. No device I/O.

One known, unique long index mark must remain visible in every frame. Unmarked
periodic rulings are ambiguous modulo a whole pitch, so fail closed on them.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import math
import os
from pathlib import Path
from typing import Sequence
from uuid import uuid4

import cv2
import numpy as np


@dataclass(frozen=True)
class Reading:
    tick_count: int
    pitch_px: float
    index_px: float
    tilt_deg: float
    tick_rms_px: float
    image_sha256: str


@dataclass(frozen=True)
class Sweep:
    pulses: tuple[int, ...]
    readings: tuple[Reading, ...]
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
    pitch_cv: float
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
    pitch_um: float
    x: AxisScale
    y: AxisScale


def _fit(x, y):
    """Least squares in centered coordinates. Return slope, intercept and RMS."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    dx = x - x.mean()
    slope = (dx @ (y - y.mean())) / (dx @ dx)
    residual = y - y.mean() - slope * dx
    return float(slope), float(y.mean() - slope * x.mean()), float(np.sqrt(np.mean(residual**2)))


def read_ticks(image: np.ndarray, axis: str) -> Reading:
    """Fit the dark tick train, correcting for in-plane tilt relative to axis."""
    if axis not in ("x", "y"):
        raise ValueError("expected x or y")
    if (not isinstance(image, np.ndarray) or image.ndim != 2 or image.dtype != np.uint8
            or min(image.shape) < 64):
        raise ValueError("expected a grayscale uint8 ruler frame, minimum side 64 px")
    gray = image if axis == "x" else image.T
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
        if label == 0 or x <= 1 or x + width >= w - 1 or y <= 1 or y + height >= h - 1:
            continue
        rows, cols = np.nonzero(labels[y:y+height, x:x+width] == label)
        mass = ink[y+rows, x+cols].astype(float)
        centers = np.bincount(rows, weights=(cols+x) * mass) / np.bincount(rows, weights=mass)
        slope, center, error = _fit(np.arange(height) + y - (h-1)/2, centers)
        if error <= 0.8 and abs(slope) <= math.tan(math.radians(20)):
            ticks.append((center, math.degrees(math.atan(slope)), int(height)))
    if len(ticks) < 5:
        raise ValueError("too few separated ruler ticks")
    centers, angles, lengths = np.array(sorted(ticks)).T
    index = int(lengths.argmax())
    if lengths[index] < 1.25 * np.partition(lengths, -2)[-2]:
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
    return Reading(len(ticks), pitch, origin, tilt, rms, sha256(image.tobytes()).hexdigest())


def _sweep(pulses, readings, pitch_um):
    if (len(readings) != len(pulses) or len(pulses) < 3
            or any(type(v) is not int for v in pulses)
            or len(set(pulses)) != len(pulses)):
        raise ValueError("need at least three distinct integer pulse positions")
    slope, _, error = _fit(pulses, [r.index_px for r in readings])
    if np.ptp([r.tilt_deg for r in readings]) > 0.2:
        raise ValueError("ruler rotated during the sweep")
    if abs(slope) * (max(pulses) - min(pulses)) < 32 or error > 0.4:
        raise ValueError("insufficient motion or excessive motion residual")
    scale = pitch_um / float(np.mean([r.pitch_px for r in readings]))
    steps = 1000 / (abs(slope) * scale)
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
    pitches = [r.pitch_px for s in sweeps for r in s.readings]
    scales = [s.steps_per_mm for s in sweeps]
    pitch_cv, steps_cv = _cv(pitches), _cv(scales)
    if pitch_cv > 0.005 or steps_cv > 0.01:
        raise ValueError("poor scale repeatability")
    return AxisScale(tuple(sweeps), float(np.mean([s.um_per_pixel for s in sweeps])),
                     float(np.mean(scales)), 1 if sweeps[0].pixels_per_step > 0 else -1,
                     pitch_cv, steps_cv)


def _positive(value):
    if type(value) not in (float, int) or not math.isfinite(value) or value <= 0:
        raise ValueError("expected a finite positive number")
    return float(value)


def _metadata(source, ruler_id, pitch_um):
    if source not in ("synthetic", "bench") or not isinstance(ruler_id, str) or not ruler_id.strip():
        raise ValueError("specify source (synthetic or bench) and ruler ID")
    return source, ruler_id, _positive(pitch_um)


Series = Sequence[Sequence[tuple[int, np.ndarray]]]


def calibrate(*, x: Series, y: Series, ruler_id: str, pitch_um: float,
              source: str = "synthetic") -> Candidate:
    """Input per axis: independent sweeps of (relative pulse position, image)."""
    meta = _metadata(source, ruler_id, pitch_um)
    axes = []
    for axis, series in (("x", x), ("y", y)):
        sweeps = []
        for frames in series:
            if len({image.shape for _, image in frames}) != 1:
                raise ValueError("inconsistent frame dimensions")
            readings = [read_ticks(image, axis) for _, image in frames]
            sweeps.append(_sweep([p for p, _ in frames], readings, pitch_um))
        axes.append(_axis(sweeps))
    return Candidate(*meta, *axes)


def _canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _record(candidate):
    body = dict(schema="mcv-xy-candidate-v1", feeds_action_request=False,
                status="offline_only", measurement=asdict(candidate))
    return {**body, "sha256": sha256(_canonical(body)).hexdigest()}


def save_candidate(path: Path, candidate: Candidate) -> None:
    """Atomic, isolated artifact. Never write a motor calibration or kiosk file."""
    path = Path(path)
    if not path.name.endswith(".xy-candidate.json"):
        raise ValueError("use a separate .xy-candidate.json file")
    tmp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        tmp.write_bytes(_canonical(_record(candidate)) + b"\n")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def load_candidate(path: Path) -> Candidate:
    """Verify the checksum and reconstruct derived values from recorded readings."""
    data = json.loads(Path(path).read_bytes())
    try:
        raw = data["measurement"]
        meta = _metadata(raw["source"], raw["ruler_id"], raw["pitch_um"])
        axes = []
        for axis in ("x", "y"):
            sweeps = []
            for s in raw[axis]["sweeps"]:
                readings = [Reading(**r) for r in s["readings"]]
                sweeps.append(_sweep(s["pulses"], readings, meta[2]))
            axes.append(_axis(sweeps))
        result = Candidate(*meta, *axes)
        if _canonical(_record(result)) != _canonical(data):
            raise ValueError("candidate integrity check failed")
        return result
    except (TypeError, KeyError, OverflowError, ZeroDivisionError) as exc:
        raise ValueError("malformed XY candidate") from exc


def compare_on_bench(candidate: Candidate, *, reference_id: str,
                     x: tuple[int, float], y: tuple[int, float]) -> dict:
    """Compare independent (pulse count, measured travel in µm) per axis.

    Return metrology evidence only. The caller remains responsible for provenance
    and physical review. No code here can enable the candidate for positioning.
    """
    if candidate.source != "bench" or not isinstance(reference_id, str) or not reference_id.strip():
        raise ValueError("bench captures and independent reference ID required")
    result = {"candidate_sha256": _record(candidate)["sha256"], "reference_id": reference_id,
              "feeds_action_request": False}
    for key, scale, (steps, travel_um) in (("x", candidate.x, x), ("y", candidate.y, y)):
        if type(steps) is not int or steps <= 0:
            raise ValueError("expected a positive pulse count")
        measured = 1000 * steps / _positive(travel_um)
        result[key] = dict(steps=steps, travel_um=travel_um, reference_steps_per_mm=measured,
                           relative_error=scale.steps_per_mm / measured - 1)
    return result
