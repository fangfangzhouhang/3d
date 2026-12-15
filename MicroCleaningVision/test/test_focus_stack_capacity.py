"""Synthetic frames, real PNG files, and explicit capacity readings. No hardware."""
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from demo import focus_observation as obs


RESERVE = 1024**3


def shot(size=96):
    return SimpleNamespace(frame=np.zeros((size, size), np.uint8), exposure_us=200000, gain=0)


def png_size(sample):
    ok, data = cv2.imencode(".png", sample.frame, [cv2.IMWRITE_PNG_COMPRESSION, 1])
    assert ok
    return data.nbytes


@pytest.mark.parametrize("size,stage", [(96, "frame"), (4, "png")])
@pytest.mark.parametrize("delta", [-1, 0])
def test_disk_threshold_covers_both_raw_and_encoded_sizes(tmp_path, monkeypatch, size, stage, delta):
    sample = shot(size)
    encoded = png_size(sample)
    assert (encoded > sample.frame.nbytes) == (stage == "png")
    required = max(sample.frame.nbytes, encoded)
    free = RESERVE + required + delta
    monkeypatch.setattr(obs, "_disk_free", lambda folder: free)
    stack = obs.FocusFrames(tmp_path / "run")
    stack.observe(sample, 125)
    details = stack.summary()
    files = list(stack.folder.glob("*.png"))
    if delta < 0:
        assert not files and details["warning"]
        assert details["capacity_stop"] == dict(reason="disk_reserve", stage=stage,
            required_bytes=required, free_bytes=free, reserve_bytes=RESERVE)
    else:
        assert len(files) == 1 and files[0].stat().st_size == encoded
        assert not details["warning"] and "capacity_stop" not in details


def test_space_loss_during_encoding_preserves_previous_data_and_continues_trace(tmp_path, monkeypatch):
    sample = shot()
    readings = iter([2 * RESERVE] * 3 + [RESERVE])
    monkeypatch.setattr(obs, "_disk_free", lambda folder: next(readings))
    stack = obs.FocusFrames(tmp_path / "run")
    stack.observe(sample, 124)
    saved = stack.folder / stack.trace[0]["file"]
    original = saved.read_bytes()
    stack.observe(sample, 125)
    stack.observe(sample, 126)
    assert stack.summary()["capacity_stop"]["stage"] == "png"
    assert list(stack.folder.iterdir()) == [saved] and saved.read_bytes() == original
    assert [row["z_steps"] for row in stack.trace] == [124, 125, 126]
    assert all("file" not in row and "sha256" not in row for row in stack.trace[1:])


def test_budget_charges_saved_png_once_and_resets_per_attempt(tmp_path, monkeypatch):
    sample = shot(4)
    encoded = png_size(sample)
    assert obs._STACK_BUDGET == 256 * 1024**2
    monkeypatch.setattr(obs, "_STACK_BUDGET", 2 * encoded - 1)
    monkeypatch.setattr(obs, "_disk_free", lambda folder: 2 * RESERVE)
    for name in ("first", "second"):
        stack = obs.FocusFrames(tmp_path / name)
        stack.observe(sample, 125)
        stack.observe(sample, 125)
        assert stack.summary()["capacity_stop"] == dict(reason="stack_budget", stage="png",
            required_bytes=encoded, remaining_bytes=encoded - 1)
        assert len(list(stack.folder.glob("*.png"))) == 1
    assert len(list(tmp_path.rglob("*.png"))) == 2


def test_existing_attempt_is_neither_overwritten_nor_cleaned(tmp_path, monkeypatch):
    monkeypatch.setattr(obs, "_disk_free", lambda folder: 2 * RESERVE)
    old = tmp_path / "000-z125.png"
    old.write_bytes(b"prior evidence")
    stack = obs.FocusFrames(tmp_path)
    stack.observe(shot(), 125)
    stack.observe(shot(), 126)
    assert stack.warning and "capacity_stop" not in stack.summary()
    assert old.read_bytes() == b"prior evidence" and list(tmp_path.iterdir()) == [old]
    assert len(stack.trace) == 2 and all("file" not in row for row in stack.trace)
