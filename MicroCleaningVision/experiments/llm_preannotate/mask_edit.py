"""Pixel edits and the read-only V2.1 snapshot. Nothing here publishes a review."""

from __future__ import annotations

import base64
from functools import lru_cache
from hashlib import sha256
import io
import json
from pathlib import Path
import re
from time import monotonic
from uuid import uuid4

import numpy as np
from PIL import Image, ImageChops, ImageDraw

from store import _check, _CLASSES, _MAX_INPUT, _MAX_PIXELS, _point, _raster, _safe


def _dimensions(size):
    _check(isinstance(size, (list, tuple)) and len(size) == 2
           and all(type(n) is int and n > 0 for n in size)
           and size[0] * size[1] <= _MAX_PIXELS, "原图尺寸无效")
    return tuple(size)


def _instance(item):
    _check(isinstance(item, dict) and isinstance(item.get("id"), str)
           and item["id"].strip() and len(item["id"]) <= 100
           and type(item.get("cls")) is int and item["cls"] in _CLASSES,
           "标注编号或类别无效")


def _bounds(mask):
    box = mask.getbbox()
    _check(box, "已擦除整个轮廓。如需移除，请直接删除该实例。")
    left, top, right, bottom = box
    return [left, top, right - 1, bottom - 1]


def _updated(instance, mask, origin):
    box = _bounds(mask)
    output = io.BytesIO()
    mask.save(output, format="PNG")
    # The original model score and geometry no longer describe the edited mask.
    result = {k: instance[k] for k in ("id", "cls", "name", "location_type") if k in instance}
    result.update(mask=base64.b64encode(output.getvalue()).decode("ascii"), box=box, origin=origin)
    return result


def _paths(strokes, size):
    _check(isinstance(strokes, list) and 1 <= len(strokes) <= 256, "每次需提交 1 至 256 笔")
    count = cost = 0
    for stroke in strokes:
        _check(isinstance(stroke, dict) and stroke.get("mode") in ("add", "erase"), "笔刷模式无效")
        radius = stroke.get("radius")
        _check(type(radius) is int and 1 <= radius <= 100, "笔刷半径需为 1 至 100 像素")
        points = stroke.get("points")
        _check(isinstance(points, list) and points, "笔迹缺少坐标")
        count += len(points)
        _check(count <= 16384, "笔迹过长，请分次提交")
        points = [_point(p, size) for p in points]
        # A handful of extremely long, thick segments can also exhaust the renderer.
        width = 2 * radius + 1
        cost += len(points) * width ** 2
        cost += width * sum(abs(x-u) + abs(y-v) for (x, y), (u, v) in zip(points, points[1:]))
        _check(cost <= 160_000_000, "单次笔迹范围太大，请分次提交")
        yield points, radius, 255 if stroke["mode"] == "add" else 0


def apply_strokes(instance, size, strokes):
    """Return a replacement, using native image coordinates and closed pixel bounds."""
    size = _dimensions(size)
    _instance(instance)
    paths = list(_paths(strokes, size))
    mask = _raster(instance, size)
    if mask is None:
        # A review box is a hint. Never use the rectangle as a segmentation.
        mask = Image.new("L", size)
    draw = ImageDraw.Draw(mask)
    for points, r, color in paths:
        if len(points) > 1:
            draw.line(points, fill=color, width=2*r+1)
        for x, y in points:
            draw.ellipse((x-r, y-r, x+r, y+r), fill=color)
    return _updated(instance, mask, "human_brush")


