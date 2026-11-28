"""Data audit tool for cured_uncured experiment.

Reads a dataset directory, validates manifest, checks file integrity,
detects cross-split leakage, and produces JSON + Markdown audit reports.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

from PIL import Image


def _load_classes_v2():
    """Load classes_v2.json from configs/."""
    config_path = Path(__file__).resolve().parent / "configs" / "classes_v2.json"
    with open(config_path, encoding="utf-8-sig") as f:
        return json.load(f)


REQUIRED_FIELDS = [
    "filename", "part_id", "design_id", "batch_id", "state", "role",
    "width", "height", "scale_um_per_px", "split",
    "annotation_status", "human_verified", "test_ground_truth_allowed",
]

VALID_STATES = {"pre", "partial", "clean", "over"}
VALID_ROLES = {"pre", "golden", "post", "context"}
VALID_SPLITS = {"train", "val", "test"}
VALID_ANNOTATION_STATUS = {"none", "draft", "reviewed", "final"}


def _parse_bool(value: str, field: str, filename: str) -> bool:
    low = str(value).strip().lower()
    if low in ("true", "1"):
        return True
    if low in ("false", "0"):
        return False
    raise ValueError(f"{filename}: field '{field}' expected bool, got '{value}'")


def audit_dataset(dataset_dir: str | Path) -> dict:
    """Run full audit on a dataset directory. Returns structured report."""
    dataset_dir = Path(dataset_dir).resolve()
    manifest_path = dataset_dir / "manifest_v2.csv"
    errors = []
    warnings = []
    stats = {
        "total_rows": 0,
        "by_split": defaultdict(int),
        "by_state": defaultdict(int),
        "by_batch": defaultdict(int),
        "by_design": defaultdict(int),
        "files_missing": [],
        "files_found": 0,
        "dimension_mismatches": [],
        "field_missing": [],
        "cross_split_leaks": [],
        "false_ground_truth": [],
        "class_area_px": defaultdict(int),
        "class_instance_count": defaultdict(int),
    }

    # Check manifest exists
    if not manifest_path.exists():
        errors.append({"type": "manifest_missing", "detail": str(manifest_path)})
        return _build_report(dataset_dir, errors, warnings, stats)

    # Read manifest
    try:
        with open(manifest_path, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            fieldnames = reader.fieldnames or []
            rows = list(reader)
    except Exception as e:
        errors.append({"type": "manifest_read_error", "detail": str(e)})
        return _build_report(dataset_dir, errors, warnings, stats)

    # Check required fields
    missing_fields = [f for f in REQUIRED_FIELDS if f not in fieldnames]
    if missing_fields:
        errors.append({
            "type": "manifest_missing_fields",
            "detail": missing_fields,
        })

    stats["total_rows"] = len(rows)

    # Group tracking for leakage detection
    part_splits = {}   # part_id -> set of splits
    part_rows = {}     # part_id -> list of {line, filename, split}
    batch_splits = {}  # batch_id -> set of splits
    batch_rows = {}    # batch_id -> list of {line, filename, split}

    raw_dir = dataset_dir / "raw"

    for i, row in enumerate(rows):
        filename = row.get("filename", "")
        line_num = i + 2  # 1-based, +1 for header

        # Field presence check
        for field in REQUIRED_FIELDS:
            val = row.get(field, "")
            if val is None or str(val).strip() == "":
                stats["field_missing"].append({
                    "line": line_num,
                    "filename": filename,
                    "field": field,
                })

        # Validate enum fields
        state = row.get("state", "")
        if state and state not in VALID_STATES:
            errors.append({
                "type": "invalid_state",
                "line": line_num,
                "filename": filename,
                "value": state,
            })

        role = row.get("role", "")
        if role and role not in VALID_ROLES:
            errors.append({
                "type": "invalid_role",
                "line": line_num,
                "filename": filename,
                "value": role,
            })

        split = row.get("split", "")
        if split and split not in VALID_SPLITS:
            errors.append({
                "type": "invalid_split",
                "line": line_num,
                "filename": filename,
                "value": split,
            })

        annotation_status = row.get("annotation_status", "")
        if annotation_status and annotation_status not in VALID_ANNOTATION_STATUS:
            errors.append({
                "type": "invalid_annotation_status",
                "line": line_num,
                "filename": filename,
                "value": annotation_status,
            })

        # Statistics
        if split:
            stats["by_split"][split] += 1
        if state:
            stats["by_state"][state] += 1
        batch_id = row.get("batch_id", "")
        if batch_id:
            stats["by_batch"][batch_id] += 1
        design_id = row.get("design_id", "")
        if design_id:
            stats["by_design"][design_id] += 1

        # File existence and dimension check
        if filename:
            img_path = raw_dir / filename
            if not img_path.exists():
                stats["files_missing"].append({
                    "line": line_num,
                    "filename": filename,
                    "expected_path": str(img_path),
                })
            else:
                stats["files_found"] += 1
                try:
                    manifest_w = int(row.get("width", 0))
                    manifest_h = int(row.get("height", 0))
                    with Image.open(img_path) as img:
                        actual_w, actual_h = img.size
                    if (manifest_w, manifest_h) != (actual_w, actual_h):
                        stats["dimension_mismatches"].append({
                            "line": line_num,
                            "filename": filename,
                            "manifest": [manifest_w, manifest_h],
                            "actual": [actual_w, actual_h],
                        })
                except Exception:
                    pass  # Already caught by missing file or parse error

        # Cross-split leakage detection
        part_id = row.get("part_id", "")
        if part_id and split:
            part_splits.setdefault(part_id, set()).add(split)
            part_rows.setdefault(part_id, []).append({
                "line": line_num,
                "filename": filename,
                "split": split,
            })
        if batch_id and split:
            batch_splits.setdefault(batch_id, set()).add(split)
            batch_rows.setdefault(batch_id, []).append({
                "line": line_num,
                "filename": filename,
                "split": split,
            })

        # False ground truth detection
        human_verified_str = row.get("human_verified", "")
        gt_allowed_str = row.get("test_ground_truth_allowed", "")
        try:
            human_verified = _parse_bool(human_verified_str, "human_verified", filename)
            gt_allowed = _parse_bool(gt_allowed_str, "test_ground_truth_allowed", filename)
            if gt_allowed and not human_verified:
                stats["false_ground_truth"].append({
                    "line": line_num,
                    "filename": filename,
                    "detail": "test_ground_truth_allowed=True but human_verified=False",
                })
        except ValueError:
            pass  # Already caught as field error

    # Check leakage
    for part_id, splits in part_splits.items():
        if len(splits) > 1:
            stats["cross_split_leaks"].append({
                "type": "part_id",
                "id": part_id,
                "splits": sorted(splits),
                "manifest_file": str(manifest_path),
                "occurrences": part_rows.get(part_id, []),
            })

    for batch_id, splits in batch_splits.items():
        if len(splits) > 1:
            stats["cross_split_leaks"].append({
                "type": "batch_id",
                "id": batch_id,
                "splits": sorted(splits),
                "manifest_file": str(manifest_path),
                "occurrences": batch_rows.get(batch_id, []),
            })

    # Scan annotations for class statistics
    annotations_dir = dataset_dir / "annotations"
    if annotations_dir.exists():
        schema = _load_classes_v2()
        class_names = {c["index"]: c["name"] for c in schema["classes"]}
        class_names[schema["ignore"]["index"]] = schema["ignore"]["name"]

        for row in rows:
            filename = row.get("filename", "")
            stem = Path(filename).stem if filename else ""
            instances_path = annotations_dir / stem / "instances.json"
            if instances_path.exists():
                try:
                    instances = json.loads(instances_path.read_text(encoding="utf-8-sig"))
                    for inst in instances:
                        label = inst.get("label", "")
                        stats["class_instance_count"][label] += 1
                        area = inst.get("area_px", 0)
                        stats["class_area_px"][label] += area
                except Exception:
                    pass

    return _build_report(dataset_dir, errors, warnings, stats)


def _build_report(dataset_dir, errors, warnings, stats):
    """Build structured audit report."""
    # Convert defaultdicts to regular dicts for JSON serialization
    report = {
        "dataset_dir": str(dataset_dir),
        "total_rows": stats["total_rows"],
        "files_found": stats["files_found"],
        "files_missing_count": len(stats["files_missing"]),
        "files_missing": stats["files_missing"],
        "dimension_mismatches_count": len(stats["dimension_mismatches"]),
        "dimension_mismatches": stats["dimension_mismatches"],
        "field_missing_count": len(stats["field_missing"]),
        "field_missing": stats["field_missing"],
        "cross_split_leaks_count": len(stats["cross_split_leaks"]),
        "cross_split_leaks": stats["cross_split_leaks"],
        "false_ground_truth_count": len(stats["false_ground_truth"]),
        "false_ground_truth": stats["false_ground_truth"],
        "by_split": dict(stats["by_split"]),
        "by_state": dict(stats["by_state"]),
        "by_batch": dict(stats["by_batch"]),
        "by_design": dict(stats["by_design"]),
        "class_area_px": dict(stats["class_area_px"]),
        "class_instance_count": dict(stats["class_instance_count"]),
        "errors": errors,
        "warnings": warnings,
        "pass": len(errors) == 0 and len(stats["cross_split_leaks"]) == 0
                and len(stats["false_ground_truth"]) == 0
                and len(stats["dimension_mismatches"]) == 0
                and len(stats["field_missing"]) == 0
                and len(stats["files_missing"]) == 0,
    }
    return report


def report_to_markdown(report: dict) -> str:
    """Convert audit report dict to Markdown string."""
    lines = ["# 数据集审计报告\n"]
    lines.append(f"数据集目录：`{report['dataset_dir']}`\n")
    status = "✅ 通过" if report["pass"] else "❌ 存在问题"
    lines.append(f"审计结果：**{status}**\n")

    lines.append("## 文件统计\n")
    lines.append(f"- Manifest 总行数：{report['total_rows']}")
    lines.append(f"- 文件存在：{report['files_found']}")
    lines.append(f"- 文件缺失：{report['files_missing_count']}")
    lines.append(f"- 尺寸不符：{report['dimension_mismatches_count']}")
    lines.append(f"- 字段缺失：{report['field_missing_count']}")
    lines.append(f"- 跨切分泄漏：{report['cross_split_leaks_count']}")
    lines.append(f"- 假真值标记：{report['false_ground_truth_count']}\n")

    if report["by_split"]:
        lines.append("## 按切分统计\n")
        lines.append("| 切分 | 数量 |")
        lines.append("|---|---|")
        for split, count in sorted(report["by_split"].items()):
            lines.append(f"| {split} | {count} |")
        lines.append("")

    if report["by_state"]:
        lines.append("## 按状态统计\n")
        lines.append("| 状态 | 数量 |")
        lines.append("|---|---|")
        for state, count in sorted(report["by_state"].items()):
            lines.append(f"| {state} | {count} |")
        lines.append("")

    if report["by_batch"]:
        lines.append("## 按批次统计\n")
        lines.append("| 批次 | 数量 |")
        lines.append("|---|---|")
        for batch, count in sorted(report["by_batch"].items()):
            lines.append(f"| {batch} | {count} |")
        lines.append("")

    if report["class_area_px"]:
        lines.append("## 按类别统计\n")
        lines.append("| 类别 | 实例数 | 面积 (px) |")
        lines.append("|---|---|---|")
        all_labels = set(report["class_instance_count"]) | set(report["class_area_px"])
        for label in sorted(all_labels):
            count = report["class_instance_count"].get(label, 0)
            area = report["class_area_px"].get(label, 0)
            lines.append(f"| {label} | {count} | {area} |")
        lines.append("")

    # Detail sections for errors
    if report["files_missing"]:
        lines.append("## 缺失文件详情\n")
        for item in report["files_missing"]:
            lines.append(f"- 行 {item['line']}: `{item['filename']}` → `{item['expected_path']}`")
        lines.append("")

    if report["dimension_mismatches"]:
        lines.append("## 尺寸不符详情\n")
        for item in report["dimension_mismatches"]:
            lines.append(f"- 行 {item['line']}: `{item['filename']}` manifest={item['manifest']} actual={item['actual']}")
        lines.append("")

    if report["field_missing"]:
        lines.append("## 字段缺失详情\n")
        for item in report["field_missing"]:
            lines.append(f"- 行 {item['line']}: `{item['filename']}` 缺少 `{item['field']}`")
        lines.append("")

    if report["cross_split_leaks"]:
        lines.append("## 跨切分泄漏详情\n")
        for item in report["cross_split_leaks"]:
            occ = ", ".join(
                f"行 {o['line']}({o['filename']}:{o['split']})"
                for o in item.get("occurrences", [])
            )
            occ_str = f" — {occ}" if occ else ""
            lines.append(f"- {item['type']}=`{item['id']}` 出现在切分: {', '.join(item['splits'])}{occ_str}")
        lines.append("")

    if report["false_ground_truth"]:
        lines.append("## 假真值标记详情\n")
        for item in report["false_ground_truth"]:
            lines.append(f"- 行 {item['line']}: `{item['filename']}` — {item['detail']}")
        lines.append("")

    if report["errors"]:
        lines.append("## 其他错误\n")
        for err in report["errors"]:
            lines.append(f"- [{err['type']}] {err.get('detail', '')}")
        lines.append("")

    return "\n".join(lines)


def main():
    """CLI entry point."""
    if len(sys.argv) < 2:
        print("Usage: python audit.py <dataset_dir> [output_dir]")
        sys.exit(1)

    dataset_dir = sys.argv[1]
    output_dir = sys.argv[2] if len(sys.argv) > 2 else "."
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    report = audit_dataset(dataset_dir)

    json_path = output_dir / "audit_report.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    md_path = output_dir / "audit_report.md"
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(report_to_markdown(report))

    print(f"Audit report written to {json_path} and {md_path}")
    if not report["pass"]:
        print("AUDIT FAILED: see report for details")
        sys.exit(1)
    else:
        print("AUDIT PASSED")


if __name__ == "__main__":
    main()
