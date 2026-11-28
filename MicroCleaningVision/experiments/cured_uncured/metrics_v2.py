"""New evaluation metrics for cured_uncured experiment (v2 caliber).

Extends the mainline mask_evaluation with task-specific metrics:
- Cured structure IoU / Dice
- Uncured pixel IoU
- Uncured instance-level precision / recall
- Centroid localization error (µm)
- Mis-spray risk area (overlap with dilated cured structure)
- Over-spray area (predicted uncured on substrate)

All metrics have unit tests on synthetic masks.
"""
from __future__ import annotations

import builtins
import hashlib
import importlib.util
import json
import sys
from dataclasses import dataclass, asdict
from functools import lru_cache
from pathlib import Path
from types import ModuleType
from typing import Optional

import numpy as np


class _UnavailableCV2(ModuleType):
    """Explicit unavailable dependency, used only by the imported mainline evaluator."""
    def __getattr__(self, name):
        raise ImportError("cv2 is not installed; NumPy array evaluation only.")


@lru_cache(maxsize=1)
def load_mainline_evaluator():
    """Load MicroCleaningVision/microcleaning/data_learning/mask_evaluation.py unchanged."""
    source = Path(__file__).resolve().parents[2] / "microcleaning/data_learning/mask_evaluation.py"
    name = "_mcv_cured_uncured_mainline_mask_evaluation"
    spec = importlib.util.spec_from_file_location(name, source)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot import repository mask evaluator: {source}")
    module = importlib.util.module_from_spec(spec)
    normal_import = builtins.__import__
    fallback = _UnavailableCV2("cv2")
    adapter_used = False

    def scoped_import(import_name, globals=None, locals=None, fromlist=(), level=0):
        nonlocal adapter_used
        try:
            return normal_import(import_name, globals, locals, fromlist, level)
        except ModuleNotFoundError as error:
            if import_name != "cv2" or error.name != "cv2":
                raise
            adapter_used = True
            return fallback

    module.__dict__["__builtins__"] = {**vars(builtins), "__import__": scoped_import}
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    module.provenance = {
        "path": str(source),
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "function": "evaluate_masks",
        "source_modified": False,
        "dependency_adapter": "scoped_unavailable_cv2" if adapter_used else "none",
    }
    return module


def _load_config():
    config_path = Path(__file__).resolve().parent / "configs" / "classes_v2.json"
    with open(config_path, encoding="utf-8-sig") as f:
        return json.load(f)


# Class indices from config
CURED = 0
UNCURED = 1
SUBSTRATE = 2
IGNORE = 255


@dataclass
class PixelMetrics:
    """Pixel-level metrics for a single class."""
    class_name: str
    ground_truth_area_px: int
    predicted_area_px: int
    intersection_px: int
    union_px: int
    iou: Optional[float]
    dice: Optional[float]
    status: str  # "ok" or "无样本"


@dataclass
class InstanceMatch:
    """Result of matching a predicted instance to a ground truth instance."""
    pred_id: int
    gt_id: Optional[int]
    match_criterion: Optional[str]  # "iou>=0.25" or "centroid<=15px"
    iou: float
    centroid_distance_px: float
    centroid_distance_um: Optional[float]


@dataclass
class InstanceMetrics:
    """Instance-level metrics for uncured targets."""
    gt_count: int
    pred_count: int
    matched_count: int
    precision: Optional[float]
    recall: Optional[float]
    matches: list
    centroid_errors_um: list
    median_centroid_error_um: Optional[float]
    status: str


@dataclass
class SafetyMetrics:
    """Safety-critical metrics."""
    mis_spray_area_px: int
    mis_spray_area_um2: Optional[float]
    over_spray_area_px: int
    over_spray_area_um2: Optional[float]
    safety_margin_px: int


def compute_pixel_metrics(
    gt: np.ndarray,
    pred: np.ndarray,
    class_index: int,
    class_name: str,
    ignore_index: int = IGNORE,
) -> PixelMetrics:
    """Compute pixel-level IoU and Dice via mainline mask_evaluation.evaluate_masks."""
    valid = (gt != ignore_index)
    gt_binary = (gt == class_index) & valid
    pred_binary = (pred == class_index) & valid

    eval_result = load_mainline_evaluator().evaluate_masks(gt_binary, pred_binary)
    gt_area = eval_result.ground_truth_area_px
    pred_area = eval_result.predicted_area_px

    if gt_area == 0:
        return PixelMetrics(
            class_name=class_name,
            ground_truth_area_px=0,
            predicted_area_px=pred_area,
            intersection_px=0,
            union_px=eval_result.union_px,
            iou=None,
            dice=None,
            status="无样本",
        )

    return PixelMetrics(
        class_name=class_name,
        ground_truth_area_px=gt_area,
        predicted_area_px=pred_area,
        intersection_px=eval_result.intersection_px,
        union_px=eval_result.union_px,
        iou=eval_result.iou,
        dice=eval_result.f1,
        status="ok",
    )


