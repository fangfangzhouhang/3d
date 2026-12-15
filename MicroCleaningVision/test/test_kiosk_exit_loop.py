"""PIN exit: loopback HTTP + Mock bridge; launcher tests use only process doubles."""
import hashlib
import hmac
import http.client
import json
from pathlib import Path
import secrets
import socket
import subprocess
import threading
from unittest.mock import Mock
from uuid import uuid4

import pytest

from demo import kiosk_exit
from demo.web_bridge import Bridge, IntentError, Server, VERSION
from tools.kiosk import launcher


@pytest.fixture
def hosted(tmp_path):
    pin = "".join(secrets.choice("0123456789") for _ in range(8))
    config = tmp_path / "kiosk.json"
    config.write_text("{}", encoding="utf8")
    (tmp_path / "kiosk.local.json").write_text(json.dumps(dict(pin=pin)), encoding="utf8")
    bridge = Bridge(tmp_path / "run", mode="mock", config_path=config, tick=.01)
    server = Server(("127.0.0.1", 0), bridge)
    thread = threading.Thread(target=server.serve_forever, args=(.01,), daemon=True)
    thread.start()

    def send(intent, **args):
        client = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=2)
        body = json.dumps(dict(protocol=VERSION, request_id=uuid4().hex, intent=intent, args=args))
        try:
            client.request("POST", "/api/intents", body, headers={
                "Content-Type": "application/json", "X-MCV-Token": bridge.token})
            response = client.getresponse()
            return response.status, json.loads(response.read())
        finally:
            client.close()

    def unlock():
        assert send("maintenance.unlock", pin=pin)[0] == 200

    try:
        yield bridge, thread, send, unlock, server.server_port
    finally:
        server.shutdown()
        thread.join(2)
        bridge.close()
        server.server_close()


@pytest.mark.parametrize("managed", [False, True])
def test_pin_exit_returns_then_stops_serving_and_cannot_rearm(hosted, managed, tmp_path):
    bridge, thread, send, unlock, port = hosted
    if managed:
        bridge.control_path = tmp_path / "managed-command.json"
    assert send("maintenance.action", command="exit")[1]["error"] == "MAINTENANCE_LOCKED"
    assert send("maintenance.unlock", pin="bad")[1]["error"] == "PIN_INVALID"
    assert thread.is_alive()
    unlock()
    before = launcher.health(port)
    assert before["session"] == bridge.session and before["mode"] == "mock"
    assert before["bridge_pid"] == kiosk_exit.identity()["bridge_pid"]
    assert "csrf_token" not in before
    assert send("maintenance.action", command="exit")[1]["accepted"]
    thread.join(1)
    assert not thread.is_alive()
    assert not bridge.snapshot()["armed"] and not bridge.snapshot()["maintenance"]
    if managed:
        assert json.loads(bridge.control_path.read_text()) == dict(command="exit", session=bridge.session)
    with pytest.raises(IntentError) as exc:
        bridge.submit(dict(protocol=VERSION, request_id=uuid4().hex, intent="arm"))
    assert exc.value.code == "EXIT_PENDING"


@pytest.mark.parametrize("busy", ["worker", "camera", "dataset", "light", "external_z"])
def test_busy_exit_refused_and_can_retry(hosted, busy):
    bridge, thread, send, unlock, _ = hosted
    unlock()
    flag = {"worker": "worker_busy", "external_z": "_unowned_z_busy"}.get(busy)
    if flag:
        setattr(bridge, flag, True)
    else:
        lock = {"camera": bridge._camera_capture_lock, "dataset": bridge._dataset_intent_lock,
                "light": bridge._light_intent_lock}[busy]
        lock.acquire()
    try:
        assert send("maintenance.action", command="exit")[1]["error"] == "BUSY"
        assert thread.is_alive() and not getattr(bridge, "_exit_pending", None)
    finally:
        if flag:
            setattr(bridge, flag, False)
        else:
            lock.release()
    assert send("maintenance.action", command="exit")[0] == 200
    thread.join(1)
    assert not thread.is_alive()


