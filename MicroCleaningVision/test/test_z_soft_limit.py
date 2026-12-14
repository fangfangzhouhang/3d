"""Offline real-route acceptance. All ports and image sources are test doubles."""
from dataclasses import replace
import json
from types import SimpleNamespace

import cv2
import pytest

from demo.web_bridge import Bridge, IntentError
from demo.z_soft_limit import ZSoftLimit
from fake_f407 import PoweredF407
from test_scan_workflow import answer_until_idle, send
from test_workflow_focus import _pixels, _prepare_target


def _config(floor=20, cap=100, enabled=True):
    return dict(z_upper_limit_fitted=True, z_lower_limit_fitted=False, run_archive_dir=None,
                z_soft_limit=dict(enabled=enabled, floor_steps=floor, max_down_steps=cap))


class GuardedBoard(PoweredF407):
    """Legacy parser is untouched. A guarded descent is a distinct request."""

    up = False

    def _reply(self, command):
        if command == "READZ" and self.up:
            return super()._reply(command).replace("UP=0", "UP=1")
        return super()._reply(command)

    def _pulsez(self, fields):
        if len(fields) != 6 or fields[2] != "DOWN":
            return super()._pulsez(fields)
        denied = self._motion_denial()
        if denied:
            return denied
        n, z, floor, cap = (int(fields[i]) for i in (1, 3, 4, 5))
        if self.up or not (1 <= n <= min(z - floor, cap) and 0 <= floor < z <= 20000):
            return "ERR: Z_LIMIT"
        self._active = {"Z": n}
        self.safety = "EXECUTING"
        return f"STEPZ_START N={n} DOWN"

    def motions(self):
        return [m.decode().strip() for m in self.writes if m.startswith((b"PULSEZ ", b"MOVEXY "))]


@pytest.fixture
def rig(tmp_path, monkeypatch):
    bridges = []

    def start(config=None, board=None):
        board = board or GuardedBoard()
        monkeypatch.setattr("serial.Serial", board.open)
        config_path = tmp_path / "kiosk.json"
        config_path.write_text(json.dumps(config or _config()), encoding="utf-8")
        bridge = Bridge(tmp_path / "isolated", mode="real", serial_port="COM987",
                        config_path=config_path, tick=.01, timeout=6)
        bridges.append(bridge)
        return bridge, board

    yield start
    for bridge in bridges:
        bridge.close()


def _raise_z(bridge, z=120):
    send(bridge, "zero")
    state, asked = answer_until_idle(bridge)
    assert state["position"]["z_steps"] == 0 and len(asked) == 1
    send(bridge, "arm")
    send(bridge, "jog", dict(direction="UP", steps=z))
    state, asked = answer_until_idle(bridge)
    assert state["position"]["z_steps"] == z and len(asked) == 1


@pytest.mark.parametrize("setting,value", [
    ("floor_steps", -1), ("floor_steps", 20000), ("floor_steps", False),
    ("floor_steps", 2.0), ("max_down_steps", None), ("max_down_steps", True),
    ("max_down_steps", "10"), ("max_down_steps", 0), ("max_down_steps", 20001),
    ("enabled", 1),
])
def test_malformed_config_fails_closed(setting, value):
    cfg = _config()
    cfg["z_soft_limit"][setting] = value
    policy = ZSoftLimit.from_config(cfg, lambda: False)
    assert policy.required and not policy.enabled
    assert policy.check({})[0] == "Z_SOFT_CONFIG"


@pytest.mark.parametrize("up,down", [(False, False), (True, True), (1, False), (True, 0)])
def test_sensor_claim_cannot_be_derived_from_software(up, down):
    policy = ZSoftLimit.from_config({**_config(), "z_upper_limit_fitted": up, "z_lower_limit_fitted": down},
                                   lambda: False)
    assert policy.required and not policy.enabled


