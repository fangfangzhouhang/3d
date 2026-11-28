"""CLI entrypoint for MicroCleaningVision SQLite database operations."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .manifest_io import export_manifest, import_manifest
from .queries import check_sample_group_completeness, list_parts_and_group_counts_by_batch
from .schema import DEFAULT_DB_PATH, init_db


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MicroCleaningVision SQLite DB CLI (v1)")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="SQLite DB file path")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="Initialize 14 tables and Batch-0 default calibration")

    p_imp = sub.add_parser("import", help="Import manifest_v2.csv into SQLite")
    p_imp.add_argument("manifest", type=Path)
    p_imp.add_argument("--no-verify-images", action="store_true", help="Skip image file/dimension checks")

    p_exp = sub.add_parser("export", help="Export SQLite images back to manifest_v2.csv")
    p_exp.add_argument("output", type=Path)

    p_q1 = sub.add_parser("query-completeness", help="Query (a): sample group completeness check")
    p_q1.add_argument("--all", action="store_true", help="Include complete groups too")
    p_q1.add_argument("--include-golden", action="store_true", help="Include golden reference groups")

    p_q2 = sub.add_parser("query-batches", help="Query (b): parts and sample group counts by batch")
    p_q2.add_argument("--batch-id", default=None)

    args = parser.parse_args(argv)
    if args.cmd == "init":
        path = init_db(args.db)
        print(json.dumps({"initialized": str(path)}, ensure_ascii=False))
    elif args.cmd == "import":
        init_db(args.db)
        res = import_manifest(
            args.db, args.manifest, verify_image_files=not args.no_verify_images
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif args.cmd == "export":
        out = export_manifest(args.db, args.output)
        print(json.dumps({"exported": str(out)}, ensure_ascii=False))
    elif args.cmd == "query-completeness":
        res = check_sample_group_completeness(
            args.db, only_incomplete=not args.all, include_golden_groups=args.include_golden
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif args.cmd == "query-batches":
        res = list_parts_and_group_counts_by_batch(args.db, batch_id=args.batch_id)
        print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
