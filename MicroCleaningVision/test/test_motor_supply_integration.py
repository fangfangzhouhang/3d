"""Offline real-route supply, loss, restart and focus-first integration tests."""
from dataclasses import replace
from types import SimpleNamespace

import cv2
import pytest

from demo.web_bridge import IntentError
from fake_f407 import FakeF407
from test_scan_workflow import answer_until_idle, fixture_scan_plan, send
from test_workflow_focus import _pixels
from test_z_soft_limit import GuardedBoard, _config, _raise_z, rig
from demo.xy_scan import MockScanCamera


def lose(board):
    board.motor_power = False
    board.power_loss_count += 1
    board.safety = "DISARMED"


def changed(bridge, predicate):
    with bridge.changed:
        assert bridge.changed.wait_for(lambda: predicate(bridge.snapshot()), timeout=5)
        return bridge.snapshot()


@pytest.mark.parametrize("kind", ["off", "old", "unknown-boot", "bad-loss"])
def test_cannot_arm_without_verified_supply(rig, kind):
    board = GuardedBoard()
    if kind == "off":
        board.motor_power = False
    elif kind == "old":
        board = FakeF407()
    elif kind == "unknown-boot":
        board.boot_id = "UNAVAILABLE"
    else:
        board.power_loss_count = 4294967296
    b, _ = rig(board=board)
    s = b.snapshot()
    assert s["motor_power_required"] and not s["armed"]
    assert s["motor_power"] is (False if kind == "off" else None)
    for arm in [{}, {"mode": "session"}, {"mode": "session", "scope": "workflow"}]:
        with pytest.raises(IntentError, match="电机电源未接通" if kind == "off" else "电机电源信号未知"):
            send(b, "arm", arm)
    assert not any(x.startswith((b"ARM", b"PULSEZ", b"MOVEXY")) for x in board.writes)


@pytest.mark.parametrize("change", ["off", "blink", "reboot", "lost_serial"])
def test_idle_poll_drops_every_grant_and_both_coordinates(rig, change):
    b, board = rig()
    _raise_z(b)
    send(b, "arm", {"mode": "session"})
    original = board._reply
    if change == "reboot":
        board.boot_id = "AB" * 16
    elif change == "lost_serial":
        def gone(command):
            raise OSError("offline fixture link interrupted")
        board._reply = gone
    else:
        lose(board)
        board.motor_power = change == "blink"
    s = changed(b, lambda snap: not snap["armed"] and not snap["position"]["known"])
    assert not b.sink.position().known
    assert s["z_soft_limit"]["remaining_steps"] is None and "归零" in s["motor_power_reason"]
    if change == "off":
        assert "电机电源未接通" in s["motor_power_reason"]
    board.motor_power = True
    board._reply = original
    b.refresh_z_limits()
    with pytest.raises(IntentError, match="重新归零"):
        send(b, "arm")
    send(b, "zero")
    s, _ = answer_until_idle(b)
    assert s["position"]["known"] and not s["armed"]
    with pytest.raises(IntentError, match="武装"):
        send(b, "jog", dict(direction="UP", steps=1))
    send(b, "arm")
    assert b.snapshot()["armed"]
    assert board.motions() == ["PULSEZ 120 UP"]


def test_waiting_confirmation_loses_supply_no_motion_and_stale_reply(rig):
    b, board = rig()
    _raise_z(b)
    send(b, "arm")
    send(b, "jog", dict(direction="DOWN", steps=10))
    prompt = changed(b, lambda s: s["confirmation"])["confirmation"]
    lose(board)
    s = changed(b, lambda s: s["motor_power"] is False and not s["busy"])
    assert not s["position"]["known"] and not s["armed"]
    with pytest.raises(IntentError) as denial:
        send(b, "confirm", {"id": prompt["id"], "answer": True})
    assert denial.value.code == "CONFIRM_EXPIRED"
    assert board.motions() == ["PULSEZ 120 UP"]


