"""Independent pixel controls for recheck drift, damage and image reuse."""

from pathlib import Path
import tempfile
import unittest

from microcleaning.vision.recheck import recheck
from microcleaning.vision.recheck_ledger import record_round, read_ledger


def specimen(rows=0, *, shift=0, cut=False):
    # 24 x 24 material site. Two darker rows (8.33%) survive a brightness
    # shift even when every other pixel is pushed across the threshold.
    data = [bytearray([112] * 40) for _ in range(40)]
    for row in data[3:7]:
        row[8:32] = bytes([205] * 24)
        if cut:
            row[20] = 112
    for y in range(rows):
        data[10+y][8:32] = bytes([36 if y < 2 else 60] * 24)
    return [bytes(p + shift for p in row) for row in data]


class RecheckGuardTests(unittest.TestCase):
    def setUp(self):
        self.args = dict(before=specimen(24), gold=specimen(),
                         targets={"A": (0, 0, 40, 40)}, comparable=True)

    def test_global_brightening_cannot_remove_material(self):
        for shift in (8, 12, 20):
            with self.subTest(shift=shift):
                row, = recheck(after=specimen(24, shift=shift), **self.args)
                self.assertEqual(row["after_px"], 576)
                self.assertNotEqual(row["decision"], "pass")
                self.assertIn(row["removal_rate"], (0, None))

    def test_partial_removal_under_shift_retains_near_threshold_pixels(self):
        row, = recheck(after=specimen(12, shift=12), **self.args)
        self.assertEqual(row["removal_rate"], .5)
        self.assertEqual(row["decision"], "respray_then_recheck")

    def test_thin_cut_blocks_high_iou_pass(self):
        intact, = recheck(after=specimen(2), **self.args)
        self.assertEqual(intact["decision"], "pass")
        damaged, = recheck(after=specimen(2, cut=True), **self.args)
        self.assertGreater(damaged["structure_iou_after"], .95)
        self.assertFalse(damaged["gold_passed"])
        self.assertEqual(damaged["decision"], "review")
        self.assertIn("gold_structure_mismatch", damaged["reasons"])

    def test_reusing_nonadjacent_after_is_atomic(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "recheck.db"
            args = dict(self.args, run_id="test", evidence="synthetic")
            first = record_round(path, capture_id="a", after=specimen(12), **args)
            second = record_round(path, capture_id="b", after=specimen(6), **args)
            with self.assertRaisesRegex(ValueError, "after image reused"):
                record_round(path, capture_id="c", after=specimen(12), **args)
            self.assertEqual(read_ledger(path, "test"), [first, second])
            third = record_round(path, capture_id="c", after=specimen(2), **args)
            self.assertEqual(third["round"], 3)

    def test_local_brightening_near_residual_is_inconclusive(self):
        patch = [bytearray(row) for row in specimen(24)]
        for row in patch[8:36]:
            row[6:34] = bytes(v + 12 for v in row[6:34])
        row, = recheck(after=patch, **self.args)
        self.assertEqual(row["decision"], "review")
        self.assertIsNone(row["removal_rate"])
        self.assertIn("uncertain_clearance", row["reasons"])
