"""Offline kiosk evidence contracts. Temporary fixture data, no physical I/O."""
from datetime import datetime
from hashlib import sha256
import json

import cv2
import numpy as np
import pytest

from demo import kiosk_evidence
from demo.web_bridge import Bridge, IntentError
from demo.xy_scan import PIXEL_PITCH_MM
from microcleaning.vision.recheck_ledger import read_ledger
from test_scan_workflow import answer_until_idle, fixture_scan_plan, send
from test_workflow_end_to_end import _scan_and_annotate
from test_workflow_focus import START_Z


SITE = dict(x_steps=30, y_steps=-18, z_steps=302, reference_epoch="test-origin")


def _panel(before_rows=15):
    frame = np.full((40, 40), 115, np.uint8)
    frame[5:9, 6:32] = 210
    frame[15:15 + before_rows, 10:30] = 53
    return frame


def _reference(root, attempt, acquisition, **changes):
    folder = root / "recheck-input" / attempt
    folder.mkdir(parents=True, exist_ok=True)
    encoded = cv2.imencode(".png", _panel(0))[1].tobytes()
    (folder / "gold.png").write_bytes(encoded)
    meta = dict(sha256=sha256(encoded).hexdigest(), attempt_id=attempt, settings=acquisition,
                registered=True, destination=SITE, operator="test-reviewer", roi_xywh=[0, 0, 40, 40])
    meta.update(changes)
    (folder / "reference.json").write_text(json.dumps(meta), encoding="utf8")


def _inspect(root, number, settings, before, after):
    frames = iter((before, after))
    visit = dict(id="A", attempt_id="test-focus", ledger_id="test-ledger", visit_id=f"v{number}",
                 destination=SITE)
    kiosk_evidence.inspect_frames(root, "mock", visit, lambda: (next(frames), settings),
                                  lambda: settings["light"])
    return visit


def test_cross_round_settings_change(tmp_path):
    # Two identical observations within each round. A different lamp setting
    # can make residuals disappear. Replacing the sidecar must not reset the
    # initial baseline's acquisition contract.
    first = dict(source="mock", light=[True, 50])
    _reference(tmp_path, "test-focus", first)
    record = _inspect(tmp_path, 1, first, _panel(), _panel())
    assert record["result"]["removal_rate"] == 0
    changed = dict(first, light=[True, 80])
    _reference(tmp_path, "test-focus", changed)
    with pytest.raises(ValueError, match="照明|参数|设置|settings"):
        _inspect(tmp_path, 2, changed, _panel(1), _panel(1))
    assert len(read_ledger(tmp_path / "recheck.db", "test-ledger")) == 1


def test_no_spray_control_history_and_duplicate_capture(tmp_path):
    settings = dict(source="mock", light=[True, 50])
    _reference(tmp_path, "test-focus", settings)
    # Same material, independent observations under two exposure offsets.
    a = _inspect(tmp_path, 1, settings, _panel(), _panel() + 8)
    b = _inspect(tmp_path, 2, settings, _panel(), _panel() + 12)
    for entry in (a, b):
        assert entry["result"]["before_px"] == entry["result"]["after_px"] == 300
        assert entry["result"]["gold_passed"] is True
        assert entry["result"]["removal_rate"] == 0
        assert entry["result"]["decision"] == "respray_then_recheck"
        assert entry["registered_by"] == "test-reviewer"
    with pytest.raises(ValueError, match="after image reused"):
        _inspect(tmp_path, 3, settings, _panel(), _panel() + 8)
    db = tmp_path / "recheck.db"
    history = read_ledger(db, "test-ledger")
    assert [event["sha256"] for event in history] == [a["sha256"], b["sha256"]]
    assert [event["capture_id"] for event in history] == ["v1", "v2"]
    assert history[1]["previous_sha256"] == history[0]["sha256"]
    assert history[1]["before_sha256"] == history[0]["before_sha256"]
    assert history[1]["after_sha256"] != history[0]["after_sha256"]
    assert all(e["evidence"] == "synthetic" and not e["physical_effect_verified"]
               and not e["resprayed_ids"] for e in history)


