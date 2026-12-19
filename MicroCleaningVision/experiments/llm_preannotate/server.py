"""Single writer for the MicroCleaningVision review studio. No device control."""
from __future__ import annotations

import argparse
import hashlib
import hmac
import io
import ipaddress
import json
import os
import re
import secrets
import subprocess
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import lru_cache
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image

from store import Conflict, Store
from mask_edit import apply_strokes, candidate_from_report, candidate_ids, tidy_mask, review_predictions
from yolo_export import contour_issues, export_dataset

DIR = Path(__file__).resolve().parent
ARCHIVE = Path(r"D:\Google drive\大创数据库")
STATIC = {"/": "index.html", "/index.html": "index.html",
          "/studio.css": "studio.css", "/studio.js": "studio.js"}
MIMES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
         ".png": "image/png"}
MAX_BODY = 24 * 1024 * 1024


class Access:
    """Pair from loopback. A code expires, is consumed once, and never enters a URL."""

    def __init__(self):
        self.lock = threading.Lock()
        self.remote_url = ""
        self.csrf = secrets.token_urlsafe(32)
        self.sessions = {}
        self.code = None
        self.attempts = deque()

    def pair(self):
        with self.lock:
            if not self.remote_url:
                raise ValueError("专网未启用，请在游戏本启用专网模式")
            code = f"{secrets.randbelow(100000000):08d}"
            self.code = code, time.monotonic() + 300
            self.attempts.clear()
            return dict(url=self.remote_url, token=code, expires_in=300)

    def login(self, code):
        with self.lock:
            now = time.monotonic()
            while self.attempts and self.attempts[0] < now - 60:
                self.attempts.popleft()
            if len(self.attempts) >= 6:
                raise PermissionError("尝试次数过多，请稍后重试")
            self.attempts.append(now)
            if not self.code or self.code[1] <= now or not isinstance(code, str) or not (
                re.fullmatch("[0-9]{8}", code) and hmac.compare_digest(code, self.code[0])
            ):
                raise PermissionError("配对码无效、已使用或过期")
            self.code = None
            key = secrets.token_urlsafe(32)
            self.sessions = {k:v for k,v in self.sessions.items() if v[0] > now}
            self.sessions[key] = now + 8 * 3600, secrets.token_urlsafe(32)
            return key

    def check(self, key):
        with self.lock:
            expire, csrf = self.sessions.get(key, (0, ""))
            return csrf if expire > time.monotonic() else ""

    def logout(self, key):
        with self.lock:
            self.sessions.pop(key, None)


def message(exc):
    if isinstance(exc, ValueError) and len(str(exc)) <= 180 and not re.search(
            r"(?:[a-zA-Z]:[\\/]|https?://|Bearer |sk-|Traceback)", str(exc)):
        return str(exc)
    return f"处理未完成（{type(exc).__name__}），请检查模型环境、原图和存储空间"


def invalid_constant(_):
    raise ValueError("数值异常")


@lru_cache(maxsize=200)
def thumbnail(path, stamp):
    with Image.open(path) as image:
        image.thumbnail((160, 120))
        out = io.BytesIO()
        image.convert("RGB").save(out, format="JPEG", quality=85)
        return out.getvalue()


