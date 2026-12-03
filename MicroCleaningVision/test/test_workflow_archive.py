"""Workflow reports are local first and publish unchanged to a configured archive."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from hashlib import sha256
import json

import pytest

from demo.workflow_archive import WorkflowArchive
from test_capture_store import PNG, wait_for


RUN_ID = "018fa123456789abcdef0123"


def _report(run_id=RUN_ID):
    return {
        "schema": "mcv-workflow-report-v1", "run_id": run_id,
        "started_at": datetime.fromisoformat("2026-12-03T10:00:00+08:00").timestamp(),
        "ended_at": datetime.fromisoformat("2026-12-03T10:01:00+08:00").timestamp(),
        "mode": "mock", "status": "completed", "physical_effect_verified": False,
        "scan": {"status": "completed", "evidence": "mock_scan", "parameters": {"width_mm": 3}},
        "targets": [{
            "id": "T1", "shape": "rect", "gx": 1.0, "gy": 2.0, "area_before": 0.25,
            "included": True, "Z_focus": 315, "focus": {"status": "focused"},
            "manual_adjustments": [{"delta_steps": {"x": 32, "y": 0}, "evidence": "synthetic_ui_scenario"}],
        }],
        "spray": {"status": "completed", "source": "mock", "evidence": "synthetic_ui_scenario", "target_ids": ["T1"]},
        "recheck": {"status": "completed", "source": "mock", "evidence": "synthetic_ui_scenario",
                    "rounds": [{"id": 1, "remaining_area": 0.02}]},
    }


def _scan(tmp_path):
    root = tmp_path / "scan"
    (root / "tiles").mkdir(parents=True)
    (root / "panorama.png").write_bytes(PNG)
    (root / "panorama_preview.png").write_bytes(PNG)
    (root / "tiles" / "tile-001.gray").write_bytes(bytes((0, 1, 2, 3)))
    manifest = {
        "schema": "mcv_xy_scan_v1", "panorama_file": "panorama.png",
        "preview": {"file": "panorama_preview.png", "width_px": 1, "height_px": 1},
        "tiles": [{"index": 0, "status": "captured", "gray8_file": "tiles/tile-001.gray"},
                  {"index": 1, "status": "missing"}],
    }
    (root / "scan_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (root / "unreferenced.txt").write_text("outside the bundle", encoding="utf-8")
    return root


def _hashes(folder):
    return {path.relative_to(folder).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in folder.rglob("*") if path.is_file()}


def test_local_and_remote_bundles_are_exact_and_report_evidence_is_explicit(tmp_path):
    local, destination = tmp_path / "local", tmp_path / "share"
    destination.mkdir()
    callbacks = []

    def changed(state):
        # The callback must be safe to call back into the store.
        assert archive.status(state["run_id"]) == state
        callbacks.append(state)

    archive = WorkflowArchive(local, destination, on_change=changed, retry_seconds=.025)
    try:
        original = _scan(tmp_path)
        initial = archive.create(_report(), original)
        bundle = local / RUN_ID
        assert initial["status"] == "pending"
        assert initial["links"]["html"] == f"/workflow-runs/{RUN_ID}/report.html"
        assert initial["links"]["json"] == f"/workflow-runs/{RUN_ID}/report.json"
        assert (bundle / "report.json").is_file()
        for name in ("scan_manifest.json", "panorama.png", "panorama_preview.png", "tiles/tile-001.gray"):
            assert (original / name).read_bytes() == (bundle / name).read_bytes()
        assert not (bundle / "unreferenced.txt").exists()
        expected = {"report.html", "report.json", "scan_manifest.json", "panorama.png",
                    "panorama_preview.png", "tiles/tile-001.gray"}
        assert set(initial["files"]) == expected
        assert json.loads((bundle / "sha256.json").read_text(encoding="utf-8")) == initial["files"]
        assert {name: digest for name, digest in _hashes(bundle).items() if name != "sha256.json"} == initial["files"]
        report = json.loads((bundle / "report.json").read_text(encoding="utf-8"))
        assert report == {**_report(), "artifacts": {
            "panorama": "panorama.png", "scan_manifest": "scan_manifest.json", "preview": "panorama_preview.png",
        }}
        rendered = (bundle / "report.html").read_text(encoding="utf-8")
        for part in ('src="panorama_preview.png"', 'href="panorama.png"', 'href="scan_manifest.json"',
                     "2026-12-03T02:00:00+00:00", "Z_focus", "315", "模拟喷洗", "模拟复检"):
            assert part in rendered
        wait_for(lambda: bool(callbacks) and callbacks[-1]["status"] == "synced")
        assert _hashes(destination / RUN_ID) == _hashes(bundle)
        assert archive.status(RUN_ID)["archive_path"] == str(destination / RUN_ID)
    finally:
        archive.close()


def test_missing_destination_is_not_created_and_retry_survives_restart(tmp_path):
    local, destination = tmp_path / "local", tmp_path / "share"
    archive = WorkflowArchive(local, destination, retry_seconds=.025)
    try:
        result = archive.create(_report(), _scan(tmp_path))
        assert result["status"] == "pending"
        wait_for(lambda: archive.status(RUN_ID)["error"] is not None)
        assert archive.status(RUN_ID)["archive_path"] is None
        assert not destination.exists()
        before = _hashes(local / RUN_ID)
    finally:
        archive.close()

    restarted = WorkflowArchive(local, destination, retry_seconds=.025)
    try:
        assert restarted.status(RUN_ID)["status"] == "pending"
        assert restarted.status(RUN_ID)["files"] == result["files"]
        assert not destination.exists()
        destination.mkdir()
        wait_for(lambda: restarted.status(RUN_ID)["status"] == "synced")
        assert _hashes(destination / RUN_ID) == before == _hashes(local / RUN_ID)
    finally:
        restarted.close()


def test_conflicting_remote_bundle_is_not_overwritten_and_failure_is_retained(tmp_path):
    local, destination = tmp_path / "local", tmp_path / "share"
    preexisting = destination / RUN_ID
    preexisting.mkdir(parents=True)
    (preexisting / "report.json").write_bytes(b"previous archive must be preserved")
    before = _hashes(preexisting)
    archive = WorkflowArchive(local, destination, retry_seconds=.025)
    try:
        archive.create(_report(), _scan(tmp_path))
        wait_for(lambda: archive.status(RUN_ID)["status"] == "failed")
        wait_for(lambda: (local / ".sync" / f"{RUN_ID}.json").is_file())
        state = archive.status(RUN_ID)
        assert state["error"] and state["error"] == state["last_error"]
        assert state["archive_path"] is None
        assert _hashes(preexisting) == before
        assert (local / RUN_ID / "report.json").is_file()
    finally:
        archive.close()
    restarted = WorkflowArchive(local, destination, retry_seconds=.025)
    try:
        assert restarted.status(RUN_ID)["last_error"] == state["last_error"]
        wait_for(lambda: restarted.status(RUN_ID)["status"] == "failed")
        assert _hashes(preexisting) == before
    finally:
        restarted.close()


def test_concurrent_identical_creation_is_idempotent_and_different_report_is_rejected(tmp_path):
    local = tmp_path / "local"
    archive = WorkflowArchive(local, None)
    original = _scan(tmp_path)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(archive.create, _report(), original) for _ in range(2)]
            first, second = (job.result(timeout=5) for job in jobs)
        assert first == second
        assert first["status"] == "pending"
        before = _hashes(local / RUN_ID)
        with pytest.raises(FileExistsError):
            archive.create({**_report(), "mode": "real"}, original)
        assert _hashes(local / RUN_ID) == before
    finally:
        archive.close()


def test_missing_or_unsafe_scan_sources_never_escape_bundle_directory(tmp_path):
    root = tmp_path / "local"
    archive = WorkflowArchive(root, None)
    try:
        missing = {**_report(), "status": "incomplete", "scan": None, "targets": [], "spray": None, "recheck": None}
        status = archive.create(missing)
        assert set(status["files"]) == {"report.html", "report.json"}
        report = json.loads((root / RUN_ID / "report.json").read_text(encoding="utf-8"))
        assert report["artifacts"] == {"panorama": None, "scan_manifest": None, "preview": None}
        assert "扫描文件缺失" in (root / RUN_ID / "report.html").read_text(encoding="utf-8")
        source = _scan(tmp_path)
        manifest = source / "scan_manifest.json"
        invalid = json.loads(manifest.read_text(encoding="utf-8"))
        invalid["tiles"][0]["gray8_file"] = "../outside.gray"
        manifest.write_text(json.dumps(invalid), encoding="utf-8")
        with pytest.raises(ValueError, match="取样文件路径"):
            archive.create(_report("another-run"), source)
        with pytest.raises(ValueError, match="运行编号"):
            archive.create(_report("../outside"), None)
        assert not (root / "another-run").exists()
        assert not (tmp_path / "outside").exists()
    finally:
        archive.close()
