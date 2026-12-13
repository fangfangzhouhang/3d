"""Write immutable workflow reports and reconcile their configured archive."""

from contextlib import contextmanager, suppress
from copy import deepcopy
from datetime import datetime, timezone
import errno
from hashlib import sha256
from html import escape
import json
import logging
from pathlib import Path
import re
import shutil
import stat
from tempfile import mkdtemp
import threading

from demo.capture_store import _sha256, _write_json


_LOG = logging.getLogger(__name__)
_RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}")
_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"{prefix}{number}" for prefix in ("COM", "LPT") for number in range(1, 10)}
_TILE_FILE = re.compile(r"tiles/tile-[0-9]{3}\.gray")
_DIGEST = re.compile(r"[0-9a-f]{64}")
_INVENTORY = "sha256.json"
_REPORT_FILES = {"report.html", "report.json"}
_SCAN_FILES = {"panorama.png", "panorama_preview.png", "scan_manifest.json"}
_UNREACHABLE = {errno.ENOENT, errno.ENETDOWN, errno.ENETUNREACH, errno.EHOSTUNREACH,
                errno.ENOTCONN, errno.ETIMEDOUT, errno.ECONNRESET, errno.ECONNREFUSED}
_WINDOWS_UNREACHABLE = {2, 3, 21, 53, 54, 55, 59, 64, 67, 121, 1222, 1231, 1232}


def _valid_id(run_id):
    return isinstance(run_id, str) and _RUN_ID.fullmatch(run_id) is not None and run_id.upper() not in _RESERVED


def _json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _linked(path):
    junction = getattr(path, "is_junction", None)
    return path.is_symlink() or (junction is not None and junction())


def _scan_members(scan_dir):
    if scan_dir is None:
        return {}
    root = Path(scan_dir).resolve(strict=True)
    manifest = root / "scan_manifest.json"
    if _linked(manifest):
        raise ValueError("扫描清单必须是原目录内的普通文件")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("panorama_file") != "panorama.png":
        raise ValueError("扫描清单中的全图路径无效")
    names = {"scan_manifest.json", "panorama.png"}
    preview = data.get("preview")
    if preview is not None:
        if not isinstance(preview, dict) or preview.get("file") != "panorama_preview.png":
            raise ValueError("扫描清单中的预览路径无效")
        names.add("panorama_preview.png")
    tiles = data.get("tiles")
    if not isinstance(tiles, list):
        raise ValueError("扫描清单缺少扫描格记录")
    for tile in tiles:
        if not isinstance(tile, dict):
            raise ValueError("扫描清单含无效扫描格")
        name = tile.get("gray8_file")
        if name is not None or tile.get("status") == "captured":
            if not isinstance(name, str) or _TILE_FILE.fullmatch(name) is None:
                raise ValueError("扫描清单中的取样文件路径无效")
            names.add(name)
    members = {}
    for name in sorted(names):
        path = root / name
        if _linked(path) or _linked(path.parent) or not path.resolve(strict=True).is_relative_to(root):
            raise ValueError(f"扫描文件超出扫描目录：{name}")
        if not path.is_file():
            raise FileNotFoundError(f"扫描文件缺失：{name}")
        members[name] = path
    return members


def scan_inventory(scan_dir):
    """Hash ordinary members at acquisition; the scan output is never modified."""
    return {name: _sha256(path).hex() for name, path in _scan_members(scan_dir).items()}


