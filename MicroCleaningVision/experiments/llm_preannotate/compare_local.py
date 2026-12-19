"""Run a private local experiment without starting the studio or writing its review store."""
from __future__ import annotations

import argparse
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import shutil
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from frozen_review import load_baseline, snapshot
from pipeline import Pipeline, SHA
from regional import _components
from store import _compose


def write_new(path, value):
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, ensure_ascii=False, allow_nan=False, default=str)


def digest(path):
    with path.open("rb") as stream:
        return sha256(stream.read()).hexdigest()


def draw_candidates(photo, masks, boxes, output):
    """Common rendering for all versions, including the unchanged historical masks."""
    frame = photo.convert("RGB")
    data = np.zeros((frame.height, frame.width), dtype=bool)
    largest = 0
    with_masks = 0
    for path in masks:
        with Image.open(path) as single:
            on = np.asarray(single) != 0
        largest = max(largest, int(on.sum()))
        with_masks += 1
        data |= on
    fill = Image.fromarray(data.astype(np.uint8)*255)
    edge = np.asarray(fill.filter(ImageFilter.MaxFilter(3))) != np.asarray(fill.filter(ImageFilter.MinFilter(3)))
    frame.paste((255, 92, 28), (0, 0, *frame.size), Image.fromarray(data.astype(np.uint8)*90))
    frame.paste((234, 58, 5), (0, 0, *frame.size), Image.fromarray(edge.astype(np.uint8)*211))
    draw = ImageDraw.Draw(frame)
    for box in boxes:
        draw.rectangle(box, outline=(18, 95, 210), width=2)
    frame.save(output)
    # 8-connected components are independent from instance IDs, which can contain fragments.
    components = sorted((len(xs) for xs, ys in _components(data, minimum=1)), reverse=True)
    return dict(count=with_masks, area=int(data.sum()), largest=largest, boxes=len(boxes),
                largest_connected=components[0] if components else 0,
                components_1000px=sum(c >= 1000 for c in components))


def compare_one(app, base, record):
    n = record["n"]
    folder = base / f"{n:02}"
    folder.mkdir()
    photo = folder / "original.jpg"
    shutil.copyfile(record["original"], photo)
    if digest(photo) != record["id"]:
        raise ValueError("复制原图不一致")
    with Image.open(photo) as opened:
        image = opened.convert("RGB")
    info = dict(n=n, name=record["name"], id=record["id"], original=photo.relative_to(base).as_posix(),
                v1_sha=record["v1_sha"], previous_revision=record["revision"], versions={})
    for version, mode in (("v1", None), ("v1.1", "local"), ("v2", "v2"), ("v2.1", "v2.1")):
        target = folder / version
        target.mkdir()
        boxes = []
        if mode is None:
            src = record["v1_dir"]
            meta = json.loads((src/"review.json").read_bytes())["provenance"]
            if meta["sam_checkpoint_sha256"] != SHA:
                raise ValueError("首版权重与本地 SAM 不符")
            shutil.copytree(src/"masks", target/"masks")
            for name in ("instances.json", "label.png", "overlay.png"):
                shutil.copyfile(src/name, target/name)
            masks = [target/"masks"/p.name for p in record["v1_masks"]]
        else:
            result = app.process(photo, mode)
            meta = result["provenance"]
            if meta.get("sam_checkpoint_sha256") != SHA or meta.get("mode") != mode:
                raise RuntimeError("未使用指定本地 SAM 推理，停止交付")
            _compose(target, photo, dict(width=image.width, height=image.height),
                     result["instances"], approve=False)
            masks = sorted((target/"masks").glob("*.png"))
            boxes = [v["box"] for v in result["instances"] if not v.get("mask")]
            if len(masks) != meta.get("mask_count") or len(boxes) != meta.get("box_only"):
                raise ValueError("实例落盘与推理统计不符")
        overlay = target / "comparison.png"
        stats = draw_candidates(image, masks, boxes, overlay)
        stats["overlay"] = overlay.relative_to(base).as_posix()
        stats["proposals"] = len(meta["proposals"])
        stats["regions"] = sum(p.get("kind") == "region" for p in meta["proposals"])
        stats["duplicates"] = len(meta.get("duplicates", []))
        stats["seconds"] = meta["seconds"]
        info["versions"][version] = stats
        write_new(target/"experiment.json", dict(status="draft", human_verified=False, train_allowed=False,
                  test_ground_truth_allowed=False, source="frozen_machine" if mode is None else "local_inference",
                  version=version, gold_reference=None, stats=stats, provenance=meta))
    print(n, {v:(s["count"],s["boxes"],s["area"],s["largest_connected"]) for v,s in info["versions"].items()}, flush=True)
    return info


def run(db):
    db = Path(db).resolve(strict=True)
    before = snapshot(db)
    records = load_baseline(db)
    reports = db / "reports"
    if reports.is_symlink() or reports.is_junction() or reports.resolve() != reports:
        raise ValueError("禁止通过链接写实验报告")
    base = reports / datetime.now().strftime("local-comparison-%Y%m%d-%H%M%S-%f")
    base.mkdir(parents=True, exist_ok=False)
    print("REPORT", base, flush=True)
    write_new(base/"source-before.json", before)
    here = Path(__file__).resolve().parent
    write_new(base/"code.json", {k: sha256((here/k).read_text(encoding="utf-8").encode()).hexdigest()
          for k in ("pipeline.py","regional.py","frozen_review.py","compare_local.py","store.py")})
    start = time.perf_counter()
    app = Pipeline(base/"unused")
    try:
        rows = [compare_one(app, base, record) for record in records]
    finally:
        after = snapshot(db)
        write_new(base/"source-after.json", after)
        if before != after:
            raise RuntimeError("原库有变动，请先核对其他审核写入。本次不标为完成。")
    write_new(base/"results.json", dict(rows=rows, elapsed_seconds=round(time.perf_counter()-start,3),
              source_files=len(before), source_unchanged=True, accuracy="NOT_EVALUATED",
              human_verified=False, external_vlm_used=False, gold_reference=None, training=False))
    print("UNCHANGED",len(before),flush=True)
    return base


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="只读原库，写入单独的本地实验报告。")
    parser.add_argument("--root", type=Path, default=Path(r"D:\Google drive\大创数据库\cured_uncured_v1"))
    args = parser.parse_args()
    result = run(args.root)
    from render_comparison import render
    render(result)
