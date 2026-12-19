"""Local geometry, abstention and version separation, all on isolated data."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pipeline as pp
import regional as reg
from compare_local import draw_candidates


def tile(box, size=(240, 180)):
    frame = Image.new("L", size, 198)
    ImageDraw.Draw(frame).rectangle(box, fill=112)
    return frame


def fake_mask(shape, box):
    mask = np.zeros(shape, dtype=bool)
    l,t,r,b = box
    mask[t:b+1,l:r+1] = True
    return dict(mask=pp._png(mask), box=list(box))


class LocalRegions(unittest.TestCase):
    def test_broad_uniform_region_survives_old_area_cut(self):
        frame = tile((64, 50, 178, 129))
        regs = reg.propose(frame, [])
        self.assertTrue(any(p["support_px"] > frame.width*frame.height*.10 for p in regs))
        self.assertTrue(any(64 <= p["point"][0] <= 178 and 50 <= p["point"][1] <= 129 for p in regs))

    def test_boundary_patch_and_long_strip(self):
        for box in [(0, 44, 75, 135), (34, 60, 199, 94)]:
            self.assertTrue(reg.propose(tile(box), []), box)

    def test_full_frame_flat_and_thin_rule(self):
        self.assertFalse(reg.propose(Image.new("RGB", (700, 350), "gray"), []))
        self.assertFalse(reg.propose(tile((88,0,90,179)), []))

    def test_native_coordinates_after_preview(self):
        image = tile((1000, 200, 1330, 440), (1600, 960))
        p = reg.propose(image, [])[0]
        self.assertGreater(p["point"][0], 990)
        self.assertLess(p["box"][2], image.width)
        self.assertLess(p["box"][3], image.height)

    def test_connect_components_do_not_join_adjacent_separate_runs(self):
        a = np.array([[1,0,0,1,0],[0,1,0,1,0],[0,0,0,1,1]], bool)
        self.assertEqual(sorted(len(x) for x,_ in reg._components(a,1)), [2,4])
        a[1,2] = True
        self.assertEqual([len(x) for x,_ in reg._components(a,1)], [7])

    def test_near_duplicate_suppressed_not_neighbour(self):
        masks = [dict(fake_mask((60, 80), b), id=str(i), cls=1)
                 for i,b in enumerate([(2,2,21,21),(3,3,20,20),(22,1,38,20)])]
        kept, gone = reg.deduplicate(masks)
        self.assertEqual([a["id"] for a in kept], ["0","2"])
        self.assertEqual(gone,[{"dropped":"1","kept":"0"}])

    def test_low_confidence_on_structure_or_spill_leaves_box(self):
        p = dict(box=[15,15,34,34], point=[20,20], support_px=400,
                 positives=[[20,20],[27,28]], negatives=[[1,1]], edge=False,structural_risk=True)
        class Weak:
            def predict(self, pts, box):
                if box is None:
                    return fake_mask((60,60),(0,0,59,59)), .99
                return fake_mask((60,60),(15,15,34,34)), .42
        with self.assertRaises(ValueError):
            reg.choose(Weak(), p, (60,60))
        self.assertEqual(p["choice"], "review_box")
        self.assertEqual({t["reason"] for t in p["trials"]},{"spill","uncertain_at_structure"})

    def test_single_good_prompt_on_edge_needs_review(self):
        p = dict(box=[0,15,19,34], point=[10,20], support_px=400,
                 positives=[[10,20],[17,28]], negatives=[], edge=True, structural_risk=False)
        class Unstable:
            def predict(self, pts, box):
                return fake_mask((60,60),(0,15,19,34)), (.88 if box==p["box"] else .42)
        with self.assertRaises(ValueError):
            reg.choose(Unstable(), p, (60,60))
        self.assertEqual(p["reason"], "unconfirmed_clipped_region")

    def test_no_network_when_sam_missing(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(pp,"_request",side_effect=AssertionError):
            photo = Path(tmp)/"sample.png"
            tile((58,48,169,119)).save(photo)
            flow=pp.Pipeline(Path(tmp))
            with patch.object(flow.sam,"prepare",side_effect=RuntimeError):
                for mode in ("v2","v2.1"):
                    out = flow.process(photo, mode)
                    self.assertGreater(out["provenance"]["box_only"],0)
                    self.assertFalse(out["provenance"]["human_verified"])
                    self.assertTrue(all(i.get("box") and "mask" not in i for i in out["instances"]))
            self.assertFalse(pp._request.called)

    def test_cap_reports_overflow_without_truncation(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(pp,"local_proposals",return_value=[{}]*513):
            photo = Path(tmp)/"sample.png"
            tile((58,48,169,119)).save(photo)
            with self.assertRaisesRegex(ValueError,"512"):
                pp.Pipeline(Path(tmp)).process(photo)

    def test_connected_area_separate_from_instance_and_box(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mask = Image.new("L",(80,60))
            d = ImageDraw.Draw(mask)
            d.rectangle((5,5,14,14),fill=255)
            d.rectangle((45,10,49,14),fill=255)
            mask.save(root/"mask.png")
            stats = draw_candidates(Image.new("RGB",mask.size), [root/"mask.png"]*2, [[60,30,75,48]],root/"overlay.png")
            self.assertEqual((stats["area"],stats["largest"],stats["largest_connected"],stats["boxes"]), (125,125,100,1))