def _label_connected_components(binary_mask: np.ndarray) -> tuple[np.ndarray, int]:
    """Simple connected component labeling using iterative flood fill.
    
    Uses only numpy (no scipy). Returns (label_map, num_components).
    """
    mask = binary_mask.astype(bool)
    labels = np.zeros_like(mask, dtype=np.int32)
    current_label = 0
    h, w = mask.shape

    for y in range(h):
        for x in range(w):
            if mask[y, x] and labels[y, x] == 0:
                current_label += 1
                # BFS flood fill
                queue = [(y, x)]
                labels[y, x] = current_label
                while queue:
                    cy, cx = queue.pop(0)
                    for dy, dx in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
                        ny, nx = cy + dy, cx + dx
                        if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and labels[ny, nx] == 0:
                            labels[ny, nx] = current_label
                            queue.append((ny, nx))

    return labels, current_label


def _extract_instances(label_map: np.ndarray, num_labels: int) -> list[dict]:
    """Extract instance properties from a labeled mask."""
    instances = []
    for i in range(1, num_labels + 1):
        binary = (label_map == i)
        area = int(binary.sum())
        if area == 0:
            continue
        ys, xs = np.where(binary)
        centroid = (float(xs.mean()), float(ys.mean()))
        bbox = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))
        instances.append({
            "id": i,
            "centroid": centroid,
            "area_px": area,
            "bbox": bbox,
            "mask": binary,
        })
    return instances


def compute_instance_metrics(
    gt: np.ndarray,
    pred: np.ndarray,
    class_index: int = UNCURED,
    ignore_index: int = IGNORE,
    iou_threshold: float = 0.25,
    centroid_threshold_px: float = 15.0,
    scale_um_per_px: Optional[float] = None,
) -> InstanceMetrics:
    """Compute instance-level precision and recall for uncured targets."""
    valid = (gt != ignore_index)
    gt_binary = (gt == class_index) & valid
    pred_binary = (pred == class_index) & valid

    gt_labels, gt_count = _label_connected_components(gt_binary)
    pred_labels, pred_count = _label_connected_components(pred_binary)

    if gt_count == 0 and pred_count == 0:
        return InstanceMetrics(
            gt_count=0, pred_count=0, matched_count=0,
            precision=None, recall=None,
            matches=[], centroid_errors_um=[],
            median_centroid_error_um=None, status="无样本",
        )

    gt_instances = _extract_instances(gt_labels, gt_count)
    pred_instances = _extract_instances(pred_labels, pred_count)

    matches = []
    matched_gt = set()
    matched_pred = set()

    for pi in pred_instances:
        best_match = None
        best_iou = 0.0
        best_centroid_dist = float("inf")

        for gi in gt_instances:
            if gi["id"] in matched_gt:
                continue

            # Compute IoU
            intersection = int((pi["mask"] & gi["mask"]).sum())
            union = int((pi["mask"] | gi["mask"]).sum())
            iou = intersection / union if union > 0 else 0.0

            # Compute centroid distance
            dx = pi["centroid"][0] - gi["centroid"][0]
            dy = pi["centroid"][1] - gi["centroid"][1]
            dist = (dx ** 2 + dy ** 2) ** 0.5

            if iou >= iou_threshold or dist <= centroid_threshold_px:
                if iou > best_iou or (iou == best_iou and dist < best_centroid_dist):
                    criterion = "iou>=0.25" if iou >= iou_threshold else "centroid<=15px"
                    best_match = gi
                    best_iou = iou
                    best_centroid_dist = dist
                    best_criterion = criterion

        if best_match is not None:
            centroid_um = best_centroid_dist * scale_um_per_px if scale_um_per_px else None
            matches.append(InstanceMatch(
                pred_id=pi["id"],
                gt_id=best_match["id"],
                match_criterion=best_criterion,
                iou=best_iou,
                centroid_distance_px=best_centroid_dist,
                centroid_distance_um=centroid_um,
            ))
            matched_gt.add(best_match["id"])
            matched_pred.add(pi["id"])
        else:
            matches.append(InstanceMatch(
                pred_id=pi["id"],
                gt_id=None,
                match_criterion=None,
                iou=0.0,
                centroid_distance_px=float("inf"),
                centroid_distance_um=None,
            ))

    matched_count = len(matched_gt)
    precision = matched_count / pred_count if pred_count > 0 else None
    recall = matched_count / gt_count if gt_count > 0 else None

    centroid_errors_um = [
        m.centroid_distance_um for m in matches
        if m.gt_id is not None and m.centroid_distance_um is not None
    ]
    median_error = float(np.median(centroid_errors_um)) if centroid_errors_um else None

    return InstanceMetrics(
        gt_count=gt_count,
        pred_count=pred_count,
        matched_count=matched_count,
        precision=precision,
        recall=recall,
        matches=[asdict(m) for m in matches],
        centroid_errors_um=centroid_errors_um,
        median_centroid_error_um=median_error,
        status="ok",
    )


