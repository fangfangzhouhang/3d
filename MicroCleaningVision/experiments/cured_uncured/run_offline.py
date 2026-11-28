"""Offline trial runner for cured_uncured framework.

One command runs: synthetic data generation → audit → template diff →
metrics evaluation → reports in runs/demo/.

All demo data is programmatically generated and clearly marked SYNTHETIC.
Demo metrics prove framework connectivity only, NOT model effectiveness.
"""
from __future__ import annotations

import csv
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image

# Ensure importability
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cured_uncured.audit import audit_dataset, report_to_markdown
from cured_uncured.template_diff import template_diff
from cured_uncured.metrics_v2 import evaluate_v2, CURED, UNCURED, SUBSTRATE, IGNORE
from cured_uncured.spray_candidates import compute_spray_candidates


def generate_synthetic_dataset(output_dir: Path, seed: int = 42):
    """Generate a small synthetic dataset for demonstration."""
    rng = np.random.RandomState(seed)
    raw_dir = output_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    H, W = 480, 640

    images = []
    for idx in range(4):
        # Generate grayscale image with structure-like patterns
        img = rng.randint(80, 160, (H, W), dtype=np.uint8)

        # Add "structure" (bright rectangular regions)
        for _ in range(3):
            y0 = rng.randint(50, H - 100)
            x0 = rng.randint(50, W - 100)
            h = rng.randint(30, 80)
            w = rng.randint(30, 80)
            img[y0:y0 + h, x0:x0 + w] = rng.randint(180, 240)

        if idx >= 2:
            # Add "uncured target" blobs to some images
            for _ in range(2):
                cy = rng.randint(50, H - 50)
                cx = rng.randint(50, W - 50)
                r = rng.randint(5, 15)
                yy, xx = np.ogrid[-r:r + 1, -r:r + 1]
                circle = (yy ** 2 + xx ** 2) <= r ** 2
                y_start = max(0, cy - r)
                x_start = max(0, cx - r)
                y_end = min(H, cy + r + 1)
                x_end = min(W, cx + r + 1)
                # Clip circle mask to fit
                cy0 = max(0, r - cy)
                cx0 = max(0, r - cx)
                cy1 = circle.shape[0] - max(0, cy + r + 1 - H)
                cx1 = circle.shape[1] - max(0, cx + r + 1 - W)
                img[y_start:y_end, x_start:x_end][circle[cy0:cy1, cx0:cx1]] = rng.randint(60, 100)

        part_id = f"SYNTH_part_{idx // 2 + 1:03d}"
        batch_id = f"SYNTH_batch_{idx // 2 + 1:02d}"
        design_id = "SYNTH_design_A"
        filename = f"SYNTHETIC_{idx + 1:03d}.png"

        Image.fromarray(img).save(raw_dir / filename)

        state = "clean" if idx < 2 else "partial"
        role = "golden" if idx < 2 else "pre"
        split = "train" if idx < 2 else "val"

        images.append({
            "filename": filename,
            "part_id": part_id,
            "design_id": design_id,
            "batch_id": batch_id,
            "state": state,
            "role": role,
            "width": W,
            "height": H,
            "stage_x_mm": "",
            "stage_y_mm": "",
            "z_focus": "",
            "focus_score": "",
            "exposure_ms": "",
            "gain": "",
            "scale_um_per_px": "0.2854",
            "split": split,
            "split_role": "synthetic_demo",
            "annotation_status": "none",
            "human_verified": "False",
            "test_ground_truth_allowed": "False",
            "paired_id": "",
            "notes": "SYNTHETIC: programmatically generated demo data",
        })

    # Write manifest
    manifest_path = output_dir / "manifest_v2.csv"
    fieldnames = list(images[0].keys())
    with open(manifest_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(images)

    return images


def generate_synthetic_masks(seed: int = 42):
    """Generate synthetic ground truth and prediction masks for metric demo."""
    rng = np.random.RandomState(seed)
    H, W = 100, 100

    gt = np.full((H, W), SUBSTRATE, dtype=np.uint8)
    # Cured structure
    gt[10:30, 10:40] = CURED
    gt[10:30, 60:90] = CURED
    # Uncured targets
    gt[50:60, 20:30] = UNCURED
    gt[70:78, 60:70] = UNCURED
    # Ignore region
    gt[0:5, :] = IGNORE
    gt[95:100, :] = IGNORE

    # Prediction: mostly correct with some errors
    pred = gt.copy()
    # Missed some uncured
    pred[70:78, 60:70] = SUBSTRATE  # missed one blob
    # False positive uncured near structure
    pred[28:33, 15:25] = UNCURED  # near cured → mis-spray risk

    return gt, pred


def run_offline(output_dir: str | Path | None = None):
    """Execute full offline demonstration pipeline."""
    this_dir = Path(__file__).resolve().parent
    if output_dir is None:
        default_demo = this_dir / "runs" / "demo"
        if not default_demo.exists():
            output_dir = default_demo
        else:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_dir = this_dir / "runs" / f"demo_{timestamp}"
    else:
        output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"=== cured_uncured offline demo ===")
    print(f"Output: {output_dir}")
    print(f"Note: 合成演示，不代表模型效果\n")

    results = {}

    # ─── Step 1: Generate synthetic dataset ───
    print("Step 1: Generating synthetic dataset...")
    dataset_dir = output_dir / "synthetic_dataset"
    images = generate_synthetic_dataset(dataset_dir, seed=42)
    results["synthetic_dataset"] = {
        "image_count": len(images),
        "output_dir": str(dataset_dir),
    }
    print(f"  Generated {len(images)} synthetic images\n")

    # ─── Step 2: Audit ───
    print("Step 2: Running audit...")
    audit_report = audit_dataset(dataset_dir)
    audit_json_path = output_dir / "audit_report.json"
    with open(audit_json_path, "w", encoding="utf-8") as f:
        json.dump(audit_report, f, ensure_ascii=False, indent=2)
    audit_md_path = output_dir / "audit_report.md"
    with open(audit_md_path, "w", encoding="utf-8") as f:
        f.write(report_to_markdown(audit_report))
    results["audit"] = {
        "pass": audit_report["pass"],
        "total_rows": audit_report["total_rows"],
    }
    print(f"  Audit {'PASSED' if audit_report['pass'] else 'FAILED'}\n")

    # ─── Step 3: Template diff demo ───
    print("Step 3: Running template diff...")
    rng = np.random.RandomState(42)
    clean = rng.randint(100, 150, (64, 64), dtype=np.uint8)
    dirty = clean.copy()
    dirty[10:18, 10:18] = 250  # bright blob
    dirty[40:48, 40:48] = 20   # dark blob

    diff_result = template_diff(dirty, clean, threshold=0.3, min_area_px=5,
                                 scale_um_per_px=0.2854)
    diff_report = {
        "total_candidates": diff_result["total_candidates"],
        "shift": (diff_result["shift_dy"], diff_result["shift_dx"]),
        "candidates": diff_result["candidates"],
    }
    diff_json_path = output_dir / "template_diff_report.json"
    with open(diff_json_path, "w", encoding="utf-8") as f:
        json.dump(diff_report, f, ensure_ascii=False, indent=2)

    # Save overlay image
    diff_img = (diff_result["diff_image"] * 255).clip(0, 255).astype(np.uint8)
    Image.fromarray(diff_img).save(output_dir / "template_diff_overlay.png")
    results["template_diff"] = diff_report
    print(f"  Found {diff_result['total_candidates']} candidates\n")

    # ─── Step 4: Metrics evaluation ───
    print("Step 4: Computing metrics...")
    gt, pred = generate_synthetic_masks(seed=42)
    metrics = evaluate_v2(gt, pred, scale_um_per_px=0.2854, safety_margin_px=3)
    metrics["disclaimer"] = "合成演示，不代表模型效果"
    metrics_path = output_dir / "metrics_v2.json"
    with open(metrics_path, "w", encoding="utf-8") as f:
        json.dump(metrics, f, ensure_ascii=False, indent=2)

    # Save overlay
    overlay = np.zeros((gt.shape[0], gt.shape[1], 3), dtype=np.uint8)
    overlay[gt == CURED] = [50, 180, 255]
    overlay[gt == UNCURED] = [255, 90, 70]
    overlay[gt == SUBSTRATE] = [80, 210, 120]
    overlay[gt == IGNORE] = [150, 150, 150]
    Image.fromarray(overlay).save(output_dir / "gt_overlay.png")

    overlay_pred = np.zeros((pred.shape[0], pred.shape[1], 3), dtype=np.uint8)
    overlay_pred[pred == CURED] = [50, 180, 255]
    overlay_pred[pred == UNCURED] = [255, 90, 70]
    overlay_pred[pred == SUBSTRATE] = [80, 210, 120]
    overlay_pred[pred == IGNORE] = [150, 150, 150]
    Image.fromarray(overlay_pred).save(output_dir / "pred_overlay.png")

    results["metrics"] = {
        "cured_structure_iou": metrics["pixel_metrics"]["cured_structure"]["iou"],
        "uncured_target_iou": metrics["pixel_metrics"]["uncured_target"]["iou"],
        "instance_precision": metrics["instance_metrics"]["precision"],
        "instance_recall": metrics["instance_metrics"]["recall"],
        "mis_spray_area_px": metrics["safety_metrics"]["mis_spray_area_px"],
        "over_spray_area_px": metrics["safety_metrics"]["over_spray_area_px"],
    }
    print(f"  Cured IoU: {results['metrics']['cured_structure_iou']:.4f}")
    print(f"  Uncured IoU: {results['metrics']['uncured_target_iou']:.4f}")
    print(f"  Instance precision: {results['metrics']['instance_precision']}")
    print(f"  Instance recall: {results['metrics']['instance_recall']}")
    print(f"  Mis-spray risk: {results['metrics']['mis_spray_area_px']} px")
    print(f"  Over-spray: {results['metrics']['over_spray_area_px']} px\n")

    # ─── Step 5: Spray candidates ───
    print("Step 5: Computing spray candidates...")
    cured_mask = (gt == CURED)
    uncured_mask = (pred == UNCURED)
    # Build instance list from prediction
    from cured_uncured.metrics_v2 import _label_connected_components, _extract_instances
    labels, n = _label_connected_components(uncured_mask)
    instances = _extract_instances(labels, n)
    inst_dicts = [{
        "id": inst["id"],
        "centroid_px": list(inst["centroid"]),
        "area_px": inst["area_px"],
        "bbox": list(inst["bbox"]),
    } for inst in instances]

    spray_result = compute_spray_candidates(
        cured_mask, inst_dicts, uncured_mask,
        safety_margin_px=5, scale_um_per_px=0.2854,
    )
    spray_report = {k: v for k, v in spray_result.items()
                    if k not in ("protection_zone", "spray_safe_mask")}
    spray_path = output_dir / "spray_candidates.json"
    with open(spray_path, "w", encoding="utf-8") as f:
        json.dump(spray_report, f, ensure_ascii=False, indent=2, default=str)
    results["spray_candidates"] = {
        "total": spray_result["total_uncured_instances"],
        "spray": spray_result["spray_candidates_count"],
        "excluded": spray_result["excluded_candidates_count"],
    }
    print(f"  Total instances: {spray_result['total_uncured_instances']}")
    print(f"  Spray candidates: {spray_result['spray_candidates_count']}")
    print(f"  Excluded: {spray_result['excluded_candidates_count']}\n")

    # ─── Summary ───
    summary = {
        "timestamp": datetime.now().isoformat(),
        "disclaimer": "合成演示，不代表模型效果。所有数据为程序生成，标注 SYNTHETIC。",
        "results": results,
    }
    summary_path = output_dir / "demo_summary.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print(f"=== Demo complete ===")
    print(f"All outputs in: {output_dir}")
    print(f"Files: audit_report.json/md, template_diff_report.json,")
    print(f"       metrics_v2.json, spray_candidates.json, demo_summary.json,")
    print(f"       gt_overlay.png, pred_overlay.png, template_diff_overlay.png")
    return summary


if __name__ == "__main__":
    output = sys.argv[1] if len(sys.argv) > 1 else None
    run_offline(output)
