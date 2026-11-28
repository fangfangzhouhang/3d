"""Retry the exact Delta 7 unittest discovery command until a full summary exists.

Launch with the specified web-kiosk venv interpreter from MicroCleaningVision.
An aborted run is preserved and recorded; test files, fixtures, and GC settings
are never changed by this runner.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

DOCS = Path(__file__).resolve().parent
PROJECT = DOCS.parents[1]
BASELINE = DOCS / "baseline-inventory-delta7.json"
RUNS_FILE = DOCS / "full-tests-runs-delta7.json"
FINAL_LOG = DOCS / "full-tests-gaming-delta7-final.log"
COMMAND = [sys.executable, "-B", "-m", "unittest", "discover", "-s", "test", "-p", "test*.py"]
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
RAN = re.compile(r"^Ran (\d+) tests in ([\d.]+)s\s*$", re.M)
SUMMARY = re.compile(r"^(OK(?: \([^\n]*\))?|FAILED \([^\n]*\))\s*$", re.M)
CRASH = re.compile(r"(Tcl_AsyncDelete:[^\r\n]*|Fatal Python error:[^\r\n]*|Process finished with exit code[^\r\n]*)")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def decode(data: bytes) -> str:
    if data[:2] == b"\xff\xfe":
        return data[2:].decode("utf-16le", errors="replace")
    if data[:2] == b"\xfe\xff":
        return data[2:].decode("utf-16be", errors="replace")
    return data.decode("utf-8", errors="replace")


def inspect_log(data: bytes, expected: int) -> dict:
    text = ANSI.sub("", decode(data).replace("\r", ""))
    run = list(RAN.finditer(text))[-1] if RAN.search(text) else None
    terminal = list(SUMMARY.finditer(text))[-1] if SUMMARY.search(text) else None
    count = int(run.group(1)) if run else None
    summary = terminal.group(1) if terminal else None
    full = bool(run and terminal and count == expected)
    marker = CRASH.search(text)
    return {
        "summaryPresent": bool(run and terminal),
        "fullExpectedInventoryPresent": full,
        "completedTests": count,
        "elapsedSeconds": float(run.group(2)) if run else None,
        "suiteSummary": summary,
        "failures": int(re.search(r"failures=(\d+)", summary).group(1)) if summary and re.search(r"failures=(\d+)", summary) else 0,
        "errors": int(re.search(r"errors=(\d+)", summary).group(1)) if summary and re.search(r"errors=(\d+)", summary) else 0,
        "skipped": int(re.search(r"skipped=(\d+)", summary).group(1)) if summary and re.search(r"skipped=(\d+)", summary) else 0,
        "crashMarker": marker.group(1) if marker else None,
        "terminationPosition": None if not full else "after unittest reported the complete discovered count",
        "completedCountConfidence": "confirmed_by_Ran_summary" if count is not None else None,
        "unittestSummaryIsValid": full,
        "rawLogSha256": digest(data),
    }


def save(data: dict) -> None:
    RUNS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_runs() -> dict:
    if RUNS_FILE.exists():
        return json.loads(RUNS_FILE.read_text(encoding="utf-8"))
    attempts = []
    # These three earlier attempts predate runner instrumentation. Their raw
    # logs remain intact; do not infer an exit code or completed-test count.
    for name in ("full-tests-gaming-delta7-attempt1.log",
                 "full-tests-gaming-delta7-attempt2.log",
                 "full-tests-gaming-delta7.log"):
        path = DOCS / name
        if path.exists():
            info = inspect_log(path.read_bytes(), expected=0)
            attempts.append({
                "attempt": len(attempts) + 1,
                "log": name,
                "instrumentation": "preexisting raw capture; exit code and exact failure position were not recorded",
                "exitCode": None,
                "completedTests": info["completedTests"] if info["completedTests"] is not None else None,
                "completedCountConfidence": info["completedCountConfidence"],
                "terminationPosition": info["terminationPosition"],
                "summaryPresent": info["summaryPresent"],
                "crashMarker": info["crashMarker"],
                "rawLogSha256": digest(path.read_bytes()),
            })
    return {
        "baseCommit": "64e028395e8047c1822466b90899e7f7ae42862f",
        "command": COMMAND,
        "interpreter": sys.executable,
        "expectedTests": None,
        "attempts": attempts,
        "finalLog": None,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepare-only", action="store_true", help="verify inventory/paths and print the exact command without running tests")
    args = parser.parse_args()
    if Path.cwd().resolve() != PROJECT.resolve():
        raise SystemExit(f"Run from {PROJECT}; got {Path.cwd()}")
    if not BASELINE.exists():
        raise SystemExit(f"Missing immutable inventory: {BASELINE}")
    inventory = json.loads(BASELINE.read_text(encoding="utf-8"))
    expected = int(inventory["tests"])
    if len(inventory["testIds"]) != expected or len(set(inventory["testIds"])) != expected:
        raise SystemExit("Baseline testcase inventory is incomplete or duplicated")
    if args.prepare_only:
        print(json.dumps({"prepared": True, "interpreter": sys.executable,
                          "workingDirectory": str(PROJECT), "expectedTests": expected,
                          "command": COMMAND, "testFilesChanged": False,
                          "fixturesChanged": False, "gcSettingsChanged": False,
                          "retryPolicy": "repeat only when a full unittest summary is missing"}, ensure_ascii=False, indent=2))
        return 0

    if FINAL_LOG.exists():
        raise SystemExit(f"Refusing to start: final raw log already exists: {FINAL_LOG}")

    runs = load_runs()
    if runs.get("expectedTests") not in (None, expected):
        raise SystemExit("Existing run record belongs to a different testcase inventory")
    runs["expectedTests"] = expected
    runs["command"] = COMMAND
    runs["interpreter"] = sys.executable
    save(runs)
    next_attempt = max((int(item["attempt"]) for item in runs["attempts"]), default=0) + 1
    while True:
        attempt = next_attempt
        next_attempt += 1
        log_name = f"full-tests-gaming-delta7-attempt{attempt}.log"
        log_path = DOCS / log_name
        if log_path.exists():
            raise SystemExit(f"Refusing to overwrite prior raw log: {log_path}")
        record = {
            "attempt": attempt, "log": log_name, "startedAt": now(),
            "interpreter": sys.executable, "command": COMMAND,
            "exitCode": None, "completedTests": None,
            "completedCountConfidence": None, "terminationPosition": None,
            "summaryPresent": False, "unittestSummaryIsValid": False,
            "state": "in_progress",
        }
        runs["attempts"].append(record)
        save(runs)
        result = subprocess.run(COMMAND, cwd=PROJECT, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, check=False)
        log_path.write_bytes(result.stdout)
        info = inspect_log(result.stdout, expected)
        record.update(info)
        record["exitCode"] = result.returncode
        record["endedAt"] = now()
        record["state"] = "completed_summary" if info["unittestSummaryIsValid"] else "aborted_or_incomplete"
        if info["unittestSummaryIsValid"]:
            if FINAL_LOG.exists():
                raise SystemExit(f"Refusing to overwrite final raw log: {FINAL_LOG}")
            shutil.copyfile(log_path, FINAL_LOG)
            runs["finalLog"] = FINAL_LOG.name
            runs["finalAttempt"] = attempt
            runs["finalSummary"] = info["suiteSummary"]
            runs["finalCompletedTests"] = info["completedTests"]
            runs["finalLogSha256"] = info["rawLogSha256"]
            save(runs)
            print(json.dumps({"finalLog": FINAL_LOG.name, "attemptLog": log_name,
                              "attempt": attempt, "exitCode": result.returncode,
                              "summary": info["suiteSummary"], "completedTests": info["completedTests"],
                              "elapsedSeconds": info["elapsedSeconds"], "crashMarker": info["crashMarker"],
                              "retry": False}, ensure_ascii=False, indent=2))
            return result.returncode if result.returncode in (0, 1) else 0
        record["retryReason"] = "no complete unittest summary with the full discovered inventory; exact completed count/position remain null unless the raw log contains a Ran summary"
        save(runs)
        print(json.dumps({"attempt": attempt, "log": log_name, "exitCode": result.returncode,
                          "summaryPresent": info["summaryPresent"],
                          "unittestSummaryIsValid": False,
                          "completedTests": info["completedTests"],
                          "completedCountConfidence": info["completedCountConfidence"],
                          "terminationPosition": info["terminationPosition"],
                          "crashMarker": info["crashMarker"], "retry": True}, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
