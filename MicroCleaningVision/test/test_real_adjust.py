"""Real-bridge manual adjustment acceptance with an offline F407 serial fixture."""

from __future__ import annotations

import base64
import json
from uuid import uuid4

import cv2
import numpy as np
import pytest

from demo.web_bridge import Bridge, IntentError, VERSION
from fake_f407 import PoweredF407


class AdjustmentRig:
    def __init__(self, bridge, board):
        self.bridge = bridge
        self.board = board

    def send(self, intent, args=None):
        return self.bridge.submit(
            {"protocol": VERSION, "request_id": str(uuid4()), "intent": intent, "args": args or {}}
        )

    def wait_for(self, predicate):
        with self.bridge.changed:
            assert self.bridge.changed.wait_for(
                lambda: predicate(self.bridge.snapshot()), timeout=5
            ), self.bridge.snapshot()
            return self.bridge.snapshot()

    def idle(self):
        return self.wait_for(lambda state: not state["busy"])

    def confirm(self):
        pending = self.wait_for(lambda state: state["confirmation"] is not None)["confirmation"]
        self.send("confirm", {"id": pending["id"], "answer": True})
        return self.idle()

    def zero(self):
        offset = len(self.board.writes)
        self.send("zero")
        assert _xyz(self.confirm()["position"]) == (0, 0, 0)
        assert all(cmd in self.board.READ_ONLY for cmd in self.board.writes[offset:])

    def move(self, args):
        offset = len(self.board.writes)
        self.send("arm")
        self.send("jog", args)
        self.wait_for(lambda state: state["confirmation"] is not None)
        assert all(cmd in self.board.READ_ONLY for cmd in self.board.writes[offset:])
        return self.confirm(), _commands(self.board.writes[offset:])


@pytest.fixture
def adjustment_rig(tmp_path, monkeypatch):
    # This legacy branch exercises an installed switch rejecting a descent.
    # No field configuration is changed by this simulated board.
    (tmp_path / "kiosk.json").write_text(json.dumps({"z_lower_limit_fitted": True}))
    board = PoweredF407()
    monkeypatch.setattr("serial.Serial", board.open)
    bridge = Bridge(
        tmp_path / "bridge",
        mode="real",
        config_path=tmp_path / "kiosk.json",
        serial_port="COM987",
        timeout=3,
        tick=0.01,
    )
    rig = AdjustmentRig(bridge, board)
    try:
        encoded, pixels = cv2.imencode(".png", np.zeros((100, 120), dtype=np.uint8))
        assert encoded
        frame = "data:image/png;base64," + base64.b64encode(pixels.tobytes()).decode("ascii")
        with bridge.lock:
            bridge.state.update(
                phase="review",
                step=2,
                frame=frame,
                panorama={
                    "frame": frame,
                    "width_px": 120,
                    "height_px": 100,
                    "range_mm": {"width": 3.0, "height": 2.5},
                    "coordinate_system": "全图坐标 mm · 原点 = 左上标定点 · X 向右 / Y 向下",
                    "frame_count": 1,
                    "evidence": "synthetic_panorama_fixture",
                    "physical_effect_verified": False,
                },
            )
        for x in (20, 70):
            rig.send("target.annotate", {"geometry": {
                "shape": "polygon",
                "points": [[x, 20], [x + 20, 20], [x + 20, 40], [x, 40]],
            }})
        rig.send("target.select", {"id": "T1"})
        assert bridge.snapshot()["selected"] == "T1"
        yield rig
    finally:
        bridge.close()


def _xyz(position):
    assert position["known"]
    return tuple(position[key] for key in ("x_steps", "y_steps", "z_steps"))


def _commands(writes):
    return [data.decode("ascii").strip() for data in writes if data not in PoweredF407.READ_ONLY]


