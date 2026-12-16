"""Synthetic images, fake network and deterministic masks; no CUDA or cloud required."""
import base64
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pipeline as pp


class FakeSAM:
    def __init__(self, fail=False):
        self.fail = fail
        self.calls = 0

    def prepare(self, image, sha, meta):
        self.calls += 1
        if self.fail:
            raise RuntimeError("unavailable")
        self.shape = (image.height, image.width)

    def predict(self, points, box):
        mask = np.zeros(self.shape, dtype=bool)
        for x, y, label in points:
            mask[y, x] = label
        return pp._pick([mask], [.75], points, box)


class TestPipeline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "photo.png"
        img = Image.new("L", (200, 140), color=191)
        draw = ImageDraw.Draw(img)
        for x in (40, 110):
            draw.ellipse((x, 43, x + 19, 64), fill=37)
        img.save(self.file)
        self.app = pp.Pipeline(self.root / "cache")
        self.app.sam = FakeSAM()
        self.env = {"MCV_LLM_MODEL": "test", "MCV_LLM_API_KEY": "never-send-123",
                    "MCV_LLM_URL": "https://example.invalid/v1/chat/completions",
                    "MCV_ALLOW_IMAGE_UPLOAD": "1"}
        self.valid = {"objects": [{"cls": 1, "point": [48, 49], "box": [40, 43, 59, 64]}]}

    def test_local_two_blobs_no_network(self):
        with patch.object(pp, "_request", side_effect=AssertionError):
            result = self.app.process(self.file)
        self.assertEqual(self.app.sam.calls, 1)
        self.assertEqual(len(result["instances"]), 2)
        self.assertFalse(result["provenance"]["human_verified"])
        self.assertEqual(result["provenance"]["mode"], "local")
        for obj in result["instances"]:
            img = Image.open(io.BytesIO(base64.b64decode(obj["mask"])))
            self.assertEqual((img.mode, img.size), ("L", (200, 140)))
            self.assertEqual(set(img.getdata()), {0, 255})

    def test_empty_not_verified(self):
        Image.new("L", (100, 80), color=10).save(self.file)
        out = self.app.process(self.file)
        self.assertEqual(out["instances"], [])
        self.assertTrue(out["provenance"]["warnings"])
        self.assertEqual(self.app.sam.calls, 0)

    def test_fallback_has_no_counterfeit_mask(self):
        self.app.sam = FakeSAM(True)
        out = self.app.process(self.file)
        self.assertEqual(out["provenance"]["box_only"], 2)
        self.assertTrue(all("mask" not in obj for obj in out["instances"]))
        with self.assertRaises(RuntimeError):
            self.app.segment(self.file, [[15, 21, 1]], 0)

    def test_manual_bounds(self):
        for points in ([], [[0, 0, 0]], [[200, 0, 1]], [[5, -1, 1]], [[1, 1, True]]):
            with self.assertRaises(ValueError):
                self.app.segment(self.file, points, 0)
        obj = self.app.segment(self.file, [[10, 14, 1], [25, 14, 0]], 255)["instances"][0]
        self.assertEqual(obj["cls"], 255)
        self.assertEqual(obj["origin"], "point_sam")

    def test_bad_reply_is_not_clamped(self):
        cases = [{"cls": 1, "box": [1, 2, 3, 4], "point": [4, 4]},
                 {"cls": 1, "point": [8.1, 1]}, {"cls": 0, "box": [0, 2, 5, 10]},
                 {"cls": 1, "box": [2, 3, 2, 3]}, {"cls": True, "point": [2, 3]}, {"cls": 1}]
        for obj in cases:
            with self.assertRaises(ValueError):
                pp.parse_proposals(json.dumps({"objects": [obj]}), 10, 10)

    def test_no_opt_in_no_network(self):
        for override in ({"MCV_ALLOW_IMAGE_UPLOAD": "0"}, {"MCV_LLM_URL": "http://example.invalid"},
                         {"MCV_LLM_MODEL": ""}, {"MCV_LLM_URL": "https://example.invalid/?key=private"}):
            with patch.dict(os.environ, {**self.env, **override}), patch.object(pp, "_request") as send:
                with self.assertRaises(ValueError):
                    self.app.process(self.file, "llm")
                send.assert_not_called()

    def test_cached_network_response_survives_failed_sam(self):
        payload = {"choices": [{"message": {"content": json.dumps(self.valid)}}]}
        with patch.dict(os.environ, self.env), patch.object(pp, "_request", return_value=json.dumps(payload).encode()) as send:
            self.app.sam = FakeSAM(True)
            self.app.process(self.file, "llm")
            app = pp.Pipeline(self.app.cache)
            app.sam = FakeSAM()
            out = app.process(self.file, "llm")
            self.assertTrue(out["provenance"]["response_cached"])
            self.assertEqual(out["provenance"]["mask_count"], 1)
            send.assert_called_once()
        for path in self.app.cache.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"never-send-123", path.read_bytes())

    def test_invalid_response_preserved_not_rebilled(self):
        with patch.dict(os.environ, self.env), patch.object(pp, "_request", return_value=b"not-json") as send:
            for _ in range(2):
                with self.assertRaises(ValueError):
                    self.app.process(self.file, "llm")
            self.assertEqual(next(self.app.cache.rglob("response.bin")).read_bytes(), b"not-json")
            send.assert_called_once()

    def test_uncertain_charge_blocks_duplicate(self):
        with patch.dict(os.environ, self.env), patch.object(pp, "_request", side_effect=TimeoutError) as send:
            for _ in range(2):
                with self.assertRaises(RuntimeError):
                    self.app.process(self.file, "llm")
            send.assert_called_once()

    def test_prompt_check_and_spill(self):
        m = np.ones((20, 20), dtype=bool)
        with self.assertRaises(ValueError):
            pp._pick([m], [.99], [[1, 1, 1]], [0, 0, 6, 6])
        with self.assertRaises(ValueError):
            pp._pick([m], [.99], [[1, 1, 1], [1, 2, 0]], None)


if __name__ == "__main__":
    unittest.main()