class Studio:
    def __init__(self, store, archive, pipeline, allow_llm=False):
        self.store = store
        self.archive = archive
        self.pipeline = pipeline
        self.allow_llm = allow_llm
        self.access = Access()
        self.jobs = {}
        self.lock = threading.RLock()
        self.inference = threading.Lock()
        self.exporting = threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="review")
        self.report = {}
        self.stopping = threading.Event()
        self.inbox_stamp = None
        self.scanning = threading.Lock()
        self.watch_seconds = 0
        self.last_scan = None
        self.last_tick = None

    def _inbox_stamp(self):
        # Rename on publish and deletion of a receipt both change a parent mtime.
        # Keep the pre-scan inbox stamp so a concurrent send cannot get lost.
        def mark(path):
            try:
                return path.stat(follow_symlinks=False).st_mtime_ns
            except OSError:
                return None
        return (mark(self.archive), mark(self.archive / "dataset_inbox"),
                mark(self.archive / "dataset_receipts"))

    def receiver(self):
        with self.lock:
            errors = self.report.get("errors", [])
            watching = bool(self.watch_seconds)
            ticking = watching and self.last_tick is not None and time.monotonic() - self.last_tick < 15
            return dict(protocol="mcv-workbench-receipt-v1", selection_only=True,
                        watch_active=watching, sweep_seconds=self.watch_seconds,
                        production=self.archive == ARCHIVE and self.store.root == ARCHIVE / "cured_uncured_v1"
                        and not self.store._allow_simulated,
                        last_scan=self.last_scan, issues=len(errors),
                        retrying=sum(bool(e.get("retry")) for e in errors),
                        ready=bool(ticking and self.last_scan and "total" in self.report
                                   and not self.report.get("unavailable")))

    def ingest(self, legacy=None):
        # Store has its own write guard. Leave state and the reader UI responsive
        # during a slow scan. Only explicit offline migration can admit old photos.
        with self.scanning:
            start = time.monotonic()
            observed = self._inbox_stamp()
            if observed[0] is None:
                raise OSError("采集目录未就绪")
            report = self.store.ingest(self.archive, legacy, include_unselected=False)
            finished = self._inbox_stamp()
            report["seconds"] = round(time.monotonic() - start, 3)
            with self.lock:
                self.inbox_stamp = (finished[0], observed[1], finished[2])
                if finished[0] is None:
                    report["unavailable"] = True
                else:
                    self.last_scan = datetime.now(timezone.utc).isoformat(timespec="seconds")
                self.report = report
            return report

    def auto_scan(self):
        try:
            return self.ingest()
        except Exception as exc:
            reason = "采集目录或审核库暂时不可用，等待自动重试" if isinstance(exc, OSError) else message(exc)
            with self.lock:
                self.report = dict(unavailable=True, errors=[dict(name="自动收件", reason=reason, retry=True)])
                return self.report

    def watch(self, interval):
        with self.lock:
            self.watch_seconds = interval
            self.last_tick = time.monotonic()
        deadline = time.monotonic() + (min(6, interval) if self.receiver()["retrying"] else interval)
        try:
            while not self.stopping.wait(min(3, interval)):
                with self.lock:
                    self.last_tick = time.monotonic()
                if time.monotonic() < deadline and self._inbox_stamp() == self.inbox_stamp:
                    continue
                report = self.auto_scan()
                retry = any(e.get("retry") for e in report["errors"])
                deadline = time.monotonic() + (min(6, interval) if retry else interval)
                with self.lock:
                    self.last_tick = time.monotonic()
        finally:
            with self.lock:
                self.watch_seconds = 0

    def state(self, local, csrf):
        with self.lock:
            caps = dict(self.pipeline.capabilities())
            caps.update(local_regions=True, workflow=2, export_yolo=local, capture_receipts=1)
            reports = candidate_ids(self.store)
            caps["llm"] = bool(local and self.allow_llm and caps.get("llm"))
            rows = self.store.items()
            for row in rows:
                row["has_report"] = row["id"] in reports
            rows.sort(key=lambda row: (row["material"] == "plastic", row["source"] != "legacy",
                                       row["name"]))
            return dict(items=rows, jobs=[dict(j) for j in self.jobs.values()],
                        capabilities=caps, storage="Google Drive · 大创数据库", ingest=self.report,
                        receiver=self.receiver(),
                        remote_url=self.access.remote_url if local else "", local=local, csrf=csrf)

    def queue(self, ids, mode, local):
        if mode not in ("local", "v2", "v2.1", "llm"):
            raise ValueError("处理模式无效")
        if mode == "llm" and not (local and self.allow_llm and self.pipeline.capabilities().get("llm")):
            raise PermissionError("未在游戏本授权大模型服务")
        if not isinstance(ids, list) or not 1 <= len(ids) <= 128 or not all(isinstance(i, str) for i in ids):
            raise ValueError("一次请选择 1 至 128 张图")
        with self.lock:
            records = {r["id"]: r for r in self.store.items()}
            todo = []
            for key in dict.fromkeys(ids):
                row = records.get(key)
                if not row:
                    raise ValueError("找不到原图")
                if row["material"] == "plastic":
                    raise ValueError("塑料样本仅供查阅")
                if mode in ("v2", "v2.1") and (row["material"] != "resin" or row["status"] != "pending" or row["revision"]):
                    raise Conflict("多尺度模式仅处理尚无标注的树脂图。已有版本请使用独立对比。")
                if row["status"] != "pending" and row.get("action") != "process":
                    raise Conflict("不能用自动结果覆盖人工版本")
                if self.jobs.get(key, {}).get("state") not in ("queued", "running"):
                    todo.append((key, row["revision"]))
            for key, revision in todo:
                self.jobs[key] = dict(id=key, state="queued", seconds=0, error="")
                self.pool.submit(self._run, key, revision, mode)
            return {"queued": len(todo)}

    def _run(self, key, revision, mode):
        with self.lock:
            job = self.jobs[key]
            job.update(state="running")
        start = time.monotonic()
        try:
            with self.inference:
                path = self.store.image_path(key)
                self._check_photo(path, key)
                output = review_predictions(self.pipeline.process(path, mode=mode))
            elapsed = round(time.monotonic() - start, 3)
            with self.lock:
                self.store.save(key, revision, "process", output["instances"],
                                seconds=elapsed, provenance=output["provenance"])
                job.update(state="done", seconds=round(time.monotonic() - start, 3))
        except Exception as exc:
            with self.lock:
                job.update(state="error", seconds=round(time.monotonic() - start, 3),
                           error=message(exc))

    @staticmethod
    def _check_photo(path, key):
        with path.open("rb") as fh:
            if hashlib.file_digest(fh, "sha256").hexdigest() != key:
                raise ValueError("图片内容发生变化，请核实数据源")

    def segment(self, data):
        key = data.get("id")
        detail = self.store.detail(key)
        if detail["material"] == "plastic":
            raise ValueError("塑料样本仅供查阅")
        points = data.get("points")
        if not isinstance(points, list) or not 1 <= len(points) <= 128:
            raise ValueError("提示点数量无效")
        cls = data.get("cls")
        if type(cls) is not int or cls not in (0, 1, 2, 255):
            raise ValueError("类别无效")
        for p in points:
            if not (isinstance(p, list) and len(p) == 3 and all(type(v) is int for v in p)
                    and 0 <= p[0] < detail["width"] and 0 <= p[1] < detail["height"]
                    and p[2] in (0, 1)):
                raise ValueError("请在原图内选择有效提示点")
        if not any(p[2] for p in points):
            raise ValueError("至少选择一个正点")
        path = self.store.image_path(key)
        self._check_photo(path, key)
        with self.inference:
            return self.pipeline.segment(path, points, cls)

    def edit(self, data, operation):
        """Compute a preview only. The sole persistence action is still /api/review."""
        key = data.get("id")
        row = self.store.detail(key)
        if type(data.get("revision")) is not int or data["revision"] != row["revision"]:
            raise Conflict("其他会话已更新，请先重新载入")
        if row["material"] == "plastic":
            raise ValueError("塑料样本仅供查阅")
        size = row["width"], row["height"]
        if operation == "candidate":
            return review_predictions(candidate_from_report(self.store, key))
        if operation == "contours":
            items = data.get("instances")
            if not isinstance(items, list) or len(items) > 512:
                raise ValueError("实例数量无效")
            return {"issues": contour_issues(items, size)}
        if operation == "tidy":
            return tidy_mask(data.get("instance"), size)
        if operation == "brush":
            return {"instance": apply_strokes(data.get("instance"), size, data.get("strokes"))}
        raise ValueError("不支持此操作")

    def export(self, data):
        if set(data) - {"lighting", "rotation", "dry_run"} or type(data.get("dry_run")) is not bool:
            raise ValueError("请选择预检或导出，不能指定输出目录")
        if not self.exporting.acquire(blocking=False):
            raise Conflict("正在处理训练集，请稍后重试")
        try:
            return export_dataset(self.store, **data)
        finally:
            self.exporting.release()

    def review(self, data):
        if data.get("action") not in ("approve", "reject", "draft"):
            raise ValueError("请选择审核动作")
        if not {"id", "revision", "instances"}.issubset(data):
            raise ValueError("缺少标注或版本")
        with self.lock:
            return self.store.save(**{k: data[k] for k in (
                "id", "revision", "action", "instances", "reviewer", "note", "seconds",
                "confirmed_empty", "confirmed_material", "confirm_substrate", "use_report") if k in data})

    def close(self):
        self.stopping.set()
        self.pool.shutdown(wait=True, cancel_futures=True)