@pytest.mark.parametrize("changed", [
    {"registered": False}, {"operator": " "}, {"sha256": "f" * 64},
    {"attempt_id": "another-focus"}, {"settings": {"source": "mock", "light": [False, 50]}},
    {"destination": dict(SITE, x_steps=SITE["x_steps"] + 1)},
    {"destination": dict(SITE, reference_epoch="different-origin")},
    {"destination": {key: SITE[key] for key in ("x_steps", "y_steps", "z_steps")}},
])
def test_unbound_gold_cannot_supply_a_pass(tmp_path, changed):
    settings = dict(source="mock", light=[True, 50])
    _reference(tmp_path, "test-focus", settings, **changed)
    with pytest.raises(ValueError):
        _inspect(tmp_path, 1, settings, _panel(), _panel(1))
    assert not (tmp_path / "recheck.db").exists()


@pytest.fixture
def kiosk(tmp_path, monkeypatch):
    config = tmp_path / "kiosk.json"
    config.write_text('{"xy_steps_per_mm": 337}', encoding="utf8")
    local = tmp_path / "kiosk.local.json"
    local.write_text('{"pin": "0621"}', encoding="utf8")
    monkeypatch.setenv("MCV_DATA_DIR", str(tmp_path / "isolated-data"))
    bridge = Bridge(tmp_path / "mock", mode="mock", config_path=config, tick=.01, timeout=8)
    try:
        yield bridge
    finally:
        bridge.close()
    assert json.loads(config.read_bytes()) == {"xy_steps_per_mm": 337}
    assert json.loads(local.read_bytes()) == {"pin": "0621"}


def _batch(root, source, *, pitch=11):
    """All pixels synthetic. 'bench' exercises only the input contract in a temp Mock root."""
    inbox = root / "calibration" / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    (inbox / "hardware.txt").write_text("fixture-head-1", encoding="utf8")
    batch = dict(source=source, ruler_id="SYNTHETIC-TEST-ONLY", method="texture", pitch_um=None)
    rng = np.random.default_rng(841)
    for axis, sign in (("x", 1), ("y", -1)):
        batch[axis] = []
        for rep in range(2):
            sweep = []
            canvas = rng.integers(30, 210, (96, 400), dtype=np.uint8)
            for p in (-4, 0, 4):
                left = 60 - sign * pitch * p
                pixels = canvas[:, left:left+280]
                name = f"{axis}-{rep}-{p}.png"
                (inbox / name).write_bytes(cv2.imencode(".png", pixels if axis == "x" else pixels.T)[1].tobytes())
                sweep.append([p, name])
            batch[axis].append(sweep)
    (inbox / "batch.json").write_text(json.dumps(batch), encoding="utf8")


def _measure(bridge):
    send(bridge, "calibration.measure")
    state, _ = answer_until_idle(bridge)
    cal = state["calibration"]
    assert cal["status"] == "candidate", cal
    return cal["candidate"]


def _approval(candidate):
    return dict(version=candidate["version"], operator="test-inspector", confirm=True)


def test_pin_locked_and_synthetic_candidate_never_approved(kiosk):
    folder = kiosk.root / "calibration"
    _batch(kiosk.root, "synthetic")
    with pytest.raises(IntentError) as denied:
        send(kiosk, "calibration.measure")
    assert denied.value.code == "MAINTENANCE_LOCKED"
    with pytest.raises(IntentError) as wrong:
        send(kiosk, "maintenance.unlock", {"pin": "621"})
    assert wrong.value.code == "PIN_INVALID"
    send(kiosk, "maintenance.unlock", {"pin": "0621"})
    candidate = _measure(kiosk)
    assert candidate["source"] == "synthetic"
    assert candidate["axes"]["x"]["direction"] == 1
    assert candidate["axes"]["y"]["direction"] == -1
    with pytest.raises(IntentError, match="合成"):
        send(kiosk, "calibration.approve", _approval(candidate))
    send(kiosk, "maintenance.action", {"command": "continue"})
    with pytest.raises(IntentError) as expired:
        send(kiosk, "calibration.approve", _approval(candidate))
    assert expired.value.code == "MAINTENANCE_LOCKED"
    assert not (folder / "measurement-history.json").exists()
    assert not kiosk.serial.writes


