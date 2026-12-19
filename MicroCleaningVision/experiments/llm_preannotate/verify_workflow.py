"""Disposable group -> desk -> YOLO exercise. Never use the actual review store."""
import argparse
from hashlib import sha256
import http.client
import json
from pathlib import Path
import tempfile
import threading

from PIL import Image, ImageDraw

from pipeline import Pipeline
from server import ReviewServer, Studio
from store import Store


def ensure(value, message):
    if not value:
        raise ValueError(message)


def fixture(archive):
    """Synthetic, deliberately non-square images, two views per group."""
    for i in range(4):
        group = f"fixture-{i}"
        folder = archive / "dataset_inbox" / group / "uncured"
        folder.mkdir(parents=True)
        photos = []
        for j in range(2):
            image = Image.new("RGB", (320, 240), (207-i*2, 212-j, 213))
            draw = ImageDraw.Draw(image)
            draw.rectangle((20, 15, 280, 42), fill=(100, 99, 98))
            draw.rectangle((100,95,177,154), fill=(86,83,79))
            name = f"camera-20261219T1100{i}{j}Z-demo.png"
            image.save(folder / name)
            photos.append(dict(file=name, sha256=sha256((folder / name).read_bytes()).hexdigest()))
            (folder / name).with_suffix(".json").write_text(json.dumps(dict(
                source="camera", file=name, role="pre_develop")), encoding="utf-8")
        (folder / "group.json").write_text(json.dumps(dict(
            group_id=group, category="未固化", design_id="example", batch_id=group, part_id=group,
            resin_batch="simulated", workbench=dict(submission_id=f"{i + 1:032x}", photos=photos))),
            encoding="utf-8")


def check(archive, use_sam):
    fixture(archive)
    store = Store(archive / "cured_uncured_v1")
    desk = Studio(store, archive, Pipeline(archive / "cache"))
    service = ReviewServer(desk, "127.0.0.1", 0)
    thread = threading.Thread(target=service.serve_forever, args=(.03,), daemon=True)
    thread.start()

    def call(url, data=None):
        conn = http.client.HTTPConnection("127.0.0.1", service.server_port, timeout=180)
        try:
            conn.request("GET" if data is None else "POST", "/api/" + url,
                         body=json.dumps(data) if data is not None else None,
                         headers={"Content-Type": "application/json", "X-CSRF": desk.access.csrf})
            response = conn.getresponse()
            body = json.loads(response.read())
            ensure(response.status == 200, str(body.get("error", url)))
            return body
        finally:
            conn.close()

    try:
        ensure(call("ingest", {})["added"] == 8, "ingest failed")
        ensure(call("ingest", {})["added"] == 0, "duplicate capture")
        rows = call("state")["items"]
        ensure(len(rows) == 8 and all(r["material"] == "resin" and r["source"] == "inbox"
                                      for r in rows), "bad source or material")
        sam_masks = 0
        if use_sam:
            key = rows[0]["id"]
            ensure(call("process", dict(ids=[key], mode="v2.1"))["queued"] == 1, "queue")
            desk.pool.shutdown(wait=True)
            draft = call("item/" + key)
            ensure(draft["status"] == "draft" and draft["human_verified"] is False, "unexpected approval")
            ensure(draft["provenance"].get("sam_checkpoint_sha256"), "missing SAM")
            sam_masks = sum(bool(i.get("mask")) for i in draft["instances"])
            ensure(sam_masks, "no masks generated")
            chosen = next(i for i in draft["instances"] if i.get("mask"))
            check_edit = call("brush", dict(id=key, revision=1, instance=chosen,
                 strokes=[dict(mode="add", radius=3, points=[[150,120],[149,122]])]))
            ensure(check_edit["instance"]["origin"] == "human_brush", "SAM edit")
            ensure(call("item/" + key)["revision"] == 1, "preview wrote a revision")
        ensure(not call("export", {"dry_run": True})["eligible"], "draft leaked into export")
        for row in rows:
            item = call("item/" + row["id"])
            base = dict(id=row["id"], revision=item["revision"])
            # A scripted reviewer on a known fixture. No automatic approval of live images.
            shape = dict(id="cured", cls=0, polygon=[[20,15],[280,15],[280,42],[20,42]])
            target = dict(id="uncured", cls=1, box=[100,95,177,154])
            ensure(call("contours", dict(base, instances=[target]))["issues"][0]["code"] == "box",
                   "box counted as a mask")
            target = dict(id="uncured", cls=1, polygon=[[100,95],[177,95],[177,154],[100,154]])
            target = call("brush", dict(base, instance=target,
                          strokes=[dict(mode="erase", radius=3, points=[[120,110]])]))["instance"]
            fixed = call("tidy", dict(base, instance=target))
            ensure(fixed["filled"] > 0, "hole not detected")
            objects = [shape, fixed["instance"]]
            ensure(not call("contours", dict(base, instances=objects))["issues"], "geometry")
            decision = call("review", dict(base, action="approve", instances=objects,
                            confirm_substrate=True, note="synthetic integration test"))
            ensure(decision["human_verified"] and not decision["reviewer"]
                   and not decision["train_allowed"], "review gate")
        config = dict(rotation=True, lighting=True)
        test = call("export", dict(config, dry_run=True))
        ensure(test["ready"] and test["eligible"] == 8 and not (store.root / "exports").exists(),
               "preflight failed or touched disk")
        report = call("export", dict(config, dry_run=False))
        data = Path(report["path"]).resolve(strict=True)
        folder = data.parent
        evidence = json.loads((folder / "manifest.json").read_bytes())
        sets = {}
        for item in evidence["sources"]:
            split = item["split"]
            ensure(sets.setdefault(item["group"], split) == split, "group leaked")
            ensure(len(item["files"]) == (6 if split == "train" else 1), "invalid variants")
            for sample in item["files"]:
                ensure(len((folder / sample["label"]).read_text().splitlines()) == 2, "lost instance")
        checks = (folder / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
        for line in checks:
            digest, filename = line.split("  ", 1)
            ensure(sha256((folder / filename).read_bytes()).hexdigest() == digest, "integrity")
        ensure((report["train"], report["val"], report["augmented"]) == (6,2,30), "unexpected split")
        return data, dict(evidence="synthetic_only", real_sam=use_sam, sam_masks=sam_masks,
                          groups=len(sets), source_images=len(rows), status="PASS", sha256_verified=len(checks),
                          training_started=False, counts=evidence["counts"])
    finally:
        service.shutdown()
        service.server_close()
        desk.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sam", action="store_true", help="Run the local CUDA SAM on one generated image")
    parser.add_argument("--keep-fixture", action="store_true", help="Keep under a new temporary directory")
    args = parser.parse_args()
    if args.keep_fixture:
        path, summary = check(Path(tempfile.mkdtemp(prefix="mcv-yolo-fixture-")), args.sam)
        print("SYNTHETIC", path)
    else:
        with tempfile.TemporaryDirectory(prefix="mcv-yolo-fixture-") as scratch:
            _, summary = check(Path(scratch), args.sam)
    print(json.dumps(summary, indent=2))
