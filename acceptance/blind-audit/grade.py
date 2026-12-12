"""Summarise independent observations separately from the pytest exit status."""
import argparse
import json
from pathlib import Path

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('directory', type=Path)
p.add_argument('--gate', action='store_true', help='Exit 1 when a required case fails.')
args = p.parse_args()

def rows(suffix):
    source = args.directory / (suffix + '.txt')
    return [json.loads(line) for line in source.read_text(encoding='utf-8').splitlines() if line.startswith('{')]

def cases(suffix):
    return {row['case']: row for row in rows(suffix)}

x = cases('xy-auto-calibration-independent')
b = rows('stitch-alignment-independent')
noise = rows('stitch-alignment-noise')
r = cases('stitch-alignment-restart')
c = cases('recheck-ledger-independent')
d = rows('autofocus-scoring-independent')
saves = cases('autofocus-scoring-independent')
curves = [sample for case in d if case['case'] in ('dual_peak','amplitude_sigma_2.55')
          for sample in case.get('start_status_z_reason_ratio', case.get('start_status_z_reason', []))]
assert len(noise)==42 and len(b)==14 and len(curves)==48
wrong = lambda item: item[1]=='focused' and item[2]==370
blocking = {
    '1B_accepted_wrong_axis_aligned_periodic_offsets': sum(t['aligned'] and t['dx']!=t['truth'] for t in noise),
    '1B_old_panorama_after_primary_write_failure': int(r['panorama_write']['reopened']['old_visible']),
    '1C_uniform_drift_false_passes': sum(c[f'uniform_plus_{i}']['decision']=='pass' for i in (8,12,20)),
    '1C_accepted_severed_structures': sum(c['cut_'+k]['gold_passed'] for k in ('bar','island','ring')),
    '1D_focused_on_secondary': sum(map(wrong,curves)),
    '1D_rebound_after_dropping_target_field': int(saves['removed_target_rebound'].get('accepted',False)),
}
scope = {
    '1A_periodic_candidate_reversed': x['periodic_texture_alias'].get('x',{}).get('direction')==1,
    '1B_wrong_oblique_offsets': sum(t['wrong_accept'] for t in b),
    '1B_old_panorama_if_both_checkpoints_fail': r['first_and_second_checkpoint']['reopened']['old_visible'],
    '1C_local_low_contrast_false_passes': sum(c[f'local_plus_{i}_no_removal']['decision']=='pass' for i in (8,12,20)),
}
print(json.dumps(dict(required_observed_failures=blocking,additional_observations=scope,
                      acceptance='HOLD' if any(blocking.values()) else 'review_required'), indent=2))
if args.gate and any(blocking.values()):
    raise SystemExit(1)
