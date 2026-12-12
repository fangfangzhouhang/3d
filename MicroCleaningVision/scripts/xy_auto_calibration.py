"""Batch XY metrology for saved micrometer images. No device imports."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from microcleaning.vision.xy_calibration import calibrate, save_candidate


def measure_file(manifest: Path, output: Path):
    if not manifest.is_file() or manifest.is_symlink() or manifest.stat().st_size > 1_000_000:
        raise ValueError("invalid batch manifest")
    data = json.loads(manifest.read_bytes())
    method = data.pop("method", None) if isinstance(data, dict) else None
    if not isinstance(data, dict) or set(data) != {"x", "y", "ruler_id", "pitch_um", "source"}:
        raise ValueError("expected x, y, ruler_id, pitch_um and source")

    def load_sweeps(sweeps):
        if not isinstance(sweeps, list) or not 2 <= len(sweeps) <= 16:
            raise ValueError("expected 2 to 16 independent sweeps")
        for sweep in sweeps:
            if not isinstance(sweep, list) or not 3 <= len(sweep) <= 32:
                raise ValueError("expected 3 to 32 images per sweep")
            rows = []
            for steps, name in sweep:
                if not isinstance(name, str) or Path(name).is_absolute():
                    raise ValueError("expected a relative image path")
                path = manifest.parent / name
                if (not path.resolve().is_relative_to(manifest.parent.resolve())
                        or path.is_symlink() or not path.is_file() or path.stat().st_size > 32_000_000):
                    raise ValueError("invalid batch image path")
                # Preserve native depth and channel count. Reject changed input
                # formats instead of silently normalizing their contrast.
                raw = np.frombuffer(path.read_bytes(), dtype=np.uint8)
                image = cv2.imdecode(raw, cv2.IMREAD_UNCHANGED) if raw.size else None
                if image is None or image.size > 16_000_000:
                    raise ValueError(f"cannot decode {path}")
                rows.append((steps, image))
            yield rows

    result = calibrate(x=load_sweeps(data["x"]), y=load_sweeps(data["y"]),
                       pitch_um=data["pitch_um"], ruler_id=data["ruler_id"], source=data["source"],
                       method=method)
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
        pitch = "configured optical reference" if s.pitch_cv is None else f"pitch CV {s.pitch_cv:.5%}"
        print(f"{axis} {s.um_per_pixel:.7g} um/px, {s.steps_per_mm:.7g} steps/mm, "
              f"{pitch}, scale CV {s.steps_cv:.5%}")


if __name__ == "__main__":
    main()
