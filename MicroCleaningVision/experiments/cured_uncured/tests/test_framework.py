"""Comprehensive tests for cured_uncured experiment framework.

Covers:
- Audit: cross-split leakage, field missing, dimension mismatch, false ground truth
- Metrics v2: pixel IoU/Dice, instance matching, safety metrics
- Template diff: synthetic clean vs dirty image detection
- Spray candidates: protection zone exclusion
- Convert seed: label mapping verification
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

# Add experiments/ to path for `cured_uncured.*` imports even when run from cured_uncured/
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from cured_uncured.audit import audit_dataset
from cured_uncured.metrics_v2 import (
    compute_pixel_metrics, compute_instance_metrics,
    compute_safety_metrics, evaluate_v2,
    CURED, UNCURED, SUBSTRATE, IGNORE,
    _dilate_mask, _label_connected_components,
)
from cured_uncured.template_diff import (
    template_diff, normalize_grayscale, phase_correlation_shift,
    apply_shift,
)
from cured_uncured.spray_candidates import compute_spray_candidates
from cured_uncured.convert_seed import convert_seed_report, LABEL_MAP


class TestAuditCrossSplitLeakage(unittest.TestCase):
    """Test that audit detects same part_id or batch_id crossing splits."""

    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp())
        raw_dir = self.tmpdir / "raw"
        raw_dir.mkdir()
        # Create dummy images
        for name in ["img1.png", "img2.png"]:
            Image.fromarray(np.zeros((480, 640), dtype=np.uint8)).save(raw_dir / name)

    def tearDown(self):
        shutil.rmtree(self.tmpdir)

    def test_part_id_leakage_detected(self):
        """Same part_id in both train and test → audit must flag leakage."""
        manifest = self.tmpdir / "manifest_v2.csv"
        with open(manifest, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "filename", "part_id", "design_id", "batch_id", "state", "role",
                "width", "height", "scale_um_per_px", "split",
                "annotation_status", "human_verified", "test_ground_truth_allowed",
            ])
            writer.writerow([
                "img1.png", "LEAK_PART", "design_A", "batch_01", "pre", "pre",
                "640", "480", "0.2854", "train", "draft", "False", "False",
            ])
            writer.writerow([
                "img2.png", "LEAK_PART", "design_A", "batch_01", "pre", "pre",
                "640", "480", "0.2854", "test", "draft", "False", "False",
            ])
        report = audit_dataset(self.tmpdir)
        self.assertFalse(report["pass"])
        self.assertGreater(report["cross_split_leaks_count"], 0)
        # Verify the leak identifies the specific part_id and locates file/line
        leak = report["cross_split_leaks"][0]
        self.assertEqual(leak["id"], "LEAK_PART")
        self.assertEqual([o["line"] for o in leak["occurrences"]], [2, 3])
        self.assertEqual([o["filename"] for o in leak["occurrences"]], ["img1.png", "img2.png"])

    def test_batch_id_leakage_detected(self):
        """Same batch_id in both train and val → audit must flag leakage."""
        manifest = self.tmpdir / "manifest_v2.csv"
        with open(manifest, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "filename", "part_id", "design_id", "batch_id", "state", "role",
                "width", "height", "scale_um_per_px", "split",
                "annotation_status", "human_verified", "test_ground_truth_allowed",
            ])
            writer.writerow([
                "img1.png", "part_A", "design_A", "LEAK_BATCH", "pre", "pre",
                "640", "480", "0.2854", "train", "draft", "False", "False",
            ])
            writer.writerow([
                "img2.png", "part_B", "design_A", "LEAK_BATCH", "pre", "pre",
                "640", "480", "0.2854", "val", "draft", "False", "False",
            ])
        report = audit_dataset(self.tmpdir)
        self.assertFalse(report["pass"])
        leak_ids = [l["id"] for l in report["cross_split_leaks"]]
        self.assertIn("LEAK_BATCH", leak_ids)


class TestAuditFieldMissing(unittest.TestCase):
    """Test that audit detects missing required fields."""

    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp())
        raw_dir = self.tmpdir / "raw"
        raw_dir.mkdir()
        Image.fromarray(np.zeros((480, 640), dtype=np.uint8)).save(raw_dir / "img1.png")

    def tearDown(self):
        shutil.rmtree(self.tmpdir)

    def test_missing_part_id(self):
        """Row with empty part_id → audit must flag field missing."""
        manifest = self.tmpdir / "manifest_v2.csv"
        with open(manifest, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "filename", "part_id", "design_id", "batch_id", "state", "role",
                "width", "height", "scale_um_per_px", "split",
                "annotation_status", "human_verified", "test_ground_truth_allowed",
            ])
            writer.writerow([
                "img1.png", "", "design_A", "batch_01", "pre", "pre",
                "640", "480", "0.2854", "train", "draft", "False", "False",
            ])
        report = audit_dataset(self.tmpdir)
        self.assertFalse(report["pass"])
        self.assertGreater(report["field_missing_count"], 0)
        self.assertEqual(report["field_missing"][0]["line"], 2)
        self.assertEqual(report["field_missing"][0]["filename"], "img1.png")
        missing_fields = [m["field"] for m in report["field_missing"]]
        self.assertIn("part_id", missing_fields)


class TestAuditDimensionMismatch(unittest.TestCase):
    """Test that audit detects image dimension vs manifest mismatch."""

    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp())
        raw_dir = self.tmpdir / "raw"
        raw_dir.mkdir()
        # Create image with 320x240 but manifest says 640x480
        Image.fromarray(np.zeros((240, 320), dtype=np.uint8)).save(raw_dir / "img1.png")

    def tearDown(self):
        shutil.rmtree(self.tmpdir)

    def test_dimension_mismatch(self):
        """Manifest says 640x480 but actual image is 320x240."""
        manifest = self.tmpdir / "manifest_v2.csv"
        with open(manifest, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "filename", "part_id", "design_id", "batch_id", "state", "role",
                "width", "height", "scale_um_per_px", "split",
                "annotation_status", "human_verified", "test_ground_truth_allowed",
            ])
            writer.writerow([
                "img1.png", "part_01", "design_A", "batch_01", "pre", "pre",
                "640", "480", "0.2854", "train", "draft", "False", "False",
            ])
        report = audit_dataset(self.tmpdir)
        self.assertFalse(report["pass"])
        self.assertGreater(report["dimension_mismatches_count"], 0)
        mismatch = report["dimension_mismatches"][0]
        self.assertEqual(mismatch["line"], 2)
        self.assertEqual(mismatch["filename"], "img1.png")
        self.assertEqual(mismatch["manifest"], [640, 480])
        self.assertEqual(mismatch["actual"], [320, 240])


class TestAuditFalseGroundTruth(unittest.TestCase):
    """Test that audit detects test_ground_truth_allowed=True with human_verified=False."""

    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp())
        raw_dir = self.tmpdir / "raw"
        raw_dir.mkdir()
        Image.fromarray(np.zeros((480, 640), dtype=np.uint8)).save(raw_dir / "img1.png")

    def tearDown(self):
        shutil.rmtree(self.tmpdir)

    def test_false_ground_truth(self):
        """Unverified data marked as allowed ground truth → must be caught."""
        manifest = self.tmpdir / "manifest_v2.csv"
        with open(manifest, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "filename", "part_id", "design_id", "batch_id", "state", "role",
                "width", "height", "scale_um_per_px", "split",
                "annotation_status", "human_verified", "test_ground_truth_allowed",
            ])
            writer.writerow([
                "img1.png", "part_01", "design_A", "batch_01", "pre", "pre",
                "640", "480", "0.2854", "train", "draft", "False", "True",
            ])
        report = audit_dataset(self.tmpdir)
        self.assertFalse(report["pass"])
        self.assertGreater(report["false_ground_truth_count"], 0)
        self.assertEqual(report["false_ground_truth"][0]["line"], 2)
        self.assertEqual(report["false_ground_truth"][0]["filename"], "img1.png")
        self.assertEqual(
            report["false_ground_truth"][0]["detail"],
            "test_ground_truth_allowed=True but human_verified=False",
        )


class TestAuditCleanDataset(unittest.TestCase):
    """Test that a correct dataset passes audit."""

    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp())
        raw_dir = self.tmpdir / "raw"
        raw_dir.mkdir()
        Image.fromarray(np.zeros((480, 640), dtype=np.uint8)).save(raw_dir / "img1.png")
        Image.fromarray(np.zeros((480, 640), dtype=np.uint8)).save(raw_dir / "img2.png")

    def tearDown(self):
        shutil.rmtree(self.tmpdir)

    def test_clean_passes(self):
        """Well-formed dataset with no errors passes audit."""
        manifest = self.tmpdir / "manifest_v2.csv"
        with open(manifest, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "filename", "part_id", "design_id", "batch_id", "state", "role",
                "width", "height", "scale_um_per_px", "split",
                "annotation_status", "human_verified", "test_ground_truth_allowed",
            ])
            writer.writerow([
                "img1.png", "part_01", "design_A", "batch_01", "pre", "pre",
                "640", "480", "0.2854", "train", "draft", "False", "False",
            ])
            writer.writerow([
                "img2.png", "part_02", "design_A", "batch_01", "pre", "pre",
                "640", "480", "0.2854", "train", "draft", "False", "False",
            ])
        report = audit_dataset(self.tmpdir)
        self.assertTrue(report["pass"])


# ─── Metrics v2 tests ───

class TestPixelMetrics(unittest.TestCase):
    """Test pixel-level IoU and Dice on synthetic masks."""

    def test_perfect_match(self):
        gt = np.array([[0, 0, 1], [0, 2, 1], [2, 2, 1]], dtype=np.uint8)
        pred = gt.copy()
        pm = compute_pixel_metrics(gt, pred, CURED, "cured_structure")
        self.assertEqual(pm.iou, 1.0)
        self.assertEqual(pm.dice, 1.0)
        self.assertEqual(pm.status, "ok")

    def test_no_overlap(self):
        gt = np.zeros((10, 10), dtype=np.uint8)  # all cured
        pred = np.ones((10, 10), dtype=np.uint8)  # all uncured
        pm = compute_pixel_metrics(gt, pred, CURED, "cured_structure")
        self.assertEqual(pm.iou, 0.0)
        self.assertEqual(pm.status, "ok")

    def test_no_samples(self):
        gt = np.full((10, 10), SUBSTRATE, dtype=np.uint8)
        pred = np.full((10, 10), SUBSTRATE, dtype=np.uint8)
        pm = compute_pixel_metrics(gt, pred, CURED, "cured_structure")
        self.assertIsNone(pm.iou)
        self.assertEqual(pm.status, "无样本")

    def test_no_samples_with_false_positives_still_reports_no_samples(self):
        gt = np.full((10, 10), SUBSTRATE, dtype=np.uint8)
        pred = np.full((10, 10), SUBSTRATE, dtype=np.uint8)
        pred[0:2, 0:2] = CURED
        pm = compute_pixel_metrics(gt, pred, CURED, "cured_structure")
        self.assertIsNone(pm.iou)
        self.assertIsNone(pm.dice)
        self.assertEqual(pm.predicted_area_px, 4)
        self.assertEqual(pm.status, "无样本")

    def test_ignore_pixels_excluded(self):
        """Pixels marked ignore should not affect metrics."""
        gt = np.full((10, 10), IGNORE, dtype=np.uint8)
        gt[0:5, :] = CURED
        pred = np.full((10, 10), IGNORE, dtype=np.uint8)
        pred[0:5, :] = CURED
        pm = compute_pixel_metrics(gt, pred, CURED, "cured_structure")
        self.assertEqual(pm.iou, 1.0)
        self.assertEqual(pm.ground_truth_area_px, 50)

    def test_partial_overlap_iou(self):
        # Use SUBSTRATE as background, CURED as the target class
        gt = np.full((10, 10), SUBSTRATE, dtype=np.uint8)
        gt[0:5, :] = CURED  # rows 0-4 are cured = 50 px
        pred = np.full((10, 10), SUBSTRATE, dtype=np.uint8)
        pred[3:8, :] = CURED  # rows 3-7 are cured = 50 px
        pm = compute_pixel_metrics(gt, pred, CURED, "cured_structure")
        # intersection: rows 3-4 = 20px, union: rows 0-7 = 80px
        self.assertAlmostEqual(pm.iou, 20.0 / 80.0, places=5)


class TestInstanceMetrics(unittest.TestCase):
    """Test instance-level matching on synthetic masks."""

    def test_two_instances_perfect_match(self):
        """Two separate blobs in GT and pred at same locations."""
        gt = np.full((100, 100), SUBSTRATE, dtype=np.uint8)
        gt[10:20, 10:20] = UNCURED  # blob A
        gt[60:70, 60:70] = UNCURED  # blob B
        pred = gt.copy()

        im = compute_instance_metrics(gt, pred, scale_um_per_px=0.2854)
        self.assertEqual(im.gt_count, 2)
        self.assertEqual(im.pred_count, 2)
        self.assertEqual(im.matched_count, 2)
        self.assertEqual(im.precision, 1.0)
        self.assertEqual(im.recall, 1.0)

    def test_one_missed_instance(self):
        """Pred misses one of two GT instances."""
        gt = np.full((100, 100), SUBSTRATE, dtype=np.uint8)
        gt[10:20, 10:20] = UNCURED
        gt[60:70, 60:70] = UNCURED
        pred = np.full((100, 100), SUBSTRATE, dtype=np.uint8)
        pred[10:20, 10:20] = UNCURED  # only one detected

        im = compute_instance_metrics(gt, pred)
        self.assertEqual(im.gt_count, 2)
        self.assertEqual(im.pred_count, 1)
        self.assertEqual(im.matched_count, 1)
        self.assertAlmostEqual(im.recall, 0.5)
        self.assertEqual(im.precision, 1.0)

    def test_no_instances(self):
        gt = np.full((100, 100), SUBSTRATE, dtype=np.uint8)
        pred = gt.copy()
        im = compute_instance_metrics(gt, pred)
        self.assertEqual(im.status, "无样本")

    def test_centroid_matching(self):
        """Instance matched by centroid proximity even with low IoU."""
        gt = np.full((100, 100), SUBSTRATE, dtype=np.uint8)
        gt[10:20, 10:20] = UNCURED
        pred = np.full((100, 100), SUBSTRATE, dtype=np.uint8)
        pred[12:22, 12:22] = UNCURED  # shifted but centroid close

        im = compute_instance_metrics(gt, pred, centroid_threshold_px=15.0)
        self.assertEqual(im.matched_count, 1)


class TestSafetyMetrics(unittest.TestCase):
    """Test mis-spray and over-spray detection."""

    def test_no_overlap_no_risk(self):
        """Predicted uncured does not touch cured structure."""
        gt = np.full((100, 100), SUBSTRATE, dtype=np.uint8)
        gt[10:20, 10:20] = CURED
        gt[80:90, 80:90] = UNCURED
        pred = gt.copy()

        sm = compute_safety_metrics(gt, pred, safety_margin_px=3)
        self.assertEqual(sm.mis_spray_area_px, 0)

    def test_overlap_detected(self):
        """Predicted uncured overlaps with dilated cured → mis-spray."""
        gt = np.full((100, 100), SUBSTRATE, dtype=np.uint8)
        gt[10:20, 10:20] = CURED
        pred = np.full((100, 100), SUBSTRATE, dtype=np.uint8)
        pred[18:25, 10:20] = UNCURED  # overlaps with dilated cured

        sm = compute_safety_metrics(gt, pred, safety_margin_px=5)
        self.assertGreater(sm.mis_spray_area_px, 0)

    def test_over_spray_on_substrate(self):
        """Predicted uncured on clean substrate → over-spray."""
        gt = np.full((100, 100), SUBSTRATE, dtype=np.uint8)
        gt[10:20, 10:20] = CURED
        pred = np.full((100, 100), SUBSTRATE, dtype=np.uint8)
        pred[80:90, 80:90] = UNCURED  # predicted on substrate

        sm = compute_safety_metrics(gt, pred, safety_margin_px=3)
        self.assertGreater(sm.over_spray_area_px, 0)
        self.assertEqual(sm.over_spray_area_px, 100)  # 10x10


class TestDilate(unittest.TestCase):
    """Test mask dilation."""

    def test_single_pixel_dilate(self):
        mask = np.zeros((11, 11), dtype=bool)
        mask[5, 5] = True
        result = _dilate_mask(mask, 1)
        # Should have center + 4 neighbors = 5 pixels
        self.assertEqual(result.sum(), 5)
        self.assertTrue(result[5, 5])
        self.assertTrue(result[4, 5])
        self.assertTrue(result[6, 5])
        self.assertTrue(result[5, 4])
        self.assertTrue(result[5, 6])


class TestConnectedComponents(unittest.TestCase):
    """Test connected component labeling."""

    def test_two_separate_blobs(self):
        mask = np.zeros((100, 100), dtype=bool)
        mask[10:20, 10:20] = True
        mask[60:70, 60:70] = True
        labels, count = _label_connected_components(mask)
        self.assertEqual(count, 2)

    def test_empty_mask(self):
        mask = np.zeros((10, 10), dtype=bool)
        labels, count = _label_connected_components(mask)
        self.assertEqual(count, 0)


# ─── Template diff tests ───

class TestTemplateDiff(unittest.TestCase):
    """Test template diff on synthetic images."""

    def test_identical_images_no_candidates(self):
        """Two identical images should produce no candidates."""
        clean = np.random.RandomState(42).randint(100, 200, (64, 64), dtype=np.uint8)
        result = template_diff(clean, clean, threshold=0.1)
        self.assertEqual(result["total_candidates"], 0)

    def test_two_blobs_detected(self):
        """Add two distinct blobs to a uniform clean image; both should be found."""
        # Use a uniform image to avoid noise-induced false positives
        clean = np.full((64, 64), 128, dtype=np.uint8)
        dirty = clean.copy()
        # Add two blobs with significant intensity difference
        dirty[10:18, 10:18] = 250  # blob A: bright (8x8=64 px)
        dirty[40:48, 40:48] = 20   # blob B: dark (8x8=64 px)

        result = template_diff(dirty, clean, threshold=0.3, min_area_px=5)
        self.assertEqual(result["total_candidates"], 2,
                         f"Expected 2 candidates, got {result['total_candidates']}")

        # Check areas (each blob is 8x8=64 pixels, allow ±2px border tolerance)
        areas = sorted([c["area_px"] for c in result["candidates"]])
        for area in areas:
            self.assertGreaterEqual(area, 64 - 16)  # border tolerance
            self.assertLessEqual(area, 64 + 16)     # border tolerance

    def test_phase_correlation_no_shift(self):
        """Identical images should report zero shift."""
        img = np.random.RandomState(42).randint(50, 200, (64, 64), dtype=np.uint8)
        norm = normalize_grayscale(img)
        dy, dx = phase_correlation_shift(norm, norm)
        self.assertEqual(dy, 0)
        self.assertEqual(dx, 0)

    def test_apply_shift_roundtrip(self):
        """Shift and unshift should recover most of the image."""
        img = np.random.RandomState(42).rand(64, 64)
        shifted = apply_shift(img, 3, 5)
        unshifted = apply_shift(shifted, -3, -5)
        # Interior region should match
        np.testing.assert_array_almost_equal(
            img[3:61, 5:59], unshifted[3:61, 5:59], decimal=10
        )

    def test_shifted_array_with_two_blobs_detected(self):
        """Patterned array shifted by (2, 3) with two added blobs → registration + recovery."""
        clean = np.full((80, 80), 100, dtype=np.uint8)
        # Create regular array structures so phase correlation has texture to align
        clean[12:24, 12:24] = 200
        clean[12:24, 52:64] = 200
        clean[52:64, 12:24] = 200
        clean[52:64, 52:64] = 200

        dirty = clean.copy()
        dirty[30:38, 30:38] = 250  # blob A (8x8 = 64 px)
        dirty[68:76, 30:38] = 20   # blob B (8x8 = 64 px)
        dirty_shifted = apply_shift(dirty, 2, 3, fill=100)

        result = template_diff(dirty_shifted, clean, threshold=0.25, min_area_px=5)
        self.assertEqual((result["shift_dy"], result["shift_dx"]), (-2, -3))
        self.assertEqual(result["total_candidates"], 2)
        for cand in result["candidates"]:
            self.assertGreaterEqual(cand["area_px"], 64 - 16)
            self.assertLessEqual(cand["area_px"], 64 + 16)


# ─── Spray candidates tests ───

class TestSprayCandidates(unittest.TestCase):
    """Test spray candidate post-processing."""

    def test_candidate_outside_protection(self):
        """Candidate far from structure should not be excluded."""
        cured = np.zeros((100, 100), dtype=bool)
        cured[10:20, 10:20] = True
        uncured = np.zeros((100, 100), dtype=bool)
        uncured[80:90, 80:90] = True

        instances = [{
            "id": 1,
            "centroid_px": (85.0, 85.0),
            "area_px": 100,
            "bbox": (80, 80, 89, 89),
        }]

        result = compute_spray_candidates(cured, instances, uncured, safety_margin_px=3)
        self.assertEqual(result["spray_candidates_count"], 1)
        self.assertEqual(result["excluded_candidates_count"], 0)

    def test_candidate_in_protection_excluded(self):
        """Candidate near structure should be excluded."""
        cured = np.zeros((100, 100), dtype=bool)
        cured[10:20, 10:20] = True
        uncured = np.zeros((100, 100), dtype=bool)
        uncured[20:25, 10:20] = True  # right next to structure

        instances = [{
            "id": 1,
            "centroid_px": (15.0, 22.0),
            "area_px": 50,
            "bbox": (10, 20, 19, 24),
        }]

        result = compute_spray_candidates(cured, instances, uncured, safety_margin_px=5)
        self.assertEqual(result["excluded_candidates_count"], 1)
        self.assertEqual(result["excluded_candidates"][0]["action"], "excluded")


# ─── Convert seed tests ───

class TestConvertSeed(unittest.TestCase):
    """Test seed conversion label mapping."""

    def test_label_mapping(self):
        self.assertEqual(LABEL_MAP["structure"], "cured_structure")
        self.assertEqual(LABEL_MAP["residue"], "uncured_target")
        self.assertEqual(LABEL_MAP["ignore"], "ignore_uncertain")

    def test_seed_report_numbers(self):
        """Run conversion on actual seed_v0 and verify pinned numbers."""
        # Try multiple possible locations for seed_v0
        candidates = [
            Path(__file__).resolve().parent.parent
            / "probe_annotation" / "dataset" / "seed_v0",
            Path(__file__).resolve().parent.parent.parent
            / "probe_annotation" / "dataset" / "seed_v0",
        ]
        seed_dir = None
        for c in candidates:
            if c.exists():
                seed_dir = c
                break
        if seed_dir is None:
            self.skipTest("seed_v0 not found")

        report = convert_seed_report(seed_dir)
        t = report["totals"]
        self.assertEqual(t["total_instances"], 21)
        self.assertEqual(t["by_old_label"].get("structure", 0), 8)
        self.assertEqual(t["by_old_label"].get("residue", 0), 2)
        self.assertEqual(t["by_old_label"].get("ignore", 0), 11)

        # Per-image checks
        img1 = next((i for i in report["images"] if i["image"] == "realpart_img1"), None)
        self.assertIsNotNone(img1)
        self.assertEqual(img1["summary"]["total_instances"], 11)
        self.assertEqual(img1["summary"]["by_old_label"].get("structure", 0), 5)
        self.assertEqual(img1["summary"]["by_old_label"].get("ignore", 0), 6)

        img2 = next((i for i in report["images"] if i["image"] == "realpart_img2"), None)
        self.assertIsNotNone(img2)
        self.assertEqual(img2["summary"]["total_instances"], 10)
        self.assertEqual(img2["summary"]["by_old_label"].get("structure", 0), 3)
        self.assertEqual(img2["summary"]["by_old_label"].get("residue", 0), 2)
        self.assertEqual(img2["summary"]["by_old_label"].get("ignore", 0), 5)
        self.assertEqual(img2["summary"].get("uncured_target_composite_area_px"), 851)


# ─── Full evaluate_v2 integration ───

class TestEvaluateV2Integration(unittest.TestCase):
    """Integration test for full v2 evaluation pipeline."""

    def test_synthetic_evaluation(self):
        """Run full evaluation on synthetic data."""
        gt = np.full((100, 100), SUBSTRATE, dtype=np.uint8)
        gt[10:30, 10:30] = CURED     # 20x20 = 400 px cured
        gt[50:60, 50:60] = UNCURED   # 10x10 = 100 px uncured
        # rest is substrate

        pred = gt.copy()

        result = evaluate_v2(gt, pred, scale_um_per_px=0.2854, safety_margin_px=3)
        pm = result["pixel_metrics"]
        self.assertEqual(pm["cured_structure"]["iou"], 1.0)
        self.assertEqual(pm["uncured_target"]["iou"], 1.0)
        self.assertEqual(result["instance_metrics"]["recall"], 1.0)
        self.assertEqual(result["safety_metrics"]["mis_spray_area_px"], 0)


if __name__ == "__main__":
    unittest.main()
