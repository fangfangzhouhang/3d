"""Double-click convenience entry for this Windows workstation."""
from pathlib import Path
import json
import os
import subprocess
import time
from urllib.request import build_opener, ProxyHandler
import webbrowser

URL = "http://127.0.0.1:8768/"
HERE = Path(__file__).resolve().parent
PROBE = Path(os.getenv("MCV_SAM_ROOT") or r"D:\大创\3d\MicroCleaningVision\experiments\probe_annotation")
PYTHON = PROBE / ".venv" / "Scripts" / "python.exe"


def running():
    try:
        with build_opener(ProxyHandler({})).open(URL + "api/state", timeout=3) as r:
            state = json.load(r)
        return state.get("local") is True and "items" in state and "capabilities" in state
    except (OSError, ValueError):
        return False


def main():
    if not running():
        if not PYTHON.is_file():
            raise SystemExit("未找到 SAM 环境，请设置 MCV_SAM_ROOT 指向 probe_annotation。")
        logs = Path(os.environ["LOCALAPPDATA"]) / "MicroCleaningVision/review-studio"
        logs.mkdir(parents=True, exist_ok=True)
        with (logs / "launcher.log").open("ab") as out:
            child = subprocess.Popen([str(PYTHON), "-B", "-X", "utf8", "-u", "server.py", "--tailscale"],
                                     cwd=HERE, stdout=out, stderr=out,
                                     creationflags=subprocess.CREATE_NO_WINDOW)
        for _ in range(60):
            if running():
                break
            if child.poll() is not None:
                raise SystemExit("未启动，请核对端口和日志 " + str(logs))
            time.sleep(0.5)
        else:
            raise SystemExit("服务仍未就绪，请核对日志 " + str(logs))
    webbrowser.open(URL)


if __name__ == "__main__":
    main()
