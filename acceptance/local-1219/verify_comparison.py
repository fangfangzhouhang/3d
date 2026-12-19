"""Read-only independent audit of the 12-slide comparison. Stdlib, Pillow and NumPy only."""
import argparse
import base64
import csv
from hashlib import sha256
import json
from pathlib import Path
import re

import numpy as np
from PIL import Image

VERSIONS = ("v1", "v1.1", "v2", "v2.1")
V1_COUNTS = (2, 2, 4, 4, 4, 4, 4, 4, 4, 4, 2, 3)
MEASURES = ("proposals", "count", "boxes", "area", "largest", "largest_connected", "components_1000px")
SIZE = (640, 480)


def ensure(ok, what):
    if not ok:
        raise ValueError(what)


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def connected(mask):
    # Independent flood fill across 8 neighbours, including singletons and fully touching borders.
    todo = set(np.flatnonzero(np.pad(mask, 1)).tolist())
    stride = mask.shape[1] + 2
    steps = (1, -1, stride, -stride, stride+1, stride-1, 1-stride, -1-stride)
    sizes = []
    while todo:
        stack = [todo.pop()]
        n = 0
        while stack:
            node = stack.pop()
            n += 1
            for offset in steps:
                other = node + offset
                if other in todo:
                    stack.append(other)
                    todo.remove(other)
        sizes.append(n)
    return max(sizes, default=0), sum(n >= 1000 for n in sizes)


def png(path, mode="L"):
    with Image.open(path) as i:
        ensure(i.format == "PNG" and i.mode == mode and i.size == SIZE, "wrong image encoding")
        return np.array(i)


def check_display(rgb, union, boxes, comparison):
    # Independent NumPy reconstruction of every displayed pixel, not just metadata.
    pad = np.pad(union, 1, mode="edge")
    shifts = [pad[y:y+480, x:x+640] for y in range(3) for x in range(3)]
    borders = np.logical_xor(np.logical_or.reduce(shifts), np.logical_and.reduce(shifts))
    expected = rgb.astype(np.int32)
    for pixels, color, alpha in ((union, (255, 92, 28), 90), (borders, (234, 58, 5), 211)):
        expected[pixels] = (expected[pixels] * (255-alpha) + np.array(color)*alpha + 127)//255
    for x0, y0, x1, y1 in boxes:
        block = expected[y0:y1+1, x0:x1+1]
        for side in (block[:2], block[-2:], block[:, :2], block[:, -2:]):
            side[:] = (18, 95, 210)
    ensure(np.array_equal(expected, png(comparison, "RGB")), "comparison image inconsistent with raw/masks")


def check_input(database, slide, n, item, source):
    key = slide["id"]
    ensure(item["id"] == item["sha256"] == key == digest(source) and item["name"] == slide["name"],
           "wrong photo identity")
    ensure(digest(database/"raw"/(key+".jpg")) == key, "original not identical")
    ensure(item["revision"] == slide["previous_revision"], "current review changed")
    first = database/"history"/key
    directory, checksum = item["version_dir"], item["version_sha256"]
    for rev in range(item["revision"], 0, -1):
        ensure(re.fullmatch(f"{rev:06}-[0-9a-f]{{32}}", directory), "invalid revision name")
        entry = first / directory
        ensure(digest(entry/"review.json") == checksum, "broken revision chain")
        review = read(entry/"review.json")
        ensure(review["revision"] == rev and review["id"] == key, "wrong record")
        directory, checksum = review["parent"], review["parent_sha256"]
    ensure(directory is checksum is None and digest(entry/"review.json") == slide["v1_sha"], "wrong V1")
    ensure(review["source"] == "model" and review["action"] == "process" and
           review["count"] == V1_COUNTS[n-1], "not the frozen machine baseline")
    return entry


