"""Adapt only the launch mode. Reuse the unchanged baseline scenes, checks and aggregation."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
FROZEN = "51cdefdc1440ea4f8c6bb6b547ec8927b7dee68bd800810370cbcce49bcecaa5"
BASELINE = "c00185f45d42a67987fa921ac0e520b65086068af70c79d8c50d14904ef7fe90"


def digest(file, lf=False):
    data = Path(file).read_bytes()
    if lf:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--expect-head", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--precheck", action="store_true", help="Label a work-in-progress snapshot.")
    args = parser.parse_args()
    root = args.repo.resolve()
    guard, app = root / "acceptance/power-focus-1214", root / "MicroCleaningVision"
    if not (guard / "sitecustomize.py").is_file():
        raise RuntimeError("Missing offline serial guard")
    path = os.pathsep.join(str(p) for p in (guard, app))
    if os.environ.get("PYTHONPATH") != path or not sys.dont_write_bytecode:
        env = dict(os.environ, PYTHONPATH=path, PYTHONDONTWRITEBYTECODE="1")
        raise SystemExit(subprocess.call([sys.executable, "-B", str(Path(__file__).resolve()), *sys.argv[1:]], env=env))
    import sitecustomize
    import serial
    from serial.tools import list_ports
    if (Path(sitecustomize.__file__).resolve() != (guard / "sitecustomize.py").resolve()
            or serial.Serial.open is not sitecustomize.blocked or list_ports.comports is not sitecustomize.empty):
        raise RuntimeError("Serial interception not installed")
    if digest(HERE / "replay.py", True) != FROZEN or digest(HERE / "baseline.json", True) != BASELINE:
        raise RuntimeError("Frozen test script or reference data mismatch")
    if args.out.resolve() in (HERE / "baseline.json", HERE / "replay.py"):
        raise ValueError("Choose a new result file")
    import replay
    if Path(replay.__file__).resolve() != HERE / "replay.py":
        raise RuntimeError("Unexpected review module")
    old = json.loads((HERE / "baseline.json").read_text(encoding="utf-8"))
    specs = replay.cases()
    if old["cases"] != specs or len(specs) != 48 or old["replay_sha256"] != FROZEN:
        raise RuntimeError("The reference and candidate must use identical cases")

    def git(*cmd):
        return subprocess.check_output(["git", "-C", str(root), *cmd]).decode().strip()

    head = git("rev-parse", "HEAD")
    if head != args.expect_head:
        raise RuntimeError(f"Requested {args.expect_head}, observed {head}")
    relative = set(old["source_sha256"])
    relative.update(p.relative_to(root).as_posix() for p in (app / "demo").glob("autofocus*")
                    if p.is_file() and p.suffix in (".py", ".json"))
    inputs = {p: digest(root / p) for p in sorted(relative)}
    changes = git("status", "--porcelain", "--", *inputs)
    if changes and not args.precheck:
        raise RuntimeError("Uncommitted algorithm changes require --precheck")
    import cv2
    import numpy as np
    import demo.autofocus as af
    import demo.workflow_focus as wf
    for module in (af, wf):
        if Path(module.__file__).resolve().parent != app / "demo":
            raise RuntimeError("Application import escaped the chosen worktree")
    cv2.setNumThreads(1)
    replay.cv2, replay.np, replay.af, replay.WorkflowFocusSource = cv2, np, af, wf.WorkflowFocusSource
    rows = [replay.run(spec, "robust") for spec in specs]
    if not all(row["mode"] == "robust" and row["report"]["settings"]["search_mode"] == "robust" for row in rows):
        raise RuntimeError("Candidate failed to activate robust mode")
    if git("rev-parse", "HEAD") != head or any(digest(root / p) != h for p, h in inputs.items()):
        raise RuntimeError("Sources changed during replay")
    summary = replay.summarize(rows)
    obj = dict(evidence="synthetic_only", hardware=False, serial_guard_checked=True,
               stage="precheck" if args.precheck else "integrated", git_head=head,
               relevant_diff=changes, source_sha256=inputs, replay_sha256=FROZEN,
               baseline_sha256=BASELINE, adapter_sha256=digest(__file__, True),
               python=sys.version.split()[0], opencv=cv2.__version__, numpy=np.__version__,
               cases=specs, summary={"robust": summary}, rows=rows)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))+"\n",
                        encoding="utf-8", newline="\n")
    print(json.dumps(summary, indent=2))
    for x in rows:
        if x["outcome"] not in ("hit", "withheld", "guard_ok") or x["failed_checks"]:
            print(x["id"], x["outcome"], x["reason"], x["relative_end_um"], x["failed_checks"])


if __name__ == "__main__":
    main()
