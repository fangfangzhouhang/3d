"""Integrity and human-inspection report, without changing review status."""
import argparse
import csv
import json
from collections import Counter
from datetime import datetime
from pathlib import Path
import statistics

from server import ARCHIVE
from store import Store


def summarize(root):
    root = Path(root)
    if not (root / "catalog.json").is_file():
        raise FileNotFoundError("未找到已登记的目录，请检查 Drive 同步")
    studio = Store(root)
    rows = studio.items()
    pending = []
    masks, boxes, times = 0, 0, []
    groups = Counter()
    statuses = Counter()
    for row in sorted(rows, key=lambda v: (v["source"], v["material"], v["name"])):
        key = row["id"]
        proof = studio.audit(key)
        detail = studio.detail(key)
        if row["revision"] != proof["revision"] or row["revision"] != detail["revision"]:
            raise ValueError("核对期间存在更新，请重新执行")
        groups[row["source"] + "/" + row["material"]] += 1
        statuses[row["status"]] += 1
        if proof["source"] != "model":
            continue
        instances = detail["instances"]
        frame_masks = sum(bool(o.get("mask")) for o in instances)
        frame_boxes = sum(bool(o.get("box")) and not o.get("mask") for o in instances)
        masks += frame_masks
        boxes += frame_boxes
        times.append(detail["seconds"])
        pending.append([key, row["revision"], frame_masks, frame_boxes, detail["seconds"],
                        "", "", "", "", "", "", "", ""])
    result = dict(total=len(rows), groups=dict(groups), statuses=dict(statuses),
                  checked_filesets=len(rows), machine_masks=masks, machine_box_only=boxes,
                  audited_yolo_export_available=True,
                  median_processing_seconds=statistics.median(times) if times else None,
                  human_precision_recall="NOT_EVALUATED", training_enabled=False)
    return result, pending


def write_checklist(folder, result, pending):
    report = folder / datetime.now().strftime("review-%Y%m%d-%H%M%S-%f")
    report.mkdir(parents=True, exist_ok=False)
    (report / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
    with (report / "人工抽查.csv").open("x", newline="", encoding="utf-8-sig") as f:
        table = csv.writer(f)
        table.writerow(["原图SHA256", "版本", "候选掩码", "仅框", "处理秒数（保存前）",
                        "人工确认团数", "一对一命中", "漏报", "误报", "误圈固化结构", "不可判", "审核人", "备注"])
        table.writerows(pending)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ARCHIVE / "cured_uncured_v1")
    parser.add_argument("--checklist", action="store_true", help="创建独立空白抽查表，不写回审核状态")
    args = parser.parse_args()
    result, pending = summarize(args.root)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.checklist:
        print(write_checklist(args.root / "reports", result, pending))
