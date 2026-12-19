"""Product selection queue -> automatic review service -> matching kiosk acknowledgement.

Only generated PNGs go through the camera input boundary under TemporaryDirectory.
No real camera, serial port, machine config or Drive path is used.
"""
import argparse
from hashlib import sha256
from http.client import HTTPConnection
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time

from PIL import Image, ImageDraw, ImageFont

from pipeline import Pipeline
from server import ReviewServer, Studio
from store import Store


def require(value, problem):
    if not value:
        raise ValueError(problem)


def frame(index):
    """Visible test numbers make an omitted or substituted frame easy to spot."""
    picture = Image.new("RGB", (480, 360), (35, 42, 49))
    pen = ImageDraw.Draw(picture)
    for x in range(0, 480, 24):
        pen.line((x, 0, x, 360), fill=(48, 55, 62))
    for y in range(0, 360, 24):
        pen.line((0, y, 480, y), fill=(48, 55, 62))
    for n in range(index):
        x = 36 + n * 43
        pen.rounded_rectangle((x, 276, x+27, 311), radius=6, fill=(161, 198, 187))
    pen.text((29, 36), "TEST  /  SYNTHETIC", font=ImageFont.load_default(size=24), fill=(189, 197, 200))
    pen.text((28, 86), f"{index:02d}", font=ImageFont.load_default(size=132), fill="white")
    buf = io.BytesIO()
    picture.save(buf, "PNG")
    return buf.getvalue()


def until(predicate, reason, seconds=12):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.04)
    raise AssertionError(reason)


def prepare(kiosk, root, share):
    sys.path.insert(0, str(kiosk.resolve(strict=True)))
    from demo.capture_store import CaptureStore
    from demo.dataset_capture import new_group, dataset_filename

    def open_sender():
        return CaptureStore(root / "触屏本机", archive_dir=share, retry_seconds=.08)

    group = new_group(dict(design_id="DEMO-5", batch_id="合成联调", resin_batch="TEST",
                           part_id="A17", category="未固化", notes="仅临时目录演练，未接相机"))
    gid = group["group_id"]
    sender = open_sender()
    all_frames = {i: frame(i) for i in range(1, 6)}
    names, photos = {}, []
    try:
        local, _ = sender.open_dataset(group)
        for i, raw in all_frames.items():
            name = names[i] = dataset_filename(group, f"camera-20261219T08130{i}Z-{i:010d}.png")
            sender.save_dataset_photo(local, raw, dict(
                file=name, role="pre_develop", source="camera",
                captured_at=f"2026-12-19T08:13:0{i}+00:00", notes=f"演练样本 {i:02d}"))
            if i in (1, 3, 5):
                photos.append(dict(file=name, sha256=sha256(raw).hexdigest()))
        sender.close_dataset(local, group)
        sender.selection_edit(gid, names[2], selected=False)
        sender.selection_edit(gid, names[4], removed=True)
        sender.selection_edit(gid, names[3], role="recheck", notes="演练样本 03 · 观察边缘")
        require(sender.selection_list()["groups"][0]["state"] == "local", "closure was treated as send")
        chosen = [p["file"] for p in photos]
        first = sender.selection_send(gid, chosen)
        token = first["submission_id"]
        again = sender.selection_send(gid, chosen)
        require(first["state"] == "queued" and again["submission_id"] == token, "double tap changed send")
        require(not share.exists(), "created a substitute share while offline")
    finally:
        sender.close()
    return open_sender, local, all_frames, names, gid, token, photos


def check(kiosk, root, screenshot=None):
    share = root / "模拟 MCV-Captures"
    open_sender, local, frames, names, group, token, photos = prepare(kiosk, root, share)
    target = share / "dataset_receipts" / (token + ".json")
    published = share / "dataset_inbox" / group / "uncured"
    sender = open_sender()
    try:
        def remote_state():
            [row] = sender.selection_list()["groups"]
            require(row["submission_id"] == token, "restart lost submission")
            return row["state"]
        require(remote_state() == "queued" and not share.exists(), "premature success or no local queue")
        share.mkdir()
        until(lambda: remote_state() == "published", "restart did not resume publishing")
        require(not target.exists(), "premature receipt")
        require({p.name for p in published.glob("*.png")} == {p["file"] for p in photos}
                and len(list(published.iterdir())) == 7, "wrong selection published")
        require(not list(share.glob("camera-*.png")), "flat image bypass")
        result = receive(root, share, group, token, target, photos, remote_state, screenshot)
        for i, name in names.items():
            require((local / name).read_bytes() == frames[i], "original camera bytes changed")
    finally:
        sender.close()
    sender = open_sender()
    try:
        require(remote_state() == "received", "receipt not durable across kiosk restart")
        require(sender.selection_retry(group)["state"] == "received", "completed send repeated")
    finally:
        sender.close()
    return result


