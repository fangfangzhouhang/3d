"""Delta 11 regression evidence runner.

The historical 886-test suite is reported separately from the supplemental
Delta 11 test modules. Its accepted baseline contains 6 failures and 1 error;
matching that set is not a passing full suite.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import unittest


DOCS = Path(__file__).resolve().parent
PROJECT = DOCS.parents[1]
ROOT = PROJECT.parent
EVIDENCE = ROOT.parent / "delta11-evidence"
DELTA10_COMPARISON = DOCS / "test-comparison-delta10.json"
ISOLATED_BASELINE = EVIDENCE / "isolated-baseline-delta11-results.json"
EXPECTED_HEAD = "0c7d4e5e9e936dfabde2da4a1e14196dd2988569"
PYTHON = os.environ.get(
    "MCV_QA_PYTHON",
    str(ROOT.parent / "wt-web-kiosk/MicroCleaningVision/.venv/Scripts/python.exe"),
)
SUPPLEMENTAL_MODULES = (
    "test_dataset_package_delta11",
    "test_dataset_pull_delta11",
)
SOURCE_SUFFIXES = {".py", ".js", ".mjs", ".css", ".html"}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def parse(data: bytes) -> dict:
    """Parse unittest's summary and failure IDs using the Delta 10 method."""
    log = data.decode("utf-8").replace("\r", "")
    ran = re.findall(r"^Ran (\d+) tests in ([\d.]+)s$", log, re.M)
    summaries = re.findall(r"^(FAILED \([^\n]+\)|OK)\s*$", log, re.M)
    if not ran or not summaries:
        raise ValueError("INCOMPLETE: full suite has no complete unittest summary")

    summary = summaries[-1]
    counts = {
        key: int((re.search(key + r"=(\d+)", summary) or [None, "0"])[1])
        for key in ("failures", "errors", "skipped")
    }
    failures = []
    lines = log.split("\n")
    for index, line in enumerate(lines):
        if re.match(r"^(FAIL|ERROR): ", line):
            title = line
            for continuation in lines[index + 1 :]:
                if re.match(r"^-{20,}", continuation):
                    break
                title += " " + continuation
            failures.append(re.sub(r"\s+", " ", title).strip())
    if len(failures) != counts["failures"] + counts["errors"]:
        raise ValueError("INCOMPLETE: parsed failure IDs do not match unittest failure/error counts")
    return {
        "tests": int(ran[-1][0]),
        "reportedSeconds": float(ran[-1][1]),
        "summary": summary,
        "failureSet": sorted(failures),
        **counts,
    }


def production_sources() -> dict[str, str]:
    """Hash production Python and browser sources, excluding tests/evidence."""
    roots = [PROJECT / name for name in ("demo", "tools", "microcleaning", "webui")]
    candidates = []
    for source_root in roots:
        if not source_root.exists():
            continue
        candidates.extend(
            path
            for path in source_root.rglob("*")
            if path.is_file()
            and path.suffix.lower() in SOURCE_SUFFIXES
            and "__pycache__" not in path.parts
            and not (path.is_relative_to(PROJECT / "test"))
            and not (path.is_relative_to(PROJECT / "webui" / "docs"))
        )
    candidates.append(PROJECT / "main.py")
    result = {}
    for path in sorted(set(candidates)):
        if path.is_file():
            result[path.relative_to(PROJECT).as_posix()] = sha(path.read_bytes())
    return result


def run_inventory(env: dict[str, str]) -> dict:
    """Run unittest discovery without executing any tests."""
    code = (
        "import os,sys,json,unittest;"
        "sys.path.insert(0,os.getcwd());"
        "loader=unittest.TestLoader();"
        "suite=loader.discover('test',pattern='test*.py');"
        "flatten=lambda tree:sum((flatten(item) if isinstance(item,unittest.TestSuite) "
        "else [item.id()] for item in tree),[]);"
        "print(json.dumps(dict(cwd=os.getcwd(),test_ids=flatten(suite),errors=loader.errors),ensure_ascii=False))"
    )
    output = subprocess.check_output([PYTHON, "-B", "-c", code], cwd=PROJECT, env=env)
    return json.loads(output.decode("utf-8"))


