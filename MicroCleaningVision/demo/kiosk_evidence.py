"""Kiosk evidence helpers. No controller, serial or motion dependency."""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import secrets
import sqlite3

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


def candidate_hardware(root, candidate):
    """Do not overwrite a pending offline import when running the local wizard."""
    capture = candidate.get("capture_id")
    if not capture:
        return hardware(root)
    if not isinstance(capture, str) or len(capture) != 24 or any(c not in "0123456789abcdef" for c in capture):
        raise ValueError("标定批次编号无效")
    return (root / "calibration" / "captures" / capture / "hardware.txt").read_text(encoding="utf8").strip()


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
    history = json.loads(path.read_bytes()) if path.exists() else []
    try:
        if not isinstance(history, list):
            raise ValueError("量测历史应为列表")
        for row in history:
            if (not all(isinstance(row[key], str) and row[key].strip() for key in
                        ("version", "hardware", "operator", "confirmed_at", "sha256"))
                    or row["scope"] != "measurement_only" or row["feeds_action_request"] is not False):
                raise ValueError("量测确认记录不完整")
            for series in ("old", "new"):
                for axis in ("x", "y"):
                    for key in ("steps_per_mm", "um_per_pixel"):
                        v = row[series][axis][key]
                        if type(v) not in (int, float) or not math.isfinite(v) or v <= 0:
                            raise ValueError("量测记录数值无效")
    except (KeyError, TypeError, OverflowError) as exc:
        raise ValueError("量测历史损坏，请检查本机记录") from exc
    return history


def approve(root, candidate, args, initial, expected_old):
    if set(args) != {"version", "operator", "confirm"} or args["confirm"] is not True:
        raise ValueError("请人工核对旧值与新值后确认")
    if not candidate or not candidate.get("version") or args["version"] != candidate["version"]:
        raise ValueError("候选已变，请重新量测")
    operator = args["operator"]
    if not isinstance(operator, str) or not 1 <= len(operator.strip()) <= 64:
        raise ValueError("请填写确认人")
    identity = candidate_hardware(root, candidate)
    if not identity or identity != candidate["hardware"] or len(identity) > 200:
        raise ValueError("请核对 hardware.txt，硬件必须与量测时一致")
    path = root / "calibration" / (candidate["version"] + ".xy-candidate.json")
    current = summarize(path)
    if current["source"] != "bench" or any(candidate[k] != v for k, v in current.items()):
        raise ValueError("只接受未变更的实拍候选，合成结果不得生效")
    history = approved(root)
    old = next((row["new"] for row in reversed(history) if row["hardware"] == identity), initial)
    if old != expected_old:
        raise ValueError("生效值已变，请重新量测并核对新旧数值")
    if any(row["version"] == args["version"] for row in history):
        raise ValueError("此版本已经确认")
    record = dict(version=args["version"], hardware=identity, sha256=current["sha256"],
                  operator=operator.strip(), confirmed_at=utc(), old=old, new=current["axes"],
                  scope="measurement_only", feeds_action_request=False)
    _write_json(path.parent / "measurement-history.json", history + [record])
    return record


def current_visit(visit, target):
    """A later focus or a new endpoint cannot inherit an earlier arrival."""
    focus = target.get("focus") or {}
    records = target.get("manual_adjustments") or []
    return bool(visit["id"] == target["id"] and records and focus.get("status") == "focused"
                and visit["attempt_id"] == focus.get("attempt_id") == records[-1].get("focus_attempt")
                and visit.get("destination") == records[-1].get("position"))


def decision(workflow, target, choice, *, early=False):
    if choice not in ("force", "skip", "respray"):
        raise ValueError("请选择跳过、强制继续或登记补喷建议")
    last = next((v for v in reversed(workflow["visits"]) if current_visit(v, target)), {})
    workflow["decisions"].append(dict(id=target["id"], choice=choice, at=utc(), early_finish=early,
                                      attempt_id=(target.get("focus") or {}).get("attempt_id"),
                                      visit_id=last.get("visit_id"), feeds_action_request=False))


def finish_decisions(workflow, targets):
    for target in targets:
        key = target["id"]
        if not target["included"]:
            continue
        last = next((v for v in reversed(workflow["visits"]) if current_visit(v, target)), {})
        if last.get("result", {}).get("decision") == "pass":
            continue
        if not any(d["id"] == key and d["visit_id"] == last.get("visit_id")
                   and d.get("attempt_id") == (target.get("focus") or {}).get("attempt_id")
                   and d["choice"] in ("skip", "force") for d in workflow["decisions"]):
            decision(workflow, target, "skip", early=True)