def _html_report(report, scan_files):
    def value_text(value):
        return "缺失" if value is None else str(value)

    def text(value):
        return escape(value_text(value))

    def time_text(value):
        if type(value) in (int, float):
            with suppress(OverflowError, OSError, ValueError):
                return text(datetime.fromtimestamp(value, timezone.utc).isoformat(timespec="seconds"))
        return text(value)

    def details(value):
        if value is None:
            return "<p>缺失</p>"
        return ('<details><summary>查看明细</summary><pre>'
                + escape(_json_bytes(value).decode('utf-8')) + '</pre></details>')

    def cell(value):
        return f"<td>{text(value)}</td>"

    rows = []
    for target in report.get("targets", []):
        included = target.get("included")
        rows.append("<tr>" + "".join((
            cell(target.get("id")), cell(target.get("shape")),
            cell(f"X {value_text(target.get('gx'))} / Y {value_text(target.get('gy'))}"),
            cell(target.get("area_before")), cell("已纳入" if included else "已排除" if included is False else None),
            cell(target.get("Z_focus")),
            f"<td>{details(target.get('focus'))}</td>",
            f"<td>{details(target.get('manual_adjustments'))}</td>",
        )) + "</tr>")
    target_table = (
        '<table><thead><tr><th>编号</th><th>形状</th><th>坐标 mm</th><th>原始面积</th><th>审核</th>'
        '<th>Z_focus µm</th><th>对焦记录</th><th>微调记录</th></tr></thead><tbody>'
        + "".join(rows) + "</tbody></table>"
        if rows else "<p>暂无目标记录</p>"
    )
    scan = (
        '<p><a href="panorama.png" download>原尺寸全图 PNG</a> · <a href="scan_manifest.json" download>扫描清单 JSON</a></p>'
        if scan_files else "<p>扫描文件缺失</p>"
    )
    activity = report.get("recheck") or {}
    choices = {"respray": "登记补喷建议", "force": "强制继续", "skip": "跳过"}
    reasons = {
        "missing_gold": "无金标准", "unconfirmed_comparability": "图像可比性待确认",
        "empty_baseline": "前图无暗残余", "empty_post": "后图无暗残余",
        "clipped_cluster": "目标触边", "uncertain_clearance": "局部亮度变化",
        "background_changed": "背景变化", "gold_structure_mismatch": "保护结构异常",
        "invalid_gold": "金标准不可用", "baseline_structure_mismatch": "前图结构不匹配",
        "residual_displaced": "区域偏移", "interrupted": "上次中断",
        "capture_failed": "采像或入账失败", "motion_interrupted": "走位中断",
        "ledger_unavailable": "账本无法复算",
    }
    rows = []
    for visit in activity.get("visits", []):
        result = visit["result"]
        rate = result.get("removal_rate")
        outcome = {"pass": "达标", "review": "需复核", "respray_then_recheck": "建议补喷"}
        gold = {None: "未核验", True: "通过", False: "不通过"}[result.get("gold_passed")]
        historical = visit["visit_id"] not in activity.get("current_visit_ids", [visit["visit_id"]])
        values = (visit["id"] + ("（历史）" if historical else ""), visit.get("round", "—"),
                  "回执到位" if visit["arrived"] else "未完成",
                  "未知" if rate is None else f"{rate:.2%}", gold, outcome[result["decision"]],
                  visit.get("error") or "、".join(reasons.get(key, key) for key in result["reasons"]))
        rows.append("<tr>" + "".join(cell(v) for v in values) + "</tr>")
    origin = report.get("scan_focus")
    prefocus = ""
    if origin:
        label = "人工跳过，未测得焦点" if origin.get("status") == "skipped" else "已对焦"
        prefocus = ("<h2>扫描起点对焦</h2><p>" + label + " · 扫描固定 Z "
                    + text(origin.get("z_steps")) + " 步</p>" + details(origin))
    inspection = ""
    if "visits" in activity:
        inspection = ("<h2>复检记录</h2><p>未接泵 · 模拟喷射。位置来自脉冲账本，未验证材料去除。</p>"
                      '<div class="table"><table class="inspection"><tr><th>团</th><th>轮</th><th>走位</th><th>去除率</th><th>金标准</th>'
                      "<th>建议</th><th>原因</th></tr>" + "".join(rows) + "</table></div>"
                      + ("" if rows else "<p>未执行回位复检，去除率未知。</p>")
                      + "".join("<p>" + text(d["id"]) + " · "
                                + ("结束时自动跳过" if d.get("early_finish") else "人工决定 · " + choices[d["choice"]]) + " · "
                                + text(d["at"]) + "</p>" for d in activity["decisions"]))
    if "panorama_preview.png" in scan_files:
        scan += '<img src="panorama_preview.png" alt="全图预览">'
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>运行报告 ' + text(report["run_id"]) + '</title>'
        '<style>body{margin:0 auto;padding:5.5rem 1.25rem 1.5rem;max-width:65rem;overflow-wrap:anywhere;'
        'color:#15222e;background:#f7f9fb;font:16px/1.55 "Microsoft YaHei UI",system-ui,sans-serif}'
        'h1{margin:0;font-size:26px}h2{margin:1rem 0 .25rem;font-size:20px}p{margin:.4rem 0}'
        'img{display:block;max-width:100%;max-height:60vh;margin:auto;object-fit:contain}'
        'details{background:white;padding:0 .6rem;margin:.4rem 0;border-radius:8px}'
        'summary{cursor:pointer;min-height:44px;line-height:44px;color:#005da3;font-weight:600}'
        'dl{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:.4rem 1rem}'
        'dd{margin:0}table{border-collapse:collapse;width:100%}th,td{border:1px solid #bbb;padding:.5rem;vertical-align:top}'
        'pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f3f5f6;padding:.5rem;margin:.2rem 0}'
        '.table{overflow:auto;background:#fff;margin:.75rem 0}a{color:#005da3}'
        'th{background:#edf3f8;text-align:left}th,td{border-color:#d6dfe8;overflow-wrap:anywhere}'
        'td details{margin:0;padding:0}pre{max-height:45vh;overflow:auto;font-size:14px}'
        '.inspection td:nth-child(6){font-weight:700;color:#734100}'
        '.inspection :is(th,td):not(:last-child){white-space:nowrap}'
        '.workbench-bar{position:fixed;top:0;left:0;right:0;min-height:4rem;box-sizing:border-box;'
        'display:flex;align-items:center;justify-content:space-between;gap:1rem;padding:.5rem 1.25rem;'
        'background:#fff;border-bottom:1px solid #d0d7de;box-shadow:0 2px 8px rgba(0,0,0,.06);z-index:100}'
        '.workbench-back{display:inline-flex;align-items:center;justify-content:center;min-width:11rem;min-height:48px;'
        'padding:.6rem 1.25rem;background:#005da3;color:#fff;font:600 16px/1.2 system-ui,sans-serif;'
        'border-radius:8px;text-decoration:none;touch-action:pan-y}'
        '.workbench-back:hover{background:#004a82}'
        '.workbench-offline{color:#57606a;font-size:14px}'
        '.workbench-bar [hidden]{display:none!important}'
        '@media print{.workbench-bar{display:none}body{padding-top:0}}</style></head><body>'
        '<nav class="workbench-bar" id="workbench-nav" aria-label="工作台导航">'
        '<a class="workbench-back" id="workbench-back-link" href="/" hidden>← 返回工作台</a>'
        '<span class="workbench-offline" id="workbench-offline-note">独立归档报告 · 仅在工作台服务内可返回工作台</span>'
        '</nav>'
        '<h1>运行报告</h1>'
        + "".join("<p>证据不完整 · " + text(warning) + "</p>" for warning in report.get("warnings", []))
        + prefocus + inspection
        + '<details><summary>运行信息与原始文件</summary><dl>'
        + "".join(f"<dt>{label}</dt><dd>{(time_text if key.endswith('_at') else text)(report.get(key))}</dd>" for label, key in (
            ("运行编号", "run_id"), ("开始时间", "started_at"), ("结束时间", "ended_at"),
            ("模式", "mode"), ("运行状态", "status"),
        ))
        + '</dl><p><a href="report.json" download>机读报告 JSON</a> · <a href="sha256.json" download>文件 SHA-256 清单</a></p></details>'
        + '<details><summary>目标与执行记录</summary><div class="table">' + target_table + '</div></details>'
        + '<details><summary>扫描与全图预览</summary>' + scan + details(report.get("scan")) + '</details>'
        + '<details><summary>模拟喷洗与模拟复检原始数据</summary><h2>模拟喷洗</h2>' + details(report.get("spray"))
        + '<h2>模拟复检</h2>' + details(report.get("recheck")) + '</details>'
        + '<script src="/report-nav.js" defer></script></body></html>\n'
    )


