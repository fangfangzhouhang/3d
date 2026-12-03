"""Scan-planning, native-resolution stitching, missing tiles and STOP acceptance."""

from __future__ import annotations

import json
import math
import warnings

import numpy as np
from PIL import Image
import pytest

from demo.xy_scan import MockScanCamera, execute_scan, plan_scan


@pytest.mark.parametrize(("extent", "columns", "rows", "total"), [(3, 5, 7, 35), (5, 8, 11, 88)])
def test_presets_use_exact_inclusive_serpentine_centers(extent, columns, rows, total):
    plan = plan_scan(extent, extent)
    assert (plan.columns, plan.rows, plan.total) == (columns, rows, total)
    assert plan.stride_x_mm == pytest.approx(0.7048)
    assert plan.stride_y_mm == pytest.approx(0.4712)
    assert (plan.tiles[0].x_steps, plan.tiles[0].y_steps) == (0, 0)

    for row in range(rows):
        tiles = plan.tiles[row * columns:(row + 1) * columns]
        order = range(columns - 1, -1, -1) if row % 2 else range(columns)
        assert [tile.column for tile in tiles] == list(order)
        assert {tile.row for tile in tiles} == {row}
        for tile in tiles:
            assert tile.x_steps == round(tile.column * 0.7048 * 320)
            assert tile.y_steps == round(tile.row * 0.4712 * 320)
            assert tile.x_mm == tile.x_steps / 320
            assert tile.y_mm == tile.y_steps / 320
            assert 0 <= tile.x_mm <= extent and 0 <= tile.y_mm <= extent
            assert (tile.left_px, tile.top_px) == (round(tile.x_mm / 0.0002854), round(tile.y_mm / 0.0002854))
        if row:
            assert tiles[0].x_steps == plan.tiles[row * columns - 1].x_steps
    assert plan.width_px == max(tile.left_px for tile in plan.tiles) + 3088
    assert plan.height_px == max(tile.top_px for tile in plan.tiles) + 2064


def _small_plan(width_mm=1.5, height_mm=1.0):
    return plan_scan(width_mm, height_mm, frame_width_px=386, frame_height_px=258,
                     pixel_pitch_mm=8 * 0.0002854)


def test_native_3mm_mock_stitch_preserves_known_marker_centers(tmp_path):
    plan = plan_scan(3, 3)
    camera = MockScanCamera(plan)
    result = execute_scan(plan, tmp_path / "native-scan",
                          move_to=lambda tile: True, capture=camera.capture)
    manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
    assert manifest == result.manifest
    assert manifest["frame_count"] == manifest["attempted_count"] == 35
    assert manifest["missing_count"] == manifest["uncovered_pixel_count"] == 0
    assert not manifest["stopped"] and not manifest["aborted"]
    assert manifest["evidence"] == "mock_scan" and not manifest["physical_effect_verified"]
    assert manifest["requested_range_mm"] == {"width": 3, "height": 3}
    assert manifest["range_mm"] == {"width": plan.width_px * plan.pixel_pitch_mm,
                                      "height": plan.height_px * plan.pixel_pitch_mm}
    assert all((result.manifest_path.parent / tile["gray8_file"]).stat().st_size == 3088 * 2064
               for tile in manifest["tiles"])

    errors = []
    radius = camera.marker_radius + 3
    # Decode with an independent PNG reader. The expected area comes from
    # the calibrated 3 mm fixture, not an arbitrary external image.
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=Image.DecompressionBombWarning)
        with Image.open(result.panorama_path) as image:
            assert image.mode == "LA" and image.size == (plan.width_px, plan.height_px)
            for x, y in camera.markers:
                left, top = x - radius, y - radius
                pixels = np.array(image.crop((left, top, x + radius + 1, y + radius + 1)))
                signal_y, signal_x = np.where(pixels[:, :, 0] == 250)
                assert len(signal_x) > 0 and np.all(pixels[:, :, 1] == 255)
                errors.append(math.hypot(float(signal_x.mean()) + left - x, float(signal_y.mean()) + top - y))
                assert np.array_equal(
                    pixels[:, :, 0], camera.ground_truth_region(left, top, pixels.shape[1], pixels.shape[0])
                )
    assert len(errors) == 5
    assert max(errors) <= 2
    print(json.dumps({"fixture": "native_3mm_mock", "width_px": plan.width_px, "height_px": plan.height_px,
                      "captured": manifest["frame_count"], "markers": len(errors),
                      "max_centroid_error_px": max(errors), "uncovered_pixels": manifest["uncovered_pixel_count"]}))


