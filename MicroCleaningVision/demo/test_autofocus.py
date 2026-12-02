"""Offline autofocus evidence with scored PNGs and independent Z safety checks."""

import json

import cv2
import numpy as np
import pytest

from demo.autofocus import FocusConfig, ReplayFrameSource, main, run_focus, score_gray


START_Z_UM = 400
TRUE_FOCUS_UM = 415


def make_stack(directory, shape, *, pulse_rounding=False):
    directory.mkdir()
    (directory / "group.json").write_text(json.dumps({
        "group_id": "synthetic-autofocus-" + shape, "group_type": "focus_stack",
    }), encoding="utf-8")
    yy, xx = np.indices((32, 32))
    texture = 2 * ((xx + yy) % 2) - 1
    for z_um in range(300, 501, 5):
        width = {"sharp": 13, "broad": 44, "flat": None}[shape]
        amplitude = 24 if width is None else round(8 + 76 * np.exp(-((z_um - TRUE_FOCUS_UM) / width) ** 2 / 2))
        gray = (128 + amplitude * texture).astype(np.uint8)
        file = directory / f"synthetic-{z_um}.png"
        ok, png = cv2.imencode(".png", gray)
        assert ok
        file.write_bytes(png.tobytes())
        recorded_z_um = START_Z_UM + (z_um - START_Z_UM) * 2400 / 2410 if pulse_rounding else z_um
        file.with_suffix(".json").write_text(json.dumps({
            "file": file.name, "role": "focus_frame", "stage_z": recorded_z_um / 1000,
            "focus_score": 0,  # Deliberate decoy. The executor scores image pixels.
            "source": "mock",
        }), encoding="utf-8")
    return directory


@pytest.mark.parametrize("shape, expected", [("sharp", "focused"), ("broad", "focused"), ("flat", "low_confidence")])
def test_offline_replay_reads_pngs_and_writes_complete_curve(tmp_path, shape, expected):
    stack = make_stack(tmp_path / f"{shape}-stack", shape)
    record = tmp_path / f"{shape}-report.json"

    assert main([str(stack), "--output", str(record)]) == 0
    report = json.loads(record.read_text(encoding="utf-8"))
    assert report["evidence"] == "offline_replay"
    assert report["start_z_um"] == START_Z_UM
    assert report["search_window_um"] == [300, 500]
    assert report["status"] == expected
    assert report["peak_score"] > 0
    assert report["samples"] and all(set(row) == {"phase", "z_um", "score"} for row in report["samples"])
    for phase in ("coarse", "fine"):
        values = [row["z_um"] for row in report["samples"] if row["phase"] == phase]
        assert values == sorted(set(values))
    assert all(300 <= move["z_um"] <= 500 for move in report["moves"])
    assert all(abs(move["z_um"] - move["from_z_um"]) <= 100 for move in report["moves"])
    assert report["travel_um"] == pytest.approx(sum(abs(move["z_um"] - move["from_z_um"]) for move in report["moves"]))
    assert report["travel_um"] <= report["settings"]["max_travel_um"]
    if expected == "focused":
        assert abs(report["z_focus_um"] - TRUE_FOCUS_UM) <= report["settings"]["fine_step_um"]
        final = report["moves"][-1]
        assert final["phase"] == "focus_approach" and final["from_z_um"] < final["z_um"] == report["z_focus_um"]
    else:
        assert report["z_focus_um"] is None
        assert report["reason"] == "coarse_flat_curve"
        assert not any(row["phase"] == "fine" for row in report["samples"])


def test_configuration_controls_roi_direction_window_and_sampling(tmp_path):
    path = make_stack(tmp_path / "stack", "broad")

    class SpyReplay(ReplayFrameSource):
        def __init__(self, directory):
            self.settles = []
            super().__init__(directory)

        def capture_gray(self, settle_seconds):
            self.settles.append(settle_seconds)
            return super().capture_gray(settle_seconds)

    source = SpyReplay(path)
    settings = FocusConfig.from_config({"approach_direction": "down", "search_half_window_um": 80,
                                        "coarse_step_um": 20, "fine_step_um": 10,
                                        "fine_half_window_um": 20, "settle_seconds": .375})
    report = run_focus(source, settings)
    assert report["status"] == "focused"
    assert abs(report["z_focus_um"] - TRUE_FOCUS_UM) <= settings.fine_step_um
    assert report["search_window_um"] == [320, 480]
    for phase, step in (("coarse", 20), ("fine", 10)):
        samples = [row["z_um"] for row in report["samples"] if row["phase"] == phase]
        assert samples == sorted(set(samples), reverse=True)
        assert [a - b for a, b in zip(samples[1:], samples[2:])] == [step] * (len(samples) - 2)
    final = report["moves"][-1]
    assert final["from_z_um"] > final["z_um"] == report["z_focus_um"]
    assert source.settles == [.375] * len(report["samples"])

    gray = np.full((32, 32), 128, np.uint8)
    gray[:, 16::2] = 20
    roi = FocusConfig.from_config({"roi_px": [0, 0, 16, 32]})
    assert score_gray(gray, roi) == 0 < score_gray(gray, FocusConfig.from_config())


