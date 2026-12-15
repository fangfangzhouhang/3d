"""Offline optical and executor counterexamples. No serial port or camera access."""
from copy import deepcopy
import json

import cv2
import numpy as np
import pytest

from demo.autofocus import FocusConfig, FocusSourceError, ReplayFrameSource, run_focus, save_focus, score_gray
from demo.workflow_focus import WorkflowFocusSource
from test_autofocus_scoring import SyntheticStack, blur, curve, texture
from test_workflow_focus import _pixels


def robust(**kw):
    return FocusConfig.from_config(dict(search_mode="robust", **kw))


def image(peak, scale=3., gray=None):
    gray = texture() if gray is None else gray
    return lambda z: blur(gray, min(9., abs(z - peak) / scale))


def execute(stack, **kw):
    config = robust(**kw)
    events = []
    report = run_focus(stack, config, progress=lambda *args: events.append(args[:4]))
    assert report["samples"][0]["phase"] == "origin" and report["samples"][0]["move_index"] == 0
    assert events[0] == ("coarse", 0, 0, report["start_z_um"])
    assert all(0 <= segment <= total for _, segment, total, _ in events)
    assert len(report["samples"]) == stack.captures
    assert len(report["moves"]) == len(stack.moves)
    assert report["travel_um"] == sum(abs(m["z_um"] - m["from_z_um"]) for m in report["moves"])
    assert report["travel_um"] <= config.max_travel_um
    sign = 1 if config.approach_direction == "up" else -1
    for m in report["moves"]:
        assert abs(m["z_um"] - m["from_z_um"]) <= config.max_move_um
        assert abs(m["z_um"] - report["start_z_um"]) <= config.search_half_window_um
        if m["phase"] in {"coarse", "fine", "focus_approach"}:
            assert sign * (m["z_um"] - m["from_z_um"]) > 0
    return report


@pytest.mark.parametrize("key,bound", [("max_move_um", 100), ("max_travel_um", 600),
                                      ("search_half_window_um", 100), ("max_samples_per_phase", 201)])
def test_original_ceiling_is_binding(key, bound):
    assert getattr(robust(), key) == bound
    with pytest.raises(ValueError):
        robust(**{key: bound + 1})


@pytest.mark.parametrize("direction", ["up", "down"])
@pytest.mark.parametrize("scale", [1.5, 3, 18, 30])
def test_measured_optical_peak_including_half_pitch_and_broad_tops(direction, scale):
    errors = []
    for offset in (-15, -8, -3, 0, 1.5, 3, 9, 15):
        stack = SyntheticStack(image(400 + offset, scale))
        report = execute(stack, approach_direction=direction)
        assert report["status"] == "focused", (offset, report["reason"])
        assert report["z_focus_um"] == stack.z
        errors.append(abs(stack.z - 400 - offset))
        assert [r["phase"] for r in report["samples"][-2:]] == ["verify"] * 2
        assert report["moves"][-1]["phase"] == "focus_approach"
        assert abs(stack.moves[0] - 400) <= 17
        assert max(abs(z - 400) for z in stack.moves) <= 42
    print(direction, scale, "abs error", errors)
    assert max(errors) <= 1


def test_production_source_quantizes_native_pulses_and_keeps_broad_center():
    pulses = [300]
    def jog(direction, steps):
        pulses.append(pulses[-1] + (steps if direction == "UP" else -steps))
    c = robust(settle_seconds=0)
    source = WorkflowFocusSource(c, get_z_steps=lambda: pulses[-1], jog_z=jog, capture=None,
                                 cancelled=lambda: False, steps_per_mm=1000, mock_frame=_pixels())
    result = run_focus(source, c)
    assert result["status"] == "focused"
    assert result["z_focus_um"] == pulses[-1] == 315
    assert all(m["z_um"] == p for m, p in zip(result["moves"], pulses[1:], strict=True))


@pytest.mark.parametrize("scene", ["flat", "blank", "dual", "contrast", "noise", "edge"])
def test_unusable_optics_withhold_z_and_recover_origin(scene):
    rng = np.random.default_rng(156)
    frames = {
        "flat": lambda z: texture(),
        "blank": lambda z: np.full((96, 128), 115, np.uint8),
        "dual": lambda z: np.hstack([image(382)(z), image(418)(z)]),
        "contrast": curve(406, 7),
        "noise": lambda z: np.uint8(np.clip(128 + rng.normal(
            0, 3 + 16 * np.exp(-.5 * ((z - 404) / 7)**2), (96, 128)), 0, 255)),
        "edge": image(500, 18),
    }
    stack = SyntheticStack(frames[scene])
    result = execute(stack)
    assert result["status"] == "low_confidence" and result["z_focus_um"] is None
    assert result["recovery_target"] == "origin"
    assert stack.z == result["recovery_z_um"] == 400
    if scene in ("blank", "flat"):
        assert len(result["samples"]) <= 26
        assert not any(r["phase"] == "fine" for r in result["samples"])
    if scene == "dual":
        assert "multiple_competing_peaks" in result["reason"]


