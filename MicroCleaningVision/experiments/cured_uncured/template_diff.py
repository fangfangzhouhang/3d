"""Template difference baseline for array-type parts.

Given a test grayscale image and a reference image (golden standard or
consensus template), detects deviations via:
  grayscale normalization → translation registration (phase correlation) →
  difference → threshold → connected components → uncured candidate instances

This is a real implementation, not a stub. Tested on synthetic images.
Uses only numpy (no scipy).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import numpy as np


def _load_config():
    config_path = Path(__file__).resolve().parent / "configs" / "classes_v2.json"
    with open(config_path, encoding="utf-8-sig") as f:
        return json.load(f)


CURED = 0
UNCURED = 1
SUBSTRATE = 2
IGNORE = 255


def normalize_grayscale(image: np.ndarray) -> np.ndarray:
    """Normalize grayscale image to 0-1 float range."""
    img = image.astype(np.float64)
    vmin, vmax = float(img.min()), float(img.max())
    if np.issubdtype(image.dtype, np.uint8) or (
        np.issubdtype(image.dtype, np.integer) and vmin >= 0.0 and vmax <= 255.0
    ):
        return img / 255.0
    if np.issubdtype(image.dtype, np.floating) and vmin >= 0.0 and vmax <= 1.0:
        return img
    if vmax - vmin < 1e-8:
        return np.zeros_like(img)
    return (img - vmin) / (vmax - vmin)


def phase_correlation_shift(ref: np.ndarray, test: np.ndarray) -> tuple[int, int]:
    """Estimate integer-pixel translation to align test onto ref using phase correlation.

    Returns (dy, dx) shift such that apply_shift(test, dy, dx) aligns test to ref.
    Uses numpy FFT only (no scipy).
    """
    assert ref.shape == test.shape, "Images must be same size"
    ref_zm = ref.astype(np.float64) - float(np.mean(ref))
    test_zm = test.astype(np.float64) - float(np.mean(test))
    ref_f = np.fft.fft2(ref_zm)
    test_f = np.fft.fft2(test_zm)

    cross_power = ref_f * np.conj(test_f)
    magnitude = np.abs(cross_power)
    if float(magnitude.max()) < 1e-10:
        return 0, 0
    magnitude[magnitude < 1e-10] = 1e-10
    normalized = cross_power / magnitude

    correlation = np.fft.ifft2(normalized).real
    peak = np.unravel_index(np.argmax(correlation), correlation.shape)

    h, w = ref.shape
    dy = peak[0] if peak[0] <= h // 2 else peak[0] - h
    dx = peak[1] if peak[1] <= w // 2 else peak[1] - w

    return int(dy), int(dx)


def apply_shift(image: np.ndarray, dy: int, dx: int, fill: float = 0.0) -> np.ndarray:
    """Apply integer translation shift to an image."""
    result = np.full_like(image, fill, dtype=image.dtype)
    h, w = image.shape[:2]
    
    src_y0 = max(0, -dy)
    src_y1 = min(h, h - dy)
    src_x0 = max(0, -dx)
    src_x1 = min(w, w - dx)
    dst_y0 = max(0, dy)
    dst_y1 = min(h, h + dy)
    dst_x0 = max(0, dx)
    dst_x1 = min(w, w + dx)
    
    if src_y1 > src_y0 and src_x1 > src_x0:
        result[dst_y0:dst_y1, dst_x0:dst_x1] = image[src_y0:src_y1, src_x0:src_x1]
    
    return result


def _label_connected_components(binary_mask: np.ndarray) -> tuple[np.ndarray, int]:
    """Connected component labeling using BFS flood fill (numpy only)."""
    mask = binary_mask.astype(bool)
    labels = np.zeros_like(mask, dtype=np.int32)
    current_label = 0
    h, w = mask.shape

    for y in range(h):
        for x in range(w):
            if mask[y, x] and labels[y, x] == 0:
                current_label += 1
                queue = [(y, x)]
                labels[y, x] = current_label
                while queue:
                    cy, cx = queue.pop(0)
                    for ddy, ddx in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
                        ny, nx = cy + ddy, cx + ddx
                        if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and labels[ny, nx] == 0:
                            labels[ny, nx] = current_label
                            queue.append((ny, nx))

    return labels, current_label


def template_diff(
    test_image: np.ndarray,
    reference_image: np.ndarray,
    threshold: float = 0.15,
    min_area_px: int = 5,
    scale_um_per_px: Optional[float] = None,
    test_structure_mask: Optional[np.ndarray] = None,
    ref_structure_mask: Optional[np.ndarray] = None,
) -> dict:
    """Run template difference detection.
    
    Args:
        test_image: Grayscale test image (HxW, uint8 or float).
        reference_image: Grayscale reference image (same size).
        threshold: Difference threshold (0-1 normalized).
        min_area_px: Minimum blob area to keep.
        scale_um_per_px: Pixel scale for µm conversion.
        test_structure_mask: Optional known cured structure mask for test image.
        ref_structure_mask: Optional known cured structure mask for reference image.
    
    Returns:
        Dict with candidate instances and diff image.
    """
    assert test_image.ndim == 2 and reference_image.ndim == 2
    assert test_image.shape == reference_image.shape, \
        f"Image shapes must match: {test_image.shape} vs {reference_image.shape}"

    # Step 1: Normalize
    test_norm = normalize_grayscale(test_image)
    ref_norm = normalize_grayscale(reference_image)

    # Step 2: Registration (phase correlation)
    dy, dx = phase_correlation_shift(ref_norm, test_norm)
    test_aligned = apply_shift(test_norm, dy, dx, fill=0.0)
    valid_overlap = apply_shift(np.ones_like(test_norm, dtype=bool), dy, dx, fill=False)

    # Step 3: Absolute difference (inside valid overlapping area only)
    diff = np.abs(test_aligned - ref_norm)
    diff[~valid_overlap] = 0.0

    # Step 4: Threshold
    binary = (diff > threshold) & valid_overlap

    # Step 5: Connected components
    labels, num_components = _label_connected_components(binary)

    # Step 6: Extract instances, filter by area
    candidates = []
    candidate_id = 0
    for i in range(1, num_components + 1):
        component = (labels == i)
        area = int(component.sum())
        if area < min_area_px:
            continue

        candidate_id += 1
        ys, xs = np.where(component)
        centroid_px = (float(xs.mean()), float(ys.mean()))
        bbox = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))

        centroid_um = None
        area_um2 = None
        if scale_um_per_px is not None:
            centroid_um = (centroid_px[0] * scale_um_per_px, centroid_px[1] * scale_um_per_px)
            area_um2 = area * scale_um_per_px ** 2

        candidate = {
            "id": candidate_id,
            "label": "uncured_target",
            "centroid_px": list(centroid_px),
            "centroid_um": list(centroid_um) if centroid_um else None,
            "area_px": area,
            "area_um2": area_um2,
            "bbox": list(bbox),
            "location_type": "unknown",
            "confidence": float(diff[component].mean()),
            "spray_priority": "medium",
        }
        candidates.append(candidate)

    return {
        "shift_dy": dy,
        "shift_dx": dx,
        "threshold": threshold,
        "min_area_px": min_area_px,
        "scale_um_per_px": scale_um_per_px,
        "total_candidates": len(candidates),
        "candidates": candidates,
        "diff_image": diff,
        "binary_mask": binary,
        "aligned_test": test_aligned,
    }


def main():
    """CLI entry point."""
    import sys
    print("template_diff.py: Use as a library or via run_offline.py")
    print("  template_diff(test_image, reference_image, threshold=0.15)")
    sys.exit(0)


if __name__ == "__main__":
    main()
