"""Isolated real-mode HTTP path. No device may be opened or enumerated here.

Run from MicroCleaningVision. The optional receiver is loaded only from a
specified local Git object. Every photo is synthetic, confined to tmp_path.
"""
from __future__ import annotations

import base64
import hashlib
import http.client
import importlib.util
import json
import os
import re
import subprocess
import threading
import time
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from urllib.parse import urlencode
from uuid import uuid4

import cv2
import numpy as np
import pytest
import serial
import serial.tools.list_ports as ports

from demo import mv_camera, web_bridge
from demo.capture_store import CaptureStore
from demo.web_bridge import Bridge, Server, VERSION
from fake_f407 import PoweredF407


def forbid(*args, **kwargs):
    raise AssertionError("offline capture test attempted physical device access")


class Frames:
    error = "TEST no camera"
    image = None

    def preview(self):
        return self.image

    def capture_settings(self):
        return 8000, 1

    def close(self):
        self.image = None

    def select(self, index):
        # Distinct, deterministic test targets. All frames stay inside tmp_path.
        img = np.full((270, 480, 3), 28, np.uint8)
        for x in range(7):
            cv2.circle(img, (80 + 45*x, 123 + index * 4), 10 + x, (186,)*3, 2)
        cv2.putText(img, f"SIMULATION ONLY   {index}", (22, 225),
                    cv2.FONT_HERSHEY_SIMPLEX, .72, (235,)*3, 1, cv2.LINE_AA)
        self.image = img
        return Bridge._encode_frame(img)[0]


def wait_for(func, timeout=8):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        value = func()
        if value:
            return value
        time.sleep(.04)
    raise AssertionError("timed out waiting for " + repr(func))


class Client:
    def __init__(self, server, camera, board):
        self.server = server
        self.camera = camera
        self.board = board
        self.origin = f"http://127.0.0.1:{server.server_port}"
        self.token = ""
        self.token = self.state()["csrf_token"]

    def http(self, path, body=None, *, token=None, expected=200, origin=None):
        headers = {"Origin": origin or self.origin, "Content-Type": "application/json",
                   "X-MCV-Token": self.token if token is None else token}
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=6)
        try:
            conn.request("POST" if body is not None else "GET", path,
                         json.dumps(body).encode() if body is not None else None, headers)
            response = conn.getresponse()
            raw = response.read()
            assert response.status == expected, (path, response.status, raw[:350])
            return raw if response.getheader("Content-Type") == "image/png" else json.loads(raw)
        finally:
            conn.close()

    def state(self):
        return self.http("/api/state")

    def act(self, action, args=None, rid=None, **options):
        return self.http("/api/intents", dict(protocol=VERSION, request_id=rid or str(uuid4()),
                                              intent=action, args=args or {}), **options)

    def group(self, gid):
        return next(g for g in self.http("/api/capture/groups")["groups"] if g["group_id"] == gid)

    def open(self):
        return self.act("dataset.open", dict(design_id="TEST", batch_id="OFFLINE",
                                             resin_batch="SIM", category="未固化"))["group_id"]

    def take(self, gid, index):
        encoded = self.camera.select(index)
        wait_for(lambda: self.state()["frame"] == encoded)
        shot = self.act("dataset.capture", dict(group_id=gid, role="pre_develop"))
        name = shot["last_photo"]["file"]
        path = "/api/capture/photo?" + urlencode(dict(group_id=gid, file=name))
        assert self.http(path) == base64.b64decode(encoded.split(",", 1)[1])
        return name


@contextmanager
def isolated_bridge(tmp_path, monkeypatch, mode="real"):
    """Only pass a fresh test directory. The production launcher is never invoked."""
    board, camera = PoweredF407(), Frames()
    with monkeypatch.context() as patch:
        patch.setenv("MCV_DATA_DIR", str(tmp_path / "test-data"))
        patch.setattr(ports, "comports", forbid)
        if hasattr(ports, "list_ports_windows"):
            patch.setattr(ports.list_ports_windows, "comports", forbid)
        patch.setattr(serial.Serial, "open", forbid)
        patch.setattr(serial, "Serial", board.open)
        patch.setattr(cv2, "VideoCapture", forbid)
        patch.setattr(mv_camera, "load_mvsdk", forbid)
        patch.setattr(mv_camera, "MindVisionFrames", lambda **kw: camera)
        patch.setattr(web_bridge, "CaptureStore", partial(CaptureStore, retry_seconds=.15))
        config = tmp_path / "kiosk.json"
        config.write_text(json.dumps(dict(serial_port="COM987", light_port=None, run_archive_dir=None,
                            capture_dir=str(tmp_path / "local"), archive_dir=str(tmp_path / "MCV-Captures"),
                            z_upper_limit_fitted=True, z_lower_limit_fitted=False)), encoding="utf8")
        bridge = Bridge(tmp_path / "output", config_path=config, mode=mode, tick=.02,
                        serial_port="COM987", light_serial_factory=forbid)
        try:
            with Server(("127.0.0.1", 0), bridge) as server:
                thread = threading.Thread(target=server.serve_forever, args=(.05,), daemon=True)
                thread.start()
                try:
                    yield Client(server, camera, board)
                finally:
                    server.shutdown()
                    thread.join(3)
        finally:
            bridge.close()
        assert not any(cmd.startswith((b"ARM", b"MOVE", b"PULSE", b"SPRAY", b"PUMP"))
                       for cmd in board.writes), board.writes


