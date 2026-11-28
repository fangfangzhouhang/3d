"""Independent Mock geometry checks; no Bridge or device controller is constructed.

Run from MicroCleaningVision: python -B -m unittest discover -s webui/docs
-p test_shape_bridge_delta7.py -v. This file is intentionally outside the legacy
test/ inventory, so its evidence is reported separately from the 886-test suite.
"""
from __future__ import annotations

import copy
import json
import math
from pathlib import Path
import unittest

from webui.shape_bridge import GeometryError, annotation_fields, target_area_before


PANORAMA = dict(width_px=1200, height_px=800, range_mm=dict(width=30, height=20))
BOX = [[100, 100], [260, 100], [260, 180], [100, 180]]


class ShapeAreaTests(unittest.TestCase):
    def assert_area(self, geometry, expected):
        fields = annotation_fields(geometry, PANORAMA)
        self.assertAlmostEqual(fields["area_px2"], expected)
        self.assertAlmostEqual(fields["area_before"], expected * (30 / 1200) * (20 / 800))
        self.assertEqual(fields["area_unit"], "mm2")
        self.assertFalse(fields["physical_effect_verified"])
        self.assertEqual(fields["geometry_evidence"], "synthetic_ui_scenario")
        return fields

    def test_circle_analytic_area_and_mutually_exclusive_storage(self):
        fields = self.assert_area(dict(shape="circle", cx=300, cy=240, r=40), math.pi * 40**2)
        self.assertNotIn("points", fields)
        self.assertEqual((fields["cx"], fields["cy"], fields["r"]), (300, 240, 40))

    def test_rectangle_analytic_area_and_canonical_corners(self):
        fields = self.assert_area(dict(shape="rect", points=list(reversed(BOX))), 160 * 80)
        self.assertEqual(fields["points"], BOX)
        for key in ("cx", "cy", "r"):
            self.assertNotIn(key, fields)

    def test_ellipse_analytic_area(self):
        fields = self.assert_area(dict(shape="ellipse", points=BOX), math.pi * 80 * 40)
        self.assertNotIn("cx", fields)
        self.assertNotIn("r", fields)

    def test_polygon_shoelace_area_and_centroid_both_orientations(self):
        points = [[0, 0], [120, 0], [0, 60]]
        for contour in (points, list(reversed(points))):
            with self.subTest(contour=contour):
                fields = self.assert_area(dict(shape="polygon", points=contour), 120 * 60 / 2)
                self.assertAlmostEqual(fields["gx"], 1)
                self.assertAlmostEqual(fields["gy"], .5)

    def test_concave_area_is_not_its_bounding_rectangle(self):
        points = [[0, 0], [6, 0], [6, 2], [2, 2], [2, 6], [0, 6]]
        self.assert_area(dict(shape="polygon", points=points), 20)

    def test_asymmetric_existing_panorama_mapping_multiplies_both_axes(self):
        panorama = dict(width_px=600, height_px=400, range_mm=dict(width=30, height=10))
        fields = annotation_fields(dict(shape="rect", points=BOX), panorama)
        self.assertAlmostEqual(fields["area_before"], 160 * 80 * .05 * .025)

    def test_existing_input_objects_and_nested_points_remain_unchanged(self):
        geometry = dict(shape="polygon", points=copy.deepcopy(BOX))
        before, panorama_before = copy.deepcopy(geometry), copy.deepcopy(PANORAMA)
        result = annotation_fields(geometry, PANORAMA)
        result["points"][0][0] = 999
        self.assertEqual(geometry, before)
        self.assertEqual(PANORAMA, panorama_before)


