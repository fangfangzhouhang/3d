"""Knob-only authorization and guarded Z requests through a synthetic PC3 port."""
import json
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import pytest

from power_wire_fixture import PowerLoopback, action_frames, expected_motion
from demo.reporting import _write_json
from demo.web_bridge import Bridge, IntentError, VERSION


@pytest.fixture
def station(tmp_path, monkeypatch):
    clock = [100.0]
    raw = PowerLoopback()
    opener = Mock(side_effect=raw.open)
    (tmp_path / "kiosk.json").write_text(json.dumps({
        "z_upper_limit_fitted": True, "z_lower_limit_fitted": False,
        "z_soft_limit": {"enabled": True, "floor_steps": 0, "max_down_steps": 1000},
    }), encoding="utf8")
    monkeypatch.setattr("serial.Serial", opener)
    bridge = Bridge(tmp_path / "run", mode="real", serial_port="COM983",
                    config_path=tmp_path / "kiosk.json", timeout=2, arm_clock=lambda: clock[0])
    try:
        assert bridge.sink.set_zero(confirmed=True, include_z=True)
        yield bridge, clock, raw, opener
    finally:
        bridge.close()


def send(bridge, intent, args=None):
    request_id = uuid4().hex
    bridge.submit(dict(protocol=VERSION, request_id=request_id, intent=intent, args=args or {}))
    return request_id


def wait(bridge, predicate):
    with bridge.changed:
        assert bridge.changed.wait_for(lambda: predicate(bridge.snapshot()), timeout=4)
        return bridge.snapshot()


def idle(bridge):
    return wait(bridge, lambda state: not state["busy"])


def receipt(state, request_id):
    return next(log for log in state["logs"]
                if log.get("knob_jog", {}).get("request_id") == request_id)


def assert_receipt(log, outcome, requested, actual):
    assert log["knob_jog"]["outcome"] == outcome
    assert log["knob_jog"]["requested_steps"] == requested
    assert log["knob_jog"]["actual_steps"] == actual


@pytest.mark.parametrize(("args","wire","axis","steps","label"), [
    (dict(dx=1,dy=0,steps=320), b"MOVEXY 320 FWD 0 FWD\r\n", "x_steps", 320, "向 +X"),
    (dict(direction="UP",steps=1000), b"PULSEZ 1000 UP\r\n", "z_steps", 1000, "Z+ 上"),
])
def test_live_knob_session_moves_without_human_confirmation(
        station, monkeypatch, args, wire, axis, steps, label):
    bridge, _, raw, _ = station
    human = Mock(side_effect=AssertionError("knob session offered a confirmation"))
    monkeypatch.setattr(bridge.confirm, "_ask", human)
    send(bridge, "arm", {"mode": "session"})
    request_id = send(bridge, "jog", dict(args, source="knob"))
    state = idle(bridge)
    assert human.call_count == 0
    assert state["confirmation"] is None
    assert state["position"][axis] == steps
    assert state["arm_mode"] == "session"
    assert wire in raw.writes
    log = receipt(state, request_id)
    assert_receipt(log, "full", steps, steps)
    assert f"{label} 点动 {steps} 步（1.00 mm）" in log["operator_message"]
    assert "会话内免确认" in log["operator_message"]
    intent = json.loads((bridge.sink.last_result.run_dir / "stage2_intent.json").read_text(encoding="utf-8"))
    assert intent["human_confirmed"] is False
    assert intent["authorization"] == "knob_session"


@pytest.mark.parametrize(("arm","args"), [
    ({}, dict(source="knob", dx=1,dy=0,steps=320)),
    ({"mode":"session"}, dict(dx=1,dy=0,steps=320)),
    ({"mode":"session"}, dict(direction="UP",steps=1000)),
])
def test_non_knob_or_one_shot_keeps_individual_confirmation(station, arm, args):
    bridge, _, raw, opener = station
    send(bridge, "arm", arm)
    request_id = send(bridge, "jog", args)
    pending = wait(bridge, lambda state: state["confirmation"] is not None)["confirmation"]
    assert opener.called and not action_frames(raw.writes)
    send(bridge, "confirm", {"id": pending["id"], "answer": True})
    state = idle(bridge)
    command = "PULSEZ 1000 UP" if "direction" in args else "MOVEXY 320 FWD 0 FWD"
    assert action_frames(raw.writes) == expected_motion(command, guarded_z="direction" in args)
    assert "会话内免确认" not in state["logs"][-1]["operator_message"]
    if "source" in args:
        assert_receipt(receipt(state, request_id), "full", 320, 320)
    else:
        assert "knob_jog" not in state["logs"][-1]


