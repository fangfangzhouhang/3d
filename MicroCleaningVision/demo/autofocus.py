"""Bounded image-based autofocus with an offline B1 focus-stack replay mode."""

from __future__ import annotations

import argparse
from bisect import bisect_left, bisect_right
from dataclasses import asdict, dataclass
from itertools import groupby
import json
import math
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

from demo.dataset_capture import laplacian_variance
from demo.xy_scale import Z_STEPS_PER_MM
from microcleaning.control_system.planning.stage2_position import Z_MAX_STEPS, Z_MIN_STEPS


_MICROMETERS_PER_MM = 1000
_Z_MIN_UM = Z_MIN_STEPS * _MICROMETERS_PER_MM / Z_STEPS_PER_MM
_Z_MAX_UM = Z_MAX_STEPS * _MICROMETERS_PER_MM / Z_STEPS_PER_MM
_MIN_PEAK_SAMPLES = 3  # A peak needs a sample on both sides.
_COMPETING_RISE_FRACTION = .5  # Provisional half-power rebound beyond a valley.


class FrameSource(Protocol):
    def position_um(self) -> float: ...
    def move_to(self, z_um: float) -> float: ...
    def capture_gray(self, settle_seconds: float) -> np.ndarray: ...


class FocusSourceError(ValueError):
    def __init__(self, reason, detail=None):
        super().__init__(detail or reason)
        self.reason = reason


