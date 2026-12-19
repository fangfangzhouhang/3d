"""Logon, automatic scanner and local readiness checks using disposable data."""
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import launcher
import server
from test_auto_receipts import FakePipeline


class ReceiverHealthTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.archive = Path(tmp.name)
        self.root = self.archive / "cured_uncured_v1"
        self.store = server.Store(self.root)
        self.app = server.Studio(self.store, self.archive, FakePipeline())
        self.addCleanup(self.app.close)

    def test_logon_waits_for_existing_catalog_and_never_rebuilds_production(self):
        archive = self.archive / "late"
        root = archive / "cured_uncured_v1"
        def mount(delay):
            self.assertFalse(archive.exists())
            self.assertEqual(delay, 5)
            archive.mkdir()
            server.Store(root).ingest(archive)
        with patch.object(server, "ARCHIVE", archive), patch.object(server.time, "sleep", side_effect=mount) as wait:
            store = server.open_store(archive, 60)
        wait.assert_called_once()
        store.catalog.unlink()
        with self.assertRaises(FileNotFoundError):
            store.ingest(archive)
        self.assertFalse(store.catalog.exists())
        with self.assertRaises(FileNotFoundError):
            server.open_store(self.archive / "unknown", 0)

    def test_blocked_scan_does_not_block_state(self):
        self.app.ingest()
        blocked, release = threading.Event(), threading.Event()
        def stall(*args, **kwargs):
            blocked.set()
            release.wait(5)
            return {"total": 0, "errors": []}
        with patch.object(self.store, "ingest", side_effect=stall):
            worker = threading.Thread(target=self.app.ingest)
            worker.start()
            try:
                self.assertTrue(blocked.wait(3))
                before = time.monotonic()
                self.assertEqual(self.app.state(True, "")["items"], [])
                self.assertLess(time.monotonic() - before, 2)
            finally:
                release.set()
                worker.join(3)
            self.assertFalse(worker.is_alive())

    def test_watcher_self_heals_after_startup_error_and_health_tracks_thread(self):
        self.assertFalse(self.app.receiver()["ready"])
        with patch.object(self.store, "ingest", side_effect=OSError("locked")):
            self.assertTrue(self.app.auto_scan()["unavailable"])
        self.assertEqual(self.app.receiver()["retrying"], 1)
        with patch.object(server, "ARCHIVE", self.archive):
            http = server.ReviewServer(self.app, "127.0.0.1", 0)
            serving = threading.Thread(target=http.serve_forever, args=(.05,), daemon=True)
            serving.start()
            scanner = threading.Thread(target=self.app.watch, args=(.05,), daemon=True)
            scanner.start()
            try:
                end = time.monotonic() + 5
                while not self.app.receiver()["ready"] and time.monotonic() < end:
                    time.sleep(.02)
                with patch.object(launcher, "URL", f"http://127.0.0.1:{http.server_port}/"):
                    state = launcher.status()
                self.assertTrue(state["ready"] and state["selection_only"] and state["last_scan"])
                self.assertEqual(state["issues"], 0)
                self.assertNotIn("csrf", state)
                self.assertNotIn("items", state)
                self.assertNotIn(str(self.archive), json.dumps(state))
            finally:
                self.app.stopping.set()
                scanner.join(2)
                http.shutdown()
                http.server_close()
                serving.join(2)
            self.assertFalse(self.app.receiver()["watch_active"])
            self.assertFalse(self.app.receiver()["ready"])

    def test_launcher_wont_reuse_wrong_library_simulation_legacy_or_disabled_watcher(self):
        self.app.ingest()
        self.app.watch_seconds = 60
        self.app.last_tick = time.monotonic()
        state = self.app.receiver()
        self.assertFalse(state["production"])
        with patch.object(server, "ARCHIVE", self.archive):
            self.assertTrue(self.app.receiver()["production"])
            self.store._allow_simulated = True
            self.assertFalse(self.app.receiver()["production"])
        valid = dict(state, production=True)
        for bad in [state, {"local": True, "items": []}, dict(valid, protocol="old"),
                    dict(valid, watch_active=False), dict(valid, selection_only=False)]:
            with patch.object(launcher, "build_opener") as opener:
                opener.return_value.open.return_value = BytesIO(json.dumps(bad).encode())
                with self.assertRaises(SystemExit):
                    launcher.status()
        with patch.object(launcher, "build_opener") as opener:
            opener.return_value.open.side_effect = HTTPError("local", 404, "old", None, None)
            with self.assertRaises(SystemExit):
                launcher.status()

    def test_lost_receipt_directory_change_wakes_watcher(self):
        replies = self.archive / "dataset_receipts"
        replies.mkdir()
        self.app.ingest()
        saved = self.app.inbox_stamp
        replies.rename(self.archive / "restore")
        self.assertNotEqual(saved, self.app._inbox_stamp())

    def test_actual_state_has_no_migration_switch(self):
        self.app.ingest()
        self.assertTrue(self.app.state(True, "x")["receiver"]["selection_only"])
        with self.assertRaises(TypeError):
            self.app.ingest(include_unselected=True)


if __name__ == "__main__":
    unittest.main()