class Handler(BaseHTTPRequestHandler):
    server_version = "MCV"
    sys_version = ""

    def log_message(self, *args):
        # A request can include sensitive file identifiers. No access log.
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(45)

    def send_data(self, status, body, mime=None, cookie=None):
        if mime is None:
            body = json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
            mime = "application/json; charset=utf-8"
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; frame-ancestors 'none'; img-src 'self' data: blob:; "
                         "style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'")
        if cookie is not None:
            self.send_header("Set-Cookie", "mcv_pair=" + cookie +
                             "; HttpOnly; SameSite=Strict; Path=/; Max-Age=" + ("28800" if cookie else "0"))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.dispatch(False)

    def do_POST(self):
        self.dispatch(True)

    def dispatch(self, post):
        try:
            self.route(post)
        except PermissionError as exc:
            self.send_data(403, {"error": "权限不足，请检查配对、服务权限或授权状态" if exc.errno else str(exc)})
        except Conflict as exc:
            self.send_data(409, {"error": message(exc)})
        except (ValueError, KeyError, TypeError) as exc:
            self.send_data(400, {"error": message(exc)})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except Exception as exc:
            self.send_data(500, {"error": message(exc)})

    def route(self, post):
        studio = self.server.studio
        access = studio.access
        local = self.server.server_address[0] == "127.0.0.1"
        address, port = self.server.server_address
        hosts = {f"{address}:{port}"}
        if local:
            hosts.add(f"localhost:{port}")
        host = self.headers.get("Host", "")
        if host not in hosts or len(self.headers.get_all("Host", [])) != 1:
            raise PermissionError("主机地址无效")
        if self.headers.get("Origin", "http://" + host) != "http://" + host:
            raise PermissionError("不接受跨站请求")
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            raise PermissionError("请直接打开工作台")
        parts = urlsplit(self.path)
        path = parts.path
        if not post and path in STATIC:
            file = DIR / "web" / STATIC[path]
            return self.send_data(200, file.read_bytes(), MIMES[file.suffix])
        cookie = SimpleCookie()
        cookie.load(self.headers.get("Cookie", ""))
        key = cookie["mcv_pair"].value if "mcv_pair" in cookie else ""
        csrf = access.csrf if local else access.check(key)
        login = post and path == "/api/login"
        if not csrf and not login:
            return self.send_data(401, {"error": "请先在游戏本生成配对码"})
        if not post:
            if local and path == "/api/receiver":
                return self.send_data(200, studio.receiver())
            if path == "/api/state":
                return self.send_data(200, studio.state(local, csrf))
            match = re.fullmatch("/api/(item|image)/([0-9a-f]{64})", path)
            if match:
                kind, image_id = match.groups()
                if kind == "item":
                    return self.send_data(200, studio.store.detail(image_id))
                file = studio.store.image_path(image_id)
                if parts.query == "thumb=1":
                    return self.send_data(200, thumbnail(file, file.stat().st_mtime_ns), "image/jpeg")
                return self.send_data(200, file.read_bytes(), MIMES[file.suffix])
            return self.send_data(404, {"error": "没有此资源"})
        if not login and self.headers.get("X-CSRF", "") != csrf:
            raise PermissionError("会话变更，请刷新后重试")
        if self.headers.get_content_type() != "application/json" or "Transfer-Encoding" in self.headers:
            raise ValueError("仅支持 JSON")
        size = int(self.headers.get("Content-Length", "0"))
        if not 1 <= size <= MAX_BODY:
            return self.send_data(413, {"error": "提交内容为空或过大"})
        data = json.loads(self.rfile.read(size).decode("utf-8"), parse_constant=invalid_constant)
        if not isinstance(data, dict):
            raise ValueError("请求格式无效")
        if login:
            return self.send_data(200, {"ok": True}, cookie=access.login(data.get("token")))
        if path == "/api/pair" and local:
            result = access.pair()
        elif path == "/api/logout":
            access.logout(key)
            return self.send_data(200, {"ok": True}, cookie="")
        elif path == "/api/ingest":
            result = studio.ingest()
        elif path == "/api/process":
            result = studio.queue(data.get("ids"), data.get("mode", "local"), local)
        elif path == "/api/segment":
            result = studio.segment(data)
        elif path in ("/api/candidate", "/api/brush", "/api/tidy", "/api/contours"):
            result = studio.edit(data, path.rsplit("/", 1)[1])
        elif path == "/api/export" and local:
            result = studio.export(data)
        elif path == "/api/review":
            result = studio.review(data)
        else:
            return self.send_data(404, {"error": "没有此操作"})
        self.send_data(200, result)


