"""Brightness measurements and bounded tuning for dataset capture."""

from dataclasses import dataclass
import json
import math
from pathlib import Path


class ExposureDeviceError(RuntimeError):
    """A frame or setting could not be obtained from the acquisition device."""


def acquisition_config(section, overrides=None):
    """Read checked-in placeholders, then overlay the existing kiosk settings."""
    path = Path(__file__).with_name("dataset_acquisition_defaults.json")
    defaults = json.loads(path.read_text(encoding="utf-8"))[section]
    if overrides is None:
        return defaults
    if not isinstance(overrides, dict) or set(overrides).difference(defaults):
        raise ValueError(f"invalid configuration section: {section}")
    return {**defaults, **overrides}


def brightness(gray):
    """Measure the encoded frame's native 8-bit grayscale pixels."""
    import numpy as np

    if gray.ndim != 2 or gray.dtype != np.uint8 or not gray.size:
        raise ValueError("brightness measurements require a nonempty 8-bit gray frame")
    p5, p95 = np.percentile(gray, (5, 95))
    return {"mean_gray": float(gray.mean()), "p5_gray": float(p5), "p95_gray": float(p95),
            "saturation_ratio": float(np.count_nonzero(gray == 255) / gray.size)}


@dataclass(frozen=True)
class ExposurePolicy:
    p95_min: float
    p95_max: float
    saturation_ratio_max: float
    contrast_min: float
    max_frames: int
    initial_light_percent: int
    light_step_percent: int
    light_min_percent: int
    light_max_percent: int
    exposure_min_us: float
    exposure_max_us: float
    exposure_step_us: float
    gain_min: int
    gain_max: int
    gain_step: int
    fresh_frame_timeout_seconds: float
    mock_gray_per_percent: float

    @classmethod
    def from_config(cls, config=None):
        section = "dataset_auto_exposure"
        values = acquisition_config(section, config)
        int_fields = ("max_frames", "initial_light_percent", "light_min_percent", "light_max_percent",
                      "light_step_percent", "gain_min", "gain_max", "gain_step")
        for key, value in values.items():
            if (type(value) not in (int, float) or not -math.inf < value < math.inf
                    or key in int_fields and type(value) is not int):
                raise ValueError(f"invalid exposure setting: {key}")
        policy = cls(**values)
        if not (0 <= policy.p95_min < policy.p95_max <= 255
                and 0 <= policy.contrast_min < 255 and 0 < policy.saturation_ratio_max <= 1
                and 1 <= policy.max_frames <= acquisition_config(section)["max_frames"]
                and 0 <= policy.light_min_percent <= policy.initial_light_percent
                <= policy.light_max_percent <= 100 and 0 < policy.light_step_percent <= 100
                and 0 < policy.exposure_min_us <= policy.exposure_max_us and policy.exposure_step_us > 0
                and 0 <= policy.gain_min <= policy.gain_max and policy.gain_step > 0
                and policy.fresh_frame_timeout_seconds > 0 and policy.mock_gray_per_percent > 0):
            raise ValueError("invalid exposure bounds")
        return policy


def exposure_decision(policy, statistics):
    p95 = statistics["p95_gray"]
    if statistics["saturation_ratio"] >= policy.saturation_ratio_max or p95 > policy.p95_max:
        return "decrease"
    if p95 < policy.p95_min:
        return "increase"
    if p95 - statistics["p5_gray"] > policy.contrast_min:
        return "qualified"
    center = (policy.p95_min + policy.p95_max) / 2
    return "increase" if p95 < center else "decrease"


def _settings_candidates(policy, current, direction):
    for key, minimum, maximum, step in (
        ("light_percent", policy.light_min_percent, policy.light_max_percent, policy.light_step_percent),
        ("exposure_us", policy.exposure_min_us, policy.exposure_max_us, policy.exposure_step_us),
        ("gain", policy.gain_min, policy.gain_max, policy.gain_step),
    ):
        if minimum > maximum:
            continue  # The configured range has no overlap with the device's actual range.
        previous = current[key]
        if previous is None:
            if key == "light_percent":
                yield key, policy.initial_light_percent
            continue
        if direction == "increase" and previous < maximum:
            yield key, min(max(previous + step, minimum), maximum)
        elif direction == "decrease" and previous > minimum:
            yield key, min(max(previous - step, minimum), maximum)


def _device_failure(reason, exc, current, frames):
    return {"status": "exposure_failed", "reason": reason, "detail": str(exc),
            "settings": current, "frames": frames}


def tune_exposure(policy, initial, sample, apply):
    """Evaluate up to the configured number of frames, recording each decision.

    The caller supplies the latest eligible grayscale frame and applies each
    proposed setting on its device owner. A reported no-op falls through to the
    next actuator with the same frame, while an actual change needs a fresh one.
    """
    current = {key: initial[key] for key in ("light_percent", "exposure_us", "gain")}
    frames = []
    reason = "frame_limit"
    for frame_number in range(1, policy.max_frames + 1):
        try:
            gray = sample()
        except (ExposureDeviceError, OSError) as exc:
            return _device_failure("frame_unavailable", exc, current, frames)
        statistics = brightness(gray)
        decision = exposure_decision(policy, statistics)
        row = {"frame": frame_number, "settings": current.copy(), "statistics": statistics,
               "decision": decision, "adjustments": []}
        frames.append(row)
        if decision == "qualified":
            return {"status": "qualified", "reason": None, "settings": current, "frames": frames}
        if frame_number == policy.max_frames:
            break
        for key, value in _settings_candidates(policy, current, decision):
            requested = {**current, key: value}
            try:
                applied = apply(requested)
            except (ExposureDeviceError, OSError) as exc:
                row["adjustments"].append({"actuator": key, "requested": value, "applied": None})
                return _device_failure("setting_failed", exc, current, frames)
            row["adjustments"].append({"actuator": key, "requested": value, "applied": applied[key]})
            if applied != current:
                current = applied.copy()
                break
        else:
            reason = "setting_limit"
            break
    return {"status": "exposure_failed", "reason": reason, "settings": current, "frames": frames}