def test_unarmed_knob_jog_cannot_bypass(station):
    bridge, _, raw, opener = station
    request_id = send(bridge, "jog", dict(source="knob", dx=1,dy=0,steps=320))
    state = idle(bridge)
    assert_receipt(receipt(state, request_id), "rejected", 320, None)
    assert bridge.sink.last_result.reason_codes == ("JOG_NOT_ARMED",)
    assert state["confirmation"] is None
    assert not action_frames(raw.writes)


@pytest.mark.parametrize("args", [dict(dx=1,dy=0,steps=320), dict(direction="UP",steps=1000)])
def test_accepted_knob_can_expire_before_worker_claim(station, monkeypatch, args):
    from threading import Event

    bridge, clock, raw, opener = station
    original = bridge.sink.jog
    entered, release = Event(), Event()

    def wait_for_clock(intent):
        entered.set()
        assert release.wait(3)
        return original(intent)

    monkeypatch.setattr(bridge.sink, "jog", wait_for_clock)
    send(bridge, "arm", {"mode":"session"})
    request_id = send(bridge, "jog", dict(args, source="knob"))
    try:
        assert entered.wait(3)
        clock[0] += 15
    finally:
        release.set()
    state = idle(bridge)
    assert_receipt(receipt(state, request_id), "rejected", args["steps"], None)
    assert bridge.sink.last_result.reason_codes == ("JOG_NOT_ARMED",)
    assert state["arm_mode"] is None and state["confirmation"] is None
    assert not action_frames(raw.writes)

@pytest.mark.parametrize(("args", "module"), [
    (dict(dx=1,dy=0,steps=320), "demo.motion_mode"),
    (dict(direction="UP",steps=1000), "demo.manual_jog"),
])
def test_prepared_knob_can_expire_before_opening_link(station, monkeypatch, args, module):
    bridge, clock, raw, opener = station
    monkeypatch.setattr(bridge.confirm, "_ask", Mock(return_value=False))

    def write_then_expire(path: Path, data):
        _write_json(path, data)
        if path.name == "stage2_intent.json" and data.get("authorization") == "knob_session":
            clock[0] += 15

    monkeypatch.setattr(f"{module}._write_json", write_then_expire)
    send(bridge, "arm", {"mode":"session"})
    request_id = send(bridge, "jog", dict(args, source="knob"))
    state = idle(bridge)
    assert_receipt(receipt(state, request_id), "rejected", args["steps"], None)
    assert bridge.sink.last_result.reason_codes == ("JOG_NOT_ARMED",)
    assert state["arm_mode"] is None and state["confirmation"] is None
    assert not action_frames(raw.writes)
    assert state["position"]["known"]


def test_upper_ledger_clipping_and_no_motion_do_not_bypass_the_session(station):
    bridge, clock, raw, _ = station
    send(bridge, "arm", {"mode": "session"})
    send(bridge, "jog", {"source": "knob", "direction": "UP", "steps": 19950})
    assert idle(bridge)["position"]["z_steps"] == 19950
    command = {"source": "knob", "direction": "UP", "steps": 1000}
    first = send(bridge, "jog", command)
    state = idle(bridge)
    log = receipt(state, first)
    assert_receipt(log, "clipped", 1000, 50)
    assert "削边：请求 1000 步，实际 50 步" in log["operator_message"]
    assert state["position"]["z_steps"] == 20000
    assert b"PULSEZ 50 UP\r\n" in raw.writes and b"PULSEZ 1000 UP\r\n" not in raw.writes
    before = action_frames(raw.writes)
    clock[0] += 10
    second = send(bridge, "jog", command)
    state = idle(bridge)
    assert_receipt(receipt(state, second), "at_boundary", 1000, 0)
    assert state["arm_mode"] == "session" and state["arm_idle_remaining_s"] == 5
    assert action_frames(raw.writes) == before
    clock[0] += 5
    assert bridge.snapshot()["arm_mode"] is None