def test_real_adjust_commits_confirmed_xyz_ledger_to_selected_annotation(adjustment_rig):
    rig = adjustment_rig
    rig.zero()
    original = rig.bridge.position_path.read_bytes()
    rig.send("adjust.enter")
    before = rig.bridge.snapshot()
    assert before["adjustment"]["target_id"] == "T1"
    assert _xyz(before["adjustment"]["provisional_position"]) == (0, 0, 0)
    assert all(cmd in rig.board.READ_ONLY for cmd in rig.board.writes)

    moves = (
        ({"dx": 1, "dy": 0, "steps": 40}, (40, 0, 0), "MOVEXY 40 FWD 0 FWD", "READXY"),
        ({"dx": -1, "dy": 0, "steps": 8}, (32, 0, 0), "MOVEXY 8 REV 0 FWD", "READXY"),
        ({"dx": 0, "dy": 1, "steps": 35}, (32, 35, 0), "MOVEXY 0 FWD 35 FWD", "READXY"),
        ({"dx": 0, "dy": -1, "steps": 11}, (32, 24, 0), "MOVEXY 0 FWD 11 REV", "READXY"),
        ({"direction": "UP", "steps": 80}, (32, 24, 80), "PULSEZ 80 UP", "READZ"),
    )
    trace = []
    for sequence, (args, expected, move, readback) in enumerate(moves, start=1):
        state, wire = rig.move(args)
        adjustment = state["adjustment"]
        assert state["ledger_sequence"] == sequence
        assert state["confirmation"] is None
        assert not state["stopped"] and state["error"] is None
        assert not state["armed"]
        assert _xyz(state["position"]) == (0, 0, 0)
        assert _xyz(adjustment["provisional_position"]) == expected
        assert rig.bridge.position_path.read_bytes() == original
        assert adjustment["delta_steps"] == dict(zip(("x", "y", "z"), expected))
        assert adjustment["last_move"]["status"] == "sent"
        assert adjustment["last_move"]["actual_steps"] == args["steps"]
        assert wire == ["ARM", move]
        trace.append({"sequence": sequence, "position_steps": expected, "wire": wire})

    last_good = json.loads(rig.bridge.adjust_position_path.read_text(encoding="utf-8"))
    denied, wire = rig.move({"direction": "DOWN", "steps": 25})
    adjustment = denied["adjustment"]
    assert adjustment["last_move"]["status"] == "denied"
    assert adjustment["last_move"]["reason_code"] == "Z_LIMIT"
    assert adjustment["last_move"]["actual_steps"] == 0
    assert rig.bridge.adjust_sink.last_result.motion.firmware_rejected
    provisional = json.loads(rig.bridge.adjust_position_path.read_text(encoding="utf-8"))
    assert _xyz(provisional) == _xyz(last_good) == (32, 24, 80)
    assert provisional["reference_epoch"] == last_good["reference_epoch"]
    assert provisional["pending_motion"] is None
    assert rig.bridge.position_path.read_bytes() == original
    assert not denied["stopped"] and denied["error"] is None
    assert denied["ledger_sequence"] == 5
    assert _xyz(adjustment["provisional_position"]) == (32, 24, 80)
    assert wire == ["ARM", "PULSEZ 25 DOWN"]

    offset = len(rig.board.writes)
    rig.send("adjust.next")
    rig.send("adjust.commit")
    committed = rig.bridge.snapshot()
    assert committed["phase"] == "review"
    assert committed["adjustment"] is None
    assert committed["ledger_sequence"] == 5
    assert _xyz(committed["position"]) == (32, 24, 80)
    assert json.loads(rig.bridge.position_path.read_text(encoding="utf-8")) == provisional
    assert all(cmd in rig.board.READ_ONLY for cmd in rig.board.writes[offset:])

    target, other = committed["targets"]
    assert target["source"] == "manual" and target["shape"] == "polygon"
    history, = committed["adjustment_history"]
    assert target["manual_adjustments"] == [history]
    assert not other.get("manual_adjustments")
    assert history["target_id"] == "T1" and history["outcome"] == "committed"
    assert history["delta_steps"] == {"x": 32, "y": 24, "z": 80}
    assert _xyz(history["position"]) == (32, 24, 80)
    assert [move["actual_steps"] for move in history["moves"]] == [40, 8, 35, 11, 80, 0]
    assert history["moves"][-1]["reason_code"] == "Z_LIMIT"
    assert history["evidence"] == "firmware_pulse_ledger"
    assert history["physical_effect_verified"] is False
    print(json.dumps({"evidence": "fake_f407", "jogs": trace,
                      "z_down": adjustment["last_move"], "committed": history["delta_steps"]}))