def supplemental_inventory() -> dict:
    """Load only the two Delta 11 modules and list their test IDs."""
    project_string = str(PROJECT)
    if project_string not in sys.path:
        sys.path.insert(0, project_string)
    loader = unittest.TestLoader()
    modules = {}
    for module_name in SUPPLEMENTAL_MODULES:
        path = DOCS / (module_name + ".py")
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"Cannot load supplemental module: {path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        suite = loader.loadTestsFromModule(module)

        def flatten(tree):
            return sum(
                (flatten(item) if isinstance(item, unittest.TestSuite) else [item.id()] for item in tree),
                [],
            )

        modules[module_name] = flatten(suite)
    return {
        "modules": modules,
        "count": sum(len(test_ids) for test_ids in modules.values()),
        "expectedCountAtRunnerAuthoring": 20,
        "errors": loader.errors,
    }


def delta10_reference() -> dict:
    record = read_json(DELTA10_COMPARISON)
    inventory = record.get("inventory")
    if not isinstance(inventory, dict) or not isinstance(inventory.get("test_ids"), list):
        raise RuntimeError(f"Delta 10 inventory.test_ids missing from {DELTA10_COMPARISON}")
    if inventory.get("count") != 886 or len(inventory["test_ids"]) != 886:
        raise RuntimeError("Committed Delta 10 inventory is not exactly 886 tests")
    return record


def latest_full_directory() -> Path:
    candidates = sorted(
        (path for path in EVIDENCE.glob("full-delta11-*") if (path / "results.json").is_file()),
        key=lambda path: path.name,
    )
    if not candidates:
        raise RuntimeError("No Delta 11 full-run results found under D:\\大创\\delta11-evidence")
    return candidates[-1]


def acquire_exclusive_lock():
    """Prevent accidentally launching duplicate 886-test runs on Windows."""
    import msvcrt

    EVIDENCE.mkdir(parents=True, exist_ok=True)
    lock_path = EVIDENCE / "verify-regression-delta11.lock"
    handle = lock_path.open("a+b")
    handle.seek(0)
    if handle.read(1) == b"":
        handle.seek(0)
        handle.write(b"0")
        handle.flush()
    handle.seek(0)
    try:
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError as error:
        handle.close()
        raise RuntimeError(f"Another Delta 11 full-run runner holds {lock_path}") from error
    return handle


def release_exclusive_lock(handle) -> None:
    import msvcrt

    handle.seek(0)
    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    handle.close()


def unique_run_directory() -> Path:
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    path = EVIDENCE / f"full-delta11-{stamp}"
    path.mkdir(parents=True, exist_ok=False)
    return path


