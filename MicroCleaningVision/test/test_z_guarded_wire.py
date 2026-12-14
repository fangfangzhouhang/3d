"""Offline serial transcripts only. Never open a port."""
from contextlib import contextmanager

import pytest

from fake_f407 import FakeF407
from microcleaning.control_system.orchestration.hardware_executor import execute_z_jog
from microcleaning.control_system.planning.stage2_position import (
    begin_motion, load_position, record_completed, set_zero,
)
from microcleaning.control_system.planning.stage2_axes import dispatch_motion, stage2_stepper
from microcleaning.control_system.planning.stepper_preview import preview_motion
from microcleaning.control_system.safety.motion_gate import (
    MotionRequest, approve_motion_gate, evaluate_motion, new_motion_request_id,
)
from microcleaning.control_system.serial.stage2_link import Stage2SerialLink, Stage2TransmitError
from microcleaning.control_system.serial.stage2_protocol import (
    Stage2ProtocolError, encode_guarded_down, f407_boot_id, parse_stage2_reply,
)


class Board(FakeF407):
    def __init__(self, fault=None):
        super().__init__()
        self.fault = fault
        self.inside_guard = False

    def _reply(self, command):
        launched = any(line.startswith(b"PULSEZ ") for line in self.writes)
        if command == "MCV1|INFO":
            if self.fault == "legacy":
                return "ERR: BAD_CMD"
            if launched and self.fault == "reboot":
                self.boot_id = "AB" * 16
        if command == "MCV1|STATUS":
            if self.fault == "legacy":
                return "MCV1|STATUS|ESTOP=0|PUMP=0"
            if self.fault == "last-edge":
                self.safety = "FAULT_LATCHED"
            if self.fault == "bad-status":
                return "MCV1|STATUS|SAFETY=DISARMED"
        if command == "ARM" and self.fault == "arm-off":
            return "ERR: POWER_OFF"
        if command == "READZ":
            original = super()._reply(command).split(" POWER=", 1)[0]
            if self.fault == "no-signal":
                return original
            if self.safety == "AUTHORIZED" and self.fault == "arm-loss":
                return original + " POWER=1 LOSS=1"
            if self.safety == "AUTHORIZED" and self.fault == "after-arm":
                return original + " POWER=0 LOSS=1"
            if self.fault == "before" or (launched and self.fault == "upper"):
                return f"Z UP=1 DOWN=0 SENT={7 if launched else 0} BUSY=0 POWER=1 LOSS=0"
            if launched and self.fault == "lost":
                raise OSError("disconnected")
            power = int(not (self.fault == "off" or (launched and self.fault == "power-loss")))
            losses = int(launched and self.fault == "brownout")
            return original + f" POWER={power} LOSS={losses}"
        if command.startswith("PULSEZ "):
            assert self.inside_guard and command == "PULSEZ 7 DOWN 10 3 7"
            assert self.safety == "AUTHORIZED"
            if self.fault == "write-off":
                return "ERR: POWER_OFF"
            if self.fault == "rc2":
                return super()._reply(command)
            if self.fault == "credit":
                return "ERR: Z_REFERENCE"
            self.safety = "EXECUTING"
            self._active["Z"] = 7
            return "STEPZ_START N=7 DOWN"
        return super()._reply(command)

    @contextmanager
    def dispatch(self):
        self.inside_guard = True
        try:
            yield
        finally:
            self.inside_guard = False


def run(tmp_path, fault=None, observer=None):
    board = Board(fault)
    path = tmp_path / "ledger.json"
    set_zero(path)
    up = ("PULSEZ 10 UP",)
    begin_motion(path, up, run_id="setup", motion_id="up")
    before = record_completed(path, up, run_id="setup", motion_id="up")
    req = MotionRequest("id", "trial", ("PULSEZ 7 DOWN",), before.xy(), "human_zero")

    def link_started(link):
        if link is not None and fault != "no-lock":
            link.motion_write_guard = board.dispatch
            link.motor_power_guard = observer

    def check():
        assert board.inside_guard and board.writes[-1] == b"READZ\r\n"
        return fault != "revoked"

    result = execute_z_jog(position_path=path, position_before=before, request=req,
                           direction="DOWN", steps=7, port=None, baudrate=115200, timeout=.1,
                           serial_factory=board.open, on_link=link_started, soft_down=(3, 7),
                           write_guard=check)
    assert board.closed and result.position == load_position(path)
    return result, [b.decode().strip() for b in board.writes]


