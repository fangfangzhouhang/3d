"""Delta 9.1: unequal per-axis counts through the existing safe jog path.

All motion uses the scripted MockF103Serial fixture. These checks do not
represent physical motion, calibration acceptance, or cleaning effectiveness.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from demo import motion_mode
from demo.closed_loop_fixture import MockF103Serial, MockFrames
from demo.jog_panel import ControllerJogSink, JogIntent, plan_display_lines
from demo.manual_jog import JogController
from microcleaning.control_system.planning import stage2_position as ledger


class JogAxesDelta91Tests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.position_path = self.root / "position.json"
        self.calibration = self.root / "mm_per_px.json"
        self.calibration.write_text(json.dumps({
            "mm_per_px_x": .0187,
            "mm_per_px_y": .0181,
            "warnings": [],
            "feeds_action_request": False,
        }), encoding="utf-8")
        self.frames = MockFrames()
        self.raw = MockF103Serial(self.frames)
        self.confirm = Mock(return_value=True)
        self.controller = self.make_controller()

    def make_controller(self, **overrides):
        options = dict(
            stage2_calibration=self.calibration,
            position_path=self.position_path,
            output_root=self.root / "runs",
            serial_timeout=.08,
            serial_factory=self.raw.factory,
            confirm=self.confirm,
        )
        options.update(overrides)
        return JogController(**options)

    def zero(self):
        self.controller.set_zero(confirmed=True)

    def assert_no_serial(self):
        self.assertEqual(0, self.raw.opens)
        self.assertEqual([], self.raw.writes)

    def test_unequal_reverse_axes_use_one_confirmed_movexy_and_exact_ledger(self):
        self.zero()
        intent = JogIntent(-1, -1, 128, axis_steps=(128, 96))
        self.assertTrue(self.controller.arm())
        with self.subTest("single dispatch"):
            result = self.controller.jog(*intent.dirs(), intent.steps, axis_steps=intent.axis_steps)

        self.assertEqual("sent", result.status, result.message)
        self.assertEqual((-128, -96), ledger.load_position(self.position_path).xy())
        movexy = [line for line in self.raw.writes if line.startswith(b"MOVEXY ")]
        self.assertEqual([b"MOVEXY 128 REV 96 REV\r\n"], movexy)
        self.assertEqual(1, self.raw.opens)
        self.assertEqual(1, self.raw.close_count)
        self.confirm.assert_called_once()
        request, plan = self.confirm.call_args.args
        self.assertEqual(("MOVEXY 128 REV 96 REV",), request.lines)
        display = plan_display_lines(request, plan)
        self.assertEqual("X 轴反向 128 步（≈0.40 mm）", display[0])
        self.assertEqual("Y 轴反向 96 步（≈0.30 mm）", display[1])

        # The successful attempt consumed the one-shot arm; it cannot silently
        # repeat with the same confirmation callback or another serial write.
        second = self.controller.jog("REV", "REV", 128, axis_steps=(128, 96))
        self.assertEqual("denied", second.status)
        self.assertIn("JOG_NOT_ARMED", second.reason_codes)
        self.confirm.assert_called_once()
        self.assertEqual(1, len([line for line in self.raw.writes if line.startswith(b"MOVEXY ")]))

    def test_cancelled_confirmation_keeps_ledger_and_never_opens_serial(self):
        self.zero()
        before = self.position_path.read_bytes()
        self.confirm.return_value = False
        self.assertTrue(self.controller.arm())

        result = self.controller.jog("REV", "REV", 128, axis_steps=(128, 96))

        self.assertEqual("declined", result.status)
        self.assertEqual("human_declined", result.motion.status)
        self.confirm.assert_called_once()
        self.assert_no_serial()
        self.assertEqual(before, self.position_path.read_bytes())
        self.assertEqual((0, 0), ledger.load_position(self.position_path).xy())
        self.assertFalse(self.controller.armed)

    def test_missing_confirmation_callback_never_self_approves_axis_steps(self):
        self.zero()
        controller = self.make_controller(confirm=None)
        self.assertTrue(controller.arm())

        result = controller.jog("REV", "REV", 128, axis_steps=(128, 96))

        self.assertEqual("denied", result.status)
        self.assertEqual("human_pending", result.motion.status)
        self.assertFalse(controller.armed)
        self.assert_no_serial()
        self.assertEqual((0, 0), ledger.load_position(self.position_path).xy())

    def test_max_axis_count_at_firmware_limit_is_valid_and_single_line(self):
        self.zero()
        self.assertTrue(self.controller.arm())

        result = self.controller.jog("REV", "REV", 20000, axis_steps=(20000, 19999))

        self.assertEqual("sent", result.status, result.message)
        self.assertEqual((-20000, -19999), ledger.load_position(self.position_path).xy())
        self.assertEqual([b"MOVEXY 20000 REV 19999 REV\r\n"],
                         [line for line in self.raw.writes if line.startswith(b"MOVEXY ")])
        self.assertEqual(1, self.raw.opens)
        self.confirm.assert_called_once()

    def test_any_axis_over_firmware_limit_is_rejected_without_confirmation(self):
        self.zero()
        before = self.position_path.read_bytes()
        self.assertTrue(self.controller.arm())

        result = self.controller.jog("REV", "REV", 20001, axis_steps=(20001, 20000))

        self.assertEqual("denied", result.status)
        self.assertEqual(("JOG_STEPS_OVER_FIRMWARE_CAP",), result.reason_codes)
        self.assertFalse(self.controller.armed)
        self.confirm.assert_not_called()
        self.assert_no_serial()
        self.assertEqual(before, self.position_path.read_bytes())

    def test_invalid_axis_steps_consume_arm_without_confirmation_or_serial(self):
        self.zero()
        invalid = (
            (True, 96),       # bool is not an integer count
            (128, 96.0),      # float is not an integer count
            (-1, 128),        # negative count
            (127, 96),        # maximum does not equal the legacy steps value
            (128, 0),         # nonzero direction requires a positive count
            (128, 96, 0),     # must contain exactly two counts
            [128, 96],        # public contract is an immutable pair
        )
        before = self.position_path.read_bytes()

        for axis_steps in invalid:
            with self.subTest(axis_steps=axis_steps):
                self.assertTrue(self.controller.arm())
                result = self.controller.jog("REV", "REV", 128, axis_steps=axis_steps)
                self.assertEqual("denied", result.status)
                self.assertEqual(("JOG_INVALID_AXIS_STEPS",), result.reason_codes)
                self.assertFalse(self.controller.armed)

        self.confirm.assert_not_called()
        self.assert_no_serial()
        self.assertEqual(before, self.position_path.read_bytes())

    def test_intent_rejects_malformed_axis_pairs_before_execution(self):
        for axis_steps in ((True, 96), (128, 96.0), (-1, 128), (127, 96),
                           (128, 0), (128, 96, 0), [128, 96]):
            with self.subTest(axis_steps=axis_steps), self.assertRaises(ValueError):
                JogIntent(-1, -1, 128, axis_steps=axis_steps)

    def test_unknown_position_and_warned_calibration_remain_blocked(self):
        # Unknown position is the default when no human zero is recorded.
        self.assertTrue(self.controller.arm())
        unknown = self.controller.jog("REV", "REV", 128, axis_steps=(128, 96))
        self.assertEqual("denied", unknown.status)
        self.assertIn("POSITION_UNKNOWN", unknown.reason_codes)
        self.assertFalse(self.controller.armed)
        self.assert_no_serial()

        self.zero()
        warned = self.root / "warned.json"
        payload = json.loads(self.calibration.read_text(encoding="utf-8"))
        payload["warnings"] = ["direction not verified"]
        warned.write_text(json.dumps(payload), encoding="utf-8")
        controller = self.make_controller(stage2_calibration=warned)
        self.assertTrue(controller.arm())
        denied = controller.jog("REV", "REV", 128, axis_steps=(128, 96))
        self.assertEqual("denied", denied.status)
        self.assertIn("CALIBRATION_HAS_WARNINGS", denied.reason_codes)
        self.assertFalse(controller.armed)
        self.assert_no_serial()
        self.confirm.assert_not_called()

    def test_legacy_intent_keeps_controller_call_without_new_keyword(self):
        controller = Mock()
        controller.jog.return_value.status = "sent"
        sink = ControllerJogSink(controller)

        self.assertTrue(sink.jog(JogIntent(1, -1, 32)))

        controller.jog.assert_called_once_with("FWD", "REV", 32)

    def test_axis_intent_passes_the_new_keyword_only_when_present(self):
        controller = Mock()
        controller.jog.return_value.status = "sent"
        sink = ControllerJogSink(controller)

        self.assertTrue(sink.jog(JogIntent(-1, -1, 128, axis_steps=(128, 96))))

        controller.jog.assert_called_once_with("REV", "REV", 128, axis_steps=(128, 96))


if __name__ == "__main__":
    unittest.main()
