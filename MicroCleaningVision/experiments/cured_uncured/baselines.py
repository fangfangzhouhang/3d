"""Baseline interfaces for cured_uncured experiment.

Three baseline approaches with unified interface:
- template_diff: Real implementation (see template_diff.py)
- patchcore_anomaly: TODO (waiting for golden standard parts)
- dino_seg: TODO (waiting for new-caliber annotated data)
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from .template_diff import template_diff as _template_diff_impl


class BaselineResult:
    """Unified output from any baseline."""
    __slots__ = (
        "cured_structure_mask", "uncured_instances", "ignore_mask",
        "semantic_mask", "metadata",
    )

    def __init__(
        self,
        cured_structure_mask: Optional[np.ndarray],
        uncured_instances: list[dict],
        ignore_mask: Optional[np.ndarray],
        semantic_mask: Optional[np.ndarray],
        metadata: dict,
    ):
        self.cured_structure_mask = cured_structure_mask
        self.uncured_instances = uncured_instances
        self.ignore_mask = ignore_mask
        self.semantic_mask = semantic_mask
        self.metadata = metadata


def baseline_template_diff(
    image: np.ndarray,
    reference_image: np.ndarray,
    threshold: float = 0.15,
    min_area_px: int = 5,
    scale_um_per_px: Optional[float] = None,
    structure_mask: Optional[np.ndarray] = None,
    ref_structure_mask: Optional[np.ndarray] = None,
) -> BaselineResult:
    """Template difference baseline — real implementation.
    
    Uses phase-correlation registration + grayscale difference + thresholding.
    """
    result = _template_diff_impl(
        test_image=image,
        reference_image=reference_image,
        threshold=threshold,
        min_area_px=min_area_px,
        scale_um_per_px=scale_um_per_px,
        test_structure_mask=structure_mask,
        ref_structure_mask=ref_structure_mask,
    )

    return BaselineResult(
        cured_structure_mask=structure_mask,
        uncured_instances=result["candidates"],
        ignore_mask=None,
        semantic_mask=None,
        metadata={
            "baseline": "template_diff",
            "shift": (result["shift_dy"], result["shift_dx"]),
            "threshold": threshold,
            "total_candidates": result["total_candidates"],
        },
    )


def baseline_patchcore_anomaly(
    image: np.ndarray,
    golden_references: list[np.ndarray],
    **kwargs,
) -> BaselineResult:
    """PatchCore anomaly detection baseline — TODO.
    
    等待金标准组到位后实现。
    需要一组同设计合格件作为正常参考集。
    """
    raise NotImplementedError(
        "PatchCore 基准尚未实现：等待金标准参考图组到位。"
        "该基准需要一组经确认显影干净的合格件作为正常分布参考。"
    )


def baseline_dino_seg(
    image: np.ndarray,
    **kwargs,
) -> BaselineResult:
    """DINOv2 segmentation baseline — TODO.
    
    等待新口径标注数据到位后实现。
    探针阶段实测 DINOv2 特征中心距离比 1.90，
    但三类可分性未证实，只能算微调骨干候选。
    """
    raise NotImplementedError(
        "DINOv2 分割基准尚未实现：等待新口径（v2）标注数据到位。"
        "探针阶段实测特征中心距离比 1.90，三类可分性未证实。"
    )
