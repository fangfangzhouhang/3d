"""Check the completeness and bytes of the delivery at HEAD, independent of CRLF checkout."""
from hashlib import sha256
from pathlib import Path
from subprocess import check_output
import sys

ROOT = Path(__file__).resolve().parents[2]
BASE = "36bff0024b7c0e4c50401380254dd11300e87371"
MANIFEST = "acceptance/workflow-1219/SHA256SUMS.txt"


def git(*args):
    return check_output(["git", *args], cwd=ROOT)


def expected(staged=False):
    rev = [] if staged else ["HEAD"]
    stage = ["--cached"] if staged else []
    names = git("diff", *stage, "--name-only", "-z", BASE, *rev).decode("utf-8")
    rows = []
    for name in sorted(set(names.split("\0")) - {"", MANIFEST}):
        data = git("show", (":" if staged else "HEAD:") + name)
        rows.append(f"{sha256(data).hexdigest()}  {name}\n")
    return "".join(rows).encode("utf-8")


if __name__ == "__main__":
    if sys.argv[1:] == ["--write-from-index"]:
        (ROOT / MANIFEST).write_bytes(expected(staged=True))
    elif sys.argv[1:]:
        raise SystemExit("usage: verify_manifest.py [--write-from-index]")
    else:
        content = expected()
        if not content or git("show", "HEAD:" + MANIFEST) != content:
            raise SystemExit("Manifest mismatch")
        print(f"PASS: {len(content.splitlines())} Git blobs match SHA-256")