@pytest.mark.parametrize("direction", ["DOWN", "UP", "XY"])
@pytest.mark.parametrize("recovered", [False, True])
def test_inflight_loss_invalidates_ledger_and_requires_new_zero_then_arm(rig, direction, recovered):
    b, board = rig()
    _raise_z(b)
    original = board._reply
    def drop_after_start(command):
        result = original(command)
        if command.startswith(("PULSEZ", "MOVEXY")):
            lose(board)
            board.motor_power = recovered
        return result
    board._reply = drop_after_start
    send(b, "arm", {"mode": "session"})
    args = dict(steps=11, dx=1, dy=0) if direction == "XY" else dict(steps=11, direction=direction)
    send(b, "jog", args)
    s, questions = answer_until_idle(b)
    assert len(questions) == 1 and len(board.motions()) == 2
    assert b"STOP\r\n" in board.writes and not s["armed"]
    assert not s["position"]["known"] and not b.sink.position().known
    assert s["position"]["z_steps"] is None and "归零" in s["motor_power_reason"]
    board._reply = original
    board.motor_power = True
    b.refresh_z_limits()
    assert not b.snapshot()["armed"]
    with pytest.raises(IntentError):
        send(b, "arm")
    send(b, "zero")
    s, _ = answer_until_idle(b)
    assert s["position"]["known"] and not s["armed"]
    send(b, "arm")
    assert b.snapshot()["armed"]


def test_recheck_at_arm_rejects_drop_before_next_background_poll(rig):
    b, board = rig()
    _raise_z(b)
    lose(board)
    with pytest.raises(IntentError, match="电机电源未接通"):
        send(b, "arm")
    assert not b.snapshot()["position"]["known"]


def _prepare_origin(b, plan):
    stack = _pixels()
    world = MockScanCamera(plan)
    heights = []

    def sample(*, timeout, full_resolution=False, **kw):
        pos = b.sink.position()
        if b.state["scan_focus"]["status"] == "focused":
            tile = plan.tiles[len(heights)]
            assert pos.xy() == (tile.x_steps, -tile.y_steps)
            heights.append(pos.z_steps)
            return SimpleNamespace(frame=world.capture(tile))
        assert pos.xy() == (0, 0)
        sigma = abs(pos.z_steps - 315) / 18
        frame = cv2.GaussianBlur(stack, (0, 0), max(.1, sigma))
        return SimpleNamespace(frame=frame, exposure_us=20000, gain=4)

    with b.lock:
        b._camera_provider = SimpleNamespace(preview=lambda: stack, refresh_capture_frame=sample,
                                             capture_settings=lambda: (20000, 4), close=lambda: None)
        b._focus_config = replace(b._focus_config, settle_seconds=0.0)
        b.state.update(phase="live", camera=True, evidence="camera")
    _raise_z(b, 300)
    send(b, "arm", {"mode": "session", "scope": "workflow"})
    return heights


def test_new_focus_order_real_route_soft_floor_then_fixed_z_scan(rig, monkeypatch):
    plan = fixture_scan_plan(monkeypatch)
    b, board = rig()
    heights = _prepare_origin(b, plan)
    assert b.snapshot()["focus_requirements"]["preflight_reason"] == ""
    send(b, "scan.focus")
    s, asked = answer_until_idle(b, timeout=45)
    f = s["scan_focus"]
    assert f["status"] == "focused", f
    assert len(asked) == 1 and len(board.motions()) - 1 > 1
    assert all(m.startswith("PULSEZ ") for m in board.motions())
    downs = [m.split() for m in board.motions() if " DOWN" in m]
    assert downs and all(len(a) == 6 and 0 < int(a[1]) <= min(100, int(a[3])-20) for a in downs)
    count = len(board.motions())
    send(b, "detect", dict(size_mm=3, focus_first=True))
    s, asked = answer_until_idle(b, timeout=45)
    assert s["phase"] == "review" and s["workflow"]["order"] == "focus_first"
    assert len(asked) == plan.total - 1 and heights == [f["z_steps"]] * plan.total
    assert all(x.startswith("MOVEXY ") for x in board.motions()[count:])


