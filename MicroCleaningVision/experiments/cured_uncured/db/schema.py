"""SQLite schema definition and initialization (design v1, 14 tables).

Implements all 14 tables, CHECK constraints, indexes, single-current
calibration guard, calibration immutability, and append-only rechecks
using only Python's standard library sqlite3.
"""
from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Tentative default DB path (parameterized everywhere; never hardcoded in tests)
DEFAULT_DB_PATH = Path(r"D:\ArkData\mcv-datasets\cured_uncured_v1\mcv.db")

# Tentative Batch-0 calibration values from design doc §2.2.1 & §6
DEFAULT_CALIBRATION: dict[str, Any] = {
    "calibrated_at": "2026-11-27T00:00:00+08:00",
    "basis": (
        "测微尺实测（2026-11-24）：0.2854 µm/px（每格 350.4px）；"
        "拨码实测（2026-11-27）：Z 1000 脉冲/mm（5000 脉冲/圈，导程 5mm）；"
        "XY 320 步/mm；软限位 [0, 20000]；预览定版曝光 200000µs，增益 4"
    ),
    "camera_model": "MV-SUA630M",
    "sensor_width_px": 3088,
    "sensor_height_px": 2064,
    "scale_um_per_px": 0.2854,
    "magnification": 8.41,
    "xy_steps_per_mm": 320.0,
    "z_pulses_per_mm": 1000.0,
    "z_pulses_per_rev": 5000,
    "z_lead_mm": 5.0,
    "z_soft_min_pulses": 0,
    "z_soft_max_pulses": 20000,
    "default_exposure_us": 200000,
    "default_gain": 4,
    "notes": "第 0 批默认预置标定（暂定值，可经 add_calibration 追加新版本）",
}

