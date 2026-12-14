"""Real bridge scan routes under serial and camera substitutes."""

from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
import json
import time

import numpy as np
import pytest

from demo.web_bridge import Bridge, IntentError, VERSION
from demo.xy_scan import MockScanCamera, plan_scan
from fake_f407 import PoweredF407


def send(bridge, intent, args=None):
    return bridge.submit(dict(protocol=VERSION, request_id=uuid4().hex, intent=intent, args=args or {}))


def answer_until_idle(bridge, timeout=25):
    end = time.monotonic() + timeout
    replied = set()
    with bridge.changed:
        while time.monotonic() < end:
            state = bridge.snapshot()
            if not state["busy"]:
                return state, replied
            pending = state["confirmation"]
            if pending is not None and pending["id"] not in replied:
                replied.add(pending["id"])
                send(bridge, "confirm", {"id": pending["id"], "answer": True})
            bridge.changed.wait(min(0.1, max(0, end - time.monotonic())))
    pytest.fail(f"scan did not finish: {bridge.snapshot()['scan']!r}")


def fixture_scan_plan(monkeypatch):
    plan = plan_scan(3, 3, frame_width_px=64, frame_height_px=43, pixel_pitch_mm=0.01375)
    monkeypatch.setattr("demo.xy_scan.plan_scan", lambda width, height, **settings: plan)
    return plan


def test_scan_real_bridge_then_shape_review(tmp_path, monkeypatch):
    plan = fixture_scan_plan(monkeypatch)
    board = PoweredF407()
    monkeypatch.setattr("serial.Serial", board.open)
    bridge = Bridge(tmp_path / "output", mode="real", serial_port="COM987",
                    config_path=tmp_path / "kiosk.json", tick=0.01, timeout=5)
    world = MockScanCamera(plan)

    class Camera:
        samples = 0

        def preview(self):
            return np.zeros((1, 1), dtype=np.uint8)

        def refresh_capture_frame(self, *, timeout, full_resolution):
            assert full_resolution and timeout > 0
            tile = plan.tiles[self.samples]
            position = bridge.sink.position()
            assert position.xy() == (tile.x_steps, -tile.y_steps)
            self.samples += 1
            return SimpleNamespace(frame=world.capture(tile))

        def close(self):
            pass

    camera = Camera()
    try:
        with bridge.lock:
            bridge._camera_provider = camera
            bridge.state.update(phase="live", camera=True, evidence="camera")
        with pytest.raises(IntentError, match="归零"):
            send(bridge, "detect", {"size_mm": 3})
        assert all(cmd in board.READ_ONLY for cmd in board.writes)
        send(bridge, "zero")
        answer_until_idle(bridge)
        send(bridge, "arm", {"mode": "session"})
        send(bridge, "detect", {"size_mm": 3})
        state, confirmations = answer_until_idle(bridge)
        assert state["phase"] == "review"
        assert len(confirmations) == plan.total - 1
        assert sum(line == b"ARM\r\n" for line in board.writes) == plan.total - 1
        assert state["targets"] == []
        assert camera.samples == plan.total == 35
        panorama = state["panorama"]
        assert panorama["frame_count"] == plan.total
        assert panorama["evidence"] == "real_scan"  # Real-route fixture, camera replaced.
        assert panorama["physical_effect_verified"] is False
        folder = bridge.root / "scans" / panorama["artifact_id"]
        assert (folder / "panorama.png").is_file()
        manifest = json.loads((folder / "scan_manifest.json").read_text(encoding="utf-8"))
        assert manifest["frame_count"] == 35 and not manifest["stopped"]
        assert manifest["stage_origin_steps"] == {"x": 0, "y": 0}

        polygon = [[20, 20], [40, 20], [30, 35]]
        rect = [[45, 41], [55, 41], [55, 51], [45, 51]]
        for geometry in ({"shape": "polygon", "points": polygon}, {"shape": "rect", "points": rect}):
            send(bridge, "target.annotate", {"geometry": geometry})
        targets = bridge.snapshot()["targets"]
        for target, (cx, cy) in zip(targets, ((30, 25), (50, 46))):
            assert target["gx"] == pytest.approx(cx * panorama["range_mm"]["width"] / panorama["width_px"], abs=.05)
            assert target["gy"] == pytest.approx(cy * panorama["range_mm"]["height"] / panorama["height_px"], abs=.05)
            assert target["source"] == "manual"
        send(bridge, "target.review", {"id": targets[0]["id"], "included": False})
        send(bridge, "target.review", {"id": targets[0]["id"], "included": True})
        send(bridge, "target.review", {"id": targets[1]["id"], "included": False})
        assert [target["included"] for target in bridge.snapshot()["targets"]] == [True, False]
    finally:
        bridge.close()


