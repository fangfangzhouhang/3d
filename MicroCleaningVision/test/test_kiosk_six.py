"""Six-step acceptance. Only explicit Mock and in-process substitutes."""
import json
from pathlib import Path

import pytest

from demo.web_bridge import Bridge, IntentError
from microcleaning.vision.recheck_ledger import read_ledger
from test_scan_workflow import answer_until_idle, fixture_scan_plan, send
from test_workflow_end_to_end import _scan_and_annotate, _digest
from test_workflow_focus import START_Z


def setup_scan(root, monkeypatch):
    bridge = Bridge(root, tick=.01, timeout=6)
    try:
        targets, directory, hashes = _scan_and_annotate(bridge, fixture_scan_plan(monkeypatch))
        return bridge, targets[0]["id"], directory, hashes
    except Exception:
        bridge.close()
        raise


def test_scan_to_force_continue_seals_history(tmp_path, monkeypatch):
    b, key, directory, hashes = setup_scan(tmp_path, monkeypatch)
    try:
        send(b, "workflow.align")
        state, _ = answer_until_idle(b)
        aligned = state["workflow"]["alignment"]
        assert aligned["for_positioning"] is False and (aligned["success"] or aligned["reason"])
        assert {name: _digest(directory / name) for name in hashes} == hashes
        assert state["panorama"]["frame"].endswith("/panorama_preview.png")
        with pytest.raises(IntentError):
            send(b, "workflow.visit", {"id": key, "x": 0})
        send(b, "workflow.step", {"step": 3})
        send(b, "workflow.adaptive", {"enabled": True})
        # _scan_and_annotate armed once. No additional grant may be needed
        # for focus, the temporary adjustment controller or the return.
        assert b.snapshot()["armed"] and b.snapshot()["arm_scope"] == "workflow"
        send(b, "jog", {"direction": "UP", "steps": START_Z})
        answer_until_idle(b)
        send(b, "target.focus", {"id": key})
        state, _ = answer_until_idle(b, timeout=45)
        focus = state["target_focus"]
        assert focus["settings"]["search_mode"] == "adaptive"
        assert focus["status"] == "focused" and focus["samples"][-1]["phase"] == "verify"
        send(b, "workflow.step", {"step": 4})
        send(b, "adjust.enter")
        assert b.snapshot()["armed"] and b.snapshot()["arm_scope"] == "workflow"
        send(b, "adjust.exit")
        send(b, "workflow.step", {"step": 5})
        assert b.snapshot()["armed"] and b.snapshot()["arm_scope"] == "workflow"
        with pytest.raises(IntentError, match="已在"):
            send(b, "workflow.visit", {"id": key})
        send(b, "jog", {"dx": 1, "dy": 0, "steps": 8})
        answer_until_idle(b)
        before = len(b.serial.writes)
        send(b, "workflow.visit", {"id": key})
        state, replies = answer_until_idle(b)
        assert replies and any(line.startswith(b"MOVEXY ") for line in b.serial.writes[before:])
        assert not any(b"PUMP" in line for line in b.serial.writes)
        entry = state["workflow"]["visits"][-1]
        assert entry["arrived"] and entry["result"]["decision"] == "review"
        assert entry["result"]["removal_rate"] is None
        records = read_ledger(tmp_path / "recheck.db", entry["ledger_id"])
        assert records[0]["sha256"] == entry["sha256"]
        assert state["armed"]
        send(b, "disarm")
        with pytest.raises(IntentError) as denied:
            send(b, "workflow.visit", {"id": key})
        assert denied.value.code == "VISIT_NOT_READY"
        send(b, "workflow.decide", {"id": key, "choice": "respray"})
        send(b, "workflow.decide", {"id": key, "choice": "force"})
        assert not b.snapshot()["busy"]
        send(b, "workflow.finish")
        state, _ = answer_until_idle(b)
        assert state["workflow"]["stage"] == "done"
        run = tmp_path / "workflow-runs" / state["workflow"]["run_id"]
        payload = json.loads((run / "report.json").read_bytes())
        assert [d["choice"] for d in payload["recheck"]["decisions"]] == ["respray", "force"]
        assert payload["spray"]["pump_connected"] is False
        assert payload["recheck"]["visits"] == [entry]
        assert "强制继续" in (run / "report.html").read_text(encoding="utf8")
        assert all(_digest(run/name) == value for name, value in
                   json.loads((run / "sha256.json").read_bytes()).items())
    finally:
        b.close()
    restored = Bridge(tmp_path)
    try:
        state = restored.snapshot()
        assert not state["armed"] and not state["targets"][1]["included"]
        assert state["workflow"]["stage"] == "done"
        assert state["workflow"]["decisions"][-1]["choice"] == "force"
    finally:
        restored.close()


def test_low_confidence_can_skip_and_report(tmp_path, monkeypatch):
    b, key, _, _ = setup_scan(tmp_path, monkeypatch)
    try:
        import numpy as np
        send(b, "workflow.step", {"step": 3})
        send(b, "workflow.adaptive", {"enabled": True})
        send(b, "arm", {"mode": "session"})
        send(b, "jog", {"direction": "UP", "steps": START_Z})
        answer_until_idle(b)
        monkeypatch.setattr(b.frames, "preview", lambda: np.full((100, 100), 112, np.uint8))
        send(b, "target.focus", {"id": key})
        s, _ = answer_until_idle(b)
        assert s["target_focus"]["status"] == "low_confidence"
        with pytest.raises(IntentError):
            send(b, "workflow.step", {"step": 5})
        send(b, "workflow.finish")
        state, _ = answer_until_idle(b)
        assert state["workflow"]["stage"] == "done"
        assert state["workflow"]["decisions"][-1]["choice"] == "skip"
        assert state["workflow"]["visits"] == []
    finally:
        b.close()


@pytest.mark.parametrize("field", ["id", "settings", "attempt_id", "destination", "round"])
def test_mismatched_visit_metadata_cannot_reuse_a_pass(tmp_path, field):
    from demo.kiosk_evidence import verify_report_records
    from test_kiosk_evidence import _inspect, _panel, _reference

    settings = dict(source="mock", light=[True, 50])
    _reference(tmp_path, "test-focus", settings)
    visit = _inspect(tmp_path, 1, settings, _panel(), _panel(1))
    assert visit["result"]["decision"] == "pass"
    digest = visit["sha256"]
    if field == "round":
        del visit[field]
    elif field == "settings":
        visit[field]["light"] = [True, 55]
    elif field == "destination":
        visit[field] = dict(visit[field], x_steps=31)
    else:
        visit[field] = "other"
    report = dict(targets=[], recheck=dict(visits=[visit]))
    verify_report_records(tmp_path, report)
    assert report["warnings"]
    assert visit["sha256"] == digest and visit["record_error"]
    assert visit["result"]["decision"] == "review"
    assert visit["result"]["removal_rate"] is None
    assert visit["result"]["gold_passed"] is None
