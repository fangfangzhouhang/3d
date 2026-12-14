"""F407 command ordering and confirmed jog acceptance through the real bridge."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import pytest

from demo.web_bridge import Bridge, IntentError, VERSION
from fake_f407 import FakeF407, PoweredF407
from power_wire_fixture import action_frames, expected_motion
from microcleaning.control_system.planning.stage2_axes import dispatch_motion, stage2_stepper
from microcleaning.control_system.planning.stepper_preview import preview_motion
from microcleaning.control_system.safety.motion_gate import (
    MotionRequest,
    approve_motion_gate,
    evaluate_motion,
    new_motion_request_id,
)
from microcleaning.control_system.serial.stage2_link import Stage2SerialLink, Stage2TransmitError


HELLO = b"HELLO\r\n"
INFO = b"MCV1|INFO\r\n"
STATUS = b"MCV1|STATUS\r\n"
ARM = b"ARM\r\n"
STOP = b"STOP\r\n"
READXY = b"READXY\r\n"
READZ = b"READZ\r\n"


def _wire(line: str) -> bytes:
    return (line + "\r\n").encode("ascii")


def _transmit(link: Stage2SerialLink):
    motion = preview_motion(((2.0, 1.0), (1.0, 1.0)), (0,), stage2_stepper())
    dispatch = dispatch_motion(motion, budget=1600)
    request = MotionRequest(
        request_id=new_motion_request_id(),
        task_id="f407-arm-acceptance",
        lines=dispatch.lines,
        position_before_steps=(0, 0),
        start_reference="image_center",
        calibration_ref="cal/mm_per_px.json",
        calibration_sha256="0" * 64,
    )
    decision = approve_motion_gate(request, evaluate_motion(request), confirmed=True)
    return link.transmit(dispatch, request=request, decision=decision)


def _position(state):
    position = state["position"]
    assert position["known"]
    return position["x_steps"], position["y_steps"], position["z_steps"]


def test_f407_consumes_authorization_on_motion_but_not_z_limit_rejection():
    board = FakeF407()
    for command, reply in (
        ("MOVEXY 4 FWD 0 FWD", "ERR: ARM_REQUIRED"),
        ("PULSEZ 7 UP", "ERR: ARM_REQUIRED"),
        ("ARM", "ARMED"),
        ("ARM", "ERR: ARM_REJECTED"),
        ("PULSEZ 3 DOWN", "ERR: Z_LIMIT"),
        ("PULSEZ 7 UP", "STEPZ_START N=7 UP"),
        ("ARM", "ERR: ARM_REJECTED"),
        ("READZ", "Z UP=0 DOWN=0 SENT=7 BUSY=0"),
        ("PULSEZ 9 UP", "ERR: ARM_REQUIRED"),
        ("ARM", "ARMED"),
        ("DISARM", "DISARMED"),
        ("PULSEZ 9 UP", "ERR: ARM_REQUIRED"),
    ):
        assert board.write(_wire(command)) == len(_wire(command))
        assert board.readline() == _wire(reply)


def test_f407_xy_arms_each_segment_after_identifying_board():
    board = FakeF407()
    result = _transmit(Stage2SerialLink(armed=True, serial_factory=board.open))
    assert len(result.sent_lines) == 2
    assert board.writes == [
        HELLO,
        INFO,
        ARM,
        _wire(result.sent_lines[0]),
        READXY,
        ARM,
        _wire(result.sent_lines[1]),
        READXY,
    ]
    assert board.safety == "DISARMED"
    assert board.closed


def test_f407_duplicate_arm_continues_only_after_readonly_status():
    board = FakeF407()
    board.safety = "AUTHORIZED"
    result = _transmit(Stage2SerialLink(armed=True, serial_factory=board.open))
    assert board.replies[2] == b"ERR: ARM_REJECTED\r\n"
    assert board.writes[:5] == [HELLO, INFO, ARM, STATUS, _wire(result.sent_lines[0])]
    assert board.writes.count(ARM) == len(result.sent_lines)
    assert board.writes.count(STATUS) == 1


def test_f407_executing_arm_rejection_sends_no_motion():
    board = FakeF407()
    for command in (ARM, b"MOVEXY 1 FWD 0 FWD\r\n"):
        board.write(command)
        board.readline()
    board.writes.clear()
    board.replies.clear()
    assert board.safety == "EXECUTING"

    with pytest.raises(Stage2TransmitError) as error:
        _transmit(Stage2SerialLink(armed=True, serial_factory=board.open))

    assert not error.value.motion_attempted
    assert error.value.sent_lines == ()
    assert board.writes[:4] == [HELLO, INFO, ARM, STATUS]
    assert b"|SAFETY=EXECUTING|" in board.replies[3]
    assert board.writes[4:] == [STOP]


def test_f407_hard_arm_rejection_sends_no_motion():
    board = FakeF407()
    board.safety = "FAULT_LATCHED"
    with pytest.raises(Stage2TransmitError) as error:
        _transmit(Stage2SerialLink(armed=True, serial_factory=board.open))

    assert not error.value.motion_attempted
    assert error.value.sent_lines == ()
    assert board.writes == [HELLO, INFO, ARM, STOP]
    assert board.replies[2] == b"ERR: FAULT\r\n"


def test_nonready_f407_identity_sends_neither_arm_nor_motion():
    board = FakeF407()
    board.boot_id = "PENDING"
    with pytest.raises(Stage2TransmitError) as error:
        _transmit(Stage2SerialLink(armed=True, serial_factory=board.open))

    assert not error.value.motion_attempted
    assert board.writes == [HELLO, INFO, STOP]


def test_identified_legacy_f103_sends_no_arm():
    class FakeLegacyF103(FakeF407):
        def _reply(self, command):
            if command == "MCV1|INFO":
                return "MCV1|ERR|SYSTEM|BAD_FORMAT"
            if command == "MCV1|STATUS":
                return "MCV1|STATUS|ESTOP=0|PUMP=0"
            assert command != "ARM", "F103 ARM would change pump authorization"
            return super()._reply(command)

        def _motion_denial(self):
            return None

    board = FakeLegacyF103()
    result = _transmit(Stage2SerialLink(armed=True, serial_factory=board.open))
    assert board.writes[:3] == [HELLO, INFO, STATUS]
    assert board.writes[3:] == [_wire(result.sent_lines[0]), READXY, _wire(result.sent_lines[1]), READXY]


def test_f407_does_not_reuse_grant_after_ambiguous_status():
    class AmbiguousStatusF407(FakeF407):
        def _reply(self, command):
            if command == "MCV1|STATUS":
                return "MCV1|STATUS|SAFETY=AUTHORIZED"
            return super()._reply(command)

    board = AmbiguousStatusF407()
    board.safety = "AUTHORIZED"
    with pytest.raises(Stage2TransmitError) as error:
        _transmit(Stage2SerialLink(armed=True, serial_factory=board.open))

    assert not error.value.motion_attempted
    assert board.writes == [HELLO, INFO, ARM, STATUS, STOP]


def test_f407_operator_stop_during_arm_cancels_motion_on_same_port():
    board = FakeF407()
    link = Stage2SerialLink(armed=True, serial_factory=board.open)
    stop_writes = []

    def stop_on_arm(progress):
        if progress["phase"] == "rx" and progress["message"] == "ARMED":
            stop_writes.append(link.request_stop())

    link.on_progress = stop_on_arm
    with pytest.raises(Stage2TransmitError) as error:
        _transmit(link)

    assert stop_writes == [True]
    assert error.value.reason_code == "OPERATOR_STOPPED"
    assert not error.value.motion_attempted
    assert error.value.stopped
    assert board.writes[:3] == [HELLO, INFO, ARM]
    assert board.writes[3:] and set(board.writes[3:]) == {STOP}
    assert board.safety == "DISARMED"


def test_f407_real_bridge_five_confirmed_jogs_and_clean_z_limit(monkeypatch):
    with TemporaryDirectory(prefix="f407_") as root:
        _exercise_bridge(Path(root), monkeypatch)


def _exercise_bridge(tmp_path, monkeypatch):
    board = PoweredF407()
    port_opens = []

    def fake_port(**options):
        port_opens.append(options["port"])
        return board.open(**options)

    monkeypatch.setattr("serial.Serial", fake_port)
    output = tmp_path / "output"
    bridge = Bridge(
        output,
        mode="real",
        config_path=tmp_path / "kiosk.json",
        serial_port="COM987",
        timeout=3,
        tick=0.01,
    )

    def submit(intent, args=None):
        return bridge.submit(
            {"protocol": VERSION, "request_id": str(uuid4()), "intent": intent, "args": args or {}}
        )

    def wait_for(predicate):
        with bridge.changed:
            assert bridge.changed.wait_for(lambda: predicate(bridge.snapshot()), timeout=5)
            return bridge.snapshot()

    def confirm():
        pending = wait_for(lambda state: state["confirmation"] is not None)["confirmation"]
        submit("confirm", {"id": pending["id"], "answer": True})
        return wait_for(lambda state: not state["busy"])

    try:
        submit("zero")
        assert _position(confirm()) == (0, 0, 0)
        assert board.writes and not action_frames(board.writes)

        motions = (
            ({"dx": 1, "dy": 0, "steps": 32}, (32, 0, 0), "MOVEXY 32 FWD 0 FWD", READXY),
            ({"dx": -1, "dy": 0, "steps": 16}, (-16, 0, 0), "MOVEXY 16 REV 0 FWD", READXY),
            ({"dx": 0, "dy": 1, "steps": 24}, (0, 24, 0), "MOVEXY 0 FWD 24 FWD", READXY),
            ({"dx": 0, "dy": -1, "steps": 12}, (0, -12, 0), "MOVEXY 0 FWD 12 REV", READXY),
            ({"direction": "UP", "steps": 100}, (0, 0, 100), "PULSEZ 100 UP", READZ),
        )
        for sequence, (args, delta, command, query) in enumerate(motions, start=1):
            before = _position(bridge.snapshot())
            offset = len(action_frames(board.writes))
            submit("arm")
            submit("jog", args)
            wait_for(lambda state: state["confirmation"] is not None)
            assert len(action_frames(board.writes)) == offset

            after = confirm()
            assert not after["stopped"] and after["error"] is None
            assert tuple(new - old for old, new in zip(before, _position(after))) == delta
            assert after["ledger_sequence"] == sequence
            assert action_frames(board.writes)[offset:] == expected_motion(command)

        before_denial = _position(bridge.snapshot())
        offset = len(action_frames(board.writes))
        submit("arm")
        # Missing configuration must be blocked on the host before ARM.
        with pytest.raises(IntentError) as error:
            submit("jog", {"direction": "DOWN", "steps": 25})
        assert error.value.code == "Z_SOFT_CONFIG"
        denied = bridge.snapshot()
        assert not denied["armed"] and denied["confirmation"] is None
        assert not denied["stopped"] and denied["error"] is None
        assert _position(denied) == before_denial == (16, 12, 100)
        assert denied["ledger_sequence"] == len(motions)
        assert len(action_frames(board.writes)) == offset
        assert set(port_opens) == {"COM987"}
        assert board.writes.count(ARM) == len(motions)
        assert board.safety == "DISARMED"

        receipts = [
            json.loads(path.read_text(encoding="utf-8"))
            for path in (output / "jog").glob("*/stage2_receipt.json")
        ]
        assert [receipt["status"] for receipt in receipts].count("sent") == len(motions)
        assert len(receipts) == len(motions)  # No fabricated receipt for an unsent command.
    finally:
        bridge.close()
