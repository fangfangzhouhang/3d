"""Delta 7 Mock Bridge integration; no real camera, serial port, PIN, or hardware.

These tests live in webui/docs so the historical test/ inventory stays immutable.
Run from MicroCleaningVision with unittest discover -s webui/docs
-p test_annotation_bridge_delta7.py -v.
"""
from __future__ import annotations

import copy
import json
import math
from pathlib import Path
import tempfile
import time
import unittest
from uuid import uuid4

from demo.web_bridge import Bridge, IntentError, MOCK_AREA_BEFORE, MOCK_AREA_AFTER, VERSION


CIRCLE = dict(shape="circle", cx=400, cy=300, r=40)
RECT = dict(shape="rect", points=[[300, 200], [500, 200], [500, 300], [300, 300]])
ELLIPSE = dict(shape="ellipse", points=[[300, 200], [500, 200], [500, 300], [300, 300]])
POLYGON = dict(shape="polygon", points=[[300, 200], [500, 200], [400, 400]])


class AnnotationBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="mcv_delta7_annotation_")
        self.root = Path(self.temp.name)
        config = self.root / "kiosk.json"
        config.write_text(json.dumps({"pin": None}), encoding="utf-8")
        self.bridge = Bridge(self.root, timeout=2, tick=.01, config_path=config)
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.bridge.close)

    def send(self, action, args=None, request_id=None):
        return self.bridge.submit(dict(protocol=VERSION, request_id=request_id or str(uuid4()),
                                       intent=action, args=args or {}))

    def wait(self, predicate, timeout=8):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            state = self.bridge.snapshot()
            if predicate(state):
                return state
            time.sleep(.01)
        self.fail("Mock bridge did not reach the expected phase")

    def scan(self):
        self.send("camera.open")
        self.send("detect")
        return self.wait(lambda s: s["phase"] == "review" and not s["busy"])

    def answer(self):
        state = self.wait(lambda s: s["confirmation"] is not None)
        self.send("confirm", dict(id=state["confirmation"]["id"], answer=True))

    def round(self, number=1):
        self.send("clean" if number == 1 else "recheck.rewash")
        self.answer()
        return self.wait(lambda s: s["phase"] == "recheck_decision" and len(s["rounds"]) == number and not s["busy"])

    def ledger(self):
        state = self.bridge.snapshot()
        return {key: copy.deepcopy(state[key]) for key in (
            "phase", "selected", "targets", "target_count", "manual_count", "included_count",
            "excluded_count", "rounds", "report", "revision", "error")}

    def reject_unchanged(self, args, code=None):
        before = self.ledger()
        with self.assertRaises(IntentError) as error:
            self.send("target.annotate", args)
        if code:
            self.assertEqual(error.exception.code, code)
        self.assertEqual(self.ledger(), before)

    def test_annotate_adds_one_manual_circle_with_analytic_area_and_counters(self):
        original = self.scan()["targets"]
        self.send("target.annotate", dict(geometry=CIRCLE))
        state = self.bridge.snapshot()
        target = state["targets"][-1]
        self.assertEqual((target["id"], target["source"], target["shape"]), ("T6", "manual", "circle"))
        self.assertAlmostEqual(target["area_before"], math.pi)
        self.assertAlmostEqual(target["area_px2"], math.pi * 1600)
        self.assertEqual((target["cx"], target["cy"], target["r"]), (400, 300, 40))
        self.assertNotIn("points", target)
        self.assertEqual((state["target_count"], state["manual_count"], state["included_count"]), (6, 1, 6))
        self.assertEqual(state["selected"], "T6")
        self.assertEqual(state["targets"][:5], original)

    def test_edit_is_in_place_preserves_review_decision_and_removes_opposite_geometry(self):
        self.scan()
        self.send("target.annotate", dict(geometry=CIRCLE))
        self.send("target.review", dict(id="T6", included=False))
        prior = self.bridge.snapshot()["targets"][-1]
        self.send("target.annotate", dict(id="T6", geometry=RECT))
        state = self.bridge.snapshot()
        target = state["targets"][-1]
        self.assertEqual(len(state["targets"]), 6)
        self.assertEqual(target["id"], "T6")
        for key in ("id", "source", "name", "included", "approved", "cleaned", "verdicts"):
            self.assertEqual(target[key], prior[key], key)
        self.assertEqual(target["points"], RECT["points"])
        self.assertAlmostEqual(target["area_before"], 12.5)
        for key in ("cx", "cy", "r"):
            self.assertNotIn(key, target)
        self.send("target.annotate", dict(id="T6", geometry=CIRCLE))
        target = self.bridge.snapshot()["targets"][-1]
        self.assertEqual(target["shape"], "circle")
        self.assertNotIn("points", target)
        self.assertFalse(target["included"])

    def test_detected_and_unknown_targets_cannot_be_reshaped(self):
        self.scan()
        self.reject_unchanged(dict(id="T1", geometry=RECT))
        self.reject_unchanged(dict(id="T999", geometry=RECT), "TARGET_UNKNOWN")

    def test_wrong_phase_busy_and_stopped_states_reject_without_ledger_effects(self):
        self.reject_unchanged(dict(geometry=CIRCLE), "INVALID_PHASE")
        self.send("camera.open")
        self.reject_unchanged(dict(geometry=CIRCLE), "INVALID_PHASE")
        self.send("detect")
        self.wait(lambda s: s["phase"] == "review" and not s["busy"])
        self.send("target.annotate", dict(geometry=CIRCLE))
        self.send("clean")
        self.wait(lambda s: s["confirmation"] is not None)
        # Waiting on the real clean confirmation is a busy state. Do not forge it.
        self.reject_unchanged(dict(id="T6", geometry=RECT))
        self.answer()
        self.wait(lambda s: s["phase"] == "recheck_decision" and not s["busy"])
        self.reject_unchanged(dict(id="T6", geometry=RECT), "INVALID_PHASE")
        self.send("recheck.finish")
        self.reject_unchanged(dict(id="T6", geometry=RECT), "INVALID_PHASE")
        self.send("stop")
        self.reject_unchanged(dict(id="T6", geometry=RECT), "STOPPED")

    def test_invalid_geometry_is_atomic_and_does_not_consume_a_target_id(self):
        self.scan()
        invalid = [
            None, {}, dict(shape="circle", cx=400, cy=300, r=0),
            dict(shape="circle", cx=400, cy=300, r=float("nan")),
            dict(shape="circle", cx=400, cy=300, r=40, points=[]),
            dict(shape="polygon", points=[[0, 0], [10, 0]]),
            dict(shape="polygon", points=[[0, 0], [80, 60], [0, 60], [120, 0]]),
            dict(shape="rect", points=[[-1, 0], [20, 0], [20, 20], [-1, 20]]),
        ]
        for geometry in invalid:
            with self.subTest(geometry=geometry):
                self.reject_unchanged(dict(geometry=geometry))
        self.send("target.annotate", dict(geometry=RECT))
        self.assertEqual(self.bridge.snapshot()["targets"][-1]["id"], "T6")

    def test_legacy_target_add_and_all_script_targets_remain_unmigrated(self):
        self.scan()
        self.send("target.add", dict(gx=17.4, gy=11.9))
        state = self.bridge.snapshot()
        self.assertEqual(state["targets"][-1]["area_before"], 150)
        for target in state["targets"]:
            for field in ("shape", "points", "cx", "cy", "r"):
                self.assertNotIn(field, target)
        self.send("target.review", dict(id="T4", included=False))
        first = self.round()["recheck"]
        self.assertEqual(first["mean_rate_display"], 75)
        self.assertEqual(next(t for t in first["per_target"] if t["id"] == "T6")["area_after"], 98)
        second = self.round(2)["recheck"]
        self.assertEqual(second["mean_rate_display"], 98)

    def test_geometry_t6_uses_unchanged_script_residual_ratios_both_rounds(self):
        self.scan()
        self.send("target.annotate", dict(geometry=RECT))
        self.send("target.review", dict(id="T4", included=False))
        expected_before = 12.5
        for number, display, mean, after in ((1, 35, 75, 98), (2, 100, 98, 0)):
            state = self.round(number)
            target = next(t for t in state["recheck"]["per_target"] if t["id"] == "T6")
            self.assertAlmostEqual(target["area_before"], expected_before)
            self.assertAlmostEqual(target["area_after"], expected_before * after / 150)
            self.assertAlmostEqual(target["area_after"] / target["area_before"], after / 150, places=14)
            self.assertAlmostEqual(target["rate"], (1 - after / 150) * 100, places=12)
            self.assertEqual(target["rate_display"], display)
            self.assertEqual(target["passed"], number == 2)
            self.assertEqual(state["recheck"]["mean_rate_display"], mean)
        self.assertEqual(MOCK_AREA_BEFORE, {"T1": 120, "T2": 86, "T3": 210, "T5": 64, "T6": 150})
        self.assertEqual(MOCK_AREA_AFTER, ({"T2": 3, "T3": 122, "T6": 98}, {"T3": 8}))

    def test_session_snapshot_and_archive_keep_circle_points_mutually_exclusive(self):
        self.scan()
        self.send("target.annotate", dict(geometry=CIRCLE))
        self.send("target.annotate", dict(geometry=ELLIPSE))
        state = self.bridge.snapshot()
        state["targets"][-1]["points"][0][0] = -999
        self.assertEqual(self.bridge.snapshot()["targets"][-1]["points"], ELLIPSE["points"])
        self.round()
        self.send("recheck.finish")
        report = self.bridge.snapshot()["report"]
        files = list(self.root.glob("report_*.json"))
        self.assertEqual(len(files), 1)
        self.assertEqual(json.loads(files[0].read_text(encoding="utf-8")), report)
        manual = {t["id"]: t for t in report["targets"] if t["source"] == "manual"}
        self.assertEqual(manual["T6"]["shape"], "circle")
        self.assertNotIn("points", manual["T6"])
        self.assertEqual(manual["T7"]["shape"], "ellipse")
        self.assertEqual(manual["T7"]["points"], ELLIPSE["points"])
        for field in ("cx", "cy", "r"):
            self.assertNotIn(field, manual["T7"])

    def test_duplicate_request_is_idempotent_and_changed_reuse_is_rejected(self):
        self.scan()
        request_id = str(uuid4())
        self.assertFalse(self.send("target.annotate", dict(geometry=POLYGON), request_id)["duplicate"])
        before = self.ledger()
        self.assertTrue(self.send("target.annotate", dict(geometry=POLYGON), request_id)["duplicate"])
        self.assertEqual(self.ledger(), before)
        with self.assertRaises(IntentError) as error:
            self.send("target.annotate", dict(geometry=CIRCLE), request_id)
        self.assertEqual(error.exception.code, "REQUEST_ID_REUSED")
        self.assertEqual(self.ledger(), before)


if __name__ == "__main__":
    unittest.main()
