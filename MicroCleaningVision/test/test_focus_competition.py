"""Offline competing peaks and persistence regressions. No device access."""
import json

import numpy as np
import pytest

from demo.autofocus import run_focus, save_focus
from test_autofocus_scoring import SyntheticStack, adaptive, curve, execute


@pytest.mark.parametrize("method", ["tenengrad", "laplacian_variance"])
@pytest.mark.parametrize("direction", ["up", "down"])
def test_coarse_sampling_phase_cannot_select_wide_secondary_peak(method, direction):
    # Keep the same texture throughout. Shift only the sharp plane through one
    # entire 6 um pitch, including its worst case halfway between samples.
    pattern = np.random.default_rng(555).choice([-1, 1], size=(80, 80))
    config = adaptive(score_method=method, approach_direction=direction)
    focused = refused = 0
    for peak in np.arange(412., 418.25, .25):
        def frame(z):
            narrow = 80 * np.exp(-.5 * ((z - peak) / 2.55)**2)
            wide = 50 * np.exp(-.5 * ((z - 370.) / 5)**2)
            return np.uint8(128 + pattern * round(narrow + wide))

        report = execute(SyntheticStack(frame), config)
        if report["status"] == "low_confidence":
            assert report["z_focus_um"] is None
            assert report["reason"] == "coarse_multiple_competing_peaks"
            refused += 1
        else:
            assert report["status"] == "focused"
            assert abs(report["z_focus_um"] - peak) <= 1, (peak, report["z_focus_um"])
            focused += 1
    print(f"dual peaks {method} {direction}: {focused} correct, {refused} refused")
    assert focused and refused


@pytest.mark.parametrize("damage", ["drop", "wrong_z", "weak", "duplicate", "rebind", "missing_fine"])
def test_save_rejects_inconsistent_final_evidence(tmp_path, damage):
    report = execute(SyntheticStack(curve(406, 7)), adaptive())
    path = tmp_path / "A.json"
    save_focus(path, "A", report, evidence="synthetic")
    original = path.read_bytes()
    loaded = json.loads(original)
    samples = loaded["samples"]
    if damage == "drop":
        samples.pop()
    elif damage == "wrong_z":
        samples[-1]["z_um"] += 1
    elif damage == "weak":
        samples[-1]["score"] = .5 * loaded["peak_score"]
    elif damage == "duplicate":
        samples.append(samples[-1])
    elif damage == "missing_fine":
        loaded["samples"] = [s for s in samples if s["phase"] != "refine_2"]
    with pytest.raises(ValueError):
        save_focus(path, "B" if damage == "rebind" else "A", loaded, evidence="synthetic")
    assert path.read_bytes() == original


def test_bound_target_must_match_first_save(tmp_path):
    result = run_focus(SyntheticStack(curve(406, 7)), adaptive(), target_id="A")
    path = tmp_path / "bound.json"
    with pytest.raises(ValueError):
        save_focus(path, "B", result, evidence="synthetic")
    assert not path.exists()
    save_focus(path, "A", result, evidence="synthetic")
    assert json.loads(path.read_bytes())["target_id"] == "A"


@pytest.mark.parametrize("width,secondary", [(2.55, 60), (2.1, 50)])
def test_two_adjacent_shoulder_samples_can_hide_main_plane(width, secondary):
    grain = np.random.default_rng(261212).choice([-1, 1], (74, 110))

    def frame(z):
        amp = 80*np.exp(-.5*((z-415)/width)**2) + secondary*np.exp(-.5*((z-370)/5)**2)
        return np.uint8(128 + grain * round(amp))

    for origin in range(397, 403):
        result = execute(SyntheticStack(frame, origin), adaptive())
        assert (result["status"] == "low_confidence" or
                (result["status"] == "focused" and abs(result["z_focus_um"] - 415) <= 1))
