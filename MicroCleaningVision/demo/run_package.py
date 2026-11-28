"""Immutable run packages and a separate, atomic upload ledger (Delta 11).

No controller or device imports. Unknown observations stay null. SVG exports use
the kiosk's installed Chromium browser to rasterize the exact displayed bytes.
"""
from __future__ import annotations

import base64
import copy
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import zipfile


class DatasetError(ValueError):
    def __init__(self, code, message, status=409):
        self.code, self.status = code, status
        super().__init__(message)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def valid_run_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", value):
        raise DatasetError("INVALID_RUN_ID", "无效的数据包编号", 400)
    return value


def canonical_zip(directory):
    """Version 1 wire encoding; also reproduced by the standalone pull client."""
    directory = Path(directory)
    files = {p.relative_to(directory).as_posix(): p for p in directory.rglob("*") if p.is_file()}
    directories = {"images/", "focus/"}
    for name in files:
        directories.update(parent.as_posix() + "/" for parent in Path(name).parents if parent != Path("."))
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as archive:
        for name in sorted(set(files) | directories):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.compress_type = zipfile.ZIP_STORED
            info.external_attr = ((0o40755 << 16) | 0x10) if name.endswith("/") else (0o100644 << 16)
            archive.writestr(info, b"" if name.endswith("/") else files[name].read_bytes())
    return output.getvalue()


def export_image(source, destination):
    """Copy PNG bytes or rasterize the very same SVG; never substitute a frame."""
    if source is None:
        return False
    destination = Path(destination)
    if isinstance(source, (str, Path)) and not str(source).startswith("data:"):
        data = Path(source).read_bytes()
    elif isinstance(source, str) and source.startswith("data:"):
        header, encoded = source.split(",", 1)
        if ";base64" not in header:
            raise DatasetError("IMAGE_FORMAT", "图像必须使用 base64 数据", 400)
        data = base64.b64decode(encoded, validate=True)
    elif isinstance(source, bytes):
        data = source
    else:
        raise DatasetError("IMAGE_FORMAT", "不支持的当轮图像来源", 400)
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        destination.write_bytes(data)
        return True
    if data.lstrip().startswith(b"<svg"):
        # Preserve the exact source alongside its PNG so rasterization is auditable.
        destination.with_suffix(".svg").write_bytes(data)
        browser = os.environ.get("MCV_IMAGE_BROWSER") or next((str(p) for p in (
            Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
            Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe",
        ) if p.is_file()), None) or shutil.which("chromium") or shutil.which("google-chrome")
        if not browser:
            raise DatasetError("IMAGE_EXPORT_FAILED", "当轮 SVG 导出需要已安装的 Kiosk 浏览器", 500)
        import xml.etree.ElementTree as ET
        svg = ET.fromstring(data)
        width, height = int(svg.attrib["width"]), int(svg.attrib["height"])
        if not (1 <= width <= 8192 and 1 <= height <= 8192):
            raise DatasetError("IMAGE_EXPORT_FAILED", "图像尺寸不支持", 500)
        with tempfile.TemporaryDirectory(prefix="mcv_image_export_") as temporary:
            root = Path(temporary)
            image = root / "image.svg"
            image.write_bytes(data)
            page = root / "image.html"
            page.write_text('<!doctype html><style>html,body{margin:0;padding:0;background:transparent}img{display:block}</style><img src="image.svg">', encoding="utf-8")
            capture = root / "capture.png"
            subprocess.run([browser, "--headless", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
                "--force-device-scale-factor=1", "--virtual-time-budget=1000",
                "--user-data-dir=" + str(root / "profile"), f"--window-size={width},{height}",
                "--screenshot=" + str(capture), page.as_uri()], check=True, timeout=30,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}))
            png = capture.read_bytes()
            if not png.startswith(b"\x89PNG\r\n\x1a\n") or tuple(int.from_bytes(png[i:i+4], "big") for i in (16, 20)) != (width, height):
                raise DatasetError("IMAGE_EXPORT_FAILED", "浏览器没有生成完整尺寸 PNG", 500)
            destination.write_bytes(png)
        return True
    # Files from future camera adapters may be JPEG; retain pixels, export PNG.
    import cv2
    import numpy as np
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    if image is None:
        raise DatasetError("IMAGE_FORMAT", "当轮图像无法解码", 400)
    ok, encoded = cv2.imencode(".png", image)
    if not ok:
        raise DatasetError("IMAGE_EXPORT_FAILED", "当轮图像无法导出", 500)
    destination.write_bytes(encoded.tobytes())
    return True


