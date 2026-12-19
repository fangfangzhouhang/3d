"""Isolated pixel edits and a synthetic signed-index fixture. No Drive or SAM needed."""
import base64
from copy import deepcopy
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mask_edit as edit
import store


SIZE = (24, 16)


def polygon(key="part", cls=1, x=3, y=2):
    return dict(id=key, cls=cls, polygon=[[x,y],[x+5,y],[x+5,y+5],[x,y+5]])


def encode(im, fmt="PNG"):
    stream = io.BytesIO()
    im.save(stream, format=fmt)
    return stream.getvalue()


def pixels(instance):
    return np.asarray(store._raster(instance, SIZE)) != 0


def stroke(mode="add", radius=1, pts=None):
    return dict(mode=mode, radius=radius, points=[[4, 4]] if pts is None else pts)


class BrushTests(unittest.TestCase):
    def test_edit_machine_mask_and_preserve_input(self):
        im = Image.new("L", SIZE)
        ImageDraw.Draw(im).rectangle((3, 2, 8, 7), fill=255)
        machine = dict(id="A01", cls=1, mask=base64.b64encode(encode(im)).decode(),
                       box=[3,2,8,7], origin="v2.1_sam", confidence=.87)
        before = deepcopy(machine)
        edited = edit.apply_strokes(machine, SIZE, [
            stroke(pts=[[7,5],[15,5]]), stroke("erase", 1, [[3,2]])])
        self.assertEqual(machine, before)
        self.assertEqual((edited["id"], edited["cls"], edited["origin"]),
                         ("A01", 1, "human_brush"))
        self.assertEqual(edited["box"], [3,2,16,7])
        self.assertNotIn("confidence", edited)
        with Image.open(io.BytesIO(base64.b64decode(edited["mask"]))) as output:
            self.assertEqual((output.mode, output.format, output.size), ("L", "PNG", SIZE))
            self.assertEqual(set(np.unique(np.asarray(output))), {0, 255})
        mask = pixels(edited)
        self.assertTrue(mask[5, 7:17].all())
        self.assertFalse(mask[2,3])

    def test_drawing_on_hint_never_fills_rectangle(self):
        hint = dict(id="A02", cls=0, box=[0,0,23,15], box_only=True)
        edited = edit.apply_strokes(hint, SIZE, [stroke(pts=[[0,0]])])
        self.assertNotIn("box_only", edited)
        self.assertEqual(edited["box"], [0,0,1,1])
        self.assertEqual(pixels(edited).sum(), 3)
        self.assertEqual(edited["cls"], 0)

    def test_polygon_erasure_and_ordered_edits(self):
        item = polygon()
        erased = edit.apply_strokes(item, SIZE, [stroke("erase")])
        self.assertFalse(pixels(erased)[4,4])
        self.assertNotIn("polygon", erased)
        self.assertTrue(pixels(edit.apply_strokes(erased, SIZE, [stroke()]))[4,4])
        with self.assertRaisesRegex(ValueError, "删除"):
            edit.apply_strokes(item, SIZE, [stroke("erase", 50)])

    def test_reject_bad_dimensions_points_size_and_mode(self):
        for wrong in [(0,2), (25000,10000), (True,1), (2.5, 1)]:
            with self.subTest(size=wrong), self.assertRaises(ValueError):
                edit.apply_strokes(polygon(), wrong, [stroke()])
        for bad in [stroke("toggle"), stroke(radius=True), stroke(radius=0), stroke(radius=101),
                    stroke(radius=3.5), stroke(pts=[]), stroke(pts=[[0,16]]),
                    stroke(pts=[[True,2]]), stroke(pts=[[float("nan"),2]]),
                    stroke(pts=[[-1,3]]), stroke(pts=[[2,3]]*16385),
                    stroke(radius=100, pts=[[3,3]]*4000), None]:
            with self.assertRaises(ValueError):
                edit.apply_strokes(polygon(), SIZE, [bad])
        with self.assertRaises(ValueError):
            edit.apply_strokes(polygon(), SIZE, [stroke()]*257)

    def test_fill_is_idempotent_and_explicit_ignore_is_untouched(self):
        items = [polygon(), polygon("ignore",255,11), polygon("structure",0,16)]
        before = deepcopy(items)
        filled = edit.fill_substrate(items, SIZE)
        self.assertEqual(items, before)
        self.assertEqual((len(filled), filled[-1]["cls"], filled[-1]["origin"]),
                         (4, 2, "human_substrate"))
        np.testing.assert_array_equal(pixels(filled[-1]),
                                      ~np.logical_or.reduce([pixels(i) for i in items]))
        self.assertEqual(edit.fill_substrate(filled, SIZE), filled)
        # Removing a foreground instance and explicitly reconfirming extends the
        # same background instance, without changing the previous saved mask.
        removed = edit.fill_substrate(filled[1:], SIZE)
        self.assertEqual(len(removed), 3)
        self.assertEqual(removed[-1]["id"], filled[-1]["id"])
        self.assertTrue(pixels(removed[-1])[4,4])
        self.assertFalse(pixels(filled[-1])[4,4])

    def test_empty_fill_blue_boxes_and_limits(self):
        empty = edit.fill_substrate([], SIZE)
        self.assertEqual(empty[0]["box"], [0,0,23,15])
        self.assertTrue(pixels(empty[0]).all())
        with self.assertRaisesRegex(ValueError, "蓝框"):
            edit.fill_substrate([dict(id="box", cls=1, box=[1,1,3,3])], SIZE)
        with self.assertRaisesRegex(ValueError, "重复"):
            edit.fill_substrate([polygon(), polygon()], SIZE)
        with self.assertRaisesRegex(ValueError, "512"):
            edit.fill_substrate([polygon(str(i)) for i in range(512)], SIZE)