def embedded(src, file):
    prefix, content = src.split(",", 1)
    mime = "jpeg" if file.suffix == ".jpg" else "png"
    ensure(prefix == "data:image/" + mime + ";base64", "wrong embedded mime")
    ensure(base64.b64decode(content, validate=True) == file.read_bytes(), "embedded image not identical")


def check_version(item, folder, key, v, source, rgb, expected, display):
    report = read(folder/"experiment.json")
    ensure(report["version"] == v and report["status"] == "draft" and report["human_verified"] is False
           and report["train_allowed"] is False and report["test_ground_truth_allowed"] is False
           and report["gold_reference"] is None, "unverified status not preserved")
    meta = report["provenance"]
    ensure(meta["image_sha256"] == key and meta["mode"] == ("local" if v.startswith("v1") else v)
           and meta["source"] == "model" and meta["human_verified"] is False and
           meta["heuristic_version"] == ("local-dark-" if v.startswith("v1") else "local-regions-")+v,
           "image/method provenance mismatch")
    if v == "v1":
        for filename in ("label.png", "instances.json", "overlay.png"):
            ensure(digest(source/filename) == digest(folder/filename), "V1 package changed")
    data = read(folder/"instances.json")
    ensure(len(set(i["id"] for i in data)) == len(data), "duplicate instance IDs")
    union = np.zeros((480, 640), dtype=bool)
    areas, boxes, files = [], [], set()
    for inst in data:
        ensure(inst["cls"] == 1, "wrong candidate class")
        x0, y0, x1, y1 = inst["bbox"]
        ensure(0 <= x0 <= x1 < 640 and 0 <= y0 <= y1 < 480, "invalid coordinates")
        if inst.get("box_only"):
            ensure(inst["mask"] is None and "area_px" not in inst, "box counted as mask")
            boxes.append(inst["bbox"])
            continue
        filename = inst["mask"]
        ensure(re.fullmatch(r"masks/[0-9]{4}\.png", filename), "bad mask path")
        files.add((folder/filename).name)
        ensure(digest(folder/filename) == inst["mask_sha256"], "mask digest mismatch")
        if v == "v1":
            ensure(digest(source/filename) == inst["mask_sha256"], "V1 mask changed")
        bitmap = png(folder/filename)
        ensure(np.all((bitmap==0) | (bitmap==255)), "invalid mask values")
        foreground = bitmap == 255
        yy, xx = np.where(foreground)
        ensure(len(xx) == inst["area_px"] > 0, "wrong instance area")
        ensure([xx.min(), yy.min(), xx.max(), yy.max()] == inst["bbox"], "wrong mask bbox")
        union |= foreground
        areas.append(len(xx))
    ensure(files == {f.name for f in (folder/"masks").iterdir()} and len(files) == len(areas), "mask count mismatch")
    ensure(np.array_equal(np.where(union, 1, 255), png(folder/"label.png")), "class pixels inconsistent")
    check_display(rgb, union, boxes, folder/"comparison.png")
    big, qty = connected(union)
    result = dict(area=int(union.sum()), largest=max(areas, default=0), count=len(areas), boxes=len(boxes),
                  largest_connected=big, components_1000px=qty, proposals=len(meta["proposals"]))
    ensure(expected == report["stats"] and all(expected[k] == value for k, value in result.items()),
           "machine summary discrepancy")
    ensure(expected["overlay"] == f"{item:02}/{v}/comparison.png", "wrong overlay path")
    ensure(result["proposals"] == len(data)+expected["duplicates"], "lost proposals")
    ensure(meta["mask_count"] == len(areas) and meta["box_only"] == len(boxes), "inference tally mismatch")
    ensure(all(display[k] == result[k] for k in ("count","area","largest","boxes")), "HTML number mismatch")
    embedded(display["src"], folder/"comparison.png")
    result["window"] = int(union[300:350, 190:310].sum()) if 7 <= item <= 10 else ""
    return result