@contextmanager
def _staging(parent):
    resolved = parent.resolve(strict=True)
    directory = Path(mkdtemp(prefix=".workflow-copy-", dir=resolved))
    try:
        yield directory
    finally:
        # The staging directory was created inside this specific archive root.
        # A completed atomic move leaves this path absent.
        with suppress(OSError):
            if directory.is_dir() and not _linked(directory) and directory.resolve(strict=True).parent == resolved:
                shutil.rmtree(directory)


def _entries(folder):
    if not folder.is_dir() or _linked(folder):
        raise FileExistsError(f"运行目录不是普通目录：{folder}")
    files, directories = {}, set()
    for path in folder.rglob("*"):
        name = path.relative_to(folder).as_posix()
        if _linked(path):
            raise FileExistsError(f"运行文件包含链接：{name}")
        if path.is_dir():
            directories.add(name)
        elif path.is_file():
            files[name] = path
        else:
            raise FileExistsError(f"运行文件不是普通文件：{name}")
    return files, directories


def _publish_folder(stage, target):
    parent = stage.parent.resolve(strict=True)
    if not _valid_id(target.name) or target.resolve().parent != parent:
        raise ValueError("运行文件夹目标不在指定归档目录")
    if target.exists() or _linked(target):
        raise FileExistsError(f"运行归档已发布：{target}")
    stage.rename(target)


