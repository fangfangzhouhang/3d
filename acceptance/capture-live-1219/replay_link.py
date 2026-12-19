"""Replay both product pages and the independent recovery cases on generated inputs."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REVIEW = HERE.parents[1] / "MicroCleaningVision" / "experiments" / "llm_preannotate"


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args]).decode("utf-8").strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kiosk", type=Path, required=True, help="Matching kiosk MicroCleaningVision checkout")
    parser.add_argument("--out", type=Path, required=True, help="New evidence directory outside both checkouts")
    args = parser.parse_args()
    out = args.out.resolve()
    kiosk = args.kiosk.resolve(strict=True)
    if not (kiosk / "demo/capture_selection.py").is_file():
        parser.error("Supply the product MicroCleaningVision directory including demo/capture_selection.py")
    if out.is_relative_to(kiosk.parent) or out.is_relative_to(HERE.parents[1]):
        parser.error("Choose a fresh path outside both checkouts")
    out.mkdir(parents=True, exist_ok=False)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    modules = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules"
    if modules.is_dir():
        env["NODE_PATH"] = str(modules) + os.pathsep + env.get("NODE_PATH", "")

    def run(name, script, *flags):
        print("Running", name, flush=True)
        task = subprocess.run([sys.executable, "-B", "-X", "utf8", str(script), *map(str, flags)],
                              cwd=REVIEW, env=env, text=True, encoding="utf-8", timeout=150,
                              stderr=subprocess.PIPE, stdout=subprocess.PIPE)
        (out / (name + ".log")).write_text(task.stderr + task.stdout, encoding="utf-8")
        if task.returncode:
            raise SystemExit(task.stderr[-2000:] + "\nSee " + str(out / (name + ".log")))
        return json.loads(task.stdout)

    report = dict(synthetic_only=True, real_smb=False, physical_devices=False,
                  kiosk_checkout=git(kiosk, "rev-parse", "HEAD"), desk_checkout=git(REVIEW, "rev-parse", "HEAD"),
                  kiosk_demo_tree=git(kiosk, "rev-parse", "HEAD:MicroCleaningVision/demo"),
                  kiosk_webui_tree=git(kiosk, "rev-parse", "HEAD:MicroCleaningVision/webui"),
                  desk_tree=git(REVIEW, "rev-parse", "HEAD:MicroCleaningVision/experiments/llm_preannotate"))
    for directory, paths in ((kiosk, ["demo", "webui", "microcleaning", "tools"]), (REVIEW, ["."])):
        if git(directory, "status", "--porcelain", "--untracked-files=all", "--", *paths):
            raise SystemExit(f"Uncommitted code in {directory}. Use the designated clean software checkouts.")
    report["independent"] = run("independent", HERE / "independent.py", "--kiosk", kiosk, "--workbench", REVIEW)
    report["reconnect"] = run("reconnect", "verify_capture.py", "--kiosk", kiosk,
                              "--screenshot", out / "reconnected.png")
    report["pages"] = run("pages", "verify_link.py", "--kiosk", kiosk, "--output", out / "pages")
    report["training_package"] = run("training", "verify_workflow.py")
    for key in ("reconnect", "pages", "training_package"):
        if report[key]["status"] != "PASS":
            raise SystemExit("Verification incomplete for " + key)
    if not (report["independent"]["passed"] and report["pages"]["operator_metadata_bound"]
            and report["pages"]["local_time_matches"] and not report["pages"]["receiver_issues"]):
        raise SystemExit("Missing or unexpected result")
    report["screenshots"] = {p.relative_to(out).as_posix(): sha256(p.read_bytes()).hexdigest()
                             for p in sorted(out.rglob("*.png"))}
    report["status"] = "PASS"
    (out / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("PASS", out / "summary.json")


if __name__ == "__main__":
    main()
