"""Targeted, local-only checks for touch_exchange.py. No real receipt is created."""
from contextlib import contextmanager
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch
import zipfile

import touch_exchange as tx


HERE = Path(__file__).resolve().parent
RESULTS = HERE / "exchange_checks.json"


@contextmanager
def repository_environment(value):
    # Replace this one setting only. A full environment restore can discard
    # empty Windows Git configuration values that the parent process supplied.
    key = "MCV_REVIEW_REPO"
    old = os.environ.get(key)
    try:
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = str(value)
        yield
    finally:
        if old is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = old


def run(root, *args, code=0):
    call = [sys.executable, "-B", "-X", "utf8", str(HERE / "touch_exchange.py"),
            "--root", str(root), *map(str, args)]
    cmd = subprocess.run(call, capture_output=True, encoding="utf-8", timeout=40)
    tx.ensure(cmd.returncode == code and cmd.stdout,
              f"CLI returned {cmd.returncode}: {cmd.stdout} {cmd.stderr}")
    return json.loads(cmd.stdout)


def rejects(operation):
    try:
        operation()
    except (ValueError, OSError):
        return
    raise AssertionError("unexpected acceptance")


def make_zip(path, group, images, extra=None):
    prefix = f"simulation_only/{group['group_id']}/{tx.CATEGORIES[group['category']]}/"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        z.writestr(prefix + "group.json", tx.encode(group))
        for name, (png, meta) in images.items():
            z.writestr(prefix + name, png)
            z.writestr(prefix + name[:-4] + ".json", tx.encode(meta))
        if extra:
            z.writestr(extra, b"invalid")
    return path


