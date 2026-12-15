"""Offline translation registration for mcv_xy_scan_v1. Never feeds stage positioning."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np

from demo.xy_scan import ScanPlan, _axis_weights, _write_panorama, plan_scan


@dataclass(frozen=True)
class AlignmentConfig:
    radius_px: int = 32
    min_score: float = .65
    min_margin: float = .08
    min_texture: float = 2.0
    max_cycle_error_px: float = 1.0
    max_correction_gray: float = 96.0

    def __post_init__(self):
        if type(self.radius_px) is not int or not 2 <= self.radius_px <= 256:
            raise ValueError("radius_px must be an integer in [2, 256]")
        for key, value in asdict(self).items():
            if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"invalid {key}")
        if self.min_score > 1 or self.min_margin > 1:
            raise ValueError("correlation thresholds must be at most one")


def _load(path: Path):
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 8_000_000:
        raise ValueError("expected a regular scan manifest up to 8 MB")
    raw = path.read_bytes()
    manifest = json.loads(raw)
    if not isinstance(manifest, dict) or manifest.get("schema") != "mcv_xy_scan_v1":
        raise ValueError("unsupported scan schema")
    extent, grid, cal = (manifest.get(key) for key in ("requested_range_mm", "grid", "calibration"))
    if not all(isinstance(obj, dict) for obj in (extent, grid, cal)):
        raise ValueError("expected geometry and calibration objects")
    calibration_keys = {"field_width_mm", "field_height_mm", "frame_width_px", "frame_height_px",
                        "pixel_pitch_mm", "steps_per_mm"}
    if (set(cal) - {"y_steps_per_mm", "y_pixel_pitch_mm"} != calibration_keys
            or any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0 for v in cal.values())
            or manifest.get("evidence") not in ("real_scan", "mock_scan")
            or any(type(manifest.get(key)) is not bool for key in ("stopped", "aborted"))
            or any(type(manifest.get(key)) is not int for key in
                   ("frame_count", "missing_count", "width_px", "height_px"))
            or any(type(grid.get(key)) is not int for key in ("rows", "columns"))
            or not isinstance(manifest["tiles"], list)):
        raise ValueError("incomplete or invalid scan metadata")
    # Bound the actual plan allocation, not only the supplied tile count.
    overlap = grid["overlap"]
    if type(overlap) not in (int, float) or not 0 <= overlap < 1:
        raise ValueError("invalid overlap")
    count = 1
    for axis in ("width", "height"):
        field = cal[f"field_{axis}_mm"]
        size = cal[f"frame_{axis}_px"]
        if type(size) is not int or not 1 <= size <= 8192 or not field > 0:
            raise ValueError("invalid frame or field size")
        count *= 1 + math.floor(math.nextafter(extent[axis] / (field * (1 - overlap)), math.inf))
    if not 0 < count <= 512 or count != len(manifest["tiles"]):
        raise ValueError("inconsistent or excessive scan size")
    plan = plan_scan(extent["width"], extent["height"], overlap=overlap, **cal)
    if (plan.frame_width_px * plan.frame_height_px > 16_000_000
            or max(plan.width_px, plan.height_px) > 65536
            or plan.width_px * plan.height_px > 1_000_000_000
            or (manifest["width_px"], manifest["height_px"]) != (plan.width_px, plan.height_px)
            or (grid["rows"], grid["columns"]) != (plan.rows, plan.columns)):
        raise ValueError("inconsistent or excessive raster geometry")
    sources = {}
    for tile, record in zip(plan.tiles, manifest["tiles"], strict=True):
        if any(type(record.get(key)) is not type(val) or record[key] != val
               for key, val in asdict(tile).items()):
            raise ValueError(f"tile {tile.index} disagrees with the pulse plan")
        if record["status"] == "missing":
            continue
        name = f"tiles/tile-{tile.index + 1:03d}.gray"
        source = path.parent / name
        if (record["status"] != "captured" or record["gray8_file"] != name
                or source.is_symlink() or source.parent.is_symlink() or not source.is_file()
                or source.resolve().parent.parent != path.parent.resolve()
                or source.stat().st_size != plan.frame_width_px * plan.frame_height_px):
            raise ValueError(f"invalid or incomplete tile {tile.index}")
        sources[tile.index] = source
    if len(sources) != manifest["frame_count"] or plan.total - len(sources) != manifest["missing_count"]:
        raise ValueError("inconsistent capture count")
    return plan, sources, manifest, sha256(raw).hexdigest()


def _frame(path, plan):
    return np.memmap(path, mode="r", dtype=np.uint8, shape=(plan.frame_height_px, plan.frame_width_px))


def _overlap(a, b, dx, dy):
    h, w = a.shape
    x, y = max(0, dx), max(0, dy)
    u, v = x - dx, y - dy
    width, height = max(0, w - abs(dx)), max(0, h - abs(dy))
    return a[y:y+height, x:x+width], b[v:v+height, u:u+width]


def _highpass(a):
    a = a.astype(np.float32)
    # Reject both single-pixel noise and slow illumination drift.
    return cv2.GaussianBlur(a, (3, 3), .65) - cv2.GaussianBlur(a, (0, 0), 3)


def _repeated_peak(frame):
    # A period longer than the search radius may alias into a single sharp
    # match. Check two full-length sensor strips for displaced self-matches.
    scores = []
    for img in (frame, frame.T):
        h, w = img.shape
        half = min(48, w // 4)
        band = _highpass(img[max(0, h//2-48):h//2+48])
        start = w//2 - half
        template = band[:, start:start + 2*half]
        if template.std() < 1:
            continue
        scores_1d = cv2.matchTemplate(band, template, cv2.TM_CCOEFF_NORMED)[0]
        scores_1d[start-3:start+4] = -1
        scores.append(float(scores_1d.max()))
    return max(scores, default=0.)


def _overlap_repeat(first, second, dx, dy):
    """Look for aliases in the actual seam, even when the sensor centre is unique."""
    best = 0.
    for pixels in _overlap(first, second, dx, dy):
        filtered = _highpass(pixels)
        for image in (filtered, filtered.T):
            # Sample across the entire seam, preserving each lag along the tested
            # axis. A quarter-width probe leaves room to test periods up to 3/4
            # of the overlap without a search-radius cutoff.
            band = image[::max(1, math.ceil(image.shape[0] / 128))]
            length = max(8, band.shape[1] // 4)
            if band.shape[1] < length + 4:
                continue
            for strip in (band, band[:, ::-1]):
                template = strip[:, :length]
                if template.std() < 1:
                    continue
                scores = cv2.matchTemplate(strip, template, cv2.TM_CCOEFF_NORMED)[0]
                best = max(best, float(scores[4:].max()))
    return best


def _local_support(first, second, dx, dy, config):
    x, y = _overlap(first, second, dx, dy)
    axis = int(x.shape[1] > x.shape[0])
    # A single global peak can hide a sheared or locally slipped strip.
    strips = [np.array_split(_highpass(image), 4, axis=axis) for image in (x, y)]
    scores = []
    for left, right in zip(*strips):
        if min(left.std(), right.std()) < config.min_texture:
            continue
        scores.append(float(cv2.matchTemplate(left, right, cv2.TM_CCOEFF_NORMED)[0, 0]))
    return scores


def _match(first, second, a, b, config):
    """Positive result means the second tile starts farther right/down than planned."""
    dx, dy = b.left_px - a.left_px, b.top_px - a.top_px
    x, y = _overlap(first, second, dx, dy)
    radius = min(config.radius_px, (min(x.shape) - 16) // 2)
    result = dict(a=a.index, b=b.index, nominal_px=[dx, dy], radius_px=max(0, radius),
                  score=None, margin=None, correction_px=None, accepted=False)
    if radius < 2:
        return dict(result, reason="insufficient_overlap")
    search = _highpass(x)
    template = _highpass(y)[radius:-radius, radius:-radius]
    if min(search.std(), template.std()) < config.min_texture:
        return dict(result, reason="low_texture")
    response = cv2.matchTemplate(search, template, cv2.TM_CCOEFF_NORMED)
    _, score, _, (px, py) = cv2.minMaxLoc(response)
    # Treat the immediate 3x3 peak as one candidate. A second similar peak
    # usually means that the overlap is periodic or constrains only one axis.
    response[max(0, py-1):py+2, max(0, px-1):px+2] = -1
    margin = score - float(response.max())
    correction = [px - radius, py - radius]
    result.update(score=score, margin=margin, correction_px=correction)
    if score < config.min_score:
        return dict(result, reason="low_correlation")
    if margin < config.min_margin:
        return dict(result, reason="ambiguous_peak")
    if max(map(abs, correction)) >= radius:
        return dict(result, reason="search_boundary")
    result["self_match"] = _repeated_peak(second)
    if result["self_match"] >= max(.9, score - config.min_margin):
        return dict(result, reason="periodic_texture")
    result["overlap_self_match"] = _overlap_repeat(first, second, dx + correction[0], dy + correction[1])
    if result["overlap_self_match"] >= max(config.min_score, score - config.min_margin):
        return dict(result, reason="periodic_overlap")
    local = _local_support(first, second, dx + correction[0], dy + correction[1], config)
    result["local_scores"] = local
    if len(local) < 2 or min(local) < max(config.min_score, .85 * score):
        return dict(result, reason="inconsistent_local_support")
    return dict(result, accepted=True, reason=None)


def _edges(plan, sources, config):
    grid = {(t.row, t.column): t for t in plan.tiles}
    for a in plan.tiles:
        for adjacent in ((a.row, a.column + 1), (a.row + 1, a.column)):
            b = grid.get(adjacent)
            if b is None:
                continue
            if a.index not in sources or b.index not in sources:
                yield dict(a=a.index, b=b.index, accepted=False, reason="missing_tile",
                           correction_px=None, score=None, margin=None)
                continue
            try:
                yield _match(_frame(sources[a.index], plan), _frame(sources[b.index], plan), a, b, config)
            except cv2.error:
                yield dict(a=a.index, b=b.index, accepted=False, reason="correlation_error",
                           correction_px=None, score=None, margin=None)


def _incidence(edges, n):
    # Remove variable 0 so the upper-left corner stays in its original reference.
    matrix = np.zeros((len(edges), n))
    for row, edge in enumerate(edges):
        matrix[row, edge["a"]], matrix[row, edge["b"]] = -1, 1
    return matrix[:, 1:]


def _solve(matrix, differences):
    result = np.linalg.lstsq(matrix, differences, rcond=None)[0]
    return np.vstack([np.zeros((1, result.shape[1])), result])


def _field(plan, sources):
    """Estimate a shared additive flat field relative to the sensor centre."""
    # Use the same pixels across tiles to suppress sample structure. Retain
    # constant scene brightness by subtracting the fitted intercept.
    x, y = [np.linspace(0, size - 1, min(80, size), dtype=int)
            for size in (plan.frame_width_px, plan.frame_height_px)]
    samples = np.stack([_frame(path, plan)[np.ix_(y, x)] for path in sources.values()])
    median = np.median(samples, axis=0).ravel()
    u, v = np.meshgrid(2*x/(plan.frame_width_px-1)-1, 2*y/(plan.frame_height_px-1)-1)
    basis = np.column_stack([f.ravel() for f in (np.ones_like(u), u, v, u*u, u*v, v*v)])
    keep = np.ones(len(median), dtype=bool)
    for _ in range(3):
        coeff = np.linalg.lstsq(basis[keep], median[keep], rcond=None)[0]
        errors = np.abs(median - basis @ coeff)
        keep = errors < max(3., 4 * np.median(errors))
    return coeff[1:].astype(np.float32)


def _shade(coeff, x, y):
    a, b, c, d, e = coeff
    return (a + c*x)*x + (b + e*y)*y + d*x*y


def _photometry(plan, sources, tiles, edges, matrix):
    coeff = _field(plan, sources)
    x = np.linspace(-1, 1, plan.frame_width_px, dtype=np.float32)[None, :]
    y = np.linspace(-1, 1, plan.frame_height_px, dtype=np.float32)[:, None]
    field = _shade(coeff, x, y)
    deltas, raw_errors, corrected_differences = [], [], []
    for edge in edges:
        a, b = tiles[edge["a"]], tiles[edge["b"]]
        args = b.left_px - a.left_px, b.top_px - a.top_px
        first, second = _overlap(_frame(sources[a.index], plan), _frame(sources[b.index], plan), *args)
        fa, fb = _overlap(field, field, *args)
        if not first.size:
            raise ValueError("lost_overlap")
        sample = np.s_[::math.ceil(first.shape[0]/128), ::math.ceil(first.shape[1]/128)]
        difference = (second[sample] - fb[sample]) - (first[sample] - fa[sample])
        deltas.append([np.median(difference)])
        raw_errors.append(np.mean(abs(second[sample].astype(float) - first[sample])))
        corrected_differences.append(difference)
    offsets = _solve(matrix, deltas).ravel()
    raw_mae = np.mean(raw_errors)
    corrected_mae = np.mean([np.mean(abs(d - bias)) for d, bias in
                             zip(corrected_differences, matrix @ offsets[1:])])
    # Preserve average exposure instead of transferring the noise or exposure
    # of the first frame to all the others. Edge differences are unchanged.
    offsets -= offsets.mean()
    # A real scene gradient can also look like illumination. Do not alter
    # luminance when the registered overlap provides no evidence of mismatch.
    apply = bool(raw_mae > 1 and corrected_mae < .98 * raw_mae)
    if not apply:
        coeff.fill(0)
        field.fill(0)
        offsets.fill(0)
    data = dict(applied=apply, overlap_mae_raw=float(raw_mae), overlap_mae_candidate=float(corrected_mae))
    return coeff, field, offsets, data


def _feather(plan, tiles, field, offsets):
    grid = {(t.row, t.column): t for t in tiles}

    def weights(tile, horizontal):
        row, col = tile.row, tile.column
        if horizontal:
            coords = [grid[row, j].left_px for j in range(max(0, col-1), min(plan.columns, col+2))]
            return _axis_weights(tuple(coords), plan.frame_width_px)[int(col > 0)]
        coords = [grid[i, col].top_px for i in range(max(0, row-1), min(plan.rows, row+2))]
        return _axis_weights(tuple(coords), plan.frame_height_px)[int(row > 0)]

    ramps = [(weights(tile, True), weights(tile, False)) for tile in tiles]

    def render(tile, rows, pixels):
        wx, wy = ramps[tile.index]
        corrected = pixels - field[rows] - np.float32(offsets[tile.index])
        return np.clip(corrected, 0, 255), wy[rows, None] * wx[None, :]

    return render


def _align(plan: ScanPlan, sources, edges, config, report):
    matrix = _incidence(edges, plan.total)
    shifts = np.array([e["correction_px"] for e in edges])
    corrections = _solve(matrix, shifts)
    residual = np.linalg.norm(matrix @ corrections[1:] - shifts, axis=1)
    report["max_cycle_residual_px"] = float(residual.max())
    if residual.max() > config.max_cycle_error_px:
        raise ValueError("inconsistent_edges")
    positions = np.array([(t.left_px, t.top_px) for t in plan.tiles]) + np.rint(corrections).astype(int)
    for edge in edges:
        delta = positions[edge["b"]] - positions[edge["a"]]
        axis = int(edge["nominal_px"][0] == 0)
        if delta[axis] <= 0:
            raise ValueError("reversed_axis")
    origin = positions.min(axis=0)
    positions -= origin
    tiles = [replace(t, left_px=int(x), top_px=int(y)) for t, (x, y) in zip(plan.tiles, positions)]
    size = positions.max(axis=0) + [plan.frame_width_px, plan.frame_height_px]
    if size.max() > 65536 or size.prod() > 1_000_000_000:
        raise ValueError("excessive_output_size")
    coeff, field, offsets, photometry = _photometry(plan, sources, tiles, edges, matrix)
    if max(abs(offsets.min() + field.min()), abs(offsets.max() + field.max())) > config.max_correction_gray:
        raise ValueError("excessive_brightness_correction")
    render = _feather(plan, tiles, field, offsets)
    report.update(photometry=photometry, origin_px=origin.tolist(),
                  field_coefficients=coeff.tolist(), tile_bias_gray=offsets.tolist())
    return tiles, size.tolist(), render


def rebuild(manifest_path: Path | str, output: Path | str, config=AlignmentConfig()) -> dict:
    """Publish an independent review raster and explicit quality status in a new directory."""
    output = Path(output)
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    plan, sources, manifest, digest = _load(Path(manifest_path))
    edges = list(_edges(plan, sources, config))
    passed = sum(e["accepted"] for e in edges)
    report = dict(schema="mcv_stitch_alignment_v1", source_manifest_sha256=digest,
                  source_evidence=manifest["evidence"], for_positioning=False,
                  config=asdict(config), edges=edges, accepted_edges=passed, total_edges=len(edges),
                  success_rate=passed / len(edges) if edges else None,
                  origin_px=[0, 0], fallback_reason=None)
    tiles, size, render = plan.tiles, [plan.width_px, plan.height_px], None
    # One weak link can displace an entire row. Keep a single coherent
    # coordinate system and reproduce the original blend on any failure.
    if manifest["stopped"] or manifest["aborted"] or len(sources) != plan.total:
        report["fallback_reason"] = "incomplete_scan"
    elif not edges:
        report["fallback_reason"] = "no_neighbours"
    elif passed != len(edges):
        report["fallback_reason"] = "rejected_edges"
    else:
        try:
            tiles, size, render = _align(plan, sources, edges, config, report)
        except (ValueError, np.linalg.LinAlgError) as exc:
            report["fallback_reason"] = str(exc)

    report.update(mode="aligned" if render else "step_fallback", size_px=size,
                  alignment_succeeded=render is not None,
                  tiles=[dict(index=t.index, left_px=t.left_px, top_px=t.top_px, captured=t.index in sources)
                         for t in tiles])
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        folder = Path(temp)
        uncovered, w, h = _write_panorama(plan, [(tiles[i], p) for i, p in sources.items()],
                                         folder / "review.png", folder / "preview.png",
                                         canvas_size=size, render_tile=render)
        report.update(uncovered_pixel_count=uncovered, preview_size_px=[w, h])
        (folder / "alignment.json").write_text(
            json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")
        folder.rename(output)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--radius-px", type=int, default=AlignmentConfig.radius_px)
    args = parser.parse_args()
    try:
        report = rebuild(args.manifest, args.output, AlignmentConfig(radius_px=args.radius_px))
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError, cv2.error) as exc:
        parser.exit(1, f"reconstruction failed: {exc}\n")
    print(json.dumps({name: report[name] for name in
                      ("mode", "fallback_reason", "accepted_edges", "total_edges", "success_rate",
                       "uncovered_pixel_count")}))
    return 0 if report["mode"] == "aligned" else 2


if __name__ == "__main__":
    raise SystemExit(main())
