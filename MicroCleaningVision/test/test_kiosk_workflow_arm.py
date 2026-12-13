"""Six-step software authorization. Real workers, isolated Mock board, no devices."""

import json
import threading
import time
from unittest.mock import patch

import pytest

from demo.web_bridge import Bridge, IntentError
from microcleaning.control_system.serial.stage2_link import Stage2SerialLink
from test_kiosk_integrity import action, offline
from test_scan_workflow import fixture_scan_plan, send
from test_web_bridge_arm_session import FakeClock
from test_workflow_end_to_end import _scan_and_annotate
from test_workflow_focus import START_Z


@pytest.fixture
def station(tmp_path, offline):
    # Advance only the software idle timer. The independent dialog keeps its
    # production deadline, and the worker must still wait for an actual answer.
    clock = FakeClock()
    bridge = Bridge(tmp_path, mode="mock", arm_clock=clock, tick=.01)
    try:
        assert bridge.confirm.timeout == 20
        yield bridge, clock
    finally:
        bridge.close()


@pytest.fixture
def live(station):
    b, clock = station
    action(b, "zero")
    action(b, "camera.open")
    action(b, "arm", mode="session", scope="workflow")
    return b, clock


@pytest.fixture
def visit(station, monkeypatch):
    b, clock = station
    targets, _, _ = _scan_and_annotate(b, fixture_scan_plan(monkeypatch))
    key = targets[0]["id"]
    action(b, "workflow.step", step=3)
    action(b, "workflow.adaptive", enabled=True)
    action(b, "arm", mode="session")
    action(b, "jog", direction="UP", steps=START_Z)
    assert action(b, "target.focus", id=key)["target_focus"]["status"] == "focused"
    action(b, "workflow.step", step=4)
    action(b, "adjust.enter")
    action(b, "adjust.exit")
    assert action(b, "workflow.step", step=5)["workflow"]["ready"]
    # Set up an actual nonzero return, independent of the scan-to-visit
    # continuity case in test_kiosk_six. A zero-distance visit proves nothing.
    action(b, "arm", mode="session")
    action(b, "jog", dx=1, dy=0, steps=32)
    return b, clock, key


def pending(b):
    with b.changed:
        assert b.changed.wait_for(lambda: b.snapshot()["confirmation"] is not None, timeout=4)
        request = b.snapshot()["confirmation"]
        assert request["kind"] == "motion"
        assert 0 < request["expires_at"] - time.time() <= 20.1
        return request["id"]


def settle(b):
    # Never auto-confirm anything after the interruption under test.
    with b.changed:
        assert b.changed.wait_for(lambda: not b.worker_busy, timeout=5)
        state = b.snapshot()
        assert state["confirmation"] is None
        return state


def xyz(position):
    return tuple(position[k] for k in ("x_steps", "y_steps", "z_steps"))


def checkpoint(b):
    pos = b.snapshot()["position"]
    assert pos["known"] and None not in xyz(pos)
    return len(b.serial.writes), xyz(pos), b.serial.position, b.serial.z_sent


def motion(b, start):
    return [line for line in b.serial.writes[start:]
            if line.startswith((b"MOVEXY ", b"PULSEZ", b"MCV1|PUMP|"))]


def unmoved(b, before, state):
    start, ledger, board_xy, board_z = before
    assert motion(b, start) == [], (ledger, xyz(state["position"]), b.serial.writes[start:])
    assert (b.serial.position, b.serial.z_sent) == (board_xy, board_z)
    assert b.serial.pending == (0, 0) and b.serial._z_pending == 0
    if state["stopped"]:
        # STOP deliberately invalidates the human reference. Never fabricate
        # known coordinates to make the pre/post comparison pass.
        assert not state["position"]["known"]
    else:
        assert state["position"]["known"] and xyz(state["position"]) == ledger
        assert xyz(b.sink.position().to_dict()) == ledger


def confirm(b, token):
    send(b, "confirm", {"id": token, "answer": True})


def reject_replay(b, token):
    # send() supplies a fresh request_id, so this tests the stale confirmation
    # itself, independently of transport de-duplication.
    with pytest.raises(IntentError) as caught:
        confirm(b, token)
    assert caught.value.code == "CONFIRM_EXPIRED"