def test_exact_budget_and_floor(tmp_path):
    result, writes = run(tmp_path)
    assert result.error is None and result.position.z_steps == 3
    assert result.sent_lines == ("PULSEZ 7 DOWN 10 3 7",)
    pair = ["MCV1|INFO", "READZ"]
    assert writes == ["HELLO", "MCV1|INFO", *pair, "ARM", *pair, *result.sent_lines,
                      *pair, "MCV1|STATUS", "MCV1|INFO"]


@pytest.mark.parametrize("args", [
    (8, 10, 3, 8), (7, 10, 3, 6), (1, 0, 0, 1), (1, 2, -1, 2),
    (1, 20001, 0, 1), (1, None, 0, 1), (True, 2, 0, 1), (1, 2, False, 1), (1, 2, 0, 1.0),
])
def test_invalid_wire_budget_never_encodes(args):
    with pytest.raises(Stage2ProtocolError):
        encode_guarded_down(*args)


@pytest.mark.parametrize("fault", ["revoked", "before", "legacy", "no-lock", "off", "no-signal",
                                   "arm-off", "arm-loss", "after-arm"])
def test_no_motion_after_revocation_unsafe_limit_or_missing_guard(tmp_path, fault):
    result, writes = run(tmp_path, fault)
    assert result.error and not result.error.motion_attempted
    assert not any(w.startswith("PULSEZ") for w in writes)
    if fault == "revoked":
        assert result.position.z_steps == 10
        assert writes[-4:] == ["ARM", "MCV1|INFO", "READZ", "STOP"]


@pytest.mark.parametrize("fault", ["upper", "lost", "last-edge", "bad-status", "credit", "rc2", "reboot",
                                   "brownout", "power-loss", "write-off"])
def test_no_success_or_legacy_retry_on_inconsistent_completion(tmp_path, fault):
    result, writes = run(tmp_path, fault)
    assert result.error and result.error.motion_attempted
    assert not result.position.known and result.position.z_steps is None
    assert [w for w in writes if w.startswith("PULSEZ")] == ["PULSEZ 7 DOWN 10 3 7"]
    assert writes[-1] == "STOP" and not result.sent_lines


@pytest.mark.parametrize("sample", [" POWER=1", " POWER=1 LOSS=-1", " POWER=0 LOSS=4294967296", " POWER=2 LOSS=4"])
def test_malformed_power_never_implies_on(sample):
    with pytest.raises(Stage2ProtocolError):
        parse_stage2_reply("Z UP=0 DOWN=0 SENT=0 BUSY=0" + sample)


def test_read_power_is_read_only_and_binds_complete_identity():
    board = Board()
    report = Stage2SerialLink(connection=board).read_motor_power()
    assert report.motor_power is True and report.power_loss_count == 0
    assert report.boot_id == board.boot_id
    assert board.writes == [b"MCV1|INFO\r\n", b"READZ\r\n"]
    assert f407_boot_id("BOOT=" + board.boot_id) is None
    assert parse_stage2_reply(report.raw).boot_id is None
    old = Stage2SerialLink(connection=Board("no-signal")).read_motor_power()
    assert old.motor_power is None and old.power_loss_count is None


@pytest.mark.parametrize("fault", ["arm-off", "write-off", "lost"])
def test_failure_invokes_unknown_observer_without_overwriting_ledger(tmp_path, fault):
    events = []
    result, writes = run(tmp_path, fault, lambda report: events.append(report) or True)
    assert events and events[-1] is None
    assert result.error and not result.position.known and writes[-1] == "STOP"


def _xy(link):
    motion = preview_motion(((2., 1.), (1., 1.)), (0,), stage2_stepper())
    dispatch = dispatch_motion(motion, budget=1600)
    request = MotionRequest(new_motion_request_id(), "pc3-test", dispatch.lines, (0, 0),
                            "image_center", calibration_ref="cal/test.json", calibration_sha256="0" * 64)
    decision = approve_motion_gate(request, evaluate_motion(request), confirmed=True)
    return link.transmit(dispatch, request=request, decision=decision)


