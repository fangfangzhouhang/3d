"""Read registered no-pump observation frames on demand, never operate a camera."""
from __future__ import annotations

import base64
from contextlib import closing
from copy import deepcopy
from pathlib import Path
import re
import sqlite3

from microcleaning.vision import recheck_ledger as ledger


def _visit(bridge, visit_id):
    # Make a short snapshot. Neither image I/O nor encoding may hold the STOP lock.
    with bridge.lock:
        workflow = bridge.state.get("workflow") or {}
        run = workflow.get("run_id")
        visits = [v for v in workflow.get("visits", []) if v.get("visit_id") == visit_id]
        if len(visits) != 1 or not re.fullmatch("[a-f0-9]{24}", run or ""):
            raise ValueError("本轮没有这次回位记录")
        visit = visits[0]
        attempt = visit.get("attempt_id")
        if (not re.fullmatch("[a-f0-9]{24}", attempt or "")
                or visit.get("ledger_id") != f"{run}-{attempt}"
                or bridge.mode not in ("real", "mock") or visit.get("source") != bridge.mode
                or visit.get("arrived") is not True or visit.get("pump_connected") is not False
                or type(visit.get("round")) is not int or visit["round"] < 1
                or not visit.get("sha256") or visit.get("record_error") or visit.get("error")
                or visit.get("unverified_result_sha256")):
            raise ValueError("本次回位缺少可核对的无泵观察记录")
        return bridge.session, run, deepcopy(visit)


def _preview(frame):
    if frame is None:
        return None
    import cv2
    import numpy as np

    pixels = np.frombuffer(b"".join(frame), dtype=np.uint8).reshape(len(frame), -1)
    height, width = pixels.shape
    scale = min(1.0, 1280 / width, 960 / height)
    if scale < 1:
        size = (max(1, round(width * scale)), max(1, round(height * scale)))
        pixels = cv2.resize(pixels, size, interpolation=cv2.INTER_AREA)
    ok, png = cv2.imencode(".png", pixels)
    if not ok:
        raise ValueError("预览图编码失败")
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


def _frames(root, visit):
    path = Path(root).resolve() / "recheck.db"
    if not path.is_file() or path.resolve() != path or path.is_symlink():
        raise ValueError("复检账本不可用")
    # The lookup key belongs to the bridge, never to the HTTP caller. Validate
    # the history chain and all requested image hashes in one read transaction.
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=.5)) as db:
        db.execute("BEGIN")
        row = ledger._history(db, visit["ledger_id"])[visit["round"] - 1]
        dest = {k: visit["destination"][k] for k in ("x_steps", "y_steps", "z_steps", "reference_epoch")}
        expected = dict(destination=dest, settings=visit["settings"], attempt_id=visit["attempt_id"])
        if (row["sha256"] != visit["sha256"] or row["capture_id"] != visit["visit_id"]
                or row["acquisition"] != expected or row["recorded_utc"] != visit["recorded_utc"]
                or list(row["targets"]) != [visit["id"]] or row["results"] != [visit["result"]]
                or row["physical_effect_verified"] is not False
                or row["evidence"] != ("synthetic" if visit["source"] == "mock" else "unverified")):
            raise ValueError("复检账本与本次回位记录不一致")
        before, after, gold = (ledger._frame(db, row[k + "_sha256"]) for k in ("before", "after", "gold"))
    if not before or not after or (len(before), len(before[0])) != (len(after), len(after[0])):
        raise ValueError("两帧不完整或尺寸不一致")
    if not row["comparable"] or not gold or (len(gold), len(gold[0])) != (len(before), len(before[0])):
        gold = None
    return dict(before=_preview(before), after=_preview(after), gold=_preview(gold),
                evidence=row["evidence"], round=row["round"])


def read_preview(bridge, visit_id):
    """Only an authenticated request for a registered visit may use this function."""
    if not isinstance(visit_id, str) or not re.fullmatch("[a-f0-9]{24}", visit_id):
        raise ValueError("复检记录编号无效")
    try:
        snapshot = _visit(bridge, visit_id)
        _, run_id, visit = snapshot
        images = _frames(bridge.root, visit)
        if _visit(bridge, visit_id) != snapshot:
            raise ValueError("复检记录已切换，请重新打开")
        return dict(run_id=run_id, visit_id=visit_id, target_id=visit["id"], **images)
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
        raise ValueError("未找到可核验的复检图像，请核对本轮记录") from exc