def test_no_guess_and_no_synthetic_lower_sensor(rig):
    bridge, board = rig(_config(enabled=False))
    _raise_z(bridge)
    state = bridge.snapshot()
    assert state["z_limit_fitted"] == {"up": True, "down": False}
    assert state["z_limits"] == {"up": False}
    assert not state["z_soft_limit"]["enabled"]
    send(bridge, "arm")
    with pytest.raises(IntentError, match="未启用"):
        send(bridge, "jog", dict(direction="DOWN", steps=1))
    assert board.motions() == ["PULSEZ 120 UP"]


def test_inclusive_floor_and_confirm_then_no_more_descent(rig):
    bridge, board = rig()
    _raise_z(bridge)
    state = bridge.snapshot()
    assert state["z_soft_limit"] == dict(enabled=True, floor_steps=20, max_down_steps=100,
                                          remaining_steps=100, ready=True, reason="")
    assert state["z_limits"] == {"up": False}
    with pytest.raises(IntentError) as home:
        send(bridge, "home_z")
    assert home.value.code == "Z_HOME_NOT_ENABLED"
    send(bridge, "arm")
    send(bridge, "jog", dict(direction="DOWN", steps=100))
    with bridge.changed:
        assert bridge.changed.wait_for(lambda: bridge.snapshot()["confirmation"], timeout=4)
        assert board.motions() == ["PULSEZ 120 UP"]
    state, asked = answer_until_idle(bridge)
    assert len(asked) == 1
    assert board.motions() == ["PULSEZ 120 UP", "PULSEZ 100 DOWN 120 20 100"]
    assert state["position"]["z_steps"] == 20 and state["position"]["known"]
    assert not state["armed"] and not state["z_soft_limit"]["ready"]
    assert state["z_soft_limit"]["remaining_steps"] == 0
    send(bridge, "arm")
    with pytest.raises(IntentError, match="余量.*0 步"):
        send(bridge, "jog", dict(direction="DOWN", steps=1))
    assert len(board.motions()) == 2


@pytest.mark.parametrize("height,n,code", [(75, 56, "Z_SOFT_FLOOR"), (200, 101, "Z_SOFT_CAP")])
@pytest.mark.parametrize("knob", [True, False])
def test_reject_request_without_clipping_or_splitting(rig, height, n, code, knob):
    bridge, board = rig()
    _raise_z(bridge, height)
    send(bridge, "arm", {"mode": "session"})
    with pytest.raises(IntentError) as error:
        send(bridge, "jog", dict(direction="DOWN", steps=n, **({"source": "knob"} if knob else {})))
    assert error.value.code == code
    assert f"{height - 20} 步" in str(error.value)
    state = bridge.snapshot()
    assert not state["armed"] and state["position"]["z_steps"] == height
    assert not state["confirmation"] and len(board.motions()) == 1


def test_unknown_and_negative_margin_and_restart(rig):
    bridge, board = rig()
    assert not bridge.snapshot()["position"]["known"]
    assert bridge.snapshot()["z_soft_limit"]["remaining_steps"] is None
    assert bridge.controller.arm()
    result = bridge.controller.jog_z("DOWN", 1)
    assert result.reason_codes == ("POSITION_UNKNOWN",) and "归零" in result.message
    send(bridge, "zero")
    state, _ = answer_until_idle(bridge)
    assert "低于软件下界 20 步" in state["z_soft_limit"]["reason"]
    assert board.motions() == []
    _raise_z(bridge)
    bridge.close()
    again, new_board = rig()
    assert not again.snapshot()["position"]["known"]
    with pytest.raises(IntentError, match="归零"):
        send(again, "arm")
    assert new_board.motions() == []


def test_knob_session_and_adjustment_inverse_both_guarded(rig):
    bridge, board = rig()
    _raise_z(bridge)
    send(bridge, "arm", {"mode": "session"})
    send(bridge, "jog", dict(direction="DOWN", steps=1, source="knob"))
    state, asked = answer_until_idle(bridge)
    assert not asked and state["position"]["z_steps"] == 119
    assert board.motions()[-1] == "PULSEZ 1 DOWN 120 20 100"
    send(bridge, "adjust.enter")
    send(bridge, "arm")
    send(bridge, "jog", dict(direction="UP", steps=21))
    state, _ = answer_until_idle(bridge)
    assert state["z_soft_limit"]["remaining_steps"] == 120
    send(bridge, "adjust.next")
    send(bridge, "adjust.cancel")
    send(bridge, "arm")
    send(bridge, "adjust.cancel")
    state, asked = answer_until_idle(bridge)
    assert len(asked) == 1 and state["adjustment"] is None
    assert board.motions()[-1] == "PULSEZ 21 DOWN 140 20 100"
    assert state["position"]["z_steps"] == 119


