"""Synthetic-only registration, independent PNG seam metrics and explicit fallback."""

from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image
import pytest

from demo.stitch_alignment import AlignmentConfig, rebuild
from demo.xy_scan import execute_scan, plan_scan
from stitch_synthetic import generate


def _read(path):
    with Image.open(path) as image:
        assert image.mode == "LA"
        return np.asarray(image)


def _seams(truth, before, after, origin, world):
    # Same physical pixels for both PNGs. Remove exterior, include interiors
    # covered by at least two nominal frames minus the jitter margin.
    h, w = before.shape[:2]
    count = np.zeros((h, w), np.uint8)
    tw, th = truth["size"]
    for tile in truth["tiles"]:
        x, y = tile["nominal"]
        count[y+8:y+th-8, x+8:x+tw-8] += 1
    y, x = np.where(count >= 2)
    ref = world[y + truth["margin"], x + truth["margin"]]
    assert len(ref) > 10000
    selected = after[y-origin[1], x-origin[0]]
    assert np.all(selected[:, 1] == 255)
    return [float(np.mean(abs(p.astype(float) - ref))) for p in (before[y, x, 0], selected[:, 0])]


@pytest.mark.parametrize("kind", ["texture", "subpixel"])
def test_known_shifts_vignetting_and_seams(tmp_path, kind):
    source, truth, world = generate(tmp_path, kind)
    output = tmp_path / "reconstruction"
    before = _read(source.panorama_path)
    result = rebuild(source.manifest_path, output)
    assert result == json.loads((output / "alignment.json").read_text("utf8"))
    assert result["source_manifest_sha256"] == sha256(source.manifest_path.read_bytes()).hexdigest()
    assert not result["for_positioning"] and result["mode"] == "aligned"
    assert result["success_rate"] == 1 and result["accepted_edges"] == 12
    assert result["alignment_succeeded"] and result["photometry"]["applied"]
    assert result["photometry"]["overlap_mae_candidate"] < .6 * result["photometry"]["overlap_mae_raw"]
    assert np.array_equal(before, _read(source.panorama_path))
    errors, positions = [], []
    for edge, reference in zip(result["edges"], truth["edges"], strict=True):
        assert (edge["a"], edge["b"]) == (reference["a"], reference["b"])
        assert edge["accepted"] and edge["score"] >= .65 and edge["margin"] >= .08
        errors.append(math.dist(edge["correction_px"], reference["correction"]))
    for tile, target in zip(result["tiles"], truth["tiles"], strict=True):
        location = np.array([tile["left_px"], tile["top_px"]]) + result["origin_px"]
        positions.append(math.dist(location, target["true"]))
    after = _read(output / "review.png")
    assert np.array_equal(_read(output / "preview.png"), after)
    assert np.count_nonzero(after[:, :, 1] == 0) == result["uncovered_pixel_count"]
    old, new = _seams(truth, before, after, result["origin_px"], world)
    print(json.dumps(dict(case=kind, accepted=len(errors), max_pair_px=max(errors),
                          max_position_px=max(positions), seam_before=old, seam_after=new,
                          **result["photometry"])))
    assert max(errors) <= (.75 if kind == "subpixel" else 0)
    assert max(positions) <= (1.25 if kind == "subpixel" else 0)
    assert new < .5 * old and new < 8


@pytest.mark.parametrize("case", ["blank", "periodic", "outlier", "missing"])
def test_unsafe_matches_explicitly_reproduce_nominal_png(tmp_path, case):
    source, truth, _ = generate(tmp_path, case)
    output = tmp_path / "out"
    result = rebuild(source.manifest_path, output)
    assert result["mode"] == "step_fallback" and result["success_rate"] < 1
    assert not result["alignment_succeeded"]
    assert result["fallback_reason"] == ("incomplete_scan" if case == "missing" else "rejected_edges")
    for edge, expected in zip(result["edges"], truth["edges"], strict=True):
        assert edge["accepted"] == (expected["expected"] == "measure")
        assert bool(edge["reason"]) != edge["accepted"]
    assert (output / "review.png").read_bytes() == source.panorama_path.read_bytes()
    assert (output / "preview.png").read_bytes() == source.preview_path.read_bytes()
    print(case, result["accepted_edges"], "/", result["total_edges"], result["fallback_reason"])


