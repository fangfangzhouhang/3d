"""Synthetic regression tests for the comparison verifier. No dataset or disk I/O."""
import base64
from hashlib import sha256
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

import verify_comparison as audit


def encode(image):
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


class Connectivity(unittest.TestCase):
    def test_blank(self):
        self.assertEqual(audit.connected(np.zeros((3, 5), bool)), (0, 0))

    def test_diagonals_join(self):
        self.assertEqual(audit.connected(np.eye(32, dtype=bool)), (32, 0))

    def test_edges_do_not_wrap(self):
        mask = np.zeros((3, 8), bool)
        mask[0, 7] = mask[1, 0] = True
        self.assertEqual(audit.connected(mask), (1, 0))

    def test_inclusive_thousand_threshold(self):
        mask = np.ones((3, 1000), bool)
        mask[1] = False
        mask[2, 0] = False
        self.assertEqual(audit.connected(mask), (1000, 1))
        mask[2, 0] = True
        self.assertEqual(audit.connected(mask), (1000, 2))


class SyntheticPackage(unittest.TestCase):
    """Two overlapping rectangles, one outline-only box, all files held in RAM."""

    def setUp(self):
        self.folder = Path("synthetic")
        self.rgb = Image.new("RGB", audit.SIZE, (63, 109, 142))
        self.box = [330, 300, 359, 349]
        self.masks = {}
        self.instances = []
        for i, x in enumerate((200, 220), start=1):
            bounds = [x, 310, x+29, 329]
            mask = Image.new("L", audit.SIZE)
            ImageDraw.Draw(mask).rectangle(bounds, fill=255)
            name = f"masks/{i:04}.png"
            self.masks[name] = encode(mask)
            self.instances.append(dict(id=i, cls=1, bbox=bounds, area_px=600, mask=name,
                                       mask_sha256=sha256(self.masks[name]).hexdigest()))
        self.instances.append(dict(id=3, cls=1, bbox=self.box, box_only=True, mask=None))
        self.label = Image.new("L", audit.SIZE, 255)
        ImageDraw.Draw(self.label).rectangle((200, 310, 249, 329), fill=1)
        # Independent ground construction: single known rectangle with inner + outer
        # one-pixel edge, alpha composited by Pillow rather than the verifier's NumPy.
        overlay = self.rgb.convert("RGBA")
        fill = Image.new("RGBA", audit.SIZE)
        ImageDraw.Draw(fill).rectangle((200, 310, 249, 329), fill=(255, 92, 28, 90))
        edge = Image.new("RGBA", audit.SIZE)
        ImageDraw.Draw(edge).rectangle((199, 309, 250, 330), outline=(234, 58, 5, 211), width=2)
        self.display = Image.alpha_composite(Image.alpha_composite(overlay, fill), edge).convert("RGB")
        ImageDraw.Draw(self.display).rectangle(self.box, outline=(18, 95, 210), width=2)
        self.stats = dict(count=2, boxes=1, area=1000, largest=600, largest_connected=1000,
                          components_1000px=1, proposals=3, duplicates=0, overlay="07/v2.1/comparison.png")
        self.meta = dict(image_sha256="synthetic", mode="v2.1", source="model", human_verified=False,
                         heuristic_version="local-regions-v2.1", proposals=[{}, {}, {}], mask_count=2, box_only=1)
        self.report = dict(version="v2.1", status="draft", human_verified=False, train_allowed=False,
                           test_ground_truth_allowed=False, gold_reference=None, stats=self.stats, provenance=self.meta)

    def run_audit(self, **html_overrides):
        comparison = encode(self.display)
        files = {self.folder/name: data for name, data in self.masks.items()}
        files.update({self.folder/"label.png": encode(self.label), self.folder/"comparison.png":comparison,
                      self.folder/"instances.json":json.dumps(self.instances).encode(),
                      self.folder/"experiment.json":json.dumps(self.report).encode()})
        html = dict(self.stats, src="data:image/png;base64," + base64.b64encode(comparison).decode())
        html.update(html_overrides)
        def listed(directory):
            return iter(p for p in files if p.parent == directory)
        def load(path, mode="L"):
            with Image.open(io.BytesIO(files[path])) as image:
                self.assertEqual((image.mode, image.size), (mode, audit.SIZE))
                return np.array(image)
        with patch.object(Path, "read_bytes", lambda path: files[path]), patch.object(Path, "iterdir", listed),                 patch.object(audit, "png", load):
            return audit.check_version(7, self.folder, "synthetic", "v2.1", None,
                                       np.asarray(self.rgb), self.stats, html)

    def test_union_not_double_counted_and_box_excluded(self):
        result = self.run_audit()
        self.assertEqual((result["area"], result["window"], result["boxes"]), (1000, 1000, 1))

    def test_reject_double_count_even_when_html_agrees(self):
        self.stats["area"] = 1200
        with self.assertRaisesRegex(ValueError, "machine summary discrepancy"):
            self.run_audit()

    def test_reject_missing_overlay(self):
        self.display.paste(self.rgb.crop((190, 300, 260, 340)), (190, 300))
        with self.assertRaisesRegex(ValueError, "comparison image inconsistent"):
            self.run_audit()

    def test_reject_filled_box(self):
        ImageDraw.Draw(self.display).rectangle(self.box, fill=(18, 95, 210))
        with self.assertRaisesRegex(ValueError, "comparison image inconsistent"):
            self.run_audit()

    def test_reject_one_missing_edge_pixel(self):
        self.display.putpixel((199, 309), self.rgb.getpixel((199, 309)))
        with self.assertRaisesRegex(ValueError, "comparison image inconsistent"):
            self.run_audit()

    def test_reject_one_missing_label_pixel(self):
        self.label.putpixel((209, 315), 255)
        with self.assertRaisesRegex(ValueError, "class pixels inconsistent"):
            self.run_audit()

    def test_reject_box_area(self):
        self.instances[2]["area_px"] = 1500
        with self.assertRaisesRegex(ValueError, "box counted as mask"):
            self.run_audit()

    def test_reject_html_substitution(self):
        with self.assertRaisesRegex(ValueError, "embedded image not identical"):
            self.run_audit(src="data:image/png;base64,"+base64.b64encode(encode(self.rgb)).decode())

    def test_reject_html_area(self):
        with self.assertRaisesRegex(ValueError, "HTML number mismatch"):
            self.run_audit(area=1200)

    def test_reject_candidate_as_ground_truth(self):
        self.report["test_ground_truth_allowed"] = True
        with self.assertRaisesRegex(ValueError, "unverified status not preserved"):
            self.run_audit()


if __name__ == "__main__":
    unittest.main()