def test_candidate_version_hardware_and_byte_tamper(kiosk):
    folder = kiosk.root / "calibration"
    _batch(kiosk.root, "bench")
    send(kiosk, "maintenance.unlock", {"pin": "0621"})
    stale = _measure(kiosk)
    candidate = _measure(kiosk)
    assert stale["version"] != candidate["version"]
    args = _approval(candidate)
    for bad in (_approval(stale), dict(args, confirm=1), dict(args, operator="  ")):
        with pytest.raises(IntentError) as rejected:
            send(kiosk, "calibration.approve", bad)
        assert rejected.value.code == "CALIBRATION_FAILED"
    identity = folder / "inbox" / "hardware.txt"
    identity.write_text("fixture-head-2", encoding="utf8")
    with pytest.raises(IntentError, match="硬件"):
        send(kiosk, "calibration.approve", args)
    identity.write_text(candidate["hardware"], encoding="utf8")
    path = folder / (candidate["version"] + ".xy-candidate.json")
    assert candidate["sha256"] == sha256(path.read_bytes()).hexdigest()
    # Whitespace is still a changed file even though its JSON checksum remains valid.
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(IntentError) as changed:
        send(kiosk, "calibration.approve", args)
    assert changed.value.code == "CALIBRATION_FAILED"
    assert not (folder / "measurement-history.json").exists()
    assert not kiosk.serial.writes


def test_confirmed_measurements_bind_operator_and_previous_value(kiosk):
    send(kiosk, "maintenance.unlock", {"pin": "0621"})
    history_path = kiosk.root / "calibration" / "measurement-history.json"
    previous = {axis: dict(steps_per_mm=337, um_per_pixel=PIXEL_PITCH_MM * 1000) for axis in "xy"}
    for number, pitch in enumerate((11, 10), 1):
        _batch(kiosk.root, "bench", pitch=pitch)
        candidate = _measure(kiosk)
        assert kiosk.snapshot()["calibration"]["old"] == previous
        send(kiosk, "calibration.approve", _approval(candidate))
        state = kiosk.snapshot()
        assert state["calibration"]["status"] == "approved"
        history = json.loads(history_path.read_bytes())
        assert len(history) == number
        active = history[-1]
        assert active == state["calibration"]["active"]
        assert active["operator"] == "test-inspector"
        assert active["hardware"] == candidate["hardware"] == "fixture-head-1"
        assert active["sha256"] == candidate["sha256"] and active["version"] == candidate["version"]
        assert datetime.fromisoformat(active["confirmed_at"]) >= datetime.fromisoformat(candidate["measured_at"])
        assert active["old"] == previous and active["new"] == candidate["axes"] != previous
        assert active["scope"] == "measurement_only" and active["feeds_action_request"] is False
        assert state["steps_per_mm"] == 337
        previous = active["new"]
    assert not kiosk.serial.writes


