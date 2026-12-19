"""Verify the two release trees, joint context, capture code and SHA-256 inventory.

Run from the workbench checkout with the matching kiosk revision fetched.
Reads Git blobs to avoid differences in Windows working tree line endings.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import re

ROOT = Path(__file__).resolve().parents[2]
FOLDER = "acceptance/capture-live-1219/"
DESK_LIST = FOLDER + "SHA256SUMS.txt"
TOUCH_LIST = FOLDER + "TOUCH-SHA256SUMS.txt"
COMMON = ("GOAL.md", "STATUS.md", "DECISIONS.md", "HANDOFF.md", "INTEGRATION.md", "MUSE-DEPLOY.md")


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args])


def revision(ref):
    if not re.fullmatch(r"[0-9a-f]{40}", ref):
        raise SystemExit("Expected a full commit ID")
    git("cat-file", "-e", ref + "^{commit}")
    return ref


def inventory(base, ref, skip=None):
    git("merge-base", "--is-ancestor", revision(base), ref)
    names = git("diff", "--no-renames", "--name-only", "-z", base, ref).decode("utf-8").split("\0")
    files = sorted(set(names) - {"", skip})
    if not files:
        raise SystemExit("Empty delivery")
    records = []
    for name in files:
        if "\n" in name or "\r" in name:
            raise SystemExit("Unexpected file name")
        data = git("show", ref + ":" + name)
        records.append(f"{sha256(data).hexdigest()}  {name}\n")
    return "".join(records).encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", help="full commit ID, defaults to HEAD")
    parser.add_argument("--kiosk", help="full commit ID, defaults to the recorded kiosk delivery")
    args = parser.parse_args()
    desk = revision(args.workbench or git("rev-parse", "HEAD").decode().strip())
    release = json.loads(git("show", desk + ":" + FOLDER + "release.json"))
    touch = revision(args.kiosk or release["kiosk_delivery"])
    if touch != release["kiosk_delivery"]:
        raise SystemExit("Kiosk version does not match the paired release")
    for name in COMMON:
        path = ":context/" + name
        if git("show", touch + path) != git("show", desk + path):
            raise SystemExit("Joint context differs: " + name)
    for software, final, paths in [
            (release["desk_software"], desk, ["MicroCleaningVision/experiments/llm_preannotate"]),
            (release["kiosk_software"], touch, ["MicroCleaningVision"]) ]:
        git("merge-base", "--is-ancestor", revision(software), final)
        git("diff", "--exit-code", "--quiet", software, final, "--", *paths)
    pinned = revision(release["kiosk_product_commit"])
    git("merge-base", "--is-ancestor", pinned, touch)
    git("diff", "--exit-code", "--quiet", pinned, touch, "--", *(
        "MicroCleaningVision/" + name for name in ("demo", "tools", "webui", "microcleaning", "firmware")))
    counts = {}
    for name, ref, base in [(DESK_LIST, desk, release["desk_base"]),
                            (TOUCH_LIST, touch, release["kiosk_base"])]:
        content = inventory(base, ref, DESK_LIST if ref == desk else None)
        if git("show", desk + ":" + name) != content:
            raise SystemExit("SHA-256 mismatch: " + name)
        counts[name] = len(content.splitlines())
    print(json.dumps(dict(status="PASS", context_files=len(COMMON), workbench=desk, kiosk=touch,
                          files=counts), indent=2))


if __name__ == "__main__":
    main()