@pytest.mark.parametrize("limits, reason", [(_config(floor=201), "余量"), (_config(cap=99), "上限"),
                                             (_config(enabled=False), "未启用")])
def test_origin_denial_has_human_reason_and_no_xy_or_down(rig, monkeypatch, limits, reason):
    plan = fixture_scan_plan(monkeypatch)
    b, board = rig(limits)
    _prepare_origin(b, plan)
    with pytest.raises(IntentError, match=reason):
        send(b, "scan.focus")
    assert reason in b.snapshot()["focus_requirements"]["preflight_reason"]
    assert board.motions() == ["PULSEZ 300 UP"]
    send(b, "scan.skipFocus")
    assert b.snapshot()["scan_focus"]["status"] == "skipped"


class ResidualZ(GuardedBoard):
    """A command issued by a previous bridge is still moving independently."""
    residual_busy = False

    def _reply(self, command):
        if self.residual_busy and command == "READZ":
            return super()._reply(command).replace("BUSY=0", "BUSY=1")
        return super()._reply(command)


@pytest.mark.parametrize("phase", ["startup", "zero-confirm", "armed", "motion-confirm"])
def test_unowned_z_motion_requires_new_stationary_zero(rig, phase):
    board = ResidualZ()
    board.residual_busy = phase == "startup"
    b, _ = rig(board=board)
    if phase == "zero-confirm":
        send(b, "zero")
        prompt = changed(b, lambda s: s["confirmation"])["confirmation"]
        board.residual_busy = True
        send(b, "confirm", dict(id=prompt["id"], answer=True))
        changed(b, lambda s: not s["busy"])
    elif phase in ("armed", "motion-confirm"):
        _raise_z(b)
        send(b, "arm", {"mode": "session"})
        if phase == "motion-confirm":
            send(b, "jog", dict(direction="DOWN", steps=9))
            prompt = changed(b, lambda s: s["confirmation"])["confirmation"]
        board.residual_busy = True
        b.refresh_z_limits()
        changed(b, lambda s: not s["busy"])
        if phase == "motion-confirm":
            with pytest.raises(IntentError) as stale:
                send(b, "confirm", dict(id=prompt["id"], answer=True))
            assert stale.value.code == "CONFIRM_EXPIRED"
    for intent in ("zero", "arm"):
        with pytest.raises(IntentError, match="Z 轴仍在运动") as err:
            send(b, intent)
        assert err.value.code == "Z_BUSY"
    state = b.snapshot()
    assert state["motor_power"] is True and not state["armed"] and not state["confirmation"]
    assert not state["position"]["known"] and not b.sink.position().known
    assert state["z_soft_limit"]["remaining_steps"] is None
    board.residual_busy = False
    b.refresh_z_limits()
    with pytest.raises(IntentError, match="重新归零"):
        send(b, "arm")
    assert not b.sink.position().known
    send(b, "zero")
    state, prompts = answer_until_idle(b)
    assert len(prompts) == 1 and state["position"]["known"] and not state["armed"]
    send(b, "arm")
    assert b.snapshot()["armed"]
    assert board.motions() == (["PULSEZ 120 UP"] if phase in ("armed", "motion-confirm") else [])


@pytest.mark.parametrize("direction", ["DOWN", "UP"])
def test_sampled_upper_cancels_waiting_z_confirmation_even_after_release(rig, direction):
    b, board = rig()
    _raise_z(b)
    send(b, "arm")
    send(b, "jog", dict(direction=direction, steps=9))
    prompt = changed(b, lambda s: s["confirmation"])["confirmation"]
    board.up = True
    b.refresh_z_limits()
    board.up = False
    changed(b, lambda s: not s["busy"])
    b.refresh_z_limits()
    with pytest.raises(IntentError) as stale:
        send(b, "confirm", dict(id=prompt["id"], answer=True))
    assert stale.value.code == "CONFIRM_EXPIRED"
    assert not b.snapshot()["armed"] and board.motions() == ["PULSEZ 120 UP"]
