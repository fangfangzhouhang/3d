"""Manifest v2 <-> SQLite bidirectional import & export.

Follows design doc §4 field mapping table:
- exposure_ms (CSV) <-> exposure_us (DB): import ×1000, export ÷1000
- human_verified / test_ground_truth_allowed: True/False <-> 1/0
- scale_um_per_px: linked via calibrations.calibration_id (matches/creates version)
- state: parameterized mapping between dataset_spec_v2 enums and DDL CHECK enums
- z_focus: parameterized unit ('mm' default -> z_focus_mm, plus z_focus_steps)
- Idempotent import: re-importing the same manifest produces zero duplicate rows
- Strict row validation: bad rows are collected with 1-based line number + reason
"""
from __future__ import annotations

import csv
import math
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from PIL import Image

from .schema import DEFAULT_CALIBRATION, DEFAULT_DB_PATH, connect_db, file_sha256

MANIFEST_V2_COLUMNS: tuple[str, ...] = (
    "filename",
    "part_id",
    "design_id",
    "batch_id",
    "state",
    "role",
    "width",
    "height",
    "stage_x_mm",
    "stage_y_mm",
    "z_focus",
    "focus_score",
    "exposure_ms",
    "gain",
    "scale_um_per_px",
    "split",
    "split_role",
    "annotation_status",
    "human_verified",
    "test_ground_truth_allowed",
    "paired_id",
    "notes",
)

# Parameterized state mapping (design doc §7 item 5: tentative DDL values vs dataset_spec_v2)
DEFAULT_MANIFEST_TO_DB_STATE: dict[str, str] = {
    "pre": "undeveloped",
    "partial": "partial",
    "clean": "qualified",
    "over": "overdeveloped",
    "undeveloped": "undeveloped",
    "qualified": "qualified",
    "overdeveloped": "overdeveloped",
}

DEFAULT_DB_TO_MANIFEST_STATE: dict[str, str] = {
    "undeveloped": "pre",
    "partial": "partial",
    "qualified": "clean",
    "overdeveloped": "over",
}

VALID_DB_STATES = {"undeveloped", "partial", "qualified", "overdeveloped"}
VALID_ROLES = {"pre", "golden", "post", "context"}
VALID_SPLITS = {"train", "val", "test"}
VALID_ANNOTATION_STATUS = {"none", "draft", "reviewed", "final"}


@dataclass(frozen=True)
class ManifestRowError:
    """Structured error for an invalid manifest row."""
    line: int
    filename: str
    field: str
    reason: str

    def format(self) -> str:
        return f"行 {self.line} ({self.filename or '<empty>'}) [{self.field}]: {self.reason}"


class ManifestImportError(ValueError):
    """Raised when one or more rows in manifest_v2.csv fail validation."""
    def __init__(self, errors: list[ManifestRowError]):
        self.errors = errors
        summary = "; ".join(e.format() for e in errors)
        super().__init__(f"manifest 校验失败（共 {len(errors)} 处错误）: {summary}")


def _parse_bool(value: str, field: str) -> bool:
    low = str(value).strip().lower()
    if low in ("true", "1"):
        return True
    if low in ("false", "0"):
        return False
    raise ValueError(f"期望布尔值 true/false，实际为 {value!r}")


def _parse_int(value: str, field: str, *, positive: bool = False) -> int:
    raw = str(value).strip()
    try:
        parsed = int(raw)
    except ValueError:
        raise ValueError(f"期望整数，实际为 {value!r}") from None
    if positive and parsed <= 0:
        raise ValueError(f"必须为正整数，实际为 {parsed}")
    return parsed


def _parse_float(value: str, field: str, *, positive: bool = False, non_negative: bool = False) -> float:
    raw = str(value).strip()
    try:
        parsed = float(raw)
    except ValueError:
        raise ValueError(f"期望浮点数，实际为 {value!r}") from None
    if not math.isfinite(parsed):
        raise ValueError(f"必须为有限数值，实际为 {value!r}")
    if positive and parsed <= 0:
        raise ValueError(f"必须 > 0，实际为 {parsed}")
    if non_negative and parsed < 0:
        raise ValueError(f"必须 >= 0，实际为 {parsed}")
    return parsed


def _parse_optional_float(value: str | None, field: str) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    return _parse_float(value, field)


def _parse_gain(value: str | None) -> int | float | None:
    if value is None or str(value).strip() == "":
        return None
    f = _parse_float(value, "gain", non_negative=True)
    if f.is_integer():
        return int(f)
    return f