def full_run() -> int:
    if not Path(PYTHON).is_file():
        raise RuntimeError(f"QA Python interpreter does not exist: {PYTHON}")
    if PROJECT.resolve() != (ROOT / "MicroCleaningVision").resolve():
        raise RuntimeError(f"Runner is not located in the main checkout: {PROJECT}")

    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT).decode("ascii").strip()
    if head != EXPECTED_HEAD:
        raise RuntimeError(f"Unexpected base HEAD {head}; expected {EXPECTED_HEAD}")

    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    runtime_data = EVIDENCE / "runtime-regression-data"
    runtime_data.mkdir(parents=True, exist_ok=True)
    env["MCV_DATA_DIR"] = str(runtime_data)

    reference = delta10_reference()
    committed_ids = reference["inventory"]["test_ids"]
    ids = run_inventory(env)
    if ids["errors"]:
        raise RuntimeError(f"unittest discovery errors: {ids['errors']}")
    if ids["test_ids"] != committed_ids or len(ids["test_ids"]) != 886:
        missing = [item for item in committed_ids if item not in ids["test_ids"]]
        added = [item for item in ids["test_ids"] if item not in committed_ids]
        raise RuntimeError(
            "Historical test inventory changed; full 886 suite not started. "
            + json.dumps(dict(count=len(ids["test_ids"]), missing=missing, added=added), ensure_ascii=False)
        )

    supplemental = supplemental_inventory()
    if supplemental["errors"]:
        raise RuntimeError(f"supplemental unittest loader errors: {supplemental['errors']}")

    lock = acquire_exclusive_lock()
    try:
        directory = unique_run_directory()
        before = production_sources()
        command = [PYTHON, "-B", "-m", "unittest", "discover", "-s", "test", "-p", "test*.py", "-v"]
        print(
            json.dumps(
                dict(
                    status="RUNNING_HISTORICAL_886_NOT_A_FULL_PASS",
                    command=command,
                    cwd=str(PROJECT),
                    evidenceDirectory=str(directory),
                    inventoryCount=886,
                    supplementalInventoryCount=supplemental["count"],
                    MCV_DATA_DIR=str(runtime_data),
                ),
                ensure_ascii=False,
            ),
            flush=True,
        )
        started = time.monotonic()
        stdout_path = directory / "stdout.log"
        stderr_path = directory / "stderr.log"
        try:
            # Write raw bytes as the child runs so an interrupted attempt still
            # retains the output produced up to that point.
            with stdout_path.open("wb") as stdout_file, stderr_path.open("wb") as stderr_file:
                process = subprocess.run(
                    command,
                    cwd=PROJECT,
                    env=env,
                    stdout=stdout_file,
                    stderr=stderr_file,
                )
        except KeyboardInterrupt:
            partial = {
                name: path.read_bytes()
                for name, path in (("stdout.log", stdout_path), ("stderr.log", stderr_path))
            }
            write_json(
                directory / "interrupted.json",
                dict(
                    status="INTERRUPTED",
                    reason="KeyboardInterrupt while unittest child was running",
                    command=command,
                    cwd=str(PROJECT),
                    startedAt=dt.datetime.now().astimezone().isoformat(),
                    rawLogsRetained=True,
                    logs={name: dict(bytes=len(data), sha256=sha(data)) for name, data in partial.items()},
                ),
            )
            raise
        wall_seconds = time.monotonic() - started
        stdout_bytes = stdout_path.read_bytes()
        stderr_bytes = stderr_path.read_bytes()
        raw_streams = {
            "stdout.log": stdout_bytes,
            "stderr.log": stderr_bytes,
            "combined.log": stdout_bytes + stderr_bytes,
        }
        (directory / "combined.log").write_bytes(raw_streams["combined.log"])
        after = production_sources()
        try:
            parsed = parse(raw_streams["combined.log"])
            status = "COMPLETE_BASELINE_FAILURES_REPORTED"
            parse_error = None
        except ValueError as error:
            parsed = {}
            status = "INCOMPLETE"
            parse_error = str(error)

        result = dict(
            status=status,
            baseCommit=head,
            branch=subprocess.check_output(["git", "branch", "--show-current"], cwd=ROOT).decode("utf-8").strip(),
            command=command,
            cwd=str(PROJECT),
            exitCode=process.returncode,
            wallSeconds=wall_seconds,
            environment={"PYTHONUTF8": "1", "MCV_DATA_DIR": str(runtime_data)},
            inventory=dict(
                count=len(ids["test_ids"]),
                identicalToCommittedDelta10=True,
                errors=ids["errors"],
                test_ids=ids["test_ids"],
            ),
            supplementalInventory=supplemental,
            sourceIntegrity=dict(unchanged=(before == after), before=before, after=after),
            directory=str(directory),
            capture="separate stdout/stderr files opened in binary mode before child launch; PYTHONUTF8=1",
            logs={
                name: dict(bytes=len(data), sha256=sha(data))
                for name, data in raw_streams.items()
            },
            **parsed,
        )
        if parse_error:
            result["reason"] = parse_error
        if before != after:
            changed = sorted(set(before) | set(after))
            result["sourceIntegrity"]["changedPaths"] = [
                path for path in changed if before.get(path) != after.get(path)
            ]
            result["status"] = "SOURCE_CHANGED_DURING_RUN"
        write_json(directory / "results.json", result)
        print(json.dumps(result, ensure_ascii=False), flush=True)
        return 0 if result["status"] == "COMPLETE_BASELINE_FAILURES_REPORTED" and parsed.get("tests") == 886 and before == after else 2
    finally:
        release_exclusive_lock(lock)


