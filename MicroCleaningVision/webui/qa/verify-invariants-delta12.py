"""Delta 12 immutable-scope, raw checkout-byte and pinned Mock invariants."""
from pathlib import Path
import ast, hashlib, json, subprocess, sys

PROJECT = Path(__file__).resolve().parents[2]
ROOT = PROJECT.parent
sys.path.insert(0, str(PROJECT))
BASE = "8c1c1e09f883fba4aed7699760655c838ea0076c"
EVIDENCE = ROOT.parent / "delta12-evidence"
PRODUCTION_ALLOWED = {
    "MicroCleaningVision/demo/web_bridge.py",
    "MicroCleaningVision/webui/app.js",
    "MicroCleaningVision/webui/dataset-upload.js",
    "MicroCleaningVision/webui/styles.css",
}
QA_ALLOWED = lambda path: path.startswith("MicroCleaningVision/webui/qa/") and Path(path).suffix in {".py", ".mjs"}
DOCS_ALLOWED = {"MicroCleaningVision/webui/docs/dataset-upload-delta12.md"} | {
    f"MicroCleaningVision/webui/docs/report-upload-{state}-1920x1080-delta12.png"
    for state in ("local", "confirm", "uploading", "success")}


def git(*args):
    return subprocess.check_output(["git", "-c", "core.quotepath=false", *args], cwd=ROOT)


def checkout_bytes(path):
    return git("cat-file", "--filters", f"--path={path}", f"{BASE}:{path}")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def definitions(source):
    tree = ast.parse(source)
    result = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            result[node.name] = ast.dump(node, include_attributes=False)
    return result


def main():
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    branch = git("branch", "--show-current").decode().strip()
    tracked = git("diff", "--name-only", BASE, "--").decode().splitlines()
    forbidden = [path for path in tracked if path not in PRODUCTION_ALLOWED | DOCS_ALLOWED and not QA_ALLOWED(path)]
    if forbidden:
        raise AssertionError(f"Delta 12 modified paths outside the allowlist: {forbidden}")
    untracked = git("ls-files", "--others", "--exclude-standard").decode("utf-8").splitlines()
    bad_untracked = [path for path in untracked if path not in DOCS_ALLOWED and not QA_ALLOWED(path)]
    if bad_untracked:
        raise AssertionError(f"Untracked artifacts must stay outside the repository: {bad_untracked}")

    baseline_bridge = checkout_bytes("MicroCleaningVision/demo/web_bridge.py").decode("utf-8").replace("\r\n", "\n")
    current_bridge = (PROJECT / "demo/web_bridge.py").read_text(encoding="utf-8").replace("\r\n", "\n")
    old = '                return self._dataset_json(self.server.bridge.dataset.status(query["run_id"][0]))\n'
    new = ('                store = self.server.bridge.dataset\n'
           '                with store.lock:\n'
           '                    status = store.status(query["run_id"][0])\n'
           '                    manifest = json.loads((store.runs / status["run_id"] / "manifest.json").read_text(encoding="utf-8"))\n'
           '                    status.update(zip_bytes=len(store._zip(status)), file_count=len(manifest["files"]),\n'
           '                        dest_label=os.environ.get("MCV_DATASET_DEST_LABEL", r"D:\\ShareCache\\孙佳俊\\数据集\\触摸屏"))\n'
           '                return self._dataset_json(status)\n')
    if baseline_bridge.count(old) != 1 or baseline_bridge.replace(old, new, 1) != current_bridge:
        raise AssertionError("web_bridge.py changes extend beyond the dataset status response and destination-label environment read")

    from demo import web_bridge as current
    baseline_namespace = {"__name__": "baseline_web_bridge", "__file__": str(PROJECT / "demo/web_bridge.py")}
    exec(compile(baseline_bridge, "<baseline-web-bridge>", "exec"), baseline_namespace)
    pinned = ("PASS_RATE", "SPRAY_COVERAGE_RADIUS_MM", "MOCK_AREA_BEFORE", "MOCK_AREA_AFTER", "MOCK_TARGET_INITIAL_OFFSETS_MM")
    comparisons = []
    for name in pinned:
        before, after = baseline_namespace[name], getattr(current, name)
        if before != after:
            raise AssertionError(f"Pinned Mock value changed: {name}: {before!r} != {after!r}")
        comparisons.append({"item": name, "equal": True})
    before_defs, after_defs = definitions(baseline_bridge), definitions((PROJECT / "demo/web_bridge.py").read_text(encoding="utf-8"))
    unchanged = ("_area_verdict", "_target_history_entry", "_treatment_action", "_manual_enter", "_manual_state",
                 "treatment_action", "_treatment_target", "_refresh_treatment", "_sync_current_target", "_append_history")
    if any(before_defs.get(name) != after_defs.get(name) for name in unchanged):
        raise AssertionError("Pinned Mock/treatment behavior changed")
    protected_bytes = {}
    historical_eol_differences = []
    # All pre-existing files outside the four production edits are immutable.
    entries = git("ls-tree", "-r", BASE).decode("utf-8").splitlines()
    protected = [line.split("\t", 1)[1] for line in entries if line.split()[1] == "blob"
                 and line.split("\t", 1)[1] not in PRODUCTION_ALLOWED]
    for path in protected:
        before, after = checkout_bytes(path), (ROOT / Path(path)).read_bytes()
        equal = before == after
        if not equal and path.startswith("MicroCleaningVision/webui/docs/") and not path.endswith("interface-delta10.md"):
            # A clean checkout may retain historical LF evidence despite autocrlf.
            # Record this distinction; these files are not byte-level forbidden paths.
            if before.replace(b"\r\n", b"\n") != after.replace(b"\r\n", b"\n"):
                raise AssertionError(f"Historical evidence content changed: {path}")
            historical_eol_differences.append(path)
            continue
        protected_bytes[path] = {"equal": equal, "baselineSha256": sha(before), "currentSha256": sha(after)}
        if not equal:
            raise AssertionError(f"Protected raw checkout bytes changed: {path}")
    changed_docs = git("diff", "--name-only", BASE, "--", "MicroCleaningVision/webui/docs").decode().splitlines()
    changed_docs = [path for path in changed_docs if path not in DOCS_ALLOWED]
    if changed_docs:
        raise AssertionError(f"Committed Delta 11 docs/evidence must remain byte- and history-unchanged: {changed_docs}")
    result = {"status": "PASS", "baseCommit": BASE, "branch": branch,
              "changedProductionPaths": sorted(path for path in tracked if path in PRODUCTION_ALLOWED),
              "qaScripts": sorted(path for path in untracked if QA_ALLOWED(path)),
              "bridgeScope": "dataset status response enrichment only; includes environment-only destination label",
              "pinnedMockValues": comparisons, "pinnedMockFunctionsIdentical": list(unchanged),
              "protectedCheckoutBytes": protected_bytes, "historicalDocsDiffEmpty": True,
              "historicalEvidenceCheckoutEOLDifferences": historical_eol_differences,
              "evidence": "synthetic_ui_scenario", "physical_effect_verified": False}
    out = EVIDENCE / "invariants-delta12.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "PASS", "protectedFiles": len(protected_bytes), "changedProductionPaths": result["changedProductionPaths"], "report": str(out)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