def test_sparse_field_numbers_are_a_controller_probe_not_a_camera_replay(monkeypatch):
    # The nine recorded *scores* provide no pixels. Interpolation and the support
    # channel below are deliberately synthetic. They must never grant focus.
    heights = [105, 125, 150, 175, 200, 225, 250, 275, 300]
    values = [13.4, 13.8, 12, 11.9, 11.9, 11.8, 11.8, 11.8, 11.9]
    stack = SyntheticStack(lambda _: texture(), 200)
    def stub(gray, config, boxes):
        value = float(np.interp(stack.z, heights, values))
        return dict(score=value, support=value, signature="0" * 36)
    monkeypatch.setattr("demo.autofocus_robust.measure", stub)
    result = execute(stack)
    print("score interpolation", result["reason"], stack.z, result["travel_um"], stack.captures)
    assert result["status"] == "low_confidence" and result["z_focus_um"] is None
    assert result["recovery_target"] == "candidate"
    assert not result["recovery_verified"]  # Scalar interpolation has no image structure.
    assert stack.z == result["recovery_z_um"] == 125
    assert max(stack.moves) == 212 and min(stack.moves) >= 100


@pytest.mark.parametrize("fault", ["cancel", "readback", "upper", "power", "frame", "auth"])
def test_fault_is_never_followed_by_recovery(fault):
    class Fault(SyntheticStack):
        failed_at = None
        def move_to(self, target):
            actual = super().move_to(target)
            if len(self.moves) == 4:
                self.failed_at = len(self.moves)
                if fault in ("upper", "power", "auth"):
                    raise FocusSourceError(dict(upper="Z_LIMIT", power="MOTOR_POWER_LOST",
                                               auth="JOG_AUTHORIZATION_REVOKED")[fault])
                if fault == "readback":
                    return actual + 1
            return actual
        def capture_gray(self, seconds):
            if self.failed_at and fault == "frame":
                raise TimeoutError("camera stopped")
            return super().capture_gray(seconds)
    stack = Fault(lambda _: texture())
    result = run_focus(stack, robust(), cancelled=lambda: fault == "cancel" and bool(stack.failed_at))
    assert result["status"] == ("cancelled" if fault == "cancel" else "failed")
    assert len(stack.moves) == stack.failed_at == 4
    assert result["z_focus_um"] is result["recovery_z_um"] is None


@pytest.mark.parametrize("when", ["origin", "coarse", "fine", "verify"])
def test_cancel_during_sampling_including_last_verification(when):
    stack = SyntheticStack(image(409))
    stopped = []
    def observe(stage, segment, total, z, samples, chosen):
        if samples and samples[-1]["phase"] == when:
            stopped.append(len(stack.moves))
    result = run_focus(stack, robust(), progress=observe, cancelled=lambda: bool(stopped))
    assert result["status"] == "cancelled"
    assert result["z_focus_um"] is result["recovery_z_um"] is None
    assert len(stack.moves) == stopped[0]
    if when == "origin":
        assert not stack.moves


def test_recovery_interlock_is_not_retried():
    original = execute(SyntheticStack(lambda _: texture()))
    trip_at = len(original["moves"]) - 1
    class Revoked(SyntheticStack):
        def move_to(self, z):
            super().move_to(z)
            if len(self.moves) == trip_at:
                raise FocusSourceError("JOG_AUTHORIZATION_REVOKED")
            return z
    stack = Revoked(lambda _: texture())
    result = run_focus(stack, robust())
    assert len(stack.moves) == trip_at
    assert result["status"] == "failed" and result["reason"] == "JOG_AUTHORIZATION_REVOKED"
    assert result["z_focus_um"] is result["recovery_z_um"] is None


def test_budget_reserves_return_and_does_not_begin_an_unaffordable_pass():
    stack = SyntheticStack(image(409))
    result = execute(stack, max_travel_um=80)
    assert result["reason"] == "total_travel_limit" and result["status"] == "low_confidence"
    assert stack.z == 400 and result["travel_um"] <= 80
    assert not any(r["phase"] == "fine" for r in result["samples"])


