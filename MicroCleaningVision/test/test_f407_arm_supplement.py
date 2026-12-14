"""Repeated session-armed jog acceptance through the real bridge with FakeF407."""

from __future__ import annotations

import json
from uuid import uuid4

import pytest

from demo.web_bridge import Bridge, IntentError, VERSION
from fake_f407 import PoweredF407
from power_wire_fixture import action_frames, expected_motion
from microcleaning.control_system.planning.stage2_position import load_position


def test_f407_session_twenty_jogs_then_five_after_new_zero(tmp_path, monkeypatch):
    board = PoweredF407()
    opened_ports = []

    def open_fake_port(**options):
        opened_ports.append(options["port"])
        return board.open(**options)

    monkeypatch.setattr("serial.Serial", open_fake_port)
    bridge = Bridge(
        tmp_path / "bridge",
        mode="real",
        config_path=tmp_path / "kiosk.json",
        serial_port="COM987",
        timeout=3,
        tick=0.01,
    )
    trace = []

    def submit(intent, args=None):
        return bridge.submit(
            {"protocol": VERSION, "request_id": str(uuid4()), "intent": intent, "args": args or {}}
        )

    def wait_for(predicate):
        with bridge.changed:
            assert bridge.changed.wait_for(
                lambda: predicate(bridge.snapshot()), timeout=5
            ), bridge.snapshot()
            return bridge.snapshot()

    def position(state):
        ledger = state["position"]
        assert ledger["known"]
        return ledger["x_steps"], ledger["y_steps"], ledger["z_steps"]

    def expect_refusal(code, intent, args):
        with pytest.raises(IntentError) as error:
            submit(intent, args)
        assert error.value.code == code

    def assert_unarmed():
        assert not bridge.snapshot()["armed"]
        assert bridge.snapshot()["arm_mode"] is None
        before = list(action_frames(board.writes))
        submit("jog", {"dx": 1, "dy": 0, "steps": 10, "source": "knob"})
        wait_for(lambda state: not state["busy"])
        assert bridge.sink.last_result.reason_codes == ("JOG_NOT_ARMED",)
        expect_refusal("JOG_NOT_ARMED", "jog", {"direction": "UP", "steps": 10, "source": "knob"})
        assert action_frames(board.writes) == before

    def confirm_new_zero(sequence):
        before = list(action_frames(board.writes))
        submit("zero")
        pending = wait_for(lambda state: state["confirmation"] is not None)["confirmation"]
        expect_refusal("BUSY", "arm", {"mode": "session"})
        expect_refusal("BUSY", "jog", {"dx": 1, "dy": 0, "steps": 10, "source": "knob"})
        expect_refusal("BUSY", "jog", {"direction": "UP", "steps": 10, "source": "knob"})
        assert action_frames(board.writes) == before
        submit("confirm", {"id": pending["id"], "answer": True})
        state = wait_for(lambda state: not state["busy"])
        assert position(state) == (0, 0, 0)
        assert state["ledger_sequence"] == sequence
        assert not state["armed"]
        assert action_frames(board.writes) == before
        return state["position"]["reference_epoch"]

    def run_round(round_number, initial_sequence, reference_epoch, moves):
        before = list(action_frames(board.writes))
        submit("arm", {"mode": "session"})
        assert bridge.snapshot()["arm_mode"] == "session"
        assert action_frames(board.writes) == before

        expected = [0, 0, 0]
        for sequence, (axis, signed_steps) in enumerate(moves, start=initial_sequence + 1):
            steps = abs(signed_steps)
            expected["XYZ".index(axis)] += signed_steps
            direction = "FWD" if signed_steps > 0 else "REV"
            if axis == "X":
                args = {"dx": 1 if signed_steps > 0 else -1, "dy": 0, "steps": steps}
                command, readback = f"MOVEXY {steps} {direction} 0 FWD", "READXY"
            elif axis == "Y":
                args = {"dx": 0, "dy": 1 if signed_steps > 0 else -1, "steps": steps}
                command, readback = f"MOVEXY 0 FWD {steps} {direction}", "READXY"
            else:
                assert axis == "Z" and signed_steps > 0
                args = {"direction": "UP", "steps": steps}
                command, readback = f"PULSEZ {steps} UP", "READZ"

            wire_start = len(action_frames(board.writes))
            submit("jog", {**args, "source": "knob"})
            state = wait_for(lambda state: not state["busy"])
            assert not state["stopped"] and state["error"] is None
            assert state["armed"] and state["arm_mode"] == "session"
            assert state["confirmation"] is None
            assert state["position"]["reference_epoch"] == reference_epoch
            assert state["ledger_sequence"] == sequence
            assert position(state) == tuple(expected)
            recorded = load_position(bridge.position_path)
            assert (recorded.x_steps, recorded.y_steps, recorded.z_steps) == tuple(expected)
            assert recorded.reference_epoch == reference_epoch

            result = bridge.sink.last_result
            assert result.status == "sent" and result.knob_session
            receipt = json.loads((result.run_dir / "stage2_receipt.json").read_text(encoding="utf-8"))
            assert receipt["status"] == "sent"
            assert tuple(receipt["position_after"][key] for key in ("x_steps", "y_steps", "z_steps")) == tuple(expected)

            wire = action_frames(board.writes)[wire_start:]
            assert wire == expected_motion(command)
            commands = [frame.decode("ascii").strip() for frame in wire]
            assert readback in commands
            assert board.safety == "DISARMED"
            assert board.writes.count(b"ARM\r\n") == sequence
            trace.append({"round": round_number, "ledger_sequence": sequence, "position_steps": position(state),
                          "delta_steps": {axis.lower(): signed_steps}, "wire": commands})

        return tuple(expected)

    try:
        expect_refusal("POSITION_UNKNOWN", "arm", {"mode": "session"})
        assert_unarmed()
        first_reference = confirm_new_zero(sequence=0)
        first_round = [move for z_steps in (10, 20, 30, 40)
                       for move in (("X", 24), ("Y", -18), ("X", -24), ("Y", 18), ("Z", z_steps))]
        assert run_round(1, 0, first_reference, first_round) == (0, 0, 100)

        submit("disarm")
        assert_unarmed()
        second_reference = confirm_new_zero(sequence=20)
        assert second_reference != first_reference
        assert_unarmed()
        second_round = (("X", -16), ("Y", 12), ("X", 16), ("Y", -12), ("Z", 15))
        assert run_round(2, 20, second_reference, second_round) == (0, 0, 15)

        assert len(trace) == 25
        assert board.writes.count(b"ARM\r\n") == 25
        assert len(opened_ports) >= 25 and set(opened_ports) == {"COM987"}
        print(json.dumps({"evidence": "fake_f407", "physical_effect_verified": False, "jogs": trace}))
    finally:
        bridge.close()
