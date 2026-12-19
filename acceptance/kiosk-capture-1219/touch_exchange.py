"""Local, synthetic-only rehearsal of dataset_inbox and independent receipts.

python -B touch_exchange.py --root C:/Temp/mcv-trial [--packet rehearsal.zip]
python -B touch_exchange.py --root C:/Temp/mcv-trial --check SUBMISSION_ID

No camera, HTTP or network share. --publish-only exercises offline delivery.
The default reads the receipt-enabled Store at 055bd59. Use --legacy only
to exercise 439e432 without receipts. Set --review or MCV_REVIEW_REPO to
choose a local Git checkout. Otherwise use the script's enclosing checkout.
Exit codes: 0 received or published offline, 1 invalid, 2 waiting, 3 rejected.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import zipfile


LEGACY_PIN = "439e432113b3382b2ece72a2199230484da122e6"
RECEIPT_PIN = "055bd599a0c6953447c6c9efd2717fd24ca53b8e"
DEFAULT_REVIEW = Path("D:/翻墙ai/codex/worktrees/mcv-review-integration-1216/3d")
RECEIPT_EXIT = {"waiting": 2, "received": 0, "rejected": 3}
CODE = "MicroCleaningVision/experiments/llm_preannotate"
MARKER = ".mcv-touch-exchange-simulation-v1"
CATEGORIES = {"未固化": "uncured", "已固化的标准件": "cured_standard"}
ROLES = {"pre_develop", "golden_clean", "recheck"}
GROUP = re.compile(r"grp-[0-9]{8}-[\w-][\w.-]{0,47}-[0-9]{20,30}")
ID = re.compile("[0-9a-f]{32}")
HASH = re.compile("[0-9a-f]{64}")
IMAGE = re.compile(r"camera-[a-zA-Z0-9_-]{1,64}-sim-[a-zA-Z0-9_-]{1,64}\.png")
DELIVERY = "mcv-touch-delivery-v1"
RECEIPT = "mcv-workbench-receipt-v1"
LIMIT = 128 * 1024**2
NOTICE = "隔离测试。原始来源为 mock，全部图像为合成样本，仅在本机临时库模拟相机接口。"


def ensure(ok, message):
    if not ok:
        raise ValueError(message)


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def timestamp(value):
    ensure(isinstance(value, str) and re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?(?:Z|\+00:00)", value),
        "需要 UTC 时间")
    datetime.fromisoformat(value)


def encode(obj):
    return (json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()


def decode(raw):
    def unique(pairs):
        obj = dict(pairs)
        ensure(len(obj) == len(pairs), "JSON 含重复字段")
        return obj
    ensure(len(raw) < 1024**2, "JSON 过大")
    doc = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    ensure(isinstance(doc, dict), "需要 JSON 对象")
    return doc


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def local(path):
    # Never resolve or query a UNC share, mapped network volume, symlink or junction.
    raw = os.fspath(path)
    ensure(not raw.startswith(("//", "\\\\")) and ".." not in Path(raw).parts, "仅限本机路径")
    path = Path(raw).absolute()
    forbidden = {"google drive", "googledrive", "大创数据库", "mcv-captures", "dataset_inbox",
                 "dataset_receipts", "cured_uncured_v1", "sharecache", ".git", "dropbox"}
    for part in path.parts[1:]:
        name = part.rstrip(". ").casefold()
        ensure(name not in forbidden and not name.startswith("onedrive") and ":" not in part,
               "禁止使用真实归档、同步目录和共享盘")
    if os.name == "nt":
        import ctypes
        ensure(ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) == 3, "只接受本机固定磁盘")
    for current in (*reversed(path.parents), path):
        ensure(not current.is_symlink() and not current.is_junction(), "不跟随目录联接或链接")
    return path


def verify_tree(root):
    for folder, directories, files in os.walk(root, onerror=lambda e: (_ for _ in ()).throw(e)):
        for name in directories + files:
            child = Path(folder) / name
            ensure(not child.is_symlink() and not child.is_junction(), "测试目录含重定向")
            info = child.stat()
            ensure(stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                   "测试目录含异常文件")


def isolate(path, create):
    root = local(path)
    ensure(root.parent != root, "不能使用盘根目录")
    if create:
        root.mkdir(parents=True, exist_ok=True)
    ensure(root.is_dir(), "演练目录不存在")
    marker = root / MARKER
    signature = encode({"root": os.path.normcase(str(root.resolve())), "simulation_only": True,
                        "schema": MARKER})
    if create and not any(root.iterdir()):
        with marker.open("xb") as f:
            f.write(signature)
    ensure(not marker.is_symlink() and marker.is_file() and marker.read_bytes() == signature,
           "需要空目录或本脚本创建的隔离目录")
    verify_tree(root)
    return root


def photo_set(items):
    ensure(isinstance(items, list) and 1 <= len(items) <= 128, "照片数量无效")
    result, seen, hashes = {}, set(), set()
    for item in items:
        ensure(isinstance(item, dict), "照片登记无效")
        name, h = item.get("file"), item.get("sha256")
        ensure(isinstance(name, str) and IMAGE.fullmatch(name) and isinstance(h, str)
               and HASH.fullmatch(h), "照片名称或 SHA-256 不合法")
        ensure(name.casefold() not in seen and h not in hashes, "重复照片名或哈希")
        result[name] = h
        seen.add(name.casefold())
        hashes.add(h)
    return result


def identity(group):
    ensure(group.get("simulation_only") is True and isinstance(group.get("group_id"), str)
           and GROUP.fullmatch(group["group_id"]), "只接受演练采集组")
    ensure(group.get("category") in CATEGORIES and all(
        isinstance(group.get(k), str) and group[k].strip() for k in ("design_id", "batch_id", "resin_batch")),
        "组登记不完整")
    wb = group.get("workbench")
    ensure(isinstance(wb, dict) and isinstance(wb.get("submission_id"), str)
           and ID.fullmatch(wb["submission_id"]), "提交编号无效")
    return wb["submission_id"], photo_set(wb.get("photos"))


def fixture():
    from PIL import Image, ImageDraw
    photos, selected = {}, []
    for i in range(1, 6):
        image = Image.new("L", (320, 240), 180 + i)
        draw = ImageDraw.Draw(image)
        draw.text((15, 12), f"SYNTHETIC ONLY / {i}", fill=30)
        draw.rectangle((36, 65, 280, 89), fill=212)
        draw.ellipse((80 + i*18, 108, 135 + i*18, 163), fill=76)
        buf = io.BytesIO()
        image.save(buf, "PNG")
        name = f"camera-20000101T00000{i}Z-sim-{i:03d}.png"
        meta = dict(file=name, role="pre_develop", source="mock", simulation_only=True, ordinal=i)
        photos[name] = (buf.getvalue(), meta)
        if i in (1, 3, 5):
            selected.append({"file": name, "sha256": digest(buf.getvalue())})
    sid = digest(encode(selected))[:32]
    group = dict(group_id="grp-20000101-TEST-00000000000000000001", category="未固化",
                 design_id="SIM", batch_id="ONLY-TEST", resin_batch="SYNTHETIC",
                 simulation_only=True, available_count=5, selected_ordinals=[1, 3, 5],
                 workbench=dict(submission_id=sid, photos=selected))
    return group, {s["file"]: photos[s["file"]] for s in selected}


def packet(path):
    from PIL import Image
    path = local(path)
    ensure(path.is_file() and path.stat().st_size <= LIMIT, "演练包不存在或过大")
    with zipfile.ZipFile(path) as z:
        files = z.infolist()
        ensure(3 <= len(files) <= 257 and sum(f.file_size for f in files) <= LIMIT, "演练包容量异常")
        names = set()
        for f in files:
            ensure(f.filename == f.orig_filename and not f.is_dir() and f.filename not in names
                   and f.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                   and stat.S_IFMT(f.external_attr >> 16) in (0, stat.S_IFREG)
                   and not f.flag_bits & 1, "不接受目录、重复条目、链接或异常 ZIP")
            names.add(f.filename)
        manifests = [n for n in names if n.endswith("/group.json")]
        ensure(len(manifests) == 1, "只能提交一个组")
        group = decode(z.read(manifests[0]))
        _, expected = identity(group)
        base = f"simulation_only/{group['group_id']}/{CATEGORIES[group['category']]}/"
        required = {base + "group.json"}
        for name in expected:
            required.update((base + name, base + name[:-4] + ".json"))
        ensure(names == required, "路径、照片或配套记录不匹配")
        photos = {}
        for name, h in expected.items():
            raw = z.read(base + name)
            meta = decode(z.read(base + name[:-4] + ".json"))
            ensure(meta.get("file") == name and meta.get("source") == "mock"
                   and meta.get("simulation_only") is True and meta.get("role") in ROLES,
                   "只接受明确标记的演练照片与可用角色")
            ensure(digest(raw) == h, "照片哈希不匹配")
            with Image.open(io.BytesIO(raw)) as im:
                ensure(im.format == "PNG" and im.width * im.height <= 25_000_000
                       and im.n_frames == 1, "只接受单帧 PNG")
                im.verify()
            photos[name] = raw, meta
        return group, photos


def publish(root, group, photos):
    sid, expected = identity(group)
    gid = group["group_id"]
    ensure(set(photos) == set(expected), "待发送清单不完整")
    proof = root / f"delivery-{sid}.json"
    directory = root / "dataset_inbox" / gid
    category = CATEGORIES[group["category"]]
    payload = {"group.json": encode(group)}
    for name, (raw, meta) in photos.items():
        ensure(meta.get("source") == "mock" and meta.get("simulation_only") is True
               and digest(raw) == expected[name], "仅允许合成夹具")
        payload[name] = raw
        # Same camera protocol fixture as upstream verify_workflow.py. Retain
        # the original source and an explicit warning on every individual file.
        payload[name[:-4] + ".json"] = encode(dict(meta, source="camera", original_source="mock",
                                                   fixture_notice=NOTICE, simulation_only=True))
    current = dict(schema=DELIVERY, status="published", simulation_only=True,
                   submission_id=sid, group_id=gid, count=len(expected),
                   photos=[dict(file=n, sha256=h) for n, h in expected.items()])
    if proof.exists():
        old = decode(proof.read_bytes())
        ensure(all(old.get(k) == v for k, v in current.items()), "提交编号已绑定其他内容")
        timestamp(old.get("published_at"))
    if directory.exists():
        target = directory / category
        ensure(set(directory.iterdir()) == {target} and {p.name for p in target.iterdir()} == set(payload)
               and all((target / n).read_bytes() == data for n, data in payload.items()),
               "已发布的组与此次内容不一致，拒绝覆盖")
    else:
        ensure(not proof.exists(), "交付凭证已存在但组丢失，请人工检查")
        directory.parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root, prefix=".outbox-") as temp:
            staged = Path(temp) / "group"
            dst = staged / category
            dst.mkdir(parents=True)
            for name, data in payload.items():
                (dst / name).write_bytes(data)
            staged.rename(directory)
    if proof.exists():
        return old, True
    current["published_at"] = utc()
    with tempfile.TemporaryDirectory(dir=root, prefix=".proof-") as temp:
        draft = Path(temp) / "delivery.json"
        draft.write_bytes(encode(current))
        os.link(draft, proof)  # Exclusive publication, never replace a previous proof.
    return current, False


def check(root, sid):
    ensure(ID.fullmatch(sid), "提交编号无效")
    proof = decode((root / f"delivery-{sid}.json").read_bytes())
    gid = proof.get("group_id")
    ensure(proof.get("schema") == DELIVERY and proof.get("status") == "published"
           and proof.get("submission_id") == sid and isinstance(gid, str) and GROUP.fullmatch(gid)
           and proof.get("simulation_only") is True, "交付记录无效")
    timestamp(proof.get("published_at"))
    photos = photo_set(proof.get("photos"))
    ensure(type(proof.get("count")) is int and proof["count"] == len(photos), "交付数量不符")
    receipt = root / "dataset_receipts" / f"{sid}.json"
    result = dict(submission_id=sid, group_id=gid, count=len(photos), simulation_only=True)
    if not receipt.exists():
        return dict(result, status="waiting")
    doc = decode(receipt.read_bytes())
    ensure(doc.get("schema") == RECEIPT and doc.get("submission_id") == sid
           and doc.get("group_id") == gid and doc.get("status") in ("received", "rejected"),
           "回执未匹配本次提交")
    if doc["status"] == "rejected":
        ensure(isinstance(doc.get("reason"), str) and doc["reason"].strip(), "缺少拒收原因")
        return dict(result, status="rejected", reason=doc["reason"][:240])
    timestamp(doc.get("received_at"))
    ensure(type(doc.get("count")) is int and doc["count"] == len(photos)
           and photo_set(doc.get("photos")) == photos, "回执照片数量、名称或哈希不匹配")
    return dict(result, status="received", received_at=doc["received_at"])


def review_repository(review=None):
    configured = review or os.environ.get("MCV_REVIEW_REPO")
    if configured:
        return local(configured)
    for parent in local(__file__).parents:
        if (parent / ".git").exists():  # Directory in a checkout, file in a linked worktree.
            return parent
    return local(DEFAULT_REVIEW)


def git(repo, *args):
    return subprocess.check_output(
        ["git", "--no-lazy-fetch", "--no-replace-objects", "--no-optional-locks",
         "-c", "protocol.allow=never", "-C", str(repo), *args], timeout=20)


def ingest(root, review=None, *, legacy=False):
    repo = review_repository(review)
    commit = LEGACY_PIN if legacy else RECEIPT_PIN
    with tempfile.TemporaryDirectory(dir=root, prefix=".reader-") as temp:
        work = Path(temp)
        # Only the two reviewed Git blobs are eligible, never arbitrary files in the checkout.
        (work / "store.py").write_bytes(git(repo, "show", commit + ":" + CODE + "/store.py"))
        code = work / "store.py"
        spec = importlib.util.spec_from_file_location("isolated_review_store", code)
        module = importlib.util.module_from_spec(spec)
        old = tempfile.tempdir
        tempfile.tempdir = temp
        sys.path.insert(0, temp)
        try:
            spec.loader.exec_module(module)
            store = module.Store(root / "cured_uncured_v1")
            stats = store.ingest(root)
        finally:
            sys.path.pop(0)
            tempfile.tempdir = old
        return dict(head=commit, source="git_blob",
                    store_sha256=digest(code.read_bytes()), **stats)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="空的本机演练目录，可重复使用")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--packet", type=Path, help="独立触屏导出的 simulation_only ZIP")
    mode.add_argument("--check", help="仅读取指定提交编号的交付记录和工作台回执")
    parser.add_argument("--publish-only", action="store_true", help="离线发布，不加载工作台")
    parser.add_argument("--review", type=Path, help="本机工作台仓库根目录，优先于 MCV_REVIEW_REPO 和脚本所在仓库")
    parser.add_argument("--legacy", action="store_true", help="使用无回执旧版 439e432，默认使用带回执的 055bd59")
    args = parser.parse_args()
    try:
        if args.check is not None:
            ensure(not (args.publish_only or args.review or args.legacy), "查询回执时不得指定写入或导入参数")
            outcome = check(isolate(args.root, False), args.check)
            code = RECEIPT_EXIT[outcome["status"]]
        else:
            group, photos = packet(args.packet) if args.packet else fixture()
            root = isolate(args.root, True)
            proof, retry = publish(root, group, photos)
            sid = proof["submission_id"]
            stats = None if args.publish_only else ingest(root, args.review, legacy=args.legacy)
            receipt = check(root, sid)
            outcome = dict(proof, delivery_path=str(root / f"delivery-{sid}.json"), retry=retry,
                           ingest=stats, receipt=receipt["status"], notice=NOTICE)
            if "reason" in receipt:
                outcome["receipt_reason"] = receipt["reason"]
            code = 0 if args.publish_only else RECEIPT_EXIT[receipt["status"]]
    except Exception as exc:
        outcome, code = {"status": "invalid", "reason": str(exc), "simulation_only": True}, 1
    print(json.dumps(outcome, ensure_ascii=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
