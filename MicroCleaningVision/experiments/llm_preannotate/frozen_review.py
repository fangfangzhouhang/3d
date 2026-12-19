"""Read-only access to the 2026-12-16 local-dark-v1 baseline, independent of Store."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path, PureWindowsPath
import re

from PIL import Image


V1_COUNTS = (2, 2, 4, 4, 4, 4, 4, 4, 4, 4, 2, 3)
_SIZE = (640, 480)


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _safe(path):
    _require(not path.is_symlink() and not getattr(path, "is_junction", lambda: False)(),
             "数据入口不能是链接或联接")
    return path


def _sha(path):
    with _safe(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def snapshot(root: Path) -> dict[str, str]:
    """Hash the catalog, raw and history. Never suppress directory access failures."""
    root = _safe(Path(root))
    result = {"catalog.json": _sha(root / "catalog.json")}

    def visit(directory):
        for child in sorted(_safe(directory).iterdir()):
            if _safe(child).is_dir():
                visit(child)
            else:
                _require(child.is_file(), "库中含非常规文件")
                result[child.relative_to(root).as_posix()] = _sha(child)

    for name in ("raw", "history"):
        visit(root / name)
    return result


def _machine_record(directory, item):
    """Follow the committed lineage, never a later human draft or orphan folder."""
    version, digest = item["version_dir"], item["version_sha256"]
    rev = item["revision"]
    _require(type(rev) is int and rev > 0, "样本没有可追溯版本")
    while rev:
        _require(re.fullmatch(rf"{rev:06d}-[0-9a-f]{{32}}", version), "版本目录无效")
        folder = _safe(directory / version)
        data = _safe(folder / "review.json").read_bytes()
        _require(hashlib.sha256(data).hexdigest() == digest, "版本链校验失败")
        record = json.loads(data)
        _require(record["id"] == record["sha256"] == item["id"] and record["revision"] == rev,
                 "版本号或所属原图不一致")
        if rev == 1:
            _require(record["parent"] is None and record["parent_sha256"] is None,
                     "首版不得引用更早的版本")
            return folder, digest, record
        version, digest = record["parent"], record["parent_sha256"]
        rev -= 1


def _masks(folder, rec, expected):
    p = rec["provenance"]
    _require(rec["source"] == p["source"] == "model" and rec["action"] == "process"
             and rec["status"] == p["status"] == "draft" and rec["human_verified"] is False
             and rec["train_allowed"] is False and rec["test_ground_truth_allowed"] is False
             and p["image_sha256"] == rec["id"] and p["mode"] == "local"
             and p["heuristic_version"] == "local-dark-v1" and p["method"] == "本地暗区候选 + SAM 2"
             and p["sam_checkpoint"] == "sam2.1_hiera_tiny.pt" and p["box_only"] == 0,
             "首版来源或状态与交付记录不符")
    for name in ("instances.json", "label.png", "overlay.png"):
        _require(_sha(folder / name) == rec["artifacts"][name], "首版派生文件校验失败")
    descriptions = json.loads((folder / "instances.json").read_bytes())
    _require(len(descriptions) == rec["count"] == p["mask_count"] == len(rec["instances"]) == expected,
             "首版掩码数量与交付记录不符")
    masks = []
    for j, desc in enumerate(descriptions):
        label = rec["instances"][j]
        name = f"{j + 1:04d}.png"
        _require(desc["mask"] == "masks/" + name and not desc.get("box_only")
                 and desc["id"] == label["id"] == f"A{j + 1:02d}"
                 and desc["cls"] == label["cls"] == 1
                 and desc["origin"] == label["origin"] == "local_sam", "首版实例不匹配")
        mask = _safe(folder / "masks") / name
        _require(_sha(mask) == desc["mask_sha256"], "实例掩码哈希不匹配")
        with Image.open(mask) as im:
            _require(im.format == "PNG" and im.size == _SIZE and im.mode == "L" and im.n_frames == 1,
                     "掩码尺寸或格式错误")
            hist = im.histogram()
            _require(not any(hist[1:255]) and hist[255] == desc["area_px"] > 0, "掩码像素或面积错误")
            x0, y0, x1, y1 = im.getbbox()
            _require(desc["bbox"] == [x0, y0, x1 - 1, y1 - 1], "掩码边界不匹配")
        masks.append(mask)
    return masks


def load_baseline(root: Path) -> list[dict]:
    """Return the same 12 legacy resin originals and their first machine masks."""
    root = _safe(Path(root).absolute())
    raw, history = _safe(root / "raw"), _safe(root / "history")
    catalog = json.loads(_safe(root / "catalog.json").read_bytes())
    _require(catalog["schema"] == 1, "未知审核库版本")
    selected = sorted(((key, row) for key, row in catalog["images"].items()
                       if row["source"] == "legacy" and row["material"] == "resin"),
                      key=lambda pair: pair[1]["name"])[:len(V1_COUNTS)]
    _require(len({r["name"] for _, r in selected}) == len(V1_COUNTS), "首批原图缺失或重名")
    result = []
    for i, (key, row) in enumerate(selected):
        name = row["name"]
        _require(re.fullmatch("[0-9a-f]{64}", key) and key == row["id"] == row["sha256"]
                 and name == PureWindowsPath(name).name and ":" not in name
                 and Path(name).suffix.lower() == ".jpg", "原图身份或文件名无效")
        original = raw / (key + ".jpg")
        _require(_sha(original) == key, "原图哈希不符")
        with Image.open(original) as im:
            _require(im.format == "JPEG" and im.size == _SIZE == (row["width"], row["height"]),
                     "原图尺寸或格式不符")
            im.load()
        folder, digest, rec = _machine_record(_safe(history / key), row)
        result.append(dict(n=i + 1, name=name, original=original, id=key, revision=row["revision"],
                           v1_dir=folder, v1_masks=_masks(folder, rec, V1_COUNTS[i]), v1_sha=digest))
    return result