@pytest.mark.parametrize("failure", ["noise", "black", "structure"])
def test_return_rechecks_new_pixels_and_rejects_an_inconsistent_frame(failure):
    nominal = image(409)
    baseline = execute(SyntheticStack(nominal))
    switched = {"noise": np.random.default_rng(20).integers(0, 255, texture().shape, dtype=np.uint8),
                "black": np.zeros_like(texture()), "structure": 255 - nominal(409)}
    stack = SyntheticStack(lambda z: switched[failure] if stack.captures == len(baseline["samples"]) else nominal(z))
    result = execute(stack)
    assert result["status"] == "low_confidence" and result["z_focus_um"] is None
    assert result["reason"] in {"final_score_drop", "final_score_unstable"}
    assert result["recovery_z_um"] == stack.z == 400


def test_dense_saved_png_replay_and_tamper_rejection(tmp_path):
    folder = tmp_path / "synthetic"
    folder.mkdir()
    (folder / "group.json").write_text('{"group_type":"focus_stack"}', encoding="utf-8")
    for z in range(300, 501):
        path = folder / f"z{z}.png"
        ok, data = cv2.imencode(".png", image(403, 1.5)(z))
        assert ok
        path.write_bytes(data.tobytes())
        path.with_suffix(".json").write_text(json.dumps(dict(
            file=path.name, role="focus_frame", stage_z=z / 1000, source="synthetic")), encoding="utf-8")
    result = run_focus(ReplayFrameSource(folder), robust(), target_id="record")
    assert result["z_focus_um"] == 403
    path = tmp_path / "focus.json"
    save_focus(path, "record", result, evidence="offline_replay")
    saved = path.read_bytes()
    for damage in (lambda r: r["samples"].pop(), lambda r: r["samples"].pop(1),
                   lambda r: r["samples"][-1].update(score=1e12),
                   lambda r: r["samples"][-1].update(signature="0" * 36),
                   lambda r: r["moves"].pop(0), lambda r: r.update(travel_um=30),
                   lambda r: r.update(confidence=0), lambda r: r["settings"].update(search_mode="frozen")):
        altered = deepcopy(result)
        damage(altered)
        with pytest.raises(ValueError):
            save_focus(path, "record", altered, evidence="offline_replay")
        assert path.read_bytes() == saved


def test_native_grid_pixel_budget_and_explicit_roi():
    from demo.autofocus_robust import _tiles
    frame = np.random.default_rng(95).integers(0, 255, (2064, 3088), dtype=np.uint8)
    tiles = list(_tiles(frame))
    assert len(tiles) == 25 and sum(t.size for t in tiles) == 313600
    assert all(np.shares_memory(t, frame) for t in tiles)
    assert score_gray(frame, robust(roi_px=[20, 30, 150, 120])) == score_gray(frame[30:150, 20:170], robust())


def test_native_roi_away_from_every_regular_grid_patch():
    from demo.autofocus_robust import _tiles
    target = _pixels()[:128, :128, 0]
    frame = np.full((2064, 3088), 128, dtype=np.uint8)
    def capture(z):
        frame[300:428, 400:528] = blur(target, abs(z-403) / 3)
        return frame
    assert all(np.ptp(tile) == 0 for tile in _tiles(capture(403)))
    result = execute(SyntheticStack(capture))
    assert result["z_focus_um"] == 403
    assert any(288 < y < 428 and 288 < x < 528 for x, y in result["anchor_tiles"])
    assert all(len(row["signature"]) == len(result["samples"][0]["signature"])
               for row in result["samples"])


@pytest.mark.parametrize("peak", [125, 128])
def test_invisible_at_origin_distant_off_grid_detail_can_still_be_found(peak):
    target = _pixels()[:128, :128, 0]
    frame = np.full((2064, 3088), 128, dtype=np.uint8)
    def capture(z):
        frame[300:428, 400:528] = 128 if abs(z-peak) > 16 else blur(target, abs(z-peak) / 3)
        return frame
    stack = SyntheticStack(capture, 200)
    result = execute(stack)
    assert result["anchor_tiles"] == []
    assert all(r["score"] == 0 for r in result["samples"][:10])
    assert result["status"] == "focused", result["reason"]
    assert abs(stack.z - peak) <= 1


