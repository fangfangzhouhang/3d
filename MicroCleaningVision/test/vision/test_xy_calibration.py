"""Synthetic metrology only. Nothing in this file connects a device."""
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from microcleaning.vision.xy_calibration import (
    calibrate, compare_on_bench, load_candidate, read_ticks, save_candidate,
)


def ruler(shift, axis, seed, *, pitch_px=100, tilt=9, noise=8, gradient=0.35,
          unique=True, width=1024, height=288, missing=False):
    # Draw blurred bars analytically rather than calling any estimator code.
    y, x = np.ogrid[:height, :width]
    angle = np.radians(tilt)
    a = x - (width-1)/2 - shift
    b = y - (height-1)/2
    u = a * np.cos(angle) - b * np.sin(angle)
    v = a * np.sin(angle) + b * np.cos(angle)
    index = np.rint(u / pitch_px)
    ink = np.clip(3.5 - np.abs(u - index*pitch_px), 0, 1)
    ink *= np.abs(v) < height * np.where((index == 0) & unique, 0.34, 0.16)
    if missing:
        ink[index == 1] = 0
    field = 1 - gradient * (0.65 * (2*x/width-1)**2 + 0.35 * (2*y/height-1)**2)
    image = field * (150 - 105 * ink) + np.random.default_rng(seed).normal(0, noise, u.shape)
    image = np.clip(image, 0, 255).astype(np.uint8)
    return image if axis == "x" else image.T.copy()


def series(axis, truth, pitch_um, *, seed=5, **kwargs):
    um_per_pixel, steps_per_mm, direction = truth
    frames = []
    for repeat in range(2):
        sweep = []
        for slot, step in enumerate((-11, -4, 0, 8, 15)):
            offset = direction * 1000 * step / steps_per_mm / um_per_pixel + 0.4*repeat
            gray = ruler(offset, axis, seed + 100*repeat + slot,
                         pitch_px=pitch_um/um_per_pixel, **kwargs)
            sweep.append((step, gray))
        frames.append(sweep)
    return frames


X = (0.291, 347.5, 1)
Y = (0.293, 366.8, -1)


def dataset():
    return dict(ruler_id="sim-A", pitch_um=30, x=series("x", X, 30),
                y=series("y", Y, 30, seed=605, tilt=-11, noise=12))


class AutoCalibrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = dataset()
        cls.candidate = calibrate(**cls.data)

    def check_metrics(self, axis, truth):
        optical = abs(axis.um_per_pixel/truth[0] - 1)
        stage = abs(axis.steps_per_mm/truth[1] - 1)
        tick_rms = max(r.tick_rms_px for s in axis.sweeps for r in s.readings)
        motion_rms = max(s.motion_rms_px for s in axis.sweeps)
        print(f"synthetic {truth}: optical={optical:.5%} stage={stage:.5%} "
              f"tick_RMS_max={tick_rms:.4f}px motion_RMS_max={motion_rms:.4f}px "
              f"pitch_CV={axis.pitch_cv:.5%} stage_CV={axis.steps_cv:.5%}")
        self.assertLess(optical, 0.002)
        self.assertLess(stage, 0.005)
        self.assertLess(tick_rms, 0.5)
        self.assertLess(motion_rms, 0.4)
        self.assertLess(axis.steps_cv, 0.01)
        self.assertLess(axis.pitch_cv, 0.005)
        self.assertEqual(axis.direction, truth[2])
        self.assertAlmostEqual(axis.steps_for_pixels(axis.pixels_for_steps(-7)), -7)
        self.assertAlmostEqual(axis.steps_for_pixels(123), truth[2]*123*truth[0]*truth[1]/1000, delta=0.05)

    def test_noisy_tilted_and_shaded(self):
        self.check_metrics(self.candidate.x, X)
        self.check_metrics(self.candidate.y, Y)

    def test_blank_periodic_and_broken_rulers(self):
        with self.assertRaisesRegex(ValueError, "too few"):
            read_ticks(np.full((120, 800), 100, np.uint8), "x")
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            read_ticks(ruler(10, "x", 1, unique=False), "x")
        with self.assertRaisesRegex(ValueError, "irregular"):
            read_ticks(ruler(10, "x", 2, missing=True), "x")

    def test_bad_measurements(self):
        x1, x2 = self.data["x"]
        for series_x, error in [
            ([x1], "repeat each"),
            ([x1, x1], "repeated frame"),
            ([x1, [(-s, img) for s, img in x2]], "direction"),
            ([x1, [(s*2, img) for s, img in x2]], "repeatability"),
            ([x1, [(s if s else 4, img) for s, img in x2]], "residual"),
            ([x1, [(0, img) for s, img in x2]], "distinct"),
        ]:
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                calibrate(**{**self.data, "x": series_x})
        for invalid in (True, 0, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                calibrate(**{**self.data, "pitch_um": invalid})

    def test_candidate_integrity_and_synthetic_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "demo.xy-candidate.json"
            save_candidate(path, self.candidate)
            self.assertEqual(load_candidate(path), self.candidate)
            record = json.loads(path.read_bytes())
            self.assertFalse(record["feeds_action_request"])
            self.assertNotIn("mm_per_px_x", record)
            with self.assertRaises(ValueError):
                save_candidate(path.with_name("kiosk.local.json"), self.candidate)
            with self.assertRaises(ValueError):
                compare_on_bench(self.candidate, reference_id="sim", x=(32, 100), y=(32, 100))
            record["measurement"]["source"] = "bench"
            path.write_text(json.dumps(record))
            with self.assertRaises(ValueError):
                load_candidate(path)

    def test_comparison_api_on_fixture_only(self):
        # Emulate the interface with synthetic values. No physical evidence.
        record = compare_on_bench(replace(self.candidate, source="bench"), reference_id="fake",
                                  x=(30, 100), y=(40, 100))
        self.assertFalse(record["feeds_action_request"])
        self.assertAlmostEqual(record["x"]["relative_error"], X[1]/300 - 1, delta=0.005)
        self.assertAlmostEqual(record["y"]["relative_error"], Y[1]/400 - 1, delta=0.005)


if __name__ == "__main__":
    unittest.main()
