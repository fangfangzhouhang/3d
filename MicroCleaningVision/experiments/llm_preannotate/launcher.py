"""Double-click convenience entry for this Windows workstation."""
import argparse
from pathlib import Path
import json
import os
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler
import webbrowser

URL = "http://127.0.0.1:8768/"
HERE = Path(__file__).resolve().parent
PROBE = Path(os.getenv("MCV_SAM_ROOT") or r"D:\大创\3d\MicroCleaningVision\experiments\probe_annotation")
PYTHON = PROBE / ".venv" / "Scripts" / "python.exe"


def status():
    """Read a local, non-sensitive health record. Do not silently reuse an old service."""
    try:
        with build_opener(ProxyHandler({})).open(URL + "api/receiver", timeout=3) as r:
            state = json.load(r)
    except (HTTPError, ValueError) as exc:
        raise SystemExit("8768 上的服务未提供新版收件状态。请先核对并退出旧版工作台。") from exc
    except OSError:
        return None
    if not (isinstance(state, dict) and state.get("protocol") == "mcv-workbench-receipt-v1"
            and state.get("selection_only") is True and state.get("production") is True):
        raise SystemExit("8768 服务不是此机的正式选片收件器，请核对版本和审核库。")
    if state.get("watch_active") is not True:
        raise SystemExit("工作台没有启动自动收件，请核对 --watch 参数和工作台进程。")
    return state


def main():
    parser = argparse.ArgumentParser(description="审核工作台与自动收件")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="只核对本机服务，不启动或读取照片")
    mode.add_argument("--background", action="store_true", help="登录后自动收件，不打开浏览器或专网端口")
    args = parser.parse_args()
    current = status()
    if args.check:
        if not current:
            raise SystemExit("本机收件器未就绪。请核对启动日志和 Google Drive。")
        print(json.dumps(current, ensure_ascii=False))
        if not current["ready"] or current["issues"]:
            raise SystemExit("收件器尚未就绪或有待处理项，请检查触屏收件页。")
        return
    if current is None:
        if not PYTHON.is_file():
            raise SystemExit("未找到 SAM 环境，请设置 MCV_SAM_ROOT 指向 probe_annotation。")
        logs = Path(os.environ["LOCALAPPDATA"]) / "MicroCleaningVision/review-studio"
        logs.mkdir(parents=True, exist_ok=True)
        with (logs / "launcher.log").open("ab") as out:
            command = [str(PYTHON), "-B", "-X", "utf8", "-u", "server.py", "--watch", "60"]
            if not args.background:
                command.append("--tailscale")
            child = subprocess.Popen(command, cwd=HERE, stdout=out, stderr=out,
                                     creationflags=subprocess.CREATE_NO_WINDOW)
        for _ in range(60):
            if status():
                break
            if child.poll() is not None:
                raise SystemExit("未启动，请核对端口和日志 " + str(logs))
            time.sleep(0.5)
        else:
            raise SystemExit("服务仍在等待，请核对 Drive 和日志 " + str(logs))
    if not args.background:
        webbrowser.open(URL)


if __name__ == "__main__":
    main()
