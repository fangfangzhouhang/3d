"""Persistent arm sessions through the real bridge/controller and mock board.

Only the session clock is injected. Device workers and pulse accounting are
the production implementation; no test waits for the 15-second idle timeout.
"""

import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from demo.web_bridge import Bridge, IntentError, VERSION
from microcleaning.control_system.planning.stage2_position import mark_unknown


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class ArmSessionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        config = self.root / "config.json"
        config.write_text(json.dumps({"pin": None}), encoding="utf-8")
        self.clock = FakeClock()
        self.bridge = Bridge(self.root / "runs", timeout=.35, tick=.01,
            config_path=config, arm_clock=self.clock)
        self.addCleanup(self.bridge.close)
        self.bridge.sink.set_zero(confirmed=True, include_z=True)
        # These tests exercise the session and execution chain, with an explicit
        # synthetic human decision. Confirmation transport has its own suite.
        self.bridge.controller._confirm = lambda request, plan: True

    def send(self, action, args=None):
        return self.bridge.submit(dict(protocol=VERSION, request_id=str(uuid4()),
            intent=action, args={} if args is None else args))

    def idle(self):
        with self.bridge.changed:
            ready = self.bridge.changed.wait_for(lambda: not self.bridge.worker_busy, timeout=5)
            self.assertTrue(ready, "mock worker did not complete")
            return self.bridge.snapshot()

    def session(self):
        self.send("arm", {"mode": "session"})

    def assert_cleared(self, state=None):
        state = state or self.bridge.snapshot()
        self.assertIs(state["armed"], False)
        self.assertIsNone(state["arm_mode"])
        self.assertIsNone(state["arm_idle_remaining_s"])

    def assert_reason(self, reason):
        entries = [row["message"] for row in self.bridge.snapshot()["logs"]
            if row["message"].startswith("持续武装已解除：")]
        self.assertTrue(any(reason in message for message in entries), entries)

    def test_session_runs_two_xy_jogs_without_rearm(self):
        self.session()
        for count in (1, 2):
            self.send("jog", {"dx": 1, "dy": -1, "steps": 32})
            state = self.idle()
            self.assertEqual(self.bridge.sink.last_result.status, "sent")
            self.assertIs(state["armed"], True)
            self.assertEqual(state["arm_mode"], "session")
            self.assertEqual((state["position"]["x_steps"], state["position"]["y_steps"]),
                (32 * count, -32 * count))
        self.assertEqual(self.bridge.serial.writes.count(b"MOVEXY 32 FWD 32 REV\r\n"), 2)

    def test_session_runs_two_z_jogs_without_rearm(self):
        self.session()
        for count in (1, 2):
            self.send("jog", {"direction": "UP", "steps": 10})
            state = self.idle()
            self.assertEqual(self.bridge.sink.last_result.status, "sent")
            self.assertEqual(state["position"]["z_steps"], 10 * count)
            self.assertEqual(state["arm_mode"], "session")
            self.assertIs(state["armed"], True)
        self.assertEqual(self.bridge.serial.writes.count(b"PULSEZ 10 UP\r\n"), 2)

    def test_once_mode_keeps_both_legacy_consumption_paths(self):
        for args in ({"dx": 1, "dy": 0, "steps": 32}, {"direction": "UP", "steps": 10}):
            with self.subTest(args=args):
                self.send("arm")
                armed = self.bridge.snapshot()
                self.assertEqual(armed["arm_mode"], "once")
                self.assertIsNone(armed["arm_idle_remaining_s"])
                self.send("jog", args)
                self.assert_cleared(self.idle())
                before = list(self.bridge.serial.writes)
                if "direction" in args:
                    with self.assertRaises(IntentError) as error:
                        self.send("jog", args)
                    self.assertEqual(error.exception.code, "JOG_NOT_ARMED")
                else:
                    # Preserve the original XY async result contract.
                    self.send("jog", args)
                    self.idle()
                    self.assertEqual(self.bridge.sink.last_result.reason_codes, ("JOG_NOT_ARMED",))
                self.assertEqual(self.bridge.serial.writes, before)

    def test_omitted_arm_args_still_arms_once(self):
        self.bridge.submit(dict(protocol=VERSION, request_id=str(uuid4()), intent="arm"))
        self.assertEqual(self.bridge.snapshot()["arm_mode"], "once")

    def test_idle_boundary_floor_and_snapshot_expiry(self):
        self.session()
        initial = self.bridge.snapshot()
        self.assertIs(type(initial["arm_idle_remaining_s"]), int)
        self.assertEqual(initial["arm_idle_remaining_s"], 15)
        self.clock.advance(14)
        state = self.bridge.snapshot()
        self.assertIs(state["armed"], True)
        self.assertEqual(state["arm_idle_remaining_s"], 1)
        self.clock.advance(.8)
        state = self.bridge.snapshot()
        self.assertIs(state["armed"], True)
        self.assertEqual(state["arm_idle_remaining_s"], 0)
        self.clock.advance(.2)
        self.assert_cleared()
        self.assert_reason("ARM_IDLE_TIMEOUT")
        with self.assertRaises(IntentError) as error:
            self.send("jog", {"direction": "UP", "steps": 10})
        self.assertEqual(error.exception.code, "JOG_NOT_ARMED")

    def test_expiry_is_checked_before_intent_without_snapshot(self):
        self.session()
        self.clock.advance(15)
        with self.assertRaises(IntentError) as error:
            self.send("jog", {"direction": "UP", "steps": 10})
        self.assertEqual(error.exception.code, "JOG_NOT_ARMED")
        self.assert_cleared()
        self.assertEqual(self.bridge.serial.writes, [])

    def test_xy_jog_returns_timeout_rejection_to_the_request(self):
        for snapshot_first in (False, True):
            with self.subTest(snapshot_first=snapshot_first):
                self.session()
                self.clock.advance(15)
                if snapshot_first:
                    self.assert_cleared()
                with self.assertRaises(IntentError) as error:
                    self.send("jog", {"dx": 1, "dy": 0, "steps": 32})
                self.assertEqual(error.exception.code, "JOG_NOT_ARMED")
                self.assert_cleared()
                self.assertFalse(self.bridge.worker_busy)
                self.assertEqual(self.bridge.serial.writes, [])

    def test_unrelated_worker_failure_preserves_legacy_one_shot_arm(self):
        self.send("camera.open")
        self.send("arm")
        with patch.object(self.bridge, "_detect", side_effect=RuntimeError("unrelated failure")):
            self.send("detect")
            self.assertEqual(self.idle()["arm_mode"], "once")

    def test_jog_start_refreshes_idle_clock_for_xy_and_z(self):
        for args in ({"dx": 1, "dy": 0, "steps": 32}, {"direction": "UP", "steps": 10}):
            with self.subTest(args=args):
                self.session()
                self.clock.advance(10)
                self.send("jog", args)
                self.idle()
                self.clock.advance(10)
                state = self.bridge.snapshot()
                self.assertIs(state["armed"], True)
                self.assertEqual(state["arm_idle_remaining_s"], 5)

    def test_duplicate_arm_does_not_refresh_expired_session(self):
        payload = dict(protocol=VERSION, request_id=str(uuid4()), intent="arm", args={"mode": "session"})
        self.bridge.submit(payload)
        self.clock.advance(15)
        self.assertTrue(self.bridge.submit(payload)["duplicate"])
        self.assert_cleared()
        self.assert_reason("ARM_IDLE_TIMEOUT")

    def test_unrelated_and_invalid_intents_do_not_refresh_idle_clock(self):
        self.session()
        self.clock.advance(10)
        self.send("light", {"enabled": False})
        with self.assertRaises(IntentError):
            self.send("arm", {"mode": "once"})
        self.clock.advance(5)
        self.assert_cleared()

    def test_countdown_snapshot_publishes_revision_for_existing_sse(self):
        self.session()
        first = self.bridge.snapshot()
        self.assertEqual(self.bridge.snapshot()["revision"], first["revision"])
        self.clock.advance(1)
        second = self.bridge.snapshot()
        self.assertGreater(second["revision"], first["revision"])
        self.assertEqual(second["arm_idle_remaining_s"], 14)

    def test_stop_disarm_and_reset_each_clear_and_log(self):
        for action in ("disarm", "reset", "stop"):
            with self.subTest(action=action):
                self.session()
                self.send(action)
                self.assert_cleared()
                self.assert_reason(action.upper())

    def test_stopped_state_clears_session_on_snapshot(self):
        self.session()
        with self.bridge.lock:
            self.bridge.state["stopped"] = True
        self.assert_cleared()
        self.assert_reason("STOPPED")

    def test_z_range_and_both_firmware_caps_clear_and_log(self):
        for args, reason in (
            ({"direction": "DOWN", "steps": 10}, "Z_RANGE"),
            ({"direction": "UP", "steps": 20001}, "JOG_STEPS_OVER_FIRMWARE_CAP"),
            ({"dx": 1, "dy": 0, "steps": 20001}, "JOG_STEPS_OVER_FIRMWARE_CAP"),
        ):
            with self.subTest(args=args):
                self.session()
                if "direction" in args:
                    with self.assertRaises(IntentError) as error:
                        self.send("jog", args)
                    self.assertEqual(error.exception.code, reason)
                else:
                    self.send("jog", args)
                    self.idle()
                    self.assertEqual(self.bridge.sink.last_result.reason_codes, (reason,))
                self.assert_cleared()
                self.assert_reason(reason)
        self.assertEqual(self.bridge.serial.writes, [])

    def test_invalid_jog_arguments_clear_session(self):
        for args in ({"direction": "UP", "steps": 0}, {"dx": 0, "dy": 0, "steps": 10}):
            with self.subTest(args=args):
                self.session()
                with self.assertRaises(IntentError) as error:
                    self.send("jog", args)
                self.assertEqual(error.exception.code, "INVALID_JOG")
                self.assert_cleared()
                self.assert_reason("INVALID_JOG")

    def test_execution_failure_clears_and_logs_original_reason(self):
        self.bridge.serial.z_short = True
        self.session()
        self.send("jog", {"direction": "UP", "steps": 100})
        state = self.idle()
        result = self.bridge.sink.last_result
        self.assertEqual(result.status, "failed")
        self.assert_cleared(state)
        self.assertFalse(state["position"]["known"])
        self.assert_reason(result.reason_codes[0])

    def test_outer_worker_exception_clears_session(self):
        self.session()
        with patch.object(self.bridge.sink, "jog", side_effect=RuntimeError("worker test failure")):
            self.send("jog", {"dx": 1, "dy": 0, "steps": 32})
            self.assert_cleared(self.idle())
        self.assert_reason("WORKER_EXECUTION_ERROR: worker test failure")

    def test_position_becoming_unknown_clears_session(self):
        self.session()
        mark_unknown(self.bridge.position_path, run_id="test", reason="external reference lost")
        self.assert_cleared()
        self.assert_reason("POSITION_UNKNOWN")

    def test_busy_snapshot_uses_cache_and_explicit_disarm_is_immediate(self):
        self.session()
        entered, release = threading.Event(), threading.Event()
        def hold_worker(intent):
            entered.set()
            self.assertTrue(release.wait(3))
            return False
        with patch.object(self.bridge.sink, "jog", side_effect=hold_worker), \
                patch.object(self.bridge.sink, "position", wraps=self.bridge.sink.position) as reads:
            self.send("jog", {"dx": 1, "dy": 0, "steps": 32})
            try:
                self.assertTrue(entered.wait(1))
                reads.reset_mock()
                self.assertEqual(self.bridge.snapshot()["arm_mode"], "session")
                reads.assert_not_called()
                with self.assertRaises(IntentError) as error:
                    self.send("disarm")
                self.assertEqual(error.exception.code, "BUSY")
                self.assert_cleared()
                reads.assert_not_called()
            finally:
                release.set()
                self.idle()
        self.assert_reason("DISARM")

    def test_busy_reset_clears_before_existing_busy_rejection(self):
        self.session()
        entered, release = threading.Event(), threading.Event()
        def hold_worker(intent):
            entered.set()
            release.wait(3)
            return False
        with patch.object(self.bridge.sink, "jog", side_effect=hold_worker):
            self.send("jog", {"dx": 1, "dy": 0, "steps": 32})
            try:
                self.assertTrue(entered.wait(1))
                with self.assertRaises(IntentError) as error:
                    self.send("reset")
                self.assertEqual(error.exception.code, "BUSY")
                self.assert_cleared()
            finally:
                release.set()
                self.idle()
        self.assert_reason("RESET")

    def test_arm_rejects_all_noncontract_arguments(self):
        for args in (None, [], False, "session", {"mode": "once"}, {"mode": True},
                {"mode": "session", "extra": 1}, {"extra": 1}):
            with self.subTest(args=args), self.assertRaises(IntentError) as error:
                self.bridge.submit(dict(protocol=VERSION, request_id=str(uuid4()), intent="arm", args=args))
            self.assertEqual(error.exception.code, "INVALID_ARGS")
            self.assert_cleared()

    def test_position_precondition_and_unarmed_state_types(self):
        mark_unknown(self.bridge.position_path, run_id="test", reason="test")
        with self.assertRaises(IntentError) as error:
            self.session()
        self.assertEqual(error.exception.code, "POSITION_UNKNOWN")
        state = self.bridge.snapshot()
        self.assert_cleared(state)
        self.assertIs(type(state["armed"]), bool)

    def test_session_does_not_cross_adjustment_controllers(self):
        self.session()
        self.send("adjust.enter")
        self.assertIsNone(self.bridge.controller.arm_mode)
        self.assert_cleared()
        self.session()
        active = self.bridge.adjust_controller
        self.assertEqual(active.arm_mode, "session")
        self.send("adjust.exit")
        self.assert_cleared()
        self.assertIsNone(active.arm_mode)
        self.assertIsNone(self.bridge.adjust_controller)
