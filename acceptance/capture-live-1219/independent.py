"""Independent, synthetic selection-to-receipt checks. No hardware, network or real archive.

Supply --kiosk pointing to MicroCleaningVision and --workbench pointing to
experiments/llm_preannotate. Calls the real sender's persisted queue step and
the receiver's automatic scan in a deterministic order, without either GUI.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
from PIL import Image


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False), encoding="utf-8")


def read_json(path):
    return json.loads(path.read_bytes())


class ReceiptChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="mcv-independent-")
        self.addCleanup(tmp.cleanup)
        # Keep the receiver's process lock inside this temporary directory as well.
        self.enterContext(patch.object(tempfile, "tempdir", tmp.name))
        root = Path(tmp.name)
        self.archive = root / "synthetic-share"
        self.archive.mkdir()
        self.folder = root / "local" / "grp-20261219-abc-1"
        self.folder.mkdir(parents=True)
        self.name = "part-abc__camera-20261219T104001Z-0000000001.png"
        image = self.folder / self.name
        Image.new("RGB", (27, 17), (123, 45, 67)).save(image)
        self.raw = image.read_bytes()
        group = dict(group_id=self.folder.name, category="未固化", part_id="abc",
                     design_id="d", batch_id="b", resin_batch="r")
        original = dict(source="camera", role="pre_develop", notes="original", file=self.name)
        data = kiosk.read_selection(self.folder)
        kiosk.change(data, self.name, dict(notes="核对后保留", role="recheck", selected=True))
        kiosk.freeze(self.folder, group, {self.name: original}, data, [self.name], self.archive)
        self.frozen = data["submission"]
        self.wb = self.frozen["group"]["workbench"]
        self.assertRegex(self.wb["metadata_sha256"], r"^[a-f0-9]{64}$")
        self.receipt = self.archive / "dataset_receipts" / (self.wb["submission_id"] + ".json")
        self.inbox = self.archive / "dataset_inbox"
        self.record = self.inbox / self.folder.name / "uncured" / Path(self.name).with_suffix(".json")
        write_json(kiosk.metadata_path(self.folder), data)
        # Disable only the background thread. _step uses the real local queue records and publication code.
        self.queue = kiosk.SelectionQueue([], None, threading.Lock(), write_json, lambda: None, 1)
        self.addCleanup(self.queue.close)
        self.queue.archive = self.archive
        self.studio = server.Studio(server.Store(self.archive / "cured_uncured_v1"), self.archive, object())
        self.addCleanup(self.studio.close)
        self.assertFalse(self.queue._step(self.folder))
        self.assertEqual(self.local()["state"], "published")
        self.assertTrue(self.record.is_file())
        self.assertFalse(self.receipt.exists())

    def local(self):
        data = kiosk.read_selection(self.folder)
        self.assertEqual(data["submission"], self.frozen)
        return data

    def accept_once(self):
        report = self.studio.auto_scan()
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["added"], 1)
        self.assertTrue(self.queue._step(self.folder))
        data = self.local()
        self.assertEqual(data["state"], "received")
        proof = read_json(self.receipt)
        self.assertEqual(data["receipt"], proof)
        self.assertEqual(proof["submission_id"], self.wb["submission_id"])
        self.assertEqual(proof["metadata_sha256"], self.wb["metadata_sha256"])
        self.assertEqual(proof["count"], 1)
        digest = sha256(self.raw).hexdigest()
        self.assertEqual(proof["photos"], [dict(file=self.name, sha256=digest)])
        before = self.receipt.read_bytes()
        repeated = self.studio.auto_scan()
        self.assertEqual(repeated["errors"], [])
        self.assertEqual(repeated["added"], 0)
        self.assertEqual(self.receipt.read_bytes(), before)
        items = self.studio.store.items()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["id"], digest)
        self.assertEqual(self.studio.store.image_path(digest).read_bytes(), self.raw)
        self.assertEqual(items[0]["capture"]["role"], "recheck")
        self.assertEqual(items[0]["capture"]["notes"], "核对后保留")
        self.assertFalse(items[0]["human_verified"])
        self.assertFalse(items[0]["train_allowed"])

    def test_normal(self):
        self.accept_once()

    def test_published_group_lost_before_receipt(self):
        self.inbox.rename(self.archive / "unavailable-inbox")
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not self.record.exists():
            self.assertFalse(self.queue._step(self.folder))
            if not self.record.exists():
                time.sleep(0.1)
        self.assertTrue(self.record.exists(), "published group was not automatically republished")
        self.assertEqual(self.local()["state"], "published")
        self.accept_once()

    def test_damaged_utc_visible_on_both_ends(self):
        report = self.studio.auto_scan()
        self.assertEqual(report["added"], 1)
        proof = read_json(self.receipt)
        del proof["received_at"]
        write_json(self.receipt, proof)
        damaged = self.receipt.read_bytes()
        for _ in range(3):
            report = self.studio.auto_scan()
            self.assertTrue(any(e["name"] == self.folder.name and "回执" in e["reason"]
                                for e in report["errors"]), report)
            self.assertGreater(self.studio.receiver()["issues"], 0)
            self.assertFalse(self.queue._step(self.folder))
            self.assertEqual(self.local()["state"], "issue")
            self.assertTrue(self.local()["reason"])
            self.assertEqual(self.receipt.read_bytes(), damaged)
            self.assertEqual(len(self.studio.store.items()), 1)

    def reject_stale_record(self):
        old = read_json(self.record)
        old.update(role="pre_develop", notes="original")
        write_json(self.record, old)
        report = self.studio.auto_scan()
        self.assertTrue(report["errors"])
        self.assertEqual(report["added"], 0)
        self.assertEqual(self.studio.store.items(), [])
        self.assertEqual(read_json(self.receipt)["status"], "rejected")
        self.assertFalse(self.queue._step(self.folder))
        self.assertEqual(self.local()["state"], "rejected")
        self.assertTrue(self.local()["reason"])

    def test_stale_role_and_notes_rejected(self):
        self.reject_stale_record()

    def test_recovery_after_rejection(self):
        correct = self.record.read_bytes()
        self.reject_stale_record()
        # Simulate the correct sidecar arriving later. Keep the rejection receipt and same submission ID.
        self.record.write_bytes(correct)
        self.accept_once()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kiosk", type=Path, required=True)
    parser.add_argument("--workbench", type=Path, required=True)
    args = parser.parse_args()
    touch = args.kiosk.resolve(strict=True)
    review = args.workbench.resolve(strict=True)
    sys.path[:0] = [str(review), str(touch)]
    global kiosk, server
    from demo import capture_selection as kiosk
    import server
    for module, expected in ((kiosk, touch / "demo/capture_selection.py"), (server, review / "server.py"),
                             (sys.modules["store"], review / "store.py")):
        if Path(module.__file__).resolve() != expected.resolve(strict=True):
            parser.error(f"Unexpected module source: {module.__file__}")
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ReceiptChecks)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    ok = result.wasSuccessful() and result.testsRun == 5 and not result.skipped
    print(json.dumps(dict(synthetic_only=True, tests=result.testsRun, errors=len(result.errors),
                          failures=len(result.failures), skipped=len(result.skipped), passed=ok)))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