@pytest.mark.parametrize("overrides", [
    {"unknown": True}, {"approach_direction": "sideways"}, {"roi_px": [0, 0, 0, 10]},
    {"coarse_step_um": 101}, {"max_xy_step_pulses": 500}, {"max_views": True},
    {"readback_tolerance_um": 1}, {"settle_seconds": -1}, {"max_samples_per_phase": 2},
])
def test_invalid_configuration_is_rejected(overrides):
    with pytest.raises(ValueError):
        FocusConfig.from_config(overrides)


class SimpleSource:
    def __init__(self):
        self.z = START_Z_UM
        self.moves = []
        self.captures = 0

    def position_um(self):
        return self.z

    def move_to(self, z_um):
        self.z = z_um
        self.moves.append(z_um)
        return z_um

    def capture_gray(self, settle_seconds):
        self.captures += 1
        return np.zeros((4, 4), dtype=np.uint8)


def test_out_of_window_quantization_stops_before_motion():
    class UnsafeQuantizer(SimpleSource):
        def quantize_um(self, z_um):
            return z_um - 1

    source = UnsafeQuantizer()
    report = run_focus(source, FocusConfig.from_config())
    assert (report["status"], report["reason"], report["z_focus_um"]) == ("failed", "search_window_exceeded", None)
    assert source.moves == [] and source.captures == 0


def test_post_quantization_step_limit_refuses_the_command():
    class UnevenQuantizer(SimpleSource):
        def quantize_um(self, z_um):
            return 455 if z_um == 450 else z_um

    source = UnevenQuantizer()
    report = run_focus(source, FocusConfig.from_config({"max_move_um": 25}))
    assert (report["status"], report["reason"], report["z_focus_um"]) == ("failed", "single_step_limit", None)
    assert 455 not in source.moves
    assert [row["z_um"] for row in report["samples"]] == [305, 325, 350, 375, 400, 425]


def test_total_travel_limit_keeps_partial_curve_without_another_move():
    source = SimpleSource()
    report = run_focus(source, FocusConfig.from_config({"max_travel_um": 120}))
    assert (report["status"], report["reason"], report["z_focus_um"]) == ("failed", "total_travel_limit", None)
    assert source.moves == [300, 305]
    assert len(report["samples"]) == 1
    assert report["travel_um"] == 105


def test_stop_during_sampling_retains_prior_samples_and_never_claims_focus():
    source = SimpleSource()
    report = run_focus(source, FocusConfig.from_config(), cancelled=lambda: source.captures == 2)
    assert (report["status"], report["reason"], report["z_focus_um"]) == ("cancelled", "stop_requested", None)
    assert len(report["samples"]) == 1
    assert source.moves == [300, 305, 325]


def test_replay_missing_plane_is_reported_rather_than_inferred(tmp_path):
    path = make_stack(tmp_path / "stack", "sharp")
    (path / "synthetic-325.png").unlink()
    report = run_focus(ReplayFrameSource(path), FocusConfig.from_config())
    assert (report["status"], report["reason"], report["z_focus_um"]) == ("failed", "replay_plane_missing", None)
    assert report["samples"] == report["moves"] == []


def test_replay_quantization_uses_actual_planes_under_nonintegral_pulse_calibration(tmp_path):
    path = make_stack(tmp_path / "calibrated-stack", "sharp", pulse_rounding=True)
    source = ReplayFrameSource(path)
    config = FocusConfig.from_config()
    report = run_focus(source, config)
    assert report["status"] == "focused", report
    assert abs(report["z_focus_um"] - TRUE_FOCUS_UM) <= config.fine_step_um
    assert report["z_focus_um"] != TRUE_FOCUS_UM  # The recorded plane is at about 414.94 µm.
    assert report["z_focus_um"] in source.positions
    assert all(sample["z_um"] in source.positions for sample in report["samples"])
    assert all(source.positions[0] <= move["z_um"] <= source.positions[-1] for move in report["moves"])


def test_replay_rejects_search_range_outside_recorded_stack(tmp_path):
    source = ReplayFrameSource(make_stack(tmp_path / "stack", "sharp"))
    config = FocusConfig.from_config({"search_half_window_um": 125})
    report = run_focus(source, config)
    assert (report["status"], report["reason"], report["z_focus_um"]) == ("failed", "replay_outside_recording", None)
    assert report["samples"] == report["moves"] == []


def test_mismatched_readback_is_not_used_as_a_focus_sample():
    class ReadbackFault(SimpleSource):
        def move_to(self, z_um):
            return super().move_to(z_um + 1)

    source = ReadbackFault()
    report = run_focus(source, FocusConfig.from_config())
    assert (report["status"], report["reason"], report["z_focus_um"]) == ("failed", "unexpected_z_readback", None)
    assert report["moves"][-1]["requested_z_um"] == 300
    assert report["moves"][-1]["z_um"] == 301
    assert report["samples"] == []
