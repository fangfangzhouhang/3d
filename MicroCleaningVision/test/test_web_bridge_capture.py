"""Integration checks for photo receipts and the bridge's capture state."""

import base64
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from demo.capture_store import CaptureStore
from demo.run_package import export_image
from demo.web_bridge import Bridge, VERSION


class BridgeCaptureTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.output = self.root / "output"
        self.config = self.root / "kiosk.json"
        data_root = patch.dict("os.environ", {"MCV_DATA_DIR": str(self.root / "dataset")})
        data_root.start()
        self.addCleanup(data_root.stop)

    def make_bridge(self, **settings):
        self.config.write_text("{}", encoding="utf-8")
        self.config.with_name("kiosk.local.json").write_text(json.dumps(settings), encoding="utf-8")
        with patch("demo.web_bridge.CaptureStore", partial(CaptureStore, retry_seconds=.03)):
            bridge = Bridge(self.output, config_path=self.config, tick=.01)
        self.addCleanup(bridge.close)
        return bridge

    @staticmethod
    def intent(bridge, action, request_id=None):
        return bridge.submit(dict(protocol=VERSION, request_id=request_id or str(uuid4()),
                                  intent=action, args={}))

    def wait(self, predicate):
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(.015)
        self.fail("Mock state did not converge")

    def start_camera(self, bridge):
        self.intent(bridge, "camera.open")
        self.wait(lambda: bool(bridge.snapshot()["frame"]))
        return base64.b64decode(bridge.snapshot()["frame"].split(",", 1)[1])

    def test_default_relative_receipt_and_png_bytes_are_unchanged(self):
        bridge = self.make_bridge()
        frame = self.start_camera(bridge)
        rid = str(uuid4())
        receipt = self.intent(bridge, "camera.capture", rid)
        self.assertRegex(receipt["path"], r"^camera-captures/mock-\d{8}T\d{6}Z-[0-9a-f]{10}\.png$")
        self.assertEqual(set(receipt), {"accepted", "duplicate", "path", "evidence"})
        self.assertEqual(receipt["evidence"], "mock")
        self.assertEqual((self.output / receipt["path"]).read_bytes(), frame)
        self.assertEqual(self.intent(bridge, "camera.capture", rid), {"accepted": True, "duplicate": True})
        self.assertEqual(bridge.snapshot()["capture"], {
            "dir_active": str(self.output / "camera-captures"),
            "archive_enabled": False, "archive_ready": False, "archive_pending": 0,
        })

    def test_configured_local_directory_and_archive_copy_keep_the_same_png(self):
        local = self.root / "camera-local"
        archive = self.root / "archive"
        archive.mkdir()
        bridge = self.make_bridge(capture_dir=str(local), archive_dir=str(archive))
        frame = self.start_camera(bridge)
        receipt = self.intent(bridge, "camera.capture")
        file = Path(receipt["path"])
        self.assertEqual(file.parent, local)
        self.assertEqual(file.read_bytes(), frame)
        self.assertEqual(bridge.snapshot()["capture"]["dir_active"], str(local))
        self.wait(lambda: (archive / file.name).is_file() and bridge.snapshot()["capture"]["archive_pending"] == 0)
        self.assertEqual((archive / file.name).read_bytes(), frame)
        self.assertTrue(file.exists())
        self.assertTrue(bridge.snapshot()["capture"]["archive_ready"])

    def test_fallback_is_logged_and_offline_archive_retries_without_another_photo(self):
        unwritable = self.root / "not-a-directory"
        unwritable.write_text("fixture", encoding="utf-8")
        archive = self.root / "offline-archive"
        bridge = self.make_bridge(capture_dir=str(unwritable), archive_dir=str(archive))
        frame = self.start_camera(bridge)
        receipt = self.intent(bridge, "camera.capture")
        self.assertTrue(receipt["accepted"])
        file = self.output / receipt["path"]
        self.assertEqual(file.parent, self.output / "camera-captures")
        state = bridge.snapshot()
        self.assertEqual(state["capture"]["dir_active"], str(file.parent))
        self.assertEqual(state["capture"]["archive_pending"], 1)
        self.assertTrue(any("回退本机默认目录" in record["message"] for record in state["logs"]))
        self.assertEqual(file.read_bytes(), frame)
        archive.mkdir()
        self.wait(lambda: (archive / file.name).is_file() and bridge.snapshot()["capture"]["archive_pending"] == 0)
        self.assertEqual((archive / file.name).read_bytes(), frame)
        self.assertEqual(file.read_bytes(), frame)

    def test_slow_local_export_never_blocks_stop_or_state(self):
        entered, release = threading.Event(), threading.Event()

        def blocking_export(frame, destination):
            entered.set()
            if not release.wait(5):
                raise OSError("test export was never released")
            return export_image(frame, destination)

        with patch("demo.web_bridge.export_image", side_effect=blocking_export):
            bridge = self.make_bridge()
        self.start_camera(bridge)
        with ThreadPoolExecutor(max_workers=2) as pool:
            capture = pool.submit(self.intent, bridge, "camera.capture")
            try:
                self.assertTrue(entered.wait(2))
                self.assertTrue(pool.submit(self.intent, bridge, "stop").result(timeout=2)["accepted"])
                self.assertTrue(pool.submit(bridge.snapshot).result(timeout=2)["stopped"])
                self.assertFalse(capture.done())
            finally:
                release.set()
            self.assertTrue(capture.result(timeout=2)["accepted"])


if __name__ == "__main__":
    unittest.main()
