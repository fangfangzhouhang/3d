"""Build a disposable fixture via the real HTTP handlers, then exercise Ultralytics."""
from contextlib import redirect_stdout, redirect_stderr
import argparse
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "MicroCleaningVision/experiments/llm_preannotate"))
from verify_loader import validate
from verify_workflow import check


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sam", action="store_true", help="also use local SAM on one synthetic input")
    args = parser.parse_args()
    out = io.StringIO()
    try:
        with TemporaryDirectory(prefix="mcv-release-") as scratch, redirect_stdout(out), redirect_stderr(out):
            root = Path(scratch)
            data, package = check(root / "模拟 Google Drive" / "大创数据库", args.sam)
            runtime = root / "loader"
            runtime.mkdir()
            loader = validate(data, str(runtime))
    except Exception:
        print(out.getvalue()[-1000:], file=sys.stderr)
        raise
    print(json.dumps(dict(workflow=package, ultralytics_loader=loader), indent=2))


if __name__ == "__main__":
    main()
