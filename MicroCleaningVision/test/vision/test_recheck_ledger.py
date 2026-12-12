"""Synthetic pixel truth and durable round-trip checks. No camera or OpenCV."""
from __future__ import annotations

import json
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from microcleaning.vision.recheck import RecheckPolicy, recheck
from microcleaning.vision.recheck_ledger import read_ledger, record_round


BOXES = {"S01": (0, 0, 60, 40), "S02": (60, 0, 60, 40)}


def frame(counts=(0, 0), *, seed=0, damage=False, intensity=38):
    """Two 40x25 material sites, distinct bright control strips and noisy ramp."""
    rng = random.Random(seed)
    pixels = [[110 + x // 3 for x in range(120)] for _ in range(40)]
    for index, count in enumerate(counts):
        base = 60 * index
        for y in range(2, 36):
            for x in range(2, 7):
                if not damage or index or y < 28:
                    pixels[y][x+base] = 216
        # Split the residual into two islands to catch largest-fragment bias.
        for i in range(count):
            pixels[8+i//40][base + (12+i//2 % 20 if i % 2 == 0 else 51-i//2 % 20)] = intensity
    return [bytes(v + rng.randint(-7, 7) for v in row) for row in pixels]


def measure(counts, **kwargs):
    return recheck(frame((1000, 1000)), frame(counts, **kwargs),
                   frame(seed=3), BOXES, comparable=True)


class PixelRecheck(unittest.TestCase):
    def test_uint8_buffer_and_zero_and_full_removal(self):
        def image(counts):
            return memoryview(b"".join(frame(counts))).cast("B", shape=(40, 120))
        a, b = recheck(image((1000, 1000)), image((1000, 0)), image((0, 0)),
                       BOXES, comparable=True)
        self.assertEqual(a["removal_rate"], 0)
        self.assertEqual(a["decision"], "respray_then_recheck")
        self.assertIsNone(b["removal_rate"])
        self.assertEqual(b["decision"], "review")
        self.assertIn("empty_post", b["reasons"])

    def test_low_contrast_requires_tuning(self):
        args = (frame((1000, 1000), intensity=65), frame((108, 100), seed=32, intensity=68),
                frame(), BOXES)
        uncertain = recheck(*args, comparable=True)
        self.assertEqual([a["decision"] for a in uncertain], ["review", "review"])
        tuned = recheck(*args, comparable=True, policy=RecheckPolicy(residual_max=80))
        self.assertEqual([a["removal_rate"] for a in tuned], [.892, .9])
        self.assertEqual([a["decision"] for a in tuned], ["respray_then_recheck", "pass"])

    def test_rates_and_decisions(self):
        errors = []
        correct = 0
        truth = [999, 875, 510, 301, 201, 119, 101, 100, 99, 96, 50, 1]
        for seed in range(10):
            for pair in zip(truth[::2], truth[1::2]):
                for row, residual in zip(measure(pair, seed=seed), pair):
                    self.assertEqual(row["before_px"], 1000)
                    self.assertEqual(row["after_px"], residual)
                    expected = "pass" if residual <= 100 else "respray_then_recheck"
                    errors.append(abs(row["removal_rate"] * 100 - (100 - residual / 10)))
                    correct += row["decision"] == expected
        print(f"SYNTHETIC n={len(errors)} max_error_pp={max(errors):.3g} "
              f"mean_error_pp={sum(errors)/len(errors):.3g} correct={correct}/{len(errors)}")
        self.assertLess(max(errors), 1e-10)
        self.assertEqual(correct, len(errors))

    def test_gold_conflict_blocks_pass_and_respray(self):
        for residual in (10, 240):
            row, other = measure((residual, 90), damage=True)
            self.assertEqual(row["decision"], "review")
            self.assertIn("gold_structure_mismatch", row["reasons"])
            self.assertFalse(row["gold_passed"])
            self.assertEqual(other["decision"], "pass")

    def test_partial_displacement_or_clipping_invalidates_rate(self):
        pre = frame((400, 1000))
        for x, reason in [(22, "residual_displaced"), (0, "clipped_cluster")]:
            post = [bytearray(row) for row in frame((1, 50))]
            post[27][x] = 30  # One of two remaining pixels is unrelated.
            a, b = recheck(pre, post, frame(), BOXES, comparable=True)
            self.assertEqual(a["decision"], "review")
            self.assertIn(reason, a["reasons"])
            self.assertIsNone(a["removal_rate"])
            self.assertEqual(b["decision"], "pass")

    def test_inconclusive_images(self):
        pre, post, gold = frame((1000, 1000)), frame((50, 50)), frame()
        for before, after, ref, aligned, reason in (
            (pre, post, None, True, "missing_gold"),
            (pre, post, gold, False, "unconfirmed_comparability"),
            (gold, post, gold, True, "empty_baseline"),
            (pre, gold, gold, True, "empty_post"),
            (pre, None, gold, True, "missing_post"),
            (pre, post, pre, True, "invalid_gold"),
            (pre, [bytes([170]*120)]*40, gold, True, "background_changed"),
            (pre, [row[2:]+row[:2] for row in post], gold, True, "gold_structure_mismatch"),
        ):
            for row in recheck(before, after, ref, BOXES, comparable=aligned):
                self.assertIn(reason, row["reasons"])
                self.assertEqual(row["decision"], "review")

    def test_tunable_threshold_and_signed_growth(self):
        pre = frame((500, 1000), intensity=80)
        post = frame((600, 80), intensity=80)
        a, b = recheck(pre, post, frame(), BOXES, comparable=True,
                       policy=RecheckPolicy(residual_max=93))
        self.assertAlmostEqual(a["removal_rate"], -.2)
        self.assertEqual(b["decision"], "pass")
        self.assertEqual(measure((80, 90), intensity=80)[0]["decision"], "review")

    def test_validation(self):
        for kwargs in ({"residual_max": True}, {"min_structure_iou": float("nan")},
                       {"residual_max": 181}, {"max_background_mae": -1}):
            with self.assertRaises(ValueError):
                RecheckPolicy(**kwargs)
        for boxes in ({}, {"a": (0, 0, 30, 20), "b": (20, 10, 4, 4)},
                      {"a": (2, 2, 500, 20)}):
            with self.assertRaises(ValueError):
                recheck(frame(), frame(), frame(), boxes)
        with self.assertRaises(ValueError):
            recheck(frame(), frame()[1:], frame(), BOXES)


class RecheckArchive(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "逐团.sqlite3"
        self.args = dict(run_id="run-1", capture_id="A", before=frame((1000, 1000)),
                         after=frame((108, 100)), gold=frame(seed=5), targets=BOXES,
                         comparable=True, evidence="synthetic")
        self.first = record_round(self.path, **self.args)

    def test_retry_and_replay_after_reopen(self):
        self.assertEqual(self.first["respray_ids"], ["S01"])
        second = record_round(self.path, **dict(self.args, capture_id="B",
                              after=frame((11, 100)), resprayed_ids=["S01"]))
        self.assertEqual(second["respray_ids"], [])
        self.assertEqual(second["previous_sha256"], self.first["sha256"])
        self.assertEqual(second["resprayed_ids"], self.first["respray_ids"])
        self.assertEqual(second["results"][0]["removal_rate"], .989)
        self.assertEqual(read_ledger(self.path, "run-1"), [self.first, second])
        print("SYNTHETIC S01 89.2% -> 98.9%, S02 90.0%, verified SQLite replay")

    def test_cli_round_trip_and_truncation(self):
        job = dict(self.args, run_id="from-pgm", policy={"residual_max": 75})
        folder = self.path.parent
        for role in ("before", "after", "gold"):
            pgm = folder / f"{role}.pgm"
            # First sample is 10. Reading past the header must not trim it.
            pgm.write_bytes(b"P5\n# fixture\n120 40\n255\n\n" + b"".join(job[role])[1:])
            job[role] = pgm.name
        manifest = folder / "sample.json"
        manifest.write_text(json.dumps(job), encoding="utf-8")
        command = [sys.executable, "-B", "-m", "microcleaning.vision.recheck_ledger"]
        root = Path(__file__).resolve().parents[2]
        saved = subprocess.check_output(command + ["record", manifest, self.path], cwd=root)
        restored = subprocess.check_output(command + ["read", self.path, "from-pgm"], cwd=root)
        self.assertEqual(json.loads(restored), [json.loads(saved)])
        self.assertEqual(json.loads(saved)["results"][1]["decision"], "pass")
        pgm.write_bytes(pgm.read_bytes()[:-1])
        bad = subprocess.run(command + ["record", manifest, self.path], cwd=root, capture_output=True)
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn(b"byte count", bad.stderr)

    def test_preserve_frozen_inputs_and_unique_capture(self):
        for change in ({"capture_id": "A"}, {"resprayed_ids": ["S02"]},
                       {"before": frame((999, 1000))}, {"gold": frame(seed=6)},
                       {"policy": RecheckPolicy(residual_max=70)}, {"evidence": "unverified"},
                       {"targets": {"S01": BOXES["S01"]}}):
            args = dict(self.args, capture_id="B")
            args.update(change)
            with self.assertRaises(ValueError):
                record_round(self.path, **args)
        self.assertEqual(read_ledger(self.path, "run-1"), [self.first])

    def test_missing_image_and_record_corruption_detected(self):
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE rounds SET payload='{}'")
        db.close()
        with self.assertRaisesRegex(ValueError, "damaged ledger"):
            read_ledger(self.path, "run-1")
        record_round(self.path, **dict(self.args, run_id="run-2"))
        with sqlite3.connect(self.path) as db:
            db.execute("DELETE FROM images WHERE sha256=?", (self.first["after_sha256"],))
        db.close()
        with self.assertRaisesRegex(ValueError, "damaged frame"):
            read_ledger(self.path, "run-2")
        with self.assertRaisesRegex(ValueError, "damaged frame"):
            record_round(self.path, **dict(self.args, run_id="run-2", capture_id="B",
                                           after=frame((11, 80))))


if __name__ == "__main__":
    unittest.main()
