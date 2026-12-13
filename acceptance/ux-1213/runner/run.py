"""Run the project's unchanged acceptance functions on a measured, isolated candidate."""
import argparse, hashlib, importlib.util, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT = HERE.parent / "mcv-kiosk-1213"
PW = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright"
CHROME = Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
def sha(s): return hashlib.sha256(s).hexdigest()

def collect_records(env, results, report):
    records = {}
    for index, root in enumerate(sorted(Path(env["TMPDIR"]).glob("mcv-six-*/bridge"))):
        for path in [root/"recheck.db", *sorted((root/"workflow-runs").glob("*/report.json")),
                     *sorted((root/"workflow-runs").glob("*/report.html")), *sorted((root/"workflow-runs").glob("*/sha256.json"))]:
            if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
                continue
            rel = Path("records") / str(index) / path.relative_to(root)
            (results/rel).parent.mkdir(parents=True,exist_ok=True)
            data = path.read_bytes()
            (results/rel).write_bytes(data)
            records[rel.as_posix()] = sha(data)
    report["record_excerpts_sha256"] = records

def make_copy(repo, target, results):
    if (repo/"source-sha256.json").is_file() and (repo/"replay-source").is_dir():
        src_root=repo/"replay-source"
        previous=json.loads((repo/"summary.json").read_bytes())
        manifest=(repo/"source-sha256.json").read_bytes()
        if sha(manifest)!=previous["source_manifest_sha256"]:
            raise ValueError("Frozen manifest changed")
        files=json.loads(manifest)
        for rel, expected in files.items():
            src, dst = src_root/rel, target/rel
            if not src.resolve().is_relative_to(src_root) or not dst.resolve().is_relative_to(target):
                raise ValueError("Invalid path "+rel)
            if expected=="deleted": continue
            data=src.read_bytes()
            if sha(data)!=expected: raise ValueError("Changed frozen input "+rel)
            dst.parent.mkdir(parents=True,exist_ok=True)
            dst.write_bytes(data)
        (results/"source-sha256.json").write_bytes(manifest)
        shutil.copyfile(repo/"source-status.txt",results/"source-status.txt")
        subprocess.run(["git","init","-q",str(target)],check=True)
        return {"base_commit":previous["base_commit"],"source_manifest_sha256":sha(manifest),
                "source_paths":len(files),"frozen_replay":True}
    def git(*args):
        return subprocess.check_output(["git","--no-optional-locks","-C",str(repo),*args]).decode("utf-8")
    def names():
        paths = [r.split("\t",1)[1] for r in git("ls-files","--stage","-z").split("\0") if r and not r.startswith("160000 ")]
        extra = [p for p in git("ls-files","--others","--exclude-standard","-z","--","MicroCleaningVision").split("\0") if p and p.endswith((".js",".mjs",".py",".css",".html",".svg",".json",".png",".webp",".woff2")) and p.startswith(("MicroCleaningVision/webui/","MicroCleaningVision/demo/","MicroCleaningVision/test/","MicroCleaningVision/microcleaning/"))]
        return sorted(set(paths+extra))
    files, digest = names(), {}
    head = git("rev-parse","HEAD").strip()
    for rel in files:
        src, dst = repo / rel, target / rel
        if src.is_symlink() or not src.resolve().is_relative_to(repo) or not dst.resolve().is_relative_to(target):
            raise ValueError("Invalid path " + rel)
        if not src.exists():
            digest[rel] = "deleted"
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        data = src.read_bytes()
        digest[rel] = sha(data)
        dst.write_bytes(data)
    if names() != files or git("rev-parse","HEAD").strip() != head:
        raise ValueError("Source changed during copy")
    for rel,d in digest.items():
        src = repo/rel
        if (sha(src.read_bytes()) if src.exists() else "deleted") != d: raise ValueError("Changed during copy: "+rel)
    manifest = json.dumps(digest,sort_keys=True,ensure_ascii=False,indent=2).encode()
    (results / "source-sha256.json").write_bytes(manifest)
    (results / "source-status.txt").write_text(git("status","--short","--untracked-files=all"),encoding="utf-8")
    subprocess.run(["git","init","-q",str(target)],check=True)
    return {"base_commit":head, "source_manifest_sha256":sha(manifest), "source_paths":len(files)}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("stage",choices=["check","freeze","browser","full","web","photo","camera","replay","synthetic","python","http","limits","bridge"])
    parser.add_argument("--failed-from",type=Path,help="Existing python.xml for precise identity replay")
    parser.add_argument("--repo",type=Path,default=DEFAULT)
    parser.add_argument("--script",default="webui/qa/six-step.mjs")
    parser.add_argument("--ascii-scratch",action="store_true",
                        help="Put only temporary copies and test data under the system ASCII temp folder.")
    args=parser.parse_args()
    repo=args.repo.resolve()
    if any((p/".git").exists() for p in [HERE,*HERE.parents]): raise ValueError("QA must stay outside Git")
    os.environ.setdefault("MCV_PLAYWRIGHT_PATH",str(PW))
    os.environ.setdefault("MCV_QA_BROWSER",str(CHROME))
    results=Path(tempfile.mkdtemp(prefix=args.stage+"-",dir=HERE))
    scratch_parent=Path(tempfile.gettempdir()).resolve() if args.ascii_scratch else results
    if args.ascii_scratch and (not str(scratch_parent).isascii() or
            any((p/".git").exists() for p in [scratch_parent,*scratch_parent.parents])):
        parser.error("Set a clean ASCII system temp location outside Git")
    print("Evidence:",results,flush=True)
    report={"mode":"mock","stage":args.stage,"status":"running","stages":{},
            "ascii_scratch":args.ascii_scratch}
    def save(): (results/"summary.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    try:
        with tempfile.TemporaryDirectory(prefix="mcv-ux-qa-",dir=scratch_parent) as scratch:
            temp=Path(scratch)
            target=temp/"src"
            project=target/"MicroCleaningVision"
            report.update(make_copy(repo,target,results))
            if args.stage=="freeze":
                shutil.copytree(target,results/"replay-source",ignore=shutil.ignore_patterns(".git"))
            verify=target/"acceptance/verify-six-step.py"
            spec=importlib.util.spec_from_file_location("mcv_verify",verify)
            runner=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(runner)
            names=runner.baseline()
            env,versions=runner.environment(temp,project,results)
            report.update(versions=versions.splitlines(),baseline=len(names))
            print(versions,flush=True)
            save()
            script=(project/args.script).resolve()
            if not script.is_relative_to(project/"webui/qa") or script.suffix!=".mjs":
                raise ValueError("Only local QA modules may be selected")
            subprocess.run(["node","--check",str(script)],cwd=project,env=env,check=True)
            if args.stage=="full":
                runner.run_all(project,results,env,names,report,save)
                collect_records(env,results,report)
            elif args.stage in ("photo","camera","replay","synthetic","python","http","bridge"):
                log=results/(args.stage+".log")
                xml=results/(args.stage+".xml")
                cases = (["test/test_mv_camera.py::test_real_capture_rejects_fallback_after_disconnect"]
                         if args.stage=="photo" else ["test/test_mv_camera.py","test/test_web_bridge_capture.py",
                             "test/test_capture_categories.py","test/test_capture_store.py","webui/qa/test_dataset_status_delta12.py"])
                if args.stage=="replay":
                    previous=runner.ElementTree.parse(args.failed_from).findall(".//testcase")
                    cases=[]
                    for t in previous:
                        if t.find("failure") is None and t.find("error") is None: continue
                        pieces=t.attrib["classname"].split(".")
                        last=pieces.pop() if pieces[-1][0].isupper() else None
                        node="/".join(pieces)+".py"+("::"+last if last else "")+"::"+t.attrib["name"]
                        if not node.startswith("test/") or ".." in node or "\\" in node: raise ValueError(node)
                        cases.append(node)
                    assert cases
                    report["replay_cases"]=cases
                if args.stage=="synthetic":
                    cases=["-s","test/vision/test_xy_calibration.py","test/vision/test_xy_registration.py",
                           "test/vision/test_recheck_ledger.py","test/test_autofocus_scoring.py","test/test_stitch_alignment.py"]
                if args.stage=="python": cases=["test"]
                if args.stage=="http": cases=["webui/qa/test_dataset_status_delta12.py"]
                if args.stage=="bridge":
                    cases=["test/test_web_bridge.py","test/test_web_bridge_light.py",
                           "test/test_web_bridge_arm_session.py","test/test_web_bridge_knob_fix.py",
                           "test/test_workflow_archive.py","test/test_kiosk_six.py","test/test_scale_scan_guard_and_report.py"]
                with log.open("wb") as stream:
                    proc=subprocess.run([sys.executable,"-m","pytest","-q","--tb=short",
                        *cases,
                        f"--junitxml={xml}"],cwd=project,env=env,stdout=stream,stderr=subprocess.STDOUT,timeout=1800)
                print(log.read_text(encoding="utf-8",errors="replace")[-2600:],flush=True)
                report["returncode"]=proc.returncode
                if proc.returncode: raise ValueError(args.stage+" exited "+str(proc.returncode))
                report[args.stage]=runner.check_junit(xml,minimum=(2,0))
                if args.stage=="python": report[args.stage]=runner.check_junit(xml,names,(1159,412))
                if args.stage=="http": report[args.stage]=runner.check_junit(xml,minimum=(4,7))
                if args.stage=="replay":
                    assert report[args.stage]["main"]==len(cases)
                    ids={t.attrib["classname"]+"::"+t.attrib["name"] for t in runner.ElementTree.parse(xml).findall(".//testcase")}
                    wanted={t.attrib["classname"]+"::"+t.attrib["name"] for t in previous
                            if t.find("failure") is not None or t.find("error") is not None}
                    assert ids==wanted
                if args.stage=="synthetic":
                    report[args.stage].update(runner.check_synthetic(log.read_text(encoding="utf8",errors="replace")))
            elif args.stage in ("browser","web","limits"):
                log=results/(args.stage+".log")
                cmd=["node",str(script)]
                if args.stage=="web":
                    files=sorted(str(p.relative_to(project)) for p in (project/"webui/qa").glob("test-*.mjs"))
                    cmd=["node","--test","--test-concurrency=1","--test-reporter=tap",*files]
                if args.stage=="limits":
                    cmd=["node","--test","--test-concurrency=1","--test-reporter=tap",
                         "--test-name-pattern=Real console Z limit indicators show only fitted axis independently",
                         "webui/qa/test-real-jog-console.mjs"]
                with log.open("wb") as stream:
                    proc=subprocess.run(cmd,cwd=project,env=env,stdout=stream,stderr=subprocess.STDOUT,timeout=1800)
                print(log.read_text(encoding="utf-8",errors="replace")[-2000:],flush=True)
                report["returncode"]=proc.returncode
                report["screens_sha256"]={p.name:sha(p.read_bytes()) for p in (results/"screens").glob("*.png")}
                for path in Path(env["TMPDIR"]).glob("mcv-six-*/failure.png"):
                    shutil.copyfile(path,results/"failure.png")
                collect_records(env,results,report)
                if proc.returncode: raise ValueError(args.stage+" exited "+str(proc.returncode))
                if args.stage=="web": report["web"]=runner.check_web(log.read_text(encoding="utf-8",errors="replace"))
                if args.stage=="limits": assert "# pass 1\n" in log.read_text(encoding="utf-8",errors="replace")
    except Exception as exc:
        report.setdefault("first_failure",args.stage)
        report["error"]=repr(exc)
        print(repr(exc),file=sys.stderr)
    report["status"]="failed" if "first_failure" in report else "passed"
    save()
    print(report["status"],results/"summary.json")
    return int(report["status"]!="passed")

if __name__=="__main__": sys.exit(main())