def five_pick_three(api):
    api.camera.select(0)
    api.act("camera.open")
    gid = api.open()
    names = [api.take(gid, n) for n in range(1, 6)]
    for i, name in enumerate(names):
        api.act("dataset.edit", dict(group_id=gid, file=name, selected=i % 2 == 0))
    api.act("dataset.edit", dict(group_id=gid, file=names[3], removed=True))
    api.act("dataset.edit", dict(group_id=gid, file=names[0], notes="隔离演练 · 无实物"))
    assert api.group(gid)["state"] == "local"
    wrong = dict(group_id=gid, files=names)
    api.act("dataset.send", wrong, expected=409)
    assert api.state()["dataset"]["group"]["group_id"] == gid
    picked = dict(group_id=gid, count=3, selection_sha256=api.group(gid)["selection_sha256"])
    rid = str(uuid4())
    sid = api.act("dataset.send", picked, rid)["submission_id"]
    assert api.act("dataset.send", picked, rid)["duplicate"]
    assert api.act("dataset.send", picked)["submission_id"] == sid
    assert api.act("dataset.send", dict(group_id=gid, files=names[::2]))["submission_id"] == sid
    assert not api.state()["dataset"]["group"]
    api.act("dataset.edit", dict(group_id=gid, file=names[0], removed=True), expected=409)
    return gid, names, sid


def test_mapped_output_refused_before_resolution_or_creation(tmp_path, monkeypatch):
    from tools.kiosk import launcher

    denied = tmp_path / "mapped" / "output"

    def fixed_only(path):
        if Path(path) == denied:
            raise ValueError("untrusted output volume")

    monkeypatch.setattr(launcher, "require_local_volume", fixed_only)
    monkeypatch.setattr(web_bridge, "require_local_volume", fixed_only)
    monkeypatch.setattr(Path, "resolve", forbid)
    monkeypatch.setattr(Path, "mkdir", forbid)
    with pytest.raises(web_bridge.IntentError, match="untrusted output volume"):
        Bridge(denied, mode="real", serial_port="COM987")
    with pytest.raises(ValueError, match="untrusted output volume"):
        launcher.Supervisor({}, tmp_path / "kiosk.json", tmp_path / "runtime", output_root=denied)


def test_compact_submission_keeps_the_8k_gate_and_detects_same_count_drift(tmp_path, monkeypatch):
    with isolated_bridge(tmp_path, monkeypatch) as api:
        api.camera.select(0)
        api.act("camera.open")
        gid = api.act("dataset.open", dict(design_id="D", batch_id="TEST", resin_batch="R",
                       part_id="样品" * 15, device="设备" * 15, setup_id="机械" * 15, category="未固化"))["group_id"]
        names = [api.take(gid, i+1) for i in range(26)]
        long_list = dict(group_id=gid, files=names)
        assert len(json.dumps(long_list, ensure_ascii=False).encode()) > 8192
        api.act("dataset.send", long_list, expected=413)
        args = dict(group_id=gid, count=len(names), selection_sha256=api.group(gid)["selection_sha256"])
        api.act("dataset.edit", dict(group_id=gid, file=names[0], notes="重新核对"))
        api.act("dataset.send", args, expected=409)
        assert api.state()["dataset"]["group"]["group_id"] == gid
        assert api.group(gid)["state"] == "local"
        args["selection_sha256"] = api.group(gid)["selection_sha256"]
        api.act("dataset.send", dict(args, count=True), expected=400)
        api.act("dataset.send", dict(args, count=len(names)-1), expected=409)
        receipt = api.act("dataset.send", args)
        assert receipt["state"] == "queued"
        assert api.act("dataset.send", args)["submission_id"] == receipt["submission_id"]
        assert {p["file"] for p in api.group(gid)["photos"] if p["selected"]} == set(names)