TABLE_NAMES = (
    "schema_meta",
    "calibrations",
    "designs",
    "parts",
    "golden_sets",
    "golden_set_members",
    "sample_groups",
    "images",
    "annotations",
    "instances",
    "spray_runs",
    "spray_records",
    "rechecks",
    "motion_ledger",
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS calibrations (
    calibration_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    calibrated_at       TEXT NOT NULL,
    basis               TEXT NOT NULL,
    camera_model        TEXT NOT NULL DEFAULT 'MV-SUA630M',
    sensor_width_px     INTEGER NOT NULL DEFAULT 3088,
    sensor_height_px    INTEGER NOT NULL DEFAULT 2064,
    scale_um_per_px     REAL NOT NULL CHECK (scale_um_per_px > 0),
    magnification       REAL,
    xy_steps_per_mm     REAL NOT NULL DEFAULT 320,
    z_pulses_per_mm     REAL NOT NULL DEFAULT 1000,
    z_pulses_per_rev    INTEGER NOT NULL DEFAULT 5000,
    z_lead_mm           REAL NOT NULL DEFAULT 5,
    z_soft_min_pulses   INTEGER NOT NULL DEFAULT 0,
    z_soft_max_pulses   INTEGER NOT NULL DEFAULT 20000,
    default_exposure_us INTEGER,
    default_gain        INTEGER,
    is_current          INTEGER NOT NULL DEFAULT 0 CHECK (is_current IN (0, 1)),
    notes               TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_calibrations_one_current
    ON calibrations(is_current) WHERE is_current = 1;

CREATE TRIGGER IF NOT EXISTS trg_calibrations_immutable
BEFORE UPDATE ON calibrations
FOR EACH ROW
WHEN (
    OLD.calibration_id IS NOT NEW.calibration_id
    OR OLD.calibrated_at IS NOT NEW.calibrated_at
    OR OLD.basis IS NOT NEW.basis
    OR OLD.camera_model IS NOT NEW.camera_model
    OR OLD.sensor_width_px IS NOT NEW.sensor_width_px
    OR OLD.sensor_height_px IS NOT NEW.sensor_height_px
    OR OLD.scale_um_per_px IS NOT NEW.scale_um_per_px
    OR OLD.magnification IS NOT NEW.magnification
    OR OLD.xy_steps_per_mm IS NOT NEW.xy_steps_per_mm
    OR OLD.z_pulses_per_mm IS NOT NEW.z_pulses_per_mm
    OR OLD.z_pulses_per_rev IS NOT NEW.z_pulses_per_rev
    OR OLD.z_lead_mm IS NOT NEW.z_lead_mm
    OR OLD.z_soft_min_pulses IS NOT NEW.z_soft_min_pulses
    OR OLD.z_soft_max_pulses IS NOT NEW.z_soft_max_pulses
    OR OLD.default_exposure_us IS NOT NEW.default_exposure_us
    OR OLD.default_gain IS NOT NEW.default_gain
    OR OLD.notes IS NOT NEW.notes
    OR NEW.is_current NOT IN (0, 1)
)
BEGIN
    SELECT RAISE(ABORT, 'calibrations rows are immutable; insert a new calibration row instead');
END;

CREATE TRIGGER IF NOT EXISTS trg_calibrations_no_delete
BEFORE DELETE ON calibrations
FOR EACH ROW
BEGIN
    SELECT RAISE(ABORT, 'calibrations rows cannot be deleted');
END;

CREATE TABLE IF NOT EXISTS designs (
    design_id    TEXT PRIMARY KEY,
    name         TEXT,
    drawing_path TEXT,
    notes        TEXT
);

CREATE TABLE IF NOT EXISTS parts (
    part_id    TEXT PRIMARY KEY,
    design_id  TEXT NOT NULL REFERENCES designs(design_id),
    batch_id   TEXT NOT NULL,
    material   TEXT,
    printed_at TEXT,
    notes      TEXT
);
CREATE INDEX IF NOT EXISTS idx_parts_batch ON parts(batch_id);

CREATE TABLE IF NOT EXISTS golden_sets (
    golden_set_id INTEGER PRIMARY KEY AUTOINCREMENT,
    design_id     TEXT NOT NULL REFERENCES designs(design_id),
    confirmed_at  TEXT NOT NULL,
    confirmed_by  TEXT NOT NULL,
    criteria      TEXT NOT NULL,
    notes         TEXT
);

CREATE TABLE IF NOT EXISTS golden_set_members (
    golden_set_id INTEGER NOT NULL REFERENCES golden_sets(golden_set_id),
    part_id       TEXT NOT NULL REFERENCES parts(part_id),
    PRIMARY KEY (golden_set_id, part_id)
);

CREATE TABLE IF NOT EXISTS sample_groups (
    sample_group_id INTEGER PRIMARY KEY AUTOINCREMENT,
    part_id         TEXT NOT NULL REFERENCES parts(part_id),
    golden_set_id   INTEGER REFERENCES golden_sets(golden_set_id),
    is_golden       INTEGER NOT NULL DEFAULT 0 CHECK (is_golden IN (0, 1)),
    state           TEXT NOT NULL CHECK (state IN
                        ('undeveloped', 'partial', 'qualified', 'overdeveloped')),
    captured_at     TEXT,
    operator        TEXT,
    notes           TEXT
);
CREATE INDEX IF NOT EXISTS idx_groups_part ON sample_groups(part_id);

CREATE TABLE IF NOT EXISTS images (
    image_id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    sample_group_id           INTEGER NOT NULL REFERENCES sample_groups(sample_group_id),
    filename                  TEXT NOT NULL,
    rel_path                  TEXT NOT NULL UNIQUE,
    role                      TEXT NOT NULL CHECK (role IN
                                  ('pre', 'golden', 'post', 'context')),
    state                     TEXT NOT NULL CHECK (state IN
                                  ('undeveloped', 'partial', 'qualified', 'overdeveloped')),
    width                     INTEGER NOT NULL CHECK (width > 0),
    height                    INTEGER NOT NULL CHECK (height > 0),
    stage_x_steps             INTEGER,
    stage_y_steps             INTEGER,
    stage_x_mm                REAL,
    stage_y_mm                REAL,
    z_focus_steps             INTEGER,
    z_focus_mm                REAL,
    focus_score               REAL,
    exposure_us               INTEGER NOT NULL CHECK (exposure_us >= 0),
    gain                      INTEGER,
    calibration_id            INTEGER NOT NULL REFERENCES calibrations(calibration_id),
    split                     TEXT CHECK (split IS NULL OR split IN ('train', 'val', 'test')),
    split_role                TEXT,
    annotation_status         TEXT,
    human_verified            INTEGER NOT NULL DEFAULT 0 CHECK (human_verified IN (0, 1)),
    test_ground_truth_allowed INTEGER NOT NULL DEFAULT 0
                              CHECK (test_ground_truth_allowed IN (0, 1)),
    paired_id                 TEXT,
    sha256                    TEXT,
    notes                     TEXT,
    CHECK (test_ground_truth_allowed = 0 OR human_verified = 1)
);
CREATE INDEX IF NOT EXISTS idx_images_group ON images(sample_group_id);
CREATE INDEX IF NOT EXISTS idx_images_split ON images(split);

CREATE TABLE IF NOT EXISTS annotations (
    annotation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    image_id      INTEGER NOT NULL REFERENCES images(image_id),
    source        TEXT NOT NULL CHECK (source IN
                      ('human', 'model', 'template_diff', 'seed_convert')),
    annotator     TEXT,
    file_rel_path TEXT,
    status        TEXT NOT NULL DEFAULT 'draft' CHECK (status IN
                      ('draft', 'verified', 'arbitrated')),
    created_at    TEXT NOT NULL,
    notes         TEXT
);
CREATE INDEX IF NOT EXISTS idx_ann_image ON annotations(image_id);

CREATE TABLE IF NOT EXISTS instances (
    instance_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    annotation_id  INTEGER NOT NULL REFERENCES annotations(annotation_id),
    blob_no        TEXT NOT NULL,
    label          TEXT NOT NULL CHECK (label IN
                       ('cured_structure', 'uncured_target',
                        'substrate', 'ignore_uncertain')),
    centroid_x_px  REAL NOT NULL,
    centroid_y_px  REAL NOT NULL,
    centroid_x_um  REAL,
    centroid_y_um  REAL,
    area_px        INTEGER NOT NULL,
    area_um2       REAL,
    position_type  TEXT,
    confidence     REAL CHECK (confidence IS NULL OR
                       (confidence >= 0 AND confidence <= 1)),
    spray_priority INTEGER,
    notes          TEXT
);
CREATE INDEX IF NOT EXISTS idx_inst_ann ON instances(annotation_id);
CREATE INDEX IF NOT EXISTS idx_inst_label ON instances(label);

CREATE TABLE IF NOT EXISTS spray_runs (
    spray_run_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    sample_group_id INTEGER NOT NULL REFERENCES sample_groups(sample_group_id),
    round_no        INTEGER NOT NULL DEFAULT 1,
    started_at      TEXT NOT NULL,
    operator        TEXT,
    liquid          TEXT,
    notes           TEXT,
    UNIQUE (sample_group_id, round_no)
);

CREATE TABLE IF NOT EXISTS spray_records (
    spray_record_id INTEGER PRIMARY KEY AUTOINCREMENT,
    spray_run_id    INTEGER NOT NULL REFERENCES spray_runs(spray_run_id),
    instance_id     INTEGER NOT NULL REFERENCES instances(instance_id),
    blob_no         TEXT NOT NULL,
    flow_gear       INTEGER NOT NULL,
    duration_s      REAL NOT NULL,
    target_x_steps  INTEGER,
    target_y_steps  INTEGER,
    executed_at     TEXT NOT NULL,
    result          TEXT NOT NULL DEFAULT 'executed' CHECK (result IN
                        ('executed', 'skipped', 'failed'))
);
CREATE INDEX IF NOT EXISTS idx_spray_inst ON spray_records(instance_id);

CREATE TABLE IF NOT EXISTS rechecks (
    recheck_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    spray_record_id  INTEGER NOT NULL REFERENCES spray_records(spray_record_id),
    instance_id      INTEGER NOT NULL REFERENCES instances(instance_id),
    recheck_image_id INTEGER REFERENCES images(image_id),
    area_before_px   INTEGER NOT NULL,
    area_after_px    INTEGER NOT NULL,
    removal_rate_pct REAL NOT NULL,
    threshold_pct    REAL NOT NULL DEFAULT 90,
    rate_pass        INTEGER NOT NULL CHECK (rate_pass IN (0, 1)),
    golden_pass      INTEGER NOT NULL CHECK (golden_pass IN (0, 1)),
    golden_note      TEXT,
    verdict          TEXT NOT NULL CHECK (verdict IN ('pass', 'fail')),
    next_action      TEXT NOT NULL DEFAULT 'none' CHECK (next_action IN
                         ('none', 'respray')),
    checked_at       TEXT NOT NULL,
    checked_by       TEXT
);
CREATE INDEX IF NOT EXISTS idx_recheck_inst ON rechecks(instance_id);

CREATE TRIGGER IF NOT EXISTS trg_rechecks_append_only_update
BEFORE UPDATE ON rechecks
FOR EACH ROW
BEGIN
    SELECT RAISE(ABORT, 'rechecks is append-only; old rows cannot be updated');
END;

CREATE TRIGGER IF NOT EXISTS trg_rechecks_append_only_delete
BEFORE DELETE ON rechecks
FOR EACH ROW
BEGIN
    SELECT RAISE(ABORT, 'rechecks is append-only; old rows cannot be deleted');
END;

CREATE TABLE IF NOT EXISTS motion_ledger (
    ledger_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      TEXT NOT NULL,
    run_id          TEXT,
    sample_group_id INTEGER REFERENCES sample_groups(sample_group_id),
    seq             INTEGER NOT NULL,
    recorded_at     TEXT NOT NULL,
    axis            TEXT NOT NULL CHECK (axis IN ('X', 'Y', 'Z', 'XY')),
    command         TEXT NOT NULL,
    delta_steps     INTEGER,
    x_steps         INTEGER,
    y_steps         INTEGER,
    z_steps         INTEGER,
    position_known  INTEGER NOT NULL DEFAULT 1 CHECK (position_known IN (0, 1)),
    calibration_id  INTEGER REFERENCES calibrations(calibration_id),
    status          TEXT NOT NULL DEFAULT 'done' CHECK (status IN
                        ('done', 'truncated', 'failed')),
    note            TEXT,
    UNIQUE (session_id, seq)
);
CREATE INDEX IF NOT EXISTS idx_ledger_session ON motion_ledger(session_id);
"""


def connect_db(db_path: str | Path = DEFAULT_DB_PATH, *, wal: bool = True) -> sqlite3.Connection:
    """Open SQLite connection with foreign_keys=ON and optional WAL mode."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    if wal:
        conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def init_db(
    db_path: str | Path = DEFAULT_DB_PATH,
    *,
    init_default_calibration: bool = True,
    default_calibration: dict[str, Any] | None = None,
    wal: bool = True,
) -> Path:
    """Initialize SQLite database with all 14 tables and Batch-0 defaults.

    Safe to call repeatedly (idempotent).
    """
    path = Path(db_path)
    conn = connect_db(path, wal=wal)
    try:
        conn.executescript(SCHEMA_SQL)
        conn.execute("PRAGMA foreign_keys = ON;")
        with conn:
            conn.execute(
                "INSERT OR IGNORE INTO schema_meta (key, value) VALUES (?, ?)",
                ("schema_version", "1"),
            )
            if init_default_calibration:
                existing = conn.execute("SELECT COUNT(*) FROM calibrations").fetchone()[0]
                if existing == 0:
                    cal = dict(DEFAULT_CALIBRATION)
                    if default_calibration:
                        cal.update(default_calibration)
                    _insert_calibration_row(conn, cal, make_current=True)
    finally:
        conn.close()
    return path


def _insert_calibration_row(
    conn: sqlite3.Connection,
    cal: dict[str, Any],
    *,
    make_current: bool = True,
) -> int:
    if make_current:
        conn.execute("UPDATE calibrations SET is_current = 0 WHERE is_current = 1")
    cur = conn.execute(
        """
        INSERT INTO calibrations (
            calibrated_at, basis, camera_model,
            sensor_width_px, sensor_height_px, scale_um_per_px,
            magnification, xy_steps_per_mm, z_pulses_per_mm,
            z_pulses_per_rev, z_lead_mm, z_soft_min_pulses,
            z_soft_max_pulses, default_exposure_us, default_gain,
            is_current, notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            cal.get("calibrated_at") or datetime.now(timezone.utc).isoformat(),
            cal["basis"],
            cal.get("camera_model", DEFAULT_CALIBRATION["camera_model"]),
            int(cal.get("sensor_width_px", DEFAULT_CALIBRATION["sensor_width_px"])),
            int(cal.get("sensor_height_px", DEFAULT_CALIBRATION["sensor_height_px"])),
            float(cal["scale_um_per_px"]),
            float(cal["magnification"]) if cal.get("magnification") is not None else None,
            float(cal.get("xy_steps_per_mm", DEFAULT_CALIBRATION["xy_steps_per_mm"])),
            float(cal.get("z_pulses_per_mm", DEFAULT_CALIBRATION["z_pulses_per_mm"])),
            int(cal.get("z_pulses_per_rev", DEFAULT_CALIBRATION["z_pulses_per_rev"])),
            float(cal.get("z_lead_mm", DEFAULT_CALIBRATION["z_lead_mm"])),
            int(cal.get("z_soft_min_pulses", DEFAULT_CALIBRATION["z_soft_min_pulses"])),
            int(cal.get("z_soft_max_pulses", DEFAULT_CALIBRATION["z_soft_max_pulses"])),
            int(cal["default_exposure_us"]) if cal.get("default_exposure_us") is not None else None,
            int(cal["default_gain"]) if cal.get("default_gain") is not None else None,
            1 if make_current else 0,
            cal.get("notes"),
        ),
    )
    return int(cur.lastrowid)


def add_calibration(
    db_path: str | Path,
    *,
    scale_um_per_px: float,
    basis: str,
    calibrated_at: str | None = None,
    make_current: bool = True,
    **kwargs: Any,
) -> int:
    """Append a new calibration version row; old calibration rows are never edited."""
    if not basis or not str(basis).strip():
        raise ValueError("basis is required for calibration provenance")
    cal = dict(DEFAULT_CALIBRATION)
    cal.update(kwargs)
    cal["scale_um_per_px"] = float(scale_um_per_px)
    cal["basis"] = str(basis)
    cal["calibrated_at"] = calibrated_at or datetime.now(timezone.utc).isoformat()

    conn = connect_db(db_path)
    try:
        with conn:
            return _insert_calibration_row(conn, cal, make_current=make_current)
    finally:
        conn.close()


def get_current_calibration(db_path: str | Path) -> dict[str, Any] | None:
    """Return the active calibration row (is_current=1), or None if absent."""
    conn = connect_db(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM calibrations WHERE is_current = 1 LIMIT 1"
        ).fetchone()
        return dict(row) if row is not None else None
    finally:
        conn.close()


def file_sha256(path: Path) -> str:
    """Compute SHA-256 hex digest for an image file."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()
