"""Isolated kiosk archiver -> actual studio HTTP -> durable receipt, no hardware or real data."""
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
from uuid import uuid4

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


def publish(kiosk, root, share):
    sys.path.insert(0, str(kiosk.resolve(strict=True)))
    from demo.capture_store import CaptureStore
    from demo.dataset_capture import new_group, dataset_filename

    group = new_group(dict(design_id="DEMO-5", batch_id="模拟采集", resin_batch="TEST",
                           part_id="A17", category="未固化", notes="仅演练，未接相机"))
    sender = CaptureStore(root / "触屏本机", archive_dir=share, retry_seconds=0.05)
    all_frames = {i: frame(i) for i in range(1, 6)}
    selected = (1, 3, 5)
    photos = []
    try:
        local, _ = sender.open_dataset(group)
        for i in selected:
            name = dataset_filename(group, f"camera-20261219T08130{i}Z-{i:010d}.png")
            sender.save_dataset_photo(local, all_frames[i], dict(
                file=name, role="pre_develop", source="camera", notes=f"演练样本 {i:02d}"))
            photos.append(dict(file=name, sha256=sha256(all_frames[i]).hexdigest()))
        token = uuid4().hex
        group["simulation_only"] = True
        group["workbench"] = dict(submission_id=token, photos=photos)
        sender.close_dataset(local, group)
        require(not share.exists() and sender.dataset_snapshot()["archive_pending"] == 1,
                "offline group not retained")
        share.mkdir()
        published = share / "dataset_inbox" / group["group_id"] / "uncured"
        deadline = time.monotonic() + 8
        while not published.is_dir() and time.monotonic() < deadline:
            time.sleep(0.05)
        require(published.is_dir(), "group not published on reconnect")
        require({p.name for p in published.glob("*.png")} == {p["file"] for p in photos},
                "wrong selection published")
        require(not list(share.glob("camera-*.png")), "flat image bypass")
        require(not (share / "dataset_receipts").exists(), "premature receipt")
    finally:
        sender.close()
    return group["group_id"], token, photos


def check(kiosk, root, screenshot=None):
    share = root / "模拟 MCV-Captures"
    group, token, photos = publish(kiosk, root, share)
    target = share / "dataset_receipts" / (token + ".json")
    store = Store(share / "cured_uncured_v1", allow_simulated=True)
    studio = Studio(store, share, Pipeline(root / "cache"))
    service = ReviewServer(studio, "127.0.0.1", 0)
    thread = threading.Thread(target=service.serve_forever, args=(0.03,), daemon=True)
    thread.start()

    def request(path, post=False):
        client = HTTPConnection("127.0.0.1", service.server_port, timeout=10)
        try:
            client.request("POST" if post else "GET", "/api/" + path, body="{}" if post else None,
                           headers={"Content-Type": "application/json", "X-CSRF": studio.access.csrf})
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
        while not target.is_file() and time.monotonic() - started < 12:
            time.sleep(0.04)
        delay = round(time.monotonic() - started, 3)
        require(target.is_file(), "automatic scan did not acknowledge the group")
        report = request("state")["ingest"]
        require(report["added"] == 3 and not report["errors"], f"import failed {report}")
        previous = target.read_bytes()
        receipt = json.loads(previous)
        require(receipt["schema"] == "mcv-workbench-receipt-v1" and receipt["status"] == "received"
                and receipt["group_id"] == group and receipt["submission_id"] == token
                and receipt["count"] == 3 and receipt["photos"] == photos, "receipt mismatch")
        rows = request("state")["items"]
        expected = {row["file"]: row["sha256"] for row in photos}
        require(len(rows) == 3 and {r["name"]: r["id"] for r in rows} == expected, "wrong samples")
        for row in rows:
            require(row["source"] == "inbox" and row["status"] == "pending" and not row["human_verified"]
                    and row["group"] == group and row["capture"]["part_id"] == "A17", "wrong review state")
            require(sha256(request("image/" + row["id"])).hexdigest() == row["id"], "HTTP image differs")
            require(request("image/" + row["id"] + "?thumb=1").startswith(b"\xff\xd8"), "missing thumbnail")
        again = request("ingest", True)
        require(again["added"] == 0 and again["skipped"] == 3 and not again["errors"]
                and target.read_bytes() == previous, "retry changed the group")
        if screenshot:
            require(not screenshot.exists(), "choose a new screenshot filename")
            subprocess.run(["node", str(Path(__file__).parent / "web/capture.contract.cjs"),
                            str(service.server_port), str(screenshot.resolve())], check=True, timeout=60)
        return dict(status="PASS", evidence="synthetic_only", selected=[1, 3, 5], excluded=[2, 4],
                    offline_pending=1, auto_receive_seconds=delay, published=3, received=3, http_original_hashes_verified=3,
                    thumbnails=3, duplicates_after_retry=0, receipt_stable=True, human_verified=0,
                    real_camera=False, real_smb=False, browser_checked=bool(screenshot))
    finally:
        service.shutdown()
        service.server_close()
        studio.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kiosk", type=Path, required=True,
                        help="MicroCleaningVision directory from the 5952fa7 kiosk checkout")
    parser.add_argument("--screenshot", type=Path, help="new PNG path, enables browser assertions")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="mcv-capture-check-") as tmp:
        print(json.dumps(check(args.kiosk, Path(tmp), args.screenshot), indent=2))
