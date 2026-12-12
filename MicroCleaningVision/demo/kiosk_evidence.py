"""Kiosk evidence helpers. No controller, serial or motion dependency."""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import secrets

from demo.capture_store import _write_json


def utc():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def align(root, run):
    from demo.stitch_alignment import rebuild

    manifest = root / "scans" / run / "scan_manifest.json"
    review = root / "analysis" / run
    if review.exists():
        result = json.loads((review / "alignment.json").read_bytes())
    else:
        result = rebuild(manifest, review)
    if (result["source_manifest_sha256"] != digest(manifest)
            or result["for_positioning"] is not False or not (review / "preview.png").is_file()):
        raise ValueError("复查图与本次扫描不一致，请保留原图")
    weak = sorted({str(edge.get("reason")) for edge in result["edges"] if not edge["accepted"]})
    return dict(for_positioning=False, success=result["alignment_succeeded"],
                source_manifest_sha256=result["source_manifest_sha256"],
                success_rate=result["success_rate"], reason=result["fallback_reason"],
                rejected=weak, preview=f"/api/analysis/{run}/preview.png")


def hardware(root):
    path = root / "calibration" / "inbox" / "hardware.txt"
    return path.read_text(encoding="utf8").strip() if path.is_file() else ""


def summarize(path):
    from microcleaning.vision.xy_calibration import load_candidate

    candidate = load_candidate(path)
    axes = {}
    for name in ("x", "y"):
        values = asdict(getattr(candidate, name))
        axes[name] = {key: values[key] for key in
                      ("steps_per_mm", "um_per_pixel", "direction", "steps_cv", "pitch_cv")}
    return dict(source=candidate.source, method=candidate.method, ruler_id=candidate.ruler_id,
                sha256=digest(path), axes=axes)


def measure(root):
    from scripts.xy_auto_calibration import measure_file

    folder = root / "calibration"
    batch = folder / "inbox" / "batch.json"
    if not batch.is_file():
        raise ValueError("未找到 calibration/inbox/batch.json，请先导入两轴的原图与步数")
    identity = hardware(root)
    version = secrets.token_hex(12)
    path = folder / (version + ".xy-candidate.json")
    measure_file(batch, path)
    summary = dict(**summarize(path), version=version, hardware=identity, measured_at=utc())
    _write_json(folder / "latest.json", summary)
    return summary


def approved(root):
    path = root / "calibration" / "measurement-history.json"
    return json.loads(path.read_bytes()) if path.exists() else []


def approve(root, candidate, args, initial):
    if set(args) != {"version", "operator", "confirm"} or args["confirm"] is not True:
        raise ValueError("请人工核对旧值与新值后确认")
    if not candidate or not candidate.get("version") or args["version"] != candidate["version"]:
        raise ValueError("候选已变，请重新量测")
    operator = args["operator"]
    if not isinstance(operator, str) or not 1 <= len(operator.strip()) <= 64:
        raise ValueError("请填写确认人")
    identity = hardware(root)
    if not identity or identity != candidate["hardware"] or len(identity) > 200:
        raise ValueError("请核对 hardware.txt，硬件必须与量测时一致")
    path = root / "calibration" / (candidate["version"] + ".xy-candidate.json")
    current = summarize(path)
    if current["source"] != "bench" or any(candidate[k] != v for k, v in current.items()):
        raise ValueError("只接受未变更的实拍候选，合成结果不得生效")
    history = approved(root)
    old = next((row["new"] for row in reversed(history) if row["hardware"] == identity), initial)
    if any(row["version"] == args["version"] for row in history):
        raise ValueError("此版本已经确认")
    record = dict(version=args["version"], hardware=identity, sha256=current["sha256"],
                  operator=operator.strip(), confirmed_at=utc(), old=old, new=current["axes"],
                  scope="measurement_only", feeds_action_request=False)
    _write_json(path.parent / "measurement-history.json", history + [record])
    return record


def decision(workflow, key, choice, *, early=False):
    if choice not in ("force", "skip", "respray"):
        raise ValueError("请选择跳过、强制继续或登记补喷建议")
    last = next((v for v in reversed(workflow["visits"]) if v["id"] == key), {})
    workflow["decisions"].append(dict(id=key, choice=choice, at=utc(), early_finish=early,
                                      visit_id=last.get("visit_id"), feeds_action_request=False))


def finish_decisions(workflow, targets):
    for target in targets:
        key = target["id"]
        if not target["included"]:
            continue
        last = next((v for v in reversed(workflow["visits"]) if v["id"] == key), {})
        if last.get("result", {}).get("decision") == "pass":
            continue
        if not any(d["id"] == key and d["visit_id"] == last.get("visit_id")
                   and d["choice"] in ("skip", "force") for d in workflow["decisions"]):
            decision(workflow, key, "skip", early=True)


def _reference(folder, attempt, shape, settings):
    """The operator must independently establish registration for this fixed ROI."""
    import numpy as np
    import cv2

    path = folder / "reference.json"
    if not path.exists():
        return None, None, None
    meta = json.loads(path.read_bytes())
    data = (folder / "gold.png").read_bytes()
    gold = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
    if (gold is None or gold.shape != shape or gold.dtype != np.uint8 or
            meta.get("sha256") != sha256(data).hexdigest() or meta.get("attempt_id") != attempt
            or meta.get("settings") != settings or meta.get("registered") is not True
            or not isinstance(meta.get("operator"), str) or not meta["operator"].strip()):
        raise ValueError("金标准、同位确认或成像参数不匹配")
    return gold, meta["roi_xywh"], meta["operator"]


def inspect_frames(root, mode, visit, capture, light):
    """Two separate captures around a no-pump observation, fixed per focus attempt."""
    from demo.workflow_focus import _grayscale
    from microcleaning.vision.recheck_ledger import record_round, original_frame

    key, attempt = visit["id"], visit["attempt_id"]
    db = root / "recheck.db"
    before, settings = capture()
    before = _grayscale(before).copy()
    after, end = capture()
    after = _grayscale(after)
    if settings != end or light() != settings["light"]:
        raise ValueError("曝光、增益或照明发生变化")
    folder = root / "recheck-input" / attempt
    gold, roi, operator = _reference(folder, attempt, before.shape, settings)
    h, w = before.shape
    roi = roi if roi is not None else [0, 0, w, h]
    original = original_frame(db, visit["ledger_id"])
    row = record_round(db, run_id=visit["ledger_id"], capture_id=visit["visit_id"],
                       before=original if original is not None else before, after=after,
                       gold=gold, targets={key: roi}, comparable=gold is not None,
                       evidence="synthetic" if mode == "mock" else "unverified")
    visit.update(sha256=row["sha256"], round=row["round"], settings=settings,
                 registered_by=operator, result=row["results"][0], recorded_utc=row["recorded_utc"])
