"""Synthetic fixtures only. Reading a preview must never open the camera."""
import base64
from contextlib import closing
import sqlite3
from threading import Lock
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from demo import recheck_preview
from microcleaning.vision.recheck_ledger import record_round

RUN, ATTEMPT, VISIT = "1" * 24, "2" * 24, "3" * 24


def fixture(path, gold=False, real=False):
    before = np.full((60, 80), 124, np.uint8)
    before[10:20, 23:35] = 21
    after = before.copy()
    after[11:12, 25:28] = 124
    reference = np.full_like(before, 125) if gold else None
    destination = dict(x_steps=8, y_steps=10, z_steps=300, reference_epoch="r1")
    settings = dict(light=60, gain=3, exposure=75)
    row = record_round(path / "recheck.db", run_id=RUN + "-" + ATTEMPT, capture_id=VISIT,
                       before=before, after=after, gold=reference, comparable=gold,
                       targets={"T1": [0, 0, 80, 60]}, evidence="unverified" if real else "synthetic",
                       acquisition=dict(destination=destination, settings=settings, attempt_id=ATTEMPT))
    visit = dict(id="T1", visit_id=VISIT, round=1, arrived=True, attempt_id=ATTEMPT,
                 ledger_id=row["run_id"], source="real" if real else "mock", pump_connected=False,
                 settings=settings, destination=destination, result=row["results"][0],
                 recorded_utc=row["recorded_utc"], sha256=row["sha256"])
    return SimpleNamespace(root=path, session="isolated", mode=visit["source"], lock=Lock(),
                           state=dict(workflow=dict(run_id=RUN, visits=[visit]))), (before, after, reference)


@pytest.mark.parametrize("gold,real", [(True, False), (False, False), (True, True)])
def test_read_registered_visit_only(tmp_path, gold, real):
    bridge, frames = fixture(tmp_path, gold, real)
    original = (tmp_path / "recheck.db").read_bytes()
    result = recheck_preview.read_preview(bridge, VISIT)
    assert result["visit_id"] == VISIT and result["run_id"] == RUN and result["target_id"] == "T1"
    assert result["evidence"] == ("unverified" if real else "synthetic")
    for name, frame in zip(("before", "after", "gold"), frames):
        if frame is None:
            assert result[name] is None
        else:
            assert result[name].startswith("data:image/png;base64,")
            raw = base64.b64decode(result[name].split(",", 1)[1], validate=True)
            assert np.array_equal(frame, cv2.imdecode(np.frombuffer(raw, np.uint8), 0))
    assert original == (tmp_path / "recheck.db").read_bytes()


@pytest.mark.parametrize("key,value", [
    ("sha256", "9" * 64), ("round", 2), ("round", 0), ("id", "other"),
    ("source", "real"), ("source", "stale"), ("arrived", False), ("pump_connected", True),
    ("attempt_id", "b" * 24), ("settings", {}), ("record_error", "not verified"),
    ("unverified_result_sha256", "3" * 64), ("result", {"decision": "pass"})])
def test_mismatches_are_unavailable(tmp_path, key, value):
    bridge, _ = fixture(tmp_path)
    bridge.state["workflow"]["visits"][0][key] = value
    with pytest.raises(ValueError):
        recheck_preview.read_preview(bridge, VISIT)


@pytest.mark.parametrize("bad", ["../recheck.db", "e" * 24, None, "a" * 23, "a" * 25])
def test_bad_or_unregistered_id(tmp_path, bad):
    bridge, _ = fixture(tmp_path)
    with pytest.raises(ValueError):
        recheck_preview.read_preview(bridge, bad)


def test_hash_corruption_and_missing_ledger(tmp_path):
    bridge, _ = fixture(tmp_path)
    path = tmp_path / "recheck.db"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("update images set pgm=?", (b"invalid",))
    with pytest.raises(ValueError):
        recheck_preview.read_preview(bridge, VISIT)
    path.rename(tmp_path / "offline.db")
    with pytest.raises(ValueError):
        recheck_preview.read_preview(bridge, VISIT)
    assert not path.exists()


def test_stale_workflow_during_read_and_no_bridge_lock_on_io(tmp_path, monkeypatch):
    bridge, _ = fixture(tmp_path)
    real = recheck_preview._frames

    def change(root, record):
        assert not bridge.lock.locked()
        bridge.session = "restarted"
        return real(root, record)

    monkeypatch.setattr(recheck_preview, "_frames", change)
    with pytest.raises(ValueError):
        recheck_preview.read_preview(bridge, VISIT)


def test_wrong_bridge_mode_fails_closed(tmp_path):
    bridge, _ = fixture(tmp_path)
    bridge.mode = "real"
    with pytest.raises(ValueError):
        recheck_preview.read_preview(bridge, VISIT)


def test_second_visit_reads_first_baseline_and_current_observation(tmp_path):
    from demo.kiosk_evidence import inspect_frames

    bridge, _ = fixture(tmp_path)
    entries = bridge.state["workflow"]["visits"]
    first = recheck_preview.read_preview(bridge, VISIT)
    second = {key: entries[0][key] for key in
              ("id", "attempt_id", "ledger_id", "source", "pump_connected", "arrived", "destination")}
    second["visit_id"] = "4" * 24
    settings = entries[0]["settings"]
    pixels = iter([np.full((60, 80), n, np.uint8) for n in (160, 180)])
    inspect_frames(tmp_path, "mock", second, lambda: (next(pixels), settings), lambda: settings["light"])
    entries.append(second)
    preview = recheck_preview.read_preview(bridge, second["visit_id"])
    assert preview["round"] == 2
    assert preview["before"] == first["before"]
    assert preview["after"] != first["after"]
    assert preview["gold"] is None
    assert recheck_preview.read_preview(bridge, VISIT) == first


@pytest.mark.parametrize("token,tail,expected", [
    ("offline-only", VISIT, 200),
    ("", VISIT, 403),
    ("offline-only", VISIT + "?path=other.png", 400),
    ("offline-only", "e" * 24, 404),
])
def test_production_preview_get_without_sockets(tmp_path, token, tail, expected):
    from demo.web_bridge import Handler

    bridge, _ = fixture(tmp_path)
    bridge.token = "offline-only"
    # Exercise Handler's real local-origin / session checks and exact API route,
    # bypassing BaseHTTPRequestHandler.__init__, which would require a socket.
    handler = object.__new__(Handler)
    handler.server = SimpleNamespace(bridge=bridge, server_port=18081)
    handler.path = "/api/recheck-preview/" + tail
    handler.headers = {"Host": "127.0.0.1:18081", "X-MCV-Token": token}
    replies = []
    handler._json = lambda status, payload: replies.append((status, payload))
    handler.do_GET()
    assert len(replies) == 1 and replies[0][0] == expected
    payload = replies[0][1]
    if expected == 200:
        assert payload["visit_id"] == VISIT and payload["evidence"] == "synthetic"
    else:
        assert "error" in payload and not {"before", "after", "gold"}.intersection(payload)