def test_stop_remains_available_during_slow_share_io(tmp_path, monkeypatch):
    from demo import capture_selection

    share = tmp_path / "MCV-Captures"
    share.mkdir()
    entered, release = threading.Event(), threading.Event()
    original = capture_selection.shutil.copyfile

    def copy(src, dst, *args, **kw):
        if Path(src).suffix == ".png" and share in Path(dst).parents:
            entered.set()
            if not release.wait(10):
                raise OSError("test did not release share I/O")
        return original(src, dst, *args, **kw)

    monkeypatch.setattr(capture_selection.shutil, "copyfile", copy)
    with isolated_bridge(tmp_path, monkeypatch) as api:
        try:
            gid, _, _ = five_pick_three(api)
            assert entered.wait(4)
            assert api.group(gid)["state"] == "queued"
            assert api.act("stop")["accepted"]
            assert api.state()["stopped"] and not release.is_set()
            api.act("camera.capture", expected=409)
        finally:
            release.set()
        wait_for(lambda: api.group(gid)["state"] == "published")
        assert not api.group(gid)["received_at"]


def test_http_selection_survives_offline_restart(tmp_path, monkeypatch):
    share = tmp_path / "MCV-Captures"
    with isolated_bridge(tmp_path, monkeypatch) as api:
        gid, names, sid = five_pick_three(api)
        assert api.group(gid)["state"] == "queued"
        assert not share.exists()
        old_token = api.token
    share.mkdir()
    with isolated_bridge(tmp_path, monkeypatch) as api:
        api.http("/api/capture/groups", token=old_token, expected=403)
        wait_for(lambda: api.group(gid)["state"] == "published")
        assert api.act("dataset.retry", {"group_id": gid})["submission_id"] == sid
        directory = share / "dataset_inbox" / gid / "uncured"
        assert {p.name for p in directory.glob("*.png")} == set(names[::2])
        assert len(list(directory.iterdir())) == 7
        assert len(api.group(gid)["photos"]) == 5
        assert not api.group(gid)["received_at"]
        assert api.state()["workflow"] is None


def test_http_requires_local_session_and_camera(tmp_path, monkeypatch):
    share = tmp_path / "MCV-Captures"
    share.mkdir()
    with isolated_bridge(tmp_path, monkeypatch) as api:
        for path in ("/api/capture/groups", "/api/capture/photo?group_id=G&file=x.png"):
            api.http(path, token="", expected=403)
            api.http(path, origin="http://example.invalid", expected=403)
        api.act("dataset.send", token="stale", expected=403)
        gid = api.open()
        api.act("camera.open")
        wait_for(lambda: api.state()["frame"])
        api.act("dataset.capture", dict(group_id=gid, role="pre_develop"), expected=409)
        api.act("camera.capture", expected=409)
        assert not api.group(gid)["photos"]
        name = api.take(gid, 7)
        api.act("camera.capture")
        api.http("/api/capture/photo?" + urlencode(dict(group_id=gid, file="../"+name)), expected=404)
        api.act("dataset.close", {"group_id": gid})
        assert api.group(gid)["state"] == "local"
    with isolated_bridge(tmp_path, monkeypatch) as api:
        assert api.group(gid)["state"] == "local"
    assert not list(share.iterdir())


def test_stalled_provider_blocks_capture_even_if_bridge_is_alive(tmp_path, monkeypatch):
    with isolated_bridge(tmp_path, monkeypatch) as api:
        api.camera.select(1)
        api.act("camera.open")
        gid = api.open()
        wait_for(lambda: api.state()["evidence"] == "camera")
        wait_for(lambda: api.state().get("capture_frame_stale"))
        api.act("dataset.capture", dict(group_id=gid, role="pre_develop"), expected=409)
        api.act("camera.capture", expected=409)
        # Same pixels, a new sample. A stationary part must not be rejected.
        api.camera.image = api.camera.image.copy()
        wait_for(lambda: not api.state()["capture_frame_stale"])
        api.act("dataset.capture", dict(group_id=gid, role="pre_develop"))
        assert len(api.group(gid)["photos"]) == 1


def test_mock_cannot_publish_or_resume_real_directory(tmp_path, monkeypatch):
    share = tmp_path / "MCV-Captures"
    share.mkdir()
    with isolated_bridge(tmp_path, monkeypatch, "mock") as api:
        api.act("camera.open")
        gid = api.open()
        photo = api.act("dataset.capture", dict(group_id=gid, role="pre_develop"))
        name = photo["last_photo"]["file"]
        api.act("dataset.send", dict(group_id=gid, files=[name]), expected=409)
        api.act("dataset.retry", dict(group_id=gid), expected=409)
        assert not api.http("/api/capture/groups")["archive_enabled"]
    assert not list(share.iterdir()) and not (tmp_path / "local").exists()