def test_undo_cannot_bypass_cap_or_trap_operator(rig):
    bridge, board = rig()
    _raise_z(bridge)
    send(bridge, "adjust.enter")
    send(bridge, "arm")
    send(bridge, "jog", dict(direction="UP", steps=101))
    answer_until_idle(bridge)
    send(bridge, "adjust.next")
    send(bridge, "adjust.cancel")
    send(bridge, "arm")
    send(bridge, "adjust.cancel")
    state, asked = answer_until_idle(bridge)
    assert not asked and "单次最多 100 步" in state["adjustment"]["rollback_blocked"]
    assert not state["adjustment"]["cancelling"]
    assert board.motions() == ["PULSEZ 120 UP", "PULSEZ 101 UP"]


@pytest.mark.parametrize("signal", [None, True])
def test_upper_unknown_or_triggered_never_moves(rig, signal):
    bridge, board = rig()
    _raise_z(bridge)
    send(bridge, "arm")
    with bridge.lock:
        bridge._z_limits = {"up": signal}
        with pytest.raises(IntentError, match="上限位") as denial:
            send(bridge, "jog", dict(direction="DOWN", steps=10))
        assert "100 步" in str(denial.value)
    assert len(board.motions()) == 1


def _focus_target(bridge):
    pixels = _pixels()
    # Synthetic focus stack. A sharp peak at 315 steps, no camera or SDK.
    def capture(**_):
        sigma = abs(bridge.sink.position().z_steps - 315) / 18
        frame = cv2.GaussianBlur(pixels, (0, 0), max(.1, sigma))
        return SimpleNamespace(frame=frame, exposure_us=20000, gain=4)

    with bridge.lock:
        bridge._camera_provider = SimpleNamespace(
            preview=lambda: pixels, refresh_capture_frame=capture, capture_settings=lambda: (20000, 4),
            close=lambda: None)
        bridge._focus_config = replace(bridge._focus_config, settle_seconds=0.0)
    return _prepare_target(bridge, pixels)


@pytest.mark.parametrize("floor,cap,reason", [(201, 100, "当前余量 99 步"), (20, 99, "软件上限 99 步")])
def test_focus_preflight_rejects_before_xy(rig, floor, cap, reason):
    bridge, board = rig(_config(floor=floor, cap=cap))
    target = _focus_target(bridge)
    send(bridge, "arm", {"mode": "session"})
    requirement = bridge.snapshot()["focus_requirements"]
    assert not requirement["down_ready"] and reason in requirement["down_reason"]
    with pytest.raises(IntentError, match=reason):
        send(bridge, "target.focus", {"id": target})
    assert board.motions() == ["PULSEZ 300 UP"]


def test_real_route_focus_uses_budget_without_claiming_a_lower_switch(rig):
    bridge, board = rig()
    target = _focus_target(bridge)
    send(bridge, "arm", {"mode": "session"})
    requirement = bridge.snapshot()["focus_requirements"]
    assert not requirement["lower_limit_fitted"] and requirement["down_ready"]
    send(bridge, "target.focus", {"id": target})
    state, answered = answer_until_idle(bridge)
    moves = board.motions()[1:]
    assert len(answered) == 1 and len(moves) > 1
    assert any(m.startswith("MOVEXY ") for m in moves)
    down = [m.split() for m in moves if " DOWN" in m]
    assert down and all(len(m) == 6 and int(m[1]) <= min(100, int(m[3]) - 20) for m in down)
    assert state["target_focus"]["status"] == "focused", state["target_focus"]
    assert state["position"]["known"] and state["position"]["z_steps"] == state["target_focus"]["Z_focus"]