def _numeric(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


@dataclass(frozen=True)
class FocusConfig:
    calibration_status: str
    search_half_window_um: float
    coarse_step_um: float
    fine_step_um: float
    fine_half_window_um: float
    settle_seconds: float
    score_method: str
    search_mode: str
    min_step_um: int
    refinement_ratio: int
    samples_across_peak: int
    refinement_padding_steps: int
    max_refinements: int
    min_final_score_fraction: float
    roi_px: tuple[int, int, int, int] | None
    approach_direction: str
    takeup_um: float
    min_coarse_prominence: float
    min_fine_prominence: float
    peak_band_fraction: float
    max_move_um: float
    max_travel_um: float
    max_samples_per_phase: int
    readback_tolerance_um: float
    replay_max_sample_offset_um: float
    max_views: int
    max_xy_step_pulses: int
    max_xy_travel_pulses: int
    frame_timeout_seconds: float
    mock_peak_offset_um: float
    mock_blur_scale_um: float

    @classmethod
    def from_config(cls, overrides=None):
        path = Path(__file__).with_name("autofocus_defaults.json")
        defaults = json.loads(path.read_text(encoding="utf-8"))
        if overrides is None:
            overrides = {}
        if not isinstance(overrides, dict) or set(overrides).difference(defaults):
            raise ValueError("invalid autofocus configuration fields")
        # Do not combine the frozen 25 µm pitch with extra refinement sweeps:
        # their return travel alone can exhaust the frozen travel budget.
        profile = {}
        if overrides.get("search_mode") in ("adaptive", "robust"):
            profile = json.loads(path.with_name("autofocus_adaptive.json").read_text(encoding="utf-8"))
            if overrides["search_mode"] == "robust":
                # Preserve the kiosk's full-window preflight even for a local search.
                profile["search_half_window_um"] = defaults["search_half_window_um"]
        values = {**defaults, **profile, **overrides}
        integer_limits = ("max_samples_per_phase", "max_views", "max_xy_step_pulses", "max_xy_travel_pulses",
                          "max_refinements")
        for key in integer_limits:
            if type(values[key]) is not int or not 0 < values[key] <= defaults[key]:
                raise ValueError(f"invalid autofocus limit: {key}")
        numeric = ("search_half_window_um", "coarse_step_um", "fine_step_um", "fine_half_window_um", "settle_seconds",
                   "takeup_um", "min_coarse_prominence", "min_fine_prominence", "peak_band_fraction", "max_move_um",
                   "max_travel_um", "readback_tolerance_um", "replay_max_sample_offset_um",
                   "frame_timeout_seconds", "mock_peak_offset_um",
                   "mock_blur_scale_um", "min_final_score_fraction")
        for key in numeric:
            value = values[key]
            if not _numeric(value) or (value <= 0 and key not in ("settle_seconds", "mock_peak_offset_um")):
                raise ValueError(f"invalid autofocus setting: {key}")
            values[key] = float(value)
        roi = values["roi_px"]
        if roi is not None:
            if (not isinstance(roi, (list, tuple)) or len(roi) != 4 or any(type(v) is not int for v in roi)
                    or min(roi[:2]) < 0 or min(roi[2:]) <= 0):
                raise ValueError("roi_px must be [x, y, width, height] in pixels")
            values["roi_px"] = tuple(roi)
        config = cls(**values)
        if config.search_mode == "robust" and any(values[key] > defaults[key] for key in (
                "search_half_window_um", "max_move_um", "max_travel_um")):
            raise ValueError("robust search exceeds frozen motion envelope")
        if (config.score_method not in ("laplacian_variance", "tenengrad")
                or config.approach_direction not in ("up", "down")
                or config.calibration_status != defaults["calibration_status"]):
            raise ValueError("unsupported autofocus scoring method, approach direction or calibration status")
        # The calibrated 1 µm pulse is the resolution floor for the adaptive sweep.
        if (config.search_mode not in ("frozen", "adaptive", "robust")
                or type(config.min_step_um) is not int or not 1 <= config.min_step_um <= _Z_MAX_UM
                or any(type(v) is not int or not 1 <= v <= defaults["max_samples_per_phase"] for v in (
                    config.refinement_ratio, config.samples_across_peak,
                    config.refinement_padding_steps))
                or min(config.refinement_ratio, config.samples_across_peak) < 2
                or config.min_final_score_fraction > 1
                or (config.search_mode in ("adaptive", "robust") and
                    (config.min_step_um > config.fine_step_um or config.min_step_um >= config.coarse_step_um))):
            raise ValueError("invalid autofocus refinement settings")
        if not (config.settle_seconds >= 0 and 0 < config.fine_step_um <= config.coarse_step_um <= config.max_move_um
                and config.fine_step_um <= config.fine_half_window_um <= config.search_half_window_um
                and config.readback_tolerance_um < min(config.fine_step_um, config.takeup_um)
                and config.readback_tolerance_um <= defaults["readback_tolerance_um"]
                and config.takeup_um <= config.max_move_um and config.takeup_um < config.search_half_window_um
                and config.max_samples_per_phase >= _MIN_PEAK_SAMPLES
                and config.max_xy_step_pulses <= config.max_xy_travel_pulses
                and 0 < config.min_coarse_prominence < 1 and 0 < config.min_fine_prominence < 1
                and 0 < config.peak_band_fraction < 1):
            raise ValueError("invalid autofocus configuration bounds")
        return config


def _roi(gray, config):
    if not isinstance(gray, np.ndarray) or gray.ndim != 2 or gray.dtype != np.uint8 or not gray.size:
        raise FocusSourceError("invalid_frame", "focus scoring requires an 8-bit grayscale frame")
    if config.roi_px is not None:
        x, y, width, height = config.roi_px
        if x + width > gray.shape[1] or y + height > gray.shape[0]:
            raise FocusSourceError("invalid_roi", "focus ROI is outside the frame")
        gray = gray[y:y + height, x:x + width]
    return gray


def score_gray(gray, config):
    gray = _roi(gray, config)
    if config.search_mode == "robust":
        from demo.autofocus_robust import anchor_tiles, measure
        return measure(gray, config, anchor_tiles(gray))["score"]
    if config.score_method == "tenengrad":
        # Mean squared gradient, averaged over the ROI so scores are independent of area.
        gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0)
        gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1)
        return float(np.mean(gx * gx + gy * gy, dtype=np.float64))
    return laplacian_variance(gray)


class _Cancelled(Exception):
    pass