def _tidy_components(pixels, foreground):
    """Join horizontal runs. Keep the largest 8-connected foreground, or exterior 4-background."""
    height, width = pixels.shape
    # Index 0 represents the exterior. The budget caps highly fragmented input,
    # e.g. individual alternating pixels, before creating millions of Python objects.
    parents, areas, runs = [0], [0], []
    previous = []
    line = np.zeros(width + 2, dtype=bool)

    def root(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    def join(i, j):
        i, j = root(i), root(j)
        if i != j:
            if j == 0 or (i != 0 and areas[j] > areas[i]):
                i, j = j, i
            parents[j] = i
            areas[i] += areas[j]
            areas[j] = 0

    gap = int(foreground)
    for y, row in enumerate(pixels):
        if foreground:
            line[1:-1] = row
        else:
            np.logical_not(row, out=line[1:-1])
        edges = np.flatnonzero(line[1:] != line[:-1])
        _check(len(runs) + len(edges)//2 <= 200000, "轮廓过于零碎，请分区修订")
        edges = edges.tolist()
        current = []
        first = 0
        for left, right in zip(edges[::2], edges[1::2]):
            i = len(parents)
            parents.append(i)
            areas.append(right-left)
            runs.append((y, left, right))
            current.append((left, right, i))
            if not foreground and (not y or y == height-1 or not left or right == width):
                join(i, 0)
            while first < len(previous) and previous[first][1] + gap <= left:
                first += 1
            j = first
            while j < len(previous) and previous[j][0] < right + gap:
                join(i, previous[j][2])
                j += 1
        previous = current

    keep = max(range(1, len(areas)), key=areas.__getitem__) if foreground else 0
    changed = 0
    for i, (y, left, right) in enumerate(runs, 1):
        if root(i) != keep:
            pixels[y, left:right] = not foreground
            changed += right - left
    return changed


def tidy_mask(instance, size):
    """Preview only. The reviewer must assess both counts and the new contour."""
    size = _dimensions(size)
    _instance(instance)
    mask = _raster(instance, size)
    _check(mask is not None, "蓝框没有轮廓，请先补画或重新分割")
    rect = mask.getbbox()
    _check(rect, "空掩码没有可修订的主体")
    cropped = np.array(mask.crop(rect), dtype=bool)
    # Only a narrow ROI is needed. Scan along the longer axis.
    work = cropped.T if cropped.shape[0] > cropped.shape[1] else cropped
    removed = _tidy_components(work, True)
    filled = _tidy_components(work, False)
    mask.paste(Image.fromarray(cropped.astype(np.uint8) * 255), rect)
    return dict(instance=_updated(instance, mask, "human_tidy"), removed=removed, filled=filled)


def fill_substrate(instances, size):
    """Only for explicit human confirmation. Preserve 255 and all covered pixels."""
    size = _dimensions(size)
    _check(isinstance(instances, list) and len(instances) <= 512, "标注实例数量无效")
    remaining = Image.new("L", size, 255)
    seen = set()
    result = []
    existing = None
    for index, item in enumerate(instances):
        _instance(item)
        _check(item["id"] not in seen, "实例编号重复")
        seen.add(item["id"])
        mask = _raster(item, size)
        _check(mask is not None, "蓝框尚无轮廓，请先补画或删除不需要的提示框")
        _check(mask.getbbox(), "空掩码不能作为实例")
        remaining.paste(0, mask=mask)
        if item["cls"] == 2 and item.get("origin") == "human_substrate":
            existing = index
        result.append(dict(item))
    if remaining.getbbox():
        if existing is None:
            _check(len(result) < 512, "已达 512 个实例，无法添加基底")
            result.append(_updated(dict(id="B" + uuid4().hex, cls=2), remaining, "human_substrate"))
        else:
            old = result[existing]
            merged = ImageChops.lighter(_raster(old, size), remaining)
            result[existing] = _updated(old, merged, "human_substrate")
    return result


# A single, explicitly selected campaign. Never chase a "latest" directory or
# trust a filename, path or digest supplied by a browser or unpinned report.
_REPORT = "local-comparison-20261219-154532-141113"
_PIN = "41941fbbb2cae2daab7310d1efc9ae6e92144309176c1e97894e479c1212ea08"
_INVALID = "该图没有可用的 V2.1 已核对候选，请检查本机报告或 Drive 同步"


def _asset(root, name, digest):
    path = root
    for part in name.split("/"):
        _check(re.fullmatch(r"[a-zA-Z0-9_.-]+", part) and part not in (".", ".."), _INVALID)
        path = _safe(path / part)
    length = path.stat().st_size
    _check(path.is_file() and 0 < length <= _MAX_INPUT, _INVALID)
    with path.open("rb") as stream:
        data = stream.read(length+1)
    _check(len(data) == length and sha256(data).hexdigest() == digest, _INVALID)
    return data


def _index(store):
    root = _safe(_safe(_safe(Path(store.root)) / "reports") / _REPORT)
    lines = _asset(root, "SHA256SUMS.txt", _PIN).decode("utf-8").splitlines()
    files = {line[66:]: line[:64] for line in lines if line[64:66] == "  "}
    _check(len(files) == len(lines), _INVALID)
    report = json.loads(_asset(root, "results.json", files["results.json"]))
    _check(report["human_verified"] is False and report["training"] is False
           and report["external_vlm_used"] is False and report["gold_reference"] is None
           and report["source_unchanged"] is True and len(report["rows"]) == 12, _INVALID)
    index = {}
    for n, row in enumerate(report["rows"], 1):
        key = row["id"]
        folder = f"{n:02d}"
        _check(row["n"] == n and re.fullmatch(r"[a-f0-9]{64}", key) and key not in index
               and row["original"] == f"{folder}/original.jpg"
               and files[row["original"]] == key, _INVALID)
        index[key] = folder
    return root, files, index


def _candidate(store, key, snapshot):
    root, files, index = snapshot
    folder = index[key]
    entry = store._entry(key)
    _check(entry["material"] == "resin" and entry["source"] == "legacy", _INVALID)
    size = _dimensions((entry["width"], entry["height"]))
    raw = _safe(store.image_path(key))
    original = _asset(root, f"{folder}/original.jpg", key)
    _check(raw.stat().st_size == len(original) and raw.read_bytes() == original, _INVALID)
    with Image.open(io.BytesIO(original)) as photo:
        _check(photo.size == size and photo.format == "JPEG", _INVALID)
        photo.verify()

    def read(filename):
        relative = f"{folder}/v2.1/{filename}"
        return _asset(root, relative, files[relative])

    experiment = json.loads(read("experiment.json"))
    meta = experiment["provenance"]
    _check(experiment["source"] == "local_inference" and experiment["version"] == "v2.1"
           and meta["image_sha256"] == key and meta["mode"] == "v2.1" and meta["source"] == "model"
           and meta["status"] == experiment["status"] == "draft"
           and meta["human_verified"] is experiment["human_verified"] is False
           and experiment["train_allowed"] is experiment["test_ground_truth_allowed"] is False,
           _INVALID)
    records = json.loads(read("instances.json"))
    _check(isinstance(records, list) and 0 < len(records) <= 512, _INVALID)
    instances, seen = [], set()
    boxes = 0
    for i, item in enumerate(records, 1):
        _instance(item)
        box = item["bbox"]
        _check(item["cls"] == 1 and item["label"] == "uncured_target" and item["id"] not in seen
               and isinstance(box, list) and len(box) == 4
               and all(type(n) is int for n in box), _INVALID)
        seen.add(item["id"])
        obj = dict(id=item["id"], cls=1, box=box, origin=item["origin"])
        if item.get("box_only"):
            boxes += 1
            _check(item["origin"] == "v2.1_box" and item["mask"] is None, _INVALID)
            _raster(obj, size)  # also validates the hint's coordinates
        else:
            filename = f"masks/{i:04d}.png"
            _check(item["origin"] == "v2.1_sam" and item["mask"] == filename, _INVALID)
            data = read(filename)
            _check(sha256(data).hexdigest() == item["mask_sha256"], _INVALID)
            obj["mask"] = base64.b64encode(data).decode("ascii")
            mask = _raster(obj, size)
            _check(_bounds(mask) == box and mask.histogram()[255] == item["area_px"], _INVALID)
        instances.append(obj)
    _check(meta["box_only"] == boxes and meta["mask_count"] == len(records) - boxes, _INVALID)
    return dict(instances=instances, provenance=dict(meta, report=_REPORT, train_allowed=False))


_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, Image.DecompressionBombError)


def review_predictions(result):
    """In the desk only, abstain on weak automatic V2.1 predictions.

    The SAM score is a shape-quality signal, not a material probability.
    Proposal IDs survive de-duplication, unlike indices in the final mask list.
    """
    meta = result["provenance"]
    if meta.get("mode") != "v2.1":
        return result
    by_id = {f"A{i:02d}": p for i, p in enumerate(meta.get("proposals", []), 1)}
    output, held = [], []
    for inst in result["instances"]:
        proposal = by_id.get(inst["id"], {})
        score = proposal.get("sam_internal_score")
        if inst.get("mask") and not (type(score) in (float, int) and 0.60 <= score <= 1.0):
            held.append(inst["id"])
            # Only the original localization hint is retained, never its fill.
            box = proposal.get("box") or inst["box"]
            inst = dict(id=inst["id"], cls=inst["cls"], box=box, origin="uncertain_box")
        output.append(inst)
    counts = sum(bool(i.get("mask")) for i in output)
    warnings = [w for w in meta.get("warnings", []) if not w.startswith("其中 ")]
    if len(output) != counts:
        warnings.append(f"蓝框 {len(output)-counts} 处，仅提示位置。请补画、替换或删除。")
    return dict(instances=output, provenance=dict(meta, mask_count=counts, box_only=len(output)-counts,
                warnings=warnings, held_for_review=held, studio_min_sam_score=0.60))


def candidate_from_report(store, key):
    """Re-check every byte needed for loading a candidate, even on a cached UI hit."""
    try:
        _check(isinstance(key, str) and re.fullmatch("[a-f0-9]{64}", key), _INVALID)
        return _candidate(store, key, _index(store))
    except _ERRORS as exc:
        raise ValueError(_INVALID) from exc


@lru_cache(maxsize=2)
def _available(store, pin, interval):
    snapshot = _index(store)
    valid = set()
    for key in snapshot[2]:
        try:
            _candidate(store, key, snapshot)
        except _ERRORS:
            continue
        valid.add(key)
    return frozenset(valid)


def candidate_ids(store):
    """Short-lived button hints only. A changed file can never bypass the load check."""
    try:
        return set(_available(store, _PIN, int(monotonic() // 60)))
    except _ERRORS:
        return set()
