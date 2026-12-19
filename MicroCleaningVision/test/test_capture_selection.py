"""Explicit selection, local recovery and workbench v1 receipts.

All files live under pytest's private temporary directory. The camera stand-in
generates synthetic PNGs, never opens any device or the real dataset library.
"""
from copy import deepcopy
import hashlib
from io import BytesIO
import json
import re

from PIL import Image
import pytest

from demo.capture_selection import metadata_path
from demo.capture_store import CaptureStore
from demo.dataset_capture import new_group
from test_capture_store import photo, wait_for


def image(n):
    buf = BytesIO()
    Image.new("L", (16, 12), color=n).save(buf, format="PNG")
    return buf.getvalue()


def local_group(store, n=5, source="camera", **extra):
    group = new_group(dict(design_id="SIM-D", batch_id="SIM-B", resin_batch="FIXTURE",
                           category="未固化", notes="Generated camera fixture in pytest temp directory"))
    directory, _ = store.open_dataset(group)
    # Deliberately reverse random suffix ordering within one second.
    names = [photo(n - i, source) for i in range(n)]
    for i, name in enumerate(names, 1):
        meta = dict(file=name, source=source, role="pre_develop", light_percent=i * 10,
                    captured_at=f"2026-12-19T00:00:00.{i:03d}+00:00", focus_score=17.8, **extra)
        store.save_dataset_photo(directory, image(i), meta)
    return group, directory, names


def open_store(tmp, shared=True):
    archive = tmp / "share" if shared else None
    return CaptureStore(tmp / "local", archive_dir=archive, retry_seconds=.03)


def single(store):
    [one] = store.selection_list()["groups"]
    return one


def state(store, expected):
    wait_for(lambda: single(store)["state"] == expected)
    return single(store)


def digest(folder):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}


def delivery(share, gid, category="uncured"):
    target = share / "dataset_inbox" / gid / category
    group = json.loads((target / "group.json").read_text("utf8"))
    receipt = dict(schema="mcv-workbench-receipt-v1", group_id=gid, status="received",
                               submission_id=group["workbench"]["submission_id"],
                               count=len(group["workbench"]["photos"]),
                               photos=group["workbench"]["photos"][::-1],
                               received_at="2026-12-19T03:04:05.321+00:00")
    if "metadata_sha256" in group["workbench"]:
        receipt["metadata_sha256"] = group["workbench"]["metadata_sha256"]
    return target, group, receipt


def answer(share, receipt, *, token=None, raw=None):
    folder = share / "dataset_receipts"
    folder.mkdir(exist_ok=True)
    path = folder / ((token or receipt["submission_id"]) + ".json")
    stage = folder / ".receipt-staging"
    stage.write_text(raw if raw is not None else json.dumps(receipt), encoding="utf8")
    # Windows may briefly deny replacement while the polling reader holds the
    # previous receipt open. Like the workbench's next scan, retry the same bytes.
    def publish():
        try:
            stage.replace(path)
            return True
        except PermissionError:
            return False

    wait_for(publish)
    return path