class _FocusRun:
    def __init__(self, source, config, cancelled, report, progress=None):
        self.progress = progress
        self.segment = self.total = 0
        self.stage = self.return_z_um = None
        self.source = source
        self.config = config
        self.cancelled = cancelled
        self.report = report
        self.sign = 1 if config.approach_direction == "up" else -1
        self.tolerance = config.readback_tolerance_um
        self.origin = self.read_position()
        self.position = self.origin
        self.lower = self.origin - config.search_half_window_um
        self.upper = self.origin + config.search_half_window_um
        # A replay or custom source may lack the workflow's pulse-domain preflight.
        if not _Z_MIN_UM <= self.lower < self.upper <= _Z_MAX_UM:
            raise FocusSourceError("invalid_search_window")
        report.update(start_z_um=self.origin, search_window_um=[self.lower, self.upper])

    def publish(self):
        if self.progress is not None:
            self.progress(self.stage, self.segment, self.total, self.position, self.report["samples"],
                          self.return_z_um)

    def check_running(self):
        if self.cancelled():
            raise _Cancelled

    def read_position(self):
        value = self.source.position_um()
        if not _numeric(value):
            raise FocusSourceError("invalid_z_readback")
        return float(value)

    def check_window(self, z_um):
        if not _numeric(z_um) or not self.lower <= z_um <= self.upper:
            raise FocusSourceError("search_window_exceeded", f"Z {z_um} is outside the autofocus search window")

    def quantize(self, z_um, *, sample_step=None):
        self.check_window(z_um)
        recorded = getattr(self.source, "quantize_sample_um", None)
        bounded = getattr(self.source, "quantize_within_um", None)
        if sample_step is not None and recorded is not None:
            tolerance = min(self.config.replay_max_sample_offset_um, self.config.fine_step_um / 2,
                            sample_step / 2)
            z_um = recorded(z_um, self.lower, self.upper, tolerance)
        elif bounded is not None:
            z_um = bounded(z_um, self.lower, self.upper)
        else:
            quantize = getattr(self.source, "quantize_um", None)
            if quantize is not None:
                z_um = quantize(z_um)
        self.check_window(z_um)
        return float(z_um)

    def move(self, target, phase):
        self.check_running()
        self.check_window(target)
        before = self.read_position()
        self.check_window(before)
        if abs(before - self.position) > self.tolerance:
            raise FocusSourceError("z_position_changed", "Z moved outside the focus executor")
        distance = abs(target - before)
        if distance <= self.tolerance:
            return
        if distance > self.config.max_move_um:
            raise FocusSourceError("single_step_limit", f"requested Z move {distance:g} µm exceeds the step limit")
        travel_before = self.report["travel_um"]
        if travel_before + distance > self.config.max_travel_um:
            raise FocusSourceError("total_travel_limit", "the next Z move would exceed the cumulative travel limit")
        record = {"phase": phase, "from_z_um": before, "requested_z_um": target, "z_um": None}
        self.report["moves"].append(record)
        # Preserve attempted travel in a failed report if position is unknown after an I/O failure.
        self.report["travel_um"] = travel_before + distance
        self.segment += 1
        self.publish()
        self.check_running()
        actual = self.source.move_to(target)
        if not _numeric(actual):
            raise FocusSourceError("invalid_z_readback")
        self.check_window(actual)
        record["z_um"] = actual
        traveled = abs(actual - before)
        self.report["travel_um"] = travel_before + traveled
        self.position = actual
        self.publish()
        if traveled > self.config.max_move_um:
            raise FocusSourceError("single_step_limit", "Z readback exceeded the step limit")
        if self.report["travel_um"] > self.config.max_travel_um:
            raise FocusSourceError("total_travel_limit", "Z readback exceeded the cumulative travel limit")
        if abs(actual - target) > self.tolerance:
            raise FocusSourceError("unexpected_z_readback", "Z readback differs from the guarded target")
        self.check_running()

    def reposition(self, target, phase, following):
        origin = self.position
        distance = abs(target - origin)
        if self.report["travel_um"] + distance > self.config.max_travel_um:
            raise FocusSourceError("total_travel_limit", "the reposition would exceed the cumulative travel limit")
        # A reposition is planned as multiple legal commands. Each rounded command is checked again.
        count = math.ceil(distance / self.config.max_move_um)
        setup = [self.quantize(origin + (target - origin) * index / count) for index in range(1, count)]
        setup.append(target)
        # Later sweeps depend on this peak. Count real segments within the
        # current stage, including setup splits but excluding zero-distance moves.
        stage = "return" if phase == "focus_setup" else phase.removesuffix("_setup")
        if self.config.search_mode != "robust" or stage != self.stage:
            self.segment = 0
        self.stage = stage
        self.total = self.segment
        previous = origin
        for point in (*setup, *following):
            if abs(point - previous) > self.tolerance:
                self.total += 1
                previous = point
        for point in setup:
            self.move(point, phase)

    def _points(self, lower, upper, step):
        span = upper - lower
        if span / step >= self.config.max_samples_per_phase:
            raise FocusSourceError("sample_count_limit", "the configured sweep exceeds the sampling limit")
        intervals = math.floor(span / step)
        values = [lower + index * step for index in range(intervals + 1)]
        if upper - values[-1] > self.tolerance:
            values.append(upper)
        else:
            values[-1] = upper
        if len(values) > self.config.max_samples_per_phase:
            raise FocusSourceError("sample_count_limit", "the configured sweep exceeds the sampling limit")
        return values if self.sign > 0 else list(reversed(values))

    def sweep(self, phase, lower, upper, step):
        nominal = self._points(lower, upper, step)
        start = self.quantize(min(self.upper, max(self.lower, nominal[0] - self.sign * self.config.takeup_um)))
        positions = [self.quantize(z, sample_step=step) for z in nominal]
        if hasattr(self.source, "quantize_sample_um"):
            positions = list(dict.fromkeys(positions))  # Two requests may resolve to the same recorded plane.
        if self.sign * (positions[0] - start) <= self.tolerance:
            # At a hard edge it is impossible to approach the edge from the outside.
            accessible = self.quantize(nominal[0] + self.sign * self.config.takeup_um, sample_step=step)
            rest = [z for z in positions[1:] if self.sign * (z - accessible) > self.tolerance]
            positions = [accessible, *rest]
        if (len(positions) < _MIN_PEAK_SAMPLES or self.sign * (positions[0] - start) <= self.tolerance
                or any(self.sign * (b - a) <= self.tolerance for a, b in zip(positions, positions[1:]))):
            raise FocusSourceError("insufficient_z_resolution", "not enough distinct Z samples in the approach direction")
        self.reposition(start, f"{phase}_setup", positions)
        samples = []
        for target in positions:
            self.move(target, phase)
            samples.append(self.sample(phase))
        return samples

    def sample(self, phase, *, action=None):
        self.check_running()
        gray = self.source.capture_gray(self.config.settle_seconds)
        self.check_running()
        position = self.read_position()
        self.check_window(position)
        if abs(position - self.position) > self.tolerance:
            raise FocusSourceError("z_position_changed", "Z changed while sampling the frame")
        if self.config.search_mode == "robust":
            from demo.autofocus_robust import anchor_tiles, measure
            roi = _roi(gray, self.config)
            if phase == "origin":
                self.report.update(roi_shape=list(roi.shape), anchor_tiles=anchor_tiles(roi))
            if list(roi.shape) != self.report["roi_shape"]:
                raise FocusSourceError("invalid_frame", "the focus image dimensions changed")
            row = dict(phase=phase, z_um=position, move_index=len(self.report["moves"]),
                       **measure(roi, self.config, self.report["anchor_tiles"]))
            if action:
                row["action"] = action
        else:
            row = {"phase": phase, "z_um": position, "score": score_gray(gray, self.config)}
        self.report["samples"].append(row)
        self.publish()
        return row

    def final_approach(self, z_um):
        start = self.quantize(min(self.upper, max(self.lower, z_um - self.sign * self.config.takeup_um)))
        if self.sign * (z_um - start) <= self.tolerance:
            raise FocusSourceError("approach_unavailable", "the selected plane cannot be approached within the search window")
        self.return_z_um = z_um
        self.reposition(start, "focus_setup", [z_um])
        self.move(z_um, "focus_approach")
        return self.position