def verify(run):
    database = run.parent.parent
    source = read(run/"source-before.json")
    ensure(len(source)==214 and source == read(run/"source-after.json"), "source changed during run")
    tracked = [database/"catalog.json"] + [f for name in ("raw", "history")
                                          for f in (database/name).rglob("*") if f.is_file()]
    ensure(source == {p.relative_to(database).as_posix():digest(p) for p in tracked},
           "source has changed since snapshot")
    originals = sorted((i for i in read(database/"catalog.json")["images"].values()
                        if i["source"] == "legacy" and i["material"] == "resin"), key=lambda i:i["name"])[:12]
    report = read(run/"results.json")
    ensure(report["external_vlm_used"] is False and report["gold_reference"] is None
           and report["human_verified"] is False and report["training"] is False
           and report["accuracy"] == "NOT_EVALUATED", "incorrect approval scope")
    html = (run/"index.html").read_text(encoding="utf-8")
    payload = json.loads(re.search(r'<script type="application/json" id="payload">(.*?)</script>', html, re.S)[1])
    with (run/"measurements.csv").open(encoding="utf-8-sig", newline="") as file:
        table = list(csv.reader(file))[1:]
    ensure(len(originals) == len(report["rows"]) == len(payload) == 12 and len(table)==48, "incomplete comparison")
    totals = {v:dict(count=0,boxes=0,area=0,components_1000px=0,window=[]) for v in VERSIONS}
    for n,(row, item, page) in enumerate(zip(report["rows"],originals,payload),1):
        ensure(n == row["n"] == page["n"] and row["name"] == page["name"], "wrong photo order")
        ensure(tuple(row["versions"])==tuple(page["versions"])==VERSIONS, "wrong versions")
        source_photo = run/f"{n:02}"/"original.jpg"
        ensure(row["original"] == f"{n:02}/original.jpg", "wrong source filename")
        first = check_input(database,row,n,item,source_photo)
        embedded(page["original"], source_photo)
        with Image.open(source_photo) as opened:
            ensure(opened.size == SIZE, "unexpected photo dimensions")
            rgb = np.asarray(opened.convert("RGB"))
        for j,v in enumerate(VERSIONS):
            try:
                stats = check_version(n, run/f"{n:02}"/v,row["id"],v,first,rgb,row["versions"][v],page["versions"][v])
                expected = [n,row["name"],v]+[stats[k] for k in MEASURES]+[stats["window"]]
                ensure(table[4*(n-1)+j] == list(map(str,expected)), "wrong measurements.csv")
            except Exception as exc:
                raise ValueError(f"image {n}, version {v} failed") from exc
            for k in ("count","boxes","area","components_1000px"):
                totals[v][k] += stats[k]
            if stats["window"] != "":
                totals[v]["window"].append(stats["window"])
    ensure(totals["v1"]["count"] == 41, "baseline differs")
    lines = (run/"SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
    files = {f.relative_to(run).as_posix():digest(f) for f in run.rglob("*")
             if f.is_file() and f.name != "SHA256SUMS.txt"}
    ensure(len(lines)==len(files) and {line[66:]:line[:64] for line in lines} == files, "manifest mismatch")
    return dict(integrity="PASS", source_unchanged=len(source), linked_machine_baselines=12,
                first_image_current_revision=originals[0]["revision"], packages=48,
                embedded_images=60, overlays_reconstructed=48, verified_manifest_entries=len(files),
                unverified_candidates=totals, accuracy="NOT_EVALUATED", human_review="NOT_PERFORMED",
                gold_reference=None, browser_interaction="NOT_TESTED_BY_THIS_SCRIPT")


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("run",type=Path)
    parser.add_argument("--summary",type=Path)
    args=parser.parse_args()
    summary = json.dumps(verify(args.run.resolve(strict=True)), indent=2)
    if args.summary:
        with args.summary.open("x", encoding="utf-8") as file:
            file.write(summary+"\n")
    print(summary)
