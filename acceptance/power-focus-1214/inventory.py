"""Compare each changed file to the delivered manual-focus baseline. Never modifies Git."""
import collections
import json
import subprocess
import sys
from pathlib import Path
BASE = 'fee6c5640b15300e0282ed507fa43ebb9b9d968a'
ROOT = Path(__file__).resolve().parents[2]
PREFIX = 'acceptance/power-focus-1214/'

def category(path):
    if path.endswith('.md') or path.endswith('project_state.yaml'):
        return 'documentation'
    if path.startswith(PREFIX):
        if path.endswith(('.sh', '.py', '.ps1', '.c', '.cjs')):
            return 'acceptance_tools'
        if path.endswith('.gitattributes'):
            return 'git_rules'
        return 'evidence'
    if any(marker in path for marker in ('/test/', '/Tests/', '/webui/qa/')):
        return 'tests'
    if not path.startswith('MicroCleaningVision/'):
        raise ValueError(path)
    return 'production'

def inventory(staged=False):
    cmd = ['git','--no-optional-locks','diff','--no-renames','--numstat','-z']
    cmd += ['--cached', BASE] if staged else [BASE, 'HEAD']
    raw = subprocess.check_output(cmd, cwd=ROOT)
    rows = []
    totals = collections.defaultdict(lambda: dict(files=0, added=0, deleted=0, binary=0))
    for entry in raw.decode().strip('\0').split('\0'):
        plus, minus, path = entry.split('\t', 2)
        kind = category(path)
        item = totals[kind]
        item['files'] += 1
        binary = plus == '-'
        item['binary'] += int(binary)
        if not binary:
            item['added'] += int(plus)
            item['deleted'] += int(minus)
        rows.append(dict(path=path, category=kind, added=None if binary else int(plus),
                         deleted=None if binary else int(minus)))
    return dict(base=BASE, comparison='git diff --numstat --no-renames', totals=dict(totals), files=rows)

if __name__=='__main__':
    if sys.argv[1:] not in ([], ['--index']):
        raise SystemExit('usage: inventory.py [--index]')
    print(json.dumps(inventory('--index' in sys.argv), ensure_ascii=False, indent=2))