class RunPackageStore:
    def __init__(self, directory):
        self.root = Path(directory).resolve()
        self.runs = self.root / "runs"
        self.runs.mkdir(parents=True, exist_ok=True)
        self.index_path = self.root / "index.json"
        self.lock = threading.RLock()

    def _read(self):
        if not self.index_path.exists():
            return []
        rows = json.loads(self.index_path.read_text(encoding="utf-8"))
        if not isinstance(rows, list) or any(row.get("state") not in ("local", "queued", "uploaded") for row in rows):
            raise DatasetError("INDEX_INVALID", "数据包总账损坏，请检查本机数据", 500)
        return rows

    def _write(self, rows):
        temporary = self.root / (".index-" + secrets.token_hex(8) + ".tmp")
        try:
            with temporary.open("wb") as handle:
                handle.write(json_bytes(rows))
                handle.flush()
                os.fsync(handle.fileno())
            temporary.replace(self.index_path)
        finally:
            temporary.unlink(missing_ok=True)

    @staticmethod
    def _find(rows, run_id):
        valid_run_id(run_id)
        row = next((row for row in rows if row["run_id"] == run_id), None)
        if row is None:
            raise DatasetError("PACKAGE_NOT_FOUND", "数据包不存在", 404)
        return row

    def create(self, report, sources, *, image_exporter=export_image):
        """Publish one frozen report. sources contains only same-run observations."""
        with self.lock:
            rows = self._read()
            created = now_iso()
            run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + f"-{len(rows)+1:06d}"
            valid_run_id(run_id)
            folder = self.runs / (".building-" + run_id)
            folder.mkdir()
            try:
                (folder / "images").mkdir()
                (folder / "focus").mkdir()
                frozen = copy.deepcopy(report)
                frozen["run_id"] = run_id
                archived_report = copy.deepcopy(frozen)
                for target in archived_report["targets"]:
                    for i, frame in enumerate(target.get("focus_frames") or []):
                        frame["image"] = f"focus/{target['id']}_{i:04d}.png"
                (folder / "report.json").write_bytes(json_bytes(archived_report))
                slots = {"images/panorama_before.png": sources.get("panorama_before"),
                    "images/panorama_after.png": sources.get("panorama_after")}
                targets, focuses = [], []
                for target in frozen["targets"]:
                    target_id = valid_run_id(target["id"])
                    for phase in ("before", "after"):
                        slots[f"images/{target_id}_{phase}.png"] = sources.get(f"{target_id}_{phase}")
                    # Script areas have no physical scale; never relabel them mm2.
                    geometric = bool(target.get("shape"))
                    rounds = []
                    for record in frozen["rounds"]:
                        item = next((item for item in record["per_target"] if item["id"] == target_id), None)
                        if item is None:
                            continue
                        settings = item.get("settings", {})
                        rounds.append(dict(round=record["round"], voltage_v=settings.get("voltage_v"),
                            duration_s=settings.get("duration_s"), shots=settings.get("shots"),
                            offset_mm=copy.deepcopy(settings.get("offset_mm", dict(x=None, y=None))),
                            area_after_mm2=item["area_after"] if geometric else None, removal_rate=item["rate"]))
                    targets.append(dict(target_id=target_id, area_before_mm2=target["area_before"] if geometric else None,
                        z_focus_mm=target.get("z_focus_mm"), clarity_score=target.get("clarity_score"),
                        rounds=rounds, final_removal_rate=target["latest"]["rate"]))
                    frames = target.get("focus_frames")
                    if frames:
                        entries = []
                        for i, frame in enumerate(frames):
                            name = f"focus/{target_id}_{i:04d}.png"
                            if not image_exporter(frame.get("image"), folder / name):
                                raise DatasetError("FOCUS_IMAGE_MISSING", "焦点串记录缺少当帧图像", 500)
                            entries.append(dict(file=name, z_mm=frame.get("z_mm"), clarity=frame.get("clarity")))
                        focuses.append(dict(target_id=target_id, mode="stack", frames=entries))
                    else:
                        focuses.append(dict(target_id=target_id, mode="single", z_focus_mm=target.get("z_focus_mm"), clarity_score=target.get("clarity_score")))
                missing = []
                for name, source in slots.items():
                    if not image_exporter(source, folder / name):
                        missing.append(dict(path=name, sha256=None, bytes=None))
                if len(missing) == len(slots):
                    raise DatasetError("NO_RUN_IMAGES", "本轮没有任何可落盘图像，停止生成数据包", 500)
                (folder / "focus/focus_index.json").write_bytes(json_bytes(focuses))
                files = [dict(path=p.relative_to(folder).as_posix(), sha256=sha256(p.read_bytes()), bytes=p.stat().st_size)
                    for p in sorted(folder.rglob("*")) if p.is_file()]
                mode = frozen["mode"]
                if mode not in ("mock", "real"):
                    raise DatasetError("INVALID_DATA_KIND", "桥模式必须为 mock 或 real", 500)
                manifest = dict(schema_version=1, run_id=run_id, created_at=created, data_kind=mode,
                    sample_id=frozen.get("sample_id"), resin_batch=frozen.get("resin_batch"),
                    totals=dict(rounds=len(frozen["rounds"]), overall_rate=frozen["rounds"][-1]["mean_rate"] if frozen["rounds"] else None),
                    targets=targets, files=sorted(files + missing, key=lambda item:item["path"]))
                (folder / "manifest.json").write_bytes(json_bytes(manifest))
                data = canonical_zip(folder)
                folder.rename(self.runs / run_id)
                row = dict(run_id=run_id, state="local", created_at=created, queued_at=None,
                    uploaded_at=None, remote_path=None, zip_sha256=sha256(data))
                self._write(rows + [row])
                return copy.deepcopy(row)
            finally:
                if folder.exists():
                    # Only this invocation's newly created staging directory.
                    shutil.rmtree(folder)

    def status(self, run_id):
        with self.lock:
            return copy.deepcopy(self._find(self._read(), run_id))

    def _zip(self, row):
        data = canonical_zip(self.runs / row["run_id"])
        if sha256(data) != row["zip_sha256"]:
            raise DatasetError("PACKAGE_CHANGED", "已固化的数据包内容发生变化", 409)
        return data

    def request_upload(self, run_id):
        with self.lock:
            rows = self._read()
            row = self._find(rows, run_id)
            if row["state"] == "local":
                self._zip(row)
                row.update(state="queued", queued_at=now_iso())
                self._write(rows)
            return copy.deepcopy(row)

    def packages(self):
        with self.lock:
            return [dict(run_id=row["run_id"], zip_bytes=len(data), zip_sha256=row["zip_sha256"])
                for row in self._read() if row["state"] == "queued" for data in [self._zip(row)]]

    def download(self, run_id):
        with self.lock:
            row = self._find(self._read(), run_id)
            if row["state"] != "queued":
                raise DatasetError("PACKAGE_NOT_QUEUED", "仅允许下载等待上传的数据包", 409)
            return self._zip(row)

    def ack(self, run_id, zip_sha256, remote_path):
        with self.lock:
            rows = self._read()
            row = self._find(rows, run_id)
            if row["state"] not in ("queued", "uploaded") or zip_sha256 != row["zip_sha256"]:
                raise DatasetError("ACK_MISMATCH", "数据包状态或 ZIP 哈希不匹配", 409)
            if not isinstance(remote_path, str) or not remote_path.strip() or len(remote_path) > 4096:
                raise DatasetError("INVALID_REMOTE_PATH", "确认须提供落盘路径", 400)
            if row["state"] == "queued":
                self._zip(row)
                row.update(state="uploaded", uploaded_at=now_iso(), remote_path=remote_path)
                self._write(rows)
            return copy.deepcopy(row)
