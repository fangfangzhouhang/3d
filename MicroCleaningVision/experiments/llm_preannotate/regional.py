"""Multiscale local proposals for a human reviewer. No class truth or reference plate."""
from __future__ import annotations

import base64
import io
import math
import numpy as np
from PIL import Image


def _mean(field, radius):
    # Constant-time per pixel, with a non-replicated window at the field edge.
    h, w = field.shape
    y, x = np.arange(h), np.arange(w)
    top, bot = np.maximum(0, y - radius)[:, None], np.minimum(h, y + radius + 1)[:, None]
    left, right = np.maximum(0, x - radius), np.minimum(w, x + radius + 1)
    t = np.pad(field.astype(np.float64), ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    return ((t[bot, right] - t[top, right] - t[bot, left] + t[top, left]) /
            ((bot - top) * (right - left))).astype(np.float32)


def _components(active, minimum=48):
    # Union adjacent foreground runs, without an OpenCV/scipy runtime dependency.
    parent, runs, prev = [], [], []
    for y, row in enumerate(active):
        edges = np.flatnonzero(np.diff(np.r_[False, row, False])).tolist()
        current = []
        k = 0
        for x, end in zip(edges[::2], edges[1::2]):
            i = len(parent)
            parent.append(i)
            current.append((x, end, i))
            runs.append((y, x, end))
            while k < len(prev) and prev[k][1] < x:
                k += 1
            for l, r, j in prev[k:]:
                if l > end:
                    break
                while parent[j] != j:
                    j = parent[j]
                parent[j] = i
        prev = current
    groups = {}
    for i in reversed(range(len(runs))):
        parent[i] = parent[parent[i]]
        groups.setdefault(parent[i], []).append(runs[i])
    for group in groups.values():
        if sum(r - l for _, l, r in group) >= minimum:
            xx = np.concatenate([np.arange(l, r) for y, l, r in group])
            yy = np.repeat([y for y, l, r in group], [r-l for y, l, r in group])
            yield xx, yy


def _box_size(box):
    l, t, r, b = box
    return (r-l+1)*(b-t+1)


def _near(a, b):
    l, t, r, d = a
    x, y, u, v = b
    common = max(0, min(r, u)-max(l, x)+1) * max(0, min(d, v)-max(t, y)+1)
    return common / max(1, _box_size(a) + _box_size(b) - common)


def _clip(box, width, height, pad):
    l, t, r, b = box
    return [max(l-pad, 0), max(0, t-pad), min(r+pad, width-1), min(b+pad, height-1)]


def _regions(image):
    sample = image.convert("RGB")
    sample.thumbnail((800, 800), Image.Resampling.LANCZOS)
    w, h = sample.size
    if min(w, h) < 32:
        return
    sx, sy = image.width/w, image.height/h
    def pixel(x, y):
        return [min(image.width-1, int((x+.5)*sx)), min(image.height-1, int((y+.5)*sy))]

    gray = np.asarray(sample.convert("L"), dtype=np.float32)
    # Contrast against multiple neighbourhoods, with optional chromatic departure.
    # On monochrome input the colour term vanishes. It never determines material.
    rgb = np.asarray(sample, dtype=np.float32)
    chroma = rgb - rgb.mean(axis=2, keepdims=True)
    departure = np.abs(chroma - np.median(chroma, axis=(0, 1))).mean(axis=2)
    tint = np.minimum(14., 1.8 * _mean(departure, 3))
    diff = gray - _mean(gray, 3)
    noise = np.median(np.abs(diff))
    texture = _mean(np.abs(diff), 5)
    texture_loss = np.clip(_mean(texture, 36)-texture, 0, 8)
    fine = _mean(gray, 3)
    contrast = np.maximum(_mean(gray, 34), _mean(gray, 90)) - fine
    score = contrast + tint + .6 * texture_loss
    # Weakly varying large interiors can survive even when the 11px test sees only an edge.
    global_score = np.median(gray) - _mean(gray, 6) + .55*tint
    peak = np.maximum(score, global_score - 31)
    loose = peak > max(19., 4.0*noise)
    solid = _mean(loose, 9)
    # Wide support distinguishes a solid patch from just a high-contrast printed line.
    core = (solid > .88) & (peak > max(25., 5.0*noise)) & (_mean(loose, 16) > .69)
    core &= _mean(core, 4) > .52
    if not core.any():
        return
    support = (_mean(core, 10) > .075) & (solid > .33) & loose
    smooth = _mean(support, 3) > .46
    for xx, yy in _components(smooth):
        inside = core[yy, xx]
        if inside.sum() < 65 or len(xx) < 155:
            continue
        l, t, r, b = map(int, (min(xx), min(yy), max(xx), max(yy)))
        bw, bh = r-l+1, b-t+1
        if min(bw, bh) < 10 or len(xx) / (bw*bh) < .15:
            continue
        # Reject long straight ridges on their minor axis, not irregular or clipped regions.
        cov = np.cov(np.stack([xx, yy]))
        minor, major = np.linalg.eigvalsh(cov)
        linear = major > 20*max(minor, 1)
        if linear and math.sqrt(minor) < 6.5:
            continue
        tile = fine[t:b+1, l:r+1]
        q05, q95 = np.percentile(tile, (5, 95))
        # A dark smooth vignette with neither a distinct edge nor a colour change.
        if q95-q05 < 26 and np.median(tint[yy,xx]) < 6 and (linear or min(bw,bh)*2 < max(bw,bh) or q95-q05 < 21):
            # On a broad uniform patch, the edge may be entirely outside the 5-95%
            # range. Check the exterior ring before rejecting a flat interior.
            a, c, u, v = _clip([l,t,r,b], w, h, 7)
            ring = fine[c:v+1,a:u+1].copy()
            ring[t-c:b-c+1,l-a:r-a+1] = np.nan
            exterior = ring[np.isfinite(ring)]
            if not exterior.size or np.median(exterior) - np.median(tile) < 38:
                continue
        dy, dx = np.gradient(tile)
        lo, hi = np.linalg.eigvalsh(np.cov(np.stack([dy.ravel(),dx.ravel()])))
        directional = lo < .28 * hi
        # A broad monotone illumination ramp is weak evidence even at a field edge.
        if np.percentile(contrast[yy, xx], 90) < 10:
            continue
        xs, ys = xx[inside], yy[inside]
        depth = solid[ys, xs]
        quality = .45*depth + .35*np.clip(peak[ys,xs]/55, 0, 1)
        center_cost = ((xs-xs.mean())/bw)**2 + ((ys-ys.mean())/bh)**2
        j = int(np.argmax(quality - center_cost))
        positive = [pixel(int(xs[j]), int(ys[j]))]
        distance = np.full(len(xs), 1e8)
        for _ in range(2):
            distance = np.minimum(distance, (xs-xs[j])**2 + (ys-ys[j])**2)
            j = int(np.argmax(distance * quality**2))
            if distance[j] < max(8, .17*max(bw, bh))**2:
                break
            positive.append(pixel(int(xs[j]), int(ys[j])))
        pad = max(4, int(.08 * min(bw, bh)))
        box = _clip([l, t, r, b], w, h, pad)
        bounds = [int(box[0]*sx), int(box[1]*sy),
                  min(image.width-1, math.ceil((box[2]+1)*sx)-1),
                  min(image.height-1, math.ceil((box[3]+1)*sy)-1)]
        # Negative context samples go outside the connected support, never inside a positive core.
        margin = max(5, min(18, int(.17 * min(bw, bh))))
        negatives = []
        cx, cy = int(xs.mean()), int(ys.mean())
        for x, y in ((l-margin*2,cy),(r+margin*2,cy),(cx,t-margin*2),(cx,b+margin*2)):
            if 0 <= x < w and 0 <= y < h and not loose[y,x]:
                negatives.append(pixel(x,y))
        yield dict(cls=1, point=positive[0], box=bounds, kind="region",
                   support_px=int(round(len(xx)*sx*sy)), positives=positive,
                   negatives=negatives, edge=bool(l==0 or t==0 or r==w-1 or b==h-1),
                   structural_risk=bool(linear or directional or np.max(contrast[yy,xx])>72))


def propose(image, small):
    regions = sorted(_regions(image), key=lambda r: -r["support_px"])
    output = []
    for item in regions:
        if not any(_near(item["box"], p["box"]) > .72 for p in output):
            output.append(item)
    for spot in small:
        if not any(_near(spot["box"], p["box"]) > .68 for p in output):
            output.append(dict(spot, kind="spot"))
    return output

def _boolean(inst):
    with Image.open(io.BytesIO(base64.b64decode(inst["mask"]))) as bitmap:
        return np.asarray(bitmap) > 0


def _attempts(region, size):
    box = region["box"]
    l, t, r, b = box
    pad = max(8, round(.42 * min(r-l+1, b-t+1)))
    wide = _clip(box, *size, pad)
    single = [[*region["point"], 1]]
    yield "seed", single, box
    yield "wide", single, wide
    yield "free", single, None
    pos = [[*pt, 1] for pt in region["positives"]]
    neg = [[*pt, 0] for pt in region["negatives"]]
    if len(pos) > 1:
        yield "multi", pos, wide
    if neg:
        yield "contrast", pos + neg, wide


def choose(sam, p, size):
    """Rank valid SAM masks by internal fit, support and point consistency, never by size alone."""
    trials, valid = [], []
    left, top, right, bottom = p["box"]
    support = p["support_px"]
    for method, points, box in _attempts(p, size):
        evidence = dict(method=method, points=points, box=box)
        trials.append(evidence)
        try:
            result, internal = sam.predict(points, box)
        except ValueError:
            evidence["reason"] = "no_consistent_mask"
            continue
        mask = _boolean(result)
        area = int(mask.sum())
        overlap = int(mask[top:bottom+1, left:right+1].sum())
        evidence.update(area=area, sam_score=round(float(internal), 5))
        if not area or overlap < .48*area or area > 2.8*support:
            evidence["reason"] = "spill"
            continue
        if area < .15*support:
            evidence["reason"] = "fragment"
            continue
        pos = sum(bool(mask[y,x]) for x,y in p["positives"]) / len(p["positives"])
        neg = sum(bool(mask[y,x]) for x,y in p["negatives"]) / max(1, len(p["negatives"]))
        # The proposal localizes a core. A good mask may extend beyond the seed,
        # so avoid fitting its area or box exactly when the expansion is moderate.
        agreement = min(1., area/(.7*support), 1.5*support/area)
        value = .60 * internal + .20 * pos + .12 * agreement + .08 * min(1., overlap/(.70*area)) - .24 * neg
        if p["structural_risk"] or p["edge"]:
            if internal < .65 or neg >= .5:
                evidence["reason"] = "uncertain_at_structure"
                continue
        evidence.update(fit=round(float(value), 6), interior=pos, outside=neg)
        valid.append((value, method, result, internal))
    p["trials"] = trials
    # At a clipped boundary one isolated good score is insufficient. Require
    # support from a second prompt, without filtering candidates by location.
    if p["edge"] and len(valid) == 1:
        p["reason"] = "unconfirmed_clipped_region"
        valid.clear()
    if not valid:
        p["choice"] = "review_box"
        p["review_risk"] = True
        raise ValueError("单点、框或多点范围均不可靠，保留框待查")
    fit, method, result, score = max(valid, key=lambda a: a[0])
    p["choice"] = method
    p["review_risk"] = bool(p["structural_risk"] or p["edge"] or score < .6)
    return result, score


def deduplicate(instances):
    """Preserve adjacent objects. Only suppress near-identical or nested predictions."""
    accepted, skipped = [], []
    for item in instances:
        if not item.get("mask"):
            accepted.append(item)
            continue
        l,t,r,b = item["box"]
        mask = _boolean(item)
        pixels = int(mask.sum())
        for other in accepted:
            x,y,u,v = other["box"]
            if not other.get("mask") or other["cls"] != item["cls"] or x>r or y>b or u<l or v<t:
                continue
            prior = _boolean(other)
            shared = (mask & prior).sum()
            if shared >= .84 * min(pixels, prior.sum()) or shared >= .68 * (mask | prior).sum():
                skipped.append({"dropped": item["id"], "kept": other["id"]})
                break
        else:
            accepted.append(item)
    return accepted, skipped
