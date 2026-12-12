"""Regression tests for audit R1–R3, using just a temporary Mock session."""
import json
from pathlib import Path
import tempfile
import time
import unittest
from uuid import uuid4

from demo.web_bridge import Bridge, VERSION
from microcleaning.contracts import ExecutionReceipt, NextRoute, Observation
from microcleaning.vision.verification import verify_area_change


class SessionRecovery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = self.root / "kiosk.json"
        self.config.write_text("{}", encoding="utf-8")
        self.path = self.root / "session_state.json"
        self.open_bridge()

    def open_bridge(self):
        self.bridge = Bridge(self.root, config_path=self.config, tick=.01)
        self.addCleanup(self.bridge.close)

    def send(self, action, **args):
        self.bridge.submit(dict(protocol=VERSION, intent=action, args=args, request_id=str(uuid4())))

    def wait(self, *, pending=False):
        end = time.monotonic() + 5
        while time.monotonic() < end:
            state = self.bridge.snapshot()
            if (state["confirmation"] if pending else not state["busy"]):
                return state
            time.sleep(.01)
        self.fail("Mock did not reach expected state")

    def test_recheck_reopens_with_original_targets_and_frame(self):
        self.send("camera.open")
        self.send("detect")
        self.wait()
        self.send("clean")
        self.send("confirm", id=self.wait(pending=True)["confirmation"]["id"], answer=True)
        first = self.wait()
        self.assertEqual(first["recheck"]["below_ids"], ["T3"])
        self.bridge.close()
        self.open_bridge()
        state = self.bridge.snapshot()
        self.assertEqual(state["phase"], "recheck_decision")
        self.assertEqual(state["step"], 6)
        self.assertEqual(state["targets"], first["targets"])
        self.assertEqual(state["rounds"], first["rounds"])
        self.assertTrue(state["frame"].startswith("data:image/svg+xml;base64,"))
        self.assertEqual(state["panorama"]["frame"], state["frame"])
        self.assertFalse(state["armed"])

    def test_legacy_review_rebuilds_illustration(self):
        self.send("camera.open")
        self.send("detect")
        self.wait()
        self.bridge.close()
        data = json.loads(self.path.read_text(encoding="utf-8"))
        data.pop("step", None)
        self.path.write_text(json.dumps(data), encoding="utf-8")
        self.open_bridge()
        state = self.bridge.snapshot()
        self.assertEqual((state["phase"], state["step"]), ("review", 2))
        self.assertTrue(state["panorama"]["frame"])

    def test_reset_round_trip_and_old_empty_object(self):
        self.send("reset")
        self.bridge.close()
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertIsNone(data["panorama"])
        data["panorama"] = {}
        self.path.write_text(json.dumps(data), encoding="utf-8")
        self.open_bridge()
        self.send("camera.open")
        self.assertIsNone(self.bridge.snapshot()["panorama"])
        self.assertTrue(self.bridge.snapshot()["frame"])
        self.send("adjust.enter")
        self.assertTrue(self.bridge.snapshot()["adjustment"]["active"])


class AreaValidity(unittest.TestCase):
    def test_bad_areas_are_not_success(self):
        o = Observation("o", "t", "now", "f", "img", 1, 1, 1, (), "v")
        r = ExecutionReceipt("a", "mock", "s", "t", None, 0, 0, "c", "i", True)
        for before, after in [(0, 0), (-1, 2), (100, -1), (100, float("nan")),
                              (float("inf"), 0), (True, 0), (100, False)]:
            with self.subTest(before=before, after=after):
                result = verify_area_change(task_id="t", pre=o, post=o, receipt=r,
                                            pre_area_px=before, post_area_px=after)
                self.assertIs(result.next_route, NextRoute.HUMAN)
                self.assertIsNone(result.removal_rate)