def test_standalone_cannot_issue_reboot_or_managed_restart(hosted):
    _, thread, send, unlock, _ = hosted
    unlock()
    for cmd in ("reboot", "restart_ui"):
        assert send("maintenance.action", command=cmd)[1]["error"] == "LAUNCHER_REQUIRED"
    assert thread.is_alive()
    assert send("maintenance.action", command="continue")[0] == 200
    assert thread.is_alive()


def test_write_error_allows_retry_and_no_shutdown(hosted, tmp_path):
    bridge, thread, send, unlock, _ = hosted
    parent = tmp_path / "occupied"
    parent.write_text("read only", encoding="utf8")
    bridge.control_path = parent / "command.json"
    unlock()
    assert send("maintenance.action", command="exit")[1]["error"] == "CONTROL_UNAVAILABLE"
    assert thread.is_alive() and not getattr(bridge, "_exit_pending", None)
    bridge.control_path = tmp_path / "command.json"
    assert send("maintenance.action", command="exit")[0] == 200


def test_accepted_exit_not_reverted_on_client_disconnect():
    handler = Mock()
    handler.server.bridge._exit_pending = "exit"
    handler._json.side_effect = BrokenPipeError
    payload = dict(intent="maintenance.action", args={"command": "exit"})
    with pytest.raises(BrokenPipeError):
        kiosk_exit.reply(handler, dict(accepted=True, duplicate=False), payload)
    handler.server.shutdown.assert_called_once()


@pytest.fixture
def supervisor(tmp_path, monkeypatch):
    s = launcher.Supervisor({}, tmp_path / "kiosk.json", tmp_path,
                            real=True, serial_port="SIMULATED", output_root=tmp_path / "existing")
    s.popen = Mock()
    s.popen.return_value.pid = 1234
    s.popen.return_value.poll.return_value = None
    s.popen.return_value.wait.return_value = 0
    s.close_browser = Mock()
    s.start_browser = Mock()
    monkeypatch.setattr(launcher.subprocess, "run", Mock(side_effect=AssertionError("no system commands")))
    try:
        yield s
    finally:
        s.log.close()


def _signed_command(s, command):
    tag = s.popen.call_args.kwargs["env"]["MCV_KIOSK_INSTANCE"]
    signature = hmac.digest(tag.encode(), f"{s.session}:{command}".encode(), "sha256").hex()
    return json.dumps(dict(command=command, session=s.session, signature=signature))


def _child(s):
    tag = s.popen.call_args.kwargs["env"]["MCV_KIOSK_INSTANCE"]
    return dict(mode="real", session="current", bridge_pid=s.popen.return_value.pid,
                launcher_instance=hashlib.sha256(tag.encode()).hexdigest())


@pytest.mark.parametrize("wrong", [{"mode": "mock"}, {"bridge_pid": 125},
                                   {"launcher_instance": "foreign"}])
def test_startup_rejects_foreign_identity(supervisor, monkeypatch, wrong):
    s = supervisor
    monkeypatch.setattr(launcher, "health", lambda _: {**_child(s), **wrong})
    with pytest.raises(RuntimeError, match="Unexpected"):
        s.start_bridge()
    assert s.session is None
    s.start_browser.assert_not_called()
    s.popen.return_value.terminate.assert_not_called()


def test_real_uses_explicit_mode_and_existing_root_no_automatic_restart(supervisor, monkeypatch):
    s = supervisor
    monkeypatch.setattr(launcher, "health", lambda _: _child(s))
    s.start_bridge()
    cmd = s.popen.call_args.args[0]
    assert "--mock" not in cmd and "--real" in cmd
    assert cmd[cmd.index("--serial-port") + 1] == "SIMULATED"
    assert Path(cmd[cmd.index("--output-root") + 1]) == s.output_root
    monkeypatch.setattr(launcher, "health", lambda _: None)
    assert s.step()
    s.bridge.poll.return_value = 2
    assert not s.step()
    s.popen.assert_called_once()
    s.bridge.terminate.assert_not_called()
    s.start_browser.assert_not_called()


