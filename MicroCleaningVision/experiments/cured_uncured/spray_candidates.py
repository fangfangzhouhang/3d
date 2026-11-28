"""Spray candidate post-processing for cured_uncured experiment.

Pure-function interface: takes cured structure mask and uncured instances,
outputs candidate list with protection zone exclusion.

Implemented logic (定版):
- Dilate cured structure by safety margin
- Exclude overlap between uncured candidates and dilated protection zone

NOT implemented (未定版, TODO):
- Dosage calculation formula
- Spray path optimization
"""
from __future__ import annotations

from typing import Optional

import numpy as np


def _dilate_mask(mask: np.ndarray, radius: int) -> np.ndarray:
    """Dilate binary mask by radius pixels (Manhattan distance, numpy only)."""
    if radius <= 0:
        return mask.copy()
    result = mask.astype(bool).copy()
    for _ in range(radius):
        padded = np.pad(result, 1, mode="constant", constant_values=False)
        result = (
            padded[1:-1, 1:-1] |
            padded[:-2, 1:-1] |
            padded[2:, 1:-1] |
            padded[1:-1, :-2] |
            padded[1:-1, 2:]
        )
    return result


def compute_spray_candidates(
    cured_structure_mask: np.ndarray,
    uncured_instances: list[dict],
    uncured_pixel_mask: np.ndarray,
    safety_margin_px: int = 5,
    scale_um_per_px: Optional[float] = None,
) -> dict:
    """Compute spray candidates with protection zone exclusion.

    Args:
        cured_structure_mask: Binary mask of cured structure (HxW bool).
        uncured_instances: List of instance dicts with 'id', 'centroid_px', 'area_px', 'bbox'.
        uncured_pixel_mask: Binary mask of all uncured pixels (HxW bool).
        safety_margin_px: Dilation radius for safety margin.
        scale_um_per_px: Pixel-to-µm conversion factor.

    Returns:
        Dict with spray candidates, exclusion stats, and protection zone mask.
    """
    cured_bool = cured_structure_mask.astype(bool)
    uncured_bool = uncured_pixel_mask.astype(bool)

    # Dilate cured structure for protection zone
    protection_zone = _dilate_mask(cured_bool, safety_margin_px)

    # Compute spray-safe mask
    spray_safe = uncured_bool & ~protection_zone

    # Excluded area
    excluded = uncured_bool & protection_zone
    excluded_area_px = int(excluded.sum())
    excluded_area_um2 = excluded_area_px * (scale_um_per_px ** 2) if scale_um_per_px else None

    # Filter and annotate instances
    spray_candidates = []
    excluded_candidates = []

    for inst in uncured_instances:
        inst_id = inst["id"]
        cx, cy = inst["centroid_px"]
        cx_int, cy_int = int(round(cx)), int(round(cy))

        # Check if centroid is in protection zone
        h, w = protection_zone.shape
        in_protection = False
        if 0 <= cy_int < h and 0 <= cx_int < w:
            in_protection = bool(protection_zone[cy_int, cx_int])

        candidate = dict(inst)
        candidate["in_protection_zone"] = in_protection

        # Compute safe area for this instance
        # (approximate: check how much of the instance's bbox area is in spray_safe)
        x0, y0, x1, y1 = inst["bbox"]
        x0 = max(0, x0)
        y0 = max(0, y0)
        x1 = min(w - 1, x1)
        y1 = min(h - 1, y1)

        if scale_um_per_px:
            candidate["centroid_um"] = (cx * scale_um_per_px, cy * scale_um_per_px)

        # TODO: 剂量计算（未定版，不实现）
        candidate["dosage"] = None
        candidate["dosage_note"] = "TODO: 剂量公式未定版"

        if in_protection:
            candidate["action"] = "excluded"
            candidate["exclusion_reason"] = "centroid in cured structure protection zone"
            excluded_candidates.append(candidate)
        else:
            candidate["action"] = "spray"
            spray_candidates.append(candidate)

    return {
        "safety_margin_px": safety_margin_px,
        "scale_um_per_px": scale_um_per_px,
        "total_uncured_instances": len(uncured_instances),
        "spray_candidates_count": len(spray_candidates),
        "excluded_candidates_count": len(excluded_candidates),
        "excluded_area_px": excluded_area_px,
        "excluded_area_um2": excluded_area_um2,
        "spray_candidates": spray_candidates,
        "excluded_candidates": excluded_candidates,
        "protection_zone": protection_zone,
        "spray_safe_mask": spray_safe,
    }