def test_scope_activity_and_idle_boundary(live):
    b, clock = live
    assert b.snapshot()["arm_scope"] == "workflow"
    assert b.snapshot()["arm_idle_remaining_s"] == 600
    clock.advance(599.75)
    assert b.snapshot()["armed"]
    send(b, "workflow.activity")
    assert b.snapshot()["arm_idle_remaining_s"] == 600
    for _ in range(4):
        clock.advance(149)
        assert b.snapshot()["armed"]
    clock.advance(3.75)
    assert b.snapshot()["armed"]
    clock.advance(.25)
    assert not b.snapshot()["armed"]
    assert b.snapshot()["arm_idle_remaining_s"] is None
    with pytest.raises(IntentError) as expired:
        send(b, "workflow.activity")
    assert expired.value.code == "NOT_ARMED" and not b.snapshot()["armed"]


def test_reset_cannot_transfer_arm_to_another_workflow(live):
    b, _ = live
    assert not action(b, "reset")["armed"]
    action(b, "zero")
    assert not action(b, "camera.open")["armed"]


def test_real_20_second_dialog_expires_without_revoking_workflow(live, request):
    b, _ = live
    before = checkpoint(b)
    started = time.monotonic()
    send(b, "jog", {"dx": 1, "dy": 0, "steps": 32})
    token = pending(b)
    # No time patching: let the production confirmation bridge expire this
    # request. The software authorization clock is independent and unexpired.
    with b.changed:
        assert b.changed.wait_for(lambda: not b.worker_busy, timeout=24)
    elapsed = time.monotonic() - started
    assert 20 <= elapsed < 25
    state = settle(b)
    assert state["armed"] and state["arm_scope"] == "workflow"
    with patch.object(b.confirm, "reply", wraps=b.confirm.reply) as reply:
        reject_replay(b, token)
        reply.assert_not_called()
    unmoved(b, before, state)
    request.node.user_properties.append(("dialog_elapsed_s", round(elapsed, 3)))


def test_exit_while_confirming_does_not_keep_or_restore_grant(live):
    b, _ = live
    before = checkpoint(b)
    send(b, "jog", {"direction": "UP", "steps": 32})
    old = pending(b)
    # The six-step home and script-exit buttons both use this exact intent.
    send(b, "disarm")
    reject_replay(b, old)
    state = settle(b)
    assert not state["armed"]
    unmoved(b, before, state)
    action(b, "arm", mode="session", scope="workflow")
    reject_replay(b, old)
    unmoved(b, before, b.snapshot())


def test_no_implicit_grant_before_scan_or_on_adjustment_exit(station, monkeypatch):
    b, _ = station
    action(b, "zero")
    with pytest.raises(IntentError) as rejected:
        send(b, "arm", {"mode": "session", "scope": "workflow"})
    assert rejected.value.code == "WORKFLOW_NOT_READY" and not b.snapshot()["armed"]
    _scan_and_annotate(b, fixture_scan_plan(monkeypatch))
    action(b, "disarm")
    assert not action(b, "adjust.enter")["armed"]
    assert not action(b, "adjust.exit")["armed"]


def test_still_active_after_old_15s_timer_and_late_in_session(visit, request):
    b, clock, key = visit
    before = checkpoint(b)
    clock.advance(575)
    send(b, "workflow.visit", {"id": key})
    token = pending(b)
    # Cross the retired 15-second threshold on both clocks. The actual
    # production dialog must still be open, with the original token.
    start = time.monotonic()
    time.sleep(17)
    clock.advance(17)
    waiting = b.snapshot()
    assert waiting["armed"] and waiting["arm_idle_remaining_s"] == 583
    assert waiting["confirmation"]["id"] == token
    elapsed = time.monotonic() - start
    assert 17 <= elapsed < 20
    confirm(b, token)
    state = settle(b)
    event = state["workflow"]["visits"][-1]
    assert event["id"] == key and event["arrived"] and not event.get("error")
    assert xyz(state["position"]) == xyz(event["destination"])
    assert xyz(event["start"]) == before[1] != xyz(event["destination"])
    assert len(motion(b, before[0])) == 1
    assert state["armed"] and state["arm_scope"] == "workflow"
    request.node.user_properties.append(("late_confirmation", json.dumps({
        "wall_s": round(elapsed, 3), "dialog_timeout_s": b.confirm.timeout,
        "idle_remaining_s": waiting["arm_idle_remaining_s"], "arrived": event["arrived"],
        "moves": len(motion(b, before[0])), "ledger_after": xyz(state["position"]),
    })))