def test_five_to_three_edit_remove_undo_retake_receipt_and_restart(tmp_path):
    share = tmp_path / "share"
    share.mkdir()
    store = open_store(tmp_path)
    try:
        group, directory, names = local_group(store)
        gid = group["group_id"]
        before = digest(directory)
        assert [p["file"] for p in single(store)["photos"]] == names
        assert store.selection_image(gid, names[0]) == image(1)
        with pytest.raises(ValueError, match="关闭"):
            store.selection_send(gid, names)
        store.selection_edit(gid, names[3], removed=True)
        old = store.selection_edit(gid, names[3], removed=False, selected=True)
        assert old["photos"][3]["selected"] and not old["photos"][3]["removed"]
        store.selection_edit(gid, names[3], removed=True)
        needs_retake = store.selection_edit(gid, names[0], retake=True)
        assert not needs_retake["photos"][0]["selected"]
        store.selection_edit(gid, names[0], retake=False, selected=True)
        store.selection_edit(gid, names[1], selected=False)
        store.selection_edit(gid, names[2], category="已固化的标准件", role="golden_clean", notes="清晰")
        store.close_dataset(directory, group)
        assert not list(share.iterdir())
        assert digest(directory) == before
        selected = names[::2]
        for stale in (names, [], selected * 2, [names[0], names[1], names[4]]):
            with pytest.raises(ValueError, match="重新核对"):
                store.selection_send(gid, stale)
        event = store.selection_send(gid, selected)
        assert event["state"] == "queued"
        sid = event["submission_id"]
        assert re.fullmatch("[a-f0-9]{32}", sid)
        assert store.selection_send(gid, selected[::-1])["submission_id"] == sid
        with pytest.raises(ValueError, match="冻结"):
            store.selection_edit(gid, names[2], role="recheck")
        assert not state(store, "published")["received_at"]
        target, published, receipt = delivery(share, gid, "cured_standard")
        assert published["category"] == "已固化的标准件"
        assert receipt["submission_id"] == sid and receipt["count"] == 3
        assert {p.name for p in target.iterdir()} == {"group.json", *selected,
                                                        *(name[:-4] + ".json" for name in selected)}
        for member in receipt["photos"]:
            name = member["file"]
            assert (target / name).read_bytes() == (directory / name).read_bytes()
            assert member["sha256"] == before[name]
        edited = json.loads((target / names[2]).with_suffix(".json").read_text("utf8"))
        assert edited["role"] == "golden_clean" and edited["notes"] == "清晰"
        payload = dict(group={k: v for k, v in published.items() if k != "workbench"},
                       sidecars=[json.loads((target / name).with_suffix(".json").read_text("utf8"))
                                 for name in sorted(selected)])
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
        assert receipt["metadata_sha256"] == hashlib.sha256(encoded.encode("utf8")).hexdigest()
        assert digest(directory) == before
        frozen = digest(target)
        answer(share, receipt)
        accepted = state(store, "received")
        assert accepted["received_at"] == receipt["received_at"]
        assert [f["file"] for f in accepted["photos"] if f["selected"]] == selected
        assert store.selection_retry(gid)["state"] == "received"
    finally:
        store.close()

    # A received batch never goes back to the queue, even with the share offline.
    offline = tmp_path / "offline"
    share.rename(offline)
    store = open_store(tmp_path)
    try:
        wait_for(lambda: store.dataset_snapshot()["archive_ready"])
        assert single(store) == accepted
        assert store.dataset_snapshot()["archive_pending"] == 0
        assert not share.exists() and digest(directory) == before
        assert digest(offline / target.relative_to(share)) == frozen
        with pytest.raises(ValueError, match="冻结"):
            store.selection_edit(gid, names[0], removed=True)
    finally:
        store.close()


def test_recovery_sends_only_explicit_consent_and_never_flat_camera_png(tmp_path):
    share = tmp_path / "share"
    store = open_store(tmp_path)
    try:
        plain, _ = store.save(image(9), photo(9, "camera"))
        first, a, names = local_group(store, n=1)
        store.close_dataset(a, first)
        group, b, names = local_group(store, n=2)
        store.selection_edit(group["group_id"], names[0], selected=False)
        store.close_dataset(b, group)
        gid = group["group_id"]
        send = store.selection_send(gid, names[1:])
        assert send["state"] == "queued" and not share.exists()
        assert not store.snapshot()["archive_enabled"]
        assert store.dataset_snapshot()["archive_pending"] == 1
    finally:
        store.close()
    share.mkdir()
    resumed = open_store(tmp_path)
    try:
        def batch():
            return next(g for g in resumed.selection_list()["groups"] if g["group_id"] == gid)
        wait_for(lambda: batch()["state"] == "published")
        assert list(share.iterdir()) == [share / "dataset_inbox"]
        assert [p.name for p in (share / "dataset_inbox").iterdir()] == [gid]
        target, frozen, good = delivery(share, gid)
        assert good["submission_id"] == send["submission_id"]
        assert [p["file"] for p in good["photos"]] == names[1:]
        before = digest(target)
        resumed.selection_retry(gid)
        def retry_finished():
            # Match the production reader. On Windows an uncoordinated open
            # can race an atomic replace of this private queue file.
            with resumed._local:
                return not json.loads(metadata_path(b).read_text("utf8")).get("retry")
        wait_for(retry_finished)
        assert batch()["state"] == "published" and digest(target) == before
        assert (target / names[1]).read_bytes() == image(2)
        assert plain.read_bytes() == image(9)
        assert not (target / names[0]).exists()
        assert not (share / plain.name).exists()
        assert frozen["group_id"] == gid
    finally:
        resumed.close()


