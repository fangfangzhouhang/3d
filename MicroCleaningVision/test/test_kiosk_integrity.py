"""Independent six-step regressions with Mock-only motion and temporary data."""
from hashlib import sha256
import json

import cv2
import numpy as np
import pytest

from demo.kiosk_evidence import inspect_frames
from demo.web_bridge import Bridge, IntentError
from test_kiosk_six import setup_scan
from test_scan_workflow import answer_until_idle, send
from test_workflow_focus import START_Z


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    def unavailable(*args, **kwargs):
        raise AssertionError("No physical serial access or enumeration in these tests")

    monkeypatch.setenv("MCV_DATA_DIR", str(tmp_path / "dataset"))
    monkeypatch.setattr("serial.Serial.open", unavailable)
    monkeypatch.setattr("serial.tools.list_ports.comports", unavailable)


def action(bridge, intent, **parameters):
    send(bridge, intent, parameters)
    return answer_until_idle(bridge, timeout=45)[0]


def report_file(root, state):
    assert state["workflow"]["stage"] == "done", state["workflow"].get("error")
    return root / "workflow-runs" / state["workflow"]["run_id"] / "report.json"


def test_changed_endpoint_must_not_borrow_original_image(tmp_path):
    # A target was revisited after another adjustment, with the old gold image.
    # Neither of the current frames shows any change. Reusing the baseline
    # acquired seven steps away would invent a 96% removal.
    gold = np.full((50, 50), 128, np.uint8)
    gold[7:9, 10:34] = 227
    first = gold.copy()
    first[20:30, 20:30] = 38
    second = gold.copy()
    second[22:24, 22:24] = 38
    first_position = dict(x_steps=32, y_steps=12, z_steps=177, reference_epoch="ep1")
    attempt = "1" * 24
    settings = dict(light=[True, 45], source="mock")
    folder = tmp_path / "recheck-input" / attempt
    folder.mkdir(parents=True)
    path = folder / "gold.png"
    assert cv2.imwrite(str(path), gold)
    meta = dict(sha256=sha256(path.read_bytes()).hexdigest(), attempt_id=attempt,
                settings=settings, registered=True, operator="offline",
                roi_xywh=[0, 0, 50, 50], destination=first_position)
    (folder / "reference.json").write_text(json.dumps(meta), encoding="utf8")

    def inspect(image, position, key):
        visit = dict(id="T1", attempt_id=attempt, ledger_id="run1", visit_id=key,
                     destination=position)
        inspect_frames(tmp_path, "mock", visit, lambda: (image.copy(), settings),
                       lambda: settings["light"])
        return visit["result"]

    baseline = inspect(first, first_position, "visit0")
    assert baseline["removal_rate"] == 0
    assert baseline["decision"] == "respray_then_recheck"
    try:
        result = inspect(second, dict(first_position, x_steps=39), "visit1")
    except ValueError as err:
        assert str(err).strip()
    else:
        assert result["decision"] == "review"
        assert result["removal_rate"] is None


@pytest.fixture
def at_visit(tmp_path, monkeypatch):
    b, key, _, _ = setup_scan(tmp_path, monkeypatch)
    try:
        action(b, "workflow.step", step=3)
        action(b, "workflow.adaptive", enabled=True)
        action(b, "arm", mode="session")
        action(b, "jog", direction="UP", steps=START_Z)
        state = action(b, "target.focus", id=key)
        assert state["target_focus"]["status"] == "focused"
        action(b, "workflow.step", step=4)
        action(b, "adjust.enter")
        action(b, "adjust.exit")
        state = action(b, "workflow.step", step=5)
        assert state["workflow"]["ready"]
        yield b, key
    finally:
        if not b.closed.is_set():
            b.close()


def test_fifth_page_rejects_scripted_mock_even_before_first_visit(at_visit):
    b, _ = at_visit
    before = list(b.serial.writes)
    with pytest.raises(IntentError):
        send(b, "workflow.simulate")
    assert not b.snapshot()["rounds"]
    assert before == b.serial.writes


def return_and_force(b, key):
    action(b, "arm", mode="session")
    with pytest.raises(IntentError):
        send(b, "workflow.visit", {"id": key})
    action(b, "jog", dx=1, dy=0, steps=8)
    start = len(b.serial.writes)
    state = action(b, "workflow.visit", id=key)
    wires = b.serial.writes[start:]
    assert any(line.startswith(b"MOVEXY ") for line in wires)
    assert not any(b"PUMP" in line for line in wires)
    visit = state["workflow"]["visits"][-1]
    assert visit["arrived"]
    assert visit["result"]["decision"] == "review"
    assert visit["result"]["removal_rate"] is None
    assert visit["result"]["gold_passed"] is None
    action(b, "workflow.decide", id=key, choice="force")
    return visit


def restart_and_report(b, root, visit):
    b.close()
    restored = Bridge(root, tick=.01, timeout=6)
    try:
        state = restored.snapshot()
        assert not state["armed"]
        assert not state["targets"][1]["included"]
        decisions = state["workflow"]["decisions"]
        assert any(d["visit_id"] == visit["visit_id"] and d["choice"] == "force" for d in decisions)
        state = action(restored, "workflow.finish")
        report = json.loads(report_file(root, state).read_bytes())
        activity = report["recheck"]
        assert any(v["visit_id"] == visit["visit_id"] for v in activity["visits"])
        assert any(d["visit_id"] == visit["visit_id"] and d["choice"] == "force"
                   for d in activity["decisions"])
        assert not report["spray"]["pump_connected"]
        assert not report["physical_effect_verified"]
        assert not any(b"PUMP" in line for line in restored.serial.writes)
        return report
    finally:
        restored.close()


