"""Windows local kiosk supervisor. Never sends or replays motion commands."""
from __future__ import annotations
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

PROJECT = Path(__file__).resolve().parents[2]
# Keep both module and direct-script entrypoints supported.
if __package__ in (None, ""):
    from config import load_config
else:
    from .config import load_config

def health(port):
    try:
        with urlopen(f"http://127.0.0.1:{port}/api/health", timeout=.6) as response:
            data = json.load(response)
        return data if data.get("protocol") == "mcv-web-v1" and data.get("mode") == "mock" else None
    except (OSError, ValueError):
        return None

def edge_path(config):
    if config.get("browser"):
        path = Path(config["browser"])
        if not path.is_file():
            raise FileNotFoundError(path)
        return str(path)
    for base in (os.environ.get("PROGRAMFILES(X86)", ""), os.environ.get("PROGRAMFILES", "")):
        path = Path(base) / "Microsoft/Edge/Application/msedge.exe"
        if path.is_file():
            return str(path)
    raise FileNotFoundError("Microsoft Edge not found; configure browser in kiosk.json")

class Supervisor:
    def __init__(self, config, config_path, runtime):
        self.config, self.config_path, self.root = config, Path(config_path).resolve(), Path(runtime).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.control = self.root / "maintenance-command.json"
        self.exit_flag = self.root / "maintenance-exit.flag"
        self.bridge = self.browser = None
        self.session = None
        self.exiting = False
        self.log = (self.root / "launcher.log").open("a", encoding="utf-8")
        self.port = int(config.get("port", 8765))
        self.popen = subprocess.Popen

    def note(self, text):
        self.log.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
        self.log.flush()

    def start_bridge(self):
        command = [sys.executable, "-B", "-m", "demo.web_bridge", "--mock", "--port", str(self.port),
            "--output-root", str(self.root / "mock"), "--config", str(self.config_path),
            "--control-path", str(self.control)]
        self.bridge = self.popen(command, cwd=PROJECT, stdout=self.log, stderr=self.log,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if self.bridge.poll() is not None:
                raise RuntimeError("Bridge exited during startup; see launcher.log")
            info = health(self.port)
            if info:
                self.session = info["session"]
                self.note("Mock bridge ready: " + self.session)
                return
            time.sleep(.15)
        self.stop_process(self.bridge)
        raise RuntimeError("Bridge health timeout")

    def start_browser(self):
        self.browser = self.popen([edge_path(self.config),
            "--kiosk", f"http://127.0.0.1:{self.port}/", "--edge-kiosk-type=fullscreen",
            "--no-first-run", "--disable-session-crashed-bubble",
            "--overscroll-history-navigation=0",
            "--user-data-dir=" + str(self.root / "edge-profile")],
            stdout=self.log, stderr=self.log)
        self.note("Dedicated Edge kiosk started")

    @staticmethod
    def stop_process(process):
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)

    def close_browser(self):
        # Dedicated profile; terminate only descendants of the process we launched.
        if self.browser is not None and self.browser.poll() is None and os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(self.browser.pid), "/T", "/F"],
                capture_output=True, timeout=4, creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            self.stop_process(self.browser)
        self.browser = None

    def consume_control(self):
        if not self.control.is_file():
            return None
        try:
            data = json.loads(self.control.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        self.control.unlink(missing_ok=True)
        if data.get("session") != self.session:
            self.note("Ignored stale maintenance command")
            return None
        command = data.get("command")
        if command not in ("restart_ui", "exit", "reboot"):
            return None
        return command

    def step(self):
        command = self.consume_control()
        if command in ("exit", "reboot"):
            # Persist before closing children so the watchdog cannot resurrect them.
            self.exit_flag.write_text(command, encoding="utf-8")
            self.exiting = True
            self.close_browser()
            self.stop_process(self.bridge)
            self.note("Maintenance exit: " + command)
            if command == "reboot":
                subprocess.run(["shutdown", "/r", "/t", "10"], check=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return False
        if command == "restart_ui":
            self.close_browser()
            self.start_browser()
            return True
        if self.exit_flag.exists():
            self.exiting = True
            return False
        info = health(self.port)
        if self.bridge is None or self.bridge.poll() is not None or not info:
            self.note("Bridge lost; restarting process without replay")
            self.stop_process(self.bridge)
            self.start_bridge()
        elif info["session"] != self.session:
            raise RuntimeError("Unexpected service on kiosk port; refusing to manage it")
        if self.browser is None or self.browser.poll() is not None:
            self.note("Browser lost; restarting dedicated kiosk")
            self.start_browser()
        return True

    def run(self):
        if health(self.port):
            raise RuntimeError("Kiosk port already in use; refusing duplicate launcher")
        self.control.unlink(missing_ok=True)
        self.exit_flag.unlink(missing_ok=True)
        try:
            self.start_bridge()
            self.start_browser()
            while self.step():
                time.sleep(min(2, max(.2, float(self.config.get("heartbeat_seconds", 2)))))
        finally:
            self.close_browser()
            self.stop_process(self.bridge)
            self.log.close()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("kiosk.json"))
    parser.add_argument("--runtime", type=Path, default=PROJECT / "output" / "kiosk")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("This launcher targets Windows / Microsoft Edge")
    config, pin_warning = load_config(args.config)
    args.runtime.mkdir(parents=True, exist_ok=True)
    # OS releases this lock on crashes; no stale PID ownership guesses.
    import msvcrt
    with (args.runtime / "launcher.lock").open("a+b") as lock:
        lock.seek(0); lock.write(b"0"); lock.flush(); lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            parser.error("A kiosk launcher already owns this runtime directory")
        supervisor = Supervisor(config, args.config, args.runtime)
        if pin_warning:
            supervisor.note(pin_warning)
        supervisor.run()

if __name__ == "__main__":
    main()