class ShapeRejectionTests(unittest.TestCase):
    def test_circle_and_points_storage_cannot_coexist(self):
        for geometry in (
            dict(shape="circle", cx=300, cy=240, r=40, points=[]),
            dict(shape="polygon", points=BOX, r=None),
            dict(shape="rect", points=BOX, cx=0),
        ):
            with self.subTest(geometry=geometry), self.assertRaises(GeometryError):
                annotation_fields(geometry, PANORAMA)

    def test_nonfinite_boolean_string_and_oversized_numbers_are_rejected(self):
        for value in (float("nan"), float("inf"), -float("inf"), True, "10", 10**400):
            with self.subTest(value=value), self.assertRaises(GeometryError):
                annotation_fields(dict(shape="circle", cx=300, cy=240, r=value), PANORAMA)

    def test_shapes_must_have_positive_area_and_stay_inside_image(self):
        invalid = [
            dict(shape="circle", cx=40, cy=40, r=0),
            dict(shape="circle", cx=40, cy=40, r=41),
            dict(shape="rect", points=[[0, 0]] * 4),
            dict(shape="polygon", points=[[0, 0], [40, 0], [80, 0]]),
            dict(shape="polygon", points=[[-1, 0], [40, 0], [40, 40]]),
            dict(shape="polygon", points=[[0, 0], [1201, 0], [40, 40]]),
        ]
        for geometry in invalid:
            with self.subTest(geometry=geometry), self.assertRaises(GeometryError):
                annotation_fields(geometry, PANORAMA)
        self.assertEqual(annotation_fields(dict(shape="circle", cx=40, cy=40, r=40), PANORAMA)["r"], 40)

    def test_nonzero_shoelace_self_intersection_is_rejected(self):
        points = [[0, 0], [80, 60], [0, 60], [120, 0]]
        # Independent arithmetic gives 1200 px² despite the edge crossing.
        twice = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1]))
        self.assertEqual(abs(twice) / 2, 1200)
        with self.assertRaises(GeometryError):
            annotation_fields(dict(shape="polygon", points=points), PANORAMA)

    def test_unknown_shape_bad_vertex_counts_and_non_box_corners_are_rejected(self):
        invalid = [
            dict(shape="line", points=BOX), dict(shape="polygon", points=BOX[:2]),
            dict(shape="polygon", points=BOX * 65), dict(shape="rect", points=BOX[:3]),
            dict(shape="ellipse", points=[[0, 0], [20, 3], [20, 20], [0, 20]]),
            dict(shape="polygon", points=[[0, 0, 1], [40, 0], [40, 40]]),
            dict(shape="polygon", points=[[0, 0], [40, 0], [40, 0], [40, 40]]),
        ]
        for geometry in invalid:
            with self.subTest(geometry=geometry), self.assertRaises(GeometryError):
                annotation_fields(geometry, PANORAMA)

    def test_missing_or_invalid_coordinate_mapping_is_rejected(self):
        geometry = dict(shape="rect", points=BOX)
        for panorama in ({}, {**PANORAMA, "width_px": 0}, {**PANORAMA, "range_mm": {"width": 30, "height": -1}}):
            with self.subTest(panorama=panorama), self.assertRaises(GeometryError):
                annotation_fields(geometry, panorama)


class LegacyAreaTests(unittest.TestCase):
    def test_frozen_delta4_archive_t6_reads_150_without_field_migration(self):
        archive = json.loads((Path(__file__).parent / "report_d3deeb3356d99359-delta4.json").read_text(encoding="utf-8"))
        target = next(t for t in archive["targets"] if t["id"] == "T6")
        original = copy.deepcopy(target)
        self.assertEqual(target_area_before(target, archive["panorama"]), 150)
        self.assertEqual(target, original)
        for field in ("shape", "points", "cx", "cy", "r"):
            self.assertNotIn(field, target)

    def test_script_only_target_keeps_original_area_verbatim_without_migration(self):
        target = dict(id="T6", source="manual", gx=17.4, gy=11.9, area_before=150)
        before = copy.deepcopy(target)
        self.assertEqual(target_area_before(target, PANORAMA), 150)
        self.assertEqual(target, before)

    def test_legacy_analytic_circle_and_new_geometry_recompute_without_mutation(self):
        legacy = dict(cx=300, cy=240, r=40, area_before=-999)
        before = copy.deepcopy(legacy)
        self.assertAlmostEqual(target_area_before(legacy, PANORAMA), math.pi)
        self.assertEqual(legacy, before)
        current = dict(shape="rect", points=BOX, area_before=-999)
        self.assertAlmostEqual(target_area_before(current, PANORAMA), 8)


if __name__ == "__main__":
    unittest.main()