def _peak(samples, config):
    values = [row["score"] for row in samples]
    best = max(values)
    if best <= 0 or best == min(values):
        return None, best, 0.0, "flat_curve"
    high = [index for index, value in enumerate(values) if value >= best * config.peak_band_fraction]
    left, right = high[0], high[-1]
    if left == 0 or right == len(values) - 1:
        return None, best, 0.0, "peak_at_sweep_edge"
    if len(high) != right - left + 1:
        return None, best, 0.0, "multiple_competing_peaks"
    if config.search_mode in ("adaptive", "robust"):
        # A narrow peak between coarse samples may fall below the high band.
        # Walk outwards from both edges. A rebound by half the peak power
        # after a valley is substantial even if its apex wasn't sampled.
        for flank in (reversed(values[:left]), values[right + 1:]):
            valley = best
            previous_rise = 0.0
            for score in flank:
                valley = min(valley, score)
                # Two adjacent shoulders can straddle a missed narrow apex.
                # Require support at both samples for the lower threshold.
                rise = (score - valley) / best
                supported = min(previous_rise, rise) >= .30
                previous_rise = rise
                if supported or rise >= _COMPETING_RISE_FRACTION:
                    return None, best, 0.0, "multiple_competing_peaks"
    prominence = (best - max(min(values[:left]), min(values[right + 1:]))) / best
    # Use an actually measured point near the center of a broad high-score band.
    center_z = (samples[left]["z_um"] + samples[right]["z_um"]) / 2
    picked = min(high, key=lambda index: abs(samples[index]["z_um"] - center_z))
    return samples[picked]["z_um"], best, prominence, None