def test_registered_no_spray_visit_explicit_skip_report(tmp_path, monkeypatch):
    """Usable gold + no material loss yields advice only, then an explicit skip."""
    bridge = Bridge(tmp_path / "mock", mode="mock", config_path=tmp_path / "empty.json",
                    tick=.01, timeout=8)
    try:
        targets, _, _ = _scan_and_annotate(bridge, fixture_scan_plan(monkeypatch))
        key = targets[0]["id"]
        send(bridge, "workflow.step", {"step": 3})
        send(bridge, "arm", {"mode": "session"})
        send(bridge, "jog", {"direction": "UP", "steps": START_Z})
        answer_until_idle(bridge)
        send(bridge, "target.focus", {"id": key})
        state, _ = answer_until_idle(bridge, timeout=45)
        focus = state["target_focus"]
        assert focus["status"] == "focused"
        send(bridge, "workflow.step", {"step": 4})
        send(bridge, "adjust.enter")
        send(bridge, "adjust.exit")
        send(bridge, "workflow.step", {"step": 5})
        saved = bridge.snapshot()["targets"][0]["manual_adjustments"][-1]["position"]
        lamp = bridge.light_controller.snapshot()
        settings = dict(source="mock", light=[lamp["enabled"], lamp["percent"]])
        _reference(bridge.root, focus["attempt_id"], settings,
                   destination={k: saved[k] for k in SITE})
        send(bridge, "arm", {"mode": "session"})
        send(bridge, "jog", {"dx": 1, "dy": 0, "steps": 8})
        answer_until_idle(bridge)
        monkeypatch.setattr(bridge.frames, "preview", _panel)
        send(bridge, "workflow.visit", {"id": key})
        state, _ = answer_until_idle(bridge)
        entry = state["workflow"]["visits"][-1]
        assert entry["arrived"] and entry["pump_connected"] is False
        assert entry["result"]["decision"] == "respray_then_recheck", entry
        assert entry["result"]["removal_rate"] == 0 and entry["result"]["gold_passed"] is True
        writes = list(bridge.serial.writes)
        send(bridge, "workflow.decide", {"id": key, "choice": "skip"})
        assert not bridge.snapshot()["busy"] and bridge.serial.writes == writes
        send(bridge, "workflow.finish")
        state, _ = answer_until_idle(bridge)
        assert state["workflow"]["stage"] == "done"
        folder = bridge.root / "workflow-runs" / state["workflow"]["run_id"]
        report = json.loads((folder / "report.json").read_bytes())
        choice, = report["recheck"]["decisions"]
        assert choice["choice"] == "skip" and choice["early_finish"] is False
        assert choice["visit_id"] == entry["visit_id"] and choice["id"] == key
        assert choice["feeds_action_request"] is False
        assert report["spray"]["pump_connected"] is False
        assert report["physical_effect_verified"] is False
        assert report["recheck"]["visits"] == [entry]
        assert all(b"PUMP" not in line for line in bridge.serial.writes)
        html = (folder / "report.html").read_text(encoding="utf8")
        assert all(label in html for label in ("未接泵", "跳过", "建议补喷", "0.00%"))
        row, = read_ledger(bridge.root / "recheck.db", entry["ledger_id"])
        assert row["results"] == [entry["result"]] and row["resprayed_ids"] == []
        assert row["sha256"] == entry["sha256"] and row["evidence"] == "synthetic"
    finally:
        bridge.close()


def test_candidate_cannot_confirm_an_unseen_previous_scale(kiosk):
    """A concurrent change between preview and confirmation invalidates the preview."""
    send(kiosk, "maintenance.unlock", {"pin": "0621"})
    _batch(kiosk.root, "bench")
    send(kiosk, "calibration.approve", _approval(_measure(kiosk)))
    _batch(kiosk.root, "bench", pitch=10)
    candidate = _measure(kiosk)
    preview = kiosk.snapshot()["calibration"]["old"]
    path = kiosk.root / "calibration" / "measurement-history.json"
    history = json.loads(path.read_bytes())
    assert history[-1]["new"] == preview
    history[-1]["new"]["x"]["steps_per_mm"] += 1
    path.write_text(json.dumps(history), encoding="utf8")
    with pytest.raises(IntentError) as stale:
        send(kiosk, "calibration.approve", _approval(candidate))
    assert stale.value.code == "CALIBRATION_FAILED"
    assert json.loads(path.read_bytes()) == history
    assert kiosk.snapshot()["steps_per_mm"] == 337
    assert not kiosk.serial.writes


@pytest.mark.parametrize("damaged", [None, [{}], {}])
def test_damaged_measurement_history_remains_intact(kiosk, damaged):
    send(kiosk, "maintenance.unlock", {"pin": "0621"})
    _batch(kiosk.root, "bench")
    candidate = _measure(kiosk)
    path = kiosk.root / "calibration" / "measurement-history.json"
    raw = json.dumps(damaged).encode()
    path.write_bytes(raw)
    with pytest.raises(IntentError) as rejected:
        send(kiosk, "calibration.approve", _approval(candidate))
    assert rejected.value.code == "CALIBRATION_FAILED"
    assert path.read_bytes() == raw
    assert kiosk.snapshot()["steps_per_mm"] == 337
    assert not kiosk.serial.writes
