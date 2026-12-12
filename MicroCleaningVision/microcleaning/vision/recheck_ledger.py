"""Append-only, self-contained SQLite record of offline image rechecks."""
from __future__ import annotations

from contextlib import closing
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from .recheck import PASS_PERCENT, RecheckPolicy, grayscale, recheck


def _json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      allow_nan=False, separators=(",", ":"))


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _store(db, gray):
    if gray is None:
        return None
    # Bind dimensions as well as bytes. Frames use the binary PGM format.
    blob = f"P5\n{len(gray[0])} {len(gray)}\n255\n".encode() + b"".join(gray)
    key = _digest(blob)
    written = db.execute("INSERT OR IGNORE INTO images VALUES (?, ?)", (key, blob))
    if not written.rowcount:
        _frame(db, key)
    return key


def _pgm(blob):
    # Consume only the final separator after maxval. The first pixel might
    # itself be a space, a newline or '#'.
    sep = rb"(?:\s|#[^\r\n]*[\r\n])+"
    header = re.match(rb"P5" + sep + rb"(\d+)" + sep + rb"(\d+)" + sep
                      + rb"255(?:\r\n|\s)", blob)
    if not header:
        raise ValueError("expected a binary P5 grayscale image with maxval 255")
    w, h = map(int, header.groups())
    pixels = blob[header.end():]
    if min(w, h) < 1 or len(pixels) != w*h:
        raise ValueError("unexpected PGM dimensions or byte count")
    return tuple(pixels[i:i+w] for i in range(0, len(pixels), w))


def _frame(db, key):
    if key is None:
        return None
    item = db.execute("SELECT pgm FROM images WHERE sha256=?", (key,)).fetchone()
    if not item or _digest(item[0]) != key:
        raise ValueError("missing or damaged frame")
    return _pgm(item[0])


def _history(db, run_id):
    records = []
    query = """SELECT seq, capture_id, payload, sha256 FROM rounds
               WHERE run_id=? ORDER BY seq"""
    for seq, capture_id, raw, checksum in db.execute(query, (run_id,)):
        if _digest(raw.encode()) != checksum:
            raise ValueError("damaged ledger record")
        data = json.loads(raw)
        previous = records[-1]["sha256"] if records else None
        if (data["schema"] != "recheck-v1" or seq != len(records) + 1
                or data["round"] != seq or data["previous_sha256"] != previous
                or data["run_id"] != run_id or data["capture_id"] != capture_id):
            raise ValueError("broken ledger history")
        data["sha256"] = checksum
        records.append(data)
    return records


def _check_existing_images(db, records):
    keys = {event[name] for event in records
            for name in ("before_sha256", "gold_sha256", "after_sha256")}
    for key in keys:
        _frame(db, key)


def read_ledger(path, run_id):
    """Verify links and frame hashes, then reproduce every decision from pixels."""
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        records = _history(db, run_id)
        if not records:
            raise KeyError(run_id)
        for event in records:
            result = recheck(_frame(db, event["before_sha256"]),
                             _frame(db, event["after_sha256"]),
                             _frame(db, event["gold_sha256"]),
                             event["targets"], comparable=event["comparable"],
                             policy=RecheckPolicy(**event["policy"]))
            if event["results"] != result:
                raise ValueError("could not reproduce saved results")
        return records


def record_round(path, *, run_id, capture_id, before, after, gold, targets,
                 comparable=False, policy=RecheckPolicy(), resprayed_ids=(),
                 evidence="unverified", acquisition=None):
    """Measure and persist one round atomically; keep original inputs fixed.

    resprayed_ids documents caller-declared prior actions for this new capture.
    It cannot request an action. An empty sequence denotes a retake on retries.
    """
    ids = list(resprayed_ids)
    if (any(not isinstance(key, str) or not key.strip() for key in (run_id, capture_id))
            or evidence not in ("synthetic", "unverified") or type(comparable) is not bool
            or isinstance(resprayed_ids, str) or len(set(ids)) != len(ids)):
        raise ValueError("invalid run metadata")
    before, after, gold = map(grayscale, (before, after, gold))
    outcome = recheck(before, after, gold, targets, comparable=comparable, policy=policy)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS images (sha256 TEXT PRIMARY KEY, pgm BLOB NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS rounds (
            run_id TEXT, seq INTEGER, capture_id TEXT, payload TEXT, sha256 TEXT,
            PRIMARY KEY(run_id, seq), UNIQUE(run_id, capture_id))""")
        history = _history(db, run_id)
        _check_existing_images(db, history)
        prior = history[-1] if history else None
        if any(row["capture_id"] == capture_id for row in history):
            raise ValueError("capture ID reused")
        allowed = prior["respray_ids"] if prior else []
        if not set(ids).issubset(allowed):
            raise ValueError("unexpected respray ID")
        frozen = dict(before_sha256=_store(db, before), gold_sha256=_store(db, gold),
                      evidence=evidence, policy=asdict(policy),
                      targets={row["target_id"]: row["roi_xywh"] for row in outcome})
        if prior and prior.get("acquisition") != acquisition:
            raise ValueError("微调位置或成像参数与首轮不同，无法复用前图")
        if acquisition is not None:
            frozen["acquisition"] = acquisition
        if prior and any(value != prior[k] for k, value in frozen.items()):
            raise ValueError("original image, gold, regions, evidence and policy are frozen")
        after_sha256 = _store(db, after)
        if after_sha256 and any(row["after_sha256"] == after_sha256 for row in history):
            raise ValueError("after image reused: a fresh capture is required")
        data = dict(schema="recheck-v1", run_id=run_id, capture_id=capture_id,
                    round=len(history)+1, previous_sha256=prior["sha256"] if prior else None,
                    recorded_utc=datetime.now(timezone.utc).isoformat(), **frozen,
                    physical_effect_verified=False, after_sha256=after_sha256,
                    comparable=comparable, threshold_percent=PASS_PERCENT, resprayed_ids=sorted(ids),
                    respray_ids=[r["target_id"] for r in outcome if r["decision"] == "respray_then_recheck"],
                    results=outcome)
        raw = _json(data)
        data["sha256"] = _digest(raw.encode())
        db.execute("INSERT INTO rounds VALUES (?, ?, ?, ?, ?)",
                   (run_id, data["round"], capture_id, raw, data["sha256"]))
        return data


def main(argv=None):
    """Read local PGM files relative to the JSON input, or replay a run."""
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    save = commands.add_parser("record")
    save.add_argument("manifest", type=Path)
    save.add_argument("ledger", type=Path)
    read = commands.add_parser("read")
    read.add_argument("ledger", type=Path)
    read.add_argument("run_id")
    args = parser.parse_args(argv)
    try:
        if args.action == "record":
            inputs = json.loads(args.manifest.read_text(encoding="utf-8"))
            for field in ("before", "after", "gold"):
                if inputs[field] is not None:
                    inputs[field] = _pgm((args.manifest.parent / inputs[field]).read_bytes())
            inputs["policy"] = RecheckPolicy(**inputs.get("policy", {}))
            result = record_round(args.ledger, **inputs)
        else:
            result = read_ledger(args.ledger, args.run_id)
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))
    print(_json(result))


if __name__ == "__main__":
    main()


def original_frame(path, run_id):
    """Read the verified baseline for a retake without replacing its pixels."""
    if not Path(path).exists():
        return None
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        records = _history(db, run_id)
        return _frame(db, records[0]["before_sha256"]) if records else None
