"""Synthetic end-to-end checks for the review-to-YOLO boundary. No real photos."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from store import Store, Conflict
import yolo_export as yolo


def rectangle(ident, cls, x0, y0, x1, y1):
    return dict(id=ident, cls=cls, polygon=[[x0, y0], [x1, y0], [x1, y1], [x0, y1]])


BASE = rectangle("background", 2, 0, 0, 39, 23)
TARGET = rectangle("target", 1, 2, 4, 29, 18)
CURED = rectangle("anchor", 0, 21, 3, 32, 20)


def read(path):
    return json.loads(path.read_bytes())


def load_label(path, size):
    """Independent YOLO loader with strict normalized polygon validation."""
    label = Image.new("L", size, 2)
    draw = ImageDraw.Draw(label)
    for line in path.read_text(encoding="ascii").splitlines():
        cls, *numbers = line.split()
        if cls not in ("0", "1") or len(numbers) < 6 or len(numbers) % 2:
            raise AssertionError("bad segmentation row")
        vertices = np.array(numbers, np.float32).reshape(-1, 2)
        if not (np.isfinite(vertices).all() and np.all((0 <= vertices) & (vertices <= 1))):
            raise AssertionError("invalid normalized coordinates")
        points = (vertices * np.array(size, np.float32)).astype(int)
        draw.polygon(points.ravel().tolist(), fill=int(cls))
    return np.asarray(label)


class ExportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.legacy = self.path / "legacy"
        self.resin = self.legacy / "树脂"
        self.resin.mkdir(parents=True)
        (self.legacy / "塑料").mkdir()
        self.store = Store(self.path / "dataset")
        self.exports = self.store.root / "exports"
        self.serial = 0

    def frame(self, path):
        self.serial += 1
        path.parent.mkdir(parents=True, exist_ok=True)
        image = Image.new("RGB", (40, 24), (self.serial + 32, 20, 10))
        draw = ImageDraw.Draw(image)
        draw.rectangle((2, 4, 29, 18), fill=(16, 220, 4))
        draw.rectangle((21, 3, 32, 20), fill=(7, 10, 196))
        image.save(path)
        return sha256(path.read_bytes()).hexdigest()

    def add(self, stamp, instances=(BASE, TARGET, CURED), *, action="approve"):
        key = self.frame(self.resin / f"{stamp}_{self.serial:04}.png")
        self.store.ingest(self.path, self.legacy)
        if action:
            self.store.save(key, 0, action, list(instances), "fixture")
        return key

    def sources(self):
        return {f: sha256(f.read_bytes()).hexdigest() for f in self.store.root.rglob("*")
                if f.is_file() and self.exports not in f.parents}

    def pair(self):
        return self.add("20261201_023000"), self.add("20261201_040000")

    def test_png_yolo_roundtrip_and_train_only_augmentation(self):
        self.pair()
        old = self.sources()
        preview = yolo.export_dataset(self.store, lighting=True, rotation=True, dry_run=True)
        self.assertEqual((preview["ready"], preview["train"], preview["val"],
                          preview["augmented"], preview["path"]), (True, 1, 1, 5, ""))
        self.assertFalse(self.exports.exists())
        result = yolo.export_dataset(self.store, lighting=True, rotation=True)
        config = Path(result["path"])
        self.assertTrue(config.is_absolute() and config.is_file())
        self.assertEqual(config.name, "data.yaml")
        folder = config.parent
        yaml = config.read_text(encoding="utf-8")
        self.assertIn("train: images/train", yaml)
        self.assertIn("val: images/val", yaml)
        self.assertIn('["cured_structure", "uncured_target"]', yaml)
        manifest = read(folder / "manifest.json")
        self.assertEqual({s["split"] for s in manifest["sources"]}, {"train", "val"})
        for src in manifest["sources"]:
            self.assertEqual(src["revision"], 1)
            files = src["files"]
            self.assertEqual(len(files), 6 if src["split"] == "train" else 1)
            for out in files:
                photo, label = folder / out["image"], folder / out["label"]
                self.assertEqual(photo.stem, label.stem)
                with Image.open(photo) as im:
                    expected = np.full(im.size[::-1], 2, np.uint8)
                    expected[np.asarray(im)[:, :, 1] > 100] = 1
                    expected[np.asarray(im)[:, :, 2] > 100] = 0
                    actual = load_label(label, im.size)
                    np.testing.assert_array_equal(actual, expected)
                    self.assertEqual(im.size, (24, 40) if out["rotation_ccw"] in (90, 270) else (40, 24))
            if src["split"] == "train":
                self.assertEqual({f["rotation_ccw"] for f in files}, {0, 90, 180, 270})
                self.assertEqual({f["brightness"] for f in files}, {.85, 1., 1.15})
        checks = (folder / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(checks), 2 + 2 * 7)
        for line in checks:
            digest, name = line.split("  ", 1)
            self.assertEqual(digest, sha256((folder / name).read_bytes()).hexdigest())
        self.assertEqual(self.sources(), old)
        second = yolo.export_dataset(self.store)
        self.assertNotEqual(result["path"], second["path"])
        self.assertEqual(second["augmented"], 0)
        self.assertTrue(config.exists())

    def test_pending_drafts_rejected_blue_boxes_and_stale_approval(self):
        self.add("pending", action=None)
        self.add("machine", [dict(id="blue", cls=1, box=[0, 0, 6, 5])], action="process")
        self.add("rejected", action="reject")
        key = self.add("rescinded")
        self.store.save(key, 1, "draft", [BASE])
        result = yolo.export_dataset(self.store)
        self.assertEqual((result["eligible"], result["ready"], result["path"]), (0, False, ""))
        self.assertEqual(len(result["issues"]), 4)
        self.assertFalse(self.exports.exists())

    def test_incomplete_and_ignore_never_become_negatives(self):
        self.add("first", [TARGET])
        self.add("second", [BASE, TARGET, rectangle("ignore", 255, 3, 5, 9, 8)])
        result = yolo.export_dataset(self.store)
        self.assertEqual(result["eligible"], 0)
        self.assertEqual(result["skipped"]["仍有未覆盖或不可判区域"], 2)

    def test_empty_train_is_not_advertised(self):
        self.add("20261101_120000", [BASE])
        self.add("20261102_120000", [BASE])
        result = yolo.export_dataset(self.store)
        self.assertEqual(result["eligible"], 2)
        self.assertFalse(result["ready"])
        self.assertFalse(self.exports.exists())

    def test_nontraining_material_and_explicit_confirmation(self):
        key = self.frame(self.path / "camera-20261201T103512Z-x.png")
        self.store.ingest(self.path, include_unselected=True)
        self.store.save(key, 0, "approve", [BASE, TARGET], "reviewer", confirmed_material=True)
        self.assertEqual(yolo.export_dataset(self.store, dry_run=True)["eligible"], 1)
        db = read(self.store.catalog)
        for material, confirmed in (("standard", True), ("unknown", False), ("plastic", True)):
            db["images"][key].update(material=material, confirmed_material=confirmed)
            self.store.catalog.write_text(json.dumps(db), encoding="utf-8")
            self.assertEqual(yolo.export_dataset(self.store, dry_run=True)["eligible"], 0)

    def test_bursts_group_across_boundaries_and_stay_on_one_side(self):
        ids = {self.add("20261101_235955"), self.add("20261102_000006")}
        self.assertFalse(yolo.export_dataset(self.store)["ready"])
        self.add("20261102_020000")
        report = yolo.export_dataset(self.store)
        manifest = read(Path(report["path"]).parent / "manifest.json")
        self.assertEqual(len({s["split"] for s in manifest["sources"] if s["id"] in ids}), 1)
        self.assertEqual(len({s["group"] for s in manifest["sources"]}), 2)

    def test_capture_group_trumps_clock_and_undated_frames_stay_together(self):
        rows = [dict(id=str(i), name=n, source="inbox", group=g) for i, (n, g) in enumerate([
            ("camera-20261216T041200Z-a.png", "G"), ("camera-20261217T045200Z-b.png", "G"),
            ("camera-20261216T041201Z-c.png", "H"), ("unknown.png", ""), ("another.png", "")])]
        grouped = yolo._groups(rows)
        self.assertEqual(grouped["0"], grouped["1"])
        self.assertNotEqual(grouped["0"], grouped["2"])
        self.assertEqual(grouped["3"], grouped["4"])

    def test_duplicate_detection_boxes_and_missing_topology(self):
        self.add("copy", [BASE, TARGET, dict(TARGET, id="copy")])
        self.add("hole", [BASE, TARGET, rectangle("hole", 0, 10, 7, 13, 10)])
        self.add("split", [BASE, TARGET, rectangle("separator", 0, 10, 0, 13, 22)])
        result = yolo.export_dataset(self.store)
        self.assertEqual(result["eligible"], 0)
        self.assertEqual(len(result["issues"]), 3)
        self.assertEqual(len(result["skipped"]), 3)
        self.assertEqual(sorted(len(entry["ids"]) for entry in result["issues"]), [1, 1, 2])

    def test_preflight_does_not_require_a_background_or_saved_revision(self):
        self.assertEqual(yolo.contour_issues([CURED, TARGET], (40, 24)), [])
        box = dict(id="B", cls=1, box=[0, 0, 4, 4])
        issues = yolo.contour_issues([TARGET, rectangle("post", 0, 10, 0, 13, 22), box], (40, 24))
        self.assertEqual([(i["id"], i["code"]) for i in issues], [("target", "fragments"), ("B", "box")])
        hole = rectangle("hole", 0, 10, 7, 13, 10)
        cut = rectangle("cut", 0, 17, 0, 19, 22)
        self.assertEqual(yolo.contour_issues([TARGET, hole], (40, 24))[0]["code"], "holes")
        self.assertEqual(yolo.contour_issues([TARGET, hole, cut], (40, 24))[0]["code"], "both")
        ignored = yolo.contour_issues([TARGET, dict(hole, cls=255)], (40, 24))
        self.assertEqual([r["code"] for r in ignored], ["holes", "ignore"])
        for invalid in ([{}], [dict(cls=3, id="u")], [dict(cls=1, polygon=[[]], id="bad")]):
            with self.assertRaises(ValueError):
                yolo.contour_issues(invalid, (40, 24))

    def test_branch_diagonal_and_concave_contours_reconstruct_exactly(self):
        m = np.zeros((31, 45), dtype=bool)
        m[:7, :9] = True
        m[7:15, 9:18] = True
        m[15:24, 16] = True
        m[10:12, 14:19] = False
        points = yolo._outline(m)
        self.assertGreater(len(points), len(set(map(tuple, points))))
        for turns in range(4):
            text = yolo._label_text([(1, points)], (45, 31), turns)
            vertices = np.asarray(text.split()[1:], np.float32).reshape(-1, 2)
            expected = np.rot90(m, turns)
            coords = (vertices * np.array(expected.shape[::-1], np.float32)).astype(int)
            actual = Image.new("L", expected.shape[::-1])
            draw = ImageDraw.Draw(actual)
            draw.polygon(coords.ravel().tolist(), fill=1)
            draw.line(np.vstack((coords, coords[0])).ravel().tolist(), fill=1)
            np.testing.assert_array_equal(np.array(actual), expected)
        with self.assertRaises(yolo._Skip):
            yolo._outline(np.eye(6, dtype=bool))

    def test_corrupt_source_aborts(self):
        key, _ = self.pair()
        self.store.image_path(key).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "哈希"):
            yolo.export_dataset(self.store)
        self.assertFalse(self.exports.exists())

    def test_update_during_encoding_never_publishes_a_stale_snapshot(self):
        key, _ = self.pair()
        original = yolo._save_sample
        def update(*args):
            if not getattr(update, "changed", False):
                self.store.save(key, 1, "draft", [TARGET])
                update.changed = True
            return original(*args)
        with patch.object(yolo, "_save_sample", side_effect=update):
            with self.assertRaises(Conflict):
                yolo.export_dataset(self.store)
        self.assertFalse(list(self.exports.iterdir()))

    def test_invalid_switches_and_unsafe_destination(self):
        for option in ("dry_run", "rotation", "lighting"):
            with self.assertRaisesRegex(ValueError, "布尔"):
                yolo.export_dataset(self.store, **{option: 1})
        self.pair()
        original = Path.is_symlink
        with patch.object(Path, "is_symlink", lambda path: path == self.exports or original(path)):
            with self.assertRaisesRegex(ValueError, "链接"):
                yolo.export_dataset(self.store)
        self.assertFalse(self.exports.exists())


if __name__ == "__main__":
    unittest.main()