def _refine(run, coarse, z_coarse):
    """Adapt the sampling pitch to the measured high-score band, in whole µm."""
    config = run.config
    step = config.coarse_step_um
    center, samples = z_coarse, coarse
    report = run.report
    report["refinements"] = []
    for index in range(config.max_refinements):
        threshold = config.peak_band_fraction * max(row["score"] for row in samples)
        band = [row["z_um"] for row in samples if row["score"] >= threshold]
        width = max(band) - min(band)
        # A single near-maximum sample resolves the width only to one old interval.
        pitch = min(config.fine_step_um, step / config.refinement_ratio,
                    max(step, width) / config.samples_across_peak)
        next_step = max(config.min_step_um, math.floor(pitch))
        radius = max(abs(z - center) for z in band) + config.refinement_padding_steps * step
        if index == 0:
            radius = max(radius, config.fine_half_window_um)
        radius = math.ceil(radius / next_step) * next_step
        lower = max(run.lower, center - radius)
        upper = min(run.upper, center + radius)
        phase = "fine" if index == 0 else f"refine_{index + 1}"
        report["refinements"].append(dict(phase=phase, previous_band_um=width,
                                          step_um=next_step, window_um=[lower, upper]))
        samples = run.sweep(phase, lower, upper, next_step)
        center, score, prominence, reason = _peak(samples, config)
        report.update(peak_score=score, confidence=min(report["confidence"], prominence))
        if reason is not None or prominence < config.min_fine_prominence:
            report.update(status="low_confidence", reason=f"{phase}_{reason or 'relative_prominence'}")
            return None
        if next_step == config.min_step_um:
            return center
        step = next_step
    report.update(status="low_confidence", reason="refinement_budget_exhausted")
    return None


