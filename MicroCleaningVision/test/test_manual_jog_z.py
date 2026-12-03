"""Standalone Z controller tests. All I/O uses a scripted F103 substitute."""

import json
from queue import Empty, Queue
from threading import Event, Thread

from demo.manual_jog import JogController
from microcleaning.control_system.planning.stage2_position import load_position


F103_HANDSHAKE = ["HELLO", "MCV1|INFO", "MCV1|STATUS"]


class ZBoard:
    def __init__(self):
        self.commands = []
        self.replies = Queue()
        self.opens = 0
        self.sent_override = None
        self.start_error = None
        self.steps = 0
        self.hold_read = False
        self.read_blocked = Event()
        self.resume_read = Event()
        self.before_pulse = lambda: None

    def open(self):
        self.opens += 1
        return self

    def write(self, payload):
        command = payload.decode("ascii").strip()
        self.commands.append(command)
        if command == "HELLO":
            self.replies.put(b"STEP_OK v0.3\r\n")
        elif command == "MCV1|INFO":
            self.replies.put(b"MCV1|ERR|SYSTEM|BAD_FORMAT\r\n")
        elif command == "MCV1|STATUS":
            self.replies.put(b"MCV1|STATUS|ESTOP=0|PUMP=0\r\n")
        elif command.startswith("PULSEZ "):
            self.before_pulse()
            _, count, direction = command.split()
            self.steps = int(count)
            reply = self.start_error or f"STEPZ_START N={count} {direction}"
            self.replies.put(reply.encode("ascii") + b"\r\n")
        elif command == "READZ":
            sent = self.steps if self.sent_override is None else self.sent_override
            reply = f"Z UP=1 DOWN=0 SENT={sent} BUSY={int(self.hold_read)}\r\n"
            self.replies.put(reply.encode("ascii"))
        elif command == "STOP":
            if self.hold_read:
                self.replies.put(b"Z UP=0 DOWN=1 SENT=3 BUSY=0\r\n")
            self.replies.put(b"STEP_STOPPED\r\n")
        else:
            raise AssertionError(command)
        return len(payload)

    def readline(self):
        try:
            reply = self.replies.get_nowait()
        except Empty:
            return b""
        if self.hold_read and b"BUSY=1" in reply:
            self.read_blocked.set()
            if not self.resume_read.wait(5):
                raise TimeoutError("test did not release fake READZ")
        return reply

    def close(self):
        pass


def setup_jog(tmp_path, *, confirm=None):
    board = ZBoard()
    path = tmp_path / "position.json"
    controller = JogController(
        position_path=path, output_root=tmp_path / "jog", serial_factory=board.open,
        confirm=confirm if confirm is not None else lambda request, plan: True,
    )
    return board, path, controller


def receipt(result):
    return json.loads((result.run_dir / "stage2_receipt.json").read_text(encoding="utf-8"))


def test_z_commits_full_segment_only_and_keeps_xy(tmp_path):
    confirmations = []

    def confirm(request, plan):
        confirmations.append((request.lines, plan))
        return True

    board, path, controller = setup_jog(tmp_path, confirm=confirm)
    controller.set_zero(confirmed=True)
    during_pulse = []
    board.before_pulse = lambda: during_pulse.append(load_position(path))
    assert controller.arm()
    up = controller.jog_z("UP", 5000)
    assert up.status == "sent"
    assert (up.position.xy(), up.position.z_steps) == ((0, 0), 5000)
    assert during_pulse[0].status == "MOVING"
    assert during_pulse[0].z_steps is None
    assert confirmations[0] == (("PULSEZ 5000 UP",), {
        "stage2_lines": ("PULSEZ 5000 UP",), "position_z_before": 0, "position_z_after": 5000,
    })
    intent = json.loads((up.run_dir / "stage2_intent.json").read_text(encoding="utf-8"))
    assert intent["human_confirmed"] is True
    assert intent["plan"]["position_z_after"] == 5000
    assert receipt(up)["replies"][-1] == "Z UP=1 DOWN=0 SENT=5000 BUSY=0"

    assert controller.arm()
    down = controller.jog_z("DOWN", 10)
    assert down.status == "sent"
    assert (down.position.xy(), load_position(path).z_steps) == ((0, 0), 4990)
    assert board.commands == [*F103_HANDSHAKE, "PULSEZ 5000 UP", "READZ", *F103_HANDSHAKE, "PULSEZ 10 DOWN", "READZ"]


def test_z_short_segment_is_never_recorded(tmp_path):
    board, path, controller = setup_jog(tmp_path)
    board.sent_override = 3
    controller.set_zero(confirmed=True)
    assert controller.arm()
    move = controller.jog_z("UP", 10)
    assert move.status == "failed"
    assert move.reason_codes == ("INCOMPLETE_MOTION",)
    assert load_position(path).z_steps is None
    assert load_position(path).xy() is None
    output = receipt(move)
    assert output["sent_lines"] == []
    assert output["error"]["stopped"] is True
    assert "Z UP=1 DOWN=0 SENT=3 BUSY=0" in output["replies"]
    assert board.commands == [*F103_HANDSHAKE, "PULSEZ 10 UP", "READZ", "STOP"]