class ReviewServer(ThreadingHTTPServer):
    allow_reuse_address = False
    request_queue_size = 64

    def __init__(self, studio, address, port):
        self.studio = studio
        super().__init__((address, port), Handler)


def private_address():
    binary = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tailscale/tailscale.exe"
    ip = subprocess.check_output([str(binary), "ip", "-4"], encoding="ascii", timeout=5,
                                 stderr=subprocess.DEVNULL).strip()
    if ipaddress.ip_address(ip) not in ipaddress.ip_network("100.64.0.0/10"):
        raise ValueError("未找到游戏本的专网地址")
    return ip


def open_store(archive, watch):
    # Do not create a replacement Google Drive tree at logon before sync mounts.
    # This machine already has a review catalog. Fresh disposable test roots are
    # allowed only with a separate --archive.
    root = archive / "cured_uncured_v1"
    waiting = False
    while True:
        try:
            if not archive.is_dir() or (archive == ARCHIVE and not (root / "catalog.json").is_file()):
                raise FileNotFoundError("待挂载的采集目录或已有审核库不可用")
            return Store(root, require_existing=archive == ARCHIVE)
        except OSError:
            if not watch:
                raise
            if not waiting:
                print("等待采集目录与原审核库就绪，每 5 秒重试。请核对 Drive 和已有索引。", flush=True)
                waiting = True
            time.sleep(5)


