"""Offline development recheck. Inputs are aligned 8-bit monochrome frames.

The caller supplies one non-overlapping box per reviewed cluster. The trial
contrast model treats dark material as residual and bright features as cured
structure. Only the latter is compared with the independent gold specimen.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

from .verification import removal_fraction

PASS_PERCENT = 90


@dataclass(frozen=True)
class RecheckPolicy:
    residual_max: int = 65
    structure_min: int = 180
    min_structure_pixels: int = 8
    min_structure_iou: float = .95
    min_residual_overlap: float = .95
    max_background_mae: float = 15.0

    def __post_init__(self):
        if (any(type(n) is not int for n in
                (self.residual_max, self.structure_min, self.min_structure_pixels))
                or not 0 <= self.residual_max < self.structure_min <= 255
                or self.min_structure_pixels < 1
                or any(type(v) not in (int, float) or not isfinite(v)
                       for v in (self.min_structure_iou, self.max_background_mae, self.min_residual_overlap))
                or not 0 < self.min_residual_overlap <= 1
                or not 0 < self.min_structure_iou <= 1 or not 0 <= self.max_background_mae < 255):
            raise ValueError("invalid contrast or quality limits")


def grayscale(image):
    """Copy integer rows into immutable bytes. Reject implicit dtype rescaling."""
    if image is None:
        return None
    try:
        view = memoryview(image)
    except TypeError:
        view = None
    if view is not None:
        if view.ndim != 2 or view.format != "B" or min(view.shape) < 1:
            raise ValueError("expected a two-dimensional uint8 buffer")
        width = view.shape[1]
        raw = view.tobytes()
        return tuple(raw[i:i+width] for i in range(0, len(raw), width))
    rows = []
    for row in image:
        if isinstance(row, bytes):
            rows.append(row)
        else:
            values = list(row)
            if any(type(n) is not int or not 0 <= n <= 255 for n in values):
                raise ValueError("expected unsigned 8-bit grayscale")
            rows.append(bytes(values))
    if not rows or not rows[0] or any(len(row) != len(rows[0]) for row in rows):
        raise ValueError("invalid grayscale dimensions")
    return tuple(rows)


def _boxes(targets, width, height):
    if not targets:
        raise ValueError("no reviewed clusters")
    accepted = []
    for name, box in targets.items():
        if not isinstance(name, str) or not name.strip() or len(box) != 4:
            raise ValueError("invalid cluster")
        x, y, w, h = box
        if (any(type(n) is not int for n in box) or min(w, h) < 3 or min(x, y) < 0
                or x + w > width or y + h > height):
            raise ValueError("invalid cluster bounds")
        if any(x < r and l < x + w and y < b and t < y + h for l, t, r, b in accepted):
            raise ValueError("overlapping clusters")
        accepted.append((x, y, x+w, y+h))


def _crop(image, box):
    x, y, w, h = box
    return b"".join(row[x:x+w] for row in image[y:y+h])


def _structure_iou(reference, candidate, limit):
    union = hits = 0
    for a, b in zip(reference, candidate):
        union += a >= limit or b >= limit
        hits += a >= limit and b >= limit
    return hits / union if union else None


def _correct_light(pre, post, ref, low, high):
    """Subtract the median paired background change. Keep the original for QA."""
    # A histogram bounds memory even for a full-resolution ROI. Use pixels
    # clear in both pre and gold so the material itself cannot set the offset.
    histogram = [0] * 511
    for a, b, c in zip(pre, post, ref):
        if low < a < high and low < c < high:
            histogram[b - a + 255] += 1
    count = sum(histogram)
    if not count:
        return post
    cumulative = 0
    for i, frequency in enumerate(histogram):
        cumulative += frequency
        if cumulative > count // 2:
            shift = i - 255
            return post.translate(bytes(max(0, min(255, p - shift)) for p in range(256)))


def _components(mask, width):
    """Count 4-connected islands. Pad to prevent crossing a row boundary."""
    stride = width + 2
    cells = bytearray(stride * (len(mask) // width + 2))
    for y, start in enumerate(range(0, len(mask), width), 1):
        at = y * stride + 1
        cells[at:at + width] = mask[start:start + width]
    count = 0
    seed = cells.find(1)
    while seed >= 0:
        count += 1
        stack = [seed]
        cells[seed] = 0
        while stack:
            at = stack.pop()
            for nxt in (at - stride, at + stride, at - 1, at + 1):
                if cells[nxt]:
                    cells[nxt] = 0
                    stack.append(nxt)
        seed = cells.find(1, seed + 1)
    return count


def _preserves_structure(ref, pixels, width, limit):
    # Also inspect the shared core. A split on one strip and a bridge
    # between two others could leave the total component count unchanged.
    mask = bytes(int(p >= limit) for p in range(256))
    original = ref.translate(mask)
    current = pixels.translate(mask)
    if current == original:
        return True
    shared = bytes(a & b for a, b in zip(original, current))
    return _components(original, width) == _components(current, width) == _components(shared, width)


def _cluster(name, box, before, after, gold, policy, issues):
    errors = list(issues)
    threshold = policy.residual_max
    bright = policy.structure_min
    pre = _crop(before, box)
    post = _crop(after, box) if after else None
    ref = _crop(gold, box) if gold else None
    raw_post = post
    if post and ref:
        post = _correct_light(pre, post, ref, threshold, bright)
    n = sum(v <= threshold for v in pre)
    m = sum(v <= threshold for v in post) if post else None
    if not n:
        errors.append("empty_baseline")
    if m == 0:
        errors.append("empty_post")
    w = box[2]
    for pixels in (pre, post):
        if pixels and min(pixels[:w] + pixels[-w:] + pixels[::w] + pixels[w-1::w]) <= threshold:
            errors.append("clipped_cluster")
            break

    before_iou = after_iou = background_mae = None
    gold_passed = None
    if ref and post:
        if (sum(v >= bright for v in ref) < policy.min_structure_pixels
                or min(ref) <= threshold):
            errors.append("invalid_gold")
        else:
            before_iou = _structure_iou(ref, pre, bright)
            after_iou = _structure_iou(ref, post, bright)
            if (before_iou < policy.min_structure_iou
                    or not _preserves_structure(ref, pre, w, bright)):
                errors.append("baseline_structure_mismatch")
            gold_passed = (after_iou >= policy.min_structure_iou
                           and _preserves_structure(ref, post, w, bright))
            if not gold_passed:
                errors.append("gold_structure_mismatch")
        # Compare the background that was clear in the original image.
        total = count = 0
        for a, b, c in zip(pre, raw_post, ref):
            if threshold < a < bright and threshold < c < bright:
                total += max(abs(a - c), abs(b - c))
                count += 1
        background_mae = total / count if count else None
        if background_mae is None or background_mae > policy.max_background_mae:
            errors.append("background_changed")
        # A local reflection can push a dark pixel above the cut without
        # restoring the clear substrate. Withhold a pass if those ambiguous
        # pixels can change the area decision. Do not count them as cleared.
        if n and m and 100 * (n - m) >= PASS_PERCENT * n:
            uncertain = sum(a <= threshold < b and c - b > policy.max_background_mae
                            for a, b, c in zip(pre, post, ref) if c < bright)
            if 100 * (n - m - uncertain) < PASS_PERCENT * n:
                errors.append("uncertain_clearance")

    overlap = None
    if n and m:
        common = sum(a <= threshold and b <= threshold for a, b in zip(pre, post))
        overlap = common / min(n, m)
        if overlap < policy.min_residual_overlap:
            errors.append("residual_displaced")

    # Compare exact counts at the inclusive 90% line, never a rounded display.
    unreliable = {"uncertain_clearance", "residual_displaced", "unconfirmed_comparability", "clipped_cluster",
                  "background_changed", "baseline_structure_mismatch"}
    rate = removal_fraction(n, m) if n and m and unreliable.isdisjoint(errors) else None
    area_passed = 100 * (n - m) >= PASS_PERCENT * n if rate is not None else None
    decision = "review" if errors else ("pass" if area_passed else "respray_then_recheck")
    return dict(target_id=name, roi_xywh=list(box), before_px=n, after_px=m,
                removal_rate=rate, area_passed=area_passed, gold_passed=gold_passed,
                structure_iou_before=before_iou, structure_iou_after=after_iou,
                background_mae=background_mae, residual_overlap=overlap,
                decision=decision, reasons=errors)


def recheck(before, after, gold, targets, *, comparable=False, policy=RecheckPolicy()):
    """Return one result per ID. No hardware calls or permission to actuate.

    Areas are relative to the original before image, including after a retry.
    Comparable means the caller established co-registration and image quality.
    """
    before, after, gold = map(grayscale, (before, after, gold))
    if before is None:
        raise ValueError("missing original frame")
    size = len(before[0]), len(before)
    _boxes(targets, *size)
    if any((len(im[0]), len(im)) != size for im in (after, gold) if im):
        raise ValueError("frame dimensions differ")
    issues = []
    if comparable is not True:
        issues.append("unconfirmed_comparability")
    if after is None:
        issues.append("missing_post")
    if gold is None:
        issues.append("missing_gold")
    return [_cluster(key, targets[key], before, after, gold, policy, issues)
            for key in sorted(targets)]
