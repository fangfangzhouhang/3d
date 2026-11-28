"""Unit tests for cured_uncured.db (SQLite schema, manifest IO, queries)."""
from __future__ import annotations

import csv
import math
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

# Ensure experiments/ is importable regardless of CWD
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from cured_uncured.db import (
    DEFAULT_DB_PATH,
    MANIFEST_V2_COLUMNS,
    ManifestImportError,
    TABLE_NAMES,
    add_calibration,
    check_sample_group_completeness,
    connect_db,
    export_manifest,
    get_current_calibration,
    import_manifest,
    init_db,
    list_parts_and_group_counts_by_batch,
)
from cured_uncured.db.cli import main as db_cli_main


def _assert_manifest_rows_equal(
    test_case: unittest.TestCase,
    expected_rows: list[dict[str, str]],
    actual_rows: list[dict[str, str]],
) -> None:
    """Compare two manifest_v2.csv row lists field-by-field."""
    test_case.assertEqual(len(expected_rows), len(actual_rows))
    float_fields = {
        "stage_x_mm",
        "stage_y_mm",
        "z_focus",
        "focus_score",
        "exposure_ms",
        "gain",
        "scale_um_per_px",
    }
    for idx, (exp, act) in enumerate(zip(expected_rows, actual_rows)):
        test_case.assertEqual(tuple(act.keys()), MANIFEST_V2_COLUMNS)
        for col in MANIFEST_V2_COLUMNS:
            ev = exp[col]
            av = act[col]
            if col in float_fields:
                if ev == "" or av == "":
                    test_case.assertEqual(av, ev, f"row {idx} col {col}")
                else:
                    test_case.assertTrue(
                        math.isclose(float(ev), float(av), rel_tol=1e-9, abs_tol=1e-9),
                        f"row {idx} col {col}: expected {ev!r}, got {av!r}",
                    )
            else:
                test_case.assertEqual(av, ev, f"row {idx} col {col}")