@pytest.mark.parametrize("bad", [
    "schema", "group_id", "submission_id", "status", "count", "boolean", "incomplete", "file", "sha256",
    "duplicate", "time", "local_time", "corrupt", "duplicate_key", "unrelated_rejection",
    "metadata_sha256", "missing_metadata",
])
def test_mismatched_receipt_never_reports_acceptance_and_later_recovers(tmp_path, bad):
    share = tmp_path / "share"
    share.mkdir()
    store = open_store(tmp_path)
    try:
        group, directory, files = local_group(store, n=2)
        gid = group["group_id"]
        store.close_dataset(directory, group)
        store.selection_send(gid, files)
        state(store, "published")
        _, _, good = delivery(share, gid)
        wrong = deepcopy(good)
        raw = None
        if bad in ("schema", "group_id", "submission_id", "status"):
            wrong[bad] += "x"
        elif bad == "metadata_sha256":
            wrong[bad] = "0" * 64
        elif bad == "missing_metadata":
            del wrong["metadata_sha256"]
        elif bad in ("count", "boolean"):
            wrong["count"] = 1 if bad == "count" else True
        elif bad == "incomplete":
            wrong["photos"].pop()
        elif bad in ("file", "sha256"):
            wrong["photos"][0][bad] += "x"
        elif bad == "duplicate":
            wrong["photos"][0] = wrong["photos"][1]
        elif bad in ("time", "local_time"):
            wrong["received_at"] = ("2026-02-30T00:00:00Z" if bad == "time" else "2026-01-01T00:00:00+08:00")
        elif bad == "corrupt":
            raw = "{"
        elif bad == "duplicate_key":
            raw = '{"stat\\u0075s":"rejected",' + json.dumps(good)[1:]
        elif bad == "unrelated_rejection":
            wrong.update(status="rejected", reason="not ours", group_id="other-group")
        answer(share, wrong, token=good["submission_id"], raw=raw)
        assert state(store, "issue")["reason"]
        assert not single(store)["received_at"]
        answer(share, good)
        assert state(store, "received")["received_at"] == good["received_at"]
    finally:
        store.close()


def test_rejection_keeps_published_group_immutable_and_waits_for_correct_receipt(tmp_path):
    share = tmp_path / "share"
    share.mkdir()
    store = open_store(tmp_path)
    try:
        group, directory, names = local_group(store, n=1)
        gid = group["group_id"]
        store.close_dataset(directory, group)
        sent = store.selection_send(gid, names)
        state(store, "published")
        target, _, good = delivery(share, gid)
        before = digest(target)
        bad = {k: good[k] for k in ("schema", "group_id", "submission_id")}
        answer(share, dict(bad, status="rejected", reason="需要核对批次"))
        assert state(store, "rejected")["reason"] == "需要核对批次"
        assert store.selection_retry(gid)["submission_id"] == sent["submission_id"]
        state(store, "rejected")
        assert digest(target) == before
        answer(share, good)
        state(store, "received")
    finally:
        store.close()


@pytest.mark.parametrize("metadata", [
    {"source": "mock"}, {"original_source": "mock"}, {"simulation_only": True}, {"frame_kind": "synthetic_preview"}
])
def test_synthetic_and_mock_cannot_escape_to_configured_share(tmp_path, metadata):
    share = tmp_path / "share"
    share.mkdir()
    store = open_store(tmp_path)
    try:
        group, directory, names = local_group(store, **metadata)
        store.close_dataset(directory, group)
        with pytest.raises(ValueError, match="演练照片"):
            store.selection_send(group["group_id"], names)
        assert single(store)["state"] == "local" and not list(share.iterdir())
    finally:
        store.close()