def test_camera_failure_force_reboot_and_save(at_visit, monkeypatch, tmp_path):
    def offline_fault():
        raise OSError("offline-camera-fault")

    b, key = at_visit
    monkeypatch.setattr(b.frames, "preview", offline_fault)
    visit = return_and_force(b, key)
    assert "capture_failed" in visit["result"]["reasons"]
    assert "offline-camera-fault" in visit["error"]
    report = restart_and_report(b, tmp_path, visit)
    event = report["recheck"]["visits"][-1]
    assert event["result"]["removal_rate"] is None
    assert event["result"]["decision"] == "review"


@pytest.mark.parametrize("change", ["shape", "focus"])
def test_previous_visit_cannot_complete_changed_target(at_visit, tmp_path, change):
    b, key = at_visit
    visit = return_and_force(b, key)
    if change == "shape":
        action(b, "workflow.step", step=2)
        geometry = dict(shape="rect", points=[[80, 80], [110, 80], [110, 110], [80, 110]])
        state = action(b, "target.annotate", id=key, geometry=geometry)
        assert state["targets"][0]["Z_focus"] is None
    else:
        action(b, "workflow.step", step=3)
        if not b.snapshot()["armed"]:
            action(b, "arm", mode="session")
        state = action(b, "target.focus", id=key)
        assert state["target_focus"]["attempt_id"] != visit["attempt_id"]
    report = restart_and_report(b, tmp_path, visit)
    assert report["status"] == "incomplete"
    assert key not in report["spray"]["target_ids"]


def test_mismatched_focus_file_not_accepted_as_report_evidence(at_visit, tmp_path):
    b, key = at_visit
    visit = return_and_force(b, key)
    path = tmp_path / "focus" / (visit["attempt_id"] + ".json")
    other = json.loads(path.read_bytes())
    other.update(target_id="T999", z_focus_um=1337)
    path.write_text(json.dumps(other), encoding="utf8")
    report = restart_and_report(b, tmp_path, visit)
    focus = report["targets"][0]["focus"]
    assert (focus.get("result") or {}).get("target_id") != "T999"
    assert focus.get("record_error") or (focus.get("result") or {}).get("target_id") == key


@pytest.mark.parametrize("damage", ["lost", "changed"])
def test_scan_damage_cannot_replace_original_or_block_report(tmp_path, monkeypatch, damage):
    b, key, directory, _ = setup_scan(tmp_path, monkeypatch)
    try:
        action(b, "workflow.step", step=3)
        source = directory / "panorama_preview.png"
        original = source.read_bytes()
        if damage == "lost":
            source.rename(directory / "lost-preview.png")
        else:
            assert cv2.imwrite(str(source), np.full((90, 120), 40, np.uint8))
        state = action(b, "workflow.finish")
        path = report_file(tmp_path, state)
        payload = json.loads(path.read_bytes())
        assert payload["status"] == "incomplete"
        assert key not in payload["spray"]["target_ids"]
        preview = path.parent / "panorama_preview.png"
        if preview.is_file():
            assert preview.read_bytes() == original
        else:
            assert not payload["artifacts"].get("preview")
            assert payload["scan"].get("status") != "completed"
    finally:
        b.close()


def test_reopen_must_not_publish_links_to_missing_report(tmp_path, monkeypatch):
    b, _, _, _ = setup_scan(tmp_path, monkeypatch)
    try:
        action(b, "workflow.step", step=3)
        path = report_file(tmp_path, action(b, "workflow.finish"))
    finally:
        b.close()
    path.rename(tmp_path / "unavailable-report.json")
    b = Bridge(tmp_path)
    try:
        state = b.snapshot()
        assert not state["armed"]
        assert state["workflow"]["stage"] != "done"
        assert not (state["workflow"].get("report") or {}).get("links")
    finally:
        b.close()


def test_finish_checkpoint_fault_does_not_disable_retry(tmp_path, monkeypatch):
    b, _, _, _ = setup_scan(tmp_path, monkeypatch)

    def write_failed():
        raise OSError("offline checkpoint write interrupted")

    try:
        action(b, "workflow.step", step=3)
        with monkeypatch.context() as fault:
            fault.setattr(b, "_save_session", write_failed)
            try:
                action(b, "workflow.finish")
            except (IntentError, OSError):
                pass
        state = b.snapshot()
        assert state["busy"] or state["workflow"]["stage"] != "reporting"
        state = action(b, "workflow.finish")
        assert report_file(tmp_path, state).is_file()
    finally:
        b.close()


def test_mismatched_scan_in_mock_session_never_becomes_current_run(tmp_path, monkeypatch):
    b, _, _, _ = setup_scan(tmp_path, monkeypatch)
    try:
        action(b, "workflow.step", step=3)
    finally:
        b.close()
    path = tmp_path / "session_state.json"
    session = json.loads(path.read_bytes())
    session["workflow"]["run_id"] = "f" * 24
    path.write_text(json.dumps(session), encoding="utf8")
    b = Bridge(tmp_path)
    try:
        state = b.snapshot()
        assert not state["armed"]
        if not state["workflow"] or state["workflow"].get("stage") == "report_failed":
            return
        assert state["workflow"]["run_id"] == state["scan"]["artifact_id"]
        if state["panorama"]:
            assert state["workflow"]["run_id"] == state["panorama"]["artifact_id"]
    finally:
        b.close()
