"""Verify published Git bytes independent of checkout newline conversion."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys


def git(*args):
    return subprocess.check_output(["git", "-C", str(Path(__file__).resolve().parents[2]), *args])


revision = sys.argv[1] if len(sys.argv) > 1 else "HEAD"
commit = git("rev-parse", "--verify", revision + "^{commit}").decode().strip()
rows = git("show", commit + ":acceptance/capture-live-1219/SHA256SUMS").decode("utf8").splitlines()
seen = set()
for row in rows:
    expected, name = row.split("  ", 1)
    if name in seen or sha256(git("show", commit + ":" + name)).hexdigest() != expected:
        sys.exit("Hash mismatch or duplicate: " + name)
    seen.add(name)
if not seen:
    sys.exit("Empty file inventory")
print(f"{commit}: {len(seen)} Git blobs verified")
