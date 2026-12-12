"""Mock only. Separate the arrival receipt from the evidence needed to claim an inspection."""
import json

from demo import kiosk_evidence
from demo.web_bridge import Bridge
from test_kiosk_evidence import SITE, _panel, _reference
from test_kiosk_integrity import action, at_visit, offline, report_file


def _return_from_offset(bridge, key):
    action(bridge, "arm", mode="session")
    action(bridge, "jog", dx=1, dy=0, steps=8)
    start = len(bridge.serial.writes)
    state = action(bridge, "workflow.visit", id=key)
    assert any(line.startswith(b"MOVEXY ") for line in bridge.serial.writes[start:])
    assert not any(b"PUMP" in line for line in bridge.serial.writes)
    visit = state["workflow"]["visits"][-1]
    assert visit["arrived"] and visit["pump_connected"] is False
    return visit


def _unknown(visit, expected_id):
    assert visit["visit_id"] == expected_id
    assert visit["arrived"]
    assert visit["result"]["decision"] == "review"
    assert visit["result"]["removal_rate"] is None
    assert visit["result"]["gold_passed"] is None
    assert visit["result"]["reasons"]


def _finish_with_missing_evidence(bridge, key, expected_id):
    before = list(bridge.serial.writes)
    action(bridge, "workflow.decide", id=key, choice="force")
    state = action(bridge, "workflow.finish")
    assert bridge.serial.writes == before
    path = report_file(bridge.root, state)
    report = json.loads(path.read_bytes())
    assert report["status"] == "incomplete"
    assert report["warnings"]
    assert not report["physical_effect_verified"]
    assert not report["spray"]["pump_connected"]
    assert any(d["choice"] == "force" and d["visit_id"] == expected_id
               for d in report["recheck"]["decisions"])
    _unknown(report["recheck"]["visits"][-1], expected_id)
    _unknown(state["workflow"]["visits"][-1], expected_id)
    html = path.with_name("report.html").read_text(encoding="utf8")
    assert "需复核" in html and "未知" in html and "强制继续" in html


def test_reboot_after_arrival_before_capture_is_incomplete(at_visit, tmp_path, monkeypatch):
    b, key = at_visit
    session = tmp_path / "session_state.json"
    checkpoints = []

    def interrupt_before_capture(*args, **kwargs):
        # Preserve the actual bytes written by _visit on reaching the endpoint.
        # Do not keep the exception handler's later save in this crash scenario.
        checkpoints.append(session.read_bytes())
        raise OSError("offline interruption immediately before capture")

    monkeypatch.setattr(kiosk_evidence, "inspect_frames", interrupt_before_capture)
    visit = _return_from_offset(b, key)
    b.close()
    checkpoint, = checkpoints
    event = json.loads(checkpoint)["workflow"]["visits"][-1]
    assert event["arrived"] and not event.get("sha256") and not event.get("error")
    session.write_bytes(checkpoint)
    restarted = Bridge(tmp_path, mode="mock", tick=.01, timeout=6)
    try:
        assert not restarted.snapshot()["armed"]
        _finish_with_missing_evidence(restarted, key, visit["visit_id"])
    finally:
        restarted.close()


def test_lost_ledger_with_previous_pass_is_unknown_on_screen_and_after_restart(
        at_visit, tmp_path, monkeypatch):
    b, key = at_visit
    target = next(t for t in b.snapshot()["targets"] if t["id"] == key)
    position = target["manual_adjustments"][-1]["position"]
    lamp = b.light_controller.snapshot()
    settings = dict(source="mock", light=[lamp["enabled"], lamp["percent"]])
    _reference(tmp_path, target["focus"]["attempt_id"], settings,
               destination={k: position[k] for k in SITE})
    frames = iter((_panel(15), _panel(1)))
    monkeypatch.setattr(b.frames, "preview", lambda: next(frames))
    visit = _return_from_offset(b, key)
    assert visit["result"]["decision"] == "pass"
    assert visit["result"]["gold_passed"] is True
    assert visit["result"]["removal_rate"] >= .90
    (tmp_path / "recheck.db").rename(tmp_path / "offline.db")
    _finish_with_missing_evidence(b, key, visit["visit_id"])
    b.close()
    restored = Bridge(tmp_path, mode="mock", tick=.01, timeout=6)
    try:
        state = restored.snapshot()
        assert not state["armed"]
        assert state["workflow"]["stage"] == "done"
        _unknown(state["workflow"]["visits"][-1], visit["visit_id"])
    finally:
        restored.close()
