"""Strict RGB=0 paired screenshots and DOM/layout evidence comparison."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance

DOCS = Path(__file__).resolve().parent
ATTEMPT = __import__("os").environ.get("MCV_PIXEL_ATTEMPT", "").strip()
QA_PATH = DOCS / (f"pixel-pairs-{ATTEMPT}-delta7.json" if ATTEMPT else "pixel-pairs-delta7.json")
OUT_PATH = DOCS / (f"pixel-comparison-{ATTEMPT}-delta7.json" if ATTEMPT else "pixel-comparison-delta7.json")
qa = json.loads(QA_PATH.read_text(encoding="utf-8"))
assert qa["baseCommitFull"] == "64e028395e8047c1822466b90899e7f7ae42862f"
results = []


def metrics(delta):
    histogram = delta.histogram()
    pixels = delta.get_flattened_data()
    changed = sum(pixel != (0, 0, 0) for pixel in pixels)
    maximum = max((max(pixel) for pixel in pixels), default=0)
    channel_sum = sum((index % 256) * count for index, count in enumerate(histogram))
    return changed, maximum, channel_sum


control_results = []
for control in qa.get("renderingControls", []):
    paths = [DOCS / control["files"][side] for side in ("a", "b")]
    images = [Image.open(path).convert("RGB") for path in paths]
    assert images[0].size == images[1].size == (1920, 1080)
    delta = ImageChops.difference(*images)
    changed, maximum, channel_sum = metrics(delta)
    assert changed == control["changedPixels"] and maximum == control["maximumChannelDelta"]
    for side, path in zip(("a", "b"), paths):
        assert hashlib.sha256(path.read_bytes()).hexdigest() == control["screenshotSha256"][side]
    pair = next(pair for pair in qa["captures"] if pair["label"] == control["label"])
    main_delta = ImageChops.difference(*[Image.open(DOCS / pair["files"][side]).convert("RGB") for side in ("before", "after")])
    overlap = sum(a != (0, 0, 0) and b != (0, 0, 0) for a, b in zip(delta.get_flattened_data(), main_delta.get_flattened_data()))
    control_results.append({**control, "absoluteChannelDifferenceSum": channel_sum,
                            "overlapWithMainPairChangedPixels": overlap})

for pair in qa["captures"]:
    before_path = DOCS / pair["files"]["before"]
    after_path = DOCS / pair["files"]["after"]
    before = Image.open(before_path).convert("RGB")
    after = Image.open(after_path).convert("RGB")
    assert before.size == after.size == (1920, 1080), pair["label"]
    delta = ImageChops.difference(before, after)
    changed, max_channel_delta, channel_abs_sum = metrics(delta)
    if "rawPixelProbe" in pair:
        assert changed == pair["rawPixelProbe"]["changedPixels"] and max_channel_delta == pair["rawPixelProbe"]["maximumChannelDelta"]
    total_channel_values = before.width * before.height * 3
    mean_absolute_channel_delta = channel_abs_sum / total_channel_values

    # A contrast-enhanced heatmap helps locate one-bit differences. All
    # acceptance metrics above use the original, unscaled RGB delta.
    diff_prefix = f"pixel-{ATTEMPT}-" if ATTEMPT else "pixel-"
    diff_file = f"{diff_prefix}{pair['label']}-diff-delta7.png"
    ImageEnhance.Brightness(delta).enhance(8).save(DOCS / diff_file)
    # Raw metrics and the raw heatmap above are never masked. The following
    # separate accounting attributes changes to exact approved entry/reflow
    # rectangles and still records every RGB difference outside their union.
    approved_mask = Image.new("1", before.size)
    draw = ImageDraw.Draw(approved_mask)
    approved_regions = []
    for region in pair.get("approvedChangeRegions", []):
        x, y, width, height = region["rect"]
        bounds = (max(0, math.floor(x)), max(0, math.floor(y)),
                  min(before.width, math.ceil(x + width)), min(before.height, math.ceil(y + height)))
        if bounds[2] <= bounds[0] or bounds[3] <= bounds[1]:
            continue
        draw.rectangle((bounds[0], bounds[1], bounds[2] - 1, bounds[3] - 1), fill=1)
        count, maximum, _ = metrics(delta.crop(bounds))
        approved_regions.append({**region, "pixelBounds": list(bounds),
                                 "changedPixelsWithinRectangle": count, "maximumChannelDeltaWithinRectangle": maximum})
    outside_delta = delta.copy()
    outside_delta.paste((0, 0, 0), mask=approved_mask)
    outside_changed, outside_maximum, outside_sum = metrics(outside_delta)
    outside_file = None
    if approved_regions:
        outside_file = f"{diff_prefix}{pair['label']}-outside-approved-diff-delta7.png"
        ImageEnhance.Brightness(outside_delta).enhance(8).save(DOCS / outside_file)
    control = next((item for item in control_results if item["label"] == pair["label"]), None)
    if approved_regions:
        explanation = ("Approved geometry-area and edit-shape entries, plus their measured card reflow, account for the recorded rectangles. "
                       "Raw changedPixels is retained in full. Differences outside those rectangles remain subject to exact RGB=0 review.")
    elif not changed:
        explanation = "No RGB pixel differences at channel tolerance zero."
        if not pair["layoutEqual"]:
            explanation += " The separate raw DOM snapshot difference remains recorded; no pixels were changed to hide it."
    elif control and control["changedPixels"]:
        explanation = (f"Main pair retains {changed} RGB differences. Independent fresh baseline-to-baseline rendering also changed "
                       f"{control['changedPixels']} pixels (maximum channel delta {control['maximumChannelDelta']}); "
                       f"{control['overlapWithMainPairChangedPixels']} changed positions overlap. This directly demonstrates rendering variability, "
                       "but does not waive or erase any main-pair difference.")
    else:
        explanation = (f"Main pair retains {changed} RGB differences. The independent baseline-to-baseline control changed zero pixels; "
                       "this run does not establish rendering jitter as their cause. Exact differences remain REVIEW_REQUIRED.")
    results.append({
        "screen": pair["label"],
        "route": pair["route"],
        "files": pair["files"],
        "differenceVisualization": diff_file,
        "stateEqual": pair["stateEqual"],
        "stateSha256": pair["stateSha256"],
        "layoutEqual": pair["layoutEqual"],
        "baselineLayoutSha256": pair["baselineLayoutSha256"],
        "currentLayoutSha256": pair["currentLayoutSha256"],
        "baselineElementCount": pair["baselineElementCount"],
        "currentElementCount": pair["currentElementCount"],
        "differingElementCount": pair["differingElementCount"],
        "layoutDifferences": pair["layoutDifferences"],
        "changedPixels": changed,
        "changedPixelPercent": changed / (before.width * before.height) * 100,
        "maximumChannelDelta": max_channel_delta,
        "meanAbsoluteChannelDelta": mean_absolute_channel_delta,
        "absoluteChannelDifferenceSum": channel_abs_sum,
        "changedPixelBoundingBox": delta.getbbox(),
        "changePolicy": pair.get("changePolicy", "unchanged screen"),
        "approvedChangeRegions": approved_regions,
        "changedPixelsInsideApprovedUnion": changed - outside_changed,
        "outsideApprovedChangedPixels": outside_changed,
        "outsideApprovedMaximumChannelDelta": outside_maximum,
        "outsideApprovedAbsoluteChannelDifferenceSum": outside_sum,
        "outsideApprovedPixelBoundingBox": outside_delta.getbbox(),
        "outsideApprovedDifferenceVisualization": outside_file,
        "renderingControl": control,
        "explanation": explanation,
        "beforeSha256": hashlib.sha256(before_path.read_bytes()).hexdigest(),
        "afterSha256": hashlib.sha256(after_path.read_bytes()).hexdigest(),
    })

output = {
    "baseCommit": "64e0283",
    "baseCommitFull": qa["baseCommitFull"],
    "comparison": "same page/context and same live Mock bridge state; 64e0283 Git assets versus current UI",
    "evidence": qa["evidence"],
    "physical_effect_verified": False,
    "viewport": qa["viewport"],
    "deviceScaleFactor": qa["deviceScaleFactor"],
    "dateFrozen": qa["fixedDate"],
    "rgbChannelTolerance": 0,
    "screens": results,
    "changedPixels": sum(item["changedPixels"] for item in results),
    "outsideApprovedChangedPixels": sum(item["outsideApprovedChangedPixels"] for item in results),
    "approvedChangesAreSeparatelyAccounted": True,
    "rawPixelMetricsNeverMasked": True,
    "renderingControls": control_results,
    "layoutEqual": all(item["layoutEqual"] for item in results),
    "sameState": all(item["stateEqual"] for item in results),
}
output["strictAcceptance"] = (
    "PASS" if output["changedPixels"] == 0 and output["layoutEqual"] and output["sameState"]
    else "REVIEW_REQUIRED"
)
OUT_PATH.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({
    "strictAcceptance": output["strictAcceptance"],
    "screens": [{"screen": item["screen"], "changedPixels": item["changedPixels"],
                 "maximumChannelDelta": item["maximumChannelDelta"],
                 "outsideApprovedChangedPixels": item["outsideApprovedChangedPixels"],
                 "outsideApprovedMaximumChannelDelta": item["outsideApprovedMaximumChannelDelta"],
                 "layoutEqual": item["layoutEqual"], "stateEqual": item["stateEqual"]}
                for item in results],
    "changedPixelsTotal": output["changedPixels"],
    "output": OUT_PATH.name,
}, ensure_ascii=False, indent=2))
if output["strictAcceptance"] != "PASS":
    raise SystemExit(2)
