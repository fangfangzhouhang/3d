"""Isolated kiosk submissions. No device, Drive share or real samples are used."""
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

try:
    import store
except ImportError:
    from experiments.llm_preannotate import store


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def read_json(path):
    return json.loads(path.read_bytes())


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.archive = Path(tmp.name) / "模拟共享"
        self.root = self.archive / "cured_uncured_v1"
        self.store = store.Store(self.root)
        self.store.ingest(self.archive)  # Establish the empty catalog before simulating write failures.
        self.token = "01ab" * 8
        self.receipts = self.archive / "dataset_receipts"
        self.receipt = self.receipts / (self.token + ".json")
        self.manifest, self.photos = self.make_group(1)
        self.group = self.manifest.parent.parent.name

    def make_group(self, number):
        group = f"grp-20261219-partA-{number}"
        folder = self.archive / "dataset_inbox" / group / "uncured"
        folder.mkdir(parents=True)
        manifest = folder / "part-partA__group.json"
        photos = []
        # Selection from five captures, kept in an order different from a directory scan.
        for i in (5, 1, 3):
            name = f"part-partA__camera-20261219T10300{i}Z-{number:09d}{i}.png"
            photo = folder / name
            Image.new("RGB", (24, 16), (40 * i, 35 * number, 31)).save(photo)
            write_json(photo.with_suffix(".json"), dict(source="camera", file=name, role="pre_develop"))
            photos.append(dict(file=name, sha256=sha256(photo.read_bytes()).hexdigest()))
        write_json(manifest, dict(group_id=group, category="未固化", design_id="d1", part_id="partA",
                                  batch_id="b1", resin_batch="r1",
                                  workbench=dict(submission_id=self.token, photos=photos)))
        return manifest, photos

    def assert_received(self):
        body = read_json(self.receipt)
        self.assertEqual(body["schema"], "mcv-workbench-receipt-v1")
        self.assertEqual(body["status"], "received")
        self.assertEqual(body["submission_id"], self.token)
        self.assertEqual(body["group_id"], self.group)
        self.assertEqual(body["count"], 3)
        self.assertCountEqual(body["photos"], self.photos)
        self.assertEqual(datetime.fromisoformat(body["received_at"].replace("Z", "+00:00")).utcoffset(),
                         timedelta(0))
        # A receipt promises that a fresh process can read each exact photo, not that a human approved it.
        reopened = store.Store(self.root)
        rows = reopened.items()
        self.assertCountEqual([r["id"] for r in rows], [p["sha256"] for p in self.photos])
        for row in rows:
            self.assertEqual((row["group"], row["source"], row["status"]), (self.group, "inbox", "pending"))
            self.assertFalse(row["human_verified"])
            self.assertEqual(sha256(reopened.image_path(row["id"]).read_bytes()).hexdigest(), row["id"])

    def assert_not_received(self):
        self.assertEqual(store.Store(self.root).items(), [])
        for path in self.receipts.glob("*.json"):
            self.assertNotEqual(read_json(path).get("status"), "received")

    def test_selected_images_persist_once_and_receipt_is_stable(self):
        self.assertEqual(self.store.ingest(self.archive)["added"], 3)
        self.assert_received()
        first = self.receipt.read_bytes()
        self.assertEqual(store.Store(self.root).ingest(self.archive)["added"], 0)
        self.assertEqual(self.receipt.read_bytes(), first)
        self.assert_received()

    def test_old_manifest_still_imports_without_receipt(self):
        data = read_json(self.manifest)
        del data["workbench"]
        write_json(self.manifest, data)
        self.assertEqual(self.store.ingest(self.archive)["added"], 0)
        self.assertEqual(self.store.ingest(self.archive, include_unselected=True)["added"], 3)
        self.assertEqual(list(self.receipts.glob("*.json")), [])

    def test_another_group_cannot_claim_the_same_submission(self):
        self.store.ingest(self.archive)
        original = self.receipt.read_bytes()
        self.make_group(2)
        self.assertEqual(store.Store(self.root).ingest(self.archive)["added"], 0)
        self.assertEqual(self.receipt.read_bytes(), original)
        self.assert_received()

    def test_missing_sidecar_then_retry(self):
        sidecar = (self.manifest.parent / self.photos[-1]["file"]).with_suffix(".json")
        saved = sidecar.read_bytes()
        sidecar.unlink()
        self.store.ingest(self.archive)
        self.assert_not_received()
        sidecar.write_bytes(saved)
        self.store.ingest(self.archive)
        self.assert_received()

    def test_directory_has_an_unselected_photo(self):
        data = read_json(self.manifest)
        data["workbench"]["photos"].pop()
        write_json(self.manifest, data)
        self.store.ingest(self.archive)
        self.assert_not_received()

    def test_missing_selected_photo_and_its_sidecar(self):
        photo = self.manifest.parent / self.photos[-1]["file"]
        photo.unlink()
        photo.with_suffix(".json").unlink()
        self.store.ingest(self.archive)
        self.assert_not_received()

    def test_hashes_must_match_individual_filenames(self):
        data = read_json(self.manifest)
        a, b, _ = data["workbench"]["photos"]
        a["sha256"], b["sha256"] = b["sha256"], a["sha256"]
        write_json(self.manifest, data)
        self.store.ingest(self.archive)
        self.assert_not_received()

    def test_duplicate_manifest_row_does_not_count_as_a_photo(self):
        data = read_json(self.manifest)
        rows = data["workbench"]["photos"]
        rows.append(rows[0])
        write_json(self.manifest, data)
        self.store.ingest(self.archive)
        self.assert_not_received()

    def test_corrupt_png_even_with_matching_hash(self):
        data = read_json(self.manifest)
        row = data["workbench"]["photos"][0]
        photo = self.manifest.parent / row["file"]
        photo.write_bytes(b"not a PNG")
        row["sha256"] = sha256(photo.read_bytes()).hexdigest()
        write_json(self.manifest, data)
        self.store.ingest(self.archive)
        self.assert_not_received()

    def test_invalid_submission_ids_never_produce_an_output_path(self):
        data = read_json(self.manifest)
        for bad in ("../outside", self.token.upper(), "0" * 31, "z" * 32, None):
            with self.subTest(submission=bad):
                data["workbench"]["submission_id"] = bad
                write_json(self.manifest, data)
                self.store.ingest(self.archive)
                self.assert_not_received()
                self.assertFalse((self.archive / "outside.json").exists())

    def test_index_failure_never_sends_success_and_can_retry(self):
        def fail_publish(_):
            self.assert_not_received()
            raise OSError("simulated interrupted catalog write")

        with patch.object(self.store, "_publish", side_effect=fail_publish) as publish:
            try:
                self.store.ingest(self.archive)
            except OSError:
                pass
            self.assertTrue(publish.called)
        self.assert_not_received()
        store.Store(self.root).ingest(self.archive)
        self.assert_received()

    def test_lost_receipt_is_restored_on_rescan(self):
        self.store.ingest(self.archive)
        self.receipt.unlink()
        self.assertEqual(store.Store(self.root).ingest(self.archive)["added"], 0)
        self.assert_received()

    def test_rehearsal_cannot_be_imported_to_an_ordinary_store(self):
        manifest = read_json(self.manifest)
        manifest["simulation_only"] = True
        write_json(self.manifest, manifest)
        self.store.ingest(self.archive)
        self.assert_not_received()
        self.assertEqual(read_json(self.receipt)["status"], "rejected")
        del manifest["simulation_only"]
        write_json(self.manifest, manifest)
        meta = self.manifest.parent / self.photos[0]["file"]
        sidecar = meta.with_suffix(".json")
        write_json(sidecar, dict(read_json(sidecar), original_source="mock"))
        self.store.ingest(self.archive)
        self.assert_not_received()

    def test_reply_write_failure_does_not_require_reimport(self):
        with patch.object(store, "_write_receipt", side_effect=OSError("offline")):
            stats = self.store.ingest(self.archive)
        self.assertEqual(stats["added"], 3)
        self.assertTrue(stats["errors"])
        self.assertFalse(self.receipt.exists())
        self.assertEqual(self.store.ingest(self.archive)["added"], 0)
        self.assert_received()

    def test_no_receipt_if_index_write_returns_without_persisting(self):
        with patch.object(self.store, "_publish"):
            with self.assertRaises(ValueError):
                self.store.ingest(self.archive)
        self.assert_not_received()

    def test_changed_selection_does_not_replace_previous_receipt(self):
        self.store.ingest(self.archive)
        proof = self.receipt.read_bytes()
        manifest = read_json(self.manifest)
        photo = manifest["workbench"]["photos"].pop()
        write_json(self.manifest, manifest)
        image = self.manifest.parent / photo["file"]
        image.unlink()
        image.with_suffix(".json").unlink()
        stats = self.store.ingest(self.archive)
        self.assertTrue(stats["errors"])
        self.assertEqual(proof, self.receipt.read_bytes())
        self.assert_received()
