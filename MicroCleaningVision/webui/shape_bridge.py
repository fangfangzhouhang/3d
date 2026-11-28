"""Geometry for the Mock kiosk; no device, motion, or algorithm dependencies.

The panorama already maps its image extent to a synthetic mm extent. Its area
Jacobian is derived here, never from a new physical calibration constant.
This module does not change the Delta 4 script or mutate a bridge state.
"""
from __future__ import annotations

import math


class GeometryError(ValueError):
    pass


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise GeometryError("轮廓坐标必须是有限数字")
    try:
        result = float(value)
    except (ValueError, OverflowError) as exc:
        raise GeometryError("轮廓坐标必须是有限数字") from exc
    if not math.isfinite(result):
        raise GeometryError("轮廓坐标必须是有限数字")
    return result


def _cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(a, b, p):
    return (min(a[0], b[0]) <= p[0] <= max(a[0], b[0])
            and min(a[1], b[1]) <= p[1] <= max(a[1], b[1]))


def _intersects(a, b, c, d):
    ab_c, ab_d, cd_a, cd_b = _cross(a, b, c), _cross(a, b, d), _cross(c, d, a), _cross(c, d, b)
    return ((ab_c * ab_d < 0 and cd_a * cd_b < 0)
            or (ab_c == 0 and _on_segment(a, b, c))
            or (ab_d == 0 and _on_segment(a, b, d))
            or (cd_a == 0 and _on_segment(c, d, a))
            or (cd_b == 0 and _on_segment(c, d, b)))


def _simple(points):
    count = len(points)
    for i, a in enumerate(points):
        b = points[(i + 1) % count]
        if a == b:
            return False
        for j in range(i + 1, count):
            if j == i + 1 or (i == 0 and j == count - 1):
                continue
            if _intersects(a, b, points[j], points[(j + 1) % count]):
                return False
    return True


def annotation_fields(geometry, panorama):
    """Validate one image-pixel contour and return normalized target fields.

    Circle uses cx/cy/r only. Box-based shapes store four bounding corners;
    polygons store 3..256 vertices (freehand's <=48 budget belongs to the UI).
    No input objects are modified. Validation finishes before a caller mutates
    a target, allowing rejection to leave the entire ledger unchanged.
    """
    if not isinstance(geometry, dict) or not isinstance(panorama, dict):
        raise GeometryError("需要轮廓及对应全景图")
    width, height = (_number(panorama.get(key)) for key in ("width_px", "height_px"))
    extent = panorama.get("range_mm")
    if not isinstance(extent, dict):
        raise GeometryError("全景图缺少坐标映射")
    range_w, range_h = (_number(extent.get(key)) for key in ("width", "height"))
    if min(width, height, range_w, range_h) <= 0:
        raise GeometryError("全景图坐标映射必须为正")
    shape = geometry.get("shape")
    if shape == "circle":
        if "points" in geometry:
            raise GeometryError("圆只保存 cx/cy/r，不能同时保存 points")
        cx, cy, radius = (_number(geometry.get(key)) for key in ("cx", "cy", "r"))
        if radius <= 0 or cx - radius < 0 or cy - radius < 0 or cx + radius > width or cy + radius > height:
            raise GeometryError("圆必须完整位于全景图内且半径大于零")
        normalized = dict(shape=shape, cx=cx, cy=cy, r=radius)
        area_px = math.pi * radius ** 2
    elif shape in ("rect", "ellipse", "polygon"):
        if any(key in geometry for key in ("cx", "cy", "r")):
            raise GeometryError("此轮廓只保存 points，不能同时保存圆参数")
        raw = geometry.get("points")
        expected = (3 <= len(raw) <= 256) if isinstance(raw, list) and shape == "polygon" else isinstance(raw, list) and len(raw) == 4
        if not expected:
            raise GeometryError("多边形需要 3 至 256 点；矩形和椭圆需要四个外接框角点")
        points = []
        for point in raw:
            if not isinstance(point, (list, tuple)) or len(point) != 2:
                raise GeometryError("轮廓点必须是 [x, y]")
            x, y = map(_number, point)
            if not (0 <= x <= width and 0 <= y <= height):
                raise GeometryError("轮廓点必须位于全景图图像范围内")
            points.append([x, y])
        if shape in ("rect", "ellipse"):
            left, right = min(p[0] for p in points), max(p[0] for p in points)
            top, bottom = min(p[1] for p in points), max(p[1] for p in points)
            corners = [[left, top], [right, top], [right, bottom], [left, bottom]]
            if sorted(points) != sorted(corners):
                raise GeometryError("矩形和椭圆需要轴对齐外接框的四个角点")
            points = corners
            cx, cy = (left + right) / 2, (top + bottom) / 2
            area_px = (right - left) * (bottom - top) * (math.pi / 4 if shape == "ellipse" else 1)
        else:
            if not _simple(points):
                raise GeometryError("轮廓交叉或含重复边，请移动顶点后完成")
            cross = [a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1])]
            twice_signed_area = sum(cross)
            area_px = abs(twice_signed_area) / 2
            if area_px == 0:
                raise GeometryError("轮廓面积必须大于零")
            cx = sum((a[0] + b[0]) * term for a, b, term in zip(points, points[1:] + points[:1], cross)) / (3 * twice_signed_area)
            cy = sum((a[1] + b[1]) * term for a, b, term in zip(points, points[1:] + points[:1], cross)) / (3 * twice_signed_area)
        normalized = dict(shape=shape, points=points)
    else:
        raise GeometryError("不支持的轮廓类型")
    if not math.isfinite(area_px) or area_px <= 0:
        raise GeometryError("轮廓面积必须大于零")
    area_mm = area_px * (range_w / width) * (range_h / height)
    if not math.isfinite(area_mm) or area_mm <= 0:
        raise GeometryError("换算面积必须是有限正数")
    return dict(**normalized, gx=cx / width * range_w, gy=cy / height * range_h,
                x=cx / width * 100, y=cy / height * 100, area=area_px,
                area_px2=area_px, area_before=area_mm, area_unit="mm2",
                geometry_evidence="synthetic_ui_scenario", physical_effect_verified=False)


def target_area_before(target, panorama):
    """Read a new contour, legacy analytic circle, or an unchanged script value.

    Legacy gx/gy and a scripted area do not contain a radius. Such records keep
    their existing area_before verbatim; they are never silently migrated.
    """
    shape = target.get("shape")
    if not shape and all(key in target for key in ("cx", "cy", "r")):
        shape = "circle"
    if shape:
        keys = ("cx", "cy", "r") if shape == "circle" else ("points",)
        return annotation_fields(dict(shape=shape, **{key: target.get(key) for key in keys}), panorama)["area_before"]
    return target.get("area_before")
