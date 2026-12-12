"""Read-only commit and runtime checks. No access to remotes or author delivery records."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import cv2
import numpy
import pytest
import serial
from check import BASE, CASES

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--workspace',type=Path,default=Path('/workspace'))
args = parser.parse_args()
print(json.dumps(dict(platform=sys.platform,python=sys.version.split()[0],opencv=cv2.__version__,
                      numpy=numpy.__version__,pytest=pytest.__version__,pyserial=serial.__version__)))
for (name,revision),prior in zip(CASES.items(),('aec12cf','bd15867','c7a9f51','f4ec9a5'),strict=True):
    local=args.workspace/name
    tree=local if (local/'.git').exists() else args.workspace
    def git(*options):
        return subprocess.check_output(['git','--no-optional-locks','-C',tree,*options],text=True).strip()
    assert git('rev-parse',revision)==revision
    git('merge-base','--is-ancestor',BASE,revision)
    git('merge-base','--is-ancestor',prior,revision)
    project='MicroCleaningVision/'
    markers=[project+'firmware',project+'microcleaning/control_system',project+'webui']
    matches={p:git('diff','--name-only',BASE,revision,'--',p)=='' for p in markers}
    rows=git('diff','--name-only',BASE,revision,'--',project+'test').splitlines()
    btests=set(git('ls-tree','--name-only','-r',BASE,'--',project+'test').splitlines())
    print(json.dumps(dict(branch=git('branch','--show-current'),head_at_check=git('rev-parse','HEAD'),
             reviewed_commit=revision,baseline=BASE,prior=git('rev-parse',prior),
             baseline_and_prior_ancestors=True,unchanged=matches,base_tests_modified=sorted(btests.intersection(rows))),
             sort_keys=True))
