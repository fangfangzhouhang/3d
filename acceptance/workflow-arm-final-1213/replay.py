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
    verifier = HERE.parent / "verify-six-step.py"
    if hashlib.sha256(verifier.read_bytes()).hexdigest() != "06de1e538004d079604c8e273b7133a2d34889e2d1d97aed38c846f2c5a78a0e":
        raise ValueError("Different isolation and verification helper")
    spec = importlib.util.spec_from_file_location("verify", verifier)
    verify = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verify)
    read = lambda path: json.loads(path.read_bytes())
    expected = read(HERE / "app-sha256.json")
    if len(expected) != 155 or hashlib.sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest() != read(HERE / "summary.json")["browser_input"]:
        raise ValueError("Wrong application manifest")
    support = read(HERE / "support-sha256.json")
    patch = read(HERE / "patch-summary.json")
    if len(support) != 2 or len(patch["files"]) != 12:
        raise ValueError("Incomplete input set")
    for name, value in patch["files"].items():
        rel = name.removeprefix("MicroCleaningVision/")
        if rel in expected and expected[rel] != value["after"]:
            raise ValueError("Contradictory manifests: " + rel)
        expected[rel] = value["after"]
    expected.update(support)
    selection = read(HERE / "selection.json")
    tests = selection["cases"]
    required = read(HERE / "summary.json")["checks"]
    if len(set(required)) != 117 or selection["checks"] != required:
        raise ValueError("Different Python test identities")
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
            if stage == "check":
                result_text = subprocess.check_output(cmd, cwd=project, env=env, encoding="utf-8")
                identities = []
                for row in result_text.splitlines():
                    parts = row.split("::")
                    if len(parts) >= 2 and parts[0].endswith(".py"):
                        module = parts[0][:-3].replace("/", ".").replace(chr(92), ".")
                        identities.append(".".join([module, *parts[1:-1]]) + "::" + parts[-1])
                if sorted(identities) != sorted(required):
                    raise ValueError("Collection did not match all 117 required test identities")
                print("117 required Python test identities collected")
            else:
                subprocess.run(cmd, cwd=project, env=env, check=True)
                print(verify.check_junit(result / "tests.xml", required, minimum=(117, 61)))
        if stage in {"all", "browser", "exit", "check"}:
            scripts = ["ux-exit.mjs"] if stage == "exit" else ["ux-exit.mjs", "ux-visit.mjs"]
            if stage == "check":
                scripts.append("qa-delta12.mjs")
            for script in scripts:
                args = ["node"] + (["--check"] if stage == "check" else []) + ["webui/qa/" + script]
                subprocess.run(args, cwd=project, env=env, check=True)
                print(("Syntax checked " if stage == "check" else "Completed ") + script, flush=True)


if __name__ == "__main__":
    main()
