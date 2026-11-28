"""位置账本：缺失/损坏/失败后都按未知处理；只累加固件确认走完的行。"""

import json
import tempfile
import unittest
from pathlib import Path

from microcleaning.control_system.planning.stage2_position import (
    PositionLifecycleError,
    begin_motion,
    load_position,
    mark_unknown,
    record_completed,
    record_not_started,
    set_zero,
)


class Stage2PositionTests(unittest.TestCase):
    def setUp(self):
        self._folder = tempfile.TemporaryDirectory()
        self.path = Path(self._folder.name) / "stage2" / "position.json"

    def tearDown(self):
        self._folder.cleanup()

    def test_missing_ledger_is_unknown(self):
        position = load_position(self.path)
        self.assertFalse(position.known)
        self.assertIsNone(position.xy())

    def test_zero_then_accumulate_signed_steps(self):
        set_zero(self.path, run_id="zero")
        record_completed(self.path, ("MOVEXY 640 FWD 320 REV", "MOVEXY 100 REV 0 FWD"), run_id="run1")
        self.assertEqual((540, -320), load_position(self.path).xy())

    def test_failure_marks_unknown_and_unknown_never_accumulates(self):
        set_zero(self.path)
        mark_unknown(self.path, run_id="run2", reason="TIMEOUT")
        self.assertIsNone(load_position(self.path).xy())
        record_completed(self.path, ("MOVEXY 10 FWD 0 FWD",), run_id="run3")
        self.assertIsNone(load_position(self.path).xy())

    def test_corrupt_ledger_is_unknown(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{not json", encoding="utf-8")
        self.assertFalse(load_position(self.path).known)
        self.path.write_text('{"format": "stage2-position-v0", "known": true, "x_steps": "1"}', encoding="utf-8")
        self.assertFalse(load_position(self.path).known)


    def test_legacy_file_keeps_xy_reference_and_z_unknown(self):
        zero = set_zero(self.path).to_dict()
        zero.pop("z_steps")
        self.path.write_text(json.dumps(zero), encoding="utf-8")
        legacy = load_position(self.path)
        self.assertEqual(legacy.xy(), (0, 0))
        self.assertIsNone(legacy.z_steps)
        lines = ("MOVEXY 10 FWD 0 FWD",)
        moving = begin_motion(self.path, lines, run_id="xy", motion_id="xy")
        self.assertNotIn("before_z_steps", moving.pending_motion)
        completed = record_completed(self.path, lines, run_id="xy", motion_id="xy")
        self.assertEqual(completed.xy(), (10, 0))
        self.assertIsNone(completed.z_steps)

    def test_xy_only_reference_never_certifies_z_lowest_point(self):
        self.assertEqual(set_zero(self.path).z_steps, 0)
        xy_only = set_zero(self.path, include_z=False)
        self.assertEqual(xy_only.xy(), (0, 0))
        self.assertIsNone(load_position(self.path).z_steps)

    def test_corrupt_z_field_invalidates_reference(self):
        zero = set_zero(self.path).to_dict()
        for invalid in (True, "10", 10.0, -1, 20001):
            with self.subTest(z_steps=invalid):
                self.path.write_text(json.dumps(dict(zero, z_steps=invalid)), encoding="utf-8")
                ledger = load_position(self.path)
                self.assertIsNone(ledger.xy())
                self.assertIsNone(ledger.z_steps)

    def test_z_motion_is_unknown_until_exact_completion_and_xy_preserves_z(self):
        set_zero(self.path)
        for run_id, lines, expected_z in (
                ("up", ("PULSEZ 20000 UP",), 20000),
                ("xy", ("MOVEXY 10 FWD 0 FWD",), 20000),
                ("down", ("PULSEZ 20000 DOWN",), 0),
        ):
            previous = load_position(self.path)
            begin_motion(self.path, lines, run_id=run_id, motion_id=run_id,
                         expected_before=previous.xy(), expected_z_before=previous.z_steps)
            moving = load_position(self.path)
            self.assertIsNone(moving.xy())
            self.assertIsNone(moving.z_steps)
            self.assertEqual(moving.pending_motion["expected_z_steps"], expected_z)
            completed = record_completed(self.path, lines, run_id=run_id, motion_id=run_id)
            self.assertEqual(completed.z_steps, expected_z)
            self.assertIsNone(completed.pending_motion)
        self.assertEqual(load_position(self.path).xy(), (10, 0))

    def test_z_no_start_restores_reference_and_uncertain_motion_cannot_restore(self):
        set_zero(self.path)
        command = ("PULSEZ 10 UP",)
        begin_motion(self.path, command, run_id="r1", motion_id="m1")
        self.assertEqual(record_not_started(self.path, run_id="r1", motion_id="m1").z_steps, 0)
        begin_motion(self.path, command, run_id="r2", motion_id="m2")
        mark_unknown(self.path, run_id="r2", reason="STOP")
        with self.assertRaises(PositionLifecycleError):
            record_not_started(self.path, run_id="r2", motion_id="m2")
        self.assertIsNone(load_position(self.path).z_steps)

    def test_z_requires_valid_bounds_single_command_and_matching_pending(self):
        set_zero(self.path)
        command = ("PULSEZ 10 UP",)
        with self.assertRaisesRegex(PositionLifecycleError, "POSITION_PENDING_MISSING"):
            record_completed(self.path, command, run_id="r")
        with self.assertRaisesRegex(PositionLifecycleError, "Z_RANGE"):
            begin_motion(self.path, ("PULSEZ 10 DOWN",), run_id="r", motion_id="m")
        with self.assertRaisesRegex(PositionLifecycleError, "POSITION_Z_MOTION_SINGLE_LINE_REQUIRED"):
            begin_motion(self.path, (*command, "MOVEXY 10 FWD 0 FWD"), run_id="r", motion_id="m")
        begin_motion(self.path, command, run_id="r", motion_id="m")
        with self.assertRaisesRegex(PositionLifecycleError, "POSITION_COMPLETION_MISMATCH"):
            record_completed(self.path, ("PULSEZ 11 UP",), run_id="r", motion_id="m")
        with self.assertRaisesRegex(PositionLifecycleError, "POSITION_COMPLETION_MISMATCH"):
            record_completed(self.path, command, run_id="r")
        self.assertIsNone(load_position(self.path).z_steps)


if __name__ == "__main__":
    unittest.main()
