"""Windows local kiosk supervisor. Never sends or replays motion commands."""
from __future__ import annotations
import argparse
import hashlib
import hmac
import http.client
import secrets
import socket
import json
import os
import subprocess
import sys
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
# Keep both module and direct-script entrypoints supported.
if __package__ in (None, ""):
    from config import load_config
    from local_volume import require_local_volume
else:
    from .config import load_config
    from .local_volume import require_local_volume

def health(port):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=.6)
    try:
        connection.request("GET", "/api/health")
        response = connection.getresponse()
        if response.status != 200:
            return None
        data = json.loads(response.read(4096))
        if (isinstance(data, dict) and data.get("protocol") == "mcv-web-v1"
                and data.get("mode") in ("mock", "real") and data.get("session")):
            return data
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        connection.close()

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
    def __init__(self, config, config_path, runtime, *, real=False, serial_port=None, output_root=None):
        self.mode = "real" if real else "mock"
        self.serial_port = serial_port
        require_local_volume(runtime)
        require_local_volume(output_root or (PROJECT / "output" / "web_kiosk" if real else runtime))
        self.output_root = (Path(output_root).resolve() if output_root else
                            PROJECT / "output" / "web_kiosk" if real else Path(runtime).resolve() / "mock")
        self.owner = None
        self._command_key = None
        self.profile = Path(runtime).resolve() / ("edge-" + secrets.token_hex(8))
        self.health_lost = False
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
        tag = secrets.token_hex(24)
        self._command_key = tag.encode()
        self.owner = hashlib.sha256(self._command_key).hexdigest()
        command = [sys.executable, "-B", "-m", "demo.web_bridge", "--" + self.mode, "--port", str(self.port),
            "--output-root", str(self.output_root), "--config", str(self.config_path),
            "--control-path", str(self.control)]
        if self.mode == "real" and self.serial_port:
            command.extend(["--serial-port", self.serial_port])
        self.bridge = self.popen(command, cwd=PROJECT, stdout=self.log, stderr=self.log,
            env=dict(os.environ, MCV_KIOSK_INSTANCE=tag),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        deadline = time.monotonic() + 10
        while self.mode == "real" or time.monotonic() < deadline:
            if self.mode == "real" and time.monotonic() >= deadline:
                # Do not orphan a slow physical bridge or start a second copy.
                self.note("Waiting for the original real bridge to finish starting")
                deadline = time.monotonic() + 30
            if self.bridge.poll() is not None:
                raise RuntimeError("Bridge exited during startup; see launcher.log")
            info = health(self.port)
            if info:
                self.check_identity(info)
                self.session = info["session"]
                self.note(self.mode + " bridge ready")
                return
            time.sleep(.15)
        raise RuntimeError("Bridge health timeout")

    def check_identity(self, info):
        if self.owner and (info.get("mode") != self.mode or info.get("bridge_pid") != self.bridge.pid
                           or info.get("launcher_instance") != self.owner):
            raise RuntimeError("Unexpected service on kiosk port; refusing to manage it")

    def start_browser(self):
        self.browser = self.popen([edge_path(self.config),
            "--kiosk", f"http://127.0.0.1:{self.port}/", "--edge-kiosk-type=fullscreen",
            "--no-first-run", "--disable-session-crashed-bubble",
            "--overscroll-history-navigation=0",
            "--user-data-dir=" + str(self.profile)],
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
        """Only acknowledge closure after the dedicated child's own exit receipt."""
        process = self.browser
        if process is None:
            return True
        reason = None
        try:
            if process.poll() is None:
                if os.name == "nt":
                    # Never rediscover a browser by name or retry a saved PID.
                    result = subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                        capture_output=True, timeout=4, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    if result.returncode:
                        reason = f"taskkill exit {result.returncode}"
                    else:
                        process.wait(timeout=2)  # Forced browser exits may be nonzero.
                else:
                    self.stop_process(process)
                if process.poll() is None and not reason:
                    reason = "process still active"
        except subprocess.TimeoutExpired:
            reason = "timeout"
        except OSError:
            reason = "OS error"
        if reason:
            self.note(f"WARNING: browser closure unconfirmed ({reason}). "
                      "If still visible, manually close only the dedicated kiosk window.")
            return False
        self.browser = None
        return True

    def consume_control(self):
        if not self.control.is_file():
            return None
        # Claim one complete command. Reading and then unlinking the public
        # path could discard a newer exit while processing an older UI restart.
        claimed = self.root / ("command-" + secrets.token_hex(12) + ".processing")
        try:
            self.control.rename(claimed)
        except OSError:
            return None
        try:
            data = json.loads(claimed.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        finally:
            claimed.unlink(missing_ok=True)
        if not isinstance(data, dict) or not self.session or data.get("session") != self.session:
            self.note("Ignored stale maintenance command")
            return None
        command = data.get("command")
        if command not in ("restart_ui", "exit", "reboot"):
            return None
        if self._command_key:
            # The public session identifier does not grant maintenance access.
            expected = hmac.digest(self._command_key, f"{self.session}:{command}".encode(), "sha256").hex()
            signature = data.get("signature")
            if (not isinstance(signature, str) or not signature.isascii()
                    or not hmac.compare_digest(signature, expected)):
                self.note("Ignored unverified launcher command")
                return None
        return command

    def step(self):
        command = self.consume_control()
        if command in ("exit", "reboot"):
            # Persist before closing children so the watchdog cannot resurrect them.
            self.exit_flag.write_text(command, encoding="utf-8")
            self.exiting = True
            # A hosted bridge sends its HTTP reply, stops accepting intents and
            # releases camera, journals and controllers before returning. Never
            # kill it during that drain. A failed drain must never reboot Windows.
            if self.owner and self.bridge is not None:
                try:
                    status = self.bridge.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    self.note("Waiting for bridge cleanup; leaving the kiosk visible")
                    status = self.bridge.wait()
                if status:
                    self.note("Bridge did not exit cleanly; reboot cancelled")
                    return False
            if not self.close_browser():
                self.note("Maintenance window closure incomplete; no automatic restart or reboot")
                return False
            self.note("Maintenance exit: " + command)
            if command == "reboot":
                subprocess.run(["shutdown", "/r", "/t", "10"], check=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return False
        if command == "restart_ui":
            if self.owner:
                info = health(self.port)
                if (not info or info.get("session") != self.session or self.bridge.poll() is not None):
                    self.note("UI restart refused; bridge unavailable or replaced")
                    return True
                self.check_identity(info)
            if self.close_browser():
                self.start_browser()
            return True
        if self.exit_flag.exists():
            self.exiting = True
            return False
        info = health(self.port)
        if info:
            self.check_identity(info)
            if info["session"] != self.session:
                raise RuntimeError("Unexpected service on kiosk port; refusing to manage it")
        if self.bridge is None or self.bridge.poll() is not None or not info:
            # Exit can race a watchdog poll after consume_control(). Re-check
            # next tick instead of launching an orphan UI or restarting a bridge.
            if self.control.is_file():
                return True
            if self.mode == "real":
                if self.bridge is None or self.bridge.poll() is not None:
                    self.note("Real bridge exited; manual review required. No automatic restart")
                    return False
                if not self.health_lost:
                    self.note("Real bridge health unavailable; no automatic restart")
                    self.health_lost = True
                return True
            self.note("Mock bridge lost; restarting without replay")
            self.stop_process(self.bridge)
            self.start_bridge()
        self.health_lost = False
        if self.browser is None or self.browser.poll() is not None:
            self.note("Browser lost; restarting dedicated kiosk")
            self.start_browser()
        return True

    def run(self):
        # Refuse *any* existing listener, even one returning non-MCV responses.
        with socket.socket() as probe:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            probe.bind(("127.0.0.1", self.port))
        self.control.unlink(missing_ok=True)
        self.exit_flag.unlink(missing_ok=True)
        try:
            # Discover an invalid browser path before starting a physical bridge.
            edge_path(self.config)
            self.start_bridge()
            self.start_browser()
            while self.step():
                time.sleep(min(2, max(.2, float(self.config.get("heartbeat_seconds", 2)))))
        finally:
            if self.mode == "mock":
                if not self.exiting:
                    self.close_browser()
                self.stop_process(self.bridge)
            elif not self.exiting:
                # Leave the disconnection warning visible. An operator must
                # inspect the original instance before manually restarting.
                self.note("Supervisor interrupted. Inspect the original bridge and desktop before restarting")
            self.log.close()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("kiosk.json"))
    parser.add_argument("--runtime", type=Path, default=PROJECT / "output" / "kiosk")
    parser.add_argument("--real", action="store_true", help="explicit physical bridge, never auto-restarted")
    parser.add_argument("--serial-port", help="real only; otherwise use the existing local config")
    parser.add_argument("--output-root", type=Path, help="preserve existing bridge records and position ledgers")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("This launcher targets Windows / Microsoft Edge")
    try:
        require_local_volume(args.runtime)
        if args.output_root:
            require_local_volume(args.output_root)
    except ValueError as exc:
        parser.error(str(exc))
    config, pin_warning = load_config(args.config)
    if args.serial_port and not args.real:
        parser.error("--serial-port requires explicit --real")
    port = args.serial_port or config.get("serial_port")
    if args.real and (pin_warning or not isinstance(port, str) or not port.strip()):
        parser.error("Real launch requires an explicit serial port and a valid local maintenance PIN")
    if type(config.get("port", 8765)) is not int or not 0 < config.get("port", 8765) <= 65535:
        parser.error("Kiosk port must be a fixed port between 1 and 65535")
    args.runtime.mkdir(parents=True, exist_ok=True)
    # OS releases this lock on crashes; no stale PID ownership guesses.
    import msvcrt
    with (args.runtime / "launcher.lock").open("a+b") as lock:
        lock.seek(0); lock.write(b"0"); lock.flush(); lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            parser.error("A kiosk launcher already owns this runtime directory")
        supervisor = Supervisor(config, args.config, args.runtime, real=args.real,
                                serial_port=args.serial_port, output_root=args.output_root)
        if pin_warning:
            supervisor.note(pin_warning)
        supervisor.run()

if __name__ == "__main__":
    main()