def test_duplicate_pixels_original_drift_and_remote_collision(tmp_path):
    share = tmp_path / "share"
    store = open_store(tmp_path)
    try:
        group, directory, names = local_group(store, n=2)
        gid = group["group_id"]
        store.close_dataset(directory, group)
        (directory / names[1]).write_bytes(image(1))
        with pytest.raises(ValueError, match="重复"):
            store.selection_send(gid, names)
        (directory / names[1]).write_bytes(image(2))
        store.selection_send(gid, names)
        (directory / names[0]).write_bytes(image(3))
        share.mkdir()
        assert "原图已变化" in state(store, "issue")["reason"]
        assert not (share / "dataset_inbox" / gid).exists()
        conflict = share / "dataset_inbox" / gid / "uncured"
        conflict.mkdir(parents=True)
        note = conflict / "annotation.json"
        note.write_bytes(b"never change")
        (directory / names[0]).write_bytes(image(1))
        store.selection_retry(gid)
        assert "未覆盖" in state(store, "issue")["reason"]
        assert list(conflict.iterdir()) == [note] and note.read_bytes() == b"never change"
    finally:
        store.close()


def test_unsafe_names_unconfigured_archive_and_invalid_edits(tmp_path):
    with pytest.raises(ValueError, match="须分开"):
        CaptureStore(tmp_path / "share" / "captures", archive_dir=tmp_path / "share")
    store = open_store(tmp_path, shared=False)
    try:
        group, directory, names = local_group(store, n=1)
        gid = group["group_id"]
        with pytest.raises(ValueError):
            store.selection_image("../" + gid, names[0])
        with pytest.raises(ValueError):
            store.selection_image(gid, "../" + names[0])
        for forbidden in ({"role": "wrong"}, {"notes": []}, {"category": "wrong"}, {"selected": "yes"},
                          {"removed": 1}, {"source": "camera"}, {"retake": None}):
            with pytest.raises(ValueError):
                store.selection_edit(gid, names[0], **forbidden)
        store.close_dataset(directory, group)
        with pytest.raises(ValueError, match="未配置"):
            store.selection_send(gid, names)
        assert single(store)["state"] == "local"
    finally:
        store.close()


def test_different_destination_requires_manual_review(tmp_path):
    store = open_store(tmp_path)
    try:
        group, directory, names = local_group(store)
        store.close_dataset(directory, group)
        store.selection_send(group["group_id"], names)
    finally:
        store.close()
    other = tmp_path / "other"
    other.mkdir()
    restarted = CaptureStore(tmp_path / "local", archive_dir=other, retry_seconds=.03)
    try:
        assert "已变更" in state(restarted, "issue")["reason"]
        assert not list(other.iterdir())
    finally:
        restarted.close()


@pytest.mark.parametrize("overlap", ["same", "parent", "child"])
def test_capture_overlap_falls_back_without_touching_shared_files(tmp_path, overlap):
    archive = tmp_path / "structure" / "share"
    archive.mkdir(parents=True)
    old = archive / "existing.png"
    old.write_bytes(b"already here")
    unsafe = {"same": archive, "parent": archive.parent, "child": archive / "local"}[overlap]
    with pytest.raises(ValueError, match="须分开"):
        CaptureStore(unsafe, archive_dir=archive)
    default = tmp_path / "safe"
    store = CaptureStore(default, capture_dir=unsafe, archive_dir=archive, retry_seconds=.03)
    try:
        plain, fallback = store.save(image(2), photo(1, "camera"))
        assert fallback and plain.parent == default
        group, directory, names = local_group(store, n=1)
        assert directory.is_relative_to(default)
        store.close_dataset(directory, group)
        assert store.selection_image(group["group_id"], names[0]) == image(1)
        assert list(archive.iterdir()) == [old] and old.read_bytes() == b"already here"
    finally:
        store.close()