def test_z_rejects_entire_move_beyond_either_boundary(tmp_path):
    confirmations = []
    board, _, controller = setup_jog(tmp_path, confirm=lambda *_: confirmations.append(True) or True)
    controller.set_zero(confirmed=True)
    assert controller.arm()
    assert controller.jog_z("DOWN", 10).reason_codes == ("Z_RANGE",)
    assert not controller.armed
    assert board.opens == 0
    assert confirmations == []
    assert controller.arm()
    assert controller.jog_z("UP", 20000).status == "sent"
    assert controller.arm()
    assert controller.jog_z("UP", 1).reason_codes == ("Z_RANGE",)
    assert controller.get_position().z_steps == 20000
    assert not controller.armed
    assert len(confirmations) == 1
    assert board.commands == [*F103_HANDSHAKE, "PULSEZ 20000 UP", "READZ"]


def test_z_requires_arming_and_a_known_z_reference(tmp_path):
    board, _, controller = setup_jog(tmp_path)
    controller.set_zero(confirmed=True, include_z=False)
    assert controller.get_position().xy() == (0, 0)
    assert controller.jog_z("UP", 10).reason_codes == ("JOG_NOT_ARMED",)
    assert controller.arm()
    assert controller.jog_z("UP", 10).reason_codes == ("POSITION_UNKNOWN",)
    assert not controller.armed
    assert board.opens == 0


def test_z_rejects_over_cap_without_opening_port(tmp_path):
    board, _, controller = setup_jog(tmp_path)
    controller.set_zero(confirmed=True)
    assert controller.arm()
    move = controller.jog_z("UP", 20001)
    assert move.reason_codes == ("JOG_STEPS_OVER_FIRMWARE_CAP",)
    assert not controller.armed
    assert board.opens == 0


def test_z_declined_confirmation_never_opens_port(tmp_path):
    board, _, controller = setup_jog(tmp_path, confirm=lambda *_: "yes")
    controller.set_zero(confirmed=True)
    assert controller.arm()
    move = controller.jog_z("UP", 10)
    assert move.status == "declined"
    assert not controller.armed
    assert board.opens == 0


def test_z_firmware_limit_is_recorded_without_repeating_the_command(tmp_path):
    board, path, controller = setup_jog(tmp_path)
    board.start_error = "ERR: Z_LIMIT"
    controller.set_zero(confirmed=True)
    assert controller.arm()
    move = controller.jog_z("UP", 10)
    assert move.status == "denied"
    assert move.reason_codes == ("Z_LIMIT",)
    assert load_position(path).z_steps == 0
    assert receipt(move)["replies"][-1] == "ERR: Z_LIMIT"
    assert board.commands == [*F103_HANDSHAKE, "PULSEZ 10 UP"]


def test_z_firmware_estop_invalidates_shared_reference(tmp_path):
    board, path, controller = setup_jog(tmp_path)
    board.start_error = "ERR: ESTOP"
    controller.set_zero(confirmed=True)
    assert controller.arm()
    move = controller.jog_z("UP", 10)
    assert move.status == "failed"
    assert move.reason_codes == ("ESTOP",)
    assert load_position(path).z_steps is None
    assert load_position(path).xy() is None
    assert board.commands == [*F103_HANDSHAKE, "PULSEZ 10 UP", "STOP"]


def test_z_stop_uses_same_connection_while_reading_and_blocks_xy(tmp_path):
    board, path, controller = setup_jog(tmp_path)
    board.hold_read = True
    board.sent_override = 3
    controller.set_zero(confirmed=True)
    assert controller.arm()
    results = []
    worker = Thread(target=lambda: results.append(controller.jog_z("UP", 10)), daemon=True)
    worker.start()
    try:
        assert board.read_blocked.wait(5)
        assert not controller.arm()
        assert controller.jog("FWD", None, 10).reason_codes == ("JOG_BUSY",)
        controller.stop()
        assert board.commands[-1] == "STOP"
    finally:
        board.resume_read.set()
        worker.join(5)
    assert not worker.is_alive()
    [move] = results
    assert move.reason_codes == ("OPERATOR_STOPPED",)
    assert receipt(move)["replies"][-2:] == ["Z UP=0 DOWN=1 SENT=3 BUSY=0", "STEP_STOPPED"]
    assert receipt(move)["error"]["stopped"] is True
    assert load_position(path).z_steps is None
    assert board.opens == 1
    assert board.commands == [*F103_HANDSHAKE, "PULSEZ 10 UP", "READZ", "STOP"]
