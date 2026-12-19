"""Run isolated synthetic tests, real seed validation and a read-only archive audit."""
import os
from pathlib import Path
import subprocess
import sys

from launcher import HERE, PROBE, PYTHON


def run(command, env=None):
    print("> " + " ".join(str(part) for part in command), flush=True)
    subprocess.run(command, check=True, cwd=HERE, env=env)


if __name__ == "__main__":
    python = [str(PYTHON), "-B", "-X", "utf8"]
    run(python + ["-m", "unittest", "discover", "-s", "tests", "-p", "test*.py"])
    env = dict(os.environ)
    modules = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules"
    if modules.is_dir():
        env["NODE_PATH"] = str(modules) + os.pathsep + env.get("NODE_PATH", "")
    run(["node", "web/studio.contract.cjs"], env)
    run(python + ["verify_workflow.py"])
    run(python + ["validate_seed.py", "--probe", str(PROBE)])
    if "--offline-tests-only" not in sys.argv:
        run(python + ["review_audit.py"])