class TidyTests(unittest.TestCase):
    def candidate(self, a):
        data = encode(Image.fromarray(a.astype(np.uint8)*255))
        return dict(id="A04", cls=1, mask=base64.b64encode(data).decode(), origin="v2.1_sam")

    def test_disconnected_region_and_hole_are_measured_separately(self):
        a = np.zeros(SIZE[::-1], bool)
        a[3:14, 5:14] = True
        a[6:9, 8:12] = False
        a[2:9, 17:22] = True
        original = self.candidate(a)
        before = deepcopy(original)
        preview = edit.tidy_mask(original, SIZE)
        self.assertEqual(original, before)
        self.assertEqual((preview["removed"], preview["filled"]), (35, 12))
        self.assertEqual(preview["instance"]["origin"], "human_tidy")
        self.assertEqual(preview["instance"]["box"], [5,3,13,13])
        self.assertEqual(pixels(preview["instance"]).sum(), 99)

    def test_diagonal_connection_and_open_edge_stay_in_place(self):
        a = np.zeros(SIZE[::-1], bool)
        a[:9,:9] = True
        a[2:5,:4] = False
        a[9:,9:13] = True
        result = edit.tidy_mask(self.candidate(a), SIZE)
        self.assertEqual((result["removed"], result["filled"]), (0, 0))
        np.testing.assert_array_equal(pixels(result["instance"]), a)

    def test_reject_hint_and_do_not_treat_entire_box_as_mask(self):
        with self.assertRaisesRegex(ValueError, "蓝框"):
            edit.tidy_mask(dict(id="A03", cls=1, box=[0,0,12,13]), SIZE)

    def test_small_random_components_against_independent_flood_fill(self):
        def flood(a, diagonals):
            remain = set(zip(*np.nonzero(a)))
            while remain:
                point = remain.pop()
                points, frontier = {point}, [point]
                while frontier:
                    y,x = frontier.pop()
                    for dy in (-1,0,1):
                        for dx in (-1,0,1):
                            q = (y+dy,x+dx)
                            if (diagonals or not dx*dy) and q in remain:
                                remain.remove(q)
                                points.add(q)
                                frontier.append(q)
                yield points

        rng = np.random.default_rng(101)
        for rows, cols in [(22,13), (12,29), (1,15), (17,1), (1,1)]:
            for _ in range(8):
                a = rng.random((rows,cols)) < .63
                a[0,0] = True
                parts = sorted(flood(a, True), key=len, reverse=True)
                if len(parts)>1 and len(parts[0]) == len(parts[1]):
                    continue  # Either largest component is a valid preview.
                expected = np.zeros_like(a)
                expected[tuple(zip(*parts[0]))] = True
                removed = int(a.sum()-expected.sum())
                filled = 0
                for background in flood(~expected, False):
                    if all(0<y<rows-1 and 0<x<cols-1 for y,x in background):
                        expected[tuple(zip(*background))] = True
                        filled += len(background)
                result = edit.tidy_mask(self.candidate(a), (cols,rows))
                self.assertEqual((result["removed"], result["filled"]), (removed, filled))
                observed = np.asarray(store._raster(result["instance"], (cols,rows))) != 0
                np.testing.assert_array_equal(observed, expected)