def receive(root, share, group, token, target, photos, remote_state, screenshot):
    store = Store(share / "cured_uncured_v1")
    studio = Studio(store, share, Pipeline(root / "cache"))
    service = ReviewServer(studio, "127.0.0.1", 0)
    thread = threading.Thread(target=service.serve_forever, args=(0.03,), daemon=True)
    thread.start()

    def request(path):
        client = HTTPConnection("127.0.0.1", service.server_port, timeout=10)
        try:
            client.request("GET", "/api/" + path)
            response = client.getresponse()
            data = response.read()
            require(response.status == 200, "HTTP request failed")
            return data if path.startswith("image/") else json.loads(data)
        finally:
            client.close()

    try:
        started = time.monotonic()
        watcher = threading.Thread(target=studio.watch, args=(60,), daemon=True)
        watcher.start()
        until(lambda: remote_state() == "received", "kiosk never acknowledged studio receipt")
        delay = round(time.monotonic() - started, 3)
        require(target.is_file() and request("receiver")["ready"], "automatic receiver not ready")
        report = request("state")["ingest"]
        require(report["added"] == 3 and not report["errors"], f"import failed {report}")
        previous = target.read_bytes()
        receipt = json.loads(previous)
        require(receipt["schema"] == "mcv-workbench-receipt-v1" and receipt["status"] == "received"
                and receipt["group_id"] == group and receipt["submission_id"] == token
                and receipt["count"] == 3 and receipt["photos"] == photos, "receipt mismatch")
        [manifest] = (share / "dataset_inbox" / group / "uncured").glob("*group.json")
        digest = json.loads(manifest.read_bytes())["workbench"]["metadata_sha256"]
        require(receipt.get("metadata_sha256") == digest, "receipt lost operator metadata")
        rows = request("state")["items"]
        expected = {row["file"]: row["sha256"] for row in photos}
        require(len(rows) == 3 and {r["name"]: r["id"] for r in rows} == expected, "wrong samples")
        for row in rows:
            require(row["source"] == "inbox" and row["status"] == "pending" and not row["human_verified"]
                    and row["group"] == group and row["capture"]["part_id"] == "A17", "wrong review state")
            require(sha256(request("image/" + row["id"])).hexdigest() == row["id"], "HTTP image differs")
            require(request("image/" + row["id"] + "?thumb=1").startswith(b"\xff\xd8"), "missing thumbnail")
        require(any(r["capture"]["role"] == "recheck" and "观察边缘" in r["capture"]["notes"]
                    for r in rows), "edited role/notes missing")
        target.unlink()  # Fault injection into this disposable share, never a manual import.
        until(target.is_file, "receiver did not restore a lost receipt automatically")
        require(len(request("state")["items"]) == 3 and target.read_bytes() == previous,
                "retry changed the group")
        if screenshot:
            require(not screenshot.exists(), "choose a new screenshot filename")
            subprocess.run(["node", str(Path(__file__).parent / "web/capture.contract.cjs"),
                            str(service.server_port), str(screenshot.resolve())], check=True, timeout=60)
        return dict(status="PASS", evidence="synthetic_only", selected=[1, 3, 5], excluded=[2, 4],
                    offline_pending=1, auto_receive_seconds=delay, published=3, received=3, http_original_hashes_verified=3,
                    thumbnails=3, duplicates_after_retry=0, receipt_stable=True, human_verified=0,
                    queued_restart=True, received_restart=True, kiosk_acknowledged=True,
                    originals_intact=5, manual_imports=0, role_edit=True, restored_receipt=True,
                    operator_metadata_bound=True,
                    real_camera=False, real_smb=False, browser_checked=bool(screenshot))
    finally:
        service.shutdown()
        service.server_close()
        studio.close()
        watcher.join(4)
        thread.join(2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kiosk", type=Path, required=True,
                        help="MicroCleaningVision directory from the official selection-enabled kiosk checkout")
    parser.add_argument("--screenshot", type=Path, help="new PNG path, enables browser assertions")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="mcv-capture-check-") as tmp:
        print(json.dumps(check(args.kiosk, Path(tmp), args.screenshot), indent=2))