class TestSchemaAndConstraints(unittest.TestCase):
    """Test 14-table creation, CHECK constraints, calibration & rechecks rules."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_mcv.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_default_db_path_constant(self) -> None:
        self.assertEqual(
            DEFAULT_DB_PATH,
            Path(r"D:\ArkData\mcv-datasets\cured_uncured_v1\mcv.db"),
        )

    def test_all_14_tables_exist_and_process_tables_empty(self) -> None:
        conn = connect_db(self.db_path)
        try:
            tables = {
                r["name"]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
            }
            self.assertEqual(tables, set(TABLE_NAMES))
            self.assertEqual(len(tables), 14)

            meta = conn.execute(
                "SELECT value FROM schema_meta WHERE key='schema_version'"
            ).fetchone()
            self.assertEqual(meta["value"], "1")

            for empty_tbl in ("spray_runs", "spray_records", "rechecks", "motion_ledger"):
                cnt = conn.execute(f"SELECT COUNT(*) FROM {empty_tbl}").fetchone()[0]
                self.assertEqual(cnt, 0)
        finally:
            conn.close()

    def test_calibration_versioning_and_immutability(self) -> None:
        cal1 = get_current_calibration(self.db_path)
        self.assertIsNotNone(cal1)
        self.assertAlmostEqual(cal1["scale_um_per_px"], 0.2854)
        self.assertEqual(cal1["is_current"], 1)

        # Adding a second calibration keeps row 1 intact and flips is_current
        cal2_id = add_calibration(
            self.db_path,
            scale_um_per_px=0.2900,
            basis="测试新标定",
            calibrated_at="2026-11-28T15:00:00+08:00",
        )
        cal2 = get_current_calibration(self.db_path)
        self.assertEqual(cal2["calibration_id"], cal2_id)
        self.assertAlmostEqual(cal2["scale_um_per_px"], 0.2900)

        conn = connect_db(self.db_path)
        try:
            rows = conn.execute(
                "SELECT calibration_id, scale_um_per_px, is_current FROM calibrations ORDER BY calibration_id"
            ).fetchall()
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["is_current"], 0)
            self.assertAlmostEqual(rows[0]["scale_um_per_px"], 0.2854)
            self.assertEqual(rows[1]["is_current"], 1)

            # Old calibration measurement fields cannot be mutated
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute(
                    "UPDATE calibrations SET scale_um_per_px = 0.999 WHERE calibration_id = ?",
                    (cal1["calibration_id"],),
                )
            # Calibration rows cannot be deleted
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute(
                    "DELETE FROM calibrations WHERE calibration_id = ?",
                    (cal1["calibration_id"],),
                )
            # Only one is_current=1 allowed
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "UPDATE calibrations SET is_current = 1 WHERE calibration_id = ?",
                    (cal1["calibration_id"],),
                )
        finally:
            conn.close()

    def test_enum_checks_and_rechecks_append_only(self) -> None:
        conn = connect_db(self.db_path)
        try:
            with conn:
                conn.execute("INSERT INTO designs (design_id) VALUES ('D1')")
                conn.execute(
                    "INSERT INTO parts (part_id, design_id, batch_id) VALUES ('P1', 'D1', 'B1')"
                )
                cur_g = conn.execute(
                    "INSERT INTO sample_groups (part_id, is_golden, state) VALUES ('P1', 0, 'undeveloped')"
                )
                gid = cur_g.lastrowid
                cal_id = conn.execute(
                    "SELECT calibration_id FROM calibrations WHERE is_current = 1"
                ).fetchone()[0]

                # Invalid role rejected
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(
                        """
                        INSERT INTO images (
                            sample_group_id, filename, rel_path, role, state,
                            width, height, exposure_us, calibration_id
                        ) VALUES (?, 'a.png', 'raw/a.png', 'bad_role', 'undeveloped', 10, 10, 1000, ?)
                        """,
                        (gid, cal_id),
                    )

                # Unverified cannot have test_ground_truth_allowed=1
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(
                        """
                        INSERT INTO images (
                            sample_group_id, filename, rel_path, role, state,
                            width, height, exposure_us, calibration_id,
                            human_verified, test_ground_truth_allowed
                        ) VALUES (?, 'b.png', 'raw/b.png', 'pre', 'undeveloped', 10, 10, 1000, ?, 0, 1)
                        """,
                        (gid, cal_id),
                    )

                # Setup full FK chain for rechecks append-only test
                im_id = conn.execute(
                    """
                    INSERT INTO images (
                        sample_group_id, filename, rel_path, role, state,
                        width, height, exposure_us, calibration_id
                    ) VALUES (?, 'c.png', 'raw/c.png', 'pre', 'undeveloped', 10, 10, 1000, ?)
                    """,
                    (gid, cal_id),
                ).lastrowid
                ann_id = conn.execute(
                    "INSERT INTO annotations (image_id, source, status, created_at) VALUES (?, 'human', 'draft', '2026-11-28T14:00:00+08:00')",
                    (im_id,),
                ).lastrowid
                inst_id = conn.execute(
                    """
                    INSERT INTO instances (
                        annotation_id, blob_no, label, centroid_x_px, centroid_y_px, area_px
                    ) VALUES (?, 'B01', 'uncured_target', 5.0, 5.0, 100)
                    """,
                    (ann_id,),
                ).lastrowid
                run_id = conn.execute(
                    "INSERT INTO spray_runs (sample_group_id, round_no, started_at) VALUES (?, 1, '2026-11-28T14:05:00+08:00')",
                    (gid,),
                ).lastrowid
                rec_id = conn.execute(
                    """
                    INSERT INTO spray_records (
                        spray_run_id, instance_id, blob_no, flow_gear, duration_s, executed_at
                    ) VALUES (?, ?, 'B01', 2, 1.5, '2026-11-28T14:05:10+08:00')
                    """,
                    (run_id, inst_id),
                ).lastrowid
                recheck_id = conn.execute(
                    """
                    INSERT INTO rechecks (
                        spray_record_id, instance_id, area_before_px, area_after_px,
                        removal_rate_pct, threshold_pct, rate_pass, golden_pass,
                        verdict, next_action, checked_at
                    ) VALUES (?, ?, 100, 5, 95.0, 90.0, 1, 1, 'pass', 'none', '2026-11-28T14:06:00+08:00')
                    """,
                    (rec_id, inst_id),
                ).lastrowid

            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute(
                    "UPDATE rechecks SET verdict = 'fail' WHERE recheck_id = ?",
                    (recheck_id,),
                )
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute(
                    "DELETE FROM rechecks WHERE recheck_id = ?",
                    (recheck_id,),
                )
        finally:
            conn.close()


class TestManifestImportExport(unittest.TestCase):
    """Test idempotent import, bad row reporting, and round-trip consistency."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmpdir.name)
        self.db_path = self.root / "mcv.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def _create_synthetic_dataset(self) -> Path:
        ds = self.root / "synth_ds"
        raw = ds / "raw"
        raw.mkdir(parents=True)

        # Create real 64x48 grayscale PNG images
        for fname in (
            "part001_pre.png",
            "part001_post.png",
            "part001_golden.png",
            "part002_pre.png",
        ):
            Image.new("L", (64, 48), color=128).save(raw / fname)

        manifest = ds / "manifest_v2.csv"
        rows = [
            {
                "filename": "part001_pre.png",
                "part_id": "SYNTH_P001",
                "design_id": "SYNTH_D01",
                "batch_id": "SYNTH_B01",
                "state": "pre",
                "role": "pre",
                "width": "64",
                "height": "48",
                "stage_x_mm": "1.25",
                "stage_y_mm": "2.5",
                "z_focus": "0.15",
                "focus_score": "0.94",
                "exposure_ms": "10.0",
                "gain": "4",
                "scale_um_per_px": "0.2854",
                "split": "train",
                "split_role": "synth",
                "annotation_status": "reviewed",
                "human_verified": "True",
                "test_ground_truth_allowed": "True",
                "paired_id": "",
                "notes": "SYNTHETIC pre",
            },
            {
                "filename": "part001_post.png",
                "part_id": "SYNTH_P001",
                "design_id": "SYNTH_D01",
                "batch_id": "SYNTH_B01",
                "state": "clean",
                "role": "post",
                "width": "64",
                "height": "48",
                "stage_x_mm": "1.25",
                "stage_y_mm": "2.5",
                "z_focus": "0.15",
                "focus_score": "0.96",
                "exposure_ms": "10.0",
                "gain": "4",
                "scale_um_per_px": "0.2854",
                "split": "train",
                "split_role": "synth",
                "annotation_status": "draft",
                "human_verified": "False",
                "test_ground_truth_allowed": "False",
                "paired_id": "part001_pre.png",
                "notes": "SYNTHETIC post",
            },
            {
                "filename": "part001_golden.png",
                "part_id": "SYNTH_P001",
                "design_id": "SYNTH_D01",
                "batch_id": "SYNTH_B01",
                "state": "clean",
                "role": "golden",
                "width": "64",
                "height": "48",
                "stage_x_mm": "",
                "stage_y_mm": "",
                "z_focus": "",
                "focus_score": "",
                "exposure_ms": "12.5",
                "gain": "",
                "scale_um_per_px": "0.2854",
                "split": "train",
                "split_role": "",
                "annotation_status": "final",
                "human_verified": "True",
                "test_ground_truth_allowed": "False",
                "paired_id": "part001_pre.png",
                "notes": "",
            },
            {
                "filename": "part002_pre.png",
                "part_id": "SYNTH_P002",
                "design_id": "SYNTH_D02",
                "batch_id": "SYNTH_B02",
                "state": "over",
                "role": "pre",
                "width": "64",
                "height": "48",
                "stage_x_mm": "3.0",
                "stage_y_mm": "4.0",
                "z_focus": "0.2",
                "focus_score": "0.88",
                "exposure_ms": "15.0",
                "gain": "2",
                "scale_um_per_px": "0.31",
                "split": "val",
                "split_role": "synth",
                "annotation_status": "none",
                "human_verified": "False",
                "test_ground_truth_allowed": "False",
                "paired_id": "",
                "notes": "SYNTHETIC new scale",
            },
        ]
        with manifest.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(MANIFEST_V2_COLUMNS))
            writer.writeheader()
            writer.writerows(rows)
        return ds

    def test_idempotent_import_and_roundtrip_synthetic(self) -> None:
        ds = self._create_synthetic_dataset()
        manifest = ds / "manifest_v2.csv"

        res1 = import_manifest(self.db_path, manifest, compute_sha256=True)
        self.assertEqual(res1["images_inserted"], 4)
        self.assertEqual(res1["sample_groups_inserted"], 2)
        self.assertEqual(res1["calibrations_inserted"], 1)  # 0.31 added; 0.2854 reused

        # Second import must be completely idempotent
        res2 = import_manifest(self.db_path, manifest, compute_sha256=True)
        self.assertEqual(res2["images_inserted"], 0)
        self.assertEqual(res2["images_skipped_existing"], 4)
        self.assertEqual(res2["sample_groups_inserted"], 0)
        self.assertEqual(res2["parts_inserted"], 0)
        self.assertEqual(res2["designs_inserted"], 0)
        self.assertEqual(res2["calibrations_inserted"], 0)

        conn = connect_db(self.db_path)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM images").fetchone()[0], 4)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM sample_groups").fetchone()[0], 2)
            # Check unit conversions stored in DB
            im1 = conn.execute(
                "SELECT exposure_us, stage_x_steps, z_focus_steps, sha256 FROM images WHERE filename='part001_pre.png'"
            ).fetchone()
            self.assertEqual(im1["exposure_us"], 10000)
            self.assertEqual(im1["stage_x_steps"], 400)  # 1.25 * 320
            self.assertEqual(im1["z_focus_steps"], 150)  # 0.15 * 1000
            self.assertIsNotNone(im1["sha256"])
        finally:
            conn.close()

        # Round-trip export -> compare every field
        exported = self.root / "exported_synth.csv"
        export_manifest(self.db_path, exported)
        with manifest.open(encoding="utf-8-sig", newline="") as f:
            expected_rows = list(csv.DictReader(f))
        with exported.open(encoding="utf-8-sig", newline="") as f:
            actual_rows = list(csv.DictReader(f))
        _assert_manifest_rows_equal(self, expected_rows, actual_rows)

    def test_template_manifest_roundtrip_and_idempotency(self) -> None:
        template_manifest = (
            Path(__file__).resolve().parents[2] / "dataset_template" / "manifest_v2.csv"
        )
        self.assertTrue(template_manifest.exists())

        res1 = import_manifest(self.db_path, template_manifest, verify_image_files=False)
        self.assertEqual(res1["images_inserted"], 4)
        self.assertEqual(res1["sample_groups_inserted"], 3)  # part001 paired -> 1 group; part002 -> 1; part003 -> 1

        res2 = import_manifest(self.db_path, template_manifest, verify_image_files=False)
        self.assertEqual(res2["images_inserted"], 0)
        self.assertEqual(res2["sample_groups_inserted"], 0)

        exported = self.root / "exported_template.csv"
        export_manifest(self.db_path, exported)
        with template_manifest.open(encoding="utf-8-sig", newline="") as f:
            expected_rows = list(csv.DictReader(f))
        with exported.open(encoding="utf-8-sig", newline="") as f:
            actual_rows = list(csv.DictReader(f))
        _assert_manifest_rows_equal(self, expected_rows, actual_rows)

    def test_bad_rows_report_line_numbers_and_rollback(self) -> None:
        ds = self.root / "bad_ds"
        raw = ds / "raw"
        raw.mkdir(parents=True)
        Image.new("L", (32, 24), color=100).save(raw / "wrong_size.png")

        bad_manifest = ds / "manifest_v2.csv"
        rows = [
            # Line 2: wrong dimensions + unverified ground truth
            {
                "filename": "wrong_size.png",
                "part_id": "P1",
                "design_id": "D1",
                "batch_id": "B1",
                "state": "pre",
                "role": "pre",
                "width": "64",
                "height": "48",
                "stage_x_mm": "",
                "stage_y_mm": "",
                "z_focus": "",
                "focus_score": "",
                "exposure_ms": "10.0",
                "gain": "1",
                "scale_um_per_px": "0.2854",
                "split": "train",
                "split_role": "",
                "annotation_status": "draft",
                "human_verified": "False",
                "test_ground_truth_allowed": "True",
                "paired_id": "",
                "notes": "",
            },
            # Line 3: missing image file + bad role + missing part_id
            {
                "filename": "missing.png",
                "part_id": "",
                "design_id": "D1",
                "batch_id": "B1",
                "state": "bad_state",
                "role": "invalid_role",
                "width": "64",
                "height": "48",
                "stage_x_mm": "",
                "stage_y_mm": "",
                "z_focus": "",
                "focus_score": "",
                "exposure_ms": "",
                "gain": "1",
                "scale_um_per_px": "0.2854",
                "split": "bad_split",
                "split_role": "",
                "annotation_status": "draft",
                "human_verified": "False",
                "test_ground_truth_allowed": "False",
                "paired_id": "",
                "notes": "",
            },
        ]
        with bad_manifest.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(MANIFEST_V2_COLUMNS))
            writer.writeheader()
            writer.writerows(rows)

        with self.assertRaises(ManifestImportError) as ctx:
            import_manifest(self.db_path, bad_manifest, verify_image_files=True)

        errs = ctx.exception.errors
        lines_seen = {e.line for e in errs}
        self.assertEqual(lines_seen, {2, 3})
        fields_on_2 = {e.field for e in errs if e.line == 2}
        self.assertIn("width/height", fields_on_2)
        self.assertIn("test_ground_truth_allowed", fields_on_2)
        fields_on_3 = {e.field for e in errs if e.line == 3}
        self.assertIn("part_id", fields_on_3)
        self.assertIn("role", fields_on_3)
        self.assertIn("state", fields_on_3)
        self.assertIn("exposure_ms", fields_on_3)
        self.assertIn("filename", fields_on_3)

        # Ensure nothing was committed on validation failure
        conn = connect_db(self.db_path)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM images").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM parts").fetchone()[0], 0)
        finally:
            conn.close()


