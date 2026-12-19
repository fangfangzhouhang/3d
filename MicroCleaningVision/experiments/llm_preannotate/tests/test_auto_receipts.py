"""Production intake through Studio, using only generated PNGs in temporary shares."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import Store, Studio


class FakePipeline:
    def capabilities(self):
        return {"sam": False, "llm": False}

    def process(self, *args, **kwargs):
        raise AssertionError("Receipt processing must not run inference")


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def snapshot(folder):
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


class AutoReceiptTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.archive = Path(tmp.name) / "共享"
        self.root = self.archive / "cured_uncured_v1"
        self.receipts = self.archive / "dataset_receipts"
        self.token = "cafe" * 8
        self.receipt = self.receipts / f"{self.token}.json"
        self.manifest, self.images = self.group(1)
        self.selected = read(self.manifest)["workbench"]["photos"]
        self.studio = self.start()

    def start(self):
        app = Studio(Store(self.root), self.archive, FakePipeline())
        self.addCleanup(app.close)
        return app

    def group(self, number, selected=True):
        name = f"grp-20261219-partA-{number}"
        folder = self.archive / "dataset_inbox" / name / "uncured"
        folder.mkdir(parents=True)
        images = []
        for i in (1, 3, 5):
            path = folder / f"part-partA__camera-20261219T10400{i}Z-{number:09d}{i}.png"
            # No compression so we can substitute a different valid PNG of the exact same length.
            Image.new("RGB", (24, 16), (i * 31, 43 * number, 100)).save(path, compress_level=0)
            write(path.with_suffix(".json"), dict(source="camera", file=path.name, role="pre_develop"))
            images.append(path)
        info = dict(group_id=name, category="未固化", design_id="d1", part_id="partA",
                    batch_id="b1", resin_batch="r1")
        if selected:
            photos = [dict(file=p.name, sha256=sha256(p.read_bytes()).hexdigest()) for p in images]
            info["workbench"] = dict(submission_id=self.token, photos=photos)
        manifest = folder / "part-partA__group.json"
        write(manifest, info)
        return manifest, images

    def assert_pending(self):
        self.assertEqual(Store(self.root).items(), [])
        self.assertEqual(list(self.receipts.glob("*.json")), [], "a delay is not a rejection")

    def assert_received_once(self):
        self.assertEqual(self.studio.ingest()["added"], len(self.selected))
        proof = self.receipt.read_bytes()
        self.assertEqual(read(self.receipt)["status"], "received")
        self.assertCountEqual(read(self.receipt)["photos"], self.selected)
        self.assertEqual(self.studio.ingest()["added"], 0)
        self.assertEqual(self.receipt.read_bytes(), proof)
        self.assertCountEqual([p["id"] for p in Store(self.root).items()],
                              [p["sha256"] for p in self.selected])

    def assert_not_admitted(self):
        self.assertEqual(self.studio.ingest()["added"], 0)
        self.assertEqual(Store(self.root).items(), [])
        for path in self.receipts.glob("*.json"):
            self.assertEqual(read(path)["status"], "rejected")

    def test_only_explicit_migration_admits_old_groups_and_flat_photos(self):
        _, old = self.group(2, selected=False)
        flat = self.archive / "camera-20261219T104006Z-0000000006.png"
        Image.new("L", (24, 16), 91).save(flat)
        self.assert_received_once()
        proof = self.receipt.read_bytes()
        db = self.studio.store
        self.assertEqual(db.ingest(self.archive, include_unselected=True)["added"], len(old) + 1)
        prior = db.items()
        self.assertCountEqual([p["id"] for p in prior],
                              [sha256(p.read_bytes()).hexdigest() for p in [*self.images, *old, flat]])
        self.studio.close()
        reopened = self.start()
        self.assertEqual(reopened.ingest()["added"], 0)
        self.assertCountEqual(reopened.store.items(), prior)
        self.assertEqual(snapshot(self.receipts), {Path(self.receipt.name): proof})

    def test_delayed_selected_photo_is_not_rejected(self):
        path = self.images[-1]
        data = path.read_bytes()
        path.unlink()
        self.studio.ingest()
        self.assert_pending()
        path.write_bytes(data)
        self.assert_received_once()

    def test_delayed_sidecar_is_not_rejected(self):
        sidecar = self.images[-1].with_suffix(".json")
        data = sidecar.read_bytes()
        sidecar.unlink()
        self.studio.ingest()
        self.assert_pending()
        sidecar.write_bytes(data)
        self.assert_received_once()

    def test_temporary_read_lock_is_not_rejected(self):
        original = Path.open
        blocked = []

        def locked(path, *args, **kwargs):
            if path == self.images[-1]:
                blocked.append(path)
                raise PermissionError("temporary sharing violation")
            return original(path, *args, **kwargs)

        with patch.object(Path, "open", new=locked):
            self.studio.ingest()
        self.assertTrue(blocked)
        self.assert_pending()
        self.assert_received_once()

    def test_unavailable_inbox_recovers_without_manual_import(self):
        inbox = self.archive / "dataset_inbox"
        offline = inbox.rename(self.archive / "offline")
        self.studio.ingest()
        self.assert_pending()
        offline.rename(inbox)
        self.assert_received_once()

    def test_wrong_hash_and_extra_unselected_png_cannot_be_admitted(self):
        path = self.images[-1]
        saved = path.read_bytes()
        Image.new("L", (24, 16), 99).save(path)
        self.assert_not_admitted()
        path.write_bytes(saved)
        # The extra photo has valid camera metadata but no entry in the frozen selection.
        extra = path.parent / "camera-20261219T104002Z-0000000002.png"
        Image.new("L", (24, 16), 27).save(extra)
        write(extra.with_suffix(".json"), dict(source="camera", file=extra.name, role="pre_develop"))
        self.assert_not_admitted()

    def test_duplicate_json_keys_are_never_silently_overwritten(self):
        # The last occurrence is an otherwise valid value in both cases.
        for path, key in ((self.manifest, "sha256"), (self.images[0].with_suffix(".json"), "source")):
            with self.subTest(key=key):
                before = path.read_text(encoding="utf-8")
                marker = f'"{key}":'
                self.assertIn(marker, before)
                path.write_text(before.replace(marker, f'{marker} "other", {marker}', 1), encoding="utf-8")
                self.assert_not_admitted()
                path.write_text(before, encoding="utf-8")

    def test_default_studio_blocks_simulation_markers_on_group_and_photo(self):
        sidecar = self.images[-1].with_suffix(".json")
        for path, flag in ((self.manifest, dict(simulation_only=True)), (sidecar, dict(simulation_only=True)),
                           (sidecar, dict(original_source="mock")), (sidecar, dict(frame_kind="synthetic_preview"))):
            with self.subTest(file=path.name, flag=flag):
                prior = read(path)
                write(path, dict(prior, **flag))
                self.assert_not_admitted()
                write(path, prior)

    def freeze_metadata(self):
        manifest = read(self.manifest)
        records = [read(photo.with_suffix(".json")) for photo in self.images]
        payload = {"group": {k: v for k, v in manifest.items() if k != "workbench"},
                   "sidecars": sorted(records, key=lambda row: row["file"])}
        data = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        expected = manifest["workbench"]["metadata_sha256"] = sha256(data.encode()).hexdigest()
        manifest["workbench"]["photos"].reverse()
        write(self.manifest, manifest)
        return expected

    def test_operator_edits_are_part_of_the_receipt(self):
        path = self.images[1].with_suffix(".json")
        original = read(path)
        final = dict(original, role="recheck", notes="需复看边缘，拍摄后补记")
        write(path, final)
        expected = self.freeze_metadata()
        write(path, original)
        self.assert_not_admitted()
        self.assertEqual(read(self.receipt)["status"], "rejected")
        write(path, final)
        self.assert_received_once()
        self.assertEqual(read(self.receipt)["metadata_sha256"], expected)
        self.assertIn(final["notes"], self.studio.store.detail(self.selected[1]["sha256"])["capture"]["notes"])

    def test_registration_change_does_not_acknowledge_a_different_batch(self):
        self.freeze_metadata()
        group = read(self.manifest)
        group["batch_id"] = "b2"
        write(self.manifest, group)
        self.assert_not_admitted()
        self.assertIn("冻结", read(self.receipt)["reason"])

    def test_existing_malformed_receipts_are_reported_and_not_overwritten(self):
        self.freeze_metadata()
        self.assert_received_once()
        proof = read(self.receipt)
        for patch_fields in (dict(received_at=None), dict(received_at="2026-02-30T13:17:20Z"),
                             dict(received_at="2026-12-19T11:00:00+08:00"), dict(count=3.0),
                             dict(metadata_sha256="0" * 64)):
            with self.subTest(patch=patch_fields):
                write(self.receipt, dict(proof, **patch_fields))
                before = self.receipt.read_bytes()
                self.assertTrue(self.studio.ingest()["errors"])
                self.assertEqual(self.receipt.read_bytes(), before)
        write(self.receipt, proof)
        self.assertFalse(self.studio.ingest()["errors"])

    def test_swapped_stored_metadata_never_gets_a_replacement_receipt(self):
        self.freeze_metadata()
        self.assert_received_once()
        self.receipt.unlink()
        path = self.studio.store.catalog
        db = read(path)
        db["images"][self.selected[0]["sha256"]]["metadata"]["sidecar"]["role"] = "recheck"
        write(path, db)
        self.assertTrue(self.studio.auto_scan()["errors"])
        self.assertFalse(self.receipt.exists())

    def test_lost_receipt_also_rechecks_frozen_source_without_trusting_mtime(self):
        self.assert_received_once()
        self.receipt.unlink()
        path = self.images[0]
        stamp = path.stat()
        path.write_bytes(self.images[1].read_bytes())
        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.assertTrue(self.studio.ingest()["errors"])
        self.assertFalse(self.receipt.exists())
        self.assertEqual(len(self.studio.store.items()), 3)

    def test_lost_receipt_rechecks_stored_bytes_even_on_matching_size_and_mtime(self):
        self.assert_received_once()
        self.receipt.unlink()
        path = self.studio.store.image_path(self.selected[0]["sha256"])
        current = path.read_bytes()
        other = self.images[1].read_bytes()
        self.assertNotEqual(current, other)
        self.assertEqual(len(current), len(other))
        stamp = path.stat()
        path.write_bytes(other)
        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.assertEqual(path.stat().st_mtime_ns, stamp.st_mtime_ns)
        self.assertEqual(self.studio.ingest()["added"], 0)
        self.assertFalse(self.receipt.exists())
        self.assertEqual(path.read_bytes(), other, "never overwrite a conflicting stored original")
        path.write_bytes(current)
        self.assertEqual(self.studio.ingest()["added"], 0)
        self.assertEqual(read(self.receipt)["status"], "received")
        self.assertCountEqual(read(self.receipt)["photos"], self.selected)
        self.assertEqual(len(Store(self.root).items()), len(self.selected))

    def test_rescan_and_restart_keep_review_history_and_original_receipt(self):
        self.assert_received_once()
        key = self.selected[0]["sha256"]
        proof = self.receipt.read_bytes()
        db = self.studio.store
        obj = dict(id="obj", cls=1, origin="human", polygon=[[1, 1], [8, 1], [8, 7], [1, 7]])
        db.save(key, 0, "draft", [obj], note="人工草稿")
        db.save(key, 1, "draft", [obj], note="第二次修改")
        prior = db.detail(key)
        self.assertEqual(prior["revision"], 2)
        self.assertFalse(prior["human_verified"])
        history = snapshot(db.history / key)
        self.assertEqual(len([p for p in history if p.name == "review.json"]), 2)
        self.assertEqual(self.studio.ingest()["added"], 0)
        self.studio.close()
        reopened = self.start()
        self.assertEqual(reopened.ingest()["added"], 0)
        self.assertEqual(reopened.store.detail(key), prior)
        self.assertEqual(snapshot(reopened.store.history / key), history)
        self.assertEqual(self.receipt.read_bytes(), proof)


if __name__ == "__main__":
    unittest.main()