def check_all(tmp, evidence):
    yes = tx.ensure
    checks = evidence["checks"]
    def passed(name, **details):
        checks[name] = dict(status="PASS", **details)

    repo = tx.review_repository()
    checkout = tmp / "relocated-checkout"
    scripts = checkout / "tools" / "demo"
    scripts.mkdir(parents=True)
    (checkout / ".git").touch()
    with patch.object(tx, "__file__", str(scripts / "touch_exchange.py")):
        with repository_environment(None):
            yes(tx.review_repository() == checkout, "enclosing Git worktree not detected")
        with repository_environment(repo):
            yes(tx.review_repository() == repo and tx.review_repository(checkout) == checkout,
                "incorrect CLI, environment or worktree priority")
        with repository_environment("//server/share/trial"):
            rejects(tx.review_repository)
    passed("portable_repository_selection", order=["--review", "MCV_REVIEW_REPO", "enclosing_git", "local_fallback"],
           nonlocal_environment_path_rejected=True)

    root = tmp / "offline"
    first = run(root, "--publish-only")
    sid, gid = first["submission_id"], first["group_id"]
    proof = root / f"delivery-{sid}.json"
    initial = proof.read_bytes()
    yes(first["ingest"] is None and first["receipt"] == "waiting" and first["count"] == 3,
        "offline publication must not claim receipt")
    folder = root / "dataset_inbox" / gid / "uncured"
    files = {p.name: p.read_bytes() for p in folder.iterdir()}
    source_group, source_images = tx.fixture()
    manifest = tx.decode(files["group.json"])
    yes(manifest == source_group and len(files) == 7 and manifest["available_count"] == 5,
        "incorrect fixture group")
    selected = []
    for name, (png, meta) in source_images.items():
        data = tx.decode(files[name[:-4] + ".json"])
        yes(files[name] == png and data["original_source"] == meta["source"] == "mock"
            and data["simulation_only"] and data["source"] == "camera", "fixture identity lost")
        selected.append(data["ordinal"])
    yes(selected == [1, 3, 5] and not (root / "cured_uncured_v1").exists(), "selection failed")
    passed("offline_publication", available=5, selected=selected, png_byte_identical=True,
           submission_id=sid, group_id=gid)
    yes(run(root, "--check", sid, code=2)["status"] == "waiting", "no receipt while offline")
    retry = run(root, "--legacy", code=2)
    stats = retry["ingest"]
    yes(retry["retry"] and retry["receipt"] == "waiting" and stats["head"] == tx.LEGACY_PIN
        and stats["added"] == stats["total"] == 3 and not stats["errors"],
        "frozen review ingestion failed")
    yes(stats["store_sha256"] == "eee4585a72313314c67fe8bee1002d033deb7d720166355ffd3fb6c06ad43b19",
        "wrong frozen Store source")
    yes(not (root / "dataset_receipts" / f"{sid}.json").exists(), "unexpected receipt from old Store")
    catalog = tx.decode((root / "cured_uncured_v1" / "catalog.json").read_bytes())
    for name, (png, _) in source_images.items():
        h = tx.digest(png)
        entry = catalog["images"][h]
        yes(entry["name"] == name and entry["status"] == "pending" and not entry["human_verified"]
            and not entry["train_allowed"] and entry["metadata"]["sidecar"]["simulation_only"]
            and (root / "cured_uncured_v1" / "raw" / (h + ".png")).read_bytes() == png,
            "raw bytes, pending state or provenance changed")
    passed("retry_and_frozen_ingest", ingest=stats, receipt=retry["receipt"], all_pending=True)
    again = run(root, "--legacy", "--review", repo, code=2)
    yes(again["retry"] and proof.read_bytes() == initial and again["ingest"]["skipped"] == 3
        and again["ingest"]["added"] == 0 and again["ingest"]["total"] == 3
        and files == {p.name: p.read_bytes() for p in folder.iterdir()}, "retry modified output")
    yes(run(root, "--check", sid, code=2)["status"] == "waiting", "rescan created a receipt")
    passed("idempotent_retry", added=0, skipped=3, same_delivery_bytes=True, receipt="waiting")

    # Independent root for the receipt-capable successor. It creates the
    # acknowledgement through its actual Store.ingest implementation.
    new = tmp / "reader-055bd59"
    offline = run(new, "--publish-only")
    yes(offline["receipt"] == "waiting", "premature acknowledgement")
    receipt_path = new / "dataset_receipts" / f"{sid}.json"
    received = run(new)
    yes(received["ingest"]["head"] == tx.RECEIPT_PIN and received["ingest"]["added"] == 3
        and received["receipt"] == "received" and receipt_path.is_file(), "workbench did not issue receipt")
    received_bytes = receipt_path.read_bytes()
    answer = run(new, "--check", sid)
    yes(answer["status"] == "received" and answer["count"] == 3, "reader receipt did not validate")
    seen = run(new, "--review", repo)
    yes(seen["ingest"]["skipped"] == 3 and seen["ingest"]["added"] == 0
        and receipt_path.read_bytes() == received_bytes, "receipt changed on duplicate send")
    receipt_path.rename(tmp / "withheld-test-receipt.json")
    yes(run(new, "--check", sid, code=2)["status"] == "waiting", "missing receipt counted as received")
    with repository_environment(repo):
        recovered = run(new)
    yes(recovered["ingest"]["added"] == 0 and recovered["receipt"] == "received"
        and receipt_path.read_bytes() == received_bytes, "lost receipt not restored")
    passed("receipt_from_pinned_workbench", ingest=received["ingest"], checked=answer,
           receipt_file_sha256=tx.digest(received_bytes), duplicate_added=0,
           missing_receipt_recreated=True, synthetic_images_only=True)

    neg = tmp / "rejection-055bd59"
    run(neg, "--publish-only")
    withheld = neg / "dataset_inbox" / gid / "uncured" / next(iter(source_images))
    withheld.with_suffix(".json").rename(tmp / "withheld-test-sidecar.json")
    stats_bad = tx.ingest(tx.isolate(neg, False))
    refused = run(neg, "--check", sid, code=3)
    yes(stats_bad["total"] == 0 and stats_bad["errors"] and refused["status"] == "rejected",
        "partial group accepted")
    passed("rejection_from_pinned_workbench", ingest=stats_bad, checked=refused)

    # Receipt tests are synthetic validator counterexamples only. These files
    # exist solely under this fresh TemporaryDirectory and never leave it.
    test_root = tx.isolate(tmp / "validator-only", True)
    tx.publish(test_root, source_group, source_images)
    ack = test_root / "dataset_receipts" / f"{sid}.json"
    ack.parent.mkdir()
    sample = dict(schema=tx.RECEIPT, submission_id=sid, group_id=gid, status="received",
                  count=3, photos=first["photos"][::-1], received_at=tx.utc(), simulation_only=True,
                  fixture_notice="TEST RECEIPT ONLY")
    def receipt(m):
        ack.write_bytes(tx.encode(m))
        return tx.check(test_root, sid)
    yes(receipt(sample)["status"] == "received", "order-sensitive receipt")
    yes(run(test_root, "--check", sid)["status"] == "received", "check parser failed")
    passed("receipt_permutation_fixture", synthetic_receipt=True)
    invalid = dict(wrong_group={"group_id": gid + "0"}, wrong_submission={"submission_id": "b"*32},
                   wrong_schema={"schema": tx.DELIVERY}, wrong_size={"count": 2}, bad_date={"received_at": "yesterday"},
                   non_utc={"received_at": "2000-01-01T02:00:00+02:00"}, invalid_state={"status":"sent"},
                   duplicate={"photos": [sample["photos"][0]] * 3},
                   missing={"photos": sample["photos"][1:]},
                   refusal_without_reason={"status": "rejected", "reason": ""})
    for key, value in [("file", "camera-xxx-sim-wrong.png"), ("sha256", "a"*64)]:
        items = deepcopy(sample["photos"])
        items[0][key] = value
        invalid["wrong_" + key] = {"photos": items}
    for change in invalid.values():
        rejects(lambda: receipt(dict(sample, **change)))
    yes(run(test_root, "--check", sid, code=1)["status"] == "invalid", "invalid accepted")
    passed("invalid_receipt_fixtures", rejected_cases=sorted(invalid))
    refusal = dict(schema=tx.RECEIPT, submission_id=sid, group_id=gid, status="rejected",
                   reason="测试拒收", simulation_only=True)
    yes(receipt(refusal)["status"] == "rejected" and
        run(test_root, "--check", sid, code=3)["status"] == "rejected", "refusal was ignored")
    passed("explicit_refusal_fixture", synthetic_receipt=True)

    # Same wire envelope as the offline HTML, independently generated.
    group, subset = deepcopy((source_group, source_images))
    group["category"] = "已固化的标准件"
    group["group_id"] = "grp-20261219-样件A-123456789012345678901"
    group["workbench"]["submission_id"] = "c"*32
    for _, meta in subset.values():
        meta["role"] = "golden_clean"
    z = make_zip(tmp / "simulation.zip", group, subset)
    second = tmp / "packet"
    done = run(second, "--packet", z)
    yes(done["receipt"] == "received" and done["ingest"]["total"] == 3
        and (second / "dataset_inbox" / group["group_id"] / "cured_standard").is_dir(),
        "ZIP integration failed")
    yes(run(second, "--packet", z)["ingest"]["added"] == 0, "duplicate packet")
    passed("packet_and_second_category", sample="synthetic_zip", category="cured_standard")
    # Same bytes assigned to a second group in the first isolated catalog.
    # Only the pinned workbench decides whether the new submission is accepted.
    conflict = run(new, "--packet", z, code=3)
    rejected = run(new, "--check", group["workbench"]["submission_id"], code=3)
    yes(conflict["receipt"] == rejected["status"] == "rejected"
        and conflict["receipt_reason"] == rejected["reason"] and conflict["ingest"]["added"] == 0,
        "a rejected submission was reported as successful")
    yes(run(new, "--packet", z, "--publish-only")["receipt"] == "rejected",
        "offline delivery should not change the workbench decision")
    passed("submit_and_check_exit_codes", default=tx.RECEIPT_PIN, legacy=tx.LEGACY_PIN,
           submit_and_check={"waiting": 2, "received": 0, "rejected": 3}, publish_only=0,
           refusal_reason=rejected["reason"])
    make_zip(z, group, subset, "../outside")
    rejects(lambda: tx.packet(z))
    make_zip(z, group, subset, "simulation_only/another/uncured/group.json")
    rejects(lambda: tx.packet(z))
    bad = deepcopy(subset)
    bad[next(iter(bad))][1]["source"] = "camera"
    make_zip(z, group, bad)
    rejects(lambda: tx.packet(z))
    wrong = deepcopy(group)
    wrong["workbench"]["photos"][0]["sha256"] = "a"*64
    make_zip(z, wrong, subset)
    rejects(lambda: tx.packet(z))
    old = (second / f"delivery-{'c'*32}.json").read_bytes()
    make_zip(z, dict(group, batch_id="different"), subset)
    yes(run(second, "--packet", z, code=1)["status"] == "invalid"
        and (second / f"delivery-{'c'*32}.json").read_bytes() == old, "modified published group")
    passed("packet_rejections", cases=["path_escape", "extra_group", "wrong_source", "hash_mismatch",
                                       "collision_with_published_group"])
    unsafe = tmp / "nonempty"
    unsafe.mkdir()
    (unsafe / "do-not-touch").write_bytes(b"preserve")
    rejects(lambda: tx.isolate(unsafe, True))
    yes([p.name for p in unsafe.iterdir()] == ["do-not-touch"], "touched foreign folder")
    for p in [tmp / "Google Drive" / "trial", tmp / "MCV-Captures", tmp / "dataset_inbox",
              tmp / ".." / "outside", tmp / "OneDrive - Test" / "trial"]:
        rejects(lambda: tx.isolate(p, True))
    rejects(lambda: tx.local("//server/share/trial"))
    rejects(lambda: tx.check(test_root, "../bad"))
    passed("root_isolation", rejected=["unmarked_nonempty", "sync_folders", "share", "inbox",
                                      "traversal", "invalid_submission_id"])


if __name__ == "__main__":
    evidence = dict(status="FAIL", evidence="synthetic_fixture_only", checks={},
                    source_sha256=tx.digest((HERE / "touch_exchange.py").read_bytes()),
                    disclaimer="全为合成图。439e432 无回执。055bd59 在隔离库生成接收与拒收回执。另以自构造回执测试解析器。",
                    untested=["真实图片与设备", "跨机传输", "运行中的工作台服务与真实库", "模型与训练"])
    try:
        with tempfile.TemporaryDirectory(prefix="mcv-exchange-") as scratch:
            check_all(Path(scratch), evidence)
        evidence["temporary_directory_removed"] = not Path(scratch).exists()
        evidence["status"] = "PASS"
    except Exception as exc:
        evidence["error"] = str(exc)
        raise
    finally:
        RESULTS.write_bytes(tx.encode(evidence))
    print(f"PASS {len(evidence['checks'])} offline checks. {RESULTS}")
