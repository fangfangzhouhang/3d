"""Public-intent workflow acceptance with synthetic motion and an isolated archive."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import time

import pytest

from demo.web_bridge import Bridge, IntentError
from test_scan_workflow import answer_until_idle, fixture_scan_plan, send
from test_workflow_focus import START_Z, _assert_xy_precedes_z


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _inventory(directory):
    return {path.relative_to(directory).as_posix(): _digest(path)
            for path in directory.rglob("*") if path.is_file()}


def _read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _scan_and_annotate(bridge, plan):
    send(bridge, "zero")
    zeroed, confirmations = answer_until_idle(bridge)
    assert len(confirmations) == 1
    assert tuple(zeroed["position"][axis] for axis in ("x_steps", "y_steps", "z_steps")) == (0, 0, 0)

    send(bridge, "camera.open")
    send(bridge, "arm", {"mode": "session"})
    send(bridge, "detect", {"size_mm": 3})
    scanned, confirmations = answer_until_idle(bridge, timeout=45)
    assert scanned["phase"] == "review" and scanned["targets"] == []
    assert len(confirmations) == plan.total - 1
    panorama = scanned["panorama"]
    assert panorama["evidence"] == "mock_scan" and panorama["physical_effect_verified"] is False
    assert panorama["frame_count"] == plan.total == 35
    assert panorama["stage_origin_steps"] == {"x": 0, "y": 0}

    source = bridge.root / "scans" / panorama["artifact_id"]
    original = {name: _digest(source / name) for name in ("panorama.png", "scan_manifest.json")}
    manifest = _read_json(source / "scan_manifest.json")
    assert manifest["evidence"] == "mock_scan" and manifest["missing_count"] == 0
    assert manifest["requested_range_mm"] == {"width": 3, "height": 3}
    assert manifest["grid"]["rows"] == 7 and manifest["grid"]["columns"] == 5

    for geometry in (
        {"shape": "rect", "points": [[20, 20], [40, 20], [40, 40], [20, 40]]},
        {"shape": "polygon", "points": [[62, 54], [80, 56], [72, 75]]},
    ):
        send(bridge, "target.annotate", {"geometry": geometry})
    target, other = bridge.snapshot()["targets"]
    assert [target["source"], other["source"]] == ["manual", "manual"]
    assert [target["shape"], other["shape"]] == ["rect", "polygon"]
    send(bridge, "target.review", {"id": target["id"], "included": True})
    send(bridge, "target.review", {"id": other["id"], "included": False})
    send(bridge, "target.select", {"id": target["id"]})
    confirmed_targets = bridge.snapshot()["targets"]
    assert [row["included"] for row in confirmed_targets] == [True, False]
    annotation_record = _read_json(bridge.root / "session_state.json")
    assert [row["id"] for row in annotation_record["targets"]] == [target["id"], other["id"]]
    assert [row["points"] for row in annotation_record["targets"]] == [target["points"], other["points"]]
    return confirmed_targets, source, original


def _wait_for_synced_report(bridge, archive_root):
    deadline = time.monotonic() + 20
    with bridge.changed:
        while True:
            state = bridge.snapshot()
            workflow = state["workflow"]
            report = workflow["report"]
            if workflow["stage"] == "done" and report and report["status"] == "synced":
                break
            if time.monotonic() >= deadline or workflow["stage"] == "report_failed":
                pytest.fail(f"workflow report did not sync: {workflow!r}")
            bridge.changed.wait(min(0.1, max(0, deadline - time.monotonic())))

    local = Path(report["local_path"])
    assert local.parent == bridge.root / "workflow-runs"
    assert local.name == report["run_id"]
    assert report["links"]["html"] == f"/workflow-runs/{local.name}/report.html"
    assert report["links"]["json"] == f"/workflow-runs/{local.name}/report.json"
    archive = archive_root / local.name
    assert archive.is_dir()
    hashes = _inventory(local)
    assert hashes == _inventory(archive)
    assert _read_json(local / "sha256.json") == {name: value for name, value in hashes.items() if name != "sha256.json"}
    assert {"report.html", "report.json", "panorama.png", "scan_manifest.json", "panorama_preview.png"} <= hashes.keys()
    return state, local, _read_json(local / "report.json")


def _assert_common_report(payload, saved_state, local, source, original):
    assert payload["schema"] == "mcv-workflow-report-v1"
    assert payload["run_id"] == local.name == source.name == saved_state["workflow"]["report"]["run_id"]
    assert payload["mode"] == "mock" and payload["physical_effect_verified"] is False
    assert 0 < payload["started_at"] <= payload["ended_at"]
    assert payload["scan"]["evidence"] == "mock_scan"
    assert payload["scan"]["status"] == "completed" and payload["scan"]["frame_count"] == 35
    assert payload["scan"]["panorama"] == "panorama.png"
    assert payload["scan"]["manifest"] == "scan_manifest.json"
    parameters = payload["scan"]["parameters"]
    assert parameters["requested_range_mm"] == {"width": 3, "height": 3}
    assert (parameters["grid"]["rows"], parameters["grid"]["columns"]) == (7, 5)
    assert parameters["stage_origin_steps"] == {"x": 0, "y": 0}
    for name, expected in original.items():
        assert _digest(source / name) == expected == _digest(local / name)
    names = {row["id"] for row in payload["targets"]}
    assert names == {row["id"] for row in saved_state["targets"]}


def test_mock_workflow_scans_focuses_adjusts_simulates_and_archives(tmp_path, monkeypatch):
    plan = fixture_scan_plan(monkeypatch)
    archive = tmp_path / "approved_archive"
    archive.mkdir()
    real_archive = tmp_path / "real_archive"
    real_archive.mkdir()
    config = tmp_path / "kiosk.json"
    config.write_text(json.dumps({"mock_run_archive_dir": str(archive),
                                  "run_archive_dir": str(real_archive)}), encoding="utf-8")
    bridge = Bridge(tmp_path / "output", config_path=config, tick=0.01, timeout=6)

    try:
        (target, excluded), source, original = _scan_and_annotate(bridge, plan)
        target_id = target["id"]
        assert not bridge.snapshot()["workflow"]["ready"]
        with pytest.raises(IntentError):
            send(bridge, "workflow.simulate")
        assert not list(archive.iterdir())

        send(bridge, "arm")
        send(bridge, "jog", {"direction": "UP", "steps": START_Z})
        lifted, confirmations = answer_until_idle(bridge)
        assert len(confirmations) == 1 and lifted["position"]["z_steps"] == START_Z
        before_focus = len(bridge.serial.writes)
        send(bridge, "arm", {"mode": "session"})
        send(bridge, "target.focus", {"id": target_id})
        focused, confirmations = answer_until_idle(bridge, timeout=45)
        focus_wire = bridge.serial.writes[before_focus:]
        assert _assert_xy_precedes_z(focus_wire)
        assert len(confirmations) == 1
        assert sum(line.startswith((b"MOVEXY ", b"PULSEZ ")) for line in focus_wire) > 1
        focused_target = focused["targets"][0]
        assert focused_target["focus"]["status"] == "focused"
        assert focused_target["focus"]["evidence"] == "mock_focus"
        assert focused_target["Z_focus"] == focused["position"]["z_steps"]
        focus_record = _read_json(bridge.root / focused_target["focus"]["record"])
        assert focus_record["z_focus_um"] == focused_target["Z_focus"]
        assert focus_record["target_id"] == target_id and focus_record["samples"]
        assert focus_record["evidence"] == "mock_focus" and focus_record["physical_effect_verified"] is False
        assert not focused["workflow"]["ready"]

        send(bridge, "adjust.enter")
        send(bridge, "arm")
        send(bridge, "jog", {"dx": 1, "dy": 0, "steps": 32})
        adjusted, confirmations = answer_until_idle(bridge)
        assert len(confirmations) == 1
        assert adjusted["position"] == focused["position"]
        assert adjusted["adjustment"]["provisional_position"]["x_steps"] == focused["position"]["x_steps"] + 32
        assert adjusted["adjustment"]["delta_steps"]["x"] == 32
        adjust_run = bridge.adjust_sink.last_result.run_dir
        adjust_receipt = _read_json(adjust_run / "stage2_receipt.json")
        assert adjust_receipt["status"] == "sent"
        assert adjust_receipt["position_after"]["x_steps"] == focused["position"]["x_steps"] + 32
        send(bridge, "adjust.next")
        send(bridge, "adjust.commit")
        committed = bridge.snapshot()
        assert committed["adjustment"] is None and committed["workflow"]["ready"]
        assert committed["position"]["x_steps"] == focused["position"]["x_steps"] + 32
        assert committed["position"]["z_steps"] == focused_target["Z_focus"]

        before_simulation = list(bridge.serial.writes)
        send(bridge, "workflow.simulate")
        with bridge.changed:
            assert bridge.changed.wait_for(lambda: bridge.snapshot()["confirmation"] is not None, timeout=5)
            pending = bridge.snapshot()["confirmation"]
            assert pending["kind"] == "clean"
            assert not bridge.snapshot()["pump"]
            assert bridge.serial.writes == before_simulation
            send(bridge, "confirm", {"id": pending["id"], "answer": True})
        answer_until_idle(bridge, timeout=45)
        done, local, payload = _wait_for_synced_report(bridge, archive)
        _assert_common_report(payload, done, local, source, original)
        assert not list(real_archive.iterdir())
        assert payload["status"] == "completed"
        assert done["position"] == committed["position"]
        assert bridge.serial.writes == before_simulation
        assert not any(b"PUMP" in line for line in bridge.serial.writes)

        report_targets = {row["id"]: row for row in payload["targets"]}
        assert report_targets[target_id]["included"] is True
        assert report_targets[excluded["id"]]["included"] is False
        for row in (target, excluded):
            reported = report_targets[row["id"]]
            for key in ("shape", "points", "gx", "gy", "area_before"):
                assert reported[key] == row[key]
        assert report_targets[target_id]["Z_focus"] == focused_target["Z_focus"]
        assert report_targets[target_id]["focus"]["evidence"] == "mock_focus"
        assert report_targets[target_id]["focus"]["result"] == focus_record
        adjustments = report_targets[target_id]["manual_adjustments"]
        assert len(adjustments) == 1 and adjustments[0]["delta_steps"]["x"] == 32
        assert adjustments[0]["evidence"] == "mock_pulse_ledger"
        assert adjustments[0]["physical_effect_verified"] is False
        assert report_targets[excluded["id"]].get("Z_focus") is None

        assert payload["spray"]["status"] == payload["recheck"]["status"] == "completed"
        assert payload["spray"]["target_ids"] == [target_id]
        assert payload["recheck"]["rounds"]
        for stage in ("spray", "recheck"):
            assert payload[stage]["source"] == "mock"
            assert payload[stage]["evidence"] == "synthetic_ui_scenario"
        readable = (local / "report.html").read_text(encoding="utf-8")
        assert "模拟喷洗" in readable and "模拟复检" in readable and target_id in readable
        print(json.dumps({"evidence": "mock_workflow_e2e", "tiles": plan.total, "targets": len(report_targets),
                          "Z_focus_um": focused_target["Z_focus"], "adjust_x_steps": 32,
                          "report_status": payload["status"], "archive_files": len(_inventory(local)),
                          "panorama_sha256": original["panorama.png"]}))
    finally:
        bridge.close()


def test_mock_workflow_finish_early_archives_report_with_missing_stages(tmp_path, monkeypatch):
    plan = fixture_scan_plan(monkeypatch)
    archive = tmp_path / "approved_archive"
    archive.mkdir()
    config = tmp_path / "kiosk.json"
    config.write_text(json.dumps({"mock_run_archive_dir": str(archive)}), encoding="utf-8")
    bridge = Bridge(tmp_path / "output", config_path=config, tick=0.01, timeout=6)

    try:
        (target, _excluded), source, original = _scan_and_annotate(bridge, plan)
        assert not bridge.snapshot()["workflow"]["ready"]
        before = list(bridge.serial.writes)

        def fail_report(_payload, _scan_dir):
            raise OSError("fixture report disk unavailable")

        with monkeypatch.context() as broken:
            broken.setattr(bridge.workflow_archive, "create", fail_report)
            send(bridge, "workflow.finish")
            failed, _ = answer_until_idle(bridge, timeout=30)
            assert failed["phase"] == "done" and not failed["pump"]
            assert failed["workflow"]["stage"] == "report_failed"
            assert failed["workflow"]["report"] is None
            assert "fixture report disk unavailable" in failed["workflow"]["error"]
            assert not list(archive.iterdir())

        send(bridge, "workflow.finish")
        answer_until_idle(bridge, timeout=30)
        done, local, payload = _wait_for_synced_report(bridge, archive)
        _assert_common_report(payload, done, local, source, original)
        assert payload["status"] == "incomplete"
        assert payload["spray"]["status"] == payload["recheck"]["status"] == "missing"
        assert not payload["spray"]["target_ids"] and not payload["recheck"]["rounds"]
        reported = next(row for row in payload["targets"] if row["id"] == target["id"])
        assert reported.get("Z_focus") is None
        assert not reported.get("manual_adjustments")
        assert bridge.serial.writes == before
    finally:
        bridge.close()
