"""Test the two pinned Python storage contracts in an isolated temporary directory.

Usage: python -B verify_inbox.py [--kiosk PATH] [--review PATH]
Needs Git, Python 3.12, NumPy, Pillow and OpenCV. No device or server is opened.
The positive fixture emulates camera metadata. Its synthetic pixels and catalogue
are confined to the temporary directory and have no experimental value.
"""
from __future__ import annotations

import argparse
import base64
from hashlib import sha256
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time


KIOSK = "5952fa76a82c6f4b57af5668f66851782b508e64"
REVIEW = "439e432113b3382b2ece72a2199230484da122e6"
TREES = Path("D:/翻墙ai/codex/worktrees")
OUTPUT = Path(__file__).resolve().with_name("inbox_checks.json")
DISCLAIMER = "仅供隔离软件测试。全部像素为合成夹具，正向样本模拟 camera 字段，绝非实拍、人工真值或训练数据。"


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def extract(repo, commit, source, dest, hashes):
    """Use immutable Git blobs even if a checkout has uncommitted changes."""
    path = "MicroCleaningVision/" + source
    data = subprocess.check_output(
        ["git", "-C", str(repo), "show", commit + ":" + path], timeout=30
    )
    dest.write_bytes(data)
    hashes[path] = sha256(data).hexdigest()


