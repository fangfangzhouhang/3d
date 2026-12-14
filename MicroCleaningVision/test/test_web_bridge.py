"""Web transport and safety adapter tests; only synthetic devices are used."""
import http.client
import json
import secrets
import sys
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from uuid import uuid4
from demo.web_bridge import Bridge, IntentError, Server, VERSION
from power_wire_fixture import PowerLoopback, action_frames, expected_motion

F103_HANDSHAKE = [b"HELLO\r\n", b"MCV1|INFO\r\n", b"MCV1|STATUS\r\n"]

class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.pin = "".join(secrets.choice("0123456789") for _ in range(8))
        self.config = Path(self.temp.name) / "kiosk.json"
        self.config.write_text(json.dumps({"pin": None}))
        self.config.with_name("kiosk.local.json").write_text(json.dumps({"pin": self.pin}))
        self.bridge = Bridge(self.temp.name, timeout=.35, tick=.01, config_path=self.config)
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.bridge.close)

    def send(self, intent, args=None, **extra):
        return self.bridge.submit(dict(protocol=VERSION, request_id=str(uuid4()),
            intent=intent, args=args or {}, **extra))

    def wait(self, predicate, timeout=5):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            s=self.bridge.snapshot()
            if predicate(s): return s
            time.sleep(.01)
        self.fail("State did not converge: "+str(self.bridge.snapshot()))

    def idle(self):
        return self.wait(lambda s:not s["busy"])

    def answer(self, value=True):
        s=self.wait(lambda s:s["confirmation"] is not None)
        self.send("confirm",dict(id=s["confirmation"]["id"],answer=value))

    def zero(self):
        self.send("zero"); self.answer(); self.idle()

    def test_modes_rejected_before_runtime_creation(self):
        for mode in ("real","connect_only","typo"):
            with self.subTest(mode=mode), self.assertRaises(IntentError) as cm:
                Bridge(self.temp.name,mode=mode)
            self.assertEqual(cm.exception.code,"MODE_NOT_ALLOWED")

    def test_default_confirmation_deadline_is_twenty_seconds(self):
        import inspect
        self.assertEqual(inspect.signature(Bridge).parameters["timeout"].default,20)

    def test_unknown_position_requires_zero_and_arm(self):
        self.assertFalse(self.bridge.snapshot()["position"]["known"])
        with self.assertRaises(IntentError) as cm:self.send("arm")
        self.assertEqual(cm.exception.code,"POSITION_UNKNOWN")
        self.send("jog",dict(dx=1,dy=0,steps=32)); self.idle()
        self.assertFalse(self.bridge.snapshot()["position"]["known"])
        self.zero()
        self.assertTrue(self.bridge.snapshot()["position"]["known"])
        self.assertFalse(self.bridge.snapshot()["armed"])

    def test_end_to_end_diagonal_confirmation_and_one_shot_arm(self):
        self.zero(); self.send("arm")
        self.send("jog",dict(dx=1,dy=-1,steps=32)); self.answer()
        s=self.idle()
        self.assertEqual((s["position"]["x_steps"],s["position"]["y_steps"]),(32,-32))
        self.assertFalse(s["armed"])
        self.send("jog",dict(dx=1,dy=0,steps=32)); self.idle()
        self.assertEqual(self.bridge.snapshot()["position"]["x_steps"],32)

    def test_mock_z_round_trip_preserves_xy_and_rejects_range_whole(self):
        self.send("zero")
        pending = self.wait(lambda s: s["confirmation"])["confirmation"]
        self.assertIn("Z 已在最低点", "\n".join(pending["lines"]))
        self.answer()
        self.assertEqual(self.idle()["position"]["z_steps"], 0)
        with self.assertRaises(IntentError) as error:
            self.send("jog", {"direction": "UP", "steps": 10})
        self.assertEqual(error.exception.code, "JOG_NOT_ARMED")
        for args, code in (
            ({"direction": "DOWN", "steps": 10}, "Z_RANGE"),
            ({"direction": "UP", "steps": 10, "dx": 1, "dy": 0}, "INVALID_JOG"),
        ):
            self.send("arm")
            with self.assertRaises(IntentError) as error:
                self.send("jog", args)
            self.assertEqual(error.exception.code, code)
            self.assertFalse(self.bridge.snapshot()["armed"])
        self.assertEqual(self.bridge.serial.writes, [])

        self.send("arm")
        self.send("jog", {"direction": "UP", "steps": 10})
        pending = self.wait(lambda s: s["confirmation"])["confirmation"]
        self.assertIn("Z 轴上行 10 步（≈0.010 mm）", pending["lines"])
        self.assertEqual(self.bridge.serial.writes, [])
        self.answer()
        self.assertEqual(self.idle()["position"]["z_mm"], .01)
        self.assertEqual(self.bridge.serial.writes, [*F103_HANDSHAKE, b"PULSEZ 10 UP\r\n", b"READZ\r\n"])

        self.send("arm")
        with self.assertRaises(IntentError) as error:
            self.send("jog", {"direction": "UP", "steps": 20000})
        self.assertEqual(error.exception.code, "Z_RANGE")
        self.assertEqual(len(self.bridge.serial.writes), len(F103_HANDSHAKE) + 2)

        self.send("arm")
        self.send("jog", {"dx": 1, "dy": -1, "steps": 32})
        self.answer()
        position = self.idle()["position"]
        self.assertEqual((position["x_steps"], position["y_steps"], position["z_steps"]), (32, -32, 10))

        self.send("arm")
        self.send("jog", {"direction": "DOWN", "steps": 10})
        self.answer()
        position = self.idle()["position"]
        self.assertEqual((position["x_steps"], position["y_steps"], position["z_steps"]), (32, -32, 0))

    def test_stop_during_z_confirmation_blocks_late_confirm_and_xy(self):
        self.zero()
        self.send("arm")
        self.send("jog", {"direction": "UP", "steps": 10})
        pending = self.wait(lambda s: s["confirmation"])["confirmation"]
        with self.assertRaises(IntentError) as error:
            self.send("jog", {"dx": 1, "dy": 0, "steps": 10})
        self.assertEqual(error.exception.code, "BUSY")
        self.send("stop")
        position = self.idle()["position"]
        self.assertIsNone(position["z_steps"])
        self.assertIsNone(position["z_mm"])
        with self.assertRaises(IntentError) as error:
            self.send("confirm", {"id": pending["id"], "answer": True})
        self.assertEqual(error.exception.code, "CONFIRM_EXPIRED")
        self.assertEqual(self.bridge.serial.writes, [])

    def test_legacy_mock_archive_keeps_xy_reference_without_knowing_z(self):
        self.zero()
        with self.bridge.lock:
            self.bridge.manual_contexts["@platform"] = {}
            self.bridge._save_session()
        self.bridge.close()
        ledger_path = Path(self.temp.name) / "jog_position.json"
        archive_path = Path(self.temp.name) / "session_state.json"
        ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
        archive = json.loads(archive_path.read_text(encoding="utf-8"))
        ledger.pop("z_steps")
        archive["position"].pop("z_steps")
        ledger_path.write_text(json.dumps(ledger), encoding="utf-8")
        archive_path.write_text(json.dumps(archive), encoding="utf-8")
        self.bridge = Bridge(self.temp.name, timeout=.35, config_path=self.config)
        self.addCleanup(self.bridge.close)
        position = self.bridge.snapshot()["position"]
        self.assertTrue(position["known"])
        self.assertIsNone(position["z_steps"])
        self.send("arm")
        with self.assertRaises(IntentError) as error:
            self.send("jog", {"direction": "UP", "steps": 10})
        self.assertEqual(error.exception.code, "POSITION_UNKNOWN")
        self.assertFalse(self.bridge.snapshot()["armed"])
        self.assertEqual(self.bridge.serial.writes, [])

    def test_z_refuses_active_manual_adjustment(self):
        self.zero()
        self.send("adjust.enter")
        self.send("arm")
        with self.assertRaises(IntentError) as error:
            self.send("jog", {"direction": "UP", "steps": 10})
        self.assertEqual(error.exception.code, "Z_INDEPENDENT_JOG_ONLY")
        self.assertEqual(self.bridge.serial.writes, [])

    def test_timeout_and_late_reply_never_move(self):
        self.zero();self.send("arm"); self.send("jog",dict(dx=1,dy=0,steps=32))
        pending=self.wait(lambda s:s["confirmation"])["confirmation"]
        self.idle()
        with self.assertRaises(IntentError) as cm:self.send("confirm",dict(id=pending["id"],answer=True))
        self.assertEqual(cm.exception.code,"CONFIRM_EXPIRED")
        self.assertEqual(self.bridge.snapshot()["position"]["x_steps"],0)
        self.assertFalse(self.bridge.snapshot()["armed"])

    def test_confirmation_requires_exact_id_and_boolean(self):
        self.send("zero")
        p=self.wait(lambda s:s["confirmation"])["confirmation"]
        for args in (dict(id="wrong",answer=True),dict(id=p["id"],answer="true")):
            with self.assertRaises(IntentError):self.send("confirm",args)
        self.send("confirm",dict(id=p["id"],answer=False));self.idle()
        self.assertFalse(self.bridge.snapshot()["position"]["known"])

    def test_stop_cancels_confirmation_and_requires_reference(self):
        self.zero();self.send("arm");self.send("jog",dict(dx=1,dy=1,steps=320))
        p=self.wait(lambda s:s["confirmation"])["confirmation"]
        self.send("stop");s=self.idle()
        self.assertEqual(s["phase"],"stopped")
        self.assertFalse(s["position"]["known"])
        self.assertFalse(s["armed"])
        with self.assertRaises(IntentError):self.send("confirm",dict(id=p["id"],answer=True))
        with self.assertRaises(IntentError):self.send("camera.open")
        self.send("reset")
        self.assertFalse(self.bridge.snapshot()["position"]["known"])

    def test_stop_before_worker_started_cannot_resurrect_state(self):
        self.send("camera.open")
        with self.bridge.lock:
            self.send("detect")
            self.send("stop")
        self.assertEqual(self.idle()["phase"],"stopped")

    def test_steps_rejected_without_clipping_and_arm_consumed(self):
        self.zero()
        for steps in (0,-1,True,1.5,20001):
            self.send("arm")
            try:self.send("jog",dict(dx=1,dy=0,steps=steps))
            except IntentError:pass
            s=self.idle()
            self.assertFalse(s["armed"])
            self.assertEqual(s["position"]["x_steps"],0)

    def test_busy_rejects_second_operation_but_stop_remains_available(self):
        self.send("zero")
        with self.assertRaises(IntentError) as cm:self.send("detect")
        self.assertEqual(cm.exception.code,"BUSY")
        self.send("stop");self.idle()

    def test_request_id_dedup_and_reuse_mismatch(self):
        p=dict(protocol=VERSION,request_id="same",intent="camera.open",args={})
        self.assertFalse(self.bridge.submit(p)["duplicate"])
        revision=self.bridge.snapshot()["revision"]
        self.assertTrue(self.bridge.submit(p)["duplicate"])
        self.assertEqual(self.bridge.snapshot()["revision"],revision)
        p["intent"]="stop"
        with self.assertRaises(IntentError) as cm:self.bridge.submit(p)
        self.assertEqual(cm.exception.code,"REQUEST_ID_REUSED")

    def test_restart_invalidates_position_and_session(self):
        self.zero()
        prior=self.bridge.session
        self.bridge.close()
        self.bridge=Bridge(self.temp.name,timeout=.35,tick=.01,config_path=self.config)
        self.addCleanup(self.bridge.close)
        self.assertFalse(self.bridge.snapshot()["position"]["known"])
        self.assertNotEqual(prior,self.bridge.session)

    def test_workflow_uses_reviewed_targets_and_archives_mock_evidence(self):
        self.send("camera.open");self.send("detect")
        s=self.idle();self.assertEqual(s["phase"],"review")
        self.assertGreater(len(s["targets"]),1)
        excluded=s["targets"][0]["id"]
        self.send("target.review",dict(id=excluded,approved=False))
        self.send("clean");self.answer();s=self.idle()
        self.assertEqual(s["phase"],"recheck_decision")
        self.assertIsNone(s["report"])
        self.assertFalse(list(Path(self.temp.name).glob("report_*.json")))
        self.send("recheck.finish");s=self.bridge.snapshot()
        self.assertEqual(s["phase"],"done")
        self.assertEqual(s["report"]["processed"],len(s["targets"])-1)
        self.assertGreater(s["report"]["residual"],0)
        self.assertFalse(s["report"]["physical_effect_verified"])
        self.assertTrue(list(Path(self.temp.name).glob("report_*.json")))
        self.assertFalse(next(t for t in s["targets"] if t["id"]==excluded)["cleaned"])

    def test_cancel_clean_keeps_review_and_does_not_archive(self):
        self.send("camera.open");self.send("detect");self.idle()
        self.send("clean");self.answer(False)
        self.assertEqual(self.idle()["phase"],"review")
        self.assertFalse(list(Path(self.temp.name).glob("report_*.json")))

    def test_stop_during_cleaning_does_not_archive_or_restart_pump(self):
        self.bridge.tick=.15
        self.send("camera.open");self.send("detect");self.idle()
        self.send("clean");self.answer()
        self.wait(lambda s:s["phase"]=="cleaning")
        self.send("stop");s=self.idle()
        self.assertEqual(s["phase"],"stopped")
        self.assertFalse(s["pump"])
        self.assertIsNone(s["report"])

    def test_phase_validation_and_strict_review_boolean(self):
        with self.assertRaises(IntentError):self.send("detect")
        self.send("camera.open");self.send("detect");s=self.idle()
        with self.assertRaises(IntentError):self.send("camera.open")
        with self.assertRaises(IntentError):self.send("target.review",dict(id=s["targets"][0]["id"],approved=1))

    def test_jog_log_adds_operator_action_without_changing_detail(self):
        self.zero(); self.send("arm")
        self.send("jog", dict(dx=1, dy=-1, steps=320)); self.answer()
        state = self.idle()
        log = state["logs"][-1]
        self.assertEqual(log["operator_message"], "向 +X / −Y 点动 320 步（1.00 mm） · 已完成")
        self.assertTrue(log["message"])
        self.assertTrue(log["id"])
        self.assertNotIn(log["id"], log["operator_message"])
        self.assertFalse(state["armed"])
        self.assertEqual((state["position"]["x_steps"], state["position"]["y_steps"]), (320, -320))

    def test_manual_distance_single_pulses(self):
        self.zero()
        for args, prompt, log_text in [
            (dict(dx=1, dy=0), "≈3.125 μm", "3.125 μm"),
            (dict(direction="UP"), "≈0.001 mm", "1 μm"),
        ]:
            self.send("arm")
            self.send("jog", dict(args, steps=1, source="knob"))
            pending = self.wait(lambda s: s["confirmation"])["confirmation"]
            self.assertIn(prompt, " ".join(pending["lines"]))
            self.answer()
            log = self.idle()["logs"][-1]
            self.assertEqual(log["knob_jog"]["actual_steps"], 1)
            self.assertIn(log_text, log["operator_message"])
            self.assertNotIn("0.00 mm", log["operator_message"])

    def test_manual_distance_scale_and_warning(self):
        from demo.xy_scale import format_jog_distance
        self.assertEqual(format_jog_distance(1, 512), "1.95313 μm")
        self.assertEqual(format_jog_distance(100, 640), "156.25 μm")
        self.assertEqual(format_jog_distance(1000, 320), "3.125 mm")
        self.bridge.confirm.xy_scale_warning = "XY 配置无效，毫米估算退回名义值"
        self.zero()
        self.send("arm")
        self.send("jog", dict(dx=0, dy=1, steps=10, source="knob"))
        self.answer()
        log = self.idle()["logs"][-1]
        self.assertIn("XY 配置无效，距离未知", log["operator_message"])
        self.assertNotIn("31.25", log["operator_message"])

    def test_cancelled_jog_log_cannot_claim_completion(self):
        self.zero(); self.send("arm")
        self.send("jog", dict(dx=-1, dy=0, steps=32)); self.answer(False)
        state = self.idle()
        self.assertEqual(state["logs"][-1]["operator_message"], "向 −X 点动 32 步 · 未完成")
        self.assertFalse(state["armed"])

    def prepare_adjustment(self):
        # Multi-intent scenarios use a human-response budget independent of
        # the dedicated short-deadline tests above.
        self.bridge.confirm.timeout = 2
        self.zero()
        self.send("arm")
        self.send("jog", dict(dx=1, dy=0, steps=320)); self.answer(); self.idle()
        self.send("adjust.enter")

    def adjustment_move(self, dx=1, dy=0, steps=160):
        self.send("arm")
        self.send("jog", dict(dx=dx, dy=dy, steps=steps)); self.answer()
        return self.idle()

    def test_adjustment_commit_keeps_main_ledger_frozen_until_explicit_commit(self):
        self.prepare_adjustment()
        before = self.bridge.position_path.read_bytes()
        state = self.adjustment_move()
        self.assertEqual(self.bridge.position_path.read_bytes(), before)
        self.assertEqual(state["position"]["x_steps"], 320)
        self.assertEqual(state["adjustment"]["delta_steps"], dict(x=160, y=0))
        self.assertEqual(state["adjustment"]["delta_mm"], dict(x=.5, y=0))
        self.assertEqual(state["adjustment"]["provisional_position"]["x_steps"], 480)
        self.assertFalse(state["armed"])
        self.send("adjust.next"); self.send("adjust.commit")
        state = self.bridge.snapshot()
        self.assertIsNone(state["adjustment"])
        self.assertEqual(state["position"]["x_steps"], 480)
        self.assertEqual(state["phase"], "idle")
        self.assertIn("人工微调修正 ΔX +0.50 mm（+160 步）", state["logs"][-1]["message"])
        self.assertIsNone(state["adjustment_history"][-1]["cancelled_delta_steps"])

    def test_adjustment_cancel_requires_each_explicit_arm_and_preserves_rejected_move(self):
        self.prepare_adjustment()
        before = self.bridge.position_path.read_bytes()
        self.adjustment_move(); self.send("adjust.next"); self.send("adjust.cancel")
        state = self.bridge.snapshot()
        self.assertTrue(state["adjustment"]["cancelling"])
        self.assertEqual(state["adjustment"]["remaining_moves"], 1)
        self.assertFalse(state["armed"])
        with self.assertRaises(IntentError) as cm:
            self.send("adjust.cancel")
        self.assertEqual(cm.exception.code, "JOG_NOT_ARMED")
        self.send("arm"); self.send("adjust.cancel"); self.answer(False)
        state = self.idle()
        self.assertEqual(state["adjustment"]["delta_steps"], dict(x=160, y=0))
        self.assertEqual(state["adjustment"]["remaining_moves"], 1)
        self.assertFalse(state["armed"])
        self.send("arm"); self.send("adjust.cancel"); self.answer()
        state = self.idle()
        self.assertIsNone(state["adjustment"])
        self.assertEqual(self.bridge.position_path.read_bytes(), before)
        self.assertEqual(state["position"]["x_steps"], 320)
        self.assertIn("反向点动已确认", state["logs"][-1]["message"])
        self.assertIn("原 ΔX +0.50 mm（+160 步）", state["logs"][-1]["message"])
        self.assertEqual(state["adjustment_history"][-1]["cancelled_delta_steps"], dict(x=160, y=0))
        self.assertEqual(state["adjustment_history"][-1]["reversed_intents"], 1)

    def test_adjustment_reverse_stack_handles_mixed_diagonal_and_axis_steps(self):
        self.prepare_adjustment()
        self.adjustment_move(dx=1, dy=-1, steps=320)
        state = self.adjustment_move(dx=-1, dy=0, steps=32)
        self.assertEqual(state["adjustment"]["delta_steps"], dict(x=288, y=-320))
        self.send("adjust.exit")
        self.assertEqual(self.bridge.snapshot()["adjustment"]["step"], "confirm")
        self.send("adjust.cancel")
        self.send("arm"); self.send("adjust.cancel"); self.answer()
        state = self.idle()
        self.assertEqual(state["adjustment"]["delta_steps"], dict(x=320, y=-320))
        self.assertEqual(state["adjustment"]["remaining_moves"], 1)
        with self.assertRaises(IntentError):
            self.send("adjust.commit")
        self.send("arm"); self.send("adjust.cancel"); self.answer()
        state = self.idle()
        self.assertEqual((state["position"]["x_steps"], state["position"]["y_steps"]), (320, 0))
        self.assertIsNone(state["adjustment"])

    def test_adjustment_zero_net_exit_and_nonzero_exit_never_silently_drop_delta(self):
        self.prepare_adjustment()
        with self.assertRaises(IntentError) as cm:
            self.send("adjust.next")
        self.assertEqual(cm.exception.code, "NO_ADJUSTMENT")
        self.adjustment_move(); self.send("adjust.exit")
        self.assertEqual(self.bridge.snapshot()["adjustment"]["step"], "confirm")
        self.send("adjust.back")
        self.adjustment_move(dx=-1)
        self.send("adjust.exit")
        self.assertIsNone(self.bridge.snapshot()["adjustment"])
        self.assertEqual(self.bridge.snapshot()["position"]["x_steps"], 320)

    def test_adjustment_reference_reuses_zero_and_does_not_discard_pending_delta(self):
        self.bridge.confirm.timeout = 2
        self.send("adjust.enter")
        self.assertFalse(self.bridge.snapshot()["adjustment"]["base_position"]["known"])
        self.zero()
        state = self.bridge.snapshot()
        self.assertTrue(state["adjustment"]["base_position"]["known"])
        self.assertEqual(state["position"]["x_steps"], 0)
        self.adjustment_move()
        with self.assertRaises(IntentError) as cm:
            self.send("zero")
        self.assertEqual(cm.exception.code, "ADJUSTMENT_PENDING")
        self.assertEqual(self.bridge.snapshot()["adjustment"]["delta_steps"]["x"], 160)

    def test_adjustment_stop_invalidates_both_ledgers_and_requires_new_reference(self):
        self.prepare_adjustment(); self.adjustment_move()
        self.send("arm"); self.send("jog", dict(dx=1, dy=0, steps=160))
        self.wait(lambda s: s["confirmation"])
        self.send("stop")
        state = self.idle()
        self.assertFalse(state["position"]["known"])
        self.assertFalse(state["adjustment"]["provisional_position"]["known"])
        self.assertTrue(state["adjustment"]["invalidated"])
        self.assertFalse(state["armed"])
        with self.assertRaises(IntentError):
            self.send("adjust.commit")
        self.zero()
        state = self.bridge.snapshot()
        self.assertEqual(state["adjustment"]["delta_steps"], dict(x=0, y=0))
        self.assertFalse(state["adjustment"]["invalidated"])
        self.send("adjust.exit")
        self.assertEqual(self.bridge.snapshot()["phase"], "idle")

    def test_adjustment_freezes_workflow_and_restores_review_position(self):
        self.send("camera.open"); self.send("detect"); self.idle()
        targets = self.bridge.snapshot()["targets"]
        self.send("adjust.enter")
        for action in ("reset", "clean", "detect", "camera.open"):
            with self.subTest(action=action), self.assertRaises(IntentError) as cm:
                self.send(action)
            self.assertEqual(cm.exception.code, "ADJUSTMENT_ACTIVE")
        self.send("adjust.exit")
        state = self.bridge.snapshot()
        self.assertEqual(state["phase"], "review")
        self.assertEqual(state["targets"], targets)

    def test_adjustment_commit_rejects_changed_main_reference(self):
        self.prepare_adjustment(); self.adjustment_move(); self.send("adjust.next")
        from microcleaning.control_system.planning.stage2_position import set_zero
        set_zero(self.bridge.position_path)
        with self.assertRaises(IntentError) as cm:
            self.send("adjust.commit")
        self.assertEqual(cm.exception.code, "ADJUSTMENT_POSITION_CHANGED")
        self.assertEqual(self.bridge.snapshot()["position"]["x_steps"], 0)
        self.assertIsNotNone(self.bridge.snapshot()["adjustment"])

    def test_adjustment_maintenance_exit_disarms_active_controller(self):
        self.prepare_adjustment()
        self.send("arm")
        self.assertTrue(self.bridge.snapshot()["armed"])
        self.bridge.control_path = Path(self.temp.name) / "command.json"
        self.send("maintenance.unlock", dict(pin=self.pin))
        self.send("maintenance.action", dict(command="exit"))
        self.assertFalse(self.bridge.snapshot()["armed"])
        self.assertIsNotNone(self.bridge.snapshot()["adjustment"])

    def test_busy_snapshots_do_not_read_either_ledger_and_stop_publishes_unknown(self):
        self.prepare_adjustment()
        entered, release = threading.Event(), threading.Event()
        sink = self.bridge.adjust_sink
        def writing_region(intent):
            entered.set()
            if not release.wait(3):
                raise RuntimeError("test worker was not released")
            return False
        with patch.object(sink, "jog", side_effect=writing_region), \
                patch.object(sink, "position", wraps=sink.position) as provisional_reads, \
                patch.object(self.bridge.sink, "position", wraps=self.bridge.sink.position) as main_reads:
            self.send("arm")
            self.send("jog", dict(dx=1, dy=0, steps=160))
            try:
                self.assertTrue(entered.wait(1))
                provisional_reads.reset_mock(); main_reads.reset_mock()
                for _ in range(5):
                    state = self.bridge.snapshot()
                    self.assertTrue(state["busy"])
                    self.assertTrue(state["position"]["known"])
                    self.assertTrue(state["adjustment"]["provisional_position"]["known"])
                provisional_reads.assert_not_called(); main_reads.assert_not_called()
                self.send("stop")
                state = self.bridge.snapshot()
                self.assertTrue(state["busy"])
                self.assertFalse(state["position"]["known"])
                self.assertFalse(state["adjustment"]["provisional_position"]["known"])
                self.assertTrue(state["adjustment"]["invalidated"])
                provisional_reads.assert_not_called(); main_reads.assert_not_called()
            finally:
                release.set()
                self.idle()
        state = self.bridge.snapshot()
        self.assertFalse(state["position"]["known"])
        self.assertFalse(state["adjustment"]["provisional_position"]["known"])

    def prepare_review_scenario(self):
        self.bridge.confirm.timeout = 2
        self.send("camera.open"); self.send("detect"); self.idle()
        self.send("target.add", dict(gx=17.4, gy=11.9))
        self.send("target.review", dict(id="T4", included=False))

    def test_two_round_lifecycle_uses_fixed_ids_coordinates_and_archives_page_readback(self):
        self.prepare_review_scenario()
        state = self.bridge.snapshot()
        self.assertEqual([t["id"] for t in state["targets"]], ["T1", "T2", "T3", "T4", "T5", "T6"])
        self.assertEqual((state["target_count"], state["detected_count"], state["manual_count"],
            state["included_count"], state["excluded_count"]), (6, 5, 1, 5, 1))
        self.assertEqual(state["targets"][-1]["source"], "manual")
        self.assertEqual((state["targets"][-1]["gx"], state["targets"][-1]["gy"]), (17.4, 11.9))
        original_coordinates = {t["id"]: (t["gx"], t["gy"]) for t in state["targets"]}
        self.send("clean"); self.answer(); first = self.idle()
        self.assertEqual(first["phase"], "recheck_decision")
        self.assertEqual({t["id"]: t["area_before"] for t in state["targets"] if t["included"]},
            dict(T1=120, T2=86, T3=210, T5=64, T6=150))
        expected_first = self.expected_area_round(1,
            [("T1",120,0), ("T2",86,3), ("T3",210,122), ("T5",64,0), ("T6",150,98)])
        self.assertEqual(first["recheck"], expected_first)
        self.assertEqual(first["rounds"], [expected_first])
        self.assertFalse(list(Path(self.temp.name).glob("report_*.json")))
        self.send("recheck.rewash"); self.answer(); second = self.idle()
        expected_second = self.expected_area_round(2, [("T3",210,8), ("T6",150,0)])
        self.assertEqual(second["recheck"], expected_second)
        self.assertEqual(second["rounds"], [expected_first, expected_second])
        self.assertEqual(second["rounds_count"], 2)
        self.assertEqual(second["current_round"], 2)
        for target in second["targets"]:
            self.assertEqual((target["gx"], target["gy"]), original_coordinates[target["id"]])
            for verdict in target["verdicts"]:
                self.assertEqual((verdict["gx"], verdict["gy"]), original_coordinates[target["id"]])
                item = next(item for item in second["rounds"][verdict["round"]-1]["per_target"]
                    if item["id"] == target["id"])
                self.assertEqual({key: verdict[key] for key in item if key != "id"},
                    {key: value for key, value in item.items() if key != "id"})
            self.assertEqual(len(target["verdicts"]), 0 if target["id"] == "T4" else
                2 if target["id"] in ("T3", "T6") else 1)
        self.send("recheck.finish")
        final = self.bridge.snapshot()
        self.assertEqual(final["phase"], "done")
        report = final["report"]
        self.assertEqual(report["rounds"], final["rounds"])
        self.assertEqual(report["rounds_count"], 2)
        self.assertEqual((report["before"], report["processed"], report["residual"]), (5, 5, 0))
        self.assertEqual(report["conclusion"], "Mock 纳入目标全部达标")
        self.assertEqual(report["pass_rate"], 90)
        self.assertIn("Mock 脚本面积", report["area_evidence"])
        self.assertNotIn("达标目标数 ÷", report["rate_definition"])
        self.assertEqual(report["excluded_ids"], ["T4"])
        self.assertFalse(report["physical_effect_verified"])
        self.assertEqual(report["evidence"], "synthetic_ui_scenario")
        archive, = Path(self.temp.name).glob("report_*.json")
        self.assertEqual(json.loads(archive.read_text(encoding="utf-8")), report)

    def expected_area_round(self, number, areas):
        # Independent oracle: preserve percent precision, apply half-up only to
        # displayed values. Passing depends on the raw percent, not the badge.
        per_target = [dict(id=id, area_before=before, area_after=after,
            rate=(1-after/before)*100, rate_display=int((1-after/before)*100+.5),
            passed=(1-after/before)*100 >= 90) for id, before, after in areas]
        mean = sum(item["rate"] for item in per_target)/len(per_target)
        cleared = [item["id"] for item in per_target if item["passed"]]
        below = [item["id"] for item in per_target if not item["passed"]]
        return dict(round=number, included_ids=[id for id,_,_ in areas], per_target=per_target,
            mean_rate=mean, mean_rate_display=int(mean+.5), below_ids=below, pass_rate=90,
            cleared_ids=cleared, residual_ids=below, included_count=len(areas),
            cleared_count=len(cleared), residual_count=len(below),
            evidence="synthetic_ui_scenario", physical_effect_verified=False)

    def test_area_verdict_threshold_uses_raw_rate_and_half_up_display(self):
        from demo.web_bridge import _area_verdict, PASS_RATE
        self.assertEqual(PASS_RATE, 90)
        below = _area_verdict(10000, 1001)
        self.assertAlmostEqual(below["rate"], 89.99)
        self.assertEqual(below["rate_display"], 90)
        self.assertFalse(below["passed"])
        self.assertTrue(_area_verdict(10000, 1000)["passed"])
        self.assertEqual(_area_verdict(200, 1)["rate_display"], 100)

    def test_round_mean_preserves_raw_precision_before_rounding(self):
        self.prepare_review_scenario()
        self.send("clean"); self.answer(); first = self.idle()["recheck"]
        self.assertEqual([item["rate_display"] for item in first["per_target"]], [100,97,42,100,35])
        self.assertAlmostEqual(first["mean_rate"], 74.61661129568106)
        self.assertEqual(first["mean_rate_display"], 75)
        self.assertNotAlmostEqual(first["mean_rate"], sum(t["rate_display"] for t in first["per_target"])/5)
        self.send("recheck.rewash"); self.answer(); second = self.idle()["recheck"]
        self.assertEqual([item["rate_display"] for item in second["per_target"]], [96,100])
        self.assertAlmostEqual(second["mean_rate"], 98.0952380952381)
        self.assertEqual(second["mean_rate_display"], 98)
        self.assertEqual(second["below_ids"], [])

    def test_unreviewed_scan_uses_same_area_rules_and_rewashes_only_below(self):
        self.send("camera.open"); self.send("detect"); self.idle()
        self.send("clean"); self.answer(); first = self.idle()["recheck"]
        self.assertEqual(first, self.expected_area_round(1,
            [("T1",120,0), ("T2",86,3), ("T3",210,122), ("T4",150,0), ("T5",64,0)]))
        self.assertEqual(first["mean_rate_display"], 88)
        self.assertEqual(first["below_ids"], ["T3"])
        self.send("recheck.rewash"); self.answer(); state = self.idle()
        self.assertEqual(state["recheck"], self.expected_area_round(2, [("T3",210,8)]))
        self.send("recheck.finish"); report = self.bridge.snapshot()["report"]
        self.assertEqual((report["before"],report["processed"],report["residual"]), (5,5,0))

    def test_report_counts_only_included_targets_and_passed_can_retain_area(self):
        self.send("camera.open"); self.send("detect"); state = self.idle()
        for target in state["targets"]:
            if target["id"] != "T2":
                self.send("target.review", dict(id=target["id"],included=False))
        self.send("clean"); self.answer(); state = self.idle()
        self.assertEqual(state["recheck"]["per_target"][0]["area_after"], 3)
        self.assertEqual(state["recheck"]["below_ids"], [])
        self.send("recheck.finish"); report = self.bridge.snapshot()["report"]
        self.assertEqual((report["before"],report["processed"],report["residual"]), (1,1,0))
        self.assertEqual(report["excluded_ids"], ["T1","T3","T4","T5"])
        self.assertNotIn("仍有", report["conclusion"])

    def test_panorama_metadata_and_caption_are_explicit_synthetic_evidence(self):
        import base64
        self.send("camera.open"); self.send("detect"); state = self.idle()
        panorama = state["panorama"]
        self.assertEqual(panorama["range_mm"], dict(width=30, height=20))
        self.assertEqual(panorama["frame_count"], 255)
        self.assertEqual(panorama["duration_seconds"], 240)
        self.assertEqual(panorama["duration_evidence"], "synthetic_ui_scenario")
        self.assertFalse(panorama["physical_effect_verified"])
        self.assertIn("左上", panorama["coordinate_system"])
        svg = base64.b64decode(panorama["frame"].split(",", 1)[1]).decode("utf-8")
        self.assertIn("MOCK 全图 · 拼接示意 · 非实物效果", svg)
        self.assertIn("stroke-dasharray", svg)
        self.assertIn('preserveAspectRatio="none"', svg)
        target = next(t for t in state["targets"] if t["id"] == "T3")
        self.assertEqual((target["gx"], target["gy"]), (18.24, 9.6))
        self.assertAlmostEqual(target["x"], 60.8)
        self.assertAlmostEqual(target["y"], 48)

    def test_manual_marks_validate_coordinates_and_deduplicate_the_bridge_intent(self):
        with self.assertRaises(IntentError):
            self.send("target.add", dict(gx=17.4, gy=11.9))
        self.send("camera.open"); self.send("detect"); self.idle()
        for gx, gy in ((True, 0), (0, False), (float("nan"), 0), (0, float("inf")),
                       (-.01, 10), (30.01, 10), (10, 20.01), ("10", 10), (None, 10), (10 ** 400, 10)):
            with self.subTest(gx=gx, gy=gy), self.assertRaises(IntentError) as cm:
                self.send("target.add", dict(gx=gx, gy=gy))
            self.assertEqual(cm.exception.code, "INVALID_COORDINATES")
        payload = dict(protocol=VERSION, request_id="manual-mark", intent="target.add", args=dict(gx=17.4, gy=11.9))
        self.bridge.submit(payload)
        self.assertTrue(self.bridge.submit(payload)["duplicate"])
        self.assertEqual(self.bridge.snapshot()["target_count"], 6)
        self.send("target.add", dict(gx=0, gy=20))
        state = self.bridge.snapshot()
        self.assertEqual(state["targets"][-1]["id"], "T7")
        self.assertTrue(state["targets"][-1]["included"])

    def test_review_none_selected_and_conflicting_boolean_values_cannot_clean(self):
        self.send("camera.open"); self.send("detect"); state = self.idle()
        with self.assertRaises(IntentError):
            self.send("target.review", dict(id="T1", included=True, approved=False))
        with self.assertRaises(IntentError):
            self.send("target.review", dict(id="T1", included="false"))
        for target in state["targets"]:
            self.send("target.review", dict(id=target["id"], included=False))
        self.assertEqual(self.bridge.snapshot()["included_count"], 0)
        with self.assertRaises(IntentError) as cm:
            self.send("clean")
        self.assertEqual(cm.exception.code, "NO_APPROVED_TARGETS")

    def test_rescan_discards_review_edits_and_recreates_script_targets(self):
        self.prepare_review_scenario()
        self.send("adjust.enter"); self.zero(); self.adjustment_move()
        self.send("adjust.next"); self.send("adjust.commit")
        self.assertEqual(len(self.bridge.snapshot()["adjustment_history"]), 1)
        self.send("rescan"); state = self.idle()
        self.assertEqual(state["phase"], "review")
        self.assertEqual((state["target_count"], state["included_count"], state["manual_count"]), (5, 5, 0))
        self.assertEqual(state["rounds"], [])
        self.assertIsNone(state["selected"])
        self.assertIsNone(state["recheck"])
        self.assertEqual(state["adjustment_history"], [])

    def test_rewash_cancel_keeps_decision_and_zero_residual_cannot_start_another_round(self):
        self.prepare_review_scenario()
        self.send("clean"); self.answer(); first = self.idle()
        self.send("recheck.rewash"); self.answer(False); cancelled = self.idle()
        self.assertEqual(cancelled["phase"], "recheck_decision")
        self.assertEqual(cancelled["rounds"], first["rounds"])
        self.assertEqual(cancelled["current_round"], 1)
        self.send("recheck.rewash"); self.answer(); self.idle()
        with self.assertRaises(IntentError) as cm:
            self.send("recheck.rewash")
        self.assertEqual(cm.exception.code, "NO_RESIDUAL_TARGETS")
        self.assertIsNone(self.bridge.snapshot()["report"])

    def test_recheck_adjustment_returns_to_same_decision_and_report_keeps_correction(self):
        self.prepare_review_scenario()
        self.send("clean"); self.answer(); first = self.idle()
        self.send("adjust.enter"); self.zero()
        self.adjustment_move(); self.send("adjust.next"); self.send("adjust.commit")
        returned = self.bridge.snapshot()
        self.assertEqual(returned["phase"], "recheck_decision")
        self.assertEqual(returned["recheck"], first["recheck"])
        self.assertEqual(returned["rounds"], first["rounds"])
        self.send("target.select", dict(id="T3"))
        for intent, args in (("target.review", dict(id="T3", included=False)),
                             ("target.add", dict(gx=2, gy=2)), ("rescan", {}), ("clean", {})):
            with self.subTest(intent=intent), self.assertRaises(IntentError):
                self.send(intent, args)
        self.send("recheck.finish")
        report = self.bridge.snapshot()["report"]
        self.assertEqual(report["rounds_count"], 1)
        self.assertEqual(report["adjustments"][-1]["delta_steps"], dict(x=160, y=0))
        self.assertEqual((report["before"], report["processed"], report["residual"]), (5, 5, 2))

    def test_pin_limit_and_launcher_required(self):
        with self.assertRaises(IntentError):self.send("maintenance.action",dict(command="exit"))
        self.send("maintenance.unlock",dict(pin=self.pin))
        with self.assertRaises(IntentError) as cm:self.send("maintenance.action",dict(command="exit"))
        self.assertEqual(cm.exception.code,"LAUNCHER_REQUIRED")
        self.send("maintenance.action",dict(command="continue"))
        for i in range(4):
            with self.assertRaises(IntentError):self.send("maintenance.unlock",dict(pin="wrong"))
        with self.assertRaises(IntentError) as cm:self.send("maintenance.unlock",dict(pin=self.pin))
        self.assertEqual(cm.exception.code,"PIN_RATE_LIMIT")

    def test_maintenance_command_is_session_bound(self):
        self.bridge.control_path=Path(self.temp.name)/"command.json"
        self.send("maintenance.unlock",dict(pin=self.pin))
        self.send("maintenance.action",dict(command="exit"))
        data=json.loads(self.bridge.control_path.read_text())
        self.assertEqual(data,dict(command="exit",session=self.bridge.session))
        self.assertFalse(self.bridge.snapshot()["maintenance"])

class HttpTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.bridge=Bridge(self.temp.name,timeout=.2,tick=.01)
        self.server=Server(("127.0.0.1",0),self.bridge)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()

    def tearDown(self):
        self.bridge.close();self.server.shutdown();self.server.server_close()
        self.thread.join(2);self.temp.cleanup()

    def request(self,method,path,body=None,headers=None):
        conn=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=3)
        conn.request(method,path,body=body,headers=headers or {})
        r=conn.getresponse();status=r.status;data=r.read();h=dict(r.getheaders());conn.close()
        return status,data,h

    def test_health_state_and_static_are_versioned_local(self):
        for path in ("/api/health","/api/state"):
            status,data,_=self.request("GET",path)
            self.assertEqual(status,200);self.assertEqual(json.loads(data)["protocol"],VERSION)
        status,data,headers=self.request("GET","/app.js")
        self.assertEqual(status,200);self.assertIn(b"EventSource",data)
        self.assertIn("frame-ancestors 'none'",headers["Content-Security-Policy"])

    def test_write_requires_session_token_and_same_origin(self):
        payload=json.dumps(dict(protocol=VERSION,request_id="http",intent="camera.open",args={}))
        headers={"Content-Type":"application/json"}
        # Auth guards must reject from headers before waiting for a body. Sending
        # a body concurrently with the early close races Windows TCP teardown.
        # Keep the declared payload length and assert the precise refusal reason.
        def refused_headers():
            return {**headers, "Content-Length": str(len(payload.encode("utf-8")))}
        status,data,_=self.request("POST","/api/intents",headers=refused_headers())
        self.assertEqual(status,403);self.assertEqual(json.loads(data)["error"],"TOKEN_DENIED")
        self.assertFalse(self.bridge.snapshot()["camera"])
        headers["X-MCV-Token"]=self.bridge.token
        headers["Origin"]="https://evil.invalid"
        status,data,_=self.request("POST","/api/intents",headers=refused_headers())
        self.assertEqual(status,403);self.assertEqual(json.loads(data)["error"],"ORIGIN_DENIED")
        self.assertFalse(self.bridge.snapshot()["camera"])
        headers["Origin"]="http://127.0.0.1:"+str(self.server.server_port)
        self.assertEqual(self.request("POST","/api/intents",payload,headers)[0],200)
        self.assertTrue(self.bridge.snapshot()["camera"])

    def test_bad_host_traversal_and_protocol_rejected(self):
        self.assertEqual(self.request("GET","/",headers={"Host":"evil.invalid"})[0],403)
        self.assertEqual(self.request("GET","/%2e%2e/demo/web_bridge.py")[0],404)
        h={"Content-Type":"application/json","X-MCV-Token":self.bridge.token}
        self.assertEqual(self.request("POST","/api/intents",'{"protocol":"v0"}',h)[0],400)
        self.assertEqual(self.request("POST","/api/intents",'broken',h)[0],400)
        # An oversized declared length is rejected before any body is read.
        status,data,_=self.request("POST","/api/intents",headers={**h,"Content-Length":"8193"})
        self.assertEqual(status,413);self.assertEqual(json.loads(data)["error"],"BODY_SIZE")

    def test_sse_initial_snapshot_and_reconnect(self):
        for _ in range(2):
            c=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=3)
            c.request("GET","/api/events");r=c.getresponse()
            self.assertEqual(r.status,200)
            self.assertTrue(r.readline().startswith(b"id: "))
            self.assertEqual(r.readline(),b"event: state\n")
            event=json.loads(r.readline().decode()[6:])
            self.assertEqual(event["session"],self.bridge.session)
            c.close()

    def test_external_bind_is_forbidden(self):
        with self.assertRaises(ValueError):Server(("0.0.0.0",0),self.bridge)

class RealBridgeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = self.root / "kiosk.json"
        self.port = "COM987"
        self.open_serial = self.enterContext(patch("serial.Serial", side_effect=AssertionError("Unexpected port open")))

    def start(self, **options):
        self.bridge = Bridge(self.root / "output", timeout=3, tick=.01, config_path=self.config, **options)
        self.addCleanup(self.bridge.close)

    def send(self, intent, args=None):
        return self.bridge.submit(dict(protocol=VERSION, request_id=str(uuid4()),
            intent=intent, args=args or {}))

    def wait_for(self, predicate):
        with self.bridge.changed:
            if not self.bridge.changed.wait_for(lambda: predicate(self.bridge.snapshot()), timeout=5):
                self.fail(f"Bridge state did not converge: {self.bridge.snapshot()}")
            return self.bridge.snapshot()

    def confirm(self):
        pending = self.wait_for(lambda state: state["confirmation"] is not None)["confirmation"]
        self.send("confirm", {"id": pending["id"], "answer": True})
        return pending

    def arm_and_request_jog(self):
        self.send("zero")
        self.confirm()
        self.wait_for(lambda state: not state["busy"])
        self.send("arm")
        self.send("jog", {"dx": 1, "dy": -1, "steps": 32})

    def loopback(self, scenario="success"):
        raw = PowerLoopback(scenario)
        self.open_serial.side_effect = raw.open
        return raw

    def test_real_requires_configured_port_before_runtime_creation(self):
        for port in (None, "", "  "):
            with self.subTest(port=port), self.assertRaises(IntentError) as error:
                self.start(mode="real", serial_port=port)
            self.assertIn("--serial-port", str(error.exception))
            self.assertIn("serial_port", str(error.exception))
        self.assertFalse((self.root / "output").exists())
        self.open_serial.assert_not_called()

    def test_legacy_f407_cannot_claim_power_or_arm(self):
        from fake_f407 import FakeF407
        raw = FakeF407()
        self.open_serial.side_effect = raw.open
        self.start(mode="real", serial_port=self.port)
        self.assertIsNone(self.bridge.snapshot()["motor_power"])
        for intent in ("zero", "arm"):
            with self.assertRaises(IntentError) as error:
                self.send(intent)
            self.assertEqual(error.exception.code, "MOTOR_POWER_LOST")
        self.assertFalse(action_frames(raw.writes))
        self.assertFalse(self.bridge.snapshot()["armed"])

    def test_real_without_explicit_mode_flag_remains_mock(self):
        self.config.write_text(json.dumps({"serial_port": self.port}), encoding="utf-8")
        self.start()
        initial = self.bridge.snapshot()
        self.assertEqual(initial["mode"], "mock")
        self.assertEqual(initial["phase"], "idle")
        self.assertFalse(initial["armed"])
        self.arm_and_request_jog()
        self.confirm()
        state = self.wait_for(lambda state: not state["busy"])
        self.assertEqual((state["position"]["x_steps"], state["position"]["y_steps"]), (32, -32))
        self.open_serial.assert_not_called()

    def test_real_port_reads_power_but_defers_arm_and_motion_until_confirmation(self):
        self.config.write_text(json.dumps({"serial_port": self.port}), encoding="utf-8")
        raw = self.loopback()
        self.start(mode="real")
        initial = self.bridge.snapshot()
        self.assertEqual(initial["mode"], "real")
        self.assertFalse(initial["armed"])
        self.assertFalse(initial["position"]["known"])
        self.arm_and_request_jog()
        pending = self.wait_for(lambda state: state["confirmation"] is not None)["confirmation"]
        self.assertTrue(initial["motor_power"])
        self.assertFalse(action_frames(raw.writes))
        self.assertIn("实机点动", pending["lines"][0])
        self.assertIn(self.port, pending["lines"][0])
        self.confirm()
        state = self.wait_for(lambda state: not state["busy"])

        self.assertTrue(self.open_serial.called)
        for call in self.open_serial.call_args_list:
            self.assertEqual(call.kwargs, dict(port=self.port, baudrate=115200,
                bytesize=8, parity="N", stopbits=1, timeout=2.0, write_timeout=2.0))
        self.assertEqual(action_frames(raw.writes), expected_motion("MOVEXY 32 FWD 32 REV"))
        self.assertTrue(raw.closed)
        self.assertIsNone(state["error"])
        self.assertFalse(state["armed"])
        self.assertEqual((state["position"]["x_steps"], state["position"]["y_steps"]), (32, -32))
        receipt_path, = (self.root / "output" / "jog").glob("*/stage2_receipt.json")
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        self.assertEqual(receipt["status"], "sent")
        self.assertIn("STEP2 X=32 BX=0 Y=32 BY=0", receipt["transmit"]["replies"])

    def test_real_z_uses_only_confirmed_stage2_commands_and_reports_position(self):
        raw = self.loopback()
        raw.z_down = True
        self.start(mode="real", serial_port=self.port)
        self.send("zero")
        self.confirm()
        self.wait_for(lambda state: not state["busy"])

        self.send("arm")
        self.send("jog", {"direction": "UP", "steps": 100})
        pending = self.wait_for(lambda state: state["confirmation"] is not None)["confirmation"]
        self.assertIn("实机点动", pending["lines"][0])
        self.assertIn("Z 轴上行 100 步（≈0.100 mm）", pending["lines"])
        self.assertFalse(action_frames(raw.writes))
        self.confirm()
        state = self.wait_for(lambda state: not state["busy"])
        self.assertEqual(action_frames(raw.writes), expected_motion("PULSEZ 100 UP"))
        self.assertEqual((state["position"]["z_steps"], state["position"]["z_mm"]), (100, .1))
        self.assertEqual(state["ledger_sequence"], 1)
        self.assertIsNone(state["error"])
        receipt_path, = (self.root / "output" / "jog").glob("*/stage2_receipt.json")
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        self.assertIn("Z UP=0 DOWN=1 SENT=100 BUSY=0 POWER=1 LOSS=0", receipt["replies"])

    def test_real_z_short_count_marks_position_unknown_and_does_not_count(self):
        raw = self.loopback()
        raw.z_short = True
        self.start(mode="real", serial_port=self.port)
        self.send("zero")
        self.confirm()
        self.wait_for(lambda state: not state["busy"])
        self.send("arm")
        self.send("jog", {"direction": "UP", "steps": 100})
        self.confirm()
        state = self.wait_for(lambda state: not state["busy"])
        self.assertEqual(raw.writes.count(b"PULSEZ 100 UP\r\n"), 1)
        self.assertIn(b"READZ\r\n", raw.writes)
        self.assertIsNone(state["position"]["z_steps"])
        self.assertIsNone(state["position"]["z_mm"])
        self.assertEqual(state["ledger_sequence"], 0)
        self.assertTrue(state["stopped"])

    def test_real_open_failure_is_reported_without_mock_fallback(self):
        from serial import SerialException

        raw = self.loopback()
        self.start(mode="real", serial_port=self.port)
        self.arm_and_request_jog()
        pending = self.wait_for(lambda state: state["confirmation"] is not None)["confirmation"]
        # Fail only the new execution connection, after positive power polls.
        def busy_during_execution(**kwargs):
            if threading.current_thread() is self.bridge.worker:
                raise SerialException("port is busy")
            return raw.open(**kwargs)

        self.open_serial.side_effect = busy_during_execution
        self.send("confirm", {"id": pending["id"], "answer": True})
        state = self.wait_for(lambda state: not state["busy"])

        self.assertFalse(action_frames(raw.writes))
        self.assertEqual(state["mode"], "real")
        self.assertEqual(state["phase"], "stopped")
        self.assertTrue(state["stopped"])
        self.assertFalse(state["armed"])
        self.assertFalse(state["pump"])
        self.assertIsNone(state["confirmation"])
        details = "\n".join([state["error"], *(x["message"] for x in state["logs"])])
        self.assertIn(self.port, details)
        self.assertIn("port is busy", details)
        self.assertIsNone(self.bridge.serial)

    def test_real_reply_timeout_stops_and_invalidates_position(self):
        raw = self.loopback("motion-timeout")
        self.start(mode="real", serial_port=self.port)
        self.arm_and_request_jog()
        self.confirm()
        state = self.wait_for(lambda state: not state["busy"])

        self.assertEqual(action_frames(raw.writes)[-2:], [b"READXY\r\n", b"STOP\r\n"])
        self.assertTrue(raw.closed)
        self.assertEqual(state["phase"], "stopped")
        self.assertFalse(state["position"]["known"])
        self.assertFalse(state["armed"])
        self.assertFalse(state["pump"])
        details = "\n".join([state["error"], *(x["message"] for x in state["logs"])])
        self.assertIn("RESPONSE_TIMEOUT_OR_READ_LIMIT", details)
        before = action_frames(raw.writes)
        with self.assertRaises(IntentError) as error:
            self.send("arm")
        self.assertEqual(error.exception.code, "MOTOR_POWER_LOST")
        self.assertIn("重新归零", str(error.exception))
        self.assertTrue(self.bridge.snapshot()["stopped"])
        self.assertFalse(self.bridge.snapshot()["armed"])
        self.assertEqual(action_frames(raw.writes), before)

        self.send("zero")
        self.confirm()
        recovered = self.wait_for(lambda state: not state["busy"])
        self.assertEqual(recovered["phase"], "idle")
        self.assertIsNone(recovered["error"])
        self.assertTrue(recovered["position"]["known"])
        self.assertEqual(raw.writes.count(b"ARM\r\n"), 1)
        self.assertFalse(recovered["armed"])

    def test_real_stop_reaches_raw_port_while_read_is_blocked(self):
        raw = self.loopback()
        read_started, release_read = threading.Event(), threading.Event()
        read = raw.readline

        def block_on_motion_read():
            if raw.writes[-1] == b"READXY\r\n":
                read_started.set()
                if not release_read.wait(5):
                    raise TimeoutError("Test did not release the blocked read")
            return read()

        raw.readline = block_on_motion_read
        self.start(mode="real", serial_port=self.port)
        self.arm_and_request_jog()
        self.confirm()
        try:
            self.assertTrue(read_started.wait(5))
            self.send("stop")
            self.assertEqual(raw.writes[-1], b"STOP\r\n")
        finally:
            release_read.set()
        state = self.wait_for(lambda state: not state["busy"])
        self.assertEqual(raw.writes.count(b"ARM\r\n"), 1)
        self.assertEqual(state["phase"], "stopped")
        self.assertFalse(state["position"]["known"])
        self.assertFalse(state["armed"])

    def test_real_stop_reaches_same_port_during_z_read_and_prevents_commit(self):
        raw = self.loopback()
        read_started, release_read = threading.Event(), threading.Event()
        read = raw.readline

        def block_on_z_read():
            if raw.writes[-1] == b"READZ\r\n" and b"PULSEZ 10 UP\r\n" in raw.writes:
                read_started.set()
                if not release_read.wait(5):
                    raise TimeoutError("Test did not release the blocked Z read")
            return read()

        raw.readline = block_on_z_read
        self.start(mode="real", serial_port=self.port)
        self.send("zero")
        self.confirm()
        self.wait_for(lambda state: not state["busy"])
        self.send("arm")
        self.send("jog", {"direction": "UP", "steps": 10})
        self.confirm()
        try:
            self.assertTrue(read_started.wait(5))
            from microcleaning.control_system.planning.stage2_position import load_position
            moving = load_position(self.bridge.position_path)
            self.assertEqual(moving.status, "MOVING")
            self.assertIsNone(moving.z_steps)
            self.assertIsNone(self.bridge.snapshot()["position"]["z_steps"])
            self.send("stop")
            self.assertEqual(raw.writes[-1], b"STOP\r\n")
        finally:
            release_read.set()
        state = self.wait_for(lambda state: not state["busy"])
        self.assertEqual(raw.writes.count(b"ARM\r\n"), 1)
        self.assertEqual(raw.writes.count(b"STOP\r\n"), 1)
        self.assertEqual(state["phase"], "stopped")
        self.assertIsNone(state["position"]["z_steps"])
        self.assertEqual(state["ledger_sequence"], 0)

    def test_real_cannot_archive_mock_workflow_as_real_cleaning(self):
        raw = self.loopback()
        self.enterContext(patch("demo.mv_camera.load_mvsdk", side_effect=FileNotFoundError("SDK unavailable in this test")))
        self.start(mode="real", serial_port=self.port)
        self.send("camera.open")
        self.send("zero")
        self.confirm()
        self.wait_for(lambda state: not state["busy"])
        self.send("arm", {"mode": "session"})
        with self.assertRaises(IntentError) as scan_error:
            self.send("detect", {"size_mm": 3})
        self.assertEqual(scan_error.exception.code, "SCAN_CAMERA_REQUIRED")
        self.assertIsNone(self.bridge.snapshot()["panorama"])
        with self.assertRaises(IntentError) as error:
            self.send("clean")
        self.assertEqual(error.exception.code, "REAL_CLEAN_NOT_SUPPORTED")
        self.assertIsNone(self.bridge.snapshot()["report"])
        self.assertFalse(action_frames(raw.writes))

    def test_real_cli_passes_the_configured_port(self):
        from demo.web_bridge import main

        with patch.object(sys, "argv", ["web_bridge", "--real", "--serial-port", self.port]), \
                patch("demo.web_bridge.Bridge") as construct_bridge, patch("demo.web_bridge.Server"):
            main()

        self.assertEqual(construct_bridge.call_args.kwargs["mode"], "real")
        self.assertEqual(construct_bridge.call_args.kwargs["serial_port"], self.port)
        self.open_serial.assert_not_called()

    def test_real_uninstalled_limits_receive_only_read_only_power_queries(self):
        self.config.write_text(
            json.dumps({"serial_port": self.port, "z_upper_limit_fitted": False, "z_lower_limit_fitted": False}),
            encoding="utf-8",
        )
        raw = self.loopback()
        self.start(mode="real")
        snapshot = self.bridge.snapshot()
        self.assertFalse(self.bridge.z_upper_limit_fitted)
        self.assertFalse(self.bridge.z_lower_limit_fitted)
        self.assertNotIn("z_limits", snapshot)
        with self.assertRaises(IntentError) as error:
            self.send("home_z")
        self.assertEqual(error.exception.code, "Z_HOME_NOT_ENABLED")
        with self.assertRaises(IntentError) as arg_error:
            self.send("home_z", {"steps": 10})
        self.assertEqual(arg_error.exception.code, "INVALID_ARGS")
        self.assertTrue(snapshot["motor_power"])
        self.assertFalse(action_frames(raw.writes))

    def test_real_upper_only_z_limit_polls_up_only_and_rejects_home_z(self):
        self.config.write_text(
            json.dumps({"serial_port": self.port, "z_upper_limit_fitted": True, "z_lower_limit_fitted": False}),
            encoding="utf-8",
        )
        raw = self.loopback()
        raw.z_up = False
        raw.z_down = True
        self.start(mode="real")
        initial = self.bridge.snapshot()
        self.assertTrue(self.bridge.z_upper_limit_fitted)
        self.assertFalse(self.bridge.z_lower_limit_fitted)
        self.assertEqual(initial["z_limits"], {"up": False})
        self.assertNotIn("down", initial["z_limits"])

        raw.z_up = True
        updated = self.wait_for(lambda state: state.get("z_limits") == {"up": True})
        self.assertEqual(updated["z_limits"], {"up": True})

        writes_before_home = list(raw.writes)
        with self.assertRaises(IntentError) as error:
            self.send("home_z")
        self.assertEqual(error.exception.code, "Z_HOME_NOT_ENABLED")
        self.assertFalse(action_frames(raw.writes))
        self.assertEqual(raw.writes[:len(writes_before_home)], writes_before_home)
        # Concurrent PC3 polling may only produce read-only queries.
        self.assertNotIn("down", self.bridge.snapshot()["z_limits"])

        from serial import SerialException
        self.open_serial.side_effect = SerialException("port unplugged")
        degraded = self.wait_for(lambda state: state.get("z_limits") == {"up": None})
        self.assertEqual(degraded["z_limits"], {"up": None})

    def test_real_lower_only_z_limit_polls_down_only_and_allows_home_z_gate(self):
        self.config.write_text(
            json.dumps({"serial_port": self.port, "z_upper_limit_fitted": False, "z_lower_limit_fitted": True}),
            encoding="utf-8",
        )
        raw = self.loopback()
        raw.z_up = True
        raw.z_down = False
        self.start(mode="real")
        initial = self.bridge.snapshot()
        self.assertFalse(self.bridge.z_upper_limit_fitted)
        self.assertTrue(self.bridge.z_lower_limit_fitted)
        self.assertEqual(initial["z_limits"], {"down": False})
        self.assertNotIn("up", initial["z_limits"])

        raw.z_down = True
        updated = self.wait_for(lambda state: state.get("z_limits") == {"down": True})
        self.assertEqual(updated["z_limits"], {"down": True})

        with self.assertRaises(IntentError) as error:
            self.send("home_z")
        self.assertEqual(error.exception.code, "Z_HOME_NOT_IMPLEMENTED")
        self.assertFalse(action_frames(raw.writes))

        from serial import SerialException
        self.open_serial.side_effect = SerialException("port unplugged")
        degraded = self.wait_for(lambda state: state.get("z_limits") == {"down": None})
        self.assertEqual(degraded["z_limits"], {"down": None})

    def test_real_both_z_limits_true_polls_readz_and_reports_degraded_on_error(self):
        self.config.write_text(
            json.dumps({"serial_port": self.port, "z_upper_limit_fitted": True, "z_lower_limit_fitted": True}),
            encoding="utf-8",
        )
        raw = self.loopback()
        raw.z_up = False
        raw.z_down = True
        self.start(mode="real")
        initial = self.bridge.snapshot()
        self.assertTrue(self.bridge.z_upper_limit_fitted)
        self.assertTrue(self.bridge.z_lower_limit_fitted)
        self.assertEqual(initial["z_limits"], {"up": False, "down": True})
        self.assertIn(b"HELLO\r\n", raw.writes)
        self.assertIn(b"READZ\r\n", raw.writes)

        raw.z_up = True
        raw.z_down = False
        updated = self.wait_for(lambda state: state.get("z_limits") == {"up": True, "down": False})
        self.assertEqual(updated["z_limits"], {"up": True, "down": False})

        with self.assertRaises(IntentError) as error:
            self.send("home_z")
        self.assertEqual(error.exception.code, "Z_HOME_NOT_IMPLEMENTED")
        self.assertFalse(action_frames(raw.writes))

        from serial import SerialException
        self.open_serial.side_effect = SerialException("port unplugged")
        degraded = self.wait_for(lambda state: state.get("z_limits") == {"up": None, "down": None})
        self.assertEqual(degraded["z_limits"], {"up": None, "down": None})


class ZLimitsReserveMockTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name) / "kiosk.json"
        self.config.write_text(
            json.dumps({"pin": None, "z_upper_limit_fitted": False, "z_lower_limit_fitted": False}),
            encoding="utf-8",
        )

    def _start(self, *, local_override=None):
        if local_override is not None:
            self.config.with_name("kiosk.local.json").write_text(json.dumps(local_override), encoding="utf-8")
        bridge = Bridge(self.temp.name, timeout=.35, tick=.01, config_path=self.config)
        self.addCleanup(bridge.close)
        return bridge

    @staticmethod
    def _get_http_state(bridge):
        server = Server(("127.0.0.1", 0), bridge)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            try:
                conn.request("GET", "/api/state", headers={"Host": f"127.0.0.1:{server.server_port}"})
                return json.loads(conn.getresponse().read())
            finally:
                conn.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_both_false_omits_z_limits_rejects_home_z_and_keeps_jog_chain_unchanged(self):
        bridge = self._start()
        self.assertNotIn("z_limits", bridge.snapshot())
        self.assertEqual(bridge.serial.writes, [])
        body = self._get_http_state(bridge)
        self.assertNotIn("z_limits", body)
        self.assertEqual(bridge.serial.writes, [])

        with self.assertRaises(IntentError) as error:
            bridge.submit(dict(protocol=VERSION, request_id=str(uuid4()), intent="home_z", args={}))
        self.assertEqual(error.exception.code, "Z_HOME_NOT_ENABLED")
        self.assertEqual(bridge.serial.writes, [])

        # Confirm XY + Z jog chain remains identical to baseline when both switches are off.
        def confirm_pending():
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                conf = bridge.snapshot().get("confirmation")
                if conf:
                    bridge.submit(dict(protocol=VERSION, request_id=str(uuid4()), intent="confirm", args={"id": conf["id"], "answer": True}))
                    return
                time.sleep(.01)
            self.fail("confirmation did not appear")

        def wait_idle():
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                state = bridge.snapshot()
                if not state["busy"]:
                    return state
                time.sleep(.01)
            self.fail("bridge stayed busy")

        bridge.submit(dict(protocol=VERSION, request_id=str(uuid4()), intent="zero", args={}))
        confirm_pending()
        wait_idle()
        bridge.submit(dict(protocol=VERSION, request_id=str(uuid4()), intent="arm", args={}))
        bridge.submit(dict(protocol=VERSION, request_id=str(uuid4()), intent="jog", args={"direction": "UP", "steps": 100}))
        confirm_pending()
        after_z = wait_idle()
        self.assertEqual(after_z["position"]["z_steps"], 100)
        self.assertNotIn("z_limits", after_z)
        bridge.submit(dict(protocol=VERSION, request_id=str(uuid4()), intent="arm", args={}))
        bridge.submit(dict(protocol=VERSION, request_id=str(uuid4()), intent="jog", args={"dx": 1, "dy": 0, "steps": 320}))
        confirm_pending()
        after_xy = wait_idle()
        self.assertEqual(after_xy["position"]["x_steps"], 320)
        self.assertNotIn("z_limits", after_xy)

    def test_upper_only_shows_up_only_and_rejects_home_z_with_zero_serial_writes(self):
        bridge = self._start(local_override={"z_upper_limit_fitted": True, "z_lower_limit_fitted": False})
        self.assertEqual(bridge.snapshot()["z_limits"], {"up": False})
        self.assertNotIn("down", bridge.snapshot()["z_limits"])

        bridge.serial.z_up = True
        bridge.serial.z_down = True
        body = self._get_http_state(bridge)
        self.assertEqual(body["z_limits"], {"up": True})
        self.assertNotIn("down", body["z_limits"])

        bridge.serial.writes.clear()
        with self.assertRaises(IntentError) as error:
            bridge.submit(dict(protocol=VERSION, request_id=str(uuid4()), intent="home_z", args={}))
        self.assertEqual(error.exception.code, "Z_HOME_NOT_ENABLED")
        self.assertEqual(bridge.serial.writes, [])

    def test_lower_only_shows_down_only_and_allows_home_z_gate(self):
        bridge = self._start(local_override={"z_upper_limit_fitted": False, "z_lower_limit_fitted": True})
        self.assertEqual(bridge.snapshot()["z_limits"], {"down": False})
        self.assertNotIn("up", bridge.snapshot()["z_limits"])

        bridge.serial.z_up = True
        bridge.serial.z_down = True
        body = self._get_http_state(bridge)
        self.assertEqual(body["z_limits"], {"down": True})
        self.assertNotIn("up", body["z_limits"])

        bridge.serial.writes.clear()
        with self.assertRaises(IntentError) as error:
            bridge.submit(dict(protocol=VERSION, request_id=str(uuid4()), intent="home_z", args={}))
        self.assertEqual(error.exception.code, "Z_HOME_NOT_IMPLEMENTED")
        self.assertEqual(bridge.serial.writes, [])

    def test_both_true_exposes_live_readz_state_in_http_api(self):
        bridge = self._start(local_override={"z_upper_limit_fitted": True, "z_lower_limit_fitted": True})
        self.assertEqual(bridge.snapshot()["z_limits"], {"up": False, "down": False})
        self.assertIn(b"READZ\r\n", bridge.serial.writes)

        bridge.serial.z_up = True
        body = self._get_http_state(bridge)
        self.assertEqual(body["z_limits"], {"up": True, "down": False})

        bridge.serial.writes.clear()
        with self.assertRaises(IntentError) as error:
            bridge.submit(dict(protocol=VERSION, request_id=str(uuid4()), intent="home_z", args={}))
        self.assertEqual(error.exception.code, "Z_HOME_NOT_IMPLEMENTED")
        self.assertEqual(bridge.serial.writes, [])


if __name__=="__main__":unittest.main()