def digest(data):
    return sha256(data).hexdigest()


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.archive = Path(tmp.name)
        self.store = store.Store(self.archive/"db")
        self.root = self.store.root/"reports"/edit._REPORT
        self.old = self.archive/"legacy"
        for sub in ("树脂", "塑料"):
            (self.old/sub).mkdir(parents=True)
        rows = []
        mask = Image.new("L", SIZE)
        ImageDraw.Draw(mask).rectangle((3,2,8,7), fill=255)
        encoded = encode(mask)
        for i in range(1,13):
            original = encode(Image.new("RGB", SIZE, (i*19, 80, 214)), "JPEG")
            key = digest(original)
            (self.old/"树脂"/f"{i:02}.jpg").write_bytes(original)
            target = self.root/f"{i:02}"/"v2.1"
            (target/"masks").mkdir(parents=True)
            (target.parent/"original.jpg").write_bytes(original)
            (target/"masks"/"0001.png").write_bytes(encoded)
            rows.append(dict(id=key, n=i, original=f"{i:02}/original.jpg"))
            labels = [dict(id="A01", cls=1, origin="v2.1_sam", label="uncured_target",
                           bbox=[3,2,8,7], mask="masks/0001.png", mask_sha256=digest(encoded),
                           area_px=36),
                      dict(id="A02", cls=1, origin="v2.1_box", label="uncured_target",
                           bbox=[2,2,20,15], mask=None, box_only=True)]
            (target/"instances.json").write_text(json.dumps(labels))
            meta = dict(source="model", mode="v2.1", status="draft", human_verified=False,
                        image_sha256=key, box_only=1, mask_count=1)
            exp = dict(source="local_inference", version="v2.1", status="draft",
                       human_verified=False, train_allowed=False, test_ground_truth_allowed=False,
                       provenance=meta)
            (target/"experiment.json").write_text(json.dumps(exp))
        self.store.ingest(self.archive, self.old)
        (self.root/"results.json").write_text(json.dumps(dict(
            rows=rows, source_unchanged=True, training=False,
            human_verified=False, external_vlm_used=False, gold_reference=None)))
        self.first = rows[0]["id"]
        self.second = rows[1]["id"]
        self.folder = self.root/"01"/"v2.1"
        self.addCleanup(edit._available.cache_clear)
        self.sign()

    def sign(self):
        lines = [f"{digest(p.read_bytes())}  {p.relative_to(self.root).as_posix()}\n"
                 for p in self.root.rglob("*") if p.is_file() and p.name != "SHA256SUMS.txt"]
        contents = "".join(lines).encode()
        (self.root/"SHA256SUMS.txt").write_bytes(contents)
        pin = patch.object(edit, "_PIN", digest(contents))
        pin.start()
        self.addCleanup(pin.stop)

    def test_advertise_and_load_only_machine_candidates(self):
        catalog = self.store.catalog.read_bytes()
        self.assertEqual(len(edit.candidate_ids(self.store)), 12)
        data = edit.candidate_from_report(self.store, self.first)
        self.assertEqual(data["provenance"]["source"], "model")
        self.assertFalse(data["provenance"]["human_verified"])
        self.assertFalse(data["provenance"]["train_allowed"])
        self.assertEqual(pixels(data["instances"][0]).sum(), 36)
        self.assertIsNone(store._raster(data["instances"][1], SIZE))
        self.assertNotIn("mask", data["instances"][1])
        self.assertEqual(self.store.catalog.read_bytes(), catalog)

    def test_tampering_after_cached_list_is_detected(self):
        self.assertIn(self.first, edit.candidate_ids(self.store))
        (self.folder/"masks"/"0001.png").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            edit.candidate_from_report(self.store, self.first)
        self.assertTrue(edit.candidate_from_report(self.store, self.second))

    def test_missing_report_and_bad_key(self):
        for key in ["../01", "0"*64, None]:
            with self.assertRaises(ValueError):
                edit.candidate_from_report(self.store, key)
        (self.root/"SHA256SUMS.txt").unlink()
        self.assertEqual(edit.candidate_ids(self.store), set())
        with self.assertRaises(ValueError):
            edit.candidate_from_report(self.store, self.first)

    def test_wrong_photo_even_with_valid_bundle_digest(self):
        filename = self.folder/"experiment.json"
        experiment = json.loads(filename.read_bytes())
        experiment["provenance"]["image_sha256"] = self.second
        filename.write_text(json.dumps(experiment))
        self.sign()
        with self.assertRaises(ValueError):
            edit.candidate_from_report(self.store, self.first)
        self.store.image_path(self.second).write_bytes(b"replaced")
        with self.assertRaises(ValueError):
            edit.candidate_from_report(self.store, self.second)

    def test_do_not_follow_untrusted_metadata_or_promote_box(self):
        filename = self.folder/"instances.json"
        labels = json.loads(filename.read_bytes())
        for field, invalid in [("mask","../../outside.png"), ("cls",0),
                               ("bbox",[3,2,9,7]), ("area_px",42)]:
            with self.subTest(field=field):
                mutated = deepcopy(labels)
                mutated[0][field] = invalid
                filename.write_text(json.dumps(mutated))
                self.sign()
                with self.assertRaises(ValueError):
                    edit.candidate_from_report(self.store, self.first)
        labels[1]["bbox"] = [3,2,24,7]
        filename.write_text(json.dumps(labels))
        self.sign()
        with self.assertRaises(ValueError):
            edit.candidate_from_report(self.store, self.first)


if __name__ == "__main__":
    unittest.main()
