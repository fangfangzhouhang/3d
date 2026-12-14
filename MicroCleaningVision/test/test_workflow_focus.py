"""Offline target autofocus through the regular review and motion intents."""

import json
from types import SimpleNamespace

import numpy as np
import pytest

from demo.web_bridge import Bridge, IntentError
from fake_f407 import PoweredF407
from test_scan_workflow import answer_until_idle, send


TARGET_XY = (252, -225)
START_Z = 300


def _pixels():
    yy, xx = np.indices((240, 320))
    gray = (((xx // 9 + yy // 9) % 2) * 200 + 25).astype(np.uint8)
    return np.repeat(gray[:, :, None], 3, axis=2)


def _prepare_target(bridge, pixels):
    send(bridge, "zero")
    state, confirmations = answer_until_idle(bridge)
    assert len(confirmations) == 1
    assert (state["position"]["x_steps"], state["position"]["y_steps"], state["position"]["z_steps"]) == (0, 0, 0)
    send(bridge, "arm")
    send(bridge, "jog", {"direction": "UP", "steps": START_Z})
    state, confirmations = answer_until_idle(bridge)
    assert len(confirmations) == 1
    assert state["position"]["z_steps"] == START_Z

    # One calibrated panorama fixture, with the real bridge annotation entry.
    # The rectangle center is at (1, 1) mm in the image. Accounting for the
    # tile-center offset changes this to stage displacement (+240, -240).
    png, score = bridge._encode_frame(pixels)
    evidence = "real_scan" if bridge.mode == "real" else "mock_scan"
    with bridge.lock:
        bridge.state.update(
            phase="review", step=2, camera=True, frame=png, focus=score, evidence=evidence,
            panorama={
                "frame": png, "range_mm": {"width": 3.2, "height": 2.4},
                "width_px": 320, "height_px": 240, "frame_count": 1,
                "coordinate_system": "全图坐标 mm · X 向右 / Y 向下",
                "evidence": evidence, "physical_effect_verified": False,
                "stage_origin_steps": {"x": 12, "y": 15},
                "stage_directions": {"x": 1, "y": -1},
                "canvas_origin_mm": {"x": -0.25, "y": -0.25},
                "steps_per_mm": 320,
            },
        )
    send(bridge, "target.annotate", {
        "geometry": {"shape": "rect", "points": [[80, 80], [120, 80], [120, 120], [80, 120]]},
    })
    target = bridge.snapshot()["targets"][0]
    assert target["source"] == "manual"
    assert (target["gx"], target["gy"]) == pytest.approx((1.0, 1.0))
    send(bridge, "target.review", {"id": target["id"], "included": True})
    assert bridge.snapshot()["selected"] == target["id"]
    return target["id"]


def _assert_xy_precedes_z(writes):
    xy = [index for index, line in enumerate(writes) if line.startswith(b"MOVEXY ")]
    z = [index for index, line in enumerate(writes) if line.startswith(b"PULSEZ ")]
    assert xy and z
    assert max(xy) < min(z)
    assert b"READXY\r\n" in writes[max(xy) + 1:min(z)]
    return z


def test_target_focus_moves_to_annotated_target_and_records_confirmed_z(tmp_path):
    bridge = Bridge(tmp_path / "output", config_path=tmp_path / "kiosk.json", tick=0.01, timeout=6)
    try:
        target_id = _prepare_target(bridge, _pixels())
        before = len(bridge.serial.writes)
        with pytest.raises(IntentError):
            send(bridge, "target.focus", {"id": target_id})
        assert len(bridge.serial.writes) == before

        send(bridge, "arm", {"mode": "session"})
        send(bridge, "target.focus", {"id": target_id})
        state, confirmations = answer_until_idle(bridge)
        wires = bridge.serial.writes[before:]
        z_moves = _assert_xy_precedes_z(wires)
        xy_count = sum(line.startswith(b"MOVEXY ") for line in wires)
        assert len(confirmations) == 1 and xy_count + len(z_moves) > 1
        assert state["phase"] == "review"
        assert state["position"]["known"]
        assert (state["position"]["x_steps"], state["position"]["y_steps"]) == TARGET_XY
        target = next(target for target in state["targets"] if target["id"] == target_id)
        assert target["focus"]["status"] == state["target_focus"]["status"] == "focused"
        assert target["Z_focus"] == pytest.approx(state["position"]["z_steps"])
        assert state["target_focus"]["Z_focus"] == target["Z_focus"]
        assert target["Z_focus"] != START_Z
        assert target["Z_focus"] > START_Z - 100
        assert target["Z_focus"] < START_Z + 100
        send(bridge, "target.annotate", {
            "id": target_id,
            "geometry": {"shape": "rect", "points": [[90, 80], [130, 80], [130, 120], [90, 120]]},
        })
        changed = bridge.snapshot()
        assert changed["target_focus"] is None
        assert changed["targets"][0]["Z_focus"] is None
    finally:
        bridge.close()


def test_target_focus_reports_f407_z_limit_without_claiming_focus(tmp_path, monkeypatch):
    board = PoweredF407()
    monkeypatch.setattr("serial.Serial", board.open)
    config = tmp_path / "kiosk.json"
    config.write_text(json.dumps({"z_lower_limit_fitted": True}), encoding="utf-8")
    bridge = Bridge(tmp_path / "output", mode="real", serial_port="COM987",
                    config_path=config, tick=0.01, timeout=6)
    pixels = _pixels()
    camera = SimpleNamespace(
        preview=lambda: pixels,
        refresh_capture_frame=lambda **kwargs: SimpleNamespace(frame=pixels, exposure_us=20000, gain=4),
        capture_settings=lambda: (20000, 4),
        close=lambda: None,
    )
    try:
        with bridge.lock:
            bridge._camera_provider = camera
        target_id = _prepare_target(bridge, pixels)
        before = len(board.writes)
        send(bridge, "arm", {"mode": "session"})
        send(bridge, "target.focus", {"id": target_id})
        state, confirmations = answer_until_idle(bridge)

        wires = board.writes[before:]
        z_moves = _assert_xy_precedes_z(wires)
        assert len(z_moves) == 1  # The target stays selected without any retry.
        assert wires[z_moves[0]].endswith(b" DOWN\r\n")
        assert board.replies[before + z_moves[0]] == b"ERR: Z_LIMIT\r\n"
        assert len(confirmations) == 1 and any(line.startswith(b"MOVEXY ") for line in wires)
        assert not any(b"PUMP" in line for line in wires)

        assert state["phase"] == "review"
        assert state["selected"] == target_id
        assert state["position"]["known"]
        assert (state["position"]["x_steps"], state["position"]["y_steps"]) == TARGET_XY
        assert state["position"]["z_steps"] == START_Z
        target = next(target for target in state["targets"] if target["id"] == target_id)
        assert target["focus"]["status"] == state["target_focus"]["status"] == "failed"
        assert target["focus"]["reason"] == state["target_focus"]["reason"] == "Z_LIMIT"
        assert target.get("Z_focus") is None
        assert state["target_focus"].get("Z_focus") is None
    finally:
        bridge.close()
