"""The only change between the historical locator and 1.1 is the top-four cut."""
import sys
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import local_proposals


class Uncapped(unittest.TestCase):
    def test_no_top_four_cut(self):
        image = Image.new("L", (480, 320), 196)
        draw = ImageDraw.Draw(image)
        for i in range(9):
            x, y = 45 + (i % 3) * 140, 45 + (i // 3) * 90
            draw.ellipse((x, y, x + 13, y + 12), fill=12 + i * 4)
        result = local_proposals(image)
        self.assertEqual(len(result), 9)
        self.assertEqual(result, local_proposals(image))
        self.assertEqual(len({tuple(p["point"]) for p in result}), 9)