class XYBoard(Board):
    """Loss may coincide with the last XY pulse or be gone by the next poll."""

    def _reply(self, command):
        launched = any(line.startswith(b"MOVEXY ") for line in self.writes)
        if self.fault == "unidentified" and command == "MCV1|INFO":
            self.boot_id = "UNAVAILABLE"
        if self.fault == "reset" and command == "MCV1|INFO" and launched:
            self.boot_id = "BE" * 16
        if self.fault == "after-arm-reset" and command == "MCV1|INFO" and self.safety == "AUTHORIZED":
            self.boot_id = "BA" * 16
        if command.startswith("MOVEXY ") and self.fault == "write-off":
            return "ERR: POWER_OFF"
        if launched and command == "READXY" and self.fault == "busy-drop":
            return "STEP2 X=1 BX=1 Y=0 BY=0"
        if launched and command == "READZ":
            if self.fault == "disconnect":
                raise OSError("wire lost")
            if self.fault in {"brownout", "busy-drop"}:
                return "Z UP=0 DOWN=0 SENT=0 BUSY=0 POWER=1 LOSS=1"
        return super()._reply(command)


@pytest.mark.parametrize("fault,armed,started", [
    ("off", False, False), ("no-signal", False, False), ("unidentified", False, False),
    ("arm-off", True, False), ("after-arm", True, False), ("arm-loss", True, False),
    ("after-arm-reset", True, False), ("write-off", True, True), ("disconnect", True, True),
    ("busy-drop", True, True), ("brownout", True, True), ("reset", True, True),
])
def test_xy_halts_at_first_untrusted_power_or_reboot(fault, armed, started):
    board, events = XYBoard(fault), []
    link = Stage2SerialLink(armed=True, serial_factory=board.open)
    link.motion_write_guard = board.dispatch

    def observe(report):
        assert not board.inside_guard
        events.append(report)
        return True  # Even a permissive observer cannot suppress the protocol's own checks.

    link.motor_power_guard = observe
    with pytest.raises(Stage2TransmitError) as caught:
        _xy(link)
    assert caught.value.motion_attempted is started
    assert board.writes.count(b"ARM\r\n") == int(armed)
    assert sum(w.startswith(b"MOVEXY ") for w in board.writes) == int(started)
    assert board.writes[-1] == b"STOP\r\n"
    assert events
    if fault in {"disconnect", "write-off", "arm-off", "unidentified"}:
        assert events[-1] is None
    if fault == "off":
        assert events[-1].motor_power is False


@pytest.mark.parametrize("at", ["arm", "move"])
def test_dispatch_cancelled_before_arm_or_move(at):
    board, events = XYBoard(), []
    link = Stage2SerialLink(armed=True, serial_factory=board.open)
    link.motor_power_guard = lambda report: events.append(report) or True

    @contextmanager
    def dispatch():
        if at == "arm" or b"ARM\r\n" in board.writes:
            raise PermissionError("JOG_AUTHORIZATION_REVOKED")
        yield

    link.motion_write_guard = dispatch
    with pytest.raises(Stage2TransmitError) as caught:
        _xy(link)
    assert not caught.value.motion_attempted and caught.value.in_flight_line is None
    assert caught.value.reason_code == "JOG_AUTHORIZATION_REVOKED"
    assert events and None not in events  # Withdrawal is not an electrical fault.
    assert not any(w.startswith(b"MOVEXY ") for w in board.writes)
    assert (b"ARM\r\n" in board.writes) is (at == "move")
    assert board.writes[-1] == b"STOP\r\n"


def test_xy_checks_power_between_segments():
    board, events = XYBoard(), []
    link = Stage2SerialLink(armed=True, serial_factory=board.open)
    link.motion_write_guard = board.dispatch
    link.motor_power_guard = lambda report: events.append(report) or True
    result = _xy(link)
    assert len(result.sent_lines) == 2 and len(events) == 6
    assert all(p.boot_id == board.boot_id and p.motor_power is True for p in events)
