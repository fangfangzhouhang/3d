"""Compare every listed file with its committed Git blob (independent of autocrlf)."""
from hashlib import sha256
from pathlib import Path
from subprocess import check_output

base = Path(__file__).resolve().parent
repo = base.parents[1]
lines = (base / 'SHA256SUMS').read_text('utf8').splitlines()
for line in lines:
    expected, filename = line.split('  ', 1)
    data = check_output(['git', 'show', 'HEAD:' + filename], cwd=repo)
    if sha256(data).hexdigest() != expected:
        raise SystemExit('MISMATCH: ' + filename)
print('Verified', len(lines), 'committed files')