@pytest.mark.parametrize("lag", [False, True])
def test_supervised_exit_waits_for_drain_without_killing(supervisor, monkeypatch, lag):
    s = supervisor
    monkeypatch.setattr(launcher, "health", lambda _: _child(s))
    s.start_bridge()
    s.control.write_text(_signed_command(s, "exit"))
    if lag:
        s.bridge.wait.side_effect = [subprocess.TimeoutExpired("fake", 15), 0]
    def closed():
        assert s.exit_flag.read_text() == "exit"
        assert s.bridge.wait.call_count == (2 if lag else 1)
    s.close_browser.side_effect = closed
    assert not s.step() and not s.step()
    s.close_browser.assert_called_once()
    s.bridge.terminate.assert_not_called()
    s.start_browser.assert_not_called()


def test_reboot_cancelled_on_failed_drain(supervisor, monkeypatch):
    s = supervisor
    monkeypatch.setattr(launcher, "health", lambda _: _child(s))
    s.start_bridge()
    s.bridge.wait.return_value = 1
    s.control.write_text(_signed_command(s, "reboot"))
    assert not s.step()
    launcher.subprocess.run.assert_not_called()


def test_existing_non_mcv_listener_prevents_child_start(supervisor):
    s = supervisor
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        s.port = listener.getsockname()[1]
        with pytest.raises(OSError):
            s.run()
    s.popen.assert_not_called()


def test_exit_file_racing_health_loss_is_consumed_before_restart(supervisor, monkeypatch):
    s = supervisor
    monkeypatch.setattr(launcher, "health", lambda _: _child(s))
    s.start_bridge()
    def interrupted(_):
        s.control.write_text(_signed_command(s, "exit"))
        s.bridge.poll.return_value = 0
    monkeypatch.setattr(launcher, "health", interrupted)
    assert s.step() and not s.step()
    assert s.exit_flag.read_text() == "exit"
    s.popen.assert_called_once()
    s.start_browser.assert_not_called()


def test_public_session_alone_cannot_issue_reboot(supervisor, monkeypatch):
    s = supervisor
    monkeypatch.setattr(launcher, "health", lambda _: _child(s))
    s.start_bridge()
    for message in [dict(command="reboot", session=s.session),
                    {**json.loads(_signed_command(s, "exit")), "command": "reboot"}]:
        s.control.write_text(json.dumps(message))
        assert s.consume_control() is None
    s.bridge.wait.assert_not_called()
    launcher.subprocess.run.assert_not_called()


def test_managed_exit_is_consumable_by_owning_launcher(supervisor, hosted, monkeypatch):
    s = supervisor
    bridge, thread, send, unlock, port = hosted
    monkeypatch.setattr(launcher, "health", lambda _: _child(s))
    s.start_bridge()
    tag = s.popen.call_args.kwargs["env"]["MCV_KIOSK_INSTANCE"]
    monkeypatch.setenv("MCV_KIOSK_INSTANCE", tag)
    bridge.control_path = s.control
    s.session = bridge.session
    unlock()
    assert send("maintenance.action", command="exit")[0] == 200
    thread.join(1)
    assert not thread.is_alive()
    assert tag not in s.control.read_text()
    assert s.consume_control() == "exit"
    assert s.consume_control() is None


def test_real_disconnect_keeps_status_visible_and_never_respawns(supervisor, monkeypatch):
    s = supervisor
    s.port = 0
    monkeypatch.setattr(launcher, "edge_path", lambda _: "browser-double")
    def idle():
        s.bridge = Mock()
        s.bridge.poll.return_value = 1
        s.session = "current"
    monkeypatch.setattr(s, "start_bridge", idle)
    monkeypatch.setattr(launcher, "health", lambda _: None)
    s.run()
    s.start_browser.assert_called_once()
    s.close_browser.assert_not_called()
    s.bridge.terminate.assert_not_called()
    assert "No automatic restart" in (s.root / "launcher.log").read_text()


def test_exit_submitted_while_reading_an_older_command_survives(supervisor, monkeypatch):
    s = supervisor
    monkeypatch.setattr(launcher, "health", lambda _: _child(s))
    s.start_bridge()
    s.control.write_text(_signed_command(s, "restart_ui"))
    read = Path.read_text
    def race(path, *args, **kwargs):
        data = read(path, *args, **kwargs)
        s.control.write_text(_signed_command(s, "exit"))
        return data
    with monkeypatch.context() as patcher:
        patcher.setattr(Path, "read_text", race)
        assert s.consume_control() == "restart_ui"
    assert s.consume_control() == "exit"
    assert not s.control.exists()
