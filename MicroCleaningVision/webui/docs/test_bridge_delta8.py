"""Delta 8 Mock target history/treatment integration; no real device entry.

Run from MicroCleaningVision with the kiosk venv:
python -B -m unittest discover -s webui/docs -p test_bridge_delta8.py -v
"""
from __future__ import annotations

import copy
import json
import math
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from demo.web_bridge import Bridge, IntentError, VERSION, normalize_target_history


class TargetTreatmentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="mcv_delta8_")
        self.root = Path(self.temp.name)
        config = self.root / "kiosk.json"
        config.write_text(json.dumps({"pin": None}), encoding="utf-8")
        self.bridge = Bridge(self.root, timeout=2, tick=.005, config_path=config)
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.bridge.close)

    def send(self, action, args=None, request_id=None):
        return self.bridge.submit(dict(protocol=VERSION, request_id=request_id or str(uuid4()),
            intent=action, args={} if args is None else args))

    def wait(self, predicate, timeout=8):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            state = self.bridge.snapshot()
            if predicate(state):
                return state
            time.sleep(.005)
        self.fail("Mock bridge did not reach the expected state")

    def idle(self):
        return self.wait(lambda s: not s["busy"])

    def answer(self):
        pending = self.wait(lambda s: s["confirmation"])["confirmation"]
        self.send("confirm", dict(id=pending["id"], answer=True))

    def scan(self, *, legacy_t6=True):
        self.send("camera.open")
        self.send("detect")
        self.wait(lambda s: s["phase"] == "review" and not s["busy"])
        self.send("target.review", dict(id="T4", included=False))
        if legacy_t6:
            self.send("target.add", dict(gx=17.4, gy=11.9))

    def round(self, number=1):
        self.send("clean" if number == 1 else "recheck.rewash")
        self.answer()
        return self.wait(lambda s: s["phase"] == "recheck_decision" and not s["busy"]
            and len(s["rounds"]) == number)

    def ready(self, target_id="T3"):
        self.scan()
        self.round()
        self.send("target.enter", dict(id=target_id))

    def zero(self):
        self.send("zero")
        self.answer()
        return self.idle()

    def jog(self, dx, dy, steps):
        self.send("arm")
        self.send("jog", dict(dx=dx, dy=dy, steps=steps))
        self.answer()
        state = self.idle()
        self.assertFalse(state["armed"])
        self.assertIsNone(state["error"])
        return state

    def target(self, target_id="T3"):
        return next(t for t in self.bridge.snapshot()["targets"] if t["id"] == target_id)

    def reject(self, action, args, code):
        before = copy.deepcopy(self.bridge.snapshot()["targets"])
        with self.assertRaises(IntentError) as caught:
            self.send(action, args)
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(self.bridge.snapshot()["targets"], before)

    def test_untreated_two_round_script_keeps_all_delta4_numbers(self):
        self.scan()
        first = self.round()
        self.assertEqual(first["recheck"]["mean_rate_display"], 75)
        self.assertEqual(first["recheck"]["below_ids"], ["T3", "T6"])
        expected = {"T1": (120, 0, 100), "T2": (86, 3, 97), "T3": (210, 122, 42),
            "T5": (64, 0, 100), "T6": (150, 98, 35)}
        for row in first["recheck"]["per_target"]:
            self.assertEqual((row["area_before"], row["area_after"], row["rate_display"]), expected[row["id"]])
            self.assertAlmostEqual(row["rate"], (1 - row["area_after"] / row["area_before"]) * 100)
        second = self.round(2)
        self.assertEqual(second["recheck"]["mean_rate_display"], 98)
        self.assertEqual(second["recheck"]["below_ids"], [])
        self.assertEqual([(r["id"], r["area_after"], r["rate_display"]) for r in second["recheck"]["per_target"]],
            [("T3", 8, 96), ("T6", 0, 100)])
        t3 = self.target()
        self.assertEqual([(h["round"], h["source"]) for h in t3["history"]],
            [(0, "脚本轮次"), (1, "脚本轮次"), (2, "脚本轮次")])
        self.assertEqual(t3["latest"], t3["history"][-1])

    def test_t3_jog_spray_recheck_uses_original_chain_and_adds_two_history_rows(self):
        self.ready()
        self.assertAlmostEqual(self.bridge.snapshot()["treatment"]["distance_mm"], math.hypot(.45, -.30))
        self.zero()
        # No arm means the existing JogController rejects the attempt.
        self.send("jog", dict(dx=-1, dy=0, steps=128))
        self.assertEqual(self.idle()["treatment"]["delta_mm"], dict(x=0, y=0))
        self.jog(-1, 0, 128)
        state = self.jog(0, -1, 96)
        treatment = state["treatment"]
        self.assertEqual(treatment["ledger_delta_mm"], dict(x=-.4, y=-.3))
        self.assertEqual(treatment["delta_mm"], dict(x=-.4, y=.3))
        self.assertLessEqual(treatment["distance_mm"], .1)
        before = self.target()
        rounds = copy.deepcopy(state["rounds"])
        # Mock spray does not call even the fake motion/serial channel.
        with patch.object(self.bridge.sink, "jog", side_effect=AssertionError("spray cannot jog")), \
                patch.object(self.bridge.serial, "factory", side_effect=AssertionError("spray cannot open serial")):
            self.send("target.spray", dict(id="T3"))
            self.send("target.recheck", dict(id="T3"))
        after = self.target()
        self.assertEqual(len(after["history"]), len(before["history"]) + 2)
        self.assertEqual([r["source"] for r in after["history"][-2:]], ["处理台点喷", "单目标复检"])
        self.assertAlmostEqual(after["latest"]["area_after"], 122 * .3)
        self.assertAlmostEqual(after["latest"]["rate"], (1 - 122 * .3 / 210) * 100)
        self.assertEqual(after["history"][-2]["reduction_fraction"], .7)
        self.assertEqual(self.bridge.snapshot()["rounds"], rounds)
        current = next(r for r in self.bridge.snapshot()["recheck"]["per_target"] if r["id"] == "T3")
        self.assertEqual(current["area_after"], after["latest"]["area_after"])
        self.assertEqual(current["source"], "单目标复检")
        self.assertEqual(after["verdicts"], before["verdicts"])

    def test_far_spray_only_removes_ten_percent(self):
        self.ready()
        self.assertGreater(self.bridge.snapshot()["treatment"]["distance_mm"], .3)
        self.send("target.spray", dict(id="T3"))
        latest = self.target()["latest"]
        self.assertEqual(latest["reduction_fraction"], .1)
        self.assertAlmostEqual(latest["area_after"], 122 * .9)
        self.assertFalse(latest["passed"])

    def test_middle_band_and_inclusive_boundaries(self):
        self.ready()
        self.zero()
        # T3: (.45,-.30) + (-.15,+.30) = (.30,0).
        self.jog(-1, 0, 48)
        self.jog(0, -1, 96)
        self.send("target.spray", dict(id="T3"))
        self.assertEqual(self.target()["latest"]["reduction_fraction"], .4)
        self.assertAlmostEqual(self.target()["latest"]["area_after"], 122 * .6)
        # A further -.20 in X reaches the inclusive .10 near boundary.
        self.jog(-1, 0, 64)
        self.send("target.spray", dict(id="T3"))
        self.assertEqual(self.target()["latest"]["reduction_fraction"], .7)
        self.assertAlmostEqual(self.target()["latest"]["area_after"], 122 * .6 * .3)

    def test_continuous_treatment_success_updates_below_ids_without_changing_round_mean(self):
        self.ready()
        self.zero()
        self.jog(-1, 0, 128)
        self.jog(0, -1, 96)
        for _ in range(2):
            self.send("target.spray", dict(id="T3"))
            self.send("target.recheck", dict(id="T3"))
        state = self.bridge.snapshot()
        self.assertTrue(self.target()["latest"]["passed"])
        self.assertEqual(state["recheck"]["below_ids"], ["T6"])
        self.assertEqual(state["recheck"]["mean_rate_display"], 75)
        self.assertEqual(state["rounds"][0]["below_ids"], ["T3", "T6"])

    def test_geometry_centroid_offset_and_area_units(self):
        self.scan(legacy_t6=False)
        geometry = dict(shape="polygon", points=[[600, 400], [760, 400], [600, 520]])
        self.send("target.annotate", dict(geometry=geometry))
        t6 = self.target("T6")
        self.assertEqual(t6["history"][0]["area_unit"], "mm2")
        self.assertAlmostEqual(t6["history"][0]["area_before"], 6)
        self.round()
        self.send("target.enter", dict(id="T6"))
        treatment = self.bridge.snapshot()["treatment"]
        self.assertAlmostEqual(treatment["reference_mm"]["x"], (600 + 760 + 600) / 3 / 40)
        self.assertAlmostEqual(treatment["reference_mm"]["y"], (400 + 400 + 520) / 3 / 40)
        self.assertEqual(treatment["initial_offset_mm"], dict(x=-.38, y=.22))
        self.assertEqual(self.target()["latest"]["area_unit"], "mock_script_area")

    def test_validation_busy_stopped_excluded_and_missing_target_are_atomic(self):
        self.scan()
        self.reject("target.enter", dict(id=True), "INVALID_ARGS")
        self.reject("target.enter", dict(id="T99"), "TARGET_UNKNOWN")
        self.send("target.enter", dict(id="T3"))
        self.assertTrue(self.bridge.snapshot()["treatment"]["readonly"])
        self.reject("target.spray", dict(id="T3"), "RECHECK_REQUIRED")
        self.send("target.leave")
        self.send("clean")
        self.wait(lambda s: s["confirmation"])
        for action in ("target.enter", "target.spray", "target.recheck"):
            self.reject(action, dict(id="T3"), "BUSY")
        self.answer()
        self.wait(lambda s: s["phase"] == "recheck_decision" and not s["busy"])
        self.send("target.enter", dict(id="T4"))
        self.assertTrue(self.bridge.snapshot()["treatment"]["readonly"])
        for action in ("target.spray", "target.recheck"):
            self.reject(action, dict(id="T4"), "TARGET_EXCLUDED")
        self.send("target.enter", dict(id="T3"))
        self.reject("target.spray", dict(id="T3", area_after=0), "INVALID_ARGS")
        self.reject("target.spray", dict(id="T6"), "TREATMENT_REQUIRED")
        self.send("stop")
        for action in ("target.enter", "target.spray", "target.recheck"):
            self.reject(action, dict(id="T3"), "STOPPED")
        self.send("target.leave")
        state = self.bridge.snapshot()
        self.assertIsNone(state["treatment"])
        self.assertTrue(state["stopped"], "leaving a page must not clear STOP or restore a reference")

    def test_done_treatment_persists_current_history_and_preserves_generated_report(self):
        self.ready()
        self.send("target.leave")
        self.send("recheck.finish")
        state = self.bridge.snapshot()
        original_report = copy.deepcopy(state["report"])
        report_path = next(self.root.glob("report_*.json"))
        original_bytes = report_path.read_bytes()
        self.send("target.enter", dict(id="T3"))
        self.send("target.spray", dict(id="T3"))
        self.send("target.recheck", dict(id="T3"))
        state = self.bridge.snapshot()
        self.assertEqual(state["report"], original_report)
        self.assertEqual(report_path.read_bytes(), original_bytes)
        saved = self.bridge.load_report("session_state.json")
        current = next(t for t in saved["targets"] if t["id"] == "T3")
        self.assertEqual(current["latest"], self.target()["latest"])
        self.assertEqual(saved["report"], original_report)
        self.assertEqual(saved["rounds"], original_report["rounds"])
        self.assertEqual(self.bridge.load_report(report_path), original_report)
        self.assertFalse(state["armed"])
        self.send("target.leave")
        self.send("recheck.rewash")
        self.answer()
        self.wait(lambda s: len(s["rounds"]) == 2 and not s["busy"])

    def test_legacy_archive_history_backfill_is_read_only_and_uses_script_rows(self):
        path = Path(__file__).with_name("report_d3deeb3356d99359-delta4.json")
        legacy = json.loads(path.read_text(encoding="utf-8"))
        before = copy.deepcopy(legacy)
        normalized = normalize_target_history(legacy)
        self.assertEqual(legacy, before)
        self.assertEqual(normalized["rounds"], legacy["rounds"])
        t6 = next(t for t in normalized["targets"] if t["id"] == "T6")
        self.assertEqual([(h["round"], h["area_after"], h["source"]) for h in t6["history"]],
            [(0, 150, "脚本轮次"), (1, 98, "脚本轮次"), (2, 0, "脚本轮次")])
        self.assertEqual(t6["latest"]["rate_display"], 100)
        destination = self.root / "report_legacy.json"
        destination.write_text(json.dumps(legacy), encoding="utf-8")
        self.assertEqual(self.bridge.load_report(destination), normalized)

    def test_archive_reader_rejects_external_invalid_and_non_mock_files(self):
        self.scan()
        with tempfile.TemporaryDirectory(prefix="mcv_delta8_external_") as external:
            outside = Path(external) / "report_external.json"
            outside.write_text(json.dumps(dict(protocol=VERSION, mode="mock", targets=[])), encoding="utf-8")
            with self.assertRaises(IntentError) as caught:
                self.bridge.load_report(outside)
            self.assertEqual(caught.exception.code, "ARCHIVE_DENIED")
        destination = self.root / "report_bad.json"
        for data in ({"protocol": VERSION, "mode": "real", "targets": []},
                {"protocol": VERSION, "mode": "mock", "targets": [None]},
                {"protocol": VERSION, "mode": "mock", "targets": [{"id": "T1", "history": [None]}]},
                {"protocol": VERSION, "mode": "mock", "targets": [{"id": "T1", "area_before": 0}]}):
            destination.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(IntentError) as caught:
                self.bridge.load_report(destination)
            self.assertEqual(caught.exception.code, "INVALID_ARCHIVE")

    def test_duplicate_spray_is_idempotent_and_snapshot_history_is_detached(self):
        self.ready()
        request_id = str(uuid4())
        self.assertFalse(self.send("target.spray", dict(id="T3"), request_id)["duplicate"])
        target = self.target()
        self.assertTrue(self.send("target.spray", dict(id="T3"), request_id)["duplicate"])
        self.assertEqual(self.target(), target)
        with self.assertRaises(IntentError) as caught:
            self.send("target.recheck", dict(id="T3"), request_id)
        self.assertEqual(caught.exception.code, "REQUEST_ID_REUSED")
        target["history"][-1]["area_after"] = 0
        self.assertNotEqual(self.target()["history"][-1]["area_after"], 0)

    def test_enter_restarts_scripted_offset_and_zero_only_rebinds_existing_ledger(self):
        self.ready()
        self.zero()
        self.jog(-1, 0, 128)
        moved = self.bridge.snapshot()
        self.assertEqual(moved["position"]["x_steps"], -128)
        self.assertEqual(moved["treatment"]["delta_mm"]["x"], -.4)
        self.send("target.leave")
        self.send("target.enter", dict(id="T3"))
        state = self.bridge.snapshot()
        self.assertEqual(state["position"]["x_steps"], -128)
        self.assertEqual(state["treatment"]["delta_mm"], dict(x=0, y=0))
        self.assertAlmostEqual(state["treatment"]["distance_mm"], math.hypot(.45, -.3))
        self.zero()
        state = self.bridge.snapshot()
        self.assertEqual(state["position"]["x_steps"], 0)
        self.assertEqual(state["treatment"]["delta_mm"], dict(x=0, y=0))


if __name__ == "__main__":
    unittest.main()
