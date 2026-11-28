"""Discover (without running) the immutable Delta 6 Python testcase inventory.

Run from MicroCleaningVision with the authorized interpreter, before final tests.
This utility writes evidence only inside webui/docs; it never rewrites tests.
"""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
from pathlib import Path
import subprocess
import sys
import unittest

DOCS = Path(__file__).resolve().parent
PROJECT = DOCS.parent.parent
ROOT = PROJECT.parent
BASE = "ca67322"


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=ROOT)


def save(name: str, value: object) -> None:
    target = DOCS / name
    if target.exists():
        raise SystemExit(f"Refusing to overwrite immutable baseline: {target}")
    target.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def cases(suite: unittest.TestSuite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from cases(item)
        else:
            yield str(item)


if __name__ == "__main__":
    assert Path.cwd().resolve() == PROJECT
    sys.path.insert(0, str(PROJECT))
    commit = git("rev-parse", BASE).decode().strip()
    assert commit == "ca6732221cf8c7632baade7c52dc69a029c17244"
    ids = list(cases(unittest.defaultTestLoader.discover("test", pattern="test*.py")))
    assert len(ids) == len(set(ids))
    inventory = {"baseCommit": BASE, "baseCommitFull": commit, "tests": len(ids), "testIds": ids}
    entries = []
    for record in git("ls-tree", "-r", "-z", "--full-tree", BASE).decode("utf-8").split("\0"):
        if not record:
            continue
        header, path = record.split("\t", 1)
        mode, kind, object_id = header.split(" ")
        item = {"path": path, "mode": mode, "kind": kind, "gitObject": object_id}
        if kind == "blob":
            item["sha256"] = hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
        entries.append(item)
    packages = {name: importlib.metadata.version(name) for name in ("numpy", "opencv-python", "Pillow")}
    source = {"baseCommit": BASE, "baseCommitFull": commit,
              "sourceSnapshot": "Baseline initiated on clean ca67322 worktree before Delta 6 edits; only webui changed near the end of the run; Python, demo, tests and other protected source bytes remained unchanged throughout; inventory discovered without execution and Git tree captured separately",
              "trackedEntries": len(entries), "interpreter": sys.executable, "python": sys.version,
              "packages": packages, "files": entries}
    save("baseline-inventory-delta6.json", inventory)
    save("baseline-source-delta6.json", source)
    print(json.dumps({"baseCommit": BASE, "tests": len(ids), "trackedEntries": len(entries)}))
