"""Optional cross-seed synthetic validation, including a zero-error control."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import math

from demo.stitch_alignment import rebuild
from stitch_synthetic import generate
from test_stitch_alignment import _read, _seams


def run():
    for kind, shading, noise, jitter in [
        ("subpixel", True, 2.3, 5),
        ("texture", False, 0, 0),
        ("texture", False, 2.3, 5),
        ("texture", True, 8, 10),
    ]:
        errors, seams = [], []
        for seed in range(5, 15):
            with TemporaryDirectory() as folder:
                root = Path(folder)
                scan, labels, world = generate(root, kind, seed=seed, shading=shading,
                                               noise=noise, jitter=jitter)
                report = rebuild(scan.manifest_path, root / "out")
                if not report["alignment_succeeded"]:
                    print(seed, report["fallback_reason"], report["success_rate"])
                    continue
                maximum = max(math.dist(e["correction_px"], ref["correction"])
                              for e, ref in zip(report["edges"], labels["edges"], strict=True))
                assert maximum <= (.75 if kind == "subpixel" else 0)
                old, new = _seams(labels, _read(scan.panorama_path), _read(root / "out/review.png"),
                                  report["origin_px"], world)
                assert old == new if not noise else old > new
                errors.append(maximum)
                seams.append(new)
        print(json.dumps(dict(kind=kind, shading=shading, noise=noise, aligned=len(errors),
                              max_pair_px=max(errors, default=None), max_seam_mae=max(seams, default=None))))
        assert len(errors) == 10


if __name__ == "__main__":
    run()
