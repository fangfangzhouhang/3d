"""Maintenance exit. The HTTP owner drains its bridge via main's finally block."""
import hashlib
import hmac
import json
import os


def identity():
    # Only the correlation digest reaches the public loopback health check.
    # The per-launch signing value stays in the supervisor and its child.
    tag = os.environ.get("MCV_KIOSK_INSTANCE", "")
    return {"bridge_pid": os.getpid(),
            "launcher_instance": hashlib.sha256(tag.encode()).hexdigest() if tag else None}


def attach(server):
    server.bridge._exit_hosted = True


def ensure_open(bridge, action, error):
    if action != "stop" and getattr(bridge, "_exit_pending", None):
        raise error("EXIT_PENDING", "正在退出，已禁止新任务", 409)


def request(bridge, command, error):
    """Called under the bridge lock, after session, maintenance and PIN checks."""
    hosted = getattr(bridge, "_exit_hosted", False)
    if bridge.control_path is None and (not hosted or command != "exit"):
        raise error("LAUNCHER_REQUIRED", "此操作需要受管启动。独立运行时请选择退出到桌面")
    if (bridge.worker_busy or bridge._unowned_z_busy or bridge.state.get("confirmation")
            or any(lock.locked() for lock in (bridge._camera_capture_lock,
                                               bridge._dataset_intent_lock,
                                               bridge._light_intent_lock))):
        raise error("BUSY", "请先停止当前任务，等待运动、拍照和写入收尾后重试")
    bridge.sink.disarm()
    if bridge.adjust_sink:
        bridge.adjust_sink.disarm()
    if bridge.control_path is not None:
        path = bridge.control_path
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            data = {"command": command, "session": bridge.session}
            secret = os.environ.get("MCV_KIOSK_INSTANCE")
            if hosted and secret:
                data["signature"] = hmac.digest(secret.encode(), f"{bridge.session}:{command}".encode(),
                                                "sha256").hex()
            temporary.write_text(json.dumps(data), encoding="utf-8")
            temporary.replace(path)
        except OSError as exc:
            raise error("CONTROL_UNAVAILABLE", "维护命令写入失败，请检查启动目录后重试", 503) from exc
    if hosted and command in ("exit", "reboot"):
        bridge._exit_pending = command


def reply(handler, result, payload):
    """Only the accepted exit POST may stop serve_forever, even on disconnect."""
    pending = getattr(handler.server.bridge, "_exit_pending", None)
    finish = (pending and result.get("accepted") and not result.get("duplicate")
              and payload.get("intent") == "maintenance.action"
              and payload.get("args", {}).get("command") == pending)
    try:
        handler._json(200, result)
    finally:
        if finish:
            # BaseServer.shutdown must run on a different thread from serve_forever.
            handler.server.shutdown()
