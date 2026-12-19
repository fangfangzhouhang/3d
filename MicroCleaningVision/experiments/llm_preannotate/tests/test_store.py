"""Synthetic-only tests. Never touch the real capture share or the review dataset."""
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

try:
    import store
except ImportError:
    from experiments.llm_preannotate import store


def instance(key="a", cls=1, x=0, y=0, x2=7, y2=7):
    return dict(id=key, cls=cls, origin="human", polygon=[[x, y], [x2, y], [x2, y2], [x, y2]])


def encoded_mask(data):
    buffer = io.BytesIO()
    Image.fromarray(data).save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode()


def write_photo(path, color):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (16, 12), color).save(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


class StoreTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.archive = Path(temporary.name)
        self.legacy = self.archive / "historical"
        self.root = self.archive / "dataset"
        self.store = store.Store(self.root)
        self.resin = write_photo(self.legacy / "树脂" / "img1.jpg", "red")
        self.plastic = write_photo(self.legacy / "塑料" / "img2.jpg", "blue")
        self.touch = write_photo(self.archive / "camera-1.png", "yellow")
        self.initial = self.store.ingest(self.archive, self.legacy, include_unselected=True)

    def version(self, key):
        entry = read(self.root / "catalog.json")["images"][key]
        return self.root / "history" / key / entry["version_dir"]

    def group(self, group="g", category="未固化", color="purple", source="camera"):
        path = self.archive / "dataset_inbox" / group
        prefix = ""
        meta = dict(group_id=group, batch_id="batch1", design_id="design1", resin_batch="resinA")
        if category:
            meta.update(part_id="partA", category=category)
            path = path / store._CATEGORIES[category]
            prefix = "part-partA__"
        name = f"{prefix}camera-20261216T042659Z-12345678ab.png"
        digest = write_photo(path / name, color)
        (path / (prefix + "group.json")).write_text(json.dumps(meta))
        sidecar = path / (name[:-4] + ".json")
        sidecar.write_text(json.dumps(dict(file=name, source=source, role="pre_develop",
                                          stage_x=None, exposure_us=11000)))
        return digest, sidecar

    def test_explicit_decision_without_personal_details(self):
        key = self.resin
        self.store.save(key, 0, "process", [instance()])
        self.assertFalse(self.store.audit(key)["human_verified"])
        self.store.save(key, 1, "reject", [instance()])
        self.assertEqual(self.store.detail(key)["note"], "")
        result = self.store.save(key, 2, "approve", [instance()])
        self.assertEqual(result["reviewer"], "")
        self.assertTrue(self.store.audit(key)["human_verified"])
        self.assertTrue(read(self.version(key) / "review.json")["human_decision"])
        self.assertFalse(result["train_allowed"])

    def test_idempotent_non_destructive_import_and_cache(self):
        self.assertEqual(self.initial, {"added": 3, "skipped": 0, "total": 3, "errors": []})
        self.assertEqual(self.store.image_path(self.resin).read_bytes(),
                         (self.legacy / "树脂" / "img1.jpg").read_bytes())
        self.assertEqual(len(list((self.root / "raw").iterdir())), 3)
        with patch.object(store, "_read_photo", side_effect=AssertionError("unexpected decode")):
            stats = self.store.ingest(self.archive, self.legacy, include_unselected=True)
        self.assertEqual(stats, {"added": 0, "skipped": 3, "total": 3, "errors": []})
        self.assertEqual(self.store.detail(self.touch)["material"], "unknown")
        self.assertEqual(self.store.detail(self.resin)["status"], "pending")
        write_photo(self.legacy / "树脂" / "copy.jpg", "red")
        self.assertEqual(self.store.ingest(self.archive, self.legacy, include_unselected=True)["total"], 3)
        old = self.store.image_path(self.resin).read_bytes()
        write_photo(self.legacy / "树脂" / "img1.jpg", "green")
        self.assertEqual(self.store.ingest(self.archive, self.legacy, include_unselected=True)["total"], 4)
        self.assertEqual(self.store.image_path(self.resin).read_bytes(), old)

    def test_group_contract_flat_new_and_bad_groups(self):
        resin, _ = self.group()
        standard, _ = self.group("s", "已固化的标准件", "orange")
        old, _ = self.group("old", None, "navy")
        self.group("mock", color="black", source="mock")
        _, malformed = self.group("broken", color="pink")
        malformed.unlink()
        _, traversal = self.group("traversal", color="green")
        traversal.write_text(json.dumps(dict(file="../unsafe.png", source="camera", role="recheck")))
        _, duplicate = self.group("duplicate", color="gray")
        second = duplicate.with_name("part-partA__camera-b.png")
        write_photo(second, "gray")
        second.with_suffix(".json").write_text(json.dumps(
            dict(file=second.name, role="pre_develop", source="camera")))
        _, foreign = self.group("invalid", color="cyan")
        foreign.write_text(json.dumps(dict(file=foreign.stem + ".png", role="unknown", source="camera")))
        stats = self.store.ingest(self.archive, include_unselected=True)
        self.assertEqual(stats["added"], 3)
        self.assertEqual(len(stats["errors"]), 5)
        self.assertEqual(self.store.detail(resin)["group"], "g")
        self.assertEqual(self.store.detail(standard)["material"], "standard")
        self.assertEqual(self.store.detail(old)["material"], "unknown")
        self.assertEqual(read(self.root / "catalog.json")["images"][resin]["metadata"]["sidecar"]["exposure_us"], 11000)

    def test_machine_and_human_history_separate(self):
        save, photo = self.store.save, self.resin
        draft = save(photo, 0, "process", [instance()], seconds=2.3, provenance={"model": "fake"})
        path = self.version(photo)
        self.assertEqual(draft["status"], "draft")
        self.assertFalse(draft["human_verified"])
        with self.assertRaises(store.Conflict):
            save(photo, 0, "approve", [instance()], "A")
        approved = save(photo, 1, "approve", [instance()], "A", seconds=10,
                        provenance={"model": "changed"})
        self.assertEqual(approved["seconds"], 2.3)
        self.assertEqual(approved["review_seconds"], 10)
        self.assertEqual(approved["provenance"], {"model": "fake"})
        self.assertEqual(approved["status"], "verified")
        self.assertFalse(approved["train_allowed"])
        self.assertFalse(approved["test_ground_truth_allowed"])
        self.assertEqual(read(self.version(photo) / "review.json")["parent"], path.name)
        with self.assertRaises(ValueError):
            save(photo, 2, "process", [])
        rejected = save(photo, 2, "reject", [instance()], "B", "uncertain")
        self.assertFalse(rejected["human_verified"])
        self.assertEqual(read(path / "review.json")["status"], "draft")
        self.assertEqual(self.store.detail(photo)["status"], "rejected")
        self.assertEqual(store.Store(self.root).detail(photo), rejected)

    def test_unverified_material_and_box_rules(self):
        box = dict(id="1", cls=1, box=[0, 0, 15, 11], origin="model")
        for action in ("approve", "process"):
            with self.assertRaises(ValueError):
                self.store.save(self.plastic, 0, action, [instance()], "A", confirmed_material=True)
        for params in ({}, {"confirmed_material": True}, {"confirmed_empty": True}):
            with self.assertRaises(ValueError):
                self.store.save(self.touch, 0, "approve", [], "A", **params)
        self.store.save(self.touch, 0, "approve", [], "A", confirmed_material=True, confirmed_empty=True)
        self.assertEqual(self.store.detail(self.touch)["material"], "unknown")
        self.store.save(self.resin, 0, "process", [box])
        with Image.open(self.version(self.resin) / "label.png") as label:
            self.assertEqual(label.getextrema(), (255, 255))
        with self.assertRaises(ValueError):
            self.store.save(self.resin, 1, "approve", [box], "A")

    def test_priority_and_binary_png(self):
        mask = np.zeros((12, 16), dtype=np.uint8)
        mask[:3, :3] = 1
        items = [instance("ignore", 255, 1, 1, 2, 2),
                 dict(id="structure", cls=0, mask=encoded_mask(mask)),
                 instance("resin", 1), instance("base", 2, 0, 0, 10, 10)]
        self.store.save(self.resin, 0, "draft", items)
        path = self.version(self.resin)
        with Image.open(path / "label.png") as im:
            self.assertEqual([im.getpixel(p) for p in [(0, 0), (1, 1), (4, 4), (10, 10), (15, 11)]],
                             [0, 255, 1, 2, 255])
        record = read(path / "instances.json")[2]
        self.assertEqual(record["bbox"], [0, 0, 7, 7])
        self.assertEqual(record["area_px"], 64)
        self.assertEqual(record["centroid_px"], [3.5, 3.5])
        self.assertEqual(record["mask_sha256"], store._file_hash(path / record["mask"]))
        self.assertTrue((path / "overlay.png").is_file())

    def test_invalid_payloads_never_advance_revision(self):
        for bad in ([instance(), instance()], [instance(cls=3)], [instance(x=-1)], [instance(x2=16)],
                    [dict(id="1", cls=1, mask="XXX")], [dict(id="1", cls=1, box=[4, 4, 0, 0])],
                    [dict(id="1", cls=1, mask=encoded_mask(np.ones((2, 2), dtype=np.uint8)))],
                    [dict(id="1", cls=1, mask=encoded_mask(np.full((12, 16), 4, dtype=np.uint8)))],
                    [dict(id="1", cls=0, polygon=[[1, 1], [2, 2], [3, 3]])]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.store.save(self.resin, 0, "draft", bad)
        self.assertEqual(self.store.detail(self.resin)["revision"], 0)
        with self.assertRaises(ValueError):
            self.store.image_path("../../x")
        self.store.image_path(self.resin).write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            self.store.save(self.resin, 0, "draft", [instance()])

    def test_unpublished_draft_after_write_failure(self):
        with patch.object(store, "_atomic_write", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.store.save(self.resin, 0, "approve", [instance()], "A")
        self.assertEqual(self.store.detail(self.resin)["status"], "pending")
        self.store.save(self.resin, 0, "draft", [instance()])
        self.assertEqual(self.store.detail(self.resin)["revision"], 1)

    def test_nonempty_root_missing_index_is_not_reinitialized(self):
        index = self.root / "catalog.json"
        index.rename(self.root / "backup.json")
        with self.assertRaisesRegex(ValueError, "索引缺失"):
            self.store.ingest(self.root)
        self.assertFalse(index.exists())

    def test_training_permission_in_catalog_is_rejected(self):
        index = self.root / "catalog.json"
        data = read(index)
        data["images"][self.resin]["train_allowed"] = True
        index.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "用途"):
            self.store.items()

    def test_distinct_process_cannot_commit_while_write_locked(self):
        import subprocess
        import sys
        script = ("from store import Store, Conflict; from pathlib import Path; import sys\n"
                  "try: Store(Path(sys.argv[1])).save(sys.argv[2],0,'draft',[])\n"
                  "except Conflict: sys.exit(42)")
        with self.store._write_guard():
            result = subprocess.run([sys.executable, "-B", "-c", script, str(self.root), self.resin],
                                    cwd=Path(store.__file__).parent, timeout=20)
        self.assertEqual(result.returncode, 42)
        self.assertEqual(self.store.detail(self.resin)["revision"], 0)
        self.store.save(self.resin, 0, "draft", [])

    def test_two_writers_with_same_revision(self):
        def edit(_):
            try:
                return self.store.save(self.resin, 0, "draft", [instance()])["revision"]
            except store.Conflict:
                return "conflict"

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(edit, range(2))), ["conflict", 1])


if __name__ == "__main__":
    unittest.main()
