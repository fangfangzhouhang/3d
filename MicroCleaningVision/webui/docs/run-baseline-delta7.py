"""Run the pre-implementation Delta 7 suite and preserve raw UTF-8 output."""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys

PROJECT = Path(__file__).resolve().parents[2]
PARSER = argparse.ArgumentParser()
PARSER.add_argument("--log", default="baseline-gaming-delta7.log")
PARSER.add_argument("--verbose", action="store_true")
ARGS = PARSER.parse_args()
LOG = Path(__file__).with_name(ARGS.log)
if LOG.exists():
    raise SystemExit(f"Refusing to overwrite baseline log: {LOG}")
COMMAND = [sys.executable, "-B", "-m", "unittest", "discover", "-s", "test", "-p", "test*.py"]
if ARGS.verbose:
    COMMAND.append("-v")
result = subprocess.run(
    COMMAND,
    cwd=PROJECT,
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
)
LOG.write_bytes(result.stdout)
print(f"exit={result.returncode} log={LOG.name} bytes={len(result.stdout)}")
sys.exit(result.returncode)
