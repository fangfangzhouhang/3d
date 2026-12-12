"""Synthetic scoring, adaptive search and persistence on the production algorithm."""

import json

import cv2
import numpy as np
import pytest

from demo.autofocus import FocusConfig, ReplayFrameSource, run_focus, save_focus, score_gray
from test_autofocus_frozen import make_stack


METHODS = ("laplacian_variance", "tenengrad")


def adaptive(**overrides):
    return FocusConfig.from_config({"search_mode": "adaptive", **overrides})


def texture():
    yy, xx = np.indices((96, 128))
    lamp = 1 - .15 * (((xx - 64) / 64) ** 2 + ((yy - 48) / 48) ** 2)
    return np.uint8(lamp * (130 + 68 * (2 * ((xx // 7 + yy // 5) % 2) - 1)))


def blur(gray, sigma):
    return cv2.GaussianBlur(gray, (0, 0), sigma) if sigma else gray


class SyntheticStack:
    """Produce pixels at requested virtual Z positions. No controller, files or delays."""

    def __init__(self, make_frame, origin=400):
        self.frame = make_frame
        self.z = origin
        self.moves = []
        self.captures = 0

    def position_um(self):
        return self.z

    def move_to(self, z_um):
        assert 0 <= z_um <= 20000
        self.moves.append(z_um)
        self.z = z_um
        return z_um

    def capture_gray(self, settle_seconds):
        self.captures += 1
        return self.frame(self.z)


def curve(peak, width):
    # The amplitude profile is specified analytically, not via a stubbed focus score.
    pattern = np.sign(texture().astype(float) - 110)
    return lambda z: np.uint8(128 + pattern * round(90 * np.exp(-.5 * ((z - peak) / width) ** 2)))


def execute(stack, config):
    report = run_focus(stack, config)
    assert len(report["moves"]) == len(stack.moves)
    assert len(report["samples"]) == stack.captures
    assert all(0 <= sample["z_um"] <= 20000 for sample in report["samples"])
    assert report["travel_um"] <= config.max_travel_um
    return report


@pytest.mark.parametrize("method", METHODS)
def test_blur_monotonicity(method):
    config = adaptive(score_method=method)
    sigmas = (0, .5, .8, 1.2, 1.6, 2, 2.5, 3, 4)
    values = [score_gray(blur(texture(), sigma), config) for sigma in sigmas]
    print(f"\n{method} sigma={sigmas}, scores={[round(v, 2) for v in values]}")
    assert all(a > b for a, b in zip(values, values[1:]))


def test_noise_sensitivity():
    frames = [blur(texture(), sigma).astype(float) for sigma in (0, .5, .8, 1.2, 1.6, 2, 2.5, 3, 4)]
    outcomes = {}
    for method in METHODS:
        config = adaptive(score_method=method)
        decreasing = 0
        for seed in range(32):
            rng = np.random.default_rng(seed)
            noisy = [np.uint8(np.clip(f + rng.normal(0, 12, f.shape), 0, 255)) for f in frames]
            scores = [score_gray(frame, config) for frame in noisy]
            decreasing += sum(a > b for a, b in zip(scores, scores[1:]))
        outcomes[method] = decreasing
    print(f"\nGaussian noise SD=12, decreasing pairs out of 256: {outcomes}")
    assert outcomes["tenengrad"] > outcomes["laplacian_variance"] >= 200
    assert outcomes["tenengrad"] >= 250


@pytest.mark.parametrize("method", METHODS)
def test_search_accuracy(method):
    gray = texture()
    metrics = {}
    for name in ("defocus", "gaussian"):
        rows = []
        for direction in ("up", "down"):
            config = adaptive(score_method=method, approach_direction=direction)
            for offset in (-42.75, -28.25, -10.5, 0, 1.5, 8.75, 16.25, 32, 44.5):
                peak = 400 + offset
                def make_frame(z):
                    return blur(gray, abs(z - peak) / 3)

                stack = SyntheticStack(make_frame if name == "defocus" else curve(peak, 7))
                report = execute(stack, config)
                assert report["status"] == "focused", (name, direction, offset, report["reason"])
                z = report["z_focus_um"]
                assert z == stack.moves[-1] == report["samples"][-1]["z_um"]
                assert report["samples"][-1]["phase"] == "verify"
                assert abs(z - peak) <= 1
                assert len(stack.moves) <= 64 and stack.captures <= 50
                sign = 1 if direction == "up" else -1
                assert sign * (z - stack.moves[-2]) > 0
                steps = [config.coarse_step_um] + [s["step_um"] for s in report["refinements"]]
                assert steps[-1] == config.min_step_um and all(a > b for a, b in zip(steps, steps[1:]))
                for phase in {s["phase"] for s in report["samples"]}:
                    points = [s["z_um"] for s in report["samples"] if s["phase"] == phase]
                    assert all(sign * (b - a) > 0 for a, b in zip(points, points[1:]))
                rows.append((abs(z - peak), len(stack.moves), stack.captures))
        errors, moves, captures = zip(*rows)
        metrics[name] = dict(n=len(rows), mae_um=round(sum(errors)/len(rows), 4), max_um=max(errors),
                             moves=[min(moves), max(moves)], frames=[min(captures), max(captures)])
    print(f"\n{method} {json.dumps(metrics)}")


def test_peak_width_changes_pitch_and_success_is_saved_atomically(tmp_path):
    sharp = execute(SyntheticStack(curve(406, 4)), adaptive())
    broad = execute(SyntheticStack(curve(406, 38)), adaptive())
    assert sharp["refinements"][0]["step_um"] < broad["refinements"][0]["step_um"]
    assert sharp["z_focus_um"] == broad["z_focus_um"] == 406
    path = tmp_path / "offline" / "T3.json"
    save_focus(path, "T3", sharp, evidence="synthetic")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["Z_focus"] == data["z_focus_um"] == 406 and data["unit"] == "um"
    assert data["target_id"] == "T3" and data["samples"] == sharp["samples"]
    assert data["evidence"] == "synthetic" and data["physical_effect_verified"] is False
    for invalid in (dict(status="failed"), dict(z_focus_um=20001), dict(moves=[]), dict(samples=[]),
                    dict(moves=[{}]), dict(peak_score=float("nan"))):
        with pytest.raises(ValueError):
            save_focus(path, "T3", dict(sharp, **invalid), evidence="synthetic")
    with pytest.raises(ValueError):
        save_focus(path, "T3", sharp, evidence="camera_focus")
    assert data == json.loads(path.read_text(encoding="utf-8"))


def test_phase_and_width_sweep():
    config = FocusConfig.from_config({"search_mode": "adaptive"})
    for width in (2.55, 7, 18, 38):
        errors = []
        for peak in np.arange(352, 449, .75):
            report = execute(SyntheticStack(curve(peak, width)), config)
            if report["status"] != "focused":
                assert report["reason"] == "coarse_relative_prominence"
                assert report["z_focus_um"] is None and width >= 18
                scores = [row["score"] for row in report["samples"]]
                assert max(scores[0], scores[-1]) > (1 - config.min_coarse_prominence) * max(scores)
            else:
                errors.append(abs(report["z_focus_um"] - peak))
        print(f"\nwidth={width}, focused={len(errors)}/130, max error={max(errors)} um")
        assert len(errors) >= 110 and max(errors) <= 1


def test_narrow_peak_between_frozen_steps():
    # A 25 µm sweep can miss the narrow true peak and report the weaker one.
    pattern = np.sign(texture().astype(float) - 110)

    def frame(z):
        amplitude = 50 * np.exp(-.5 * ((z - 412.5) / 2.55)**2) + 25 * np.exp(-.5 * ((z - 350) / 6)**2)
        return np.uint8(128 + pattern * round(amplitude))

    result = execute(SyntheticStack(frame), adaptive())
    assert result["status"] == "focused" and abs(result["z_focus_um"] - 412.5) <= .5


def test_unsuitable_curves_withhold_focus():
    rng = np.random.default_rng(311)
    cases = [
        (lambda z: texture(), "coarse_flat_curve"),
        (lambda z: rng.integers(110, 150, (96, 128), dtype=np.uint8), None),
        (curve(460, 8), "coarse_peak_at_sweep_edge"),
        (curve(330, 8), "coarse_peak_at_sweep_edge"),
        (lambda z: curve(382 if z < 400 else 418, 5)(z), "coarse_multiple_competing_peaks"),
    ]
    for make_frame, reason in cases:
        report = execute(SyntheticStack(make_frame), adaptive())
        assert report["status"] == "low_confidence" and report["z_focus_um"] is None
        assert report["reason"] and (reason is None or report["reason"] == reason)


def test_last_frame_loss_and_refinement_budget():
    frame = curve(406, 8)
    normal = execute(SyntheticStack(frame), adaptive())
    expected = len(normal["samples"])
    stack = SyntheticStack(lambda z: frame(z) if stack.captures < expected else np.zeros_like(texture()))
    failed = execute(stack, adaptive())
    assert failed["reason"] == "final_score_drop" and failed["z_focus_um"] is None
    incomplete = execute(SyntheticStack(frame), adaptive(max_refinements=1))
    assert incomplete["reason"] == "refinement_budget_exhausted" and incomplete["z_focus_um"] is None


@pytest.mark.parametrize("origin", [60, 19940])
@pytest.mark.parametrize("direction", ["up", "down"])
def test_edge_of_legal_window(origin, direction):
    stack = SyntheticStack(curve(origin - 7, 7), origin)
    result = execute(stack, adaptive(approach_direction=direction))
    assert result["z_focus_um"] == origin - 7
    assert min(stack.moves) == origin - 60 and max(stack.moves) == origin + 60


def test_sparse_replay_cannot_pass_as_fine_sweep(tmp_path):
    source = ReplayFrameSource(make_stack(tmp_path / "coarse", "sharp"))
    config = adaptive(coarse_step_um=10, fine_step_um=5, score_method="laplacian_variance")
    result = run_focus(source, config)
    assert result["reason"] == "replay_plane_missing" and result["z_focus_um"] is None


@pytest.mark.parametrize("origin", [0, 59, 19941, 20000, 20001, -1, None, False,
                                   float("inf"), float("nan"), 10**500])
def test_invalid_adaptive_readback(origin):
    stack = SyntheticStack(curve(400, 7), origin)
    report = execute(stack, adaptive())
    assert not stack.moves and not stack.captures
    assert report["status"] == "failed" and report["z_focus_um"] is None


@pytest.mark.parametrize("parameters", [
    dict(search_mode="test"), dict(score_method="unknown"), dict(min_step_um=0),
    dict(min_step_um=4), dict(max_refinements=True), dict(samples_across_peak=1),
    dict(refinement_padding_steps=0), dict(refinement_ratio=1), dict(min_final_score_fraction=1.1),
    dict(coarse_step_um=3, min_step_um=3), dict(max_move_um=10**500),
])
def test_bad_settings(parameters):
    with pytest.raises(ValueError):
        adaptive(**parameters)