def test_z_software_floor_refuses_whole_overrun_without_clipping(station, monkeypatch):
    bridge, _, raw, _ = station
    monkeypatch.setattr(bridge.confirm, "_ask", Mock(return_value=False))
    send(bridge, "arm", {"mode":"session"})
    send(bridge, "jog", {"source":"knob", "direction":"UP", "steps":50})
    assert idle(bridge)["position"]["z_steps"] == 50
    before = action_frames(raw.writes)
    with pytest.raises(IntentError) as error:
        send(bridge, "jog", {"source":"knob", "direction":"DOWN", "steps":1000})
    assert error.value.code == "Z_SOFT_FLOOR" and "50 步" in str(error.value)
    state = idle(bridge)
    assert state["position"]["z_steps"] == 50 and not state["armed"]
    assert action_frames(raw.writes) == before


def test_z_at_boundary_refuses_motion_and_clears_session(station):
    bridge, clock, raw, _ = station
    send(bridge, "arm", {"mode":"session"})
    before = bridge.snapshot()["ledger_sequence"], bridge.position_path.read_bytes()
    clock[0] += 10
    with pytest.raises(IntentError) as error:
        send(bridge, "jog", {"source":"knob", "direction":"DOWN", "steps":1000})
    assert error.value.code == "Z_SOFT_FLOOR" and "余量0 步" in str(error.value)
    state = idle(bridge)
    assert (state["ledger_sequence"], bridge.position_path.read_bytes()) == before
    assert state["confirmation"] is None and not state["armed"]
    assert not action_frames(raw.writes)


def test_z_knob_does_not_clip_away_firmware_overcap_failure(station):
    bridge, _, raw, opener = station
    send(bridge, "arm", {"mode":"session"})
    with pytest.raises(IntentError) as error:
        send(bridge, "jog", {"source":"knob", "direction":"DOWN", "steps":20001})
    assert error.value.code == "JOG_STEPS_OVER_FIRMWARE_CAP"
    assert bridge.snapshot()["arm_mode"] is None
    assert not action_frames(raw.writes)


def test_z_one_shot_exact_budget_still_requires_its_confirmation(station, monkeypatch):
    bridge, _, raw, opener = station
    with monkeypatch.context() as m:
        m.setattr(bridge.confirm, "_ask", Mock(return_value=False))
        send(bridge, "arm", {"mode":"session"})
        send(bridge, "jog", {"source":"knob", "direction":"UP", "steps":50})
        assert idle(bridge)["position"]["z_steps"] == 50
    send(bridge, "arm")
    before = action_frames(raw.writes)
    request_id = send(bridge, "jog", {"source":"knob", "direction":"DOWN", "steps":50})
    pending = wait(bridge, lambda state: state["confirmation"] is not None)["confirmation"]
    assert "50 步" in "\n".join(pending["lines"])
    assert action_frames(raw.writes) == before
    send(bridge, "confirm", {"id":pending["id"], "answer":True})
    state = idle(bridge)
    assert state["arm_mode"] is None and state["position"]["z_steps"] == 0
    assert_receipt(receipt(state, request_id), "full", 50, 50)
    assert action_frames(raw.writes)[len(before):] == expected_motion("PULSEZ 50 DOWN 50 0 1000", guarded_z=True)


@pytest.mark.parametrize("extras", [
    {"source":"other"},
    {"source":"knob", "dy": 1},
    {"source":"knob", "unknown": "bad parameter"},
])
def test_labeled_entry_rejects_other_sources_or_non_knob_movements(station, extras):
    bridge, _, raw, opener = station
    send(bridge, "arm", {"mode":"session"})
    with pytest.raises(IntentError) as error:
        send(bridge, "jog", dict(dict(dx=1,dy=0,steps=320), **extras))
    assert error.value.code == "INVALID_JOG"
    assert bridge.snapshot()["arm_mode"] is None
    assert not action_frames(raw.writes)
