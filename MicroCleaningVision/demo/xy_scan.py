"""Plan, capture and stitch an XY scan without owning hardware or UI state."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import struct
from time import monotonic
from typing import Callable
import zlib

import numpy as np


from demo import xy_scale as _xy_scale

FIELD_WIDTH_MM = 0.881
FIELD_HEIGHT_MM = 0.589
FRAME_WIDTH_PX = 3088
FRAME_HEIGHT_PX = 2064
PIXEL_PITCH_MM = 0.0002854
STEPS_PER_MM = _xy_scale.STEPS_PER_MM
STRIPE_HEIGHT = 128
PREVIEW_MAX_AXIS_PX = 3072


@dataclass(frozen=True)
class ScanTile:
    index: int
    row: int
    column: int
    x_steps: int
    y_steps: int
    x_mm: float
    y_mm: float
    left_px: int
    top_px: int


@dataclass(frozen=True)
class ScanPlan:
    width_mm: float
    height_mm: float
    overlap: float
    steps_per_mm: float
    field_width_mm: float
    field_height_mm: float
    frame_width_px: int
    frame_height_px: int
    pixel_pitch_mm: float
    stride_x_mm: float
    stride_y_mm: float
    column_offsets_px: tuple[int, ...]
    row_offsets_px: tuple[int, ...]
    tiles: tuple[ScanTile, ...]
    y_steps_per_mm: float | None = None
    y_pixel_pitch_mm: float | None = None

    @property
    def rows(self) -> int:
        return len(self.row_offsets_px)

    @property
    def columns(self) -> int:
        return len(self.column_offsets_px)

    @property
    def total(self) -> int:
        return len(self.tiles)

    @property
    def width_px(self) -> int:
        return self.column_offsets_px[-1] + self.frame_width_px

    @property
    def height_px(self) -> int:
        return self.row_offsets_px[-1] + self.frame_height_px


@dataclass(frozen=True)
class ScanResult:
    panorama_path: Path
    manifest_path: Path
    manifest: dict
    preview_path: Path


def _positive(value, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a finite positive number")
    return float(value)


def _axis_steps(range_mm: float, stride_mm: float, steps_per_mm: float) -> tuple[int, ...]:
    segments = math.floor(math.nextafter(range_mm / stride_mm, math.inf))
    last_allowed_pulse = math.floor(math.nextafter(range_mm * steps_per_mm, math.inf))
    if segments and stride_mm * steps_per_mm < 1.0:
        raise ValueError("Scan stride is smaller than one motion pulse at this overlap")
    offsets = tuple(
        min(round(index * stride_mm * steps_per_mm), last_allowed_pulse)
        for index in range(segments + 1)
    )
    if len(set(offsets)) != len(offsets):
        raise ValueError("Scan centers have duplicate pulse coordinates after quantization")
    return offsets


def plan_scan(
    width_mm: float,
    height_mm: float,
    *,
    overlap: float = 0.2,
    steps_per_mm: float | None = None,
    field_width_mm: float = FIELD_WIDTH_MM,
    field_height_mm: float = FIELD_HEIGHT_MM,
    frame_width_px: int = FRAME_WIDTH_PX,
    frame_height_px: int = FRAME_HEIGHT_PX,
    pixel_pitch_mm: float = PIXEL_PITCH_MM,
    y_steps_per_mm: float | None = None,
    y_pixel_pitch_mm: float | None = None,
) -> ScanPlan:
    """Place serpentine tile centers from the origin through the inclusive bounds."""
    width_mm = _positive(width_mm, "width_mm")
    height_mm = _positive(height_mm, "height_mm")
    if steps_per_mm is None:
        steps_per_mm = _xy_scale.xy_steps_per_mm()
    steps_per_mm = _positive(steps_per_mm, "steps_per_mm")
    field_width_mm = _positive(field_width_mm, "field_width_mm")
    field_height_mm = _positive(field_height_mm, "field_height_mm")
    pixel_pitch_mm = _positive(pixel_pitch_mm, "pixel_pitch_mm")
    if isinstance(overlap, bool) or not isinstance(overlap, (int, float)) or not 0 <= overlap < 1:
        raise ValueError("overlap must be in [0, 1)")
    if any(type(size) is not int or size <= 0 for size in (frame_width_px, frame_height_px)):
        raise ValueError("camera pixel dimensions must be positive integers")

    stride_x_mm = field_width_mm * (1 - overlap)
    stride_y_mm = field_height_mm * (1 - overlap)
    x_steps = _axis_steps(width_mm, stride_x_mm, steps_per_mm)
    y_scale = steps_per_mm if y_steps_per_mm is None else _positive(y_steps_per_mm, "y_steps_per_mm")
    y_pitch = pixel_pitch_mm if y_pixel_pitch_mm is None else _positive(y_pixel_pitch_mm, "y_pixel_pitch_mm")
    y_steps = _axis_steps(height_mm, stride_y_mm, y_scale)
    x_mm = tuple(steps / steps_per_mm for steps in x_steps)
    y_mm = tuple(steps / y_scale for steps in y_steps)
    # Each center is derived independently from its pulse coordinate, so
    # quantization cannot accumulate across rows or change when reversing.
    x_px = tuple(round(value / pixel_pitch_mm) for value in x_mm)
    y_px = tuple(round(value / y_pitch) for value in y_mm)
    if len(set(x_px)) != len(x_px) or len(set(y_px)) != len(y_px):
        raise ValueError("Scan centers have duplicate pixel locations after quantization")

    tiles = []
    for row, top in enumerate(y_px):
        columns = range(len(x_px) - 1, -1, -1) if row % 2 else range(len(x_px))
        for column in columns:
            tiles.append(ScanTile(len(tiles), row, column, x_steps[column], y_steps[row],
                                  x_mm[column], y_mm[row], x_px[column], top))
    return ScanPlan(width_mm, height_mm, overlap, steps_per_mm, field_width_mm, field_height_mm,
                    frame_width_px, frame_height_px, pixel_pitch_mm, stride_x_mm, stride_y_mm,
                    x_px, y_px, tuple(tiles), y_steps_per_mm, y_pixel_pitch_mm)


def parse_xy_travel_box_steps(raw) -> tuple[int, int, int, int] | None:
    """Validate optional [x_min, x_max, y_min, y_max] integer travel bounds in ledger steps."""
    if raw is None:
        return None
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        raise ValueError("scan.xy_travel_box_steps 必须为 4 个整数组成的 [x_min, x_max, y_min, y_max]")
    if any(type(value) is not int for value in raw):
        raise ValueError("scan.xy_travel_box_steps 的上下限必须全部为整数步数")
    x_min, x_max, y_min, y_max = raw
    if x_min > x_max or y_min > y_max:
        raise ValueError("scan.xy_travel_box_steps 最小值不得大于最大值")
    return (x_min, x_max, y_min, y_max)


def scan_footprint(
    plan: ScanPlan,
    *,
    x_direction: int = 1,
    y_direction: int = -1,
    origin_xy: tuple[int, int] | None = None,
) -> dict:
    """Summarize relative XY travel span (steps and mm) and optional ledger bounding box."""
    dx_offsets = [x_direction * tile.x_steps for tile in plan.tiles]
    dy_offsets = [y_direction * tile.y_steps for tile in plan.tiles]
    x_min_offset, x_max_offset = min(dx_offsets), max(dx_offsets)
    y_min_offset, y_max_offset = min(dy_offsets), max(dy_offsets)
    x_signed_steps = x_max_offset if x_direction >= 0 else x_min_offset
    y_signed_steps = y_max_offset if y_direction >= 0 else y_min_offset
    x_span_mm = round(abs(x_signed_steps) / plan.steps_per_mm, 2)
    y_span_mm = round(abs(y_signed_steps) / (plan.y_steps_per_mm or plan.steps_per_mm), 2)
    x_dir_label = "+X" if x_direction >= 0 else "−X"
    y_dir_label = "+Y" if y_direction >= 0 else "−Y"
    footprint = {
        "tile_count": plan.total,
        "steps_per_mm": _xy_scale.scale_number(plan.steps_per_mm),
        **({"y_steps_per_mm": plan.y_steps_per_mm} if plan.y_steps_per_mm else {}),
        "x_direction": x_direction,
        "y_direction": y_direction,
        "x_dir_label": x_dir_label,
        "y_dir_label": y_dir_label,
        "x_offset_steps": x_signed_steps,
        "y_offset_steps": y_signed_steps,
        "x_span_mm": x_span_mm,
        "y_span_mm": y_span_mm,
        "x_min_offset_steps": x_min_offset,
        "x_max_offset_steps": x_max_offset,
        "y_min_offset_steps": y_min_offset,
        "y_max_offset_steps": y_max_offset,
        "disclosure": (
            f"{_xy_scale._format_mm_label(plan.width_mm)}×{_xy_scale._format_mm_label(plan.height_mm)} mm："
            f"将从起点往 {x_dir_label} 约 {x_span_mm:.2f} mm（{x_signed_steps:+d} 步）、"
            f"{y_dir_label} 约 {y_span_mm:.2f} mm（{y_signed_steps:+d} 步）铺格，共 {plan.total} 格；"
            "请确认起点离行程边缘有足够余量"
        ),
    }
    if origin_xy is not None:
        ox, oy = origin_xy
        footprint["ledger_bounds_steps"] = {
            "x_min": ox + x_min_offset,
            "x_max": ox + x_max_offset,
            "y_min": oy + y_min_offset,
            "y_max": oy + y_max_offset,
        }
    return footprint


def find_out_of_range_tile(
    plan: ScanPlan,
    origin_xy: tuple[int, int],
    travel_box_steps: tuple[int, int, int, int],
    *,
    x_direction: int = 1,
    y_direction: int = -1,
) -> tuple[ScanTile, int, int] | None:
    """Return the first (tile, target_x, target_y) exceeding travel_box_steps, or None."""
    x_min, x_max, y_min, y_max = travel_box_steps
    ox, oy = origin_xy
    for tile in plan.tiles:
        target_x = ox + x_direction * tile.x_steps
        target_y = oy + y_direction * tile.y_steps
        if not (x_min <= target_x <= x_max and y_min <= target_y <= y_max):
            return (tile, target_x, target_y)
    return None


class MockScanCamera:
    """Crop a deterministic, lazily evaluated ground-truth image."""

    def __init__(self, plan: ScanPlan):
        self.plan = plan
        self.marker_radius = max(1, min(plan.frame_width_px, plan.frame_height_px, 336) // 42)
        half_width, half_height = plan.frame_width_px // 2, plan.frame_height_px // 2
        points = [(half_width, half_height),
                  (plan.width_px - half_width - 1, plan.height_px - half_height - 1)]
        seam_x = None
        seam_y = None
        if plan.columns > 1 and plan.column_offsets_px[1] < plan.frame_width_px:
            seam_x = (plan.column_offsets_px[1] + plan.frame_width_px) // 2
            points.append((seam_x, half_height))
        if plan.rows > 1 and plan.row_offsets_px[1] < plan.frame_height_px:
            seam_y = (plan.row_offsets_px[1] + plan.frame_height_px) // 2
            points.append((half_width, seam_y))
        if seam_x is not None and seam_y is not None:
            points.append((seam_x, seam_y))
        self.markers = tuple(dict.fromkeys(points))

    def capture(self, tile: ScanTile) -> np.ndarray:
        return self.ground_truth_region(tile.left_px, tile.top_px,
                                        self.plan.frame_width_px, self.plan.frame_height_px)

    def ground_truth_region(self, left: int, top: int, width: int, height: int) -> np.ndarray:
        """Render only the requested rectangle of the synthetic reference raster."""
        if min(left, top) < 0 or min(width, height) <= 0:
            raise ValueError("Invalid ground-truth crop")
        if left + width > self.plan.width_px or top + height > self.plan.height_px:
            raise ValueError("Ground-truth crop extends beyond the reference raster")
        xx = np.arange(left, left + width, dtype=np.int32)
        yy = np.arange(top, top + height, dtype=np.int32)
        horizontal = ((xx // 37) % 53).astype(np.uint8)
        vertical = ((yy // 31) % 49).astype(np.uint8)
        image = 24 + horizontal[None, :] + vertical[:, None]
        radius = self.marker_radius
        for x, y in self.markers:
            x0, x1 = max(left, x - radius), min(left + width, x + radius + 1)
            y0, y1 = max(top, y - radius), min(top + height, y + radius + 1)
            if x0 < x1 and y0 < y1:
                distances = (yy[y0 - top:y1 - top, None] - y) ** 2 + (xx[None, x0 - left:x1 - left] - x) ** 2
                image[y0 - top:y1 - top, x0 - left:x1 - left][distances <= radius ** 2] = 250
        return image


def _axis_weights(offsets: tuple[int, ...], size: int) -> tuple[np.ndarray, ...]:
    weights = []
    for index, offset in enumerate(offsets):
        weight = np.ones(size, dtype=np.float32)
        if index:
            overlap = max(0, size - (offset - offsets[index - 1]))
            weight[:overlap] *= np.arange(1, overlap + 1, dtype=np.float32) / (overlap + 1)
        if index + 1 < len(offsets):
            overlap = max(0, size - (offsets[index + 1] - offset))
            if overlap:
                weight[-overlap:] *= np.arange(overlap, 0, -1, dtype=np.float32) / (overlap + 1)
        weights.append(weight)
    return tuple(weights)


def _write_png_chunk(stream, kind: bytes, data: bytes) -> None:
    stream.write(struct.pack(">I", len(data)))
    stream.write(kind)
    stream.write(data)
    stream.write(struct.pack(">I", zlib.crc32(data, zlib.crc32(kind))))


def _write_png_header(stream, width: int, height: int) -> None:
    stream.write(b"\x89PNG\r\n\x1a\n")
    _write_png_chunk(stream, b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 4, 0, 0, 0))


def _preview_samples(size: int, longest_axis: int) -> np.ndarray:
    count = max(1, round(size * min(1, PREVIEW_MAX_AXIS_PX / longest_axis)))
    return ((2 * np.arange(count, dtype=np.int64) + 1) * size) // (2 * count)


def _write_panorama(plan: ScanPlan, sources: list[tuple[ScanTile, Path]], destination: Path,
                    preview_path: Path, *, canvas_size=None, render_tile=None) -> tuple[int, int, int]:
    """Blend and write master and preview by stripes, without decoding the master."""
    width, height = canvas_size or (plan.width_px, plan.height_px)
    weights_x = _axis_weights(plan.column_offsets_px, plan.frame_width_px)
    weights_y = _axis_weights(plan.row_offsets_px, plan.frame_height_px)
    longest_axis = max(width, height)
    preview_x = _preview_samples(width, longest_axis)
    preview_y = _preview_samples(height, longest_axis)
    preview_width, preview_height = len(preview_x), len(preview_y)
    preview_columns = 1 + 2 * preview_x
    uncovered = 0
    temporary = destination.with_suffix(".png.part")
    preview_temporary = preview_path.with_suffix(".png.part")
    try:
        with temporary.open("xb") as png, preview_temporary.open("xb") as preview:
            _write_png_header(png, width, height)
            _write_png_header(preview, preview_width, preview_height)
            compressor = zlib.compressobj(level=3)
            preview_compressor = zlib.compressobj(level=3)
            for top in range(0, height, STRIPE_HEIGHT):
                bottom = min(top + STRIPE_HEIGHT, height)
                shape = (bottom - top, width)
                total = np.zeros(shape, dtype=np.float32)
                weights = np.zeros(shape, dtype=np.float32)
                for tile, source in sources:
                    y0 = max(top, tile.top_px)
                    y1 = min(bottom, tile.top_px + plan.frame_height_px)
                    if y0 >= y1:
                        continue
                    source_rows = slice(y0 - tile.top_px, y1 - tile.top_px)
                    target_rows = slice(y0 - top, y1 - top)
                    target_columns = slice(tile.left_px, tile.left_px + plan.frame_width_px)
                    tile_weights = weights_y[tile.row][source_rows, None] * weights_x[tile.column][None, :]
                    with source.open("rb") as handle:
                        # This is a raw contiguous uint8 raster written by this
                        # scan, with dimensions validated before collection.
                        handle.seek(source_rows.start * plan.frame_width_px)
                        count = (y1 - y0) * plan.frame_width_px
                        raw = handle.read(count)
                    if len(raw) != count:
                        raise OSError(f"Incomplete saved scan tile {source.name}")
                    pixels = np.frombuffer(raw, dtype=np.uint8).reshape(y1 - y0, plan.frame_width_px)
                    if render_tile is not None:
                        pixels, tile_weights = render_tile(tile, source_rows, pixels)
                    total[target_rows, target_columns] += pixels * tile_weights
                    weights[target_rows, target_columns] += tile_weights
                valid = weights > 0
                uncovered += valid.size - int(np.count_nonzero(valid))
                np.divide(total, weights, out=total, where=valid)
                np.rint(total, out=total)
                # PNG color type 4 uses grayscale+alpha, with filter byte 0
                # for each row. An unsampled pixel is completely transparent.
                rows = np.empty((shape[0], 1 + shape[1] * 2), dtype=np.uint8)
                rows[:, 0] = 0
                rows[:, 1::2] = total
                rows[:, 2::2] = valid * 255
                data = compressor.compress(rows.tobytes())
                if data:
                    _write_png_chunk(png, b"IDAT", data)
                first, end = np.searchsorted(preview_y, (top, bottom))
                if first < end:
                    selected = preview_y[first:end, None] - top
                    thumbnail = np.empty((end - first, 1 + 2 * preview_width), dtype=np.uint8)
                    thumbnail[:, 0] = 0
                    thumbnail[:, 1::2] = rows[selected, preview_columns]
                    thumbnail[:, 2::2] = rows[selected, preview_columns + 1]
                    preview_data = preview_compressor.compress(thumbnail.tobytes())
                    if preview_data:
                        _write_png_chunk(preview, b"IDAT", preview_data)
            _write_png_chunk(png, b"IDAT", compressor.flush())
            _write_png_chunk(png, b"IEND", b"")
            _write_png_chunk(preview, b"IDAT", preview_compressor.flush())
            _write_png_chunk(preview, b"IEND", b"")
        temporary.replace(destination)
        preview_temporary.replace(preview_path)
    finally:
        temporary.unlink(missing_ok=True)
        preview_temporary.unlink(missing_ok=True)
    return uncovered, preview_width, preview_height


def execute_scan(
    plan: ScanPlan,
    folder: Path | str,
    *,
    move_to: Callable[[ScanTile], bool],
    capture: Callable[[ScanTile], np.ndarray | None],
    cancelled: Callable[[], bool] | None = None,
    on_progress: Callable[[dict], None] | None = None,
    autofocus: Callable[[ScanTile], None] | None = None,
    evidence: str = "mock_scan",
    physical_effect_verified: bool = False,
) -> ScanResult:
    """Acquire confirmed poses one by one, preserving observed data on STOP."""
    if evidence not in {"mock_scan", "real_scan"}:
        raise ValueError("Scan evidence must be mock_scan or real_scan")
    is_cancelled = cancelled or (lambda: False)
    destination = Path(folder)
    tiles_folder = destination / "tiles"
    panorama_path = destination / "panorama.png"
    preview_path = destination / "panorama_preview.png"
    manifest_path = destination / "scan_manifest.json"
    if any(path.exists() for path in (panorama_path, preview_path, manifest_path)):
        raise FileExistsError("The destination already has scan outputs")
    tiles_folder.mkdir(parents=True)
    started_at = datetime.now(timezone.utc).isoformat()
    started = monotonic()
    aborted = False
    stopped = False
    attempted = 0
    records = []
    sources = []

    for tile in plan.tiles:
        record = {**asdict(tile), "status": "missing"}
        stopped = stopped or is_cancelled()
        if stopped or aborted:
            record["reason"] = "stopped" if stopped else "not_attempted_after_motion_error"
        else:
            attempted += 1
            try:
                moved = move_to(tile)
            except Exception as error:
                # A transport exception can leave the instrument's position
                # unknown. Keep evidence already collected and issue no more moves.
                moved, aborted = False, True
                record.update(reason="motion_error", detail=str(error))
            stopped = stopped or is_cancelled()
            if stopped:
                record["reason"] = "stopped"
            elif not moved:
                record.setdefault("reason", "motion_failed")
            else:
                _capture_tile(tile, plan, capture, autofocus, is_cancelled, tiles_folder, record, sources)
                stopped = stopped or is_cancelled()
        records.append(record)
        if on_progress is not None:
            on_progress({"completed": len(records), "attempted": attempted,
                         "captured": len(sources), "missing": len(records) - len(sources),
                         "total": plan.total, "tile_index": tile.index, "status": record["status"],
                         "stopped": stopped, "aborted": aborted})

    uncovered, preview_width, preview_height = _write_panorama(plan, sources, panorama_path, preview_path)
    stopped = stopped or is_cancelled()
    pitch = plan.pixel_pitch_mm
    y_pitch = plan.y_pixel_pitch_mm or pitch
    manifest = {
        "schema": "mcv_xy_scan_v1",
        "evidence": evidence,
        "physical_effect_verified": physical_effect_verified is True and evidence == "real_scan" and bool(sources),
        "requested_range_mm": {"width": plan.width_mm, "height": plan.height_mm},
        "range_mm": {"width": plan.width_px * pitch, "height": plan.height_px * y_pitch},
        "canvas_origin_mm": {"x": -plan.frame_width_px * pitch / 2, "y": -plan.frame_height_px * y_pitch / 2},
        "coordinate_system": "全图坐标 mm · 原点 = 拼接影像左上角 · X 向右 / Y 向下",
        "width_px": plan.width_px,
        "height_px": plan.height_px,
        "panorama_file": panorama_path.name,
        "preview": {"file": preview_path.name, "width_px": preview_width, "height_px": preview_height,
                    "sampling": "nearest_pixel_center"},
        "grid": {"rows": plan.rows, "columns": plan.columns, "order": "serpentine",
                 "overlap": plan.overlap, "stride_mm": {"x": plan.stride_x_mm, "y": plan.stride_y_mm}},
        "calibration": {"field_width_mm": plan.field_width_mm, "field_height_mm": plan.field_height_mm,
                        "frame_width_px": plan.frame_width_px, "frame_height_px": plan.frame_height_px,
                        "pixel_pitch_mm": pitch, "steps_per_mm": plan.steps_per_mm,
                        **({"y_steps_per_mm": plan.y_steps_per_mm} if plan.y_steps_per_mm else {}),
                        **({"y_pixel_pitch_mm": plan.y_pixel_pitch_mm} if plan.y_pixel_pitch_mm else {})},
        "footprint": scan_footprint(plan),
        "frame_count": len(sources),
        "attempted_count": attempted,
        "missing_count": plan.total - len(sources),
        "uncovered_pixel_count": uncovered,
        "coverage_complete": uncovered == 0,
        "missing_pixel_representation": "transparent",
        "stopped": stopped,
        "aborted": aborted,
        "started_at": started_at,
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "duration_seconds": round(monotonic() - started, 3),
        "tiles": records,
    }
    temporary = manifest_path.with_suffix(".json.part")
    try:
        temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                             encoding="utf-8")
        temporary.replace(manifest_path)
    finally:
        temporary.unlink(missing_ok=True)
    return ScanResult(panorama_path, manifest_path, manifest, preview_path)


def _capture_tile(tile, plan, capture, autofocus, is_cancelled, tiles_folder, record, sources):
    if autofocus is not None:
        try:
            autofocus(tile)
        except Exception as error:
            record.update(reason="autofocus_failed", detail=str(error))
            return
    if is_cancelled():
        record["reason"] = "stopped"
        return
    try:
        image = capture(tile)
    except Exception as error:
        record.update(reason="capture_failed", detail=str(error))
        return
    if image is None:
        record["reason"] = "capture_failed"
        return
    if (not isinstance(image, np.ndarray) or image.dtype != np.uint8
            or image.shape != (plan.frame_height_px, plan.frame_width_px)):
        record["reason"] = "unexpected_frame_format"
        return
    filename = f"tile-{tile.index + 1:03d}.gray"
    source = tiles_folder / filename
    with source.open("xb") as handle:
        handle.write(image.tobytes(order="C"))
    record.update(status="captured", gray8_file=f"tiles/{filename}")
    sources.append((tile, source))
