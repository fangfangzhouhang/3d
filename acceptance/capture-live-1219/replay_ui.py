"""Run only guarded kiosk UI suites. The browser is headless. Device I/O is forbidden."""
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys

ROOT = Path(__file__).resolve().parents[2]
TESTS = ["kiosk-entry", "capture-picker", "work-guidance", "z-soft-limit", "live-fullscreen",
         "autofocus-run", "light-controls", "real-jog-console", "light-capture", "ui-merge-navigation"]
out = Path(sys.argv[1]).resolve()
if out.is_relative_to(ROOT):
    sys.exit("Use a fresh directory outside the checkout.")
out.mkdir(parents=True, exist_ok=False)
guard = ROOT / "acceptance/power-focus-1214"
env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1",
           PYTHONPATH=os.pathsep.join(map(str, [guard, ROOT/"MicroCleaningVision"])),
           MCV_QA_PYTHON=sys.executable, MCV_DATA_DIR=str(out/"isolated"))
for key in ["ENTRY_OUTPUT", "LIVE_QA_OUTPUT", "Z_UI_OUTPUT", "GUIDANCE_OUTPUT",
            "PICKER_OUTPUT", "FOCUS_SCREEN_DIR", "MANUAL_OUTPUT"]:
    env["MCV_" + key] = str(out / ("focus" if key == "FOCUS_SCREEN_DIR" else "."))
for key in ("MCV_LAYOUT_BASELINE", "MCV_LAYOUT_OUTPUT", "MCV_LAYOUT_BASE"):
    env.pop(key, None)
sp.run([sys.executable, "-B", "-c", "import serial,serial.tools.list_ports as ports,sitecustomize as g; "
        "assert serial.Serial.open is g.blocked and ports.comports is g.empty"], check=True, env=env, cwd=ROOT)
tests = sys.argv[2:] or TESTS
if not set(tests) <= set(TESTS):
    sys.exit("Unknown test")
files = ["MicroCleaningVision/webui/qa/test-" + name + ".mjs" for name in tests]
cmd = ["node", "--test", "--test-reporter=tap", "--test-concurrency=1", *files]
with (out / "browser.tap").open("wb") as log:
    run = sp.run(cmd, stdout=log, stderr=sp.STDOUT, env=env, cwd=ROOT, timeout=720)
results = (out / "browser.tap").read_text(encoding="utf8", errors="replace")
clean = lambda s: re.sub(r"\s+#.*", "", s).strip()
cases = [clean(v) for v in results.splitlines() if re.match(r"^\s*(not )?ok \d+ ", v)]
counts = {k: int(v) for k, v in re.findall(r"^# (tests|pass|fail|cancelled|skipped) (\d+)", results, re.M)}
summary = dict(scope="Injected fixtures only", hardware="NOT_PERFORMED", exit_code=run.returncode, files=files,
               counts=counts, cases=cases)
(out / "ui.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf8")
print(counts, [v for v in cases if v.startswith("not ok")])
sys.exit(run.returncode or int(not counts or not counts.get("pass") or counts.get("fail", 1)))