def test_legacy_inflight_submission_without_metadata_digest_can_still_be_received(tmp_path):
    store = open_store(tmp_path)
    try:
        group, directory, names = local_group(store, n=1)
        gid = group["group_id"]
        store.close_dataset(directory, group)
        sid = store.selection_send(gid, names)["submission_id"]
    finally:
        store.close()
    local = metadata_path(directory)
    old = json.loads(local.read_text("utf8"))
    del old["submission"]["group"]["workbench"]["metadata_sha256"]
    local.write_text(json.dumps(old), encoding="utf8")
    share = tmp_path / "share"
    share.mkdir()
    store = open_store(tmp_path)
    try:
        state(store, "published")
        _, _, receipt = delivery(share, gid)
        assert "metadata_sha256" not in receipt and receipt["submission_id"] == sid
        answer(share, receipt)
        assert state(store, "received")["submission_id"] == sid
    finally:
        store.close()


def test_auto_restore_only_missing_unconfirmed_delivery_without_overwriting_existing(tmp_path):
    share = tmp_path / "share"
    share.mkdir()
    store = open_store(tmp_path)
    try:
        group, directory, names = local_group(store, n=2)
        gid = group["group_id"]
        store.close_dataset(directory, group)
        sid = store.selection_send(gid, names)["submission_id"]
        state(store, "published")
        target, _, receipt = delivery(share, gid)
        before = digest(target)
        target.parent.rename(tmp_path / "first-delivery")
        wait_for(target.exists)
        assert digest(target) == before and single(store)["submission_id"] == sid
        # Simulate a different writer taking this group ID. No overwrite.
        note = target / "other-annotation.json"
        note.write_bytes(b"untouchable")
        store.selection_retry(gid)
        assert "未覆盖" in state(store, "issue")["reason"]
        assert note.read_bytes() == b"untouchable"
        note.unlink()
        store.selection_retry(gid)
        state(store, "published")
        answer(share, receipt)
        state(store, "received")
        target.parent.rename(tmp_path / "consumed")
        assert store.selection_retry(gid)["state"] == "received"
        wait_for(lambda: store.dataset_snapshot()["archive_pending"] == 0)
        assert not target.parent.exists()
    finally:
        store.close()


def test_receiver_consumed_group_and_returned_receipt_before_restart(tmp_path):
    share = tmp_path / "share"
    share.mkdir()
    store = open_store(tmp_path)
    try:
        group, directory, names = local_group(store, n=1)
        gid = group["group_id"]
        store.close_dataset(directory, group)
        store.selection_send(gid, names)
        state(store, "published")
        target, _, receipt = delivery(share, gid)
    finally:
        store.close()
    target.parent.rename(tmp_path / "consumed")
    answer(share, receipt)
    store = open_store(tmp_path)
    try:
        assert state(store, "received")["received_at"] == receipt["received_at"]
        assert not target.parent.exists()
    finally:
        store.close()


@pytest.mark.parametrize("path", [
    r"\\fixture\share\private", "//fixture/share/private", r"\\?\UNC\fixture\share",
    r"\\?\Z:\private", r"\\.\Z:\private", r"\??\Z:\private",
])
def test_unc_or_device_name_never_queries_any_drive(path, monkeypatch):
    from tools.kiosk import local_volume

    monkeypatch.setattr(local_volume, "_WINDOWS", True)

    def forbidden(*args):
        pytest.fail("a UNC or device path must not cause a volume query")

    monkeypatch.setattr(local_volume, "_query_dos_device", forbidden)
    monkeypatch.setattr(local_volume, "_drive_type", forbidden)
    with pytest.raises(ValueError, match="本机固定磁盘"):
        local_volume.require_local_volume(path)


