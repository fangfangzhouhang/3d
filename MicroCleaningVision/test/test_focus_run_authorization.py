"""End-to-end focus consent boundaries, using a fake serial port and synthetic frames only."""
from dataclasses import replace
import json
import re
from threading import Event
from types import SimpleNamespace

import cv2
import pytest

from demo.manual_jog import ARM_SESSION_IDLE_SECONDS, WORKFLOW_IDLE_SECONDS
from demo.web_bridge import IntentError
from test_scan_workflow import send
from test_workflow_focus import START_Z, _pixels
from test_z_soft_limit import GuardedBoard, _focus_target, _raise_z, rig  # noqa: F401 (pytest fixture)


@pytest.fixture(autouse=True)
def offline_only(tmp_path, monkeypatch):
    def reject(*args, **kwargs):
        raise AssertionError("Physical serial access and enumeration are forbidden")

    # Still acquire real OS locks, but never contend with another test's fake COM987.
    monkeypatch.setattr("microcleaning.control_system.serial.resource_lease.DEFAULT_LOCK_DIR",
                        tmp_path / "hardware_locks")
    monkeypatch.setenv("MCV_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr("serial.Serial.open", reject)
    monkeypatch.setattr("serial.tools.list_ports.comports", reject)


class FocusBoard(GuardedBoard):
    """Retain the connection identity and optionally hold a pending movement open."""

    def __init__(self):
        super().__init__()
        self.opens = 0
        self.transfers = []
        self.hold = False
        self.polling = Event()
        self.release = Event()
        self.on_arm = None

    def open(self, **options):
        self.opens += 1
        return super().open(**options)

    def _reply(self, command):
        self.transfers.append((self.opens, command))
        reply = super()._reply(command)
        if command == "ARM" and reply == "ARMED" and self.on_arm:
            self.on_arm()
        return reply

    def _complete(self, axes):
        if not (self.hold and "Z" in self._active):
            super()._complete(axes)

    def readline(self):
        line = super().readline()
        if self.hold and b"BUSY=1" in line:
            self.polling.set()
            if not self.release.wait(6):
                raise TimeoutError("test failed to release a simulated busy reply")
        return line


@pytest.fixture
def focused_rig(rig, monkeypatch):
    b, board = rig(board=FocusBoard())
    _raise_z(b, START_Z)
    pixels = _pixels()
    now = [1000.]
    monkeypatch.setattr(b.controller, "_arm_clock", lambda: now[0])

    def capture(**_):
        sigma = abs(b.sink.position().z_steps - 315) / 18
        image = cv2.GaussianBlur(pixels, (0, 0), max(.1, sigma))
        return SimpleNamespace(frame=image, exposure_us=20000, gain=4)

    with b.lock:
        b._camera_provider = SimpleNamespace(
            preview=lambda: pixels, refresh_capture_frame=capture, capture_settings=lambda: (20000, 4),
            close=lambda: None)
        b._focus_config = replace(b._focus_config, settle_seconds=0.)
        b.state.update(phase="live", camera=True, evidence="camera")
    send(b, "arm", {"mode": "session", "scope": "workflow"})
    board.transfers.clear()
    try:
        yield b, board, now
    finally:
        board.release.set()


def _request(b):
    send(b, "scan.focus")
    with b.changed:
        assert b.changed.wait_for(lambda: b.snapshot()["confirmation"] or not b.worker_busy, timeout=5)
        prompt = b.snapshot()["confirmation"]
        assert prompt, b.snapshot()["scan_focus"]
        assert prompt["kind"] == "motion" and prompt["scope"] == "autofocus"
        return prompt["id"]


def _reply(b, token, approve=True):
    send(b, "confirm", {"id": token, "answer": approve})


def _finish(b):
    # No helper auto-answers any later question. A second prompt fails immediately.
    with b.changed:
        assert b.changed.wait_for(lambda: not b.worker_busy or b.snapshot()["confirmation"], timeout=15)
        state = b.snapshot()
        assert state["confirmation"] is None and not state["busy"], state["confirmation"]
        return state


def _pulses(board):
    return [m for _, m in board.transfers if m.startswith(("PULSEZ ", "MOVEXY "))]


def _failed(state, cause=None):
    focus = state["scan_focus"]
    assert focus["status"] in {"failed", "cancelled"} and focus["Z_focus"] is None, focus
    assert re.search(r"[\u4e00-\u9fff]", focus["message"])
    if cause:
        assert focus["reason"] != "STALE_SCAN_Z" and re.search(cause, focus["message"]), focus


def test_single_consent_retains_board_checks_and_does_not_carry_to_next_run(focused_rig):
    b, board, _ = focused_rig
    first = _request(b)
    assert not _pulses(board)
    _reply(b, first)
    state = _finish(b)
    focus = state["scan_focus"]
    assert focus["status"] == "focused", focus
    assert focus["Z_focus"] == state["position"]["z_steps"]
    report = json.loads((b.root / focus["record"]).read_text(encoding="utf8"))
    assert {"coarse", "fine"} <= {s["phase"] for s in report["samples"]}
    assert report["moves"][-1]["phase"] == "focus_approach"
    pulses = _pulses(board)
    assert len(pulses) == len(report["moves"]) > 3
    assert all(p.startswith("PULSEZ ") for p in pulses)
    intents = [json.loads(path.read_text(encoding="utf8"))
               for path in (b.root / "jog").glob("*/stage2_intent.json")]
    records = sorted((r for r in intents if r.get("authorization") == "autofocus_run"),
                     key=lambda r: r["focus_segment"])
    assert len(records) == len(pulses)
    assert len({r["focus_run_id"] for r in records}) == 1
    assert [r["focus_segment"] for r in records] == list(range(1, len(pulses) + 1))
    assert [r["human_confirmed"] for r in records] == [True] + [False] * (len(pulses) - 1)
    commands = [m for _, m in board.transfers]
    assert commands.count("ARM") == len(pulses)
    start = 0
    for i, cmd in enumerate(commands):
        if cmd.startswith("PULSEZ "):
            segment = commands[start:i]
            arm = segment.index("ARM")
            assert "READZ" in segment[:arm] and "READZ" in segment[arm + 1:]
            if " DOWN " in cmd:
                _, n, _, z, floor, cap = cmd.split()
                assert 0 < int(n) <= min(int(z) - int(floor), int(cap))
            start = i + 1
    second = _request(b)
    assert second != first and _pulses(board) == pulses
    with pytest.raises(IntentError) as stale:
        _reply(b, first)
    assert stale.value.code == "CONFIRM_EXPIRED"
    assert b.snapshot()["confirmation"]["id"] == second
    _reply(b, second, approve=False)
    _failed(_finish(b))
    assert _pulses(board) == pulses


def test_stop_before_approval_revokes_prompt_and_allows_exit(focused_rig):
    b, board, _ = focused_rig
    token = _request(b)
    send(b, "stop")
    with pytest.raises(IntentError) as stale:
        _reply(b, token)
    assert stale.value.code == "CONFIRM_EXPIRED"
    state = _finish(b)
    assert state["stopped"] and not state["armed"] and not _pulses(board)
    assert not any(cmd == "ARM" for _, cmd in board.transfers)
    send(b, "reset")
    assert b.snapshot()["phase"] == "idle"


@pytest.mark.parametrize("revoke", ["stop", "disarm", "idle"])
def test_stop_is_written_on_inflight_port_before_busy_read_returns(focused_rig, revoke):
    b, board, now = focused_rig
    token = _request(b)
    board.hold = True
    _reply(b, token)
    try:
        assert board.polling.wait(4)
        connection, pulse = next(item for item in board.transfers if item[1].startswith("PULSEZ "))
        assert board.safety == "EXECUTING"
        if revoke == "idle":
            now[0] += WORKFLOW_IDLE_SECONDS + 1
            assert not b.snapshot()["armed"]
        else:
            send(b, revoke)
        assert (connection, "STOP") in board.transfers
        assert board.safety == "DISARMED"
    finally:
        board.release.set()
    state = _finish(b)
    assert _pulses(board) == [pulse]
    assert state["stopped"] and not state["armed"] and not state["position"]["known"]
    _failed(state)


@pytest.mark.parametrize("fault", ["loss", "reboot", "upper", "expired"])
def test_guard_changes_after_second_board_arm_before_write(focused_rig, fault):
    b, board, now = focused_rig
    armed = []

    def inject():
        armed.append(True)
        if len(armed) == 2:
            if fault == "loss":
                board.power_loss_count += 1  # Power restored already, but the epoch changed.
            elif fault == "reboot":
                board.boot_id = "5B" * 16
            elif fault == "upper":
                board.up = True
            else:
                now[0] += WORKFLOW_IDLE_SECONDS + 1

    board.on_arm = inject
    _reply(b, _request(b))
    state = _finish(b)
    assert len(armed) == 2 and len(_pulses(board)) == 1
    _failed(state, {"loss": "电源|供电", "reboot": "重启|重新启动", "upper": "上限位",
                    "expired": "超时|过期|授权|武装"}[fault])
    assert not state["armed"]
    if fault in {"loss", "reboot"}:
        assert not state["position"]["known"]
        report = json.loads((b.root / state["scan_focus"]["record"]).read_text(encoding="utf8"))
        assert report["reason"] == "MOTOR_POWER_REFERENCE_LOST"
        assert "重新归零" in report["detail"]
        assert report["motion_reason"]  # Underlying stop result is retained separately.


@pytest.mark.parametrize("interrupt", ["stop", "disarm", "idle", "camera"])
def test_capture_gap_cannot_authorize_the_next_move(focused_rig, interrupt):
    b, board, now = focused_rig
    captured, resume = Event(), Event()
    original = b._camera_provider.refresh_capture_frame

    def hold_frame(**kw):
        # Robust mode takes a stationary baseline before the first consent.
        # Keep injecting this fault in the original inter-move gap.
        if not _pulses(board):
            return original(**kw)
        captured.set()
        if not resume.wait(6):
            raise TimeoutError("test did not release simulated frame")
        if interrupt == "camera":
            raise TimeoutError("对焦取帧超时")
        return original(**kw)

    b._camera_provider.refresh_capture_frame = hold_frame
    _reply(b, _request(b))
    try:
        assert captured.wait(4)
        before = list(_pulses(board))
        assert before
        if interrupt == "idle":
            assert WORKFLOW_IDLE_SECONDS == 600
            now[0] += WORKFLOW_IDLE_SECONDS + 1
        elif interrupt != "camera":
            send(b, interrupt)
    finally:
        resume.set()
    state = _finish(b)
    _failed(state, {"stop": "取消|停止", "disarm": "解除|武装|撤销", "idle": "空闲|超时|过期",
                    "camera": "相机|取帧|超时"}[interrupt])
    assert _pulses(board) == before
    if interrupt != "camera":
        assert not state["armed"]


def test_legacy_target_session_expiring_during_prompt_cannot_start_xy_or_z(rig, monkeypatch):
    b, board = rig(board=FocusBoard())
    target_id = _focus_target(b)
    board.transfers.clear()
    now = [1000.]
    monkeypatch.setattr(b.controller, "_arm_clock", lambda: now[0])
    send(b, "arm", {"mode": "session"})
    send(b, "target.focus", {"id": target_id})
    with b.changed:
        assert b.changed.wait_for(lambda: b.snapshot()["confirmation"], timeout=5)
        prompt = b.snapshot()["confirmation"]
        assert not _pulses(board)
        assert ARM_SESSION_IDLE_SECONDS == 15
        now[0] += ARM_SESSION_IDLE_SECONDS + 1
        with pytest.raises(IntentError) as stale:
            _reply(b, prompt["id"])
        assert stale.value.code == "CONFIRM_EXPIRED"
        assert b.changed.wait_for(lambda: not b.worker_busy, timeout=5)
    state = b.snapshot()
    assert not state["armed"] and not state["confirmation"]
    assert state["target_focus"]["status"] in {"failed", "cancelled"}
    assert not _pulses(board)


def test_soft_cap_tightened_after_prompt_rejects_first_descent(focused_rig, monkeypatch):
    b, board, _ = focused_rig
    token = _request(b)
    # Both normal lookup points now see the stricter safety policy.
    restricted = replace(b.z_soft_limit, max_down_steps=1)
    monkeypatch.setattr(b, "z_soft_limit", restricted)
    monkeypatch.setattr(b.controller, "_z_soft_limit", restricted)
    _reply(b, token)
    state = _finish(b)
    _failed(state, "下行|上限|步数")
    assert not _pulses(board)


def test_fifth_arm_limit_preserves_four_completed_legs_and_partial_curve(focused_rig):
    b, board, _ = focused_rig

    def trip_on_fifth_arm():
        if sum(cmd == "ARM" for _, cmd in board.transfers) == 5:
            board.up = True

    board.on_arm = trip_on_fifth_arm
    _reply(b, _request(b))
    state = _finish(b)
    _failed(state, "上限位")
    assert len(_pulses(board)) == 4
    focus = state["scan_focus"]
    record = json.loads((b.root / focus["record"]).read_text(encoding="utf8"))
    assert record["status"] == "failed" and record["z_focus_um"] is None
    assert record["samples"] == focus["samples"] and record["samples"]
    assert len([m for m in record["moves"] if m["z_um"] is not None]) == 4
    assert record["moves"][-1]["z_um"] is None
