"""Callable SQL queries for MicroCleaningVision database (design v1)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .schema import DEFAULT_DB_PATH, connect_db


def check_sample_group_completeness(
    db_path: str | Path = DEFAULT_DB_PATH,
    *,
    only_incomplete: bool = True,
    include_golden_groups: bool = False,
) -> list[dict[str, Any]]:
    """Query (a): Sample group completeness check.

    Lists sample groups missing pre-spray image (role='pre'), post-spray
    image (role='post'), or recheck record (rechecks row linked via
    recheck_image_id or group images/instances).
    """
    conn = connect_db(db_path)
    try:
        rows = conn.execute(
            """
            SELECT g.sample_group_id,
                   g.part_id,
                   p.batch_id,
                   p.design_id,
                   g.is_golden,
                   g.state,
                   SUM(CASE WHEN im.role = 'pre' THEN 1 ELSE 0 END) AS pre_count,
                   SUM(CASE WHEN im.role = 'post' THEN 1 ELSE 0 END) AS post_count,
                   SUM(CASE WHEN im.role = 'golden' THEN 1 ELSE 0 END) AS golden_count,
                   COUNT(DISTINCT im.image_id) AS image_count,
                   (
                       SELECT COUNT(*)
                       FROM rechecks r
                       LEFT JOIN images rim ON rim.image_id = r.recheck_image_id
                       LEFT JOIN instances inst ON inst.instance_id = r.instance_id
                       LEFT JOIN annotations ann ON ann.annotation_id = inst.annotation_id
                       LEFT JOIN images iim ON iim.image_id = ann.image_id
                       WHERE rim.sample_group_id = g.sample_group_id
                          OR iim.sample_group_id = g.sample_group_id
                   ) AS recheck_count
            FROM sample_groups g
            JOIN parts p ON p.part_id = g.part_id
            LEFT JOIN images im ON im.sample_group_id = g.sample_group_id
            WHERE (? = 1 OR g.is_golden = 0)
            GROUP BY g.sample_group_id, g.part_id, p.batch_id, p.design_id, g.is_golden, g.state
            ORDER BY g.sample_group_id ASC
            """,
            (1 if include_golden_groups else 0,),
        ).fetchall()
    finally:
        conn.close()

    results: list[dict[str, Any]] = []
    for row in rows:
        pre_count = int(row["pre_count"] or 0)
        post_count = int(row["post_count"] or 0)
        recheck_count = int(row["recheck_count"] or 0)

        missing = []
        if pre_count == 0:
            missing.append("pre_image")
        if post_count == 0:
            missing.append("post_image")
        if recheck_count == 0:
            missing.append("recheck")

        if only_incomplete and not missing:
            continue

        results.append({
            "sample_group_id": int(row["sample_group_id"]),
            "part_id": row["part_id"],
            "batch_id": row["batch_id"],
            "design_id": row["design_id"],
            "is_golden": bool(row["is_golden"]),
            "state": row["state"],
            "pre_count": pre_count,
            "post_count": post_count,
            "golden_count": int(row["golden_count"] or 0),
            "image_count": int(row["image_count"] or 0),
            "recheck_count": recheck_count,
            "missing": missing,
            "is_complete": len(missing) == 0,
        })
    return results


def list_parts_and_group_counts_by_batch(
    db_path: str | Path = DEFAULT_DB_PATH,
    *,
    batch_id: str | None = None,
) -> list[dict[str, Any]]:
    """Query (b): List parts and their sample_group counts grouped by batch_id."""
    conn = connect_db(db_path)
    try:
        rows = conn.execute(
            """
            SELECT p.batch_id,
                   p.part_id,
                   p.design_id,
                   p.material,
                   COUNT(DISTINCT g.sample_group_id) AS sample_group_count,
                   COUNT(DISTINCT im.image_id) AS image_count
            FROM parts p
            LEFT JOIN sample_groups g ON g.part_id = p.part_id
            LEFT JOIN images im ON im.sample_group_id = g.sample_group_id
            WHERE (? IS NULL OR p.batch_id = ?)
            GROUP BY p.batch_id, p.part_id, p.design_id, p.material
            ORDER BY p.batch_id ASC, p.part_id ASC
            """,
            (batch_id, batch_id),
        ).fetchall()
    finally:
        conn.close()

    return [
        {
            "batch_id": row["batch_id"],
            "part_id": row["part_id"],
            "design_id": row["design_id"],
            "material": row["material"],
            "sample_group_count": int(row["sample_group_count"]),
            "image_count": int(row["image_count"]),
        }
        for row in rows
    ]
