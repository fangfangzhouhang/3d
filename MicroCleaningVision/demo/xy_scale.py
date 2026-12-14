"""Single authoritative XY step-to-millimetre conversion for demo, kiosk config, and webui."""

from __future__ import annotations

import math
from decimal import Decimal, ROUND_HALF_UP, localcontext


# 待实测标定——驱动现为 5000 脉冲/转，导程待 5000 步行程实测定案，标定后只改此处
STEPS_PER_MM = 320.0
Z_STEPS_PER_MM = 1000.0  # 5000 脉冲/转 ÷ 5 mm/转，Z 轴已定版

XY_GEAR_MM = (0.1, 0.5, 1.0, 5.0, 10.0, 20.0)
KNOB_XY_GEAR_MM = (0.1, 0.5, 1.0, 5.0)


def validate_steps_per_mm(value, name: str = "xy_steps_per_mm") -> float:
    """Validate an explicit steps-per-mm override as a finite positive number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} 必须是大于 0 的有限数值")
    return float(value)


def format_jog_distance(steps: int, steps_per_mm: float) -> str:
    """Keep exact two-place labels, retaining six significant digits for fine jogs."""
    mm = steps / steps_per_mm
    if not math.isfinite(mm):
        return "距离未知"
    simple = f"{mm:.2f}"
    if float(simple) == mm:
        return simple + " mm"
    value, unit = (mm * 1000, "μm") if abs(mm) < 1 else (mm, "mm")
    # Match the touchscreen's Number.toPrecision(6) at half-way values.
    with localcontext(prec=6, rounding=ROUND_HALF_UP):
        return f"{Decimal.from_float(value).normalize():f} {unit}"


def xy_steps_per_mm() -> float:
    """Return the active default XY steps/mm from this single source."""
    return validate_steps_per_mm(STEPS_PER_MM, "STEPS_PER_MM")


def scale_number(value: float) -> int | float:
    """Serialize integer-valued scales as int (e.g. 320) and fractional ones as float."""
    numeric = float(value)
    return int(numeric) if numeric.is_integer() else numeric


def resolve_xy_steps_per_mm(config: dict | None = None) -> float:
    """Resolve XY steps/mm from optional kiosk/scan overrides, falling back to STEPS_PER_MM."""
    if config is None:
        return xy_steps_per_mm()
    if not isinstance(config, dict):
        raise ValueError("配置必须是对象")
    top = config.get("xy_steps_per_mm")
    scan = config.get("scan")
    if scan is not None and not isinstance(scan, dict):
        raise ValueError("scan 必须为对象")
    scan_value = scan.get("xy_steps_per_mm") if isinstance(scan, dict) else None
    if top is not None and scan_value is not None:
        top_f = validate_steps_per_mm(top, "xy_steps_per_mm")
        scan_f = validate_steps_per_mm(scan_value, "scan.xy_steps_per_mm")
        if not math.isclose(top_f, scan_f, rel_tol=0.0, abs_tol=1e-9):
            raise ValueError("xy_steps_per_mm 与 scan.xy_steps_per_mm 不一致")
        return top_f
    if scan_value is not None:
        return validate_steps_per_mm(scan_value, "scan.xy_steps_per_mm")
    if top is not None:
        return validate_steps_per_mm(top, "xy_steps_per_mm")
    return xy_steps_per_mm()


def _format_mm_label(mm: float) -> str:
    return f"{int(mm)}" if float(mm).is_integer() else f"{mm:g}"


def xy_step_presets(
    steps_per_mm: float | None = None,
    mm_values: tuple[float, ...] = XY_GEAR_MM,
) -> tuple[int, ...]:
    """Compute XY discrete pulse presets from physical millimetre targets."""
    scale = xy_steps_per_mm() if steps_per_mm is None else validate_steps_per_mm(steps_per_mm)
    # Positive gear presets use the same half-up rule as webui/xy-scale.js.
    return tuple(max(1, math.floor(mm * scale + 0.5)) for mm in mm_values)


def xy_step_labels(
    steps_per_mm: float | None = None,
    mm_values: tuple[float, ...] = XY_GEAR_MM,
) -> tuple[str, ...]:
    """Build millimetre labels aligned to xy_step_presets for a given scale."""
    scale = xy_steps_per_mm() if steps_per_mm is None else validate_steps_per_mm(steps_per_mm)
    presets = xy_step_presets(scale, mm_values)
    labels: list[str] = []
    for mm, steps in zip(mm_values, presets):
        actual_mm = steps / scale
        shown_mm = mm if abs(actual_mm - mm) < 1e-3 else round(actual_mm, 2)
        labels.append(f"{_format_mm_label(shown_mm)} mm")
    return tuple(labels)


def xy_gear_specs(
    steps_per_mm: float | None = None,
    mm_values: tuple[float, ...] = XY_GEAR_MM,
) -> list[dict[str, object]]:
    """Return UI gear definitions ({value, mm, label, detail}) synced to the single source."""
    scale = xy_steps_per_mm() if steps_per_mm is None else validate_steps_per_mm(steps_per_mm)
    presets = xy_step_presets(scale, mm_values)
    labels = xy_step_labels(scale, mm_values)
    return [
        {
            "value": steps,
            "mm": mm,
            "label": label,
            "detail": f"{steps} 步",
        }
        for mm, steps, label in zip(mm_values, presets, labels)
    ]