@pytest.mark.parametrize("mapping", [
    r"\Device\Mup\fixture\share", r"\Device\LanmanRedirector\;Z:000\fixture\share",
    r"\Device\WebDavRedirector\fixture", r"\??\C:\local-subst", r"\??\UNC\fixture\share",
    r"\Device\HarddiskVolume8\alias", "", r"\Device\UnknownProvider",
])
def test_unsafe_default_is_rejected_before_drive_type_or_directory_lookup(mapping, monkeypatch):
    from demo import capture_store
    from tools.kiosk import local_volume

    queried = []
    monkeypatch.setattr(local_volume, "_WINDOWS", True)

    def query(drive):
        queried.append(drive)
        return mapping

    def forbidden(*args):
        pytest.fail("mapped drive reached GetDriveTypeW or directory traversal")

    monkeypatch.setattr(local_volume, "_query_dos_device", query)
    monkeypatch.setattr(local_volume, "_drive_type", forbidden)
    monkeypatch.setattr(capture_store, "safe", forbidden)
    with pytest.raises(ValueError, match="本机固定磁盘"):
        CaptureStore(r"Z:\fixture\private")
    assert queried == ["Z:"]


@pytest.mark.parametrize("kind", [0, 1, 2, 3, 4, 5, 6])
def test_only_known_local_fixed_drive_is_accepted(kind, monkeypatch):
    from tools.kiosk import local_volume

    calls = []
    monkeypatch.setattr(local_volume, "_WINDOWS", True)

    def query(drive):
        calls.append(drive)
        return r"\Device\HarddiskVolume12"

    def get_type(root):
        calls.append(root)
        return kind

    monkeypatch.setattr(local_volume, "_query_dos_device", query)
    monkeypatch.setattr(local_volume, "_drive_type", get_type)
    if kind == 3:
        local_volume.require_local_volume("C:/fixture/output")
    else:
        with pytest.raises(ValueError, match="本机固定磁盘"):
            local_volume.require_local_volume("C:/fixture/output")
    assert calls == ["C:", "C:\\"]


def test_mapped_configuration_never_probed_and_only_private_default_is_used(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from demo import capture_store
    from tools.kiosk import local_volume

    local = tmp_path / "safe"
    # Synthetic drive letters and local namespace answers; never inspect any
    # actual mapping, even on a machine with a drive assigned to that letter.
    drive = tmp_path.drive or "C:"
    mapped = "Z:" if drive.upper() != "Z:" else "Y:"
    queried, inspected = [], []
    monkeypatch.setattr(local_volume, "_WINDOWS", True)
    monkeypatch.setattr(local_volume, "os", SimpleNamespace(
        fsdecode=local_volume.os.fsdecode, getcwd=lambda: drive + "\\fixture"))

    def query(letter):
        queried.append(letter)
        return r"\Device\Mup\fixture\share" if letter == mapped else r"\Device\HarddiskVolume12"

    def get_type(root):
        assert root == drive + "\\"
        return 3

    original_safe = capture_store.safe

    def guard(path):
        assert not str(path).startswith(mapped), "no filesystem probes on the redirected drive"
        inspected.append(path)
        return original_safe(path)

    monkeypatch.setattr(local_volume, "_query_dos_device", query)
    monkeypatch.setattr(local_volume, "_drive_type", get_type)
    monkeypatch.setattr(capture_store, "safe", guard)
    store = CaptureStore(local, capture_dir=mapped + r"\fixture\private")
    try:
        path, fallback = store.save(image(1), photo(8, "camera"))
        assert fallback and path.parent == local
        group, directory, names = local_group(store, n=1)
        assert directory.is_relative_to(local)
        store.close_dataset(directory, group)
        assert store.selection_image(group["group_id"], names[0]) == image(1)
        assert single(store)["state"] == "local"
        assert queried.count(mapped) == 1 and inspected
        # If a formerly safe drive is later redirected, no new file is written.
        monkeypatch.setattr(local_volume, "_query_dos_device", lambda _: r"\Device\Mup\fixture\share")
        with pytest.raises(ValueError, match="本机固定磁盘"):
            store.save(image(2), photo(9, "camera"))
        assert not (local / photo(9, "camera")).exists()
    finally:
        store.close()
