"""Seed v0 caliber conversion report.

Reads probe_annotation/dataset/seed_v0/ (read-only), outputs a conversion
report mapping old labels to new v2 caliber. Does NOT modify original data
or generate labels pretending to be ground truth.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

# Old → new label mapping
LABEL_MAP = {
    "structure": "cured_structure",
    "residue": "uncured_target",
    "ignore": "ignore_uncertain",
}

LABEL_NOTES = {
    "structure": "直接映射，几何定义不变",
    "residue": "须按新规范人工复核：旧口径为「残留检测」，新口径为「固化结构锚定 + 偏离检测」",
    "ignore": "直接映射",
}


def _load_classes_v2() -> dict:
    config_path = Path(__file__).resolve().parent / "configs" / "classes_v2.json"
    return json.loads(config_path.read_text(encoding="utf-8-sig"))


def _compute_composite_pixel_counts(img_dir: Path, instances: list[dict], schema: dict) -> dict[str, int] | None:
    """Compose instance masks in memory using v2 priority without writing files."""
    if not instances:
        return None
    first_mask_path = img_dir / instances[0]["mask"]
    if not first_mask_path.exists():
        return None

    with Image.open(first_mask_path) as im:
        width, height = im.size

    by_name = {c["name"]: c for c in schema["classes"]}
    by_name[schema["ignore"]["name"]] = schema["ignore"]
    ignore_idx = schema["ignore"]["index"]

    semantic = np.full((height, width), ignore_idx, dtype=np.uint8)
    loaded = []
    for inst in instances:
        mask_path = img_dir / inst["mask"]
        if not mask_path.exists():
            continue
        new_label = LABEL_MAP.get(inst["label"])
        if new_label not in by_name:
            continue
        with Image.open(mask_path) as im:
            mask = np.array(im) != 0
        cls_cfg = by_name[new_label]
        loaded.append((cls_cfg["priority"], cls_cfg["index"], mask))

    for _, cls_idx, mask in sorted(loaded, key=lambda x: x[0]):
        semantic[mask] = cls_idx

    return {
        name: int(np.count_nonzero(semantic == cfg["index"]))
        for name, cfg in by_name.items()
    }


def convert_seed_report(seed_dir: str | Path) -> dict:
    """Generate conversion report from seed_v0 to v2 caliber."""
    seed_dir = Path(seed_dir).resolve()
    schema = _load_classes_v2()
    report = {
        "source": str(seed_dir),
        "caliber_version": "v1 → v2",
        "note": "此报告为口径转换参考，不改动原数据、不生成冒充真值的新标签",
        "images": [],
        "totals": {
            "total_instances": 0,
            "by_old_label": {},
            "by_new_label": {},
        },
    }

    # Find image directories (they contain instances.json)
    image_dirs = []
    for subdir in sorted(seed_dir.iterdir()):
        if subdir.is_dir() and (subdir / "instances.json").exists():
            image_dirs.append(subdir)

    for img_dir in image_dirs:
        image_name = img_dir.name
        instances_path = img_dir / "instances.json"
        instances = json.loads(instances_path.read_text(encoding="utf-8-sig"))

        image_report = {
            "image": image_name,
            "instances": [],
            "summary": {},
        }

        label_counts = {}
        new_label_counts = {}
        residue_areas = []

        for inst in instances:
            old_label = inst["label"]
            new_label = LABEL_MAP.get(old_label, f"UNKNOWN({old_label})")
            note = LABEL_NOTES.get(old_label, "未知旧标签")

            inst_report = {
                "id": inst["id"],
                "name": inst.get("name", ""),
                "old_label": old_label,
                "new_label": new_label,
                "area_px": inst.get("area_px", 0),
                "note": note,
            }

            if old_label == "residue":
                inst_report["conversion_note"] = "候选 uncured_target，须人工复核确认是否为未固化材料"
                residue_areas.append(inst.get("area_px", 0))

            image_report["instances"].append(inst_report)

            label_counts[old_label] = label_counts.get(old_label, 0) + 1
            new_label_counts[new_label] = new_label_counts.get(new_label, 0) + 1

        image_report["summary"] = {
            "total_instances": len(instances),
            "by_old_label": label_counts,
            "by_new_label": new_label_counts,
        }

        if residue_areas:
            image_report["summary"]["residue_candidate_areas_px"] = residue_areas
            image_report["summary"]["residue_candidate_total_area_px"] = sum(residue_areas)

        composite_counts = _compute_composite_pixel_counts(img_dir, instances, schema)
        if composite_counts is not None:
            image_report["summary"]["composite_pixel_counts"] = composite_counts
            image_report["summary"]["uncured_target_composite_area_px"] = composite_counts.get("uncured_target", 0)

        report["images"].append(image_report)

        # Aggregate totals
        report["totals"]["total_instances"] += len(instances)
        for label, count in label_counts.items():
            report["totals"]["by_old_label"][label] = (
                report["totals"]["by_old_label"].get(label, 0) + count
            )
        for label, count in new_label_counts.items():
            report["totals"]["by_new_label"][label] = (
                report["totals"]["by_new_label"].get(label, 0) + count
            )

    return report


def report_to_markdown(report: dict) -> str:
    """Format conversion report as Markdown."""
    lines = ["# 种子集 v0 → v2 口径转换报告\n"]
    lines.append(f"来源：`{report['source']}`\n")
    lines.append(f"> {report['note']}\n")

    totals = report["totals"]
    lines.append(f"## 总计：{totals['total_instances']} 个实例\n")

    lines.append("### 旧标签统计\n")
    lines.append("| 旧标签 | 数量 |")
    lines.append("|---|---|")
    for label, count in sorted(totals["by_old_label"].items()):
        lines.append(f"| {label} | {count} |")
    lines.append("")

    lines.append("### 新标签映射统计\n")
    lines.append("| 新标签 | 数量 |")
    lines.append("|---|---|")
    for label, count in sorted(totals["by_new_label"].items()):
        lines.append(f"| {label} | {count} |")
    lines.append("")

    for img in report["images"]:
        lines.append(f"## {img['image']}\n")
        summary = img["summary"]
        lines.append(f"实例数：{summary['total_instances']}\n")

        lines.append("| ID | 名称 | 旧标签 | 新标签 | 面积(px) | 备注 |")
        lines.append("|---|---|---|---|---|---|")
        for inst in img["instances"]:
            note = inst.get("conversion_note", inst["note"])
            lines.append(
                f"| {inst['id']} | {inst['name'][:40]} | {inst['old_label']} "
                f"| {inst['new_label']} | {inst['area_px']} | {note} |"
            )
        lines.append("")

        if "residue_candidate_total_area_px" in summary:
            lines.append(
                f"残留候选实例面积之和（未去重）：{summary['residue_candidate_total_area_px']} px\n"
            )
        if "uncured_target_composite_area_px" in summary:
            lines.append(
                f"按新口径优先级合成后残留候选像素面积：{summary['uncured_target_composite_area_px']} px\n"
            )

    return "\n".join(lines)


def main():
    """CLI entry point."""
    # Default seed_v0 path relative to this file
    this_dir = Path(__file__).resolve().parent
    default_seed = this_dir.parent / "probe_annotation" / "dataset" / "seed_v0"
    seed_dir = sys.argv[1] if len(sys.argv) > 1 else str(default_seed)
    output_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else this_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    report = convert_seed_report(seed_dir)

    json_path = output_dir / "seed_conversion_report.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    md_path = output_dir / "seed_conversion_report.md"
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(report_to_markdown(report))

    # Verification against pinned numbers
    t = report["totals"]
    checks = []
    checks.append(("total_instances == 21", t["total_instances"] == 21))
    checks.append(("structure == 8", t["by_old_label"].get("structure", 0) == 8))
    checks.append(("residue == 2", t["by_old_label"].get("residue", 0) == 2))
    checks.append(("ignore == 11", t["by_old_label"].get("ignore", 0) == 11))

    # Per-image checks
    img1 = next((i for i in report["images"] if i["image"] == "realpart_img1"), None)
    img2 = next((i for i in report["images"] if i["image"] == "realpart_img2"), None)

    if img1:
        s = img1["summary"]
        checks.append(("img1 structure == 5", s["by_old_label"].get("structure", 0) == 5))
        checks.append(("img1 ignore == 6", s["by_old_label"].get("ignore", 0) == 6))
        checks.append(("img1 total == 11", s["total_instances"] == 11))
    else:
        checks.append(("img1 found", False))

    if img2:
        s = img2["summary"]
        checks.append(("img2 structure == 3", s["by_old_label"].get("structure", 0) == 3))
        checks.append(("img2 residue == 2", s["by_old_label"].get("residue", 0) == 2))
        checks.append(("img2 ignore == 5", s["by_old_label"].get("ignore", 0) == 5))
        checks.append(("img2 total == 10", s["total_instances"] == 10))
        checks.append(("img2 composite uncured_target == 851", s.get("uncured_target_composite_area_px") == 851))
    else:
        checks.append(("img2 found", False))

    all_pass = all(ok for _, ok in checks)
    print(f"\nConversion report written to {json_path} and {md_path}")
    print(f"\nVerification checks ({'ALL PASS' if all_pass else 'SOME FAILED'}):")
    for name, ok in checks:
        print(f"  {'✓' if ok else '✗'} {name}")

    if not all_pass:
        sys.exit(1)


if __name__ == "__main__":
    main()
