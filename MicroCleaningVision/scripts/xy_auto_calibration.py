"""Batch XY metrology for saved micrometer images. No device imports."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from microcleaning.vision.xy_calibration import calibrate, save_candidate


def measure_file(manifest: Path, output: Path):
    data = json.loads(manifest.read_bytes())
    if not isinstance(data, dict) or set(data) != {"x", "y", "ruler_id", "pitch_um", "source"}:
        raise ValueError("expected x, y, ruler_id, pitch_um and source")

    def load_sweeps(sweeps):
        for sweep in sweeps:
            rows = []
            for steps, name in sweep:
                path = manifest.parent / name
                # Preserve native depth and channel count. Reject changed input
                # formats instead of silently normalizing their contrast.
                raw = np.frombuffer(path.read_bytes(), dtype=np.uint8)
                image = cv2.imdecode(raw, cv2.IMREAD_UNCHANGED) if raw.size else None
                if image is None:
                    raise ValueError(f"cannot decode {path}")
                rows.append((steps, image))
            yield rows

    result = calibrate(x=load_sweeps(data["x"]), y=load_sweeps(data["y"]),
                       pitch_um=data["pitch_um"], ruler_id=data["ruler_id"], source=data["source"])
    save_candidate(output, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path, help="new .xy-candidate.json file")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a new output path to preserve existing evidence")
    try:
        result = measure_file(args.manifest, args.output)
    except (OSError, TypeError, ValueError, cv2.error) as exc:
        parser.error(str(exc))
    print(f"{result.source}: offline only ({args.output})")
    for axis, s in (("X", result.x), ("Y", result.y)):
        print(f"{axis} {s.um_per_pixel:.7g} um/px, {s.steps_per_mm:.7g} steps/mm, "
              f"pitch CV {s.pitch_cv:.5%}, scale CV {s.steps_cv:.5%}")


if __name__ == "__main__":
    main()