def _read_inventory(folder):
    manifest = folder / _INVENTORY
    if _linked(manifest):
        raise ValueError("运行文件清单不能是链接")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or not _REPORT_FILES.issubset(data)
            or any((name not in _REPORT_FILES | _SCAN_FILES and _TILE_FILE.fullmatch(name) is None)
                   or not isinstance(digest, str) or _DIGEST.fullmatch(digest) is None
                   for name, digest in data.items())):
        raise ValueError("运行文件 SHA-256 清单无效")
    return data


def _verify(folder, inventory):
    files, directories = _entries(folder)
    expected_dirs = {"tiles"} if any(name.startswith("tiles/") for name in inventory) else set()
    if files.keys() != inventory.keys() | {_INVENTORY} or directories != expected_dirs:
        raise FileExistsError(f"运行目录文件清单不一致：{folder}")
    if files[_INVENTORY].read_bytes() != _json_bytes(inventory):
        raise FileExistsError(f"运行目录 SHA-256 清单不一致：{folder}")
    for name, digest in inventory.items():
        if _sha256(files[name]).hex() != digest:
            raise FileExistsError(f"运行文件 SHA-256 不一致：{folder / name}")


def _unreachable(error):
    return error.errno in _UNREACHABLE or getattr(error, "winerror", None) in _WINDOWS_UNREACHABLE


