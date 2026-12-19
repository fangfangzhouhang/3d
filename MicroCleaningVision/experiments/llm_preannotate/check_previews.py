"""Verify all available V2.1 candidates without submitting a decision."""
from collections import Counter
import json
from pathlib import Path
from mask_edit import candidate_ids, candidate_from_report, review_predictions, tidy_mask
from store import Store
from server import ARCHIVE
from yolo_export import contour_issues, export_dataset
from frozen_review import snapshot


def audit():
    root=ARCHIVE/"cured_uncured_v1"
    if not (root/"catalog.json").is_file():
        raise ValueError("Missing source")
    store=Store(root)
    before=snapshot(root)
    active=candidate_ids(store)
    count=Counter()
    details=[]
    for row in sorted((r for r in store.items() if r["id"] in active), key=lambda r:r["name"]):
        candidate=candidate_from_report(store,row["id"])
        sample=review_predictions(candidate)
        size=row["width"],row["height"]
        items=sample["instances"]
        count["masks"]+=sample["provenance"]["mask_count"]
        count["boxes"]+=sample["provenance"]["box_only"]
        count["held"]+=len(sample["provenance"]["held_for_review"])
        problems=contour_issues(items,size)
        count["geometry_issues"]+=sum(x["code"]!="box" for x in problems)
        count["passed"]+=len(items)-len(problems)
        details.append(dict(sample=len(details)+1,masks=sample["provenance"]["mask_count"],
                    blue=sample["provenance"]["box_only"], fixes=sum(x["code"]!="box" for x in problems)))
        for p in problems:
            if p["code"] in ("holes","fragments","both"):
                idx=next(i for i,v in enumerate(items) if v["id"]==p["id"])
                modified=tidy_mask(items[idx],size)
                count["tidy_previews"]+=1
                if not contour_issues([modified["instance"]],size):
                    count["representable_preview"]+=1
    check=export_dataset(store,dry_run=True)
    if before!=snapshot(root):
        raise ValueError("Source changed during check")
    print(json.dumps(dict(source_files_unchanged=len(before),samples=details,summary=count,
          eligible=check["eligible"],ready=check["ready"],approval_submitted=False,accuracy="NOT_EVALUATED"),indent=2))


if __name__=="__main__":
    audit()
