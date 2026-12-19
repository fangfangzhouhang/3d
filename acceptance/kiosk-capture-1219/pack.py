"""Package only the offline prototype and inspectable evidence. Never include a live library."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / "SHA256SUMS.txt"
FILES = """
.gitattributes DELIVERY.md 接入计划与体验说明.md 微觅智造-六步触屏.html 原版与新版对照.html 选片与入库对照.html
baseline.json capture_checks.json checks.json exchange_checks.json inbox_checks.json paired_evidence.json selection_checks.json
build.py check_gallery.cjs gallery.py optics.js pack.py preparation.css preparation.js prototype.css run_demo.cmd run_demo.py
selection.js test.cjs test_capture.cjs test_exchange.py test_selection.cjs touch_exchange.py verify_inbox.py workbench-port.js workflow.js
""".split()


def read(file):
    return json.loads((ROOT / file).read_text(encoding="utf8"))


def ensure(ok, name):
    if not ok:
        raise RuntimeError(name)


def checks():
    for f, n in (("checks.json", 11), ("capture_checks.json", 2), ("selection_checks.json", 4)):
        doc = read(f)
        ensure(len(doc["checks"]) == n and not doc["network"] and not doc["errors"], f)
        ensure(all(not (r["clipped"] or r["tiny"]) for r in doc["sizes"]), "screen geometry " + f)
    for f, n in (("inbox_checks.json", 5), ("exchange_checks.json", 13)):
        doc = read(f)
        ensure(len(doc["checks"]) == n and doc["status"] == "PASS"
               and all(item["status"] == "PASS" for item in doc["checks"].values()), f)
    pair = read("paired_evidence.json")
    r = pair["receipt"]
    def key(items):
        return sorted((p["file"], p["sha256"]) for p in items)
    ensure(pair["selected"] == [1, 3, 5] and pair["raw_bytes_identical"] and pair["five_visible"]
           and not pair["real_device"] and not pair["real_archive"] and pair["replay_added"] == 0
           and r["status"] == "received" and r["submission_id"] == pair["submission_id"]
           and r["group_id"] == pair["group_id"] and r["count"] == 3
           and all(i["status"] == "pending" and i["group"] == pair["group_id"] for i in pair["catalog"])
           and key(r["photos"]) == key(pair["selection_manifest"]) ==
           sorted((i["name"], i["hash"]) for i in pair["catalog"]), "cross-check")
    ensure(len(read("baseline.json")["source_sha256"]) == 17, "source pins")
    return pair["submission_id"]


def manifest():
    lines = MANIFEST.read_text(encoding="utf8").splitlines()
    hashes = {}
    for line in lines:
        h, file = line.split("  ", 1)
        path = (ROOT / file).resolve()
        ensure(path.is_relative_to(ROOT) and file not in hashes, file)
        ensure(sha256(path.read_bytes()).hexdigest() == h, file)
        hashes[file] = h
    ensure(set(FILES) <= hashes.keys(), "incomplete")
    return hashes


def main():
    sid = checks()
    if sys.argv[1:] == ["--check"]:
        print("Verified", len(manifest()), "files. Submission", sid)
        return
    ensure(not sys.argv[1:], "usage: python pack.py [--check]")
    screens = [p for p in (ROOT / "预览").glob("*.png")
               if p.name[0].isdigit() and p.name.endswith(("-800.png", "-1100.png"))]
    screens += [ROOT / "预览" / n for n in ("01a-手动粗调-1920.png", "01g-全屏-1920.png",
               "03c-叠加-1920.png", "05-复检-1920.png", "06-报告-1920.png", "原版与新版对照-1280.png")]
    files = FILES + [p.relative_to(ROOT).as_posix() for p in screens]
    ensure(len(files) == len(set(files)), "duplicate entry")
    lines = [sha256((ROOT / f).read_bytes()).hexdigest() + "  " + f for f in sorted(files)]
    MANIFEST.write_text("\n".join(lines) + "\n", encoding="utf8", newline="\n")
    hashes = manifest()
    out = ROOT / "微觅智造-触屏与选片联调.zip"
    with ZipFile(out, "w", ZIP_DEFLATED, compresslevel=6) as outzip:
        for name in [*hashes, MANIFEST.name]:
            outzip.write(ROOT / name, name)
    with ZipFile(out) as z:
        ensure(z.testzip() is None and z.read(MANIFEST.name) == MANIFEST.read_bytes(), "zip contents")
        for k, h in hashes.items():
            ensure(sha256(z.read(k)).hexdigest() == h, k)
    print("Verified", len(hashes), "files.", out.stat().st_size, "bytes.", sha256(out.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