def test_real_adjust_unknown_unarmed_and_stop_emit_no_motion(adjustment_rig):
    rig = adjustment_rig
    rig.send("adjust.enter")
    with pytest.raises(IntentError) as no_reference:
        rig.send("arm")
    assert no_reference.value.code == "POSITION_UNKNOWN"
    assert all(cmd in rig.board.READ_ONLY for cmd in rig.board.writes)

    rig.zero()
    rig.send("jog", {"dx": 1, "dy": 0, "steps": 16})
    unarmed = rig.idle()
    assert unarmed["adjustment"]["last_move"]["reason_code"] == "JOG_NOT_ARMED"
    assert unarmed["ledger_sequence"] == 0
    assert all(cmd in rig.board.READ_ONLY for cmd in rig.board.writes)
    with pytest.raises(IntentError) as unarmed_z:
        rig.send("jog", {"direction": "UP", "steps": 16})
    assert unarmed_z.value.code == "JOG_NOT_ARMED"
    assert all(cmd in rig.board.READ_ONLY for cmd in rig.board.writes)

    rig.send("arm")
    rig.send("jog", {"dx": 1, "dy": 0, "steps": 16})
    pending = rig.wait_for(lambda state: state["confirmation"] is not None)["confirmation"]
    assert all(cmd in rig.board.READ_ONLY for cmd in rig.board.writes)
    rig.send("stop")
    stopped = rig.idle()
    assert stopped["stopped"] and not stopped["armed"]
    assert stopped["ledger_sequence"] == 0
    assert not stopped["position"]["known"]
    assert not stopped["adjustment"]["provisional_position"]["known"]
    assert stopped["adjustment"]["invalidated"]
    for action in ("arm", "adjust.commit"):
        with pytest.raises(IntentError):
            rig.send(action)
    with pytest.raises(IntentError) as stale_confirmation:
        rig.send("confirm", {"id": pending["id"], "answer": True})
    assert stale_confirmation.value.code == "CONFIRM_EXPIRED"
    assert all(cmd in rig.board.READ_ONLY for cmd in rig.board.writes)


def test_real_adjust_z_limit_undo_preserves_known_delta_for_explicit_commit(adjustment_rig):
    rig = adjustment_rig
    rig.zero()
    original = rig.bridge.position_path.read_bytes()
    rig.send("adjust.enter")
    up, _wire = rig.move({"direction": "UP", "steps": 45})
    assert _xyz(up["adjustment"]["provisional_position"]) == (0, 0, 45)
    assert up["ledger_sequence"] == 1
    rig.send("adjust.next")
    rig.send("adjust.cancel")

    pending_undo = rig.bridge.snapshot()["adjustment"]
    assert pending_undo["cancelling"] and pending_undo["remaining_moves"] == 1
    offset = len(rig.board.writes)
    rig.send("arm")
    rig.send("adjust.cancel")
    rig.wait_for(lambda state: state["confirmation"] is not None)
    assert all(cmd in rig.board.READ_ONLY for cmd in rig.board.writes[offset:])
    denied = rig.confirm()
    adjustment = denied["adjustment"]
    assert adjustment["last_move"]["reason_code"] == "Z_LIMIT"
    assert adjustment["last_move"]["actual_steps"] == 0
    assert rig.bridge.adjust_sink.last_result.motion.firmware_rejected
    assert "Z_LIMIT" in adjustment["rollback_blocked"]
    assert not adjustment["cancelling"] and not denied["stopped"]
    assert adjustment["delta_steps"] == {"x": 0, "y": 0, "z": 45}
    assert _xyz(adjustment["provisional_position"]) == (0, 0, 45)
    assert rig.bridge.position_path.read_bytes() == original
    assert denied["ledger_sequence"] == 1
    assert _commands(rig.board.writes[offset:]) == ["ARM", "PULSEZ 45 DOWN"]

    offset = len(rig.board.writes)
    rig.send("adjust.commit")
    committed = rig.bridge.snapshot()
    assert committed["adjustment"] is None
    assert committed["ledger_sequence"] == 1
    assert _xyz(committed["position"]) == (0, 0, 45)
    assert committed["adjustment_history"][-1]["delta_steps"] == {"x": 0, "y": 0, "z": 45}
    assert all(cmd in rig.board.READ_ONLY for cmd in rig.board.writes[offset:])


def test_real_adjust_does_not_open_existing_treatment_and_recheck_capabilities(adjustment_rig):
    rig = adjustment_rig
    rig.zero()
    for action, args, reason in (
        ("clean", {}, "REAL_CLEAN_NOT_SUPPORTED"),
        ("target.spray", {"id": "T1"}, "REAL_JOG_ONLY"),
        ("target.recheck", {"id": "T1"}, "REAL_JOG_ONLY"),
        ("recheck.finish", {}, "REAL_CLEAN_NOT_SUPPORTED"),
        ("recheck.rewash", {}, "REAL_CLEAN_NOT_SUPPORTED"),
    ):
        with pytest.raises(IntentError) as blocked:
            rig.send(action, args)
        assert blocked.value.code == reason
        assert rig.bridge.snapshot()["phase"] == "review"
        assert not rig.bridge.snapshot()["pump"]
        assert all(cmd in rig.board.READ_ONLY for cmd in rig.board.writes)