def run_focus(source: FrameSource, config: FocusConfig, *, cancelled=lambda: False, target_id=None, progress=None):
    """Run ordered sweeps and report a Z only after a guarded final approach."""
    report = {"status": "failed", "z_focus_um": None, "peak_score": None, "confidence": None, "reason": None,
              "samples": [], "moves": [], "travel_um": 0.0, "settings": asdict(config)}
    if target_id is not None:
        if not isinstance(target_id, str) or not target_id.strip():
            raise ValueError("invalid focus target ID")
        report["target_id"] = target_id
    try:
        if cancelled():
            raise _Cancelled
        run = _FocusRun(source, config, cancelled, report, progress)
        if config.search_mode == "robust":
            from demo.autofocus_robust import search
            search(run)
            return report
        coarse = run.sweep("coarse", run.lower, run.upper, config.coarse_step_um)
        z_coarse, score, confidence, reason = _peak(coarse, config)
        report.update(peak_score=score, confidence=confidence)
        if reason is not None or confidence < config.min_coarse_prominence:
            report.update(status="low_confidence", reason=f"coarse_{reason or 'relative_prominence'}")
            return report
        if config.search_mode == "adaptive":
            z_fine = _refine(run, coarse, z_coarse)
            if z_fine is None:
                return report
        else:
            lower = max(run.lower, z_coarse - config.fine_half_window_um)
            upper = min(run.upper, z_coarse + config.fine_half_window_um)
            fine = run.sweep("fine", lower, upper, config.fine_step_um)
            z_fine, score, prominence, reason = _peak(fine, config)
            report.update(peak_score=score, confidence=min(confidence, prominence))
            if reason is not None or prominence < config.min_fine_prominence:
                report.update(status="low_confidence", reason=f"fine_{reason or 'relative_prominence'}")
                return report
        final = run.final_approach(z_fine)
        if config.search_mode == "adaptive":
            verification = run.sample("verify")
            if verification["score"] < report["peak_score"] * config.min_final_score_fraction:
                report.update(status="low_confidence", reason="final_score_drop")
                return report
            run.check_running()
        report.update(status="focused", z_focus_um=final)
    except _Cancelled:
        report.update(status="cancelled", reason="stop_requested")
    except (ValueError, OSError, RuntimeError, cv2.error) as exc:
        stopped = cancelled()
        report.update(status="cancelled" if stopped else "failed",
                      reason="stop_requested" if stopped else getattr(exc, "reason", "source_error"), detail=str(exc))
    return report


def _validate_focus_curve(report, requested_z):
    """Recheck the recorded phases and final observation before publishing a candidate."""
    settings = report.get("settings")
    if not isinstance(settings, dict) or set(settings) != set(FocusConfig.__dataclass_fields__):
        raise ValueError("missing focus settings")
    config = FocusConfig.from_config(settings)
    samples = report["samples"]
    z = report["z_focus_um"]
    if (not _numeric(requested_z) or abs(requested_z - z) > config.readback_tolerance_um
            or not _numeric(report.get("peak_score")) or report["peak_score"] <= 0
            or any(not isinstance(s, dict) or not _numeric(s.get("z_um"))
                   or not _Z_MIN_UM <= s["z_um"] <= _Z_MAX_UM
                   or not _numeric(s.get("score")) or s["score"] < 0 for s in samples)):
        raise ValueError("invalid recorded focus curve")
    if config.search_mode == "robust":
        from demo.autofocus_robust import validate
        validate(report, requested_z, config)
        return
    if "recovery_target" in report or any("move_index" in s for s in samples):
        raise ValueError("robust evidence cannot change search mode")
    expected = ["coarse", "fine"]
    if config.search_mode == "adaptive":
        refinements = report.get("refinements")
        if (not isinstance(refinements, list) or not 1 <= len(refinements) <= config.max_refinements
                or not all(isinstance(r, dict) for r in refinements)
                or refinements[-1].get("step_um") != config.min_step_um):
            raise ValueError("incomplete autofocus refinement")
        expected.extend(f"refine_{i}" for i in range(2, len(refinements) + 1))
        if [r.get("phase") for r in refinements] != expected[1:]:
            raise ValueError("invalid refinement order")
        last = samples[-1]
        if (last.get("phase") != "verify" or abs(last["z_um"] - z) > config.readback_tolerance_um
                or last["score"] < config.min_final_score_fraction * report["peak_score"]):
            raise ValueError("missing or inconsistent final verification")
        samples = samples[:-1]
    elif "refinements" in report:
        raise ValueError("unexpected refinement for frozen autofocus")
    phases = [(name, list(rows)) for name, rows in groupby(samples, key=lambda s: s.get("phase"))]
    if [name for name, _ in phases] != expected:
        raise ValueError("missing, duplicate or out-of-order focus phase")
    sign = 1 if config.approach_direction == "up" else -1
    for name, rows in phases:
        if (not _MIN_PEAK_SAMPLES <= len(rows) <= config.max_samples_per_phase
                or any(sign * (b["z_um"] - a["z_um"]) <= 0 for a, b in zip(rows, rows[1:]))):
            raise ValueError("invalid focus sweep")
        selected, score, prominence, reason = _peak(rows, config)
        limit = config.min_coarse_prominence if name == "coarse" else config.min_fine_prominence
        if reason or prominence < limit:
            raise ValueError("unconfirmed focus peak")
    if selected != requested_z or score != report["peak_score"]:
        raise ValueError("final focus disagrees with measured peak")


