"""Isolated fixtures for immutable V1 selection. No camera, Drive, SAM or network."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import frozen_review as fr


def _write(path, value):
    data = json.dumps(value).encode("utf-8")
    path.write_bytes(data)
    return sha256(data).hexdigest()


class FrozenReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.catalog = self.root / "catalog.json"
        (self.root / "raw").mkdir()
        buf = BytesIO()
        Image.new("L", (640, 480), 123).save(buf, format="JPEG")
        key = sha256(buf.getvalue()).hexdigest()
        self.original = self.root / "raw" / f"{key}.jpg"
        self.original.write_bytes(buf.getvalue())
        self.v1 = self.root / "history" / key / ("000001-" + "a" * 32)
        (self.v1 / "masks").mkdir(parents=True)
        self.mask = self.v1 / "masks/0001.png"
        image = Image.new("L", (640, 480))
        image.paste(255, (2, 4, 12, 24))
        image.save(self.mask)
        image.save(self.v1 / "label.png")
        image.save(self.v1 / "overlay.png")
        instance = dict(id="A01", cls=1, origin="local_sam")
        self.desc = dict(**instance, mask="masks/0001.png", area_px=200,
                         mask_sha256=sha256(self.mask.read_bytes()).hexdigest(), bbox=[2, 4, 11, 23])
        self.first = dict(id=key, sha256=key, revision=1, parent=None, parent_sha256=None,
                          source="model", action="process", status="draft", human_verified=False,
                          train_allowed=False, test_ground_truth_allowed=False,
                          count=1, instances=[instance], provenance=dict(
                              source="model", status="draft", image_sha256=key, mode="local",
                              heuristic_version="local-dark-v1", method="本地暗区候选 + SAM 2",
                              sam_checkpoint="sam2.1_hiera_tiny.pt", box_only=0, mask_count=1))
        self.v2 = self.v1.parent / ("000002-" + "b" * 32)
        self.v2.mkdir()
        self.current = dict(id=key, sha256=key, parent=self.v1.name, revision=2,
                            source="human", status="draft")
        self.row = dict(id=key, sha256=key, name="sample.jpg", source="legacy",
                        material="resin", width=640, height=480, revision=2, version_dir=self.v2.name)
        self.commit_fixture()
        counts = patch.object(fr, "V1_COUNTS", (1,))
        counts.start()
        self.addCleanup(counts.stop)

    def commit_fixture(self):
        _write(self.v1 / "instances.json", [self.desc])
        self.first["artifacts"] = {name: sha256((self.v1 / name).read_bytes()).hexdigest()
                                   for name in ("instances.json", "label.png", "overlay.png")}
        self.current["parent_sha256"] = _write(self.v1 / "review.json", self.first)
        self.row["version_sha256"] = _write(self.v2 / "review.json", self.current)
        _write(self.catalog, dict(schema=1, images={self.row["id"]: self.row}))

    def test_original_and_masks_not_current_revision_or_orphan(self):
        (self.v1.parent / ("000001-" + "0" * 32)).mkdir()
        before = fr.snapshot(self.root)
        (self.root / "reports").mkdir()
        (self.root / "reports" / "unknowable.txt").write_bytes(b"not protected")
        result, = fr.load_baseline(self.root)
        self.assertEqual(result["revision"], 2)
        self.assertEqual(result["v1_dir"], self.v1)
        self.assertEqual(result["v1_masks"], [self.mask])
        self.assertEqual(result["v1_sha"], self.current["parent_sha256"])
        self.assertEqual(fr.snapshot(self.root), before)
        self.assertEqual(len(before), 8)

    def test_bad_source_despite_consistent_hashes(self):
        self.first["source"] = "human"
        self.commit_fixture()
        with self.assertRaisesRegex(ValueError, "来源"):
            fr.load_baseline(self.root)

    def test_bad_area_despite_consistent_hashes(self):
        self.desc["area_px"] = 201
        self.commit_fixture()
        with self.assertRaisesRegex(ValueError, "面积"):
            fr.load_baseline(self.root)

    def test_mask_tamper(self):
        self.mask.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "掩码哈希"):
            fr.load_baseline(self.root)

    def test_tampered_parent(self):
        (self.v1 / "review.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "版本链"):
            fr.load_baseline(self.root)

    def test_reject_bad_version_path(self):
        self.current["parent"] = "../" + self.v1.name
        self.commit_fixture()
        with self.assertRaisesRegex(ValueError, "目录"):
            fr.load_baseline(self.root)

    def test_sample_count_and_raw_hash(self):
        with patch.object(fr, "V1_COUNTS", (1, 1)):
            with self.assertRaisesRegex(ValueError, "缺失"):
                fr.load_baseline(self.root)
        self.original.write_bytes(b"new photo")
        with self.assertRaisesRegex(ValueError, "原图哈希"):
            fr.load_baseline(self.root)
