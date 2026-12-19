"""Single-host file store for the review studio. No network, camera or SQLite writes."""

from __future__ import annotations

import base64
from contextlib import contextmanager
import hashlib
import io
import json
import os
from pathlib import Path
import re
import threading
from datetime import datetime, timezone
from tempfile import NamedTemporaryFile, TemporaryDirectory, gettempdir
from uuid import uuid4

import numpy as np
from PIL import Image, ImageDraw


class Conflict(ValueError):
    """Another reviewer or processing task has already saved a revision."""


_SCHEMA = 1
_ACTIONS = {"process": "draft", "draft": "draft", "approve": "verified", "reject": "rejected"}
# From exp/cured-uncured-framework@6772a3c configs/classes_v2.json, low to high.
_CLASSES = {
    2: ("substrate", (80, 210, 120)),
    1: ("uncured_target", (255, 90, 70)),
    0: ("cured_structure", (50, 180, 255)),
    255: ("ignore_uncertain", (150, 150, 150)),
}
_ROLES = {"pre_develop", "golden_clean", "post_spray", "recheck"}
_CATEGORIES = {"已固化的标准件": "cured_standard", "未固化": "uncured"}
_FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG"}
_MAX_BYTES = 64 * 1024 * 1024
_MAX_PIXELS = 25_000_000
_MAX_INPUT = 64 * 1024 * 1024
_IO_LOCK = threading.RLock()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _check(condition, message):
    if not condition:
        raise ValueError(message)


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _file_hash(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _encoded(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _read_json(path):
    _check(path.stat().st_size <= _MAX_INPUT, "JSON 文件过大")
    obj = json.loads(path.read_text(encoding="utf-8-sig"), parse_constant=_invalid_constant)
    _check(isinstance(obj, dict), "JSON 内容不是对象")
    return obj


def _invalid_constant(_):
    raise ValueError("JSON 存在无效数值")


def _atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, prefix=".writing-", delete=False) as tmp:
        scratch = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        except BaseException:
            tmp.close()
            scratch.unlink(missing_ok=True)
            raise
    try:
        scratch.replace(path)
    finally:
        scratch.unlink(missing_ok=True)


def _safe(path):
    # Refuse both symlinks and Windows directory junctions when scanning shares.
    _check(not path.is_symlink() and not getattr(path, "is_junction", lambda: False)(),
           "目录入口或文件不能是符号链接或联接")
    return path


def _read_photo(path):
    _safe(path)
    _check(path.is_file() and path.stat().st_size <= _MAX_BYTES, "原图文件无效或过大")
    raw = path.read_bytes()
    with Image.open(io.BytesIO(raw)) as im:
        _check(im.format == _FORMATS[path.suffix.lower()] and im.width * im.height <= _MAX_PIXELS
               and getattr(im, "n_frames", 1) == 1, "原图尺寸或格式无效")
        _check(im.getexif().get(274, 1) == 1, "原图有未归一化的旋转标记")
        im.load()
        return raw, im.width, im.height


def _source(path, source, material, group="", metadata=None):
    raw, width, height = _read_photo(path)
    digest = _hash(raw)
    entry = dict(id=digest, sha256=digest, name=path.name, width=width, height=height,
                 source=source, material=material, group=group, status="pending", revision=0,
                 count=0, seconds=0.0, review_seconds=0.0, human_verified=False, train_allowed=False,
                 test_ground_truth_allowed=False, imported_at=_now(), metadata=metadata or {})
    return entry, raw


def _signature(path):
    st = _safe(path).stat()
    return [st.st_size, st.st_mtime_ns]


_RECEIPT_SCHEMA = "mcv-workbench-receipt-v1"


def _selection(group, ticket, photos):
    """Bind the frozen send list to the actual published PNGs, independent of order."""
    if "workbench" not in group:
        return group
    request = group["workbench"]
    token = request.get("submission_id") if isinstance(request, dict) else None
    _check(isinstance(token, str) and re.fullmatch("[a-f0-9]{32}", token), "选片提交号无效")
    ticket.update(schema=_RECEIPT_SCHEMA, submission_id=token, group_id=group["group_id"])
    _check("category" in group, "选片提交缺少样本分类")
    selected = request.get("photos")
    _check(isinstance(selected, list) and selected and len(selected) == len(photos),
           "选片数量与实际照片不一致")
    by_name = {}
    for row in selected:
        _check(isinstance(row, dict) and isinstance(row.get("file"), str)
               and isinstance(row.get("sha256"), str) and re.fullmatch("[a-f0-9]{64}", row["sha256"]),
               "选片清单格式错误")
        by_name[row["file"]] = row["sha256"]
    _check(set(by_name) == {p.name for p in photos} and len(set(by_name.values())) == len(photos),
           "选片文件不一致或有重复照片")
    ticket.update(photos=[dict(file=k, sha256=by_name[k]) for k in sorted(by_name)], count=len(photos))
    # A short binding per catalog entry avoids storing the whole list once per photo.
    return dict(group, workbench=dict(submission_id=token, count=len(photos),
                                      selection_sha256=_hash(_encoded(ticket["photos"]))))


def _receipt_path(archive, ticket):
    return _safe(_safe(archive / "dataset_receipts") / (ticket["submission_id"] + ".json"))


def _write_receipt(archive, reply):
    path = _receipt_path(archive, reply)
    if path.exists():
        old = _read_json(path)
        if old == reply:
            return
        _check(old.get("schema") == _RECEIPT_SCHEMA and old.get("status") == "rejected"
               and old.get("group_id") == reply["group_id"]
               and old.get("submission_id") == reply["submission_id"], "提交号的回执已存在且内容不同")
    _atomic_write(path, _encoded(reply))


def _group_files(directory, ticket, *, allow_simulated=False):
    """Validate a complete, published capture group before staging any member."""
    _safe(directory)
    children = list(directory.iterdir())
    subdir = None
    if len(children) == 1 and children[0].name in _CATEGORIES.values():
        subdir = children[0].name
        children = list(_safe(children[0]).iterdir())
    _check(all(_safe(p).is_file() for p in children), "含异常子目录")
    manifests = [p for p in children if p.name == "group.json" or p.name.endswith("__group.json")]
    _check(len(manifests) == 1, "组登记缺失或重复")
    manifest = manifests[0]
    group = _read_json(manifest)
    _check(group.get("group_id") == directory.name, "组登记与目录编号不一致")
    photos = sorted(p for p in children if p.suffix.lower() == ".png")
    group = _selection(group, ticket, photos)
    _check(allow_simulated or not group.get("simulation_only"), "演练组禁止进入正式审核库")
    for field in ("design_id", "batch_id", "resin_batch"):
        _check(isinstance(group.get(field), str) and group[field].strip(), f"组登记缺少 {field}")
    _check(("category" not in group and subdir is None) or
           (subdir is not None and isinstance(group.get("category"), str)
            and _CATEGORIES.get(group["category"]) == subdir), "组分类与归档目录不一致")
    expected = {manifest, *photos, *(p.with_suffix(".json") for p in photos)}
    _check(photos and set(children) == expected, "缺照片、配套记录或含多余文件")
    material = {"uncured": "resin", "cured_standard": "standard"}.get(subdir, "unknown")
    files = []
    for path in photos:
        sidecar = _read_json(path.with_suffix(".json"))
        _check(allow_simulated or not (sidecar.get("simulation_only") or sidecar.get("original_source") == "mock"
                                       or sidecar.get("frame_kind") == "synthetic_preview"),
               "演练照片禁止进入正式审核库")
        _check(sidecar.get("file") == path.name and sidecar.get("source") == "camera" and
               re.search(r"(?:^|__)camera-[^/\\]+\.png$", path.name), "文件名不匹配或非相机来源")
        _check(isinstance(sidecar.get("role"), str) and sidecar["role"] in _ROLES,
               "照片角色无效")
        files.append((path, "inbox", material, directory.name, dict(group=group, sidecar=sidecar)))
    return files


def _point(pair, size):
    _check(isinstance(pair, list) and len(pair) == 2 and
           all(type(n) in (int, float) and 0 <= n < end for n, end in zip(pair, size)),
           "标注坐标越界或非法")
    return tuple(int(n) for n in pair)


def _raster(item, size):
    box, polygon, encoded = (item.get(k) for k in ("box", "polygon", "mask"))
    if box is not None:
        _check(isinstance(box, list) and len(box) == 4, "候选框格式错误")
        x1, y1 = _point(box[:2], size)
        x2, y2 = _point(box[2:], size)
        _check(x1 <= x2 and y1 <= y2, "候选框坐标顺序无效")
    _check(polygon is None or encoded is None, "同一实例不能同时提供掩码和多边形")
    if polygon is not None:
        _check(isinstance(polygon, list) and 3 <= len(polygon) <= 100000, "多边形点数量无效")
        pts = [_point(p, size) for p in polygon]
        twice_area = sum(x * v - u * y for (x, y), (u, v) in zip(pts, pts[1:] + pts[:1]))
        _check(twice_area != 0, "多边形退化")
        im = Image.new("L", size)
        ImageDraw.Draw(im).polygon(pts, fill=255)
        return im
    if encoded is None:
        _check(box is not None, "缺少实例掩码、多边形或候选框")
        return None
    _check(isinstance(encoded, str) and len(encoded) < _MAX_BYTES, "掩码编码无效")
    try:
        with Image.open(io.BytesIO(base64.b64decode(encoded, validate=True))) as im:
            _check(im.format == "PNG" and im.mode in ("L", "1") and im.size == size
                   and im.n_frames == 1, "掩码尺寸或 PNG 格式不符")
            data = np.asarray(im.convert("L"))
    except (ValueError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("掩码格式、尺寸或编码错误") from exc
    _check(np.all((data == 0) | (data == 255)) or np.all(data <= 1), "掩码必须为二值")
    return Image.fromarray((data != 0).astype(np.uint8) * 255)


def _compose(path, raw_path, row, instances, approve):
    """Keep independent instance masks intact; resolve priority in label.png only."""
    size = row["width"], row["height"]
    label = np.full(size[::-1], 255, dtype=np.uint8)
    covered = np.zeros(size[::-1], dtype=bool)
    seen = set()
    descriptions = []
    by_class = {cls: [] for cls in _CLASSES}
    (path / "masks").mkdir()
    for index, inst in enumerate(instances):
        _check(isinstance(inst, dict), "实例格式错误")
        key, cls = inst.get("id"), inst.get("cls")
        _check(isinstance(key, str) and 0 < len(key) <= 100 and key.strip() and key not in seen,
               "实例编号缺失或重复")
        _check(type(cls) is int and cls in _CLASSES, "实例类别无效")
        seen.add(key)
        origin = inst.get("origin", "unknown")
        _check(isinstance(origin, str) and len(origin) <= 100, "实例来源格式错误")
        record = dict(id=key, cls=cls, label=_CLASSES[cls][0], origin=origin,
                      name=inst.get("name", key), location_type=inst.get("location_type", "unknown"),
                      confidence=inst.get("confidence"), spray_priority=None)
        descriptions.append(record)
        mask = _raster(inst, size)
        if mask is None:
            _check(not approve, "框草稿必须补齐分割轮廓才能通过")
            record.update(bbox=inst["box"], box_only=True, mask=None)
            continue
        rect = mask.getbbox()
        _check(rect, "空掩码不能作为实例")
        x1, y1, x2, y2 = rect
        px = np.asarray(mask.crop(rect)) != 0
        area = int(px.sum())
        _check(not (approve and cls == 1 and area < 5), "不足 5 像素的疑似残胶须改为不可判")
        center_x = x1 + float(np.dot(px.sum(axis=0), np.arange(x2 - x1))) / area
        center_y = y1 + float(np.dot(px.sum(axis=1), np.arange(y2 - y1))) / area
        filename = f"masks/{index + 1:04d}.png"
        mask.save(path / filename)
        record.update(area_px=area, centroid_px=[center_x, center_y], bbox=[x1, y1, x2-1, y2-1],
                      mask=filename, mask_sha256=_file_hash(path / filename))
        by_class[cls].append((filename, rect))
    # Stream masks in order rather than keeping all of them in RAM.
    for cls, files in by_class.items():
        for name, (x1, y1, x2, y2) in files:
            with Image.open(path / name) as mask:
                selected = np.asarray(mask.crop((x1, y1, x2, y2))) != 0
            label[y1:y2, x1:x2][selected] = cls
            covered[y1:y2, x1:x2][selected] = True
    Image.fromarray(label).save(path / "label.png")
    (path / "instances.json").write_bytes(_encoded(descriptions))
    with Image.open(raw_path) as photo:
        overlay = photo.convert("RGB")
    for cls, (_, color) in _CLASSES.items():
        pixels = (label == cls) & covered
        if np.any(pixels):
            overlay.paste(color, (0, 0, *size), Image.fromarray(pixels.astype(np.uint8) * 105))
    draw = ImageDraw.Draw(overlay)
    for record in descriptions:
        if record.get("box_only"):
            draw.rectangle(record["bbox"], outline=(38, 132, 255), width=2)
    overlay.save(path / "overlay.png")
    return {name: _file_hash(path / name) for name in ("label.png", "instances.json", "overlay.png")}


def _summary(entry):
    row = {k: v for k, v in entry.items() if k not in ("metadata", "version_dir", "version_sha256")}
    if entry["source"] == "inbox":
        meta = entry["metadata"]
        group, sidecar = meta["group"], meta["sidecar"]
        # Only sender-provided labeling context, never the entire acquisition record.
        fields = {key: group[key][:128] for key in ("design_id", "part_id", "batch_id", "resin_batch")
                  if isinstance(group.get(key), str)}
        if isinstance(sidecar.get("captured_at"), str):
            fields["captured_at"] = sidecar["captured_at"][:48]
        light = sidecar.get("light_percent")
        if type(light) in (float, int) and 0 <= light <= 100:
            fields["light_percent"] = light
        notes = [value.strip()[:1000] for value in (group.get("notes"), sidecar.get("notes"))
                 if isinstance(value, str) and value.strip()]
        row["capture"] = dict(fields, role=sidecar["role"], notes=" · ".join(dict.fromkeys(notes)),
                              simulation_only=bool(group.get("simulation_only") or sidecar.get("simulation_only")))
    return row


def _stage(path, source, material, group, metadata, catalog, raw_root, selected_hash=None):
    """Return a descriptor and a new cache binding or a verified cache hit."""
    key = "/".join((source, material, group, path.name))
    sig = _signature(path)
    if metadata:
        sig.append(_hash(_encoded(metadata)))
    previous = catalog["cache"].get(key, {})
    known = catalog["images"].get(previous.get("id"))
    if known and previous["signature"] == sig:
        cached = raw_root / (known["id"] + Path(known["name"]).suffix.lower())
        if cached.is_file() and _signature(cached) == previous.get("stored"):
            return key, previous, known, True
    entry, raw = _source(path, source, material, group, metadata)
    _check(_signature(path) == sig[:2], "原图在读取期间变化，稍后刷新")
    digest = entry["id"]
    _check(selected_hash is None or selected_hash == digest, "原图与选片清单的哈希不匹配")
    old = catalog["images"].get(digest)
    if old:
        _check((old["material"], old["group"], old["source"]) == (material, group, source)
               and (not metadata or old["metadata"] == metadata),
               "相同原图已有不同来源、分组或元数据，需人工核对")
    entry = old or entry
    stored = _safe(raw_root / (digest + Path(entry["name"]).suffix.lower()))
    if not stored.exists():
        _atomic_write(stored, raw)
    _check(_file_hash(stored) == digest, "存档原图哈希不符，未覆盖")
    return key, dict(id=digest, signature=sig, stored=_signature(stored)), entry, bool(old)


class Store:
    """The local review server is the sole writer. Drive distributes read-only snapshots."""

    def __init__(self, root: Path, *, allow_simulated=False):
        self.root = _safe(Path(root))
        self._allow_simulated = allow_simulated
        self.raw = _safe(self.root / "raw")
        self.history = _safe(self.root / "history")
        self.catalog = _safe(self.root / "catalog.json")
        for directory in (self.root, self.raw, self.history):
            directory.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def _write_guard(self):
        # Serialize read-modify-publish across ports and processes on the one host.
        # Never rely on a cloud-synced lock. Other devices use the HTTP service.
        name = _hash(os.path.normcase(str(self.root.resolve())).encode())
        filename = Path(gettempdir()) / ("mcv-review-" + name + ".lock")
        with _IO_LOCK, _safe(filename).open("a+b") as fh:
            try:
                fh.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise Conflict("其他进程正在保存，请稍后刷新") from exc
            yield  # Closing the handle releases the OS lock, including on failure.

    def _read(self):
        if not self.catalog.exists():
            _check(not any(self.raw.iterdir()) and not any(self.history.iterdir()),
                   "数据仍在但索引缺失，请等待 Drive 恢复，禁止自动重建")
            return {"schema": _SCHEMA, "images": {}, "cache": {}}
        doc = _read_json(_safe(self.catalog))
        _check(doc.get("schema") == _SCHEMA and isinstance(doc.get("images"), dict)
               and isinstance(doc.get("cache"), dict), "审核索引损坏，禁止覆盖")
        for key, entry in doc["images"].items():
            _check(isinstance(entry, dict) and key == entry.get("id") == entry.get("sha256")
                   and re.fullmatch("[0-9a-f]{64}", key)
                   and type(entry.get("revision")) is int and entry["revision"] >= 0
                   and entry.get("train_allowed", False) is False
                   and entry.get("test_ground_truth_allowed", False) is False
                   and entry.get("human_verified", False) is (entry.get("status") == "verified")
                   and ((not entry["revision"] and entry["status"] == "pending")
                        or (entry["revision"] and _ACTIONS.get(entry.get("action")) == entry.get("status"))),
                   "索引身份、用途或审核标记异常，请恢复可信版本")
        return doc

    def _publish(self, catalog):
        data = _encoded(catalog)
        _check(len(data) <= _MAX_INPUT, "审核索引超出单库上限，请拆分数据集")
        _atomic_write(self.catalog, data)

    def _entry(self, key, doc=None):
        _check(isinstance(key, str) and re.fullmatch("[0-9a-f]{64}", key), "照片编号无效")
        entry = (self._read() if doc is None else doc)["images"].get(key)
        _check(entry and key == entry.get("id") == entry.get("sha256"), "未找到照片")
        return entry

    def image_path(self, id):
        entry = self._entry(id)
        ext = Path(entry["name"]).suffix.lower()
        _check(ext in _FORMATS, "原图格式错误")
        return _safe(_safe(self.raw) / (id + ext))

    def ingest(self, archive: Path, legacy: Path | None = None):
        """Never edits the inputs. Incomplete groups do not become visible in the catalog."""
        archive = _safe(Path(archive))
        stats = dict(added=0, skipped=0, errors=[])
        with self._write_guard():
            catalog = self._read()
            # Leave a valid empty index even if the very first import is interrupted.
            if not self.catalog.exists():
                self._publish(catalog)
            dirty = False
            replies = []
            owners = {}
            groups = {}
            for entry in catalog["images"].values():
                if entry["source"] == "inbox":
                    binding = entry["metadata"]["group"].get("workbench")
                    groups[entry["group"]] = binding
                    if binding:
                        owners[binding["submission_id"]] = entry["group"]

            def admit(files, ticket):
                nonlocal dirty
                changes = []
                seen = set()
                if files[0][1] == "inbox":
                    name, binding = files[0][3], files[0][4]["group"].get("workbench")
                    _check(name not in groups or groups[name] == binding, "组号已用于另一份选片，请核对原提交")
                if ticket:
                    token = ticket["submission_id"]
                    _check(token not in owners or owners[token] == name, "提交号已绑定其他组")
                    path = _receipt_path(archive, ticket)
                    if path.is_file():
                        old = _read_json(path)
                        _check(old.get("group_id") == name and old.get("submission_id") == token
                               and old.get("schema") == _RECEIPT_SCHEMA
                               and (old.get("status") == "rejected" or
                                    (old.get("status") == "received" and old.get("photos") == ticket["photos"]
                                     and old.get("count") == ticket["count"])), "已有回执与本次选片不匹配")
                    expected = {p["file"]: p["sha256"] for p in ticket["photos"]}
                for spec in files:
                    candidate = _stage(*spec, catalog, self.raw, expected[spec[0].name] if ticket else None)
                    key, cache, entry, skip = candidate
                    if ticket:
                        _check(expected[spec[0].name] == entry["id"] and entry["name"] == spec[0].name,
                               "原图与选片清单的哈希不匹配")
                    _check(entry["id"] not in seen, "组内重复照片")
                    seen.add(entry["id"])
                    changes.append(candidate)
                if ticket:
                    owners[token] = name
                    groups[name] = binding
                    replies.append(dict(ticket, status="received",
                                        received_at=max(change[2]["imported_at"] for change in changes)))
                for key, cache, entry, skip in changes:
                    dirty |= catalog["cache"].get(key) != cache
                    catalog["images"][entry["id"]] = entry
                    catalog["cache"][key] = cache
                    stats["skipped" if skip else "added"] += 1

            def scan(path, spec=None):
                ticket = {}
                try:
                    files = [spec] if spec else _group_files(path, ticket, allow_simulated=self._allow_simulated)
                    admit(files, ticket)
                except (OSError, ValueError, Image.DecompressionBombError) as exc:
                    reason = str(exc) if isinstance(exc, ValueError) else "无法读取或验证采集文件"
                    stats["errors"].append(dict(name=path.name, reason=reason))
                    if ticket and ticket["submission_id"] not in owners:
                        replies.append(dict(schema=_RECEIPT_SCHEMA, group_id=path.name,
                                            submission_id=ticket["submission_id"], status="rejected",
                                            reason=reason))

            if legacy is not None:
                for name, material in (("树脂", "resin"), ("塑料", "plastic")):
                    folder = _safe(_safe(Path(legacy)) / name)
                    if not folder.is_dir():
                        stats["errors"].append(dict(name=name, reason="历史目录不存在"))
                        continue
                    for path in sorted(folder.iterdir()):
                        if path.suffix.lower() in _FORMATS:
                            scan(path, (path, "legacy", material, "", None))
            if archive.is_dir():
                inbox = _safe(archive / "dataset_inbox")
                if inbox.is_dir():
                    for group in sorted(inbox.iterdir()):
                        if not group.name.startswith(".") and group.is_dir():
                            scan(group)
                for path in sorted(archive.glob("camera-*.png")):
                    # Flat files have no trustworthy part/group or material identity.
                    scan(path, (path, "touch", "unknown", "", None))
            else:
                stats["errors"].append(dict(name=archive.name, reason="归档目录不存在"))
            if dirty:
                self._publish(catalog)
            # The durable catalog is the commit point. A reply failure is repairable on the
            # next scan and must never roll back a human review or duplicate the images.
            if any(r["status"] == "received" for r in replies):
                persisted = self._read()["images"]
                for reply in replies:
                    for photo in reply.get("photos", []):
                        saved = persisted.get(photo["sha256"], {})
                        _check(saved.get("group") == reply["group_id"] and saved.get("name") == photo["file"]
                               and saved.get("source") == "inbox", "未能从已发布索引确认收件")
            for reply in replies:
                if reply["status"] == "rejected" and reply["submission_id"] in owners:
                    continue
                try:
                    _write_receipt(archive, reply)
                except (OSError, ValueError):
                    stats["errors"].append(dict(name=reply["group_id"], reason="回执写入失败，请核对共享目录后刷新"))
            stats["total"] = len(catalog["images"])
            return stats

    def items(self):
        return [_summary(e) for e in self._read()["images"].values()]

    def detail(self, id):
        entry = self._entry(id)
        result = dict(_summary(entry), instances=[], reviewer="", note="", provenance={})
        if entry["revision"]:
            version = entry["version_dir"]
            _check(re.fullmatch(r"\d+-[0-9a-f]{32}", version), "版本路径无效")
            folder = _safe(_safe(_safe(self.history) / id) / version)
            path = _safe(folder / "review.json")
            _check(_file_hash(path) == entry["version_sha256"], "审核记录完整性校验失败")
            record = _read_json(path)
            _check(record["id"] == id and record["revision"] == entry["revision"]
                   and record["status"] == entry["status"]
                   and record["action"] == entry["action"]
                   and record["human_verified"] is entry["human_verified"]
                   and not record["train_allowed"] and not record["test_ground_truth_allowed"]
                   and (not entry["human_verified"] or
                        (record["source"] == "human" and record["action"] == "approve"
                         and isinstance(record["reviewer"], str)
                         and (record["reviewer"].strip() or record.get("human_decision") is True))),
                   "审核索引与版本不一致")
            for k in ("instances", "reviewer", "note", "provenance"):
                result[k] = record[k]
        return result

    def audit(self, id):
        """Validate the current package on demand without changing its eligibility."""
        with _IO_LOCK:
            entry = self._entry(id)
            current = self.detail(id)
            _check(_file_hash(self.image_path(id)) == id, "原图哈希不符")
            result = dict(id=id, revision=entry["revision"], status=current["status"],
                          source=None, count=current["count"], human_verified=False,
                          train_allowed=False, test_ground_truth_allowed=False)
            if not entry["revision"]:
                return result
            folder = self.history / id / entry["version_dir"]
            record = _read_json(folder / "review.json")
            verified = record["status"] == "verified"
            _check(record["source"] in {"model", "human"}
                   and record["human_verified"] is verified and entry["human_verified"] is verified
                   and not record["train_allowed"] and not record["test_ground_truth_allowed"]
                   and not entry["train_allowed"] and not entry["test_ground_truth_allowed"],
                   "核验标志与用途不符")
            _check(not verified or (record["source"] == "human" and record["action"] == "approve"
                                    and (record["reviewer"].strip() or record.get("human_decision") is True)),
                   "缺少人工核验依据")
            for filename in ("label.png", "instances.json", "overlay.png"):
                _check(_file_hash(_safe(folder / filename)) == record["artifacts"][filename],
                       f"{filename} 校验失败")
            instances = json.loads((folder / "instances.json").read_text(encoding="utf-8"))
            _check(isinstance(instances, list) and
                   len(instances) == len(current["instances"]) == result["count"], "实例清单数量不符")
            for i, description in enumerate(instances):
                _check(description["id"] == current["instances"][i]["id"], "实例编号不符")
                if description.get("box_only"):
                    _check(not verified, "候选框不能作为已核验分割")
                    continue
                name = f"{i + 1:04d}.png"
                mask = _safe(_safe(folder / "masks") / name)
                _check(description["mask"] == f"masks/{name}" and
                       _file_hash(mask) == description["mask_sha256"], "实例掩码校验失败")
            result.update(source=record["source"], human_verified=verified)
            return result

    def save(self, id, revision: int, action: str, instances: list, reviewer: str = "",
             note: str = "", seconds: float = 0.0, provenance: dict | None = None,
             confirmed_empty: bool = False, confirmed_material: bool = False,
             confirm_substrate: bool = False, use_report: bool = False):
        with self._write_guard():
            catalog = self._read()
            entry = self._entry(id, catalog)
            _check(type(revision) is int, "版本号无效")
            if revision != entry["revision"]:
                raise Conflict("图片已由其他会话更新，请刷新后重试")
            _check(isinstance(action, str) and action in _ACTIONS, "未知审核动作")
            _check(type(seconds) in (int, float) and 0 <= seconds < 1e9, "耗时无效")
            _check(isinstance(reviewer, str) and len(reviewer) <= 100 and
                   isinstance(note, str) and len(note) <= 4096, "审核信息无效")
            _check(isinstance(instances, list) and len(instances) <= 512, "标注实例数量无效")
            _check(type(confirmed_material) is bool and type(confirmed_empty) is bool, "确认标记无效")
            _check(provenance is None or isinstance(provenance, dict), "来源格式错误")
            reviewer = reviewer.strip()
            if action == "process":
                _check(entry["status"] == "pending" or entry.get("action") == "process",
                       "机器不能覆盖人工版本")
            if action in ("process", "approve"):
                _check(entry["material"] != "plastic", "塑料样本已隔离")
            approve = action == "approve"
            if approve:
                _check(instances or confirmed_empty, "空图须单独确认")
                _check(confirmed_material or entry["material"] != "unknown", "请先确认未知材质")
            _check(type(confirm_substrate) is bool and type(use_report) is bool, "标注来源标记无效")
            _check(not confirm_substrate or approve, "只可在人工通过时确认基底")
            _check(not use_report or action != "process", "预览不能覆盖保存版本")
            empty_before_fill = not instances
            if confirm_substrate:
                from mask_edit import fill_substrate
                instances = fill_substrate(instances, (entry["width"], entry["height"]))
            previous = self.detail(id)
            if use_report:
                from mask_edit import candidate_from_report, review_predictions
                previous["provenance"] = review_predictions(candidate_from_report(self, id))["provenance"]
            photo = self.image_path(id)
            _check(_file_hash(photo) == id, "原图哈希变化，无法提交")
            version = f"{revision + 1:06d}-{uuid4().hex}"
            machine = action == "process"
            status = _ACTIONS[action]
            update = dict(revision=revision + 1, status=status, action=action, count=len(instances),
                          seconds=seconds if machine else entry["seconds"],
                          review_seconds=entry.get("review_seconds", 0) + (0 if machine else seconds),
                          human_verified=approve, confirmed_material=confirmed_material and approve,
                          train_allowed=False, test_ground_truth_allowed=False, updated_at=_now())
            record = dict(id=id, sha256=id, parent=entry.get("version_dir"),
                          parent_sha256=entry.get("version_sha256"), reviewer=reviewer,
                          note=note, instances=instances, source="model" if machine else "human",
                          human_decision=action in ("approve", "reject"),
                          provenance=provenance if machine and provenance is not None else previous["provenance"],
                          confirmed_empty=confirmed_empty and empty_before_fill and approve,
                          substrate_confirmed=confirm_substrate, **update)
            _check(len(_encoded(record)) <= _MAX_INPUT - 1024, "本次审核记录过大")
            directory = _safe(_safe(self.history) / id)
            directory.mkdir(exist_ok=True)
            with TemporaryDirectory(dir=directory, prefix=".preparing-") as work:
                stage = Path(work)
                record["artifacts"] = _compose(stage, photo, entry, instances, approve)
                encoded = _encoded(record)
                (stage / "review.json").write_bytes(encoded)
                stage.rename(directory / version)
            entry.update(update, version_dir=version, version_sha256=_hash(encoded))
            # The only commit point. Even after a crash, an orphan version is never active.
            self._publish(catalog)
            return self.detail(id)