@pytest.mark.parametrize("span", [2, 3, 5, 7, 10])
def test_independent_quantized_noise_with_smooth_z_response_is_not_a_target(span):
    # Changing blur creates a plausible *energy* peak in fresh white noise.
    # A new draw per capture has no reproducible spatial structure.
    from collections import Counter
    refusals = Counter()
    for seed in range(20):
        rng = np.random.default_rng(seed)
        def pixels(z):
            noise = rng.integers(127, 128 + span, size=(96, 128), dtype=np.uint8)
            return cv2.GaussianBlur(noise, (0, 0), max(.1, abs(z-403)/5))
        result = execute(SyntheticStack(pixels))
        assert result["status"] == "low_confidence" and result["z_focus_um"] is None, seed
        refusals[result["reason"]] += 1
    print("noise span", span, dict(refusals))
    assert refusals["final_score_unstable"] > 0


@pytest.mark.parametrize("pattern", ["weak", "periodic"])
def test_persistent_detail_survives_a_flat_thumbnail_but_empty_proof_cannot_be_saved(tmp_path, pattern):
    if pattern == "weak":
        pixels = np.random.default_rng(1234).integers(127, 130, size=(96, 128), dtype=np.uint8)
    else:
        yy, xx = np.indices((96, 96))
        pixels = np.uint8(118 + ((xx//2 + yy//2) % 2) * 20)
        # Even full-precision area averaging erases all cycles of this texture.
        assert np.ptp(cv2.resize(pixels.astype(np.float32), (12, 12), interpolation=cv2.INTER_AREA)) == 0
    assert np.ptp(cv2.resize(pixels, (12, 12), interpolation=cv2.INTER_AREA)) == 0
    frame = lambda z: cv2.GaussianBlur(pixels, (0, 0), max(.1, abs(z-403)/5))
    result = execute(SyntheticStack(frame))
    assert result["z_focus_um"] == 403
    assert 0 < int(result["samples"][-1]["signature"], 16).bit_count() < 144
    path = tmp_path / "focus.json"
    save_focus(path, "T", result, evidence="synthetic")
    saved = path.read_bytes()
    for bit in ("0", "f"):
        damaged = deepcopy(result)
        for row in damaged["samples"]:
            row["signature"] = bit * 36
        with pytest.raises(ValueError):
            save_focus(path, "T", damaged, evidence="synthetic")
        assert path.read_bytes() == saved


def compare():
    """Optional, reproducible JSON comparison. No simulated delay is counted as timing."""
    from time import perf_counter_ns
    from demo.autofocus_robust import anchor_tiles, measure

    cv2.setNumThreads(1)
    gray = np.random.default_rng(92).integers(0, 255, (2064, 3088), dtype=np.uint8)
    boxes, config = anchor_tiles(gray), robust()
    for name, operation in (("anchor_tiles", lambda: anchor_tiles(gray)),
                            ("measure", lambda: measure(gray, config, boxes))):
        for _ in range(8):
            operation()
        durations = []
        for _ in range(80):
            start = perf_counter_ns()
            operation()
            durations.append((perf_counter_ns() - start) / 1e6)
        print(json.dumps(dict(operation=name, boxes=len(boxes), shape=gray.shape, n=80,
                              ms_p50_p95_max=np.percentile(durations, [50, 95, 100]).tolist())))

    for mode in ("frozen", "adaptive", "robust"):
        data = []
        for direction in ("up", "down"):
            c = FocusConfig.from_config(dict(search_mode=mode, approach_direction=direction))
            for scale in (1.5, 3, 18, 30):
                for offset in (-15, -8, -3, 0, 1.5, 3, 9, 15):
                    source = SyntheticStack(image(400 + offset, scale))
                    report = run_focus(source, c)
                    error = abs(source.z - 400 - offset) if report["status"] == "focused" else None
                    data.append([error, source.captures, len(source.moves), report["travel_um"],
                                 max(abs(z - 400) for z in source.moves)])
        values = np.array(data, dtype=float)
        print(json.dumps(dict(mode=mode, n=len(data), focused=int(np.isfinite(values[:, 0]).sum()),
                              within_1_um=int((values[:, 0] <= 1).sum()),
                              columns=["error_um", "captures", "moves", "travel_um", "max_excursion_um"],
                              mean=np.nanmean(values, axis=0).tolist(), median=np.nanmedian(values, axis=0).tolist(),
                              maximum=np.nanmax(values, axis=0).tolist(), minimum=np.nanmin(values, axis=0).tolist())))


if __name__ == "__main__":
    compare()