def _reference(folder, attempt, shape, settings, destination):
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
            or meta.get("destination") != destination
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
    destination = {k: visit["destination"][k] for k in
                   ("x_steps", "y_steps", "z_steps", "reference_epoch")}
    gold, roi, operator = _reference(folder, attempt, before.shape, settings, destination)
    h, w = before.shape
    roi = roi if roi is not None else [0, 0, w, h]
    original = original_frame(db, visit["ledger_id"])
    row = record_round(db, run_id=visit["ledger_id"], capture_id=visit["visit_id"],
                       before=original if original is not None else before, after=after,
                       gold=gold, targets={key: roi}, comparable=gold is not None,
                       acquisition=dict(destination=destination, settings=settings, attempt_id=attempt),
                       evidence="synthetic" if mode == "mock" else "unverified")
    visit.update(sha256=row["sha256"], round=row["round"], settings=settings,
                 registered_by=operator, result=row["results"][0], recorded_utc=row["recorded_utc"])


def verify_report_records(root, report):
    """Attach only records that can be matched to the saved attempt and pixels."""
    from microcleaning.vision.recheck_ledger import read_ledger

    warnings = report.setdefault("warnings", [])
    entries = [(target["id"], target.get("focus")) for target in report["targets"]]
    origin = report.get("scan_focus")
    if origin:
        entries.append(("@scan", origin))
    for target_id, focus in entries:
        if not focus or not focus.get("attempt_id"):
            continue
        attempt = focus["attempt_id"]
        try:
            if (not isinstance(attempt, str) or len(attempt) != 24 or not attempt.isalnum()
                    or focus.get("record") != f"focus/{attempt}.json"):
                raise ValueError("缺少该次对焦的原始记录")
            raw = (root / "focus" / f"{attempt}.json").read_bytes()
            if sha256(raw).hexdigest() != focus.get("record_sha256"):
                raise ValueError("对焦记录校验失败")
            record = json.loads(raw)
            if (record["target_id"] != target_id
                    or any(record.get(k) != focus.get(k) for k in
                           ("attempt_id", "status", "z_focus_um", "xy_target_steps", "samples"))):
                raise ValueError("对焦记录与目标不一致")
            if origin:
                if (record.get("z_steps") != focus.get("z_steps")
                        or focus.get("Z_focus") != record.get("z_focus_um")):
                    raise ValueError("对焦高度与原始记录不一致")
                if target_id == "@scan":
                    if (record.get("reference_epoch") != focus.get("reference_epoch")
                            or focus.get("z_steps") != report["scan"].get("fixed_z_steps")):
                        raise ValueError("扫描高度与起点不一致")
                elif (record.get("scan_focus_id") != origin["attempt_id"]
                      or focus.get("scan_focus_id") != origin["attempt_id"]):
                    raise ValueError("目标定位与起点对焦批次不一致")
            focus["result"] = record
        except (OSError, ValueError, KeyError, TypeError) as exc:
            focus["record_error"] = str(exc)
            label = "扫描起点" if target_id == "@scan" else target_id
            warnings.append(f"{label} 对焦证据缺失或已变更")

    ledgers = {}
    for visit in report["recheck"].get("visits", []):
        try:
            if not visit.get("sha256"):
                # The arrival receipt is committed before capture starts.
                raise ValueError("未取得完整的复检记录")
            ledger_id = visit["ledger_id"]
            if ledger_id not in ledgers:
                ledgers[ledger_id] = read_ledger(root / "recheck.db", ledger_id)
            row = ledgers[ledger_id][visit["round"] - 1]
            destination = {k: visit["destination"][k] for k in
                           ("x_steps", "y_steps", "z_steps", "reference_epoch")}
            acquisition = dict(destination=destination, settings=visit["settings"],
                               attempt_id=visit["attempt_id"])
            if (row["run_id"] != ledger_id or row["round"] != visit["round"]
                    or row["sha256"] != visit["sha256"] or row["capture_id"] != visit["visit_id"]
                    or row.get("acquisition") != acquisition or list(row["targets"]) != [visit["id"]]
                    or row["recorded_utc"] != visit["recorded_utc"]
                    or row["results"] != [visit["result"]]):
                raise ValueError("复检记录与已存结果不一致")
        except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            # Keep the receipt, decision, ledger pointer and original result digest.
            raw = json.dumps(visit.get("result"), sort_keys=True).encode()
            visit.setdefault("unverified_result_sha256", sha256(raw).hexdigest())
            reason = "ledger_unavailable" if visit.get("sha256") else (
                "motion_interrupted" if not visit.get("arrived") else
                "capture_failed" if visit.get("error") else "interrupted")
            visit.update(record_error=str(exc), result=dict(decision="review", removal_rate=None,
                         gold_passed=None, reasons=[reason]))
            warnings.append(f"{visit['id']} 第 {visit.get('round', '?')} 轮账本缺失或无法复算"
                            if visit.get("sha256") else f"{visit['id']} 复检未完成")