def main():
    parser = argparse.ArgumentParser(description="微觅显微审核工作台")
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--legacy", type=Path, help="one-time import only")
    parser.add_argument("--tailscale", action="store_true", help="pair only via this host's Tailscale IPv4")
    parser.add_argument("--allow-llm", action="store_true", help="enable configured cloud image upload locally")
    parser.add_argument("--port", type=int, default=8768)
    parser.add_argument("--watch", type=int, default=60)
    args = parser.parse_args()
    if args.watch < 0:
        parser.error("--watch 须为非负秒数")
    args.archive = args.archive.absolute()
    from pipeline import Pipeline
    cache = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "MicroCleaningVision/review-cache"
    store = open_store(args.archive, args.watch)
    studio = Studio(store, args.archive, Pipeline(cache), args.allow_llm)
    local = ReviewServer(studio, "127.0.0.1", args.port)
    remote = None
    if args.tailscale:
        try:
            address = private_address()
            remote = ReviewServer(studio, address, args.port)
            studio.access.remote_url = f"http://{address}:{args.port}"
        except (OSError, ValueError, subprocess.SubprocessError):
            print("专网不可用，仅开放本地审核。", flush=True)
    report = studio.ingest(args.legacy) if args.legacy or not args.watch else studio.auto_scan()
    print(f"已登记 {report.get('total', '未知')} 张，异常 {len(report['errors'])} 项", flush=True)
    if remote:
        threading.Thread(target=remote.serve_forever, daemon=True).start()
    if args.watch > 0:
        threading.Thread(target=studio.watch, args=(max(15, args.watch),), daemon=True).start()
    print(f"微觅工作台 http://127.0.0.1:{args.port}/", flush=True)
    try:
        local.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if remote:
            remote.shutdown()
            remote.server_close()
        local.server_close()
        studio.close()


if __name__ == "__main__":
    main()
