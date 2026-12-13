"""Read-only evidence check. Produces an additional provenance and failure summary."""
import argparse,hashlib,json,re,sqlite3
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

parser=argparse.ArgumentParser()
parser.add_argument("result",type=Path)
parser.add_argument("--repo",type=Path,required=True)
parser.add_argument("--revision",type=Path)
args=parser.parse_args()
r=args.result.resolve()
def digest(data): return hashlib.sha256(data).hexdigest()
def read(p): return json.loads(p.read_bytes())
state=read(r/"summary.json")
files=read(r/"source-sha256.json")
manifest_hash=digest((r/"source-sha256.json").read_bytes())
assert manifest_hash==state["source_manifest_sha256"]
raw=(args.repo/"acceptance/baseline-b748f3d.txt").read_text(encoding="utf8")
assert digest(raw.encode())=="d60a25d3c0b8fc661b66c4a1499b32f38704c7835d4764ce4896e5978ca63a13"
baseline=set(raw.splitlines())
assert len(baseline)==974
meta={"stage":state["stage"],"status":state["status"],"source_manifest_sha256":manifest_hash,
      "ascii_scratch":state.get("ascii_scratch",False),"junit":{}}
if args.revision:
    version=read(args.revision)
    assert digest(json.dumps(version["files"],sort_keys=True).encode())==version["app_content_sha256"]
    meta["app_content_sha256"]=version["app_content_sha256"]
    meta["app_paths"]=len(version["files"])
    meta["app_mismatch"]=[k for k,v in version["files"].items() if files.get("MicroCleaningVision/"+k)!=v]
for p in sorted(r.glob("*.xml")):
    suites=ElementTree.parse(p).findall("testsuite")
    cases=[t for suite in suites for t in suite.findall("testcase")]
    ids=[t.attrib.get("classname","")+"::"+t.attrib["name"] for t in cases]
    errors=[]
    for testcase,case_id in zip(cases,ids):
        for tag in ("failure","error","skipped"):
            for entry in testcase.findall(tag):
                text=entry.text or ""
                locations=re.findall(r"(?m)^([a-zA-Z._/\-\\0-9]+\.py:\d+):",text)
                errors.append({"id":case_id,"type":tag,"locations":locations,
                               "opencv_imwrite":"cv2.imwrite" in text or "cv2.imwrite" in entry.attrib.get("message",""),
                               "opencv_imread":"cv2.imread" in text or "cv2.imread" in entry.attrib.get("message","")})
    row={"total":sum(int(s.attrib["tests"]) for s in suites),
         "main":len(ids),"unique":len(set(ids)),"failures":len(errors),"errors":errors}
    row["subtests"]=row["total"]-row["main"]
    row["failure_groups"]=dict(Counter(e["id"].split("::")[0] for e in errors))
    if p.name=="python.xml":
        row["baseline_present"]=len(baseline.intersection(ids))
        row["baseline_missing"]=sorted(baseline.difference(ids))
        row["baseline_failing"]=sorted(baseline.intersection(e["id"] for e in errors))
    meta["junit"][p.stem]=row
    print(p.name,{k:v for k,v in row.items() if k not in ("errors","baseline_missing","baseline_failing")})
for k,kind in (("screens_sha256","screens"),("record_excerpts_sha256",".")):
    evidence=state.get(k,{})
    meta[k+"_count"]=len(evidence)
    meta[k+"_mismatch"]=[name for name,h in evidence.items() if digest((r/kind/name).read_bytes())!=h]
    print(k,len(evidence),meta[k+"_mismatch"])
print("app mismatches",meta.get("app_mismatch"))
print("status",state["status"])
records=r/"records"
if records.exists():
    reports=[]
    for file in sorted(records.rglob("report.json")):
        doc=read(file)
        proof=read(file.parent/"sha256.json")
        checks={name:digest((file.parent/name).read_bytes())==proof[name] for name in ("report.json","report.html")}
        recheck=doc.get("recheck") or {}
        reports.append(dict(mode=doc.get("mode"),status=doc.get("status"),
                            pump_connected=doc.get("spray",{}).get("pump_connected"),
                            physical_effect_verified=doc.get("physical_effect_verified"),
                            choices=[a["choice"] for a in recheck.get("decisions",[])],
                            visits=len(recheck.get("visits",[])),checks=checks))
    ledgers=[]
    for path in sorted(records.rglob("recheck.db")):
        con=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
        try:
            ledgers.append(dict(rounds=con.execute("SELECT count(*) FROM rounds").fetchone()[0],
                                images=con.execute("SELECT count(*) FROM images").fetchone()[0],
                                integrity=con.execute("PRAGMA integrity_check").fetchone()[0]))
        finally: con.close()
    print("reports",reports,"ledgers",ledgers)
    (r/"report-audit.json").write_text(json.dumps(dict(reports=reports,ledgers=ledgers),indent=2),encoding="utf8")
(r/"audit-counts.json").write_text(json.dumps(meta,indent=2,ensure_ascii=False),encoding="utf-8")