def test_cli_reports_insufficient_overlap_and_nonzero_exit(tmp_path):
    plan = plan_scan(.1, 1.3, overlap=0, frame_width_px=386, frame_height_px=258,
                     pixel_pitch_mm=8 * .0002854)
    source = execute_scan(plan, tmp_path / "scan", move_to=lambda _: True,
                          capture=lambda _: np.zeros((258, 386), np.uint8))
    output = tmp_path / "out"
    proc = subprocess.run([sys.executable, "-m", "demo.stitch_alignment", source.manifest_path, output],
                          cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)
    assert proc.returncode == 2 and json.loads(proc.stdout)["mode"] == "step_fallback"
    result = json.loads((output / "alignment.json").read_text("utf8"))
    assert result["uncovered_pixel_count"] == 386
    assert all(e["reason"] == "insufficient_overlap" for e in result["edges"])


def test_reject_corrupt_artifacts_and_existing_destination(tmp_path):
    source, _, _ = generate(tmp_path, "blank", n=2)
    with pytest.raises(FileExistsError):
        rebuild(source.manifest_path, source.manifest_path.parent)
    original = json.loads(source.manifest_path.read_text("utf8"))
    output = tmp_path / "out"
    for field, value in [("gray8_file", "../external.gray"), ("left_px", 5)]:
        bad = json.loads(json.dumps(original))
        bad["tiles"][0][field] = value
        alternate = source.manifest_path.parent / "invalid.json"
        alternate.write_text(json.dumps(bad), encoding="utf8")
        with pytest.raises(ValueError):
            rebuild(alternate, output)
        assert not output.exists()
    first = source.manifest_path.parent / original["tiles"][0]["gray8_file"]
    first.write_bytes(b"truncated")
    with pytest.raises(ValueError):
        rebuild(source.manifest_path, output)
    assert not output.exists()


@pytest.mark.parametrize("settings", [dict(radius_px=True), dict(min_score=float("nan")),
                                      dict(min_texture=-1), dict(min_margin=2)])
def test_reject_invalid_thresholds(settings):
    with pytest.raises(ValueError):
        AlignmentConfig(**settings)