def workbench(tmp_path):
    """Read a pinned, reviewed receiver from the local object store without switching branches."""
    commit = os.environ.get("MCV_RECEIVER_COMMIT")
    if not commit:
        pytest.skip("optional second checkout: use acceptance/capture-live-1219/replay.py with --receiver")
    assert re.fullmatch("[0-9a-f]{40}", commit)
    repo = os.environ.get("MCV_REVIEW_REPO", str(Path(__file__).resolve().parents[2]))
    data = subprocess.check_output(["git", "--no-lazy-fetch", "-C", repo, "show",
        commit + ":MicroCleaningVision/experiments/llm_preannotate/store.py"])
    module_file = tmp_path / "receiver.py"
    module_file.write_bytes(data)
    spec = importlib.util.spec_from_file_location("isolated_receiver", module_file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.Store(tmp_path / "MCV-Captures" / "cured_uncured_v1", allow_simulated=True)


def test_real_receiver_and_http_roundtrip(tmp_path, monkeypatch):
    share = tmp_path / "MCV-Captures"
    share.mkdir()
    store = workbench(tmp_path)
    with isolated_bridge(tmp_path, monkeypatch) as api:
        gid, names, sid = five_pick_three(api)
        wait_for(lambda: api.group(gid)["state"] == "published")
        assert not api.group(gid)["received_at"] and not store.items()
        folder = share / "dataset_inbox" / gid / "uncured"
        assert len(list(folder.iterdir())) == 7
        receipts = share / "dataset_receipts"
        receipts.mkdir(exist_ok=True)
        receipt = receipts / (sid + ".json")
        chosen = {n: hashlib.sha256((folder / n).read_bytes()).hexdigest() for n in names[::2]}
        wrong = dict(schema="mcv-workbench-receipt-v1", status="received",
                     group_id=gid, submission_id=sid, count=3,
                     received_at="2026-12-19T00:00:00Z", metadata_sha256="0" * 64,
                     photos=[dict(file=n, sha256=h) for n, h in chosen.items()])
        receipt.write_text(json.dumps(wrong), encoding="utf8")
        wait_for(lambda: api.group(gid)["state"] == "issue")
        assert not api.group(gid)["received_at"]
        receipt.unlink()
        assert api.act("dataset.retry", {"group_id": gid})["submission_id"] == sid
        first = store.ingest(share)
        assert first == dict(added=3, skipped=0, errors=[], total=3), first
        wait_for(lambda: api.group(gid)["state"] == "received")
        readback = api.group(gid)
        proof = json.loads(receipt.read_text(encoding="utf8"))
        assert readback["received_at"] == proof["received_at"]
        assert {p["file"]: p["sha256"] for p in proof["photos"]} == chosen
        second = store.ingest(share)
        assert second == dict(added=0, skipped=3, errors=[], total=3)
        rows = store.items()
        assert len(rows) == 3 and {p["name"] for p in rows} == set(names[::2])
        assert all(not p["human_verified"] and p["group"] == gid for p in rows)
        assert any("隔离演练" in p["capture"]["notes"] for p in rows)
        assert {p["name"]: hashlib.sha256(store.image_path(p["id"]).read_bytes()).hexdigest()
                for p in rows} == chosen
        assert not api.state()["workflow"]
        api.act("dataset.retry", dict(group_id=gid))
        assert api.group(gid)["state"] == "received"
    with isolated_bridge(tmp_path, monkeypatch) as api:
        assert api.group(gid)["state"] == "received"
        assert api.group(gid)["received_at"] == proof["received_at"]
    if dest := os.environ.get("MCV_LIVE_PROOF"):
        report = dict(scope="synthetic frames, real Bridge HTTP and receiver in a temporary share",
                      hardware="NOT_PERFORMED", receiver=os.environ["MCV_RECEIVER_COMMIT"],
                      receiver_sha256=hashlib.sha256((tmp_path / "receiver.py").read_bytes()).hexdigest(),
                      captured=names, selected=names[::2], removed=names[3], unchecked=names[1],
                      group_id=gid, submission_id=sid, receipt=proof, stored_hashes=chosen,
                      first=first, rescan=second, human_verified=0, bad_metadata_accepted=False,
                      restart="received", workflow_created=False)
        Path(dest).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")


def test_real_receiver_rejects_modified_sidecar(tmp_path, monkeypatch):
    share = tmp_path / "MCV-Captures"
    share.mkdir()
    store = workbench(tmp_path)
    with isolated_bridge(tmp_path, monkeypatch) as api:
        gid, names, sid = five_pick_three(api)
        wait_for(lambda: api.group(gid)["state"] == "published")
        record = (share / "dataset_inbox" / gid / "uncured" / names[0]).with_suffix(".json")
        fields = json.loads(record.read_text(encoding="utf8"))
        fields["notes"] = "edited after submit"
        record.write_text(json.dumps(fields), encoding="utf8")
        stats = store.ingest(share)
        assert not stats["added"] and stats["errors"] and not store.items()
        wait_for(lambda: api.group(gid)["state"] == "rejected")
        assert api.group(gid)["submission_id"] == sid and not api.group(gid)["received_at"]
