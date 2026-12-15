"""Local-first, bounded autofocus. The executor owns every movement and capture."""

from __future__ import annotations

from itertools import groupby
import math

import cv2
import numpy as np

from demo.autofocus import FocusSourceError, _numeric, _peak


_SIDE = 112
_SIGNATURE_BITS = 12 * 12
# One reproducible native sample per cell if a periodic pattern averages to zero.
_JITTER = np.random.default_rng(0).random((2, 12, 12))
_NATIVE_Y, _NATIVE_X = (np.indices((12, 12)) + _JITTER) / 12


def anchor_tiles(gray):
    """Choose off-grid detail only once. Every subsequent frame uses these exact pixels."""
    h, w = gray.shape
    if max(h, w) <= 5 * _SIDE or min(h, w) < _SIDE:
        return []
    preview = cv2.resize(gray, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
    gx = cv2.convertScaleAbs(cv2.Sobel(preview, cv2.CV_16S, 1, 0))
    gy = cv2.convertScaleAbs(cv2.Sobel(preview, cv2.CV_16S, 0, 1))
    d = _SIDE // 4
    energy = cv2.blur(cv2.add(gx, gy), (d, d))
    boxes = []
    for _ in range(4):
        _, peak, _, (x, y) = cv2.minMaxLoc(energy)
        if peak == 0:
            break
        boxes.append([max(0, min(w-_SIDE, 4*x-_SIDE//2)), max(0, min(h-_SIDE, 4*y-_SIDE//2))])
        energy[max(0, y-d):y+d+1, max(0, x-d):x+d+1] = 0
    return boxes


def _tiles(gray, boxes=()):
    """Keep native sampling. A 5x5 field includes the centre and all quadrants."""
    height, width = gray.shape
    side = _SIDE
    if height <= 5 * side and width <= 5 * side:
        yield gray
        return
    for i in range(5):
        for j in range(5):
            h, w = min(height // 5, side), min(width // 5, side)
            if min(h, w) < 3:
                # Elongated ROI. Keep one contiguous strip at each position.
                h, w = min(height, side), min(width, side)
            y, x = i * (height - h) // 4, j * (width - w) // 4
            yield gray[y:y+h, x:x+w]
    for x, y in boxes:
        yield gray[y:y+side, x:x+side]


def _gradient(tile):
    # Raw derivatives are bounded by 1020. Accumulate squared energy in double.
    return sum(cv2.norm(cv2.Sobel(tile, cv2.CV_32F, dx, dy), cv2.NORM_L2SQR)
               for dx, dy in ((1, 0), (0, 1))) / tile.size


def _structure(centered):
    """Keep sub-gray-level differences. Uniform tiles contribute no bits."""
    reduced = cv2.resize(centered, (12, 12), interpolation=cv2.INTER_AREA)
    if reduced.min() < 0 < reduced.max():
        return reduced > 0
    h, w = centered.shape
    native = centered[(_NATIVE_Y * h).astype(int), (_NATIVE_X * w).astype(int)]
    return native > 0


def _same_structure(a, b):
    """A constant code cannot confirm structure. Sparse bits earn less tolerance."""
    if len(a) != len(b):
        return False
    def informative_bits(code):
        total = 0
        for i in range(0, len(code), _SIGNATURE_BITS // 4):
            ones = int(code[i:i + _SIGNATURE_BITS // 4], 16).bit_count()
            total += min(ones, _SIGNATURE_BITS - ones)
        return total
    shared = min(informative_bits(a), informative_bits(b))
    # The old 25% limit still applies for a balanced pattern. For sparse
    # subjects compare against minority bits, never the empty background.
    return shared > 0 and (int(a, 16) ^ int(b, 16)).bit_count() <= shared / 2


def measure(gray, config, boxes=()):
    """Cross-check raw contrast with a lightly smoothed gradient at the same Z."""
    raw, smooth, signs = [], [], []
    views = list(_tiles(gray, boxes))
    if len(views) > 1:
        # An initially defocused specimen can be invisible to the origin detector.
        # This fixed full-field layer sees it again when a distant Z becomes sharp.
        h, w = gray.shape
        views.append(cv2.resize(gray, (max(1, w//4), max(1, h//4)), interpolation=cv2.INTER_AREA))
    for tile in views:
        if config.score_method == "tenengrad":
            raw.append(_gradient(tile))
        else:
            raw.append(float(cv2.meanStdDev(cv2.Laplacian(tile, cv2.CV_16S))[1][0, 0]) ** 2)
        native = tile.astype(np.float32)
        smooth.append(_gradient(cv2.GaussianBlur(native, (3, 3), 0)))
        native -= cv2.mean(tile)[0]
        signs.append(_structure(native))
    return dict(score=sum(raw) / len(raw), support=sum(smooth) / len(smooth),
                signature=np.packbits(signs).tobytes().hex())


def _ordered(rows):
    return sorted(rows, key=lambda r: r["z_um"])


def _peak_on(rows, config, metric="score"):
    if metric != "score":
        rows = [dict(z_um=r["z_um"], score=r[metric]) for r in rows]
    return _peak(_ordered(rows), config)


def _spread(rows):
    values = [r["score"] for r in rows]
    return 1 - min(values) / max(values) if max(values) else 0.


def _best(rows, anchor):
    return max(rows, key=lambda r: (r["score"], -abs(r["z_um"] - anchor)))


def _window(run, center, radius, pitch):
    lo = max(run.lower, center - radius)
    hi = min(run.upper, center + radius)
    return run._points(lo, hi, pitch)


def _available(run, target):
    """Check the full take-up and approach, including recovery, before starting either."""
    start = min(run.upper, max(run.lower, target - run.sign * run.config.takeup_um))
    return abs(run.position - start) + abs(start - target) <= run.config.max_travel_um - run.report["travel_um"]


class _Budget(Exception):
    """A future *optional* sweep would consume our reserve. No I/O failed."""


def _line(run, rows, nominal, pitch, phase, action=None):
    """One monotone pass, sharing both sample and travel limits across all passes."""
    config = run.config
    positions = []
    for z in sorted(nominal, reverse=run.sign < 0):
        if not run.lower <= z <= run.upper:
            continue
        z = run.quantize(z, sample_step=pitch)
        if run.sign * (z - run.origin) < -config.search_half_window_um + config.takeup_um - run.tolerance:
            continue
        if any(abs(r["z_um"] - z) <= run.tolerance for r in rows):
            continue
        if positions and run.sign * (z - positions[-1]) <= run.tolerance:
            raise FocusSourceError("insufficient_z_resolution")
        positions.append(z)
    if not positions:
        return
    start = run.quantize(min(run.upper, max(run.lower, positions[0] - run.sign * config.takeup_um)))
    if run.sign * (positions[0] - start) <= run.tolerance:
        positions.pop(0)  # Outside take-up is forbidden. Never sample the hard stop.
        if not positions:
            return
    if len(rows) + len(positions) > config.max_samples_per_phase:
        raise FocusSourceError("sample_count_limit")
    if run.sign * (positions[0] - run.position) >= config.takeup_um:
        start = run.position
    sweep = abs(run.position - start) + abs(start - positions[-1])
    reserve = abs(positions[-1] - run.origin) + 2 * config.takeup_um
    if run.report["travel_um"] + sweep + reserve > config.max_travel_um:
        raise _Budget
    run.reposition(start, phase + "_setup", positions)
    prior_count = len(rows)
    for z in positions:
        run.move(z, phase)
        rows.append(run.sample(phase, action=action))
        if action == "reverse" and len(rows) - prior_count >= 3:
            # Stop crossing a resolved peak. Two lower scores provide
            # persistence against a single bad capture. Never extend a fall.
            best = max(r["score"] for r in rows[prior_count:])
            if (best > 0 and max(r["score"] for r in rows[-2:]) < best * (1 - config.min_fine_prominence)):
                run.total = run.segment
                run.publish()
                break


def _coarse(run, rows):
    c = run.config
    step = c.coarse_step_um
    radius = min(c.search_half_window_um, 2 * step)
    _line(run, rows, _window(run, run.origin, radius, step), step, "coarse")
    if len(rows) < 3:
        raise FocusSourceError("insufficient_z_resolution")
    selected, _, prom, reason = _peak_on(rows, c)
    if selected is not None and prom >= c.min_coarse_prominence:
        return
    if reason == "multiple_competing_peaks":
        return

    # An almost flat local grid can hide a peak exactly between two probes.
    # Fill the gaps before expanding. The anchor was captured before any motion.
    if _spread(rows) < c.min_fine_prominence:
        pitch = max(c.min_step_um, min(c.fine_step_um, step / 2))
        _line(run, rows, _window(run, run.origin, radius, pitch), pitch, "coarse", "refine")
        if _peak_on(rows, c)[2] >= c.min_coarse_prominence:
            return

    half = c.search_half_window_um
    if _spread(rows) < c.min_fine_prominence:
        # No direction stands out. Probe sparse outer shoulders inside the original
        # window, then interleave the best neighbourhood. Never accept a sparse hit.
        stride = min(2 * step, c.max_move_um)
        count = math.ceil((half-radius) / stride)
        if count > c.max_samples_per_phase:
            raise FocusSourceError("sample_count_limit")
        for side in (-run.sign, run.sign):
            edge = half - (c.takeup_um if side == -run.sign else 0)
            points = [run.origin + side * min(edge, radius + i * stride)
                      for i in range(1, count+1)]
            _line(run, rows, list(dict.fromkeys(points)), stride, "coarse", "reverse")
            if _spread(rows) >= c.min_fine_prominence:
                break
        if _spread(rows) >= c.min_fine_prominence:
            best = _best(rows, run.origin)["z_um"]
            _line(run, rows, _window(run, best, stride, step), step, "coarse", "refine")
        return

    # Complete only missing shoulders. Stop extending as soon as a peak has
    # two sufficiently low flanks. Each extra pass spans at most two pitches.
    while radius < half:
        z, best, prom, reason = _peak_on(rows, c)
        if reason == "multiple_competing_peaks" or (z is not None and prom >= c.min_coarse_prominence):
            break
        levels = _ordered(rows)
        sides = [side for side, end in ((-1, levels[0]), (1, levels[-1]))
                 if end["score"] > best * (1 - c.min_coarse_prominence)]
        if not sides:
            break
        new_radius = min(half, radius + 2 * step)
        count = len(rows)
        for side in sides:
            distances = (min(new_radius, radius + step), new_radius)
            points = {run.origin + side * d for d in distances}
            _line(run, rows, points, step, "coarse", "reverse")
        if len(rows) == count:
            break
        radius = new_radius


def _fine_center(coarse, c, start):
    center, best, _, _ = _peak_on(coarse, c)
    band = [r["z_um"] for r in coarse if r["score"] >= c.peak_band_fraction * best]
    # The full 97% band determines the centre of broad peaks, not a single noisy maximum.
    if center is not None:
        return (max(band) + min(band)) / 2
    return _best(coarse, start)["z_um"]


def _fine_points(run, center):
    c = run.config
    radius = min(c.fine_half_window_um, c.coarse_step_um)
    dense = _window(run, center, radius, c.min_step_um)
    shoulders = _window(run, center, c.fine_half_window_um, c.fine_step_um)
    return dense + [z for z in shoulders if abs(z - center) > radius + run.tolerance]


def _judge(coarse, fine, anchor, c):
    """Return the measured winner, both-flank confidence, and a veto if any."""
    coarse_z, coarse_max, _, coarse_reason = _peak_on(coarse, c)
    z, peak, prom, reason = _peak_on(fine, c)
    if reason or prom < c.min_fine_prominence:
        return None, peak, prom, "fine_" + (reason or "relative_prominence")
    if coarse_reason == "multiple_competing_peaks":
        return None, peak, 0., "coarse_" + coarse_reason
    # A much sharper, newly sampled interstice may supply the missing central point.
    # Keep all measured flanks and the *same* prominence and competition tests.
    combined = {r["z_um"]: r for r in coarse + fine}
    joint, _, joint_prom, why = _peak_on(list(combined.values()), c)
    if why or joint_prom < c.min_coarse_prominence:
        return None, peak, joint_prom, "coarse_" + (why or "relative_prominence")
    if (abs(z - joint) > c.fine_step_um or
            (coarse_z is not None and abs(z - coarse_z) > c.coarse_step_um)
            or peak < c.min_final_score_fraction * max(coarse_max, anchor["score"])):
        return None, peak, 0., "fine_inconsistent_peak"
    # Smoothing broadens the witness plateau. The outer measured shoulders
    # remain part of that test even if they lie beyond the dense fine line.
    witness, _, contrast, veto = _peak_on(list(combined.values()), c, "support")
    if veto or contrast < c.min_fine_prominence or abs(witness - z) > c.fine_step_um:
        return None, peak, 0., "coarse_unstable_texture"
    # A scalar exposure/contrast change multiplies both energies by the same
    # factor. Require a relative gain in high frequencies on both sides as well.
    winner = next(row for row in fine if row["z_um"] == z)
    ratio = winner["score"] / winner["support"] if winner["support"] else 0.
    for side in (-1, 1):
        flank = [r for r in combined.values() if side * (r["z_um"] - z) > 0
                 and r["support"] > 0 and r["score"] > .01 * peak]
        if not any(r["score"] / r["support"] < .99 * ratio for r in flank):
            return None, peak, 0., "coarse_unstable_texture"
    return z, peak, min(joint_prom, prom, contrast), None


def _verify(rows, winner, peak, c):
    for row in rows:
        if row["score"] < c.min_final_score_fraction * peak:
            return "final_score_drop"
        if not _same_structure(row["signature"], winner["signature"]):
            return "final_score_unstable"
        for key in ("score", "support"):
            a, b = row[key], winner[key]
            if min(a, b) <= 0 or min(a, b) < c.min_final_score_fraction * max(a, b):
                return "final_score_unstable"
    return None


def _recover(run, reason, anchor, candidate=None):
    """Optical refusal only. An executor exception leaves immediately, with no retry."""
    run.check_running()
    report, config = run.report, run.config
    report.update(status="low_confidence", reason=reason)
    goal = candidate if candidate is not None and _available(run, candidate["z_um"]) else anchor
    z = goal["z_um"]
    if abs(run.position - z) > run.tolerance:
        if not _available(run, z):
            report["recovery_skip"] = "total_travel_limit"
            return
        run.final_approach(z)
    final = run.sample("recovery", action="recover")
    run.check_running()
    report.update(recovery_z_um=final["z_um"], recovery_target="origin" if goal is anchor else "candidate",
                  recovery_verified=_verify([final], goal, goal["score"], config) is None)


def search(run):
    c, report = run.config, run.report
    report.update(recovery_z_um=None, recovery_target=None, recovery_verified=False)
    run.stage = "coarse"
    anchor = run.sample("origin")
    coarse, fine = [], []
    try:
        _coarse(run, coarse)
        _, best, prom, reason = _peak_on(coarse, c)
        report.update(peak_score=best, confidence=prom)
        if reason == "multiple_competing_peaks" or _spread(coarse) < c.min_fine_prominence:
            return _recover(run, "coarse_" + (reason or "relative_prominence"), anchor)
        center = run.quantize(_fine_center(coarse, c, run.origin))
        _line(run, fine, _fine_points(run, center), c.min_step_um, "fine", "refine")
        if len(fine) < 3:
            raise FocusSourceError("insufficient_z_resolution")
        z, peak, confidence, reason = _judge(coarse, fine, anchor, c)
        report.update(peak_score=peak, confidence=confidence)
        if reason:
            candidate = None
            if reason in ("coarse_peak_at_sweep_edge", "coarse_relative_prominence", "fine_relative_prominence",
                          "fine_peak_at_sweep_edge"):
                near, repeated = _best(fine, run.origin), _best(coarse, run.origin)
                if (run.lower + c.takeup_um < near["z_um"] < run.upper - c.takeup_um
                        and abs(near["z_um"] - repeated["z_um"]) <= c.coarse_step_um
                        and all(any(side * (r["z_um"] - near["z_um"]) > 0 and r["score"] < near["score"]
                                    for r in coarse + fine) for side in (-1, 1))
                        and all(min(near[k], repeated[k]) * (1 - c.min_fine_prominence) > anchor[k]
                                for k in ("score", "support"))):
                    candidate = near
            return _recover(run, reason, anchor, candidate)
        if not _available(run, z):
            raise _Budget
    except _Budget:
        return _recover(run, "total_travel_limit", anchor)

    winner = next(row for row in fine if row["z_um"] == z)
    final = run.final_approach(z)
    checks = [run.sample("verify", action="verify") for _ in range(2)]
    run.check_running()
    reason = _verify(checks, winner, peak, c)
    if reason:
        return _recover(run, reason, anchor)
    report.update(status="focused", z_focus_um=final)


def validate(report, requested, config):
    """Re-score the decision from measured planes, not an asserted success flag."""
    samples, moves = report["samples"], report["moves"]
    phases = [(phase, list(rows)) for phase, rows in groupby(samples, key=lambda r: r.get("phase"))]
    if [phase for phase, _ in phases] != ["origin", "coarse", "fine", "verify"]:
        raise ValueError("invalid robust focus phases")
    (anchor,), coarse, fine, checks = (rows for _, rows in phases)
    start = report.get("start_z_um")
    shape, boxes = report.get("roi_shape"), report.get("anchor_tiles")
    if (not isinstance(shape, list) or len(shape) != 2 or any(type(d) is not int or d <= 0 for d in shape)
            or not isinstance(boxes, list) or len(boxes) > 4
            or any(not isinstance(box, list) or len(box) != 2
                   or any(type(x) is not int or not 0 <= x <= d - _SIDE
                          for x, d in zip(box, reversed(shape))) for box in boxes)):
        raise ValueError("invalid robust focus regions")
    n_tiles = 1 if max(shape) <= 5 * _SIDE else 26 + len(boxes)
    half = config.search_half_window_um
    if (not _numeric(start) or start != anchor["z_um"] or anchor.get("move_index") != 0
            or report.get("search_window_um") != [start - half, start + half] or len(checks) != 2
            or any(not 3 <= len(rows) <= config.max_samples_per_phase for rows in (coarse, fine))
            or any(not _numeric(row.get("support")) or row["support"] < 0
                   or not isinstance(row.get("signature"), str) or len(row["signature"]) != 36 * n_tiles
                   or any(ch not in "0123456789abcdef" for ch in row["signature"])
                   for row in samples)):
        raise ValueError("missing focus observations")
    prior, travel = start, 0.
    sign = 1 if config.approach_direction == "up" else -1
    for move in moves:
        if (not isinstance(move, dict) or not _numeric(move.get("z_um"))
                or move.get("phase") not in ("coarse_setup", "coarse", "fine_setup", "fine",
                                              "focus_setup", "focus_approach")
                or not _numeric(move.get("requested_z_um")) or move.get("from_z_um") != prior
                or abs(move["requested_z_um"] - move["z_um"]) > config.readback_tolerance_um
                or abs(move["z_um"] - prior) > config.max_move_um
                or abs(move["z_um"] - start) > config.search_half_window_um):
            raise ValueError("inconsistent robust movement")
        travel += abs(move["z_um"] - prior)
        prior = move["z_um"]
    if report.get("travel_um") != travel or travel > config.max_travel_um:
        raise ValueError("invalid robust travel")
    observations = [(i, m["z_um"], m["phase"]) for i, m in enumerate(moves, 1)
                    if m.get("phase") in ("coarse", "fine")]
    if (observations != [(r.get("move_index"), r["z_um"], r["phase"]) for r in coarse + fine]
            or any(sign * (m["z_um"] - m["from_z_um"]) <= 0 for m in moves
                   if m.get("phase") in ("coarse", "fine", "focus_approach"))
            or any(r.get("move_index") != len(moves) or r["z_um"] != prior for r in checks)):
        raise ValueError("invalid robust observation sequence")
    z, peak, confidence, why = _judge(coarse, fine, anchor, config)
    if why or z != requested or peak != report["peak_score"] or confidence != report.get("confidence"):
        raise ValueError("unconfirmed robust focus")
    winner = next(r for r in fine if r["z_um"] == z)
    if _verify(checks, winner, peak, config):
        raise ValueError("invalid final robust observations")