def _resolve_image_path(dataset_root: Path, filename: str, role: str, raw_subdir: str) -> tuple[str, Path]:
    """Resolve relative path and disk path for an image."""
    candidates = [f"{raw_subdir}/{filename}"]
    if role == "golden":
        candidates.append(f"golden/{filename}")
    for rel in candidates:
        full = dataset_root / rel
        if full.exists():
            return rel, full
    default_rel = candidates[0]
    return default_rel, dataset_root / default_rel


def _compute_group_keys(rows_parsed: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """Group rows by (part_id + paired_id relationship) using Union-Find."""
    n = len(rows_parsed)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    by_part_filename: dict[tuple[str, str], int] = {}
    by_part_paired: dict[tuple[str, str], list[int]] = {}
    for idx, r in enumerate(rows_parsed):
        by_part_filename[(r["part_id"], r["filename"])] = idx
        if r["paired_id"]:
            by_part_paired.setdefault((r["part_id"], r["paired_id"]), []).append(idx)

    for idx, r in enumerate(rows_parsed):
        pid = r["paired_id"]
        if not pid:
            continue
        target = by_part_filename.get((r["part_id"], pid))
        if target is not None:
            union(idx, target)
        else:
            peers = by_part_paired.get((r["part_id"], pid), [])
            if peers:
                union(idx, peers[0])

    keys = []
    for idx, r in enumerate(rows_parsed):
        root = find(idx)
        keys.append((r["part_id"], f"group_root_{root}"))
    return keys


def _get_or_create_calibration(
    conn: sqlite3.Connection,
    scale_um_per_px: float,
    *,
    basis_note: str | None = None,
) -> dict[str, Any]:
    """Match an existing calibration by scale_um_per_px, or insert a new version."""
    rows = conn.execute(
        "SELECT * FROM calibrations ORDER BY is_current DESC, calibration_id DESC"
    ).fetchall()
    for row in rows:
        if math.isclose(float(row["scale_um_per_px"]), scale_um_per_px, rel_tol=0.0, abs_tol=1e-9):
            return dict(row)

    # New calibration version observed in manifest; append without modifying old rows
    conn.execute("UPDATE calibrations SET is_current = 0 WHERE is_current = 1")
    cal = dict(DEFAULT_CALIBRATION)
    basis = basis_note or f"从 manifest_v2.csv 导入自动建版（scale_um_per_px={scale_um_per_px}）"
    cur = conn.execute(
        """
        INSERT INTO calibrations (
            calibrated_at, basis, camera_model,
            sensor_width_px, sensor_height_px, scale_um_per_px,
            magnification, xy_steps_per_mm, z_pulses_per_mm,
            z_pulses_per_rev, z_lead_mm, z_soft_min_pulses,
            z_soft_max_pulses, default_exposure_us, default_gain,
            is_current, notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
        """,
        (
            datetime.now(timezone.utc).isoformat(),
            basis,
            cal["camera_model"],
            cal["sensor_width_px"],
            cal["sensor_height_px"],
            scale_um_per_px,
            cal["magnification"],
            cal["xy_steps_per_mm"],
            cal["z_pulses_per_mm"],
            cal["z_pulses_per_rev"],
            cal["z_lead_mm"],
            cal["z_soft_min_pulses"],
            cal["z_soft_max_pulses"],
            cal["default_exposure_us"],
            cal["default_gain"],
            "manifest 导入新增标定版本",
        ),
    )
    row = conn.execute(
        "SELECT * FROM calibrations WHERE calibration_id = ?", (cur.lastrowid,)
    ).fetchone()
    return dict(row)


def import_manifest(
    db_path: str | Path = DEFAULT_DB_PATH,
    manifest_path: str | Path = "",
    *,
    dataset_root: str | Path | None = None,
    raw_subdir: str = "raw",
    verify_image_files: bool = True,
    compute_sha256: bool = False,
    state_map: Mapping[str, str] | None = DEFAULT_MANIFEST_TO_DB_STATE,
    z_focus_unit: str = "mm",
) -> dict[str, int]:
    """Validate and idempotently import manifest_v2.csv into SQLite.

    Args:
        db_path: SQLite database file path (created/initialized if absent).
        manifest_path: Path to manifest_v2.csv.
        dataset_root: Root directory containing raw/ (defaults to manifest_path.parent).
        raw_subdir: Subdirectory under dataset_root for raw images (default 'raw').
        verify_image_files: If True, check image file exists and matches width/height.
        compute_sha256: If True and image file exists, record SHA-256 hex digest.
        state_map: Mapping from manifest state values to DB CHECK state values.
        z_focus_unit: 'mm' (default, stores z_focus_mm + converts steps) or 'steps'.

    Raises:
        ManifestImportError: On header mismatch or any invalid row (all errors collected).
    """
    mpath = Path(manifest_path).resolve()
    if not mpath.exists():
        raise FileNotFoundError(f"manifest 文件不存在: {mpath}")
    if z_focus_unit not in ("mm", "steps"):
        raise ValueError(f"z_focus_unit 仅支持 'mm' 或 'steps'，实际为 {z_focus_unit!r}")

    root = Path(dataset_root).resolve() if dataset_root is not None else mpath.parent

    with mpath.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        raw_rows = list(reader)

    required_cols = (
        "filename", "part_id", "design_id", "batch_id", "state", "role",
        "width", "height", "exposure_ms", "scale_um_per_px",
        "human_verified", "test_ground_truth_allowed",
    )
    missing_cols = [c for c in required_cols if c not in fieldnames]
    if missing_cols:
        raise ManifestImportError([
            ManifestRowError(1, "", ",".join(missing_cols), f"manifest 缺少必需列: {missing_cols}")
        ])

    errors: list[ManifestRowError] = []
    parsed_rows: list[dict[str, Any]] = []
    seen_filenames: dict[str, int] = {}

    for i, row in enumerate(raw_rows):
        line_num = i + 2
        filename = (row.get("filename") or "").strip()

        def add_err(field: str, reason: str) -> None:
            errors.append(ManifestRowError(line_num, filename, field, reason))

        # Required string fields
        if not filename or Path(filename).name != filename or filename in (".", ".."):
            add_err("filename", f"filename 必须为非空文件名（不含路径），实际为 {filename!r}")
        elif filename in seen_filenames:
            add_err("filename", f"与第 {seen_filenames[filename]} 行 filename 重复")
        else:
            seen_filenames[filename] = line_num

        part_id = (row.get("part_id") or "").strip()
        if not part_id:
            add_err("part_id", "缺少必填字段 part_id")

        design_id = (row.get("design_id") or "").strip()
        if not design_id:
            add_err("design_id", "缺少必填字段 design_id")

        batch_id = (row.get("batch_id") or "").strip()
        if not batch_id:
            add_err("batch_id", "缺少必填字段 batch_id")

        raw_state = (row.get("state") or "").strip()
        if not raw_state:
            add_err("state", "缺少必填字段 state")
            db_state = ""
        else:
            db_state = state_map.get(raw_state, raw_state) if state_map is not None else raw_state
            if db_state not in VALID_DB_STATES:
                add_err("state", f"非法 state 值 {raw_state!r}（映射后 {db_state!r} 不在 {sorted(VALID_DB_STATES)}）")

        role = (row.get("role") or "").strip()
        if role not in VALID_ROLES:
            add_err("role", f"非法 role 值 {role!r}，允许 {sorted(VALID_ROLES)}")

        width = height = 0
        try:
            width = _parse_int(row.get("width", ""), "width", positive=True)
        except ValueError as exc:
            add_err("width", str(exc))
        try:
            height = _parse_int(row.get("height", ""), "height", positive=True)
        except ValueError as exc:
            add_err("height", str(exc))

        stage_x_mm = stage_y_mm = z_focus_val = focus_score = None
        try:
            stage_x_mm = _parse_optional_float(row.get("stage_x_mm"), "stage_x_mm")
        except ValueError as exc:
            add_err("stage_x_mm", str(exc))
        try:
            stage_y_mm = _parse_optional_float(row.get("stage_y_mm"), "stage_y_mm")
        except ValueError as exc:
            add_err("stage_y_mm", str(exc))
        try:
            z_focus_val = _parse_optional_float(row.get("z_focus"), "z_focus")
        except ValueError as exc:
            add_err("z_focus", str(exc))
        try:
            focus_score = _parse_optional_float(row.get("focus_score"), "focus_score")
        except ValueError as exc:
            add_err("focus_score", str(exc))

        exposure_us = None
        exp_raw = (row.get("exposure_ms") or "").strip()
        if not exp_raw:
            add_err("exposure_ms", "缺少必填字段 exposure_ms（images.exposure_us 为 NOT NULL）")
        else:
            try:
                exp_ms = _parse_float(exp_raw, "exposure_ms", non_negative=True)
                exposure_us = int(round(exp_ms * 1000.0))
            except ValueError as exc:
                add_err("exposure_ms", str(exc))

        gain = None
        try:
            gain = _parse_gain(row.get("gain"))
        except ValueError as exc:
            add_err("gain", str(exc))

        scale_um_per_px = None
        scale_raw = (row.get("scale_um_per_px") or "").strip()
        if not scale_raw:
            add_err("scale_um_per_px", "缺少必填字段 scale_um_per_px")
        else:
            try:
                scale_um_per_px = _parse_float(scale_raw, "scale_um_per_px", positive=True)
            except ValueError as exc:
                add_err("scale_um_per_px", str(exc))

        split = (row.get("split") or "").strip() or None
        if split is not None and split not in VALID_SPLITS:
            add_err("split", f"非法 split 值 {split!r}，允许 {sorted(VALID_SPLITS)}")

        split_role = (row.get("split_role") or "").strip() or None

        annotation_status = (row.get("annotation_status") or "").strip() or None
        if annotation_status is not None and annotation_status not in VALID_ANNOTATION_STATUS:
            add_err("annotation_status", f"非法 annotation_status 值 {annotation_status!r}")

        human_verified = False
        gt_allowed = False
        hv_ok = gt_ok = False
        try:
            human_verified = _parse_bool(row.get("human_verified", ""), "human_verified")
            hv_ok = True
        except ValueError as exc:
            add_err("human_verified", str(exc))
        try:
            gt_allowed = _parse_bool(row.get("test_ground_truth_allowed", ""), "test_ground_truth_allowed")
            gt_ok = True
        except ValueError as exc:
            add_err("test_ground_truth_allowed", str(exc))

        if hv_ok and gt_ok and gt_allowed and not human_verified:
            add_err("test_ground_truth_allowed", "未人工核验（human_verified=False）不许标记 test_ground_truth_allowed=True")

        paired_id = (row.get("paired_id") or "").strip() or None
        notes = (row.get("notes") or "").strip() or None

        rel_path, img_path = _resolve_image_path(root, filename, role, raw_subdir)
        img_sha256 = None
        if filename and verify_image_files:
            if not img_path.exists():
                add_err("filename", f"图像文件不存在: {img_path}")
            else:
                try:
                    with Image.open(img_path) as im:
                        actual_w, actual_h = im.size
                    if width > 0 and height > 0 and (actual_w, actual_h) != (width, height):
                        add_err("width/height", f"登记尺寸 ({width}x{height}) 与实际图片尺寸 ({actual_w}x{actual_h}) 不符")
                    elif compute_sha256:
                        img_sha256 = file_sha256(img_path)
                except Exception as exc:
                    add_err("filename", f"无法读取图像文件 {img_path}: {exc}")
        elif filename and compute_sha256 and img_path.exists():
            img_sha256 = file_sha256(img_path)

        parsed_rows.append({
            "line": line_num,
            "filename": filename,
            "rel_path": rel_path,
            "part_id": part_id,
            "design_id": design_id,
            "batch_id": batch_id,
            "state": db_state,
            "role": role,
            "width": width,
            "height": height,
            "stage_x_mm": stage_x_mm,
            "stage_y_mm": stage_y_mm,
            "z_focus_val": z_focus_val,
            "focus_score": focus_score,
            "exposure_us": exposure_us,
            "gain": gain,
            "scale_um_per_px": scale_um_per_px,
            "split": split,
            "split_role": split_role,
            "annotation_status": annotation_status,
            "human_verified": 1 if human_verified else 0,
            "test_ground_truth_allowed": 1 if gt_allowed else 0,
            "paired_id": paired_id,
            "sha256": img_sha256,
            "notes": notes,
        })

    # Verify part_id -> (design_id, batch_id) consistency within manifest
    part_meta: dict[str, tuple[str, str, int]] = {}
    for r in parsed_rows:
        pid = r["part_id"]
        if not pid:
            continue
        prev = part_meta.get(pid)
        if prev is None:
            part_meta[pid] = (r["design_id"], r["batch_id"], r["line"])
        elif (r["design_id"], r["batch_id"]) != prev[:2]:
            errors.append(ManifestRowError(
                r["line"], r["filename"], "part_id",
                f"同一 part_id={pid!r} 的 design_id/batch_id 与第 {prev[2]} 行不一致",
            ))

    if errors:
        raise ManifestImportError(errors)

    group_keys = _compute_group_keys(parsed_rows)
    grouped_indices: dict[tuple[str, str], list[int]] = {}
    for idx, gkey in enumerate(group_keys):
        grouped_indices.setdefault(gkey, []).append(idx)

    conn = connect_db(db_path)
    counts = {
        "rows_read": len(parsed_rows),
        "designs_inserted": 0,
        "parts_inserted": 0,
        "calibrations_inserted": 0,
        "sample_groups_inserted": 0,
        "images_inserted": 0,
        "images_skipped_existing": 0,
    }
    try:
        with conn:
            cal_before = conn.execute("SELECT COUNT(*) FROM calibrations").fetchone()[0]
            cal_cache: dict[float, dict[str, Any]] = {}

            for r in parsed_rows:
                cur_d = conn.execute(
                    "INSERT OR IGNORE INTO designs (design_id) VALUES (?)",
                    (r["design_id"],),
                )
                counts["designs_inserted"] += cur_d.rowcount

                existing_part = conn.execute(
                    "SELECT design_id, batch_id FROM parts WHERE part_id = ?",
                    (r["part_id"],),
                ).fetchone()
                if existing_part is None:
                    cur_p = conn.execute(
                        "INSERT INTO parts (part_id, design_id, batch_id) VALUES (?, ?, ?)",
                        (r["part_id"], r["design_id"], r["batch_id"]),
                    )
                    counts["parts_inserted"] += cur_p.rowcount

                scale = r["scale_um_per_px"]
                if scale not in cal_cache:
                    cal_cache[scale] = _get_or_create_calibration(conn, scale)

            cal_after = conn.execute("SELECT COUNT(*) FROM calibrations").fetchone()[0]
            counts["calibrations_inserted"] = cal_after - cal_before

            for (_, _), idxs in grouped_indices.items():
                group_rows = [parsed_rows[i] for i in idxs]
                part_id = group_rows[0]["part_id"]

                # Check if any image in this group already exists in DB (idempotency & incremental pairing)
                sample_group_id: int | None = None
                for gr in group_rows:
                    existing_img = conn.execute(
                        "SELECT sample_group_id FROM images WHERE rel_path = ?",
                        (gr["rel_path"],),
                    ).fetchone()
                    if existing_img is not None:
                        sample_group_id = int(existing_img["sample_group_id"])
                        break
                if sample_group_id is None:
                    for gr in group_rows:
                        if gr["paired_id"]:
                            peer_img = conn.execute(
                                """
                                SELECT im.sample_group_id
                                FROM images im
                                JOIN sample_groups g ON g.sample_group_id = im.sample_group_id
                                WHERE g.part_id = ? AND im.filename = ?
                                LIMIT 1
                                """,
                                (part_id, gr["paired_id"]),
                            ).fetchone()
                            if peer_img is not None:
                                sample_group_id = int(peer_img["sample_group_id"])
                                break

                if sample_group_id is None:
                    is_golden = 1 if all(gr["role"] == "golden" for gr in group_rows) else 0
                    group_state = group_rows[0]["state"]
                    cur_g = conn.execute(
                        """
                        INSERT INTO sample_groups (part_id, is_golden, state)
                        VALUES (?, ?, ?)
                        """,
                        (part_id, is_golden, group_state),
                    )
                    sample_group_id = int(cur_g.lastrowid)
                    counts["sample_groups_inserted"] += 1

                for gr in group_rows:
                    existing_img = conn.execute(
                        "SELECT image_id FROM images WHERE rel_path = ?",
                        (gr["rel_path"],),
                    ).fetchone()
                    if existing_img is not None:
                        counts["images_skipped_existing"] += 1
                        continue

                    cal = cal_cache[gr["scale_um_per_px"]]
                    xy_steps_per_mm = float(cal["xy_steps_per_mm"])
                    z_pulses_per_mm = float(cal["z_pulses_per_mm"])

                    stage_x_steps = (
                        int(round(gr["stage_x_mm"] * xy_steps_per_mm))
                        if gr["stage_x_mm"] is not None else None
                    )
                    stage_y_steps = (
                        int(round(gr["stage_y_mm"] * xy_steps_per_mm))
                        if gr["stage_y_mm"] is not None else None
                    )

                    if gr["z_focus_val"] is None:
                        z_focus_mm = None
                        z_focus_steps = None
                    elif z_focus_unit == "mm":
                        z_focus_mm = gr["z_focus_val"]
                        z_focus_steps = int(round(z_focus_mm * z_pulses_per_mm))
                    else:
                        z_focus_steps = int(round(gr["z_focus_val"]))
                        z_focus_mm = z_focus_steps / z_pulses_per_mm

                    conn.execute(
                        """
                        INSERT INTO images (
                            sample_group_id, filename, rel_path, role, state,
                            width, height, stage_x_steps, stage_y_steps,
                            stage_x_mm, stage_y_mm, z_focus_steps, z_focus_mm,
                            focus_score, exposure_us, gain, calibration_id,
                            split, split_role, annotation_status,
                            human_verified, test_ground_truth_allowed,
                            paired_id, sha256, notes
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            sample_group_id,
                            gr["filename"],
                            gr["rel_path"],
                            gr["role"],
                            gr["state"],
                            gr["width"],
                            gr["height"],
                            stage_x_steps,
                            stage_y_steps,
                            gr["stage_x_mm"],
                            gr["stage_y_mm"],
                            z_focus_steps,
                            z_focus_mm,
                            gr["focus_score"],
                            gr["exposure_us"],
                            gr["gain"],
                            int(cal["calibration_id"]),
                            gr["split"],
                            gr["split_role"],
                            gr["annotation_status"],
                            gr["human_verified"],
                            gr["test_ground_truth_allowed"],
                            gr["paired_id"],
                            gr["sha256"],
                            gr["notes"],
                        ),
                    )
                    counts["images_inserted"] += 1
    finally:
        conn.close()

    return counts


def _format_num(val: Any) -> str:
    if val is None:
        return ""
    return str(val)


def export_manifest(
    db_path: str | Path = DEFAULT_DB_PATH,
    output_path: str | Path = "",
    *,
    state_map: Mapping[str, str] | None = DEFAULT_DB_TO_MANIFEST_STATE,
    z_focus_unit: str = "mm",
) -> Path:
    """Export images + linked part/design/calibration fields back to manifest_v2.csv."""
    if z_focus_unit not in ("mm", "steps"):
        raise ValueError(f"z_focus_unit 仅支持 'mm' 或 'steps'，实际为 {z_focus_unit!r}")

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    conn = connect_db(db_path)
    try:
        rows = conn.execute(
            """
            SELECT im.filename,
                   g.part_id,
                   p.design_id,
                   p.batch_id,
                   im.state,
                   im.role,
                   im.width,
                   im.height,
                   im.stage_x_mm,
                   im.stage_y_mm,
                   im.z_focus_mm,
                   im.z_focus_steps,
                   im.focus_score,
                   im.exposure_us,
                   im.gain,
                   c.scale_um_per_px,
                   im.split,
                   im.split_role,
                   im.annotation_status,
                   im.human_verified,
                   im.test_ground_truth_allowed,
                   im.paired_id,
                   im.notes
            FROM images im
            JOIN sample_groups g ON g.sample_group_id = im.sample_group_id
            JOIN parts p ON p.part_id = g.part_id
            JOIN calibrations c ON c.calibration_id = im.calibration_id
            ORDER BY im.image_id ASC
            """
        ).fetchall()
    finally:
        conn.close()

    with out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(MANIFEST_V2_COLUMNS))
        writer.writeheader()
        for row in rows:
            db_state = row["state"]
            out_state = state_map.get(db_state, db_state) if state_map is not None else db_state
            z_val = row["z_focus_mm"] if z_focus_unit == "mm" else row["z_focus_steps"]
            exposure_ms = float(row["exposure_us"]) / 1000.0
            writer.writerow({
                "filename": row["filename"],
                "part_id": row["part_id"],
                "design_id": row["design_id"],
                "batch_id": row["batch_id"],
                "state": out_state,
                "role": row["role"],
                "width": str(row["width"]),
                "height": str(row["height"]),
                "stage_x_mm": _format_num(row["stage_x_mm"]),
                "stage_y_mm": _format_num(row["stage_y_mm"]),
                "z_focus": _format_num(z_val),
                "focus_score": _format_num(row["focus_score"]),
                "exposure_ms": str(exposure_ms),
                "gain": _format_num(row["gain"]),
                "scale_um_per_px": str(row["scale_um_per_px"]),
                "split": row["split"] or "",
                "split_role": row["split_role"] or "",
                "annotation_status": row["annotation_status"] or "",
                "human_verified": "True" if row["human_verified"] else "False",
                "test_ground_truth_allowed": "True" if row["test_ground_truth_allowed"] else "False",
                "paired_id": row["paired_id"] or "",
                "notes": row["notes"] or "",
            })
    return out
