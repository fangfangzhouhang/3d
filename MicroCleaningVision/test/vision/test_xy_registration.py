"""Independent image-translation cases. No device, calibration file or web bridge."""
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from microcleaning.vision.xy_calibration import calibrate, load_candidate, save_candidate
from scripts.xy_auto_calibration import measure_file


def sweeps(axis, *, texture=False, faint=False, indexed=False, gain=1., drift=0, pulses=(-6, 0, 6)):
    """Equal-length 100 µm marks, or translated aperiodic texture with no ruler."""
    w, h = (640, 240) if texture else (3088, 160)
    y, x = np.ogrid[:h, :w]
    sign = 1 if axis == "x" else -1
    for repetition in range(2):
        rng = np.random.default_rng(12345 + 17 * sign + repetition)
        field = rng.integers(35, 196, (h, w), dtype=np.uint8)
        sweep = []
        for p in pulses:
            displacement = sign * p * 1000 / (320 * .2854) * gain
            if texture:
                matrix = np.float32([[1, 0, displacement], [0, 1, p * drift]])
                gray = cv2.warpAffine(field, matrix, (w, h), borderMode=cv2.BORDER_REFLECT).astype(float)
            else:
                dx = x - (w - 1) / 2 - displacement - .3 * repetition
                index = np.rint(dx * .2854 / 100)
                coverage = np.clip(4.5 - abs(dx - index * 100 / .2854), 0, 1)
                depth = np.where(faint & (index % 2 == 1), 9, 94)
                length = np.where(indexed & (index == 0), .42, .25)
                gray = 130. - coverage * depth * (abs(y - h/2) < length*h)
            gray += rng.integers(-2, 3, (h, w))
            image = gray.astype('uint8')
            sweep.append((p, image if axis == "x" else image.T.copy()))
        yield sweep


@pytest.mark.parametrize('method', ['ruler', 'texture'])
def test_unindexed_registration(method, tmp_path):
    texture = method == 'texture'
    c = calibrate(x=sweeps('x', texture=texture), y=sweeps('y', texture=texture),
                  method=method, ruler_id='simulation', pitch_um=None if texture else 100)
    assert c.method == method
    for a, sign in ((c.x, 1), (c.y, -1)):
        assert a.direction == sign
        assert abs(a.um_per_pixel / .2854 - 1) < .005
        assert abs(a.steps_per_mm / 320 - 1) < .005
        assert abs(a.sweeps[0].pixels_per_step / (sign * 1000 / .2854 / 320) - 1) < .005
        assert (a.pitch_cv is None) == texture
        print(method, a.direction, a.um_per_pixel, a.steps_per_mm, a.steps_cv)
    path = tmp_path / 'new.xy-candidate.json'
    save_candidate(path, c)
    assert load_candidate(path) == c
    assert json.loads(path.read_text())['feeds_action_request'] is False


@pytest.mark.parametrize('indexed', [False, True])
def test_faint_alternate_ticks_rejected(indexed):
    with pytest.raises(ValueError, match="漏检"):
        calibrate(x=sweeps('x', faint=True, indexed=indexed), y=sweeps('y', indexed=indexed),
                  ruler_id='faint', pitch_um=100)


def test_indexed_stress_result_cannot_be_saved(tmp_path):
    rejected = calibrate(x=sweeps('x', indexed=True, gain=.5), y=sweeps('y', indexed=True),
                         ruler_id='indexed', pitch_um=100)
    path = tmp_path/'bad.xy-candidate.json'
    with pytest.raises(ValueError, match="步/mm"):
        save_candidate(path, rejected)
    assert not path.exists()


def test_texture_repeated_pattern_rejected():
    image = np.tile(np.arange(16, dtype=np.uint8) * 12, (224, 44))
    repeated = [[(i, np.roll(image, i+offset, axis=1)) for i in (-6, 0, 6)] for offset in (0, 2)]
    with pytest.raises(ValueError, match="纹理"):
        calibrate(x=repeated, y=repeated, method='texture', pitch_um=None, ruler_id='ambiguous')


@pytest.mark.parametrize('case,reason', [('scale', '步/mm'), ('cross', '横向'), ('reused', 'repeated frame')])
def test_texture_guards(case, reason):
    x = list(sweeps('x', texture=True, gain=.5 if case=='scale' else 1., drift=1 if case=='cross' else 0))
    if case == 'reused':
        x[1] = x[0]
    with pytest.raises(ValueError, match=reason):
        calibrate(x=x, y=sweeps('y', texture=True), method='texture', pitch_um=None, ruler_id='bad')


def test_ambiguous_ruler_motion_rejected():
    with pytest.raises(ValueError, match="整格"):
        calibrate(x=sweeps('x', pulses=(-16, 0, 16)), y=sweeps('y'), ruler_id='alias', pitch_um=100)


def test_saved_texture_manifest(tmp_path):
    data = dict(source='synthetic', ruler_id='sample', method='texture', pitch_um=None)
    for axis in ('x', 'y'):
        data[axis] = []
        for repetition, sweep in enumerate(sweeps(axis, texture=True)):
            paths = []
            for p, frame in sweep:
                name = f'{axis}-{repetition}-{p}.png'
                (tmp_path/name).write_bytes(cv2.imencode('.png', frame)[1].tobytes())
                paths.append([p, name])
            data[axis].append(paths)
    manifest = tmp_path/'batch.json'
    manifest.write_text(json.dumps(data))
    out = tmp_path/'texture.xy-candidate.json'
    candidate = measure_file(manifest, out)
    assert load_candidate(out) == candidate
    data['x'][0][0][1] = '../outside.png'
    manifest.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        measure_file(manifest, tmp_path/'other.xy-candidate.json')
