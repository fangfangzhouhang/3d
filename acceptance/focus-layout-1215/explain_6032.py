"""Reconstruct the previous score decision; this is not an optical replay."""
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'MicroCleaningVision'))
from demo.autofocus import FocusConfig, _peak


def explain():
    old = json.loads((HERE / 'field-scores.json').read_bytes())
    cfg = FocusConfig.from_config(old['settings'])
    candidates = old['samples']
    z, peak, confidence, reason = _peak(candidates, cfg)
    high = [row["z_um"] for row in candidates if row["score"] >= cfg.peak_band_fraction * peak]
    winner = max(candidates, key=lambda r: r['score'])
    if (z is not None or old["reason"] != "coarse_" + reason or old["confidence"] != confidence
            or old["peak_score"] != peak or high != [105, 125] or winner['z_um'] != 125):
        raise SystemExit('Old decision could not be reproduced')
    return dict(old_reason=reason, old_threshold=round(cfg.peak_band_fraction * peak, 4),
                old_peak_band_um=high, old_best_observation_um=winner['z_um'],
                old_stop_offset_from_high_sample_um=old['current_z_um']-winner['z_um'],
                left_shoulder_drop_fraction=round((peak-candidates[0]['score']) / peak, 6),
                true_focus_um=None, optical_replay='NOT_POSSIBLE_NO_IMAGES')


if __name__ == '__main__':
    print(json.dumps(explain(), indent=2))
