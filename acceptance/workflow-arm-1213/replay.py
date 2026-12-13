"""Replay this targeted acceptance from a separate disposable source tree."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1] / "MicroCleaningVision"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", nargs="?", choices=["all", "python", "browser", "exit", "check"], default="all")
    stage = parser.parse_args().stage
    spec = importlib.util.spec_from_file_location("verify", HERE.parent / "verify-six-step.py")
    verify = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verify)
    read = lambda path: json.loads(path.read_bytes())
    expected = read(HERE / "app-sha256.json")
    if len(expected) != 155 or hashlib.sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest() != read(HERE / "summary.json")["browser_input"]:
        raise ValueError("Wrong application manifest")
    expected.update(read(HERE / "support-sha256.json"))
    for name, value in read(HERE / "patch-summary.json")["files"].items():
        expected[name.removeprefix("MicroCleaningVision/")] = value["after"]
    tests = []
    for group in ("04-legacy-fixed", "06-workflow-final"):
        tests += read(HERE / "runs" / group / "result.json")["cases"]
    result = Path(tempfile.mkdtemp(prefix="mcv-workflow-result-"))
    print("Results", result, flush=True)
    with tempfile.TemporaryDirectory(prefix="mcv-arm-") as td:
        temp = Path(td)
        project = temp / "src" / "MicroCleaningVision"
        paths = {p.relative_to(PROJECT).as_posix() for p in (PROJECT / "test").rglob("*.py")}
        for rel in sorted(paths | set(expected)):
            src = PROJECT / rel
            if src.is_symlink() or not src.resolve().is_relative_to(PROJECT.resolve()):
                raise ValueError(rel)
            data = src.read_bytes()
            if rel in expected and hashlib.sha256(data).hexdigest() != expected[rel]:
                raise ValueError("Different candidate: " + rel)
            dst = project / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
        env, version = verify.environment(temp, project, result)
        print(version, flush=True)
        env["MCV_DATA_DIR"] = str(temp / "dataset")
        if stage in {"all", "python", "check"}:
            cmd = [sys.executable, "-m", "pytest", "-q", *tests]
            if stage == "check":
                cmd += ["--collect-only"]
            else:
                cmd += ["--junitxml=" + str(result / "tests.xml")]
            subprocess.run(cmd, cwd=project, env=env, check=True)
            if stage != "check":
                required = read(HERE / "summary.json")["checks"]
                print(verify.check_junit(result / "tests.xml", required, minimum=(117, 61)))
        if stage in {"all", "browser", "exit", "check"}:
            scripts = ["ux-exit.mjs"] if stage == "exit" else ["ux-exit.mjs", "ux-visit.mjs"]
            if stage == "check":
                scripts.append("qa-delta12.mjs")
            for script in scripts:
                args = ["node"] + (["--check"] if stage == "check" else []) + ["webui/qa/" + script]
                subprocess.run(args, cwd=project, env=env, check=True)


if __name__ == "__main__":
    main()