def test_scan_stop_saves_first_tile_and_never_sends_unconfirmed_move(tmp_path, monkeypatch):
    plan = fixture_scan_plan(monkeypatch)
    board = PoweredF407()
    monkeypatch.setattr("serial.Serial", board.open)
    bridge = Bridge(tmp_path / "output", mode="real", serial_port="COM987",
                    config_path=tmp_path / "kiosk.json", tick=0.01, timeout=5)
    world = MockScanCamera(plan)
    frame = world.capture(plan.tiles[0])
    camera = SimpleNamespace(preview=lambda: frame, close=lambda: None,
                             refresh_capture_frame=lambda **kwargs: SimpleNamespace(frame=frame))
    try:
        with bridge.lock:
            bridge._camera_provider = camera
            bridge.state.update(phase="live", camera=True, evidence="camera")
        send(bridge, "zero")
        answer_until_idle(bridge)
        send(bridge, "arm", {"mode": "session"})
        send(bridge, "detect", {"size_mm": 3})
        with bridge.changed:
            assert bridge.changed.wait_for(lambda: bridge.snapshot()["confirmation"] is not None, timeout=3)
        send(bridge, "stop")
        state, _ = answer_until_idle(bridge)
        assert state["stopped"] and state["phase"] == "stopped"
        assert all(cmd in board.READ_ONLY for cmd in board.writes)
        artifact = bridge.root / "scans" / state["scan"]["artifact_id"]
        manifest = json.loads((artifact / "scan_manifest.json").read_text(encoding="utf-8"))
        assert manifest["stopped"] and manifest["frame_count"] == 1
        assert manifest["missing_count"] == plan.total - 1
        assert (artifact / "panorama.png").is_file()
    finally:
        bridge.close()


def test_open_capture_close_with_optional_identifiers(tmp_path, monkeypatch):
    mirror = tmp_path / "mirror"
    mirror.mkdir()
    config = tmp_path / "kiosk.json"
    config.write_text(json.dumps({"archive_dir": str(mirror)}), encoding="utf-8")
    bridge = Bridge(tmp_path / "output", config_path=config, tick=0.01)
    try:
        send(bridge, "camera.open")
        for category, child, identity, prefix in [
            ("已固化的标准件", "cured_standard", {}, ""),
            ("未固化", "uncured", {"part_id": "P1", "device": "D2", "setup_id": "S3"}, "part-P1__device-D2__setup-S3__"),
            ("未固化", "uncured", {}, ""),
        ]:
            fields = dict(design_id="DES", batch_id="BATCH", resin_batch="RESIN", category=category, **identity)
            group_id = send(bridge, "dataset.open", fields)["group_id"]
            event = send(bridge, "dataset.capture", {"group_id": group_id, "role": "pre_develop"})
            local_photo = Path(event["path"])
            filename = local_photo.name
            assert filename.startswith(prefix + "mock-")
            send(bridge, "dataset.close", {"group_id": group_id})
            archived = mirror / "dataset_inbox" / group_id / child
            manifest = archived / (prefix + "group.json")
            deadline = time.monotonic() + 5
            while not manifest.exists() and time.monotonic() < deadline:
                time.sleep(.03)
            assert json.loads(manifest.read_text(encoding="utf-8"))["category"] == category
            assert (archived / filename).read_bytes() == local_photo.read_bytes()
            assert (archived / local_photo.with_suffix(".json").name).is_file()
    finally:
        bridge.close()
