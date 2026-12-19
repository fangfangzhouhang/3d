"""Build immutable Ultralytics segmentation snapshots from fully reviewed images."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from uuid import uuid4

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance

try:
    from .store import _safe, _raster, Conflict
except ImportError:
    from store import _safe, _raster, Conflict


_NAMES = ["cured_structure", "uncured_target"]
_BURST_GAP = timedelta(seconds=60)


class _Skip(ValueError):
    """The annotation is valid for review but unsuitable for standard YOLO loss."""

    def __init__(self, reason, *, code="invalid", ids=()):
        super().__init__(reason)
        self.code = code
        self.ids = list(ids)


def _checked_bytes(path, checksum):
    data = _safe(path).read_bytes()
    if sha256(data).hexdigest() != checksum:
        raise ValueError("导出时文件校验失败，请先检查原图和审核版本")
    return data


def _time_of(name):
    hit = re.search(r"(?<!\d)(20\d{6})[_T-](\d{6})(?!\d)", name)
    if hit:
        try:
            return datetime.strptime("".join(hit.groups()), "%Y%m%d%H%M%S")
        except ValueError:
            pass
    return None


def _groups(rows):
    """Cluster neighbouring ungrouped captures before filtering by review status."""
    result, series = {}, defaultdict(list)
    for row in rows:
        key, source = row["id"], row["source"]
        if row.get("group"):
            result[key] = "capture/" + row["group"]
        elif (stamp := _time_of(row["name"])) is not None:
            series[source].append((stamp, key))
        else:
            # No trustworthy group on an old photo. Never split by random hash.
            result[key] = source + "/undated"
    for source, seq in series.items():
        previous = None
        for stamp, key in sorted(seq):
            if previous is None or stamp - previous > _BURST_GAP:
                group = source + "/" + stamp.isoformat()
            result[key] = group
            previous = stamp
    return result


def _rings(crop):
    """Directed pixel-edge loops; positive signed area denotes an exterior."""
    padded = np.pad(crop, 1)
    edges = {}
    for dx, dy, ox, oy in ((1, 0, 0, 0), (0, 1, 1, 0), (-1, 0, 1, 1), (0, -1, 0, 1)):
        neighbour = padded[1-dx:1-dx+crop.shape[0], 1+dy:1+dy+crop.shape[1]]
        boundary = crop & ~neighbour
        if len(edges) + np.count_nonzero(boundary) > 200_000:
            raise _Skip("边缘过于复杂，需人工简化")
        rows, cols = np.nonzero(boundary)
        for y, x in zip(rows.tolist(), cols.tolist()):
            a, b = x + ox, y + oy
            edges[((a, b), (a + dx, b + dy))] = (x, y)
    # Snapshot the keys once, so many tiny islands never cause quadratic scans.
    for first in list(edges):
        if first not in edges:
            continue
        current = first
        signed = 0
        path = []
        while True:
            vertex = edges.pop(current)
            if not path or path[-1] != vertex:
                path.append(vertex)
            (x, y), (u, v) = current
            signed += x * v - y * u
            dx, dy = u - x, v - y
            # At a diagonal contact take the left turn. Return by the other
            # directed edge, preserving 8-connected tips and one-pixel spurs.
            for step in ((dy, -dx), (dx, dy), (-dy, dx)):
                current = ((u, v), (u + step[0], v + step[1]))
                if current == first or current in edges:
                    break
            else:
                raise _Skip("无法闭合轮廓")
            if current == first:
                break
        yield signed, path


def _outline(mask):
    """Trace a single 8-connected instance without filling holes or inventing IDs."""
    mask = np.asarray(mask, dtype=bool)
    rows, cols = np.flatnonzero(mask.any(axis=1)), np.flatnonzero(mask.any(axis=0))
    if not rows.size:
        raise _Skip("目标被更高优先级类别完全遮挡")
    x0, y0 = int(cols[0]), int(rows[0])
    crop = mask[y0:rows[-1] + 1, x0:cols[-1] + 1]
    contours = _rings(crop)
    _, path = next(contours)
    holes = fragments = 0
    for area, _ in contours:
        if area < 0:
            holes += 1
        else:
            fragments += 1
    if holes and fragments:
        raise _Skip("同一实例有孔洞和分离碎片", code="both")
    if holes:
        raise _Skip("同一实例有孔洞", code="holes")
    if fragments:
        raise _Skip("同一实例有分离碎片", code="fragments")
    if path[-1] == path[0]:
        path.pop()
    # Repeated vertices are legitimate for a one-pixel spur. Reject only
    # contours with zero swept area or a mismatched raster reconstruction.
    if len(path) < 3:
        raise _Skip("轮廓过细，无法围成区域")
    # Drop only collinear steps. Do not approximate by a hull or bounding box.
    points = np.array(path, dtype=np.int32)
    step = points - np.roll(points, 1, axis=0)
    points = points[np.any(step != np.roll(step, -1, axis=0), axis=1)]
    x, y = points.astype(np.int64).T
    area2 = np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))
    if len(points) < 3 or area2 == 0:
        raise _Skip("多边形已退化")
    actual = Image.new("L", crop.shape[::-1])
    draw = ImageDraw.Draw(actual)
    draw.polygon(points.ravel().tolist(), fill=1)
    draw.line(np.vstack((points, points[0])).ravel().tolist(), fill=1, width=1)
    if not np.array_equal(np.asarray(actual), crop):
        raise _Skip("多边形回填与原掩码不一致")
    return points + (x0, y0)


def _inspect(entries, label, load_mask):
    issues, polygons, seen = [], [], {}
    for idx, item in enumerate(entries):
        key, cls = item["id"], item["cls"]
        if item.get("box_only") or (item.get("box") and not item.get("mask") and not item.get("polygon")):
            issues.append(dict(id=key, code="box", reason="仅有提示框，需补轮廓或删除"))
            continue
        if cls == 255:
            issues.append(dict(id=key, code="ignore", reason="有不可判区域，整图暂不导出"))
            continue
        if cls == 2:
            continue
        try:
            visible = load_mask(idx, item) & (label == cls)
            contour = _outline(visible)
        except _Skip as exc:
            issues.append(dict(id=key, code=exc.code, reason=str(exc)))
            continue
        # Ultralytics deduplicates segmentation rows by class and bounding box.
        signature = (cls, *contour.min(axis=0), *contour.max(axis=0))
        if signature in seen:
            for ident in (seen[signature], key):
                if not any(i["id"] == ident for i in issues):
                    issues.append(dict(id=ident, code="duplicate", reason="同类目标外接框重复"))
            continue
        seen[signature] = key
        polygons.append((cls, contour))
    return polygons, issues


def contour_issues(instances, size):
    """Check unsaved canvas geometry. Empty background is intentionally ignored."""
    if not isinstance(instances, list) or len(instances) > 512:
        raise ValueError("标注实例数量无效")
    size = tuple(size)
    if len(size) != 2 or any(type(v) is not int or v < 1 for v in size) or size[0] * size[1] > 25_000_000:
        raise ValueError("照片尺寸无效")
    label = np.full(size[::-1], 255, dtype=np.uint8)
    order = {2: 0, 1: 1, 0: 2, 255: 3}
    for item in instances:
        if (not isinstance(item, dict) or not isinstance(item.get("id"), str)
                or type(item.get("cls")) is not int or item["cls"] not in order):
            raise ValueError("实例编号或类别无效")
    for item in sorted(instances, key=lambda i: order[i["cls"]]):
        mask = _raster(item, size)
        if mask is not None:
            label[np.asarray(mask) != 0] = item["cls"]

    def load_mask(_, item):
        return np.asarray(_raster(item, size)) != 0

    return _inspect(instances, label, load_mask)[1]


def _sample(store, row):
    key = row["id"]
    if row["status"] != "verified" or not row["human_verified"] or row["action"] != "approve":
        raise _Skip("尚未人工通过")
    if row["material"] != "resin" and not (
        row["material"] == "unknown" and row.get("confirmed_material") is True
    ):
        raise _Skip("非树脂或材质未确认")
    proof = store.audit(key)
    if proof["revision"] != row["revision"] or not proof["human_verified"] or proof["source"] != "human":
        raise Conflict("审核版本发生变化，请重新导出")
    folder = _safe(_safe(_safe(store.history) / key) / row["version_dir"])
    record = json.loads(_checked_bytes(folder / "review.json", row["version_sha256"]))
    if row["material"] == "unknown" and record.get("confirmed_material") is not True:
        raise _Skip("非树脂或材质未确认")
    artifacts = record["artifacts"]
    packed = _checked_bytes(folder / "label.png", artifacts["label.png"])
    with Image.open(BytesIO(packed)) as im:
        if im.size != (row["width"], row["height"]) or im.mode != "L":
            raise ValueError("类别图尺寸或格式不匹配")
        label = np.asarray(im)
    if np.any((label > 2) & (label != 255)):
        raise ValueError("类别图编号不受支持")
    entries = json.loads(_checked_bytes(folder / "instances.json", artifacts["instances.json"]))

    def load_mask(idx, item):
        # Audit has already checked the recorded path against this mask name.
        data = _checked_bytes(_safe(folder / "masks") / f"{idx + 1:04d}.png", item["mask_sha256"])
        with Image.open(BytesIO(data)) as im:
            if im.size != label.shape[::-1] or im.mode != "L":
                raise ValueError("实例图尺寸或格式不匹配")
            return np.asarray(im) != 0

    polygons, issues = _inspect(entries, label, load_mask)
    ids = [issue["id"] for issue in issues]
    if np.any(label == 255):
        raise _Skip("仍有未覆盖或不可判区域", ids=ids)
    if issues:
        raise _Skip("、".join(dict.fromkeys(i["reason"] for i in issues)), ids=ids)
    return polygons


def _validation_groups(samples):
    groups = defaultdict(set)
    for sample in samples:
        groups[sample["group"]].update(cls for cls, _ in sample["polygons"])
    if len(groups) < 2:
        return set()
    # Aim for one fifth of groups. Keep positives in training, prefer representing
    # every class there, then prefer a validation split with actual positives.
    support = Counter(c for values in groups.values() for c in values)
    validation = set()
    positive_val = False
    for _ in range(max(1, round(len(groups) * .2))):
        def cost(name):
            labels = groups[name]
            missing = sum(support[c] == 1 for c in labels)
            return missing, int(not positive_val and not labels), sha256(name.encode()).digest()
        chosen = min(groups, key=cost)
        support.subtract(groups[chosen])
        if sum(support.values()) == 0:
            break
        positive_val |= bool(groups[chosen])
        validation.add(chosen)
        del groups[chosen]
    return validation


def _label_text(polygons, size, turns):
    lines = []
    for cls, points in polygons:
        width, height = size
        x, y = points.T
        for _ in range(turns):
            x, y = y, width - 1 - x
            width, height = height, width
        centres = np.column_stack((x, y))
        scale = np.array([width, height], dtype=np.float32)
        xy = ((centres + 0.5) / scale).ravel()
        values = [f"{v:.10f}" for v in xy]
        decoded = np.array(values, dtype=np.float32).reshape(-1, 2)
        if not np.array_equal((decoded * scale).astype(np.int32), centres):
            raise ValueError("坐标量化超出像素容差")
        lines.append(f"{cls} " + " ".join(values) + "\n")
    return "".join(lines)


def _variants(lighting, rotation):
    yield "", 1., 0
    if lighting:
        yield "_dim", .85, 0
        yield "_bright", 1.15, 0
    if rotation:
        for k in (1, 2, 3):
            yield f"_r{k * 90}", 1., k


def _save_sample(store, directory, sample, split, variants):
    row, polygons = sample["row"], sample["polygons"]
    raw = _checked_bytes(store.image_path(row["id"]), row["id"])
    with Image.open(BytesIO(raw)) as im:
        if im.size != (row["width"], row["height"]):
            raise ValueError("照片尺寸与标注不匹配")
        image = im.convert("RGB")
    transpose = (None, Image.Transpose.ROTATE_90, Image.Transpose.ROTATE_180, Image.Transpose.ROTATE_270)
    outputs = []
    for suffix, factor, turns in variants:
        transformed = image
        if turns:
            transformed = image.transpose(transpose[turns])
        elif factor != 1.:
            transformed = ImageEnhance.Brightness(image).enhance(factor)
        stem = row["id"] + suffix
        photo = directory / "images" / split / (stem + ".png")
        label = directory / "labels" / split / (stem + ".txt")
        with photo.open("xb") as stream:
            transformed.save(stream, "PNG")
        with label.open("x", encoding="ascii", newline="\n") as stream:
            stream.write(_label_text(polygons, image.size, turns))
        outputs.append(dict(image=photo.relative_to(directory).as_posix(),
                            label=label.relative_to(directory).as_posix(),
                            rotation_ccw=turns * 90, brightness=factor))
    return dict(id=row["id"], revision=row["revision"], review_sha256=row["version_sha256"],
                group=sample["group"], split=split, instances=len(polygons), files=outputs)


def _write_package(store, original, samples, report, options):
    exports = _safe(store.root / "exports")
    exports.mkdir(exist_ok=True)
    token = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:12]
    final = exports / ("yolo-seg-" + token)
    variants = list(_variants(**options))
    with TemporaryDirectory(prefix=".building-", dir=exports) as scratch:
        folder = Path(scratch)
        for kind in ("images", "labels"):
            for split in ("train", "val"):
                (folder / kind / split).mkdir(parents=True)
        sources = []
        for sample in samples:
            split = sample["split"]
            sources.append(_save_sample(store, folder, sample, split,
                                        variants if split == "train" else variants[:1]))
        manifest = dict(schema="mcv-yolo-seg-1", created_utc=datetime.now(timezone.utc).isoformat(),
                        options=options, counts={k: report[k] for k in ("eligible", "train", "val", "augmented")},
                        names=_NAMES, background=2, excluded=report["issues"], sources=sources,
                        grouping_gap_seconds=int(_BURST_GAP.total_seconds()))
        (folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                                               encoding="utf-8")
        # With no path override, Ultralytics resolves a supplied absolute YAML
        # location against its own folder, including after the package is moved.
        (folder / "data.yaml").write_text(
            "train: images/train\nval: images/val\nnames: " + json.dumps(_NAMES) + "\n",
            encoding="utf-8")
        with (folder / "SHA256SUMS.txt").open("x", encoding="utf-8", newline="\n") as stream:
            for path in sorted(folder.rglob("*")):
                if path.is_file() and path.name != "SHA256SUMS.txt":
                    stream.write(f"{sha256(path.read_bytes()).hexdigest()}  {path.relative_to(folder).as_posix()}\n")
        # Do not lock the review desk during encoding. Recheck all versions at
        # the publish point, under the same short single-writer lock as review.
        with store._write_guard():
            if store._read()["images"] != original:
                raise Conflict("审核库已变化，请重新导出")
            _safe(exports)
            _safe(final)
            if final.exists():
                raise FileExistsError("训练包已存在")
            folder.rename(final)
    return str((final / "data.yaml").resolve(strict=True))


def export_dataset(store, *, lighting=False, rotation=False, dry_run=False):
    """Preview or export the current verified snapshot. Never alter any review."""
    if any(type(v) is not bool for v in (lighting, rotation, dry_run)):
        raise ValueError("增强和预检选项必须为布尔值")
    for path in (store.root, *store.root.absolute().parents):
        _safe(path)
    rows = store._read()["images"]
    groups = _groups(rows.values())
    samples, issues = [], []
    for key, row in sorted(rows.items()):
        try:
            polygons = _sample(store, row)
        except _Skip as exc:
            issues.append(dict(id=key, reason=str(exc), ids=exc.ids))
        else:
            samples.append(dict(row=row, group=groups[key], polygons=polygons))
    validation = _validation_groups(samples)
    for sample in samples:
        sample["split"] = "val" if sample["group"] in validation else "train"
    val = sum(sample["split"] == "val" for sample in samples)
    train = len(samples) - val
    reason = ""
    if not samples:
        reason = "没有可导出的完整标注。请人工审核并确认未标区域。"
    elif not any(s["polygons"] for s in samples if s["split"] == "train"):
        reason = "训练集缺少已固化或未固化的目标轮廓。"
    elif not val:
        reason = "需要至少两组独立样本，连拍或同组照片不能分到两边。"
    report = dict(eligible=len(samples), train=train, val=val,
                  augmented=train * (2 * lighting + 3 * rotation),
                  skipped=dict(Counter(issue["reason"] for issue in issues)), issues=issues,
                  ready=not reason, reason=reason, path="")
    if not dry_run and report["ready"]:
        report["path"] = _write_package(store, rows, samples, report,
                                        dict(lighting=lighting, rotation=rotation))
    return report