def exercise(root, result):
    import cv2
    import numpy as np
    import PIL
    from PIL import Image
    from demo import dataset_capture as contract
    from demo.capture_store import CaptureStore
    from fixture_review_store import Store

    result["versions"] = dict(python=sys.version.split()[0], numpy=np.__version__,
                              opencv=cv2.__version__, pillow=PIL.__version__)
    checks = result["checks"]
    archive = root / "isolated-archive"
    archive.mkdir()
    inbox = archive / "dataset_inbox"
    writer = CaptureStore(root / "isolated-kiosk", archive_dir=archive, retry_seconds=0.05)
    reader = Store(archive / "cured_uncured_v1")
    expected = {}

    def publish(n, roles, category="未固化", source="camera", reuse=None):
        group = contract.new_group(dict(
            category=category, design_id="FIXTURE", batch_id="OFFLINE",
            resin_batch="SYNTHETIC", part_id=f"TEST{n}", device="FAKE", setup_id="LAB0",
        ))
        local, fallback = writer.open_dataset(group)
        require(not fallback, "unexpected kiosk fallback")
        dest = inbox / group["group_id"]
        records = {}
        for index, role in enumerate(roles):
            require(role in contract.ROLES, "unsupported kiosk role")
            seed = n * 10 + index if reuse is None else reuse
            buf = io.BytesIO()
            pixels = np.random.default_rng(seed).integers(0, 256, size=(48, 64), dtype=np.uint8)
            Image.fromarray(pixels).save(buf, "PNG")
            png = buf.getvalue()
            frame = contract.PNG_PREFIX + base64.b64encode(png).decode("ascii")
            name = contract.dataset_filename(group, f"{source}-20000101T000000Z-{n*10+index:010x}.png")
            meta = dict(file=name, source=source, role=role, captured_at="2000-01-01T00:00:00Z",
                        stage_x=None, stage_y=None, stage_z=None, exposure_us=None,
                        gain=None, light_percent=None, focus_score=contract.preview_focus(frame),
                        synthetic_fixture=True)
            saved = writer.save_dataset_photo(local, frame, meta)
            require(saved.read_bytes() == png, "kiosk modified the source bytes")
            records[sha256(png).hexdigest()] = meta
        require(not dest.exists(), "an open group became visible in the archive")
        complete = contract.complete_group(group, dict(notes=DISCLAIMER))
        writer.close_dataset(local, complete)
        deadline = time.monotonic() + 8
        while not dest.is_dir() and time.monotonic() < deadline:
            time.sleep(0.02)
        folder = dest / contract.CATEGORY_DIRS[category]
        require(folder.is_dir(), "kiosk failed to publish the group")
        require(len(list(folder.iterdir())) == 1 + len(roles)*2, "published group incomplete")
        return folder, complete, records

    def rejected(label, folder, reason):
        before = reader.catalog.read_bytes()
        stats = reader.ingest(archive)
        require(stats["total"] == stats["skipped"] == len(expected) and stats["added"] == 0,
                f"{label} was partially imported")
        require(len(stats["errors"]) == 1 and stats["errors"][0]["name"] == folder.parent.name
                and reason in stats["errors"][0]["reason"], f"{label} unexpected result {stats}")
        require(reader.catalog.read_bytes() == before, f"{label} changed accepted records")
        checks[label] = dict(status="PASS", reason=stats["errors"][0]["reason"],
                             added=0, catalog_unchanged=True)
        # Set aside this test group so the next rejection is evaluated alone.
        folder.parent.rename(root / label)

    try:
        for n, category, roles, material in [
            (1, "未固化", ("pre_develop", "post_spray", "recheck"), "resin"),
            (2, "已固化的标准件", ("golden_clean",), "standard"),
        ]:
            _, group, records = publish(n, roles, category)
            for digest, meta in records.items():
                expected[digest] = (group, meta, material)
        first = reader.ingest(archive)
        require(first == dict(added=4, skipped=0, total=4, errors=[]), str(first))
        catalog = json.loads(reader.catalog.read_bytes())
        require(set(catalog["images"]) == set(expected), "original image hash set changed")
        for digest, (group, sidecar, material) in expected.items():
            entry = catalog["images"][digest]
            require(entry["metadata"] == dict(group=group, sidecar=sidecar)
                    and entry["group"] == group["group_id"] and entry["source"] == "inbox"
                    and entry["material"] == material, "metadata mismatch")
            require(entry["status"] == "pending" and entry["revision"] == 0
                    and not any(entry[k] for k in ("human_verified", "train_allowed", "test_ground_truth_allowed")),
                    "fixture unexpectedly approved for use")
            require(sha256(reader.image_path(digest).read_bytes()).hexdigest() == digest,
                    "review raw file differs from generated fixture")
        checks["publish_and_import"] = dict(status="PASS", groups=2, **first,
            roles=sorted(meta["role"] for _, meta, _ in expected.values()),
            byte_hashes_and_metadata_preserved=True, all_pending=True, open_groups_hidden=True)
        before = reader.catalog.read_bytes()
        repeat = reader.ingest(archive)
        require(repeat == dict(added=0, skipped=4, total=4, errors=[])
                and reader.catalog.read_bytes() == before, "rescan was not idempotent")
        checks["rescan"] = dict(status="PASS", catalog_unchanged=True, **repeat)
        folder, _, records = publish(3, ("pre_develop", "recheck"))
        missing = Path(list(records.values())[1]["file"]).with_suffix(".json")
        (folder / missing).rename(root / "withheld.json")
        rejected("missing_sidecar", folder, "缺照片、配套记录")
        folder, _, _ = publish(4, ("pre_develop",), source="mock")
        rejected("mock_source", folder, "非相机来源")
        folder, _, _ = publish(5, ("pre_develop",), reuse=10)
        rejected("same_bytes_different_group", folder, "相同原图已有不同来源")
    finally:
        writer.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kiosk", type=Path, default=TREES / "mcv-focus-integration-1215/3d")
    parser.add_argument("--review", type=Path, default=TREES / "mcv-review-integration-1216/3d")
    args = parser.parse_args()
    result = dict(status="FAIL", evidence="synthetic_fixture_only", disclaimer=DISCLAIMER,
                  kiosk=KIOSK, review=REVIEW, source_sha256={}, checks={},
                  untested=["触屏交互与取帧", "实机、真实样本及喷射", "共享盘和跨机同步", "HTTP 服务", "模型与训练"])
    try:
        with tempfile.TemporaryDirectory(prefix="mcv-inbox-") as temp:
            root = Path(temp)
            # Store._write_guard also keeps its lock inside this disposable tree.
            previous = tempfile.tempdir
            tempfile.tempdir = temp
            try:
                demo = root / "demo"
                demo.mkdir()
                (demo / "__init__.py").touch()
                for name in ("dataset_capture.py", "capture_store.py", "run_package.py"):
                    extract(args.kiosk, KIOSK, "demo/" + name, demo / name, result["source_sha256"])
                extract(args.review, REVIEW, "experiments/llm_preannotate/store.py",
                        root / "fixture_review_store.py", result["source_sha256"])
                sys.path.insert(0, temp)
                try:
                    exercise(root, result)
                finally:
                    sys.path.pop(0)
            finally:
                tempfile.tempdir = previous
        result["status"] = "PASS"
        result["temporary_directory_removed"] = not root.exists()
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f'{result["status"]} {len(result["checks"])} offline contract checks. {OUTPUT}')


if __name__ == "__main__":
    main()
