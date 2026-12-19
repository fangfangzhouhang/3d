"""Local selection metadata and the explicit, receipt-backed workbench outbox.

No scan of old photos implies consent. An immutable manifest is committed locally
on Send. Only the daemon sees archive paths; it never takes a local lock across
a shared filesystem operation.
"""
from datetime import datetime
from hashlib import file_digest, sha256
import json
import logging
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
import threading
import time
from uuid import uuid4

from demo.dataset_capture import CATEGORY_DIRS, DATASET_INBOX, GROUP_ID, ROLES, dataset_filename


_LOG = logging.getLogger(__name__)
_LOCAL = "mcv-local-selection-v1"
_RECEIPT = "mcv-workbench-receipt-v1"
_TOKEN = re.compile("[a-f0-9]{32}")
_UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?(?:Z|\+00:00)")
_CAMERA = re.compile(r"camera-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{10}\.png")
_PENDING = {"queued", "published", "issue", "rejected"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def safe(path):
    require(not path.is_symlink() and not getattr(path, "is_junction", lambda: False)(),
            "照片或目录为链接，请核对存储路径")
    return path


def _unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "记录包含重复字段")
    return result


def _invalid(value):
    raise ValueError("记录包含非标准数字")


def _encode(row):
    return (json.dumps(row, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def read_json(path):
    # Bound memory even if a remote writer mistakenly drops image data here.
    with safe(path).open("rb") as stream:
        data = stream.read(8 * 1024 * 1024 + 1)
    require(len(data) <= 8 * 1024 * 1024, "选片记录过大")
    try:
        value = json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique, parse_constant=_invalid)
    except (RecursionError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("无法读取选片记录，已保留原件") from exc
    require(isinstance(value, dict), "记录格式错误")
    return value


def _hash(path):
    with safe(path).open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def _destination(archive):
    # A different configured destination must not inherit a previous operator's consent.
    return sha256(os.fsencode(os.path.normcase(os.path.abspath(archive)))).hexdigest()


def _metadata_digest(group, records):
    """The workbench also binds the operator's category, roles and notes."""
    payload = {
        "group": {k: v for k, v in group.items() if k != "workbench"},
        "sidecars": sorted(records, key=lambda r: r["file"]),
    }
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                           separators=(",", ":"), allow_nan=False)
    return sha256(canonical.encode("utf-8")).hexdigest()


def metadata_path(directory):
    return directory.with_name("." + directory.name + ".selection.json")


def read_selection(directory):
    try:
        data = read_json(metadata_path(directory))
    except FileNotFoundError:
        return dict(schema=_LOCAL, group_id=directory.name, state="local", edits={})
    require(data.get("schema") == _LOCAL and data.get("group_id") == directory.name
            and isinstance(data.get("edits"), dict), "本机选片登记无效")
    if data.get("state") == "local":
        require("submission" not in data, "提交状态不一致")
    else:
        require(data.get("state") in (*_PENDING, "received") and
                isinstance(data.get("submission"), dict), "本机提交记录无效")
        group = data["submission"].get("group")
        require(isinstance(group, dict) and group.get("group_id") == directory.name
                and isinstance(group.get("workbench"), dict), "选片组号不一致")
        token = group["workbench"].get("submission_id")
        require(isinstance(token, str) and _TOKEN.fullmatch(token), "本机提交号无效")
        if "metadata_sha256" in group["workbench"]:
            require(group["workbench"]["metadata_sha256"] ==
                    _metadata_digest(group, data["submission"]["records"]), "冻结登记已变化，请核对")
        if data["state"] == "received":
            require(_validate(group, data.get("receipt")) == "received", "本机缺少完整接收回执")
    return data


def change(data, name, fields):
    require(data["state"] == "local", "已冻结的选片不能修改")
    flags = {"selected", "removed", "retake"}
    require(fields and set(fields) <= flags | {"category", "role", "notes"}, "未知的选片修改")
    for key, value in fields.items():
        if key in flags:
            require(type(value) is bool, "选片标记必须为布尔值")
        elif key == "category":
            require(isinstance(value, str) and value in CATEGORY_DIRS, "请选择样本分类")
        elif key == "role":
            require(isinstance(value, str) and value in ROLES, "照片角色无效")
        else:
            require(isinstance(value, str) and len(value) <= 1000, "备注最多 1000 字")
    if "category" in fields:
        data["category"] = fields.pop("category")
    row = data["edits"].setdefault(name, {})
    row.update(fields)
    if row.get("removed") or row.get("retake"):
        row["selected"] = False


def chosen(rows):
    return [v["file"] for v in rows if v["selected"] and not v["removed"] and not v["retake"]]


def same_names(files, selected):
    require(isinstance(files, list) and files and all(isinstance(f, str) for f in files)
            and len(files) == len(selected) and set(files) == set(selected), "选片已变化，请重新核对")


def _original(meta):
    require(not (meta.get("simulation_only") or meta.get("original_source") == "mock" or
                 meta.get("frame_kind") == "synthetic_preview"), "演练照片仅限本机")


def _camera_record(group, meta):
    _original(meta)
    prefix = dataset_filename(group, "")
    name = meta.get("file")
    require(meta.get("source") == "camera" and isinstance(name, str) and name.startswith(prefix)
            and _CAMERA.fullmatch(name[len(prefix):]), "仅可发送真实相机来源，演练照片仅限本机")
    require(isinstance(meta.get("role"), str) and meta["role"] in ROLES, "照片角色无效")
    return name


def freeze(directory, group, originals, data, selected, archive):
    require(archive is not None, "未配置工作台共享目录，照片留在本机")
    _original(group)
    group = dict(group, category=data.get("category", group.get("category")))
    require(group["category"] in CATEGORY_DIRS and all(
        isinstance(group.get(key), str) and group[key].strip()
        for key in ("design_id", "batch_id", "resin_batch")), "请补全样本组登记")
    records, photos, hashes = [], [], set()
    for name in selected:
        meta = dict(originals[name])
        fields = data["edits"].get(name, {})
        meta.update({k: fields[k] for k in ("role", "notes") if k in fields})
        require(_camera_record(group, meta) == name, "原图文件名不匹配")
        digest = _hash(directory / name)
        require(digest not in hashes, "有重复原图，请只选一张")
        hashes.add(digest)
        records.append(meta)
        photos.append({"file": name, "sha256": digest})
    group["workbench"] = dict(submission_id=uuid4().hex, photos=photos,
                              metadata_sha256=_metadata_digest(group, records))
    data.update(state="queued", submission=dict(group=group, records=records, destination=_destination(archive)))
    require(len(_encode(data)) <= 7 * 1024 * 1024, "选片记录过大，请分组提交")


def _validate(group, receipt):
    wb = group["workbench"]
    require(isinstance(receipt, dict) and receipt.get("schema") == _RECEIPT
            and receipt.get("submission_id") == wb["submission_id"]
            and receipt.get("group_id") == group["group_id"], "回执版本、组号或提交号不匹配")
    if receipt.get("status") == "rejected":
        require(isinstance(receipt.get("reason"), str) and receipt["reason"].strip(), "拒收回执缺少原因")
        return "rejected"
    # Older, already frozen v1 groups have no digest. Never downgrade a new submission.
    if "metadata_sha256" in wb:
        require(receipt.get("metadata_sha256") == wb["metadata_sha256"], "回执登记摘要不匹配")
    date = receipt.get("received_at")
    require(receipt.get("status") == "received" and isinstance(date, str) and _UTC.fullmatch(date),
            "回执状态或 UTC 接收时间不符")
    try:
        datetime.fromisoformat(date)
    except ValueError as exc:
        raise ValueError("回执日期无效") from exc
    photos, count = receipt.get("photos"), receipt.get("count")
    expected = {p["file"]: p["sha256"] for p in wb["photos"]}
    require(type(count) is int and isinstance(photos, list) and count > 0
            and count == len(photos) == len(expected) == len(wb["photos"]), "回执数量不匹配")
    for photo in photos:
        require(isinstance(photo, dict) and isinstance(photo.get("file"), str)
                and photo["file"] in expected and photo.get("sha256") == expected.pop(photo["file"]),
                "回执文件名或原图哈希不匹配")
    return "received"


def _publish(archive, directory, frozen):
    group = frozen["group"]
    _original(group)
    category = CATEGORY_DIRS[group["category"]]
    photos = group["workbench"]["photos"]
    records = frozen["records"]
    require(isinstance(records, list) and len(records) == len(photos) > 0, "冻结清单不完整")
    metadata = {dataset_filename(group, "group.json"): _encode(group)}
    pngs = {}
    for record, photo in zip(records, photos):
        name = _camera_record(group, record)
        require(photo["file"] == name and name not in pngs, "冻结照片与登记不一致")
        metadata[name[:-4] + ".json"] = _encode(record)
        pngs[name] = photo["sha256"]
    inbox = safe(archive / DATASET_INBOX)
    target = safe(inbox / directory.name)
    if target.exists():
        # Replays compare every byte. Never overwrite a previous group or annotations.
        published = safe(target / category)
        require(target.is_dir() and set(target.iterdir()) == {published} and published.is_dir()
                and {p.name for p in published.iterdir()} == set(metadata) | set(pngs)
                and all(_hash(published / k) == h for k, h in pngs.items())
                and all(_hash(published / k) == sha256(v).hexdigest() for k, v in metadata.items()),
                "共享目录同名组已有不同内容，未覆盖")
        return
    inbox.mkdir(exist_ok=True)
    # Sibling staging directory cannot be seen by the receiver's inbox scan.
    with TemporaryDirectory(dir=archive, prefix=".mcv-stage-") as temp:
        stage = Path(temp) / "group"
        folder = stage / category
        folder.mkdir(parents=True)
        for name, payload in metadata.items():
            (folder / name).write_bytes(payload)
        for name, digest in pngs.items():
            shutil.copyfile(safe(directory / name), folder / name)
            require(_hash(folder / name) == digest, "原图已变化，提交未发布")
        stage.rename(target)


class SelectionQueue:
    """Drive frozen submissions; snapshots touch the small in-memory queue only."""

    def __init__(self, roots, archive, local_lock, save_json, notify, retry_seconds):
        self.archive = archive
        self.roots = roots
        self._local = local_lock
        self._save = save_json
        self._notify = notify
        self._delay = retry_seconds
        self._meta = threading.Lock()
        self._pending = set()
        self._republish_after = {}  # worker-owned, independent of other groups' wakeups
        self._ready = False
        self._wake = threading.Event()
        self._closed = threading.Event()
        self.worker = None
        if archive is not None:
            self.worker = threading.Thread(target=self._run, name="capture-workbench", daemon=True)
            self.worker.start()

    def snapshot(self):
        with self._meta:
            return dict(archive_enabled=self.archive is not None, archive_ready=self._ready,
                        archive_pending=len(self._pending))

    def enqueue(self, directory):
        with self._meta:
            self._pending.add(directory)
        self._wake.set()

    def _recover(self):
        # Old closed groups, open drafts and flat photographs are deliberately
        # absent: no persisted operator submission means no transfer.
        for root in self.roots:
            try:
                files = list(safe(root).glob(".grp-*.selection.json"))
            except (OSError, ValueError):
                _LOG.warning("Local workbench queue unavailable, will retry")
                return
            for path in files:
                group_id = path.name[1:-len(".selection.json")]
                if not GROUP_ID.fullmatch(group_id):
                    continue
                directory = root / group_id
                try:
                    with self._local:
                        if read_selection(directory)["state"] in _PENDING:
                            self.enqueue(directory)
                except (OSError, ValueError, TypeError, KeyError):
                    _LOG.warning("Invalid local workbench record, skipped")
        with self._meta:
            self._ready = True

    def _exchange(self, directory, data):
        frozen = data["submission"]
        require(frozen.get("destination") == _destination(self.archive), "共享目录配置已变更，未自动转发")
        require(not directory.with_name("." + directory.name + ".open").exists()
                and safe(directory).is_dir(), "本机提交目录异常")
        if not safe(self.archive).is_dir():
            raise FileNotFoundError("共享目录暂不可用")
        group = frozen["group"]
        if not data.get("published"):
            self._publish_group(directory, data)
        token = group["workbench"]["submission_id"]
        receipts = safe(self.archive / "dataset_receipts")
        try:
            receipt = read_json(receipts / (token + ".json"))
        except FileNotFoundError:
            # A valid receipt wins even if the receiver has already removed the
            # inbox group. Only an absent receipt permits a same-ID replay.
            if data.get("retry"):
                self._publish_group(directory, data)
            elif data["state"] == "published":
                data["reason"] = ""
                if time.monotonic() >= self._republish_after.get(directory, 0):
                    target = safe(safe(self.archive / DATASET_INBOX) / directory.name)
                    try:
                        target.stat()
                    except FileNotFoundError:
                        self._publish_group(directory, data)
            return
        state = _validate(group, receipt)
        data.pop("retry", None)
        if state == "received":
            data.update(state=state, reason="", receipt=receipt)
        else:
            data.update(state=state, reason=receipt["reason"][:240])

    def _publish_group(self, directory, data):
        self._republish_after[directory] = time.monotonic() + max(1.0, self._delay)
        _publish(self.archive, directory, data["submission"])
        data.update(published=True, state="published", reason="")
        data.pop("retry", None)

    def _step(self, directory):
        with self._local:
            data = read_selection(directory)
        if data["state"] not in _PENDING:
            return True
        previous = (data["state"], data.get("reason", ""), data.get("retry"))
        try:
            self._exchange(directory, data)
        except OSError:
            # The directory may be a disconnected volume. Do not create a
            # stand-in local root; retry this exact submission in the background.
            if data["state"] not in ("issue", "rejected"):
                data["reason"] = "共享目录暂不可用，将自动重试"
        except (ValueError, KeyError, TypeError) as exc:
            reason = str(exc) if isinstance(exc, ValueError) else "请检查选片记录"
            data.update(state="issue", reason=reason[:240])
        if self._closed.is_set():
            return False
        current = (data["state"], data.get("reason", ""), data.get("retry"))
        if previous != current:
            with self._local:
                latest = read_selection(directory)
                if (latest["state"] == "received" or latest.get("submission") != data["submission"]
                        or (latest.get("retry") and not previous[2] and data["state"] != "received")):
                    return latest["state"] == "received"
                self._save(metadata_path(directory), data)
            self._notify()
        return data["state"] == "received"

    def _run(self):
        while not self._closed.is_set():
            self._wake.clear()
            if not self._ready:
                self._recover()
            with self._meta:
                pending = tuple(self._pending)
            for directory in pending:
                if self._closed.is_set():
                    break
                try:
                    if self._step(directory):
                        with self._meta:
                            self._pending.discard(directory)
                        self._republish_after.pop(directory, None)
                        self._notify()
                except (OSError, ValueError, KeyError, TypeError):
                    _LOG.warning("Unable to update local workbench selection; kept for review")
            with self._meta:
                retry = bool(self._pending) or not self._ready
            self._wake.wait(self._delay if retry else None)

    def close(self):
        self._closed.set()
        self._wake.set()
        if self.worker is not None:
            self.worker.join(timeout=.1)