@pytest.mark.parametrize("kind", ["known_gradient", "period_outside_window", "zoom", "row_slip"])
def test_preserve_natural_gradient_and_reject_unreliable_translations(tmp_path, kind):
    import cv2

    w, h = 480, 320
    plan = plan_scan(.65, .2, overlap=.25, field_width_mm=.75, field_height_mm=.5,
                     frame_width_px=w, frame_height_px=h, pixel_pitch_mm=1/640)
    grid = np.random.default_rng(42).integers(40, 218, (h, 2*w), dtype=np.uint8)
    world = cv2.GaussianBlur(grid, (0, 0), 1)
    left = plan.tiles[1].left_px
    if kind == "period_outside_window":
        world = np.tile(grid[:, :48], (1, 20))
        left += 48
    if kind == "known_gradient":
        world = np.clip(world + np.linspace(-45, 45, 2*w), 0, 255).astype(np.uint8)
    first, second = world[:, :w], world[:, left:left+w].copy()
    if kind == "zoom":
        second = cv2.warpAffine(second, cv2.getRotationMatrix2D((w/2, h/2), 0, 1.015), (w, h))
    if kind == "row_slip":
        second[:h//3] = np.roll(second[:h//3], 12, axis=1)
    source = execute_scan(plan, tmp_path / "input", move_to=lambda _: True,
                          capture=lambda t: (first, second)[t.index])
    output = tmp_path / "out"
    result = rebuild(source.manifest_path, output)
    assert result["mode"] == ("aligned" if kind == "known_gradient" else "step_fallback")
    assert (output / "review.png").read_bytes() == source.panorama_path.read_bytes()


@pytest.mark.parametrize("invalid", ["scale", "evidence", "stop", "index", "count"])
def test_reject_ambiguous_scan_metadata(tmp_path, invalid):
    source, _, _ = generate(tmp_path, "blank", n=2)
    data = source.manifest
    if invalid == "scale":
        data["calibration"].pop("steps_per_mm")
    elif invalid == "evidence":
        data["evidence"] = "verified"
    elif invalid == "stop":
        data["stopped"] = None
    elif invalid == "index":
        data["tiles"][0]["index"] = False
    elif invalid == "count":
        data["missing_count"] = False
    source.manifest_path.write_text(json.dumps(data), encoding="utf8")
    with pytest.raises(ValueError):
        rebuild(source.manifest_path, tmp_path / "out")


def test_high_noise_translation_still_recovers_texture(tmp_path):
    source, truth, _ = generate(tmp_path, "texture", seed=13, noise=8, jitter=10)
    result = rebuild(source.manifest_path, tmp_path / "out")
    assert result["alignment_succeeded"]
    for edge, ref in zip(result["edges"], truth["edges"], strict=True):
        assert edge["correction_px"] == ref["correction"]


def test_global_brightness_gate_can_override_all_pairwise_matches(tmp_path):
    source, _, _ = generate(tmp_path)
    result = rebuild(source.manifest_path, tmp_path / "out", AlignmentConfig(max_correction_gray=1))
    assert result["success_rate"] == 1 and not result["alignment_succeeded"]
    assert result["fallback_reason"] == "excessive_brightness_correction"
    assert (tmp_path / "out" / "review.png").read_bytes() == source.panorama_path.read_bytes()


@pytest.mark.parametrize("period", [48, 52, 60])
@pytest.mark.parametrize("vertical", [False, True])
def test_seam_only_alias_outside_search_cannot_claim_nominal_offset(tmp_path, period, vertical):
    # Only the nominal overlap is periodic. The centre strips are unique noise.
    rng = np.random.default_rng(20261212 + period)
    scene = rng.integers(50, 200, (320, 960), dtype=np.uint8)
    scene[:, 350:550] = scene[:, 350 + np.arange(200) % period]
    true = 360 + period
    tiles = (scene[:, :480], scene[:, true:true+480])
    if vertical:
        tiles = tuple(v.T for v in tiles)
    height, width = tiles[0].shape
    plan = plan_scan(*((.1, .61) if vertical else (.61, .1)), overlap=.25,
                     field_width_mm=width/640, field_height_mm=height/640,
                     frame_width_px=width, frame_height_px=height, pixel_pitch_mm=1/640,
                     steps_per_mm=320)
    assert (plan.tiles[1].top_px if vertical else plan.tiles[1].left_px) == 360
    scan = execute_scan(plan, tmp_path/"scan", move_to=lambda t: True, capture=lambda t: tiles[t.index])
    result = rebuild(scan.manifest_path, tmp_path/"aligned")
    assert result["for_positioning"] is False
    assert result["alignment_succeeded"] is False, (true, result["edges"])
    assert result["edges"][0]["reason"] == "periodic_overlap"
    assert (tmp_path/"aligned/review.png").read_bytes() == scan.panorama_path.read_bytes()


@pytest.mark.parametrize("period", [0, 48, 52, 60])
def test_noisy_seam_alias_against_nonrepeating_control(tmp_path, period):
    rng = np.random.default_rng(261212 + period)
    scene = rng.integers(85, 170, (250, 960), dtype=np.uint8)
    if period:
        scene[:, 337:550] = scene[:, 337 + np.arange(213) % period]
    plan = plan_scan(.4, .04, overlap=.25, field_width_mm=.48, field_height_mm=.25,
                     frame_width_px=480, frame_height_px=250, pixel_pitch_mm=.001, steps_per_mm=1000)

    def frame(tile):
        x = tile.index * (360 + period)
        return np.uint8(scene[:, x:x+480] + rng.normal(0, 10, (250, 480)))

    scan = execute_scan(plan, tmp_path/"scan", move_to=lambda _: True, capture=frame)
    result = rebuild(scan.manifest_path, tmp_path/"out")
    assert not result["for_positioning"]
    assert result["alignment_succeeded"] == (period == 0)