def save_focus(path, target_id, report, *, evidence):
    """Atomically save a measured offline candidate, with its curve and units."""
    from demo.capture_store import _write_json

    if (evidence not in ("synthetic", "offline_replay") or not isinstance(target_id, str)
            or not target_id.strip() or not isinstance(report, dict)
            or report.get("evidence", evidence) != evidence or report.get("target_id", target_id) != target_id):
        raise ValueError("an offline evidence label and target ID are required")
    z = report.get("z_focus_um")
    moves = report.get("moves") or []
    samples = report.get("samples") or []
    if (report.get("status") != "focused" or report.get("reason") is not None
            or not _numeric(z) or not _Z_MIN_UM <= z <= _Z_MAX_UM
            or not isinstance(moves, list) or not moves or not isinstance(moves[-1], dict)
            or moves[-1].get("phase") != "focus_approach" or moves[-1].get("z_um") != z
            or not isinstance(samples, list) or not samples):
        raise ValueError("cannot save an unconfirmed focus")
    _validate_focus_curve(report, moves[-1].get("requested_z_um"))
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    _write_json(destination, dict(report, target_id=target_id, Z_focus=z, unit="um",
                                  evidence=evidence, physical_effect_verified=False))


class ReplayFrameSource:
    """Read actual PNGs at their recorded Z without synthesizing missing planes."""

    def __init__(self, directory, *, start_z_um=None, tolerance_um=None, max_sample_offset_um=None):
        directory = Path(directory)
        defaults = FocusConfig.from_config()
        tolerance_um = defaults.readback_tolerance_um if tolerance_um is None else tolerance_um
        max_sample_offset_um = defaults.replay_max_sample_offset_um if max_sample_offset_um is None else max_sample_offset_um
        if any(not _numeric(value) or value <= 0 for value in (tolerance_um, max_sample_offset_um)):
            raise ValueError("replay tolerances must be finite and positive")
        self.tolerance = tolerance_um
        self.max_sample_offset_um = max_sample_offset_um
        group = json.loads((directory / "group.json").read_text(encoding="utf-8"))
        if not isinstance(group, dict) or group.get("group_type") != "focus_stack":
            raise FocusSourceError("replay_not_focus_stack", "choose a B1 focus_stack group directory")
        self.images = {}
        for image in directory.glob("*.png"):
            sidecar = json.loads(image.with_suffix(".json").read_text(encoding="utf-8"))
            if (not isinstance(sidecar, dict) or sidecar.get("file") != image.name
                    or sidecar.get("role") != "focus_frame" or not _numeric(sidecar.get("stage_z"))):
                raise FocusSourceError("replay_invalid_sidecar", str(image))
            coordinate = sidecar["stage_z"] * _MICROMETERS_PER_MM
            if not math.isfinite(coordinate) or coordinate in self.images:
                raise FocusSourceError("replay_invalid_z", "focus stack contains a nonfinite or duplicate Z")
            self.images[coordinate] = image
        self.positions = sorted(self.images)
        if len(self.positions) < _MIN_PEAK_SAMPLES:
            raise FocusSourceError("replay_incomplete_stack", "focus stack has fewer than three planes")
        lower, upper = self.positions[0], self.positions[-1]
        self.position = self.move_to((lower + upper) / 2 if start_z_um is None else start_z_um)

    def position_um(self):
        return self.position

    def quantize_within_um(self, z_um, lower_um, upper_um):
        # Repositioning may traverse unobserved intermediate Z values. It still stays inside the stack.
        lower = max(self.positions[0], lower_um)
        upper = min(self.positions[-1], upper_um)
        if lower > upper or z_um < lower - self.max_sample_offset_um or z_um > upper + self.max_sample_offset_um:
            raise FocusSourceError("replay_outside_recording", f"Z {z_um:g} µm was outside the recorded stack")
        return min(max(z_um, lower), upper)

    def quantize_sample_um(self, z_um, lower_um, upper_um, match_offset_um):
        # Search a bounded slice. The reported position is the Z of the selected image.
        if z_um < self.positions[0] - match_offset_um or z_um > self.positions[-1] + match_offset_um:
            raise FocusSourceError("replay_outside_recording", f"Z {z_um:g} µm was outside the recorded stack")
        lo = bisect_left(self.positions, lower_um)
        hi = bisect_right(self.positions, upper_um, lo)
        index = bisect_left(self.positions, z_um, lo, hi)
        candidates = self.positions[max(lo, index - 1):min(hi, index + 1)]
        if not candidates:
            raise FocusSourceError("replay_plane_missing", f"no recorded frame within the search window at Z {z_um:g} µm")
        nearest = min(candidates, key=lambda z: abs(z - z_um))
        if abs(nearest - z_um) > match_offset_um:
            raise FocusSourceError("replay_plane_missing", f"no recorded frame near Z {z_um:g} µm within the configured offset")
        return nearest

    def move_to(self, z_um):
        if (not _numeric(z_um) or z_um < self.positions[0] - self.tolerance
                or z_um > self.positions[-1] + self.tolerance):
            raise FocusSourceError("replay_outside_recording", f"Z {z_um} µm was outside the recorded stack")
        self.position = float(z_um)
        return self.position

    def capture_gray(self, settle_seconds):
        index = bisect_left(self.positions, self.position)
        candidates = self.positions[max(0, index - 1):index + 1]
        nearest = min(candidates, key=lambda z: abs(z - self.position))
        if abs(nearest - self.position) > self.tolerance:
            raise FocusSourceError("replay_plane_missing", f"no recorded frame at Z {self.position:g} µm")
        data = np.frombuffer(self.images[nearest].read_bytes(), dtype=np.uint8)
        gray = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)
        if gray is None:
            raise FocusSourceError("replay_invalid_image", str(self.images[nearest]))
        return gray


def main(argv=None):
    from demo.capture_store import _write_json

    parser = argparse.ArgumentParser(description="Replay autofocus against a B1 focus_stack group")
    parser.add_argument("group", type=Path, help="group directory containing group.json and recorded PNGs")
    parser.add_argument("--config", type=Path, help="JSON overrides to demo/autofocus_defaults.json")
    parser.add_argument("--start-z-um", type=float, help="start Z in micrometers, defaults to the stack midpoint")
    parser.add_argument("--output", required=True, type=Path, help="write the focus report here")
    args = parser.parse_args(argv)
    try:
        overrides = json.loads(args.config.read_text(encoding="utf-8")) if args.config else None
        config = FocusConfig.from_config(overrides)
        source = ReplayFrameSource(args.group, start_z_um=args.start_z_um, tolerance_um=config.readback_tolerance_um,
                                   max_sample_offset_um=config.replay_max_sample_offset_um)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    report = run_focus(source, config)
    report.update(evidence="offline_replay", recording=str(args.group))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    _write_json(args.output, report)
    return 0 if report["status"] in ("focused", "low_confidence") else 1


if __name__ == "__main__":
    raise SystemExit(main())