def compare(full_directory: Path | None = None) -> int:
    if not ISOLATED_BASELINE.is_file():
        raise RuntimeError(f"Isolated baseline result missing: {ISOLATED_BASELINE}")
    directory = full_directory or latest_full_directory()
    result_path = directory / "results.json"
    result_record = read_json(result_path)
    # Parse the actual retained byte streams again; do not rely on cached counts.
    stdout = (directory / "stdout.log").read_bytes()
    stderr = (directory / "stderr.log").read_bytes()
    combined = stdout + stderr
    full = parse(combined)
    isolated = read_json(ISOLATED_BASELINE)
    delta10 = delta10_reference()
    expected_failure_set = sorted(delta10["baseline"]["failureSet"])
    isolated_failure_set = sorted(isolated["failureSet"])
    if expected_failure_set != isolated_failure_set:
        raise RuntimeError("Isolated baseline failure set does not equal committed Delta 10 baseline")
    added = sorted(set(full["failureSet"]) - set(expected_failure_set))
    removed = sorted(set(expected_failure_set) - set(full["failureSet"]))
    if full["tests"] != 886:
        raise RuntimeError(f"Historical suite ran {full['tests']} tests; expected 886")
    if added or removed:
        raise RuntimeError(json.dumps(dict(addedFailures=added, removedFailures=removed), ensure_ascii=False))
    if not result_record.get("sourceIntegrity", {}).get("unchanged"):
        raise RuntimeError("Production source hash changed during the full suite")

    supplemental = result_record["supplementalInventory"]
    output = dict(
        baseCommit=result_record["baseCommit"],
        branch=result_record["branch"],
        baseline=dict(
            status="FAILED_BASELINE_6F_1E",
            source="committed Delta 10 baseline, cross-checked with isolated Delta 11 baseline",
            tests=886,
            failures=6,
            errors=1,
            skipped=0,
            failureSet=expected_failure_set,
            isolatedDirectory=str(EVIDENCE / "baseline-tree"),
            isolatedResults=str(ISOLATED_BASELINE),
        ),
        final=dict(
            status="COMPLETE_BASELINE_FAILURES_REPORTED",
            tests=full["tests"],
            failures=full["failures"],
            errors=full["errors"],
            skipped=full["skipped"],
            seconds=full["reportedSeconds"],
            exitCode=result_record["exitCode"],
            failureSet=full["failureSet"],
            addedFailures=added,
            removedFailures=removed,
            noNewFailures=True,
            fullSuitePass=False,
            directory=str(directory),
            rawLogs={
                "stdout": dict(bytes=len(stdout), sha256=sha(stdout), file="stdout.log"),
                "stderr": dict(bytes=len(stderr), sha256=sha(stderr), file="stderr.log"),
                "combined": dict(bytes=len(combined), sha256=sha(combined), file="combined.log"),
            },
            sourceIntegrity=result_record["sourceIntegrity"],
        ),
        historicalInventory=dict(
            count=result_record["inventory"]["count"],
            identicalToDelta10=result_record["inventory"]["identicalToCommittedDelta10"],
            test_ids=result_record["inventory"]["test_ids"],
        ),
        supplementalInventory=dict(
            status="INVENTORIED_NOT_INCLUDED_IN_HISTORICAL_886",
            count=supplemental["count"],
            expectedCountAtRunnerAuthoring=supplemental["expectedCountAtRunnerAuthoring"],
            modules=supplemental["modules"],
            testsExecutedAsPartOfHistorical886=False,
        ),
        comparison=dict(
            isolatedBaselineFailureSetIdentical=(isolated_failure_set == expected_failure_set),
            finalFailureSetIdentical=(sorted(full["failureSet"]) == expected_failure_set),
            addedFailures=added,
            removedFailures=removed,
        ),
        conclusion="NO_NEW_FAILURES; THE HISTORICAL FULL SUITE STILL HAS 6 FAILURES AND 1 ERROR.",
    )
    write_json(DOCS / "test-comparison-delta11.json", output)
    print(
        json.dumps(
            dict(
                status="NO_NEW_FAILURES_BASELINE_6F_1E_REMAINS",
                tests=full["tests"],
                failures=full["failures"],
                errors=full["errors"],
                skipped=full["skipped"],
                supplementalInventoryCount=supplemental["count"],
                addedFailures=added,
                removedFailures=removed,
                report=str(DOCS / "test-comparison-delta11.json"),
            ),
            ensure_ascii=False,
        ),
        flush=True,
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true", help="Run the historical 886-test suite once")
    mode.add_argument("--compare", action="store_true", help="Compare the latest retained full run")
    parser.add_argument("--results-dir", type=Path, help="Specific full-delta11 timestamp directory for --compare")
    args = parser.parse_args()
    if args.full:
        return full_run()
    return compare(args.results_dir)


if __name__ == "__main__":
    raise SystemExit(main())
