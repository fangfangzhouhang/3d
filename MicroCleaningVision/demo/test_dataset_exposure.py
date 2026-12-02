"""Synthetic exposure inputs with no camera, light board, or stage."""

import numpy as np
import pytest

from demo.dataset_exposure import (
    ExposureDeviceError, ExposurePolicy, brightness, exposure_decision, tune_exposure,
)


def gray_ramp(minimum, maximum):
    return np.tile(np.arange(minimum, maximum, dtype=np.uint8), (10, 1))


@pytest.mark.parametrize(("gray", "expected"), [
    (np.zeros((10, 10), dtype=np.uint8), "increase"),
    (np.full((10, 10), 255, dtype=np.uint8), "decrease"),
    (gray_ramp(90, 181), "qualified"),
])
def test_exposure_decision_on_synthetic_dark_clipped_and_normal_frames(gray, expected):
    stats = brightness(gray)
    assert stats == {"mean_gray": float(gray.mean()), "p5_gray": np.percentile(gray, 5),
                     "p95_gray": np.percentile(gray, 95), "saturation_ratio": float((gray == 255).mean())}
    assert exposure_decision(ExposurePolicy.from_config(), stats) == expected


def test_config_acceptance_uses_strict_saturation_and_contrast():
    policy = ExposurePolicy.from_config({"p95_min": 120, "p95_max": 170, "contrast_min": 15})
    statistics = {"p95_gray": 120, "p5_gray": 104, "saturation_ratio": .0099}
    assert exposure_decision(policy, statistics) == "qualified"
    assert exposure_decision(policy, {**statistics, "saturation_ratio": .01}) == "decrease"
    assert exposure_decision(policy, {**statistics, "p5_gray": 105}) == "increase"
    assert exposure_decision(policy, {**statistics, "p95_gray": 171}) == "decrease"


def test_mock_tuning_records_both_frames_and_stops_when_lighting_passes():
    settings = {"light_percent": 0, "exposure_us": 20000, "gain": 0}

    def sample():
        return np.clip(gray_ramp(20, 61).astype(int) + 2 * settings["light_percent"], 0, 255).astype(np.uint8)

    def apply(requested):
        settings.update(requested)
        return settings

    report = tune_exposure(ExposurePolicy.from_config(), settings, sample, apply)
    assert report["status"] == "qualified" and report["reason"] is None
    first, last = report["frames"]
    assert (first["frame"], last["frame"]) == (1, 2)
    assert first["settings"]["light_percent"] == 0
    assert first["adjustments"] == [{"actuator": "light_percent", "requested": 50, "applied": 50}]
    assert (first["decision"], last["decision"]) == ("increase", "qualified")
    assert last["settings"] == report["settings"] == settings
    assert last["statistics"]["mean_gray"] - first["statistics"]["mean_gray"] == 100
    assert last["adjustments"] == []


def test_permanently_dark_frame_uses_light_then_exposure_then_gain_with_five_frame_cap():
    initial = {"light_percent": 50, "exposure_us": 20000, "gain": 0}
    report = tune_exposure(ExposurePolicy.from_config(), initial,
                           lambda: np.zeros((10, 10), np.uint8), lambda requested: requested)
    assert report["status"] == "exposure_failed" and report["reason"] == "frame_limit"
    assert len(report["frames"]) == 5
    attempts = [attempt for frame in report["frames"] for attempt in frame["adjustments"]]
    assert [(row["actuator"], row["requested"]) for row in attempts] == [
        ("light_percent", 100), ("exposure_us", 40000), ("gain", 8), ("gain", 16),
    ]
    assert report["frames"][-1]["adjustments"] == []
    assert report["settings"] == {"light_percent": 100, "exposure_us": 40000, "gain": 16}


def test_clipping_at_minimum_with_no_secondary_controls_fails_without_resampling():
    report = tune_exposure(ExposurePolicy.from_config(), {"light_percent": 0, "exposure_us": None, "gain": None},
                           lambda: np.full((10, 10), 255, np.uint8),
                           lambda requested: pytest.fail(f"unexpected adjustment {requested}"))
    assert report["status"] == "exposure_failed" and report["reason"] == "setting_limit"
    assert len(report["frames"]) == 1 and report["frames"][0]["decision"] == "decrease"


def test_device_error_retains_the_measured_frame_and_attempt():
    def reject(requested):
        raise ExposureDeviceError("test light unavailable")

    report = tune_exposure(ExposurePolicy.from_config(), {"light_percent": 50, "exposure_us": None, "gain": None},
                           lambda: np.zeros((10, 10), np.uint8), reject)
    assert report["status"] == "exposure_failed" and report["reason"] == "setting_failed"
    assert report["detail"] == "test light unavailable"
    assert report["frames"][0]["statistics"]["mean_gray"] == 0
    assert report["frames"][0]["adjustments"] == [{"actuator": "light_percent", "requested": 100, "applied": None}]


@pytest.mark.parametrize("config", [{"max_frames": 6}, {"gain_step": True}, {"saturation_ratio_max": float("nan")}])
def test_invalid_exposure_config_fails_validation(config):
    with pytest.raises(ValueError, match="invalid exposure"):
        ExposurePolicy.from_config(config)