class TestQueries(unittest.TestCase):
    """Test the two required query functions."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmpdir.name)
        self.db_path = self.root / "query_test.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_sample_group_completeness_and_batch_counts(self) -> None:
        conn = connect_db(self.db_path)
        try:
            cal_id = conn.execute(
                "SELECT calibration_id FROM calibrations WHERE is_current = 1"
            ).fetchone()[0]
            with conn:
                conn.execute("INSERT INTO designs (design_id) VALUES ('D_A')")
                conn.execute("INSERT INTO parts (part_id, design_id, batch_id) VALUES ('P1', 'D_A', 'BATCH_1')")
                conn.execute("INSERT INTO parts (part_id, design_id, batch_id) VALUES ('P2', 'D_A', 'BATCH_1')")
                conn.execute("INSERT INTO parts (part_id, design_id, batch_id) VALUES ('P3', 'D_A', 'BATCH_2')")

                # Group 1 (P1): complete (pre + post + recheck)
                g1 = conn.execute(
                    "INSERT INTO sample_groups (part_id, is_golden, state) VALUES ('P1', 0, 'qualified')"
                ).lastrowid
                g1_pre = conn.execute(
                    """
                    INSERT INTO images (sample_group_id, filename, rel_path, role, state, width, height, exposure_us, calibration_id)
                    VALUES (?, 'g1_pre.png', 'raw/g1_pre.png', 'pre', 'undeveloped', 64, 48, 10000, ?)
                    """,
                    (g1, cal_id),
                ).lastrowid
                g1_post = conn.execute(
                    """
                    INSERT INTO images (sample_group_id, filename, rel_path, role, state, width, height, exposure_us, calibration_id)
                    VALUES (?, 'g1_post.png', 'raw/g1_post.png', 'post', 'qualified', 64, 48, 10000, ?)
                    """,
                    (g1, cal_id),
                ).lastrowid
                ann_id = conn.execute(
                    "INSERT INTO annotations (image_id, source, status, created_at) VALUES (?, 'human', 'verified', '2026-11-28T14:00:00+08:00')",
                    (g1_pre,),
                ).lastrowid
                inst_id = conn.execute(
                    "INSERT INTO instances (annotation_id, blob_no, label, centroid_x_px, centroid_y_px, area_px) VALUES (?, 'B01', 'uncured_target', 10, 10, 50)",
                    (ann_id,),
                ).lastrowid
                run_id = conn.execute(
                    "INSERT INTO spray_runs (sample_group_id, round_no, started_at) VALUES (?, 1, '2026-11-28T14:01:00+08:00')",
                    (g1,),
                ).lastrowid
                rec_id = conn.execute(
                    "INSERT INTO spray_records (spray_run_id, instance_id, blob_no, flow_gear, duration_s, executed_at) VALUES (?, ?, 'B01', 1, 1.0, '2026-11-28T14:01:05+08:00')",
                    (run_id, inst_id),
                ).lastrowid
                conn.execute(
                    """
                    INSERT INTO rechecks (
                        spray_record_id, instance_id, recheck_image_id,
                        area_before_px, area_after_px, removal_rate_pct, threshold_pct,
                        rate_pass, golden_pass, verdict, next_action, checked_at
                    ) VALUES (?, ?, ?, 50, 2, 96.0, 90.0, 1, 1, 'pass', 'none', '2026-11-28T14:02:00+08:00')
                    """,
                    (rec_id, inst_id, g1_post),
                )

                # Group 2 (P1 second group): has pre only -> missing post_image and recheck
                g2 = conn.execute(
                    "INSERT INTO sample_groups (part_id, is_golden, state) VALUES ('P1', 0, 'undeveloped')"
                ).lastrowid
                conn.execute(
                    """
                    INSERT INTO images (sample_group_id, filename, rel_path, role, state, width, height, exposure_us, calibration_id)
                    VALUES (?, 'g2_pre.png', 'raw/g2_pre.png', 'pre', 'undeveloped', 64, 48, 10000, ?)
                    """,
                    (g2, cal_id),
                )

                # Group 3 (P2): has post only -> missing pre_image and recheck
                g3 = conn.execute(
                    "INSERT INTO sample_groups (part_id, is_golden, state) VALUES ('P2', 0, 'partial')"
                ).lastrowid
                conn.execute(
                    """
                    INSERT INTO images (sample_group_id, filename, rel_path, role, state, width, height, exposure_us, calibration_id)
                    VALUES (?, 'g3_post.png', 'raw/g3_post.png', 'post', 'partial', 64, 48, 10000, ?)
                    """,
                    (g3, cal_id),
                )

                # Group 4 (P3): has pre + post, missing recheck
                g4 = conn.execute(
                    "INSERT INTO sample_groups (part_id, is_golden, state) VALUES ('P3', 0, 'partial')"
                ).lastrowid
                conn.execute(
                    """
                    INSERT INTO images (sample_group_id, filename, rel_path, role, state, width, height, exposure_us, calibration_id)
                    VALUES (?, 'g4_pre.png', 'raw/g4_pre.png', 'pre', 'undeveloped', 64, 48, 10000, ?)
                    """,
                    (g4, cal_id),
                )
                conn.execute(
                    """
                    INSERT INTO images (sample_group_id, filename, rel_path, role, state, width, height, exposure_us, calibration_id)
                    VALUES (?, 'g4_post.png', 'raw/g4_post.png', 'post', 'partial', 64, 48, 10000, ?)
                    """,
                    (g4, cal_id),
                )
        finally:
            conn.close()

        # Query (a) only_incomplete=True should return g2, g3, g4 (exclude complete g1)
        incomplete = check_sample_group_completeness(self.db_path, only_incomplete=True)
        self.assertEqual([r["sample_group_id"] for r in incomplete], [g2, g3, g4])
        self.assertEqual(incomplete[0]["missing"], ["post_image", "recheck"])
        self.assertEqual(incomplete[1]["missing"], ["pre_image", "recheck"])
        self.assertEqual(incomplete[2]["missing"], ["recheck"])

        all_groups = check_sample_group_completeness(self.db_path, only_incomplete=False)
        self.assertEqual(len(all_groups), 4)
        self.assertTrue(all_groups[0]["is_complete"])

        # Query (b) parts and group counts by batch
        by_batch = list_parts_and_group_counts_by_batch(self.db_path)
        self.assertEqual(
            [(r["batch_id"], r["part_id"], r["sample_group_count"], r["image_count"]) for r in by_batch],
            [
                ("BATCH_1", "P1", 2, 3),
                ("BATCH_1", "P2", 1, 1),
                ("BATCH_2", "P3", 1, 2),
            ],
        )

        only_b1 = list_parts_and_group_counts_by_batch(self.db_path, batch_id="BATCH_1")
        self.assertEqual([r["part_id"] for r in only_b1], ["P1", "P2"])

    def test_cli_and_parameterized_state_and_z_unit(self) -> None:
        """Verify CLI entrypoint and parameterized state_map=None / z_focus_unit='steps'."""
        cli_db = self.root / "cli_mcv.db"
        self.assertEqual(db_cli_main(["--db", str(cli_db), "init"]), 0)

        template_manifest = (
            Path(__file__).resolve().parents[2] / "dataset_template" / "manifest_v2.csv"
        )
        self.assertEqual(
            db_cli_main(["--db", str(cli_db), "import", str(template_manifest), "--no-verify-images"]),
            0,
        )
        exported_cli = self.root / "cli_exported.csv"
        self.assertEqual(
            db_cli_main(["--db", str(cli_db), "export", str(exported_cli)]),
            0,
        )
        self.assertTrue(exported_cli.exists())
        self.assertEqual(db_cli_main(["--db", str(cli_db), "query-completeness"]), 0)
        self.assertEqual(db_cli_main(["--db", str(cli_db), "query-batches"]), 0)

        # Test z_focus_unit='steps' and state_map=None (DDL state strings directly)
        steps_db = self.root / "steps_mcv.db"
        init_db(steps_db)
        steps_csv = self.root / "steps_manifest.csv"
        with steps_csv.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(MANIFEST_V2_COLUMNS))
            writer.writeheader()
            writer.writerow({
                "filename": "s1.png",
                "part_id": "PS1",
                "design_id": "DS1",
                "batch_id": "BS1",
                "state": "undeveloped",
                "role": "pre",
                "width": "64",
                "height": "48",
                "stage_x_mm": "1.0",
                "stage_y_mm": "2.0",
                "z_focus": "250",
                "focus_score": "0.9",
                "exposure_ms": "10.0",
                "gain": "4",
                "scale_um_per_px": "0.2854",
                "split": "train",
                "split_role": "",
                "annotation_status": "none",
                "human_verified": "False",
                "test_ground_truth_allowed": "False",
                "paired_id": "",
                "notes": "",
            })
        import_manifest(
            steps_db, steps_csv, verify_image_files=False,
            state_map=None, z_focus_unit="steps",
        )
        steps_out = self.root / "steps_out.csv"
        export_manifest(steps_db, steps_out, state_map=None, z_focus_unit="steps")
        with steps_csv.open(encoding="utf-8-sig", newline="") as f:
            exp = list(csv.DictReader(f))
        with steps_out.open(encoding="utf-8-sig", newline="") as f:
            act = list(csv.DictReader(f))
        _assert_manifest_rows_equal(self, exp, act)


if __name__ == "__main__":
    unittest.main()