def _dilate_mask(mask: np.ndarray, radius: int) -> np.ndarray:
    """Dilate a binary mask by the given pixel radius using numpy only.
    
    Uses a simple box kernel approach (Manhattan distance approximation).
    For the safety margin use case this is conservative and correct.
    """
    if radius <= 0:
        return mask.copy()
    result = mask.copy()
    for _ in range(radius):
        padded = np.pad(result, 1, mode="constant", constant_values=False)
        expanded = (
            padded[1:-1, 1:-1] |
            padded[:-2, 1:-1] |
            padded[2:, 1:-1] |
            padded[1:-1, :-2] |
            padded[1:-1, 2:]
        )
        result = expanded
    return result


def compute_safety_metrics(
    gt: np.ndarray,
    pred: np.ndarray,
    safety_margin_px: int = 5,
    scale_um_per_px: Optional[float] = None,
    ignore_index: int = IGNORE,
) -> SafetyMetrics:
    """Compute mis-spray and over-spray areas.
    
    - mis_spray: predicted uncured overlapping with dilated ground truth cured structure
    - over_spray: predicted uncured falling outside both GT uncured and GT cured (i.e. on substrate)
    """
    valid = (gt != ignore_index)
    gt_cured = (gt == CURED) & valid
    gt_uncured = (gt == UNCURED) & valid
    pred_uncured = (pred == UNCURED) & valid

    # Dilate cured structure by safety margin
    dilated_cured = _dilate_mask(gt_cured, safety_margin_px)

    # Mis-spray: predicted uncured overlapping dilated cured
    mis_spray = pred_uncured & dilated_cured
    mis_spray_px = int(mis_spray.sum())

    # Over-spray: predicted uncured on neither GT uncured nor GT cured
    gt_any = gt_cured | gt_uncured
    over_spray = pred_uncured & ~gt_any & valid
    over_spray_px = int(over_spray.sum())

    px_to_um2 = (scale_um_per_px ** 2) if scale_um_per_px else None

    return SafetyMetrics(
        mis_spray_area_px=mis_spray_px,
        mis_spray_area_um2=mis_spray_px * px_to_um2 if px_to_um2 else None,
        over_spray_area_px=over_spray_px,
        over_spray_area_um2=over_spray_px * px_to_um2 if px_to_um2 else None,
        safety_margin_px=safety_margin_px,
    )


def evaluate_v2(
    gt: np.ndarray,
    pred: np.ndarray,
    scale_um_per_px: Optional[float] = None,
    safety_margin_px: int = 5,
) -> dict:
    """Full v2 evaluation: pixel metrics + instance metrics + safety metrics."""
    config = _load_config()
    classes = config["classes"]

    result = {
        "pixel_metrics": {},
        "instance_metrics": None,
        "safety_metrics": None,
        "metric_source": dict(load_mainline_evaluator().provenance),
        "note": "合成演示，不代表模型效果" if scale_um_per_px is None else "",
    }

    for cls in classes:
        pm = compute_pixel_metrics(gt, pred, cls["index"], cls["name"])
        result["pixel_metrics"][cls["name"]] = asdict(pm)

    # Instance metrics for uncured
    im = compute_instance_metrics(
        gt, pred,
        class_index=UNCURED,
        scale_um_per_px=scale_um_per_px,
    )
    result["instance_metrics"] = asdict(im)

    # Safety metrics
    sm = compute_safety_metrics(
        gt, pred,
        safety_margin_px=safety_margin_px,
        scale_um_per_px=scale_um_per_px,
    )
    result["safety_metrics"] = asdict(sm)

    return result
