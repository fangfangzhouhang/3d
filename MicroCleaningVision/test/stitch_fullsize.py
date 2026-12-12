"""Independent 2x2 synthetic probe using the nominal sensor and multiplicative shading."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np
from PIL import Image

from demo.xy_scan import plan_scan, execute_scan
from demo.stitch_alignment import rebuild

cv2.setNumThreads(1)
plan = plan_scan(1, .7)
assert (plan.rows, plan.columns) == (2, 2)
h, w = plan.frame_height_px, plan.frame_width_px
rng = np.random.default_rng(20261212)
scene = rng.integers(0, 256, (plan.height_px + 48, plan.width_px + 48), dtype=np.uint8)
scene = cv2.GaussianBlur(scene, (7, 7), 1.1)
shift = [(0, 0), (11, -4), (3, 9), (-7, 3)]
gain = 1 - .15 * (np.linspace(-1, 1, w, dtype=np.float32)[None, :] ** 2 +
                   np.linspace(-1, 1, h, dtype=np.float32)[:, None] ** 2)

def capture(t):
    u, v = shift[t.index]
    x, y = t.left_px + 24 + u, t.top_px + 24 + v
    offset = [0, 5, -5, 8][t.index]
    image = scene[y:y+h, x:x+w] * gain + offset + 2 * rng.standard_normal((h,w), dtype=np.float32)
    return np.clip(np.rint(image), 0, 255).astype(np.uint8)

with TemporaryDirectory() as d:
    root = Path(d)
    scan = execute_scan(plan, root / 'input', move_to=lambda t: True, capture=capture)
    report = rebuild(scan.manifest_path, root / 'result')
    print(report['mode'], report['fallback_reason'], report['success_rate'])
    assert report['mode'] == 'aligned'
    errors = []
    for tile, (u, v), result in zip(plan.tiles, shift, report['tiles'], strict=True):
        errors.append(np.hypot(result['left_px']+report['origin_px'][0]-tile.left_px-u,
                               result['top_px']+report['origin_px'][1]-tile.top_px-v))
    def mae(path, origin):
        x0, y0 = origin
        x, y = plan.column_offsets_px[1] + 32, 48
        x2, y2 = w - 32, plan.row_offsets_px[1] - 32
        with Image.open(path) as im:
            view = np.asarray(im.crop((x-x0, y-y0, x2-x0, y2-y0)))
        assert (view[:,:,1] == 255).all()
        return float(np.abs(view[:,:,0].astype(float) - scene[y+24:y2+24, x+24:x2+24]).mean())
    before = mae(scan.panorama_path, [0,0])
    after = mae(root / 'result/review.png', report['origin_px'])
    print(json.dumps(dict(max_position_px=max(errors), first_overlap_mae=[before, after],
                          accepted_edges=report['accepted_edges'], size=report['size_px'])))
    assert max(errors) <= 1 and after < before / 2