def test_missing_tile_has_transparent_unobserved_pixels_and_real_neighbour_data(tmp_path):
    plan = _small_plan()
    camera = MockScanCamera(plan)
    assert (plan.rows, plan.columns) == (3, 3)
    missing = next(tile for tile in plan.tiles if (tile.row, tile.column) == (1, 1))
    result = execute_scan(plan, tmp_path / "missing",
                          move_to=lambda tile: True,
                          capture=lambda tile: None if tile == missing else camera.capture(tile))

    assert result.manifest["attempted_count"] == 9
    assert result.manifest["frame_count"] == 8
    assert result.manifest["missing_count"] == 1
    assert result.manifest["uncovered_pixel_count"] > 0
    record = result.manifest["tiles"][missing.index]
    assert (record["status"], record["reason"]) == ("missing", "capture_failed")
    assert "gray8_file" not in record

    x = missing.left_px + plan.frame_width_px // 2
    y = missing.top_px + plan.frame_height_px // 2
    with Image.open(result.panorama_path) as image:
        assert image.getpixel((x, y)) == (0, 0)
        # A neighbouring tile really did acquire these overlapping pixels.
        x_overlap = missing.left_px + 2
        assert image.getpixel((x_overlap, y)) == (int(camera.ground_truth_region(x_overlap, y, 1, 1)[0, 0]), 255)
        assert image.getpixel((10, 10))[1] == 255


def test_preview_caps_size_and_samples_composed_grayscale_and_alpha(tmp_path):
    plan = plan_scan(0.9, 0.2)
    camera = MockScanCamera(plan)
    result = execute_scan(
        plan,
        tmp_path / "preview",
        move_to=lambda tile: True,
        capture=lambda tile: camera.capture(tile) if tile.column == 0 else None,
    )
    with Image.open(result.panorama_path) as master, Image.open(result.preview_path) as preview:
        assert master.size == (plan.width_px, plan.height_px)
        width, height = preview.size
        assert preview.mode == "LA"
        assert width == 3072
        assert height == round(plan.height_px * width / plan.width_px)
        assert result.manifest["preview"] == {
            "file": "panorama_preview.png", "width_px": width, "height_px": height,
            "sampling": "nearest_pixel_center",
        }
        assert result.manifest["width_px"] == plan.width_px
        assert result.manifest["height_px"] == plan.height_px
        for x, y in ((0, 0), (173, 29), (width // 2, height // 2), (width - 1, height - 1)):
            source_x = int((x + 0.5) * master.width / width)
            source_y = int((y + 0.5) * master.height / height)
            assert preview.getpixel((x, y)) == master.getpixel((source_x, source_y))
        assert preview.getpixel((0, 0))[1] == 255
        assert preview.getpixel((width - 1, height - 1)) == (0, 0)


def test_overlap_feathers_different_valid_tile_values(tmp_path):
    plan = _small_plan(width_mm=0.9, height_mm=0.2)
    assert (plan.rows, plan.columns) == (1, 2)
    result = execute_scan(
        plan,
        tmp_path / "feather",
        move_to=lambda tile: True,
        capture=lambda tile: np.full((plan.frame_height_px, plan.frame_width_px),
                                     40 if tile.column == 0 else 200, dtype=np.uint8),
    )
    with Image.open(result.panorama_path) as image:
        left_edge = plan.column_offsets_px[1]
        right_edge = plan.frame_width_px
        assert image.getpixel((left_edge - 1, 0)) == (40, 255)
        assert image.getpixel((right_edge, 0)) == (200, 255)
        assert image.getpixel(((left_edge + right_edge) // 2, 0))[0] == pytest.approx(120, abs=2)
        assert 40 < image.getpixel((left_edge, 0))[0] < image.getpixel((right_edge - 1, 0))[0] < 200


def test_stop_preserves_completed_tile_and_never_calls_motion_again(tmp_path):
    plan = _small_plan()
    camera = MockScanCamera(plan)
    stopped = False
    moves = []
    progress = []

    def move(tile):
        moves.append(tile.index)
        return True

    def on_progress(state):
        nonlocal stopped
        progress.append(state)
        if state["captured"] == 1:
            stopped = True

    result = execute_scan(plan, tmp_path / "stopped", move_to=move, capture=camera.capture,
                          cancelled=lambda: stopped, on_progress=on_progress)
    assert moves == [0]
    assert result.manifest["stopped"] and not result.manifest["aborted"]
    assert result.manifest["attempted_count"] == result.manifest["frame_count"] == 1
    assert result.manifest["missing_count"] == plan.total - 1
    first, *unvisited = result.manifest["tiles"]
    assert first["status"] == "captured"
    assert all(tile["status"] == "missing" and tile["reason"] == "stopped" for tile in unvisited)
    assert progress[-1]["stopped"] and progress[-1]["captured"] == 1
    with Image.open(result.panorama_path) as image:
        assert image.getpixel((10, 10))[1] == 255
        assert image.getpixel((plan.width_px - 1, plan.height_px - 1)) == (0, 0)


def test_uncertain_motion_exception_prevents_subsequent_moves_and_fabricated_frames(tmp_path):
    plan = _small_plan()
    moves = []

    def move(tile):
        moves.append(tile.index)
        raise RuntimeError("odometry unavailable")

    def capture(_tile):
        pytest.fail("No capture may run after an unconfirmed pose")

    result = execute_scan(plan, tmp_path / "failed-motion", move_to=move, capture=capture)
    manifest = result.manifest
    assert moves == [0]
    assert manifest["aborted"] and not manifest["stopped"]
    assert manifest["attempted_count"] == 1 and manifest["frame_count"] == 0
    assert manifest["missing_count"] == plan.total
    assert manifest["uncovered_pixel_count"] == plan.width_px * plan.height_px
    assert manifest["tiles"][0]["reason"] == "motion_error"
    assert manifest["tiles"][1]["reason"] == "not_attempted_after_motion_error"