@pytest.mark.parametrize("fault", ["upper_at_final_count", "disconnect", "board_reset"])
def test_interrupted_down_invalidates_reference(rig, fault):
    class Interrupted(GuardedBoard):
        def _reply(self, command):
            issued = any(" DOWN " in line for line in self.motions())
            if issued and command == "READZ":
                if fault == "disconnect":
                    raise OSError("offline injected disconnect")
                if fault == "board_reset":
                    self.boot_id = "5B" * 16
                if fault == "upper_at_final_count":
                    # Signal already released by the time READZ was taken.
                    result = super()._reply(command)
                    self.safety = "FAULT_LATCHED"
                    return result
            return super()._reply(command)

    bridge, board = rig(board=Interrupted())
    _raise_z(bridge)
    send(bridge, "arm", {"mode": "session"})
    send(bridge, "jog", dict(direction="DOWN", steps=40))
    state, _ = answer_until_idle(bridge)
    assert state["stopped"] and not state["position"]["known"] and not state["armed"]
    assert state["z_soft_limit"]["remaining_steps"] is None
    if fault == "disconnect":
        assert state["motor_power"] is None and state["z_limits"] == {"up": None}
    assert board.motions() == ["PULSEZ 120 UP", "PULSEZ 40 DOWN 120 20 100"]
    assert b"STOP\r\n" in board.writes


@pytest.mark.parametrize("setting", ["on", "disabled", "missing"])
@pytest.mark.parametrize("released", [False, True])
def test_up_limit_on_last_pulse_is_not_recorded_as_success(rig, setting, released):
    class Hit(GuardedBoard):
        def _reply(self, command):
            if self._active.get("Z") and command == "READZ":
                result = super()._reply(command)
                self.safety = "FAULT_LATCHED"
                return result if released else result.replace("UP=0", "UP=1")
            return super()._reply(command)

    cfg = _config(enabled=setting == "on")
    if setting == "missing":
        del cfg["z_soft_limit"]
    bridge, board = rig(config=cfg, board=Hit())
    send(bridge, "zero")
    answer_until_idle(bridge)
    send(bridge, "arm")
    send(bridge, "jog", dict(direction="UP", steps=120))
    state, _ = answer_until_idle(bridge)
    assert state["stopped"] and not state["position"]["known"]
    assert not state["armed"] and board.motions() == ["PULSEZ 120 UP"]


def test_stop_before_confirmation_never_dispatches_down(rig):
    bridge, board = rig()
    _raise_z(bridge)
    send(bridge, "arm", {"mode": "session"})
    send(bridge, "jog", dict(direction="DOWN", steps=20))
    with bridge.changed:
        pending = bridge.changed.wait_for(lambda: bridge.snapshot()["confirmation"], timeout=4)
    assert pending
    send(bridge, "stop")
    with pytest.raises(IntentError) as error:
        send(bridge, "confirm", dict(id=pending["id"], answer=True))
    assert error.value.code == "CONFIRM_EXPIRED"
    state, _ = answer_until_idle(bridge)
    assert not state["position"]["known"] and not state["armed"]
    assert board.motions() == ["PULSEZ 120 UP"]


@pytest.mark.parametrize("arm_args", [{}, {"mode": "session"}])
def test_revoked_after_confirm_before_write_never_dispatches_down(rig, arm_args):
    bridge, board = rig()
    _raise_z(bridge)
    original = board.readline

    def revoke():
        # The serial write lock is released before the ARM reply is read.
        result = original()
        if result.strip() == b"ARMED":
            bridge.controller.disarm("OFFLINE_TEST")
        return result

    board.readline = revoke
    send(bridge, "arm", arm_args)
    send(bridge, "jog", dict(direction="DOWN", steps=20))
    state, asked = answer_until_idle(bridge)
    assert len(asked) == 1 and not state["armed"]
    assert board.motions() == ["PULSEZ 120 UP"]
    assert state["position"]["z_steps"] == 120