class WorkflowArchive:
    """Publish a local report bundle and retry the configured share in the background."""

    def __init__(self, root, destination, *, on_change=None, retry_seconds=5):
        self.root = Path(root).absolute()
        self.destination = None if destination is None else Path(destination).absolute()
        self._on_change = on_change
        self._retry_seconds = retry_seconds
        self._states = {}
        self._lock = threading.Lock()
        self._create_lock = threading.Lock()
        self._wake = threading.Event()
        self._closed = threading.Event()
        self._worker = None
        self._restore()
        if self.destination is not None:
            self._worker = threading.Thread(target=self._run, name="workflow-archive", daemon=True)
            self._worker.start()

    def _local_state(self, run_id, files, *, status="pending", error=None):
        route = f"/workflow-runs/{run_id}/"
        links = {"html": route + "report.html", "json": route + "report.json"}
        links.update({key: route + name for key, name in (
            ("panorama", "panorama.png"), ("scan_manifest", "scan_manifest.json"),
            ("preview", "panorama_preview.png"),
        ) if name in files})
        return dict(run_id=run_id, status=status, error=error, last_error=None, files=files, links=links,
                    local_path=str(self.root / run_id), archive_path=None)

    def _restore(self):
        if not self.root.is_dir():
            return
        for folder in self.root.iterdir():
            if not _valid_id(folder.name) or not folder.is_dir() or _linked(folder):
                continue
            try:
                files = _read_inventory(folder)
            except (OSError, ValueError) as error:
                self._states[folder.name] = self._local_state(
                    folder.name, {}, status="failed", error=str(error),
                )
            else:
                state = self._local_state(
                    folder.name, files, error="运行归档目录未配置" if self.destination is None else None,
                )
                with suppress(OSError, AttributeError, ValueError):
                    journal = json.loads((self.root / ".sync" / f"{folder.name}.json").read_text(encoding="utf-8"))
                    state["last_error"] = journal.get("last_error")
                self._states[folder.name] = state

    def status(self, run_id):
        if not _valid_id(run_id):
            return None
        with self._lock:
            state = self._states.get(run_id)
            return deepcopy(state) if state is not None else None

    def verified_report(self, run_id):
        """Verify the requested local copy independently of share connectivity."""
        state = self.status(run_id)
        if not state:
            return None, None
        try:
            if not state["files"]:
                raise ValueError("本机报告缺少有效清单")
            directory = self.root / run_id
            _verify(directory, state["files"])
            report = json.loads((directory / "report.json").read_bytes())
            if not isinstance(report, dict) or report.get("run_id") != run_id:
                raise ValueError("本机报告编号与运行目录不一致")
        except (OSError, ValueError):
            return None, None
        return state, report

    def create(self, report, scan_dir=None):
        """Save a report atomically before returning its local URLs."""
        if not isinstance(report, dict) or not _valid_id(report.get("run_id")):
            raise ValueError("运行编号无效")
        if self._closed.is_set():
            raise RuntimeError("运行归档已关闭")
        doc = deepcopy(report)
        run_id = doc["run_id"]
        members = _scan_members(scan_dir)
        doc["artifacts"] = {
            "panorama": "panorama.png" if members else None,
            "scan_manifest": "scan_manifest.json" if members else None,
            "preview": "panorama_preview.png" if "panorama_preview.png" in members else None,
        }
        report_json = _json_bytes(doc)
        report_html = _html_report(doc, members).encode("utf-8")
        local = self.root / run_id
        with self._create_lock:
            self.root.mkdir(parents=True, exist_ok=True)
            if local.exists() or _linked(local):
                inventory = {
                    **{name: _sha256(path).hex() for name, path in members.items()},
                    "report.json": sha256(report_json).hexdigest(), "report.html": sha256(report_html).hexdigest(),
                }
                _verify(local, inventory)
            else:
                with _staging(self.root) as stage:
                    (stage / "report.json").write_bytes(report_json)
                    (stage / "report.html").write_bytes(report_html)
                    for name, source in members.items():
                        path = stage / name
                        path.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(source, path)
                    files, _ = _entries(stage)
                    inventory = {name: _sha256(path).hex() for name, path in files.items()}
                    if members and (frozen := doc.get("scan", {}).get("source_sha256")):
                        if {k: inventory[k] for k in members} != frozen:
                            raise ValueError("复制期间扫描文件发生变化，请重试")
                    (stage / _INVENTORY).write_bytes(_json_bytes(inventory))
                    try:
                        _publish_folder(stage, local)
                    except OSError:
                        if not local.exists():
                            raise
                        _verify(local, inventory)
            with self._lock:
                state = self._states.get(run_id)
                if state is None or state["files"] != inventory:
                    state = self._local_state(
                        run_id, inventory, error="运行归档目录未配置" if self.destination is None else None,
                    )
                    self._states[run_id] = state
                result = deepcopy(state)
        self._wake.set()
        return result

    def _publish(self, run_id, inventory):
        destination = self.destination
        if not stat.S_ISDIR(destination.stat().st_mode):
            raise NotADirectoryError(f"运行归档目标不是目录：{destination}")
        if self.root.samefile(destination):
            raise ValueError("本机运行目录与同步目录须分开")
        source = self.root / run_id
        target = destination / run_id
        try:
            _verify(source, inventory)
        except OSError as error:
            raise ValueError(f"本机运行文件不可用：{error}") from error
        if target.exists() or _linked(target):
            _verify(target, inventory)
            return target
        with _staging(destination) as stage:
            for name in sorted(inventory.keys() | {_INVENTORY}):
                path = stage / name
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source / name, path)
            _verify(stage, inventory)
            try:
                _publish_folder(stage, target)
            except OSError:
                if not target.exists():
                    raise
                _verify(target, inventory)
        return target

    def _record(self, run_id, status, error=None, archive_path=None):
        with self._lock:
            state = self._states[run_id]
            if (state["status"], state["error"], state["archive_path"]) == (status, error, archive_path):
                return
            state.update(status=status, error=error, archive_path=archive_path)
            if status == "failed":
                state["last_error"] = error
            last_error = state["last_error"]
        if status == "failed":
            _LOG.warning("Run %s archive failed: %s", run_id, error)
        try:
            log_dir = self.root / ".sync"
            log_dir.mkdir(exist_ok=True)
            _write_json(log_dir / f"{run_id}.json", {
                "run_id": run_id, "status": status, "error": error, "last_error": last_error,
                "archive_path": archive_path,
            })
        except OSError as exc:
            _LOG.warning("Run %s archive status could not be saved: %s", run_id, exc)
        if self._on_change is not None and not self._closed.is_set():
            try:
                self._on_change(self.status(run_id))
            except Exception:
                _LOG.exception("Run %s archive notification failed", run_id)

    def _run(self):
        while not self._closed.is_set():
            self._wake.clear()
            with self._lock:
                pending = [(run_id, state["files"]) for run_id, state in self._states.items()
                           if state["status"] != "synced" and state["files"]]
            for run_id, inventory in pending:
                if self._closed.is_set():
                    break
                try:
                    synced = self._publish(run_id, inventory)
                except OSError as error:
                    self._record(run_id, "pending" if _unreachable(error) else "failed", error=str(error))
                except ValueError as error:
                    self._record(run_id, "failed", error=str(error))
                else:
                    self._record(run_id, "synced", archive_path=str(synced))
            self._wake.wait(self._retry_seconds if pending else None)

    def close(self):
        self._closed.set()
        self._wake.set()
        if self._worker is not None:
            # Do not wait for an OS call against a disconnected network share.
            self._worker.join(timeout=0.1)