@pytest.mark.parametrize("cause", ["idle", "disarm", "stop"])
def test_revoked_visit_never_reaches_board_or_approved_reply(visit, cause, request):
    b, clock, key = visit
    before = checkpoint(b)
    send(b, "workflow.visit", {"id": key})
    token = pending(b)
    event = b.snapshot()["workflow"]["visits"][-1]
    assert xyz(event["start"]) == before[1] != xyz(event["destination"])
    with patch.object(b.confirm, "reply", wraps=b.confirm.reply) as reply:
        if cause == "idle":
            clock.advance(600)
            # No intervening snapshot: the confirmation path itself must
            # notice expiry even while the 20-second dialog is still open.
        else:
            send(b, cause)
            if cause == "stop":
                # STOP has its own cancellation path. It may issue a negative
                # reply; the subsequent expired confirmation must issue none.
                assert all(call.args == (False,) for call in reply.call_args_list)
                reply.reset_mock()
        code = None
        try:
            confirm(b, token)
        except IntentError as error:
            code = error.code
        state = settle(b)
        request.node.user_properties.append(("revoked_visit", json.dumps({
            "cause": cause, "confirm": code, "reply_calls": reply.call_count,
            "ledger_before": before[1], "ledger_after": xyz(state["position"]),
            "known_after": state["position"]["known"], "board_before": before[2],
            "board_after": b.serial.position, "moves": len(motion(b, before[0])),
        })))
        unmoved(b, before, state)
        assert not state["armed"] and code == "CONFIRM_EXPIRED"
        reply.assert_not_called()
    failed = state["workflow"]["visits"][-1]
    assert not failed["arrived"] and failed.get("error")
    assert failed["result"]["reasons"] == ["motion_interrupted"]
    if cause != "idle":
        return

    action(b, "arm", mode="session")
    reject_replay(b, token)
    unmoved(b, before, b.snapshot())
    send(b, "workflow.visit", {"id": key})
    retry = pending(b)
    assert retry != token
    reject_replay(b, token)
    assert b.snapshot()["confirmation"]["id"] == retry
    assert motion(b, before[0]) == []
    confirm(b, retry)
    state = settle(b)
    old, new = state["workflow"]["visits"][-2:]
    assert old == failed and new["id"] == failed["id"] == key
    assert new["visit_id"] != failed["visit_id"]
    assert new["arrived"] and not new.get("error")
    assert xyz(state["position"]) == xyz(new["destination"])
    assert len(motion(b, before[0])) == 1
    reject_replay(b, retry)
    assert len(motion(b, before[0])) == 1
    request.node.user_properties.append(("fresh_retry", json.dumps({
        "same_target": old["id"] == new["id"], "arrived": new["arrived"],
        "destination": xyz(new["destination"]), "ledger_after": xyz(state["position"]),
        "moves": len(motion(b, before[0])), "history_retained": old == failed,
    })))


def test_partial_return_reports_already_sent_leg(visit):
    b, clock, key = visit
    action(b, "jog", dx=0, dy=1, steps=8)
    start, position, _, _ = checkpoint(b)
    send(b, "workflow.visit", {"id": key})
    confirm(b, pending(b))
    second = pending(b)
    assert len(motion(b, start)) == 1
    clock.advance(600)
    reject_replay(b, second)
    state = settle(b)
    event = state["workflow"]["visits"][-1]
    assert not event["arrived"] and len(motion(b, start)) == 1
    assert xyz(state["position"]) == (event["destination"]["x_steps"], *position[1:])
    assert "已中止" not in event["error"] and "已有走位下发" in event["error"]


@pytest.mark.parametrize("axis", ["xy", "z"])
def test_revoke_after_confirm_before_actual_write(live, monkeypatch, axis):
    b, clock = live
    before = checkpoint(b)
    entered, release = threading.Event(), threading.Event()
    original = Stage2SerialLink._exchange

    def hold_before_write(link, payload):
        if payload.startswith((b"MOVEXY ", b"PULSEZ ")):
            entered.set()
            assert release.wait(5), "test did not release the worker"
        return original(link, payload)

    monkeypatch.setattr(Stage2SerialLink, "_exchange", hold_before_write)
    args = dict(dx=1, dy=0, steps=32) if axis == "xy" else dict(direction="UP", steps=32)
    send(b, "jog", args)
    token = pending(b)
    try:
        confirm(b, token)
        assert entered.wait(4), "worker never reached the real dispatch boundary"
        if axis == "xy":
            clock.advance(600)  # No UI poll to revoke on the worker's behalf.
        else:
            send(b, "disarm")
    finally:
        release.set()
    state = settle(b)
    unmoved(b, before, state)
    assert not state["armed"]
    reject_replay(b, token)
