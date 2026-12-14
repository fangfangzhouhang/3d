"""把已经裁好的 MOVEXY 双轴命令发给 Stage 2 v0.3。两轴都停才进下一段。

发送前必须持有运动关卡（``safety/motion_gate.py``）签发的一次性 ALLOW，
并且 ``armed=True``：两把钥匙缺一不可。
握手之后任何一步出错（读超时、串口异常、协议不符、Ctrl+C），都先发 STOP，
再抛出 ``Stage2TransmitError``，并带上已完成的行、在途的行和全部回复。
"""

from __future__ import annotations

import logging
import time
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, replace
from threading import Event, Lock
from typing import Any, Callable

from microcleaning.contracts import SafetyDecision
from microcleaning.control_system.planning.stage2_axes import Stage2Dispatch
from microcleaning.control_system.safety.motion_gate import MotionRequest, require_motion_allow
from microcleaning.control_system.serial.serial_port import available_ports_message, open_serial_port
from microcleaning.control_system.serial.stage2_protocol import (
    Stage2ProtocolError,
    Stage2Reply,
    classify_arm_reply,
    encode_arm,
    encode_firmware_info,
    encode_firmware_status,
    encode_hello,
    encode_move_xy,
    encode_read_xy,
    encode_read_z,
    encode_stop,
    f407_boot_id,
    has_f407_motion_grant,
    is_f103_status,
    is_f407_info,
    parse_stage2_reply,
)


logger = logging.getLogger(__name__)

SerialFactory = Callable[[], Any]

DEFAULT_SPEED_HZ = 500
MIN_SPEED_HZ = 10
MAX_SPEED_HZ = 20000
_FIRMWARE_QUERIES = {
    encode_firmware_info(): "MCV1|INFO|",
    encode_firmware_status(): "MCV1|STATUS|",
}


def idle_wait_seconds(steps: int, speed_hz: int) -> float:
    """按较长那一轴的步数和固件脉冲频率估算走完要多久，再留 0.5 s 余量。"""

    return max(steps, 1) / float(speed_hz) + 0.5


@dataclass(frozen=True)
class Stage2TransmitResult:
    hello: str
    sent_lines: tuple[str, ...]
    replies: tuple[str, ...]
    stopped: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "hello": self.hello,
            "sent_lines": list(self.sent_lines),
            "replies": list(self.replies),
            "stopped": self.stopped,
            "protocol": "stage2-movexy-v0.3",
        }


class Stage2TransmitError(RuntimeError):
    """发送中途失败。抛出前已经尝试过 STOP。

    ``motion_attempted`` 为真表示至少写出过一条 MOVEXY，此时台面位置不再可信。
    """

    def __init__(
        self,
        reason_code: str,
        detail: str,
        *,
        sent_lines: tuple[str, ...],
        in_flight_line: str | None,
        replies: tuple[str, ...],
        stopped: bool,
        motion_attempted: bool,
    ) -> None:
        super().__init__(f"{reason_code}: {detail}")
        self.reason_code = reason_code
        self.detail = detail
        self.sent_lines = sent_lines
        self.in_flight_line = in_flight_line
        self.replies = replies
        self.stopped = stopped
        self.motion_attempted = motion_attempted

    def to_dict(self) -> dict[str, object]:
        return {
            "reason_code": self.reason_code,
            "detail": self.detail,
            "sent_lines": list(self.sent_lines),
            "in_flight_line": self.in_flight_line,
            "replies": list(self.replies),
            "stopped": self.stopped,
            "motion_attempted": self.motion_attempted,
            "protocol": "stage2-movexy-v0.3",
        }


class Stage2SerialLink:
    """HELLO v0.3 成功后才发 MOVEXY。失败时先发 STOP。不发送 MCV1|PUMP。

    可以改用已经打开的 ``connection``，或和喷水控制器一起绑定 ``F103SerialSession``。
    占用期间不再打开第二口。仅开放步进命令和两条明确的只读身份/状态查询。
    """

    def __init__(
        self,
        *,
        port: str | None = None,
        baudrate: int = 115200,
        timeout: float = 2.0,
        armed: bool = False,
        serial_factory: SerialFactory | None = None,
        connection: Any = None,
        session: Any = None,
        read_limit: int = 40,
        speed_hz: int = DEFAULT_SPEED_HZ,
    ) -> None:
        if baudrate <= 0 or timeout <= 0:
            raise ValueError("波特率和超时必须为正")
        if not MIN_SPEED_HZ <= speed_hz <= MAX_SPEED_HZ:
            raise ValueError(f"speed_hz 必须在 {MIN_SPEED_HZ} 到 {MAX_SPEED_HZ} 之间，与固件 SPEED 范围一致")
        if connection is not None and session is not None:
            raise ValueError("connection 与 session 只能传一个")
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.armed = armed
        self.speed_hz = speed_hz
        self._serial_factory = serial_factory
        self._external_connection = connection
        self._session = session
        self._owns_connection = connection is None and session is None
        self._lease = object()
        self._read_limit = read_limit
        self._connection: Any = None
        # Only writes (including flush) and close share this lock. The sole
        # reader must never hold it while waiting for a board response.
        self._write_lock = Lock()
        self.motion_write_guard = None
        self.motor_power_guard: Callable[[Stage2Reply | None], bool] | None = None
        self.verify_upper = False
        self._power_denied = False
        self._boot_id: str | None = None
        self._loss_count: int | None = None
        self._stop_requested = Event()
        self._stop_sent = False
        self._motion_attempted = False
        self.on_progress: Callable[[dict[str, str]], None] | None = None
        self.on_motion_progress: Callable[[dict[str, object]], None] | None = None
        self._active_segment: dict[str, object] | None = None

    @property
    def external_connection(self) -> Any:
        return self._external_connection

    @property
    def bound_session(self) -> Any:
        return self._session

    def bind_session(self, session: Any) -> None:
        """改走共享会话。调用方已经打开的连接仍由会话持有，这里不再关闭它。"""

        if self._session is not None and self._session is not session:
            raise RuntimeError("运动链路已绑定其他会话")
        self._session = session
        self._owns_connection = False

    def request_stop(self) -> bool:
        """Latch cancellation and write STOP on the current connection only.

        No open, reconnect or read is allowed here. True means write+flush
        completed, not that the board acknowledged or physically stopped.
        Repeated calls do not duplicate a successful immediate STOP; transmit's
        exception path still sends its own STOP and reads the confirmation.
        """
        self._stop_requested.set()
        with self._locked_write() as written:
            connection = self._connection
            if connection is None:
                return False
            if self._stop_sent:
                return True
            try:
                self._write_payload(connection, encode_stop(), written)
            except Exception:
                return False
            self._stop_sent = True
        self._emit("tx", "STOP")
        return True

    def _check_stop(self) -> None:
        if self._stop_requested.is_set():
            raise Stage2ProtocolError("OPERATOR_STOPPED", "操作者请求停止")

    def transmit(
        self,
        dispatch: Stage2Dispatch,
        *,
        request: MotionRequest,
        decision: SafetyDecision,
        on_completed: Callable[[Stage2TransmitResult], None] | None = None,
    ) -> Stage2TransmitResult:
        """只发已获运动关卡 ALLOW 的行。核对不过时抛 PermissionError，不打开 COM。"""

        if not self.armed:
            raise PermissionError("Stage 2 未武装，拒绝打开发送")
        if (
            self._session is None
            and self._external_connection is None
            and not self.port
            and self._serial_factory is None
        ):
            raise PermissionError(f"未指定串口，拒绝打开 COM。{available_ports_message()}")
        require_motion_allow(request, decision, dispatch.lines)
        sent: list[str] = []
        replies: list[str] = []
        in_flight: str | None = None
        self._motion_attempted = False
        self._power_denied = False
        try:
            try:
                self._check_stop()
                self._clear_input()
                hello = self._exchange(encode_hello())
                replies.append(hello.raw)
                if hello.kind != "STEP_OK":
                    raise Stage2ProtocolError("NO_HELLO", hello.raw)
                f407 = self._identify_firmware(replies.append)
                for segment_index, line in enumerate(dispatch.lines):
                    parts = line.split()  # MOVEXY <nx> <dx> <ny> <dy>
                    x_steps = int(parts[1])
                    y_steps = int(parts[3])
                    payload = encode_move_xy(x_steps, parts[2], y_steps, parts[4])
                    self._active_segment = {"motion_id": request.request_id,
                        "segment_index": segment_index, "segment_line": line,
                        "x_requested": x_steps, "y_requested": y_steps,
                        "x_direction": parts[2], "y_direction": parts[4]}
                    self._emit_motion("segment_start", x_sent=0, y_sent=0)
                    self._authorize_firmware(f407, replies.append)
                    in_flight = line
                    start = self._exchange(payload)
                    replies.append(start.raw)
                    if start.raw == "ERR: POWER_OFF":
                        raise Stage2ProtocolError("MOTOR_POWER_LOST", "电机电源未接通")
                    if (
                        start.kind != "STEP2_START"
                        or start.x_steps != x_steps
                        or start.x_direction != parts[2]
                        or start.y_steps != y_steps
                        or start.y_direction != parts[4]
                    ):
                        raise Stage2ProtocolError("BAD_START", start.raw)
                    idle = self._wait_idle_xy(max(x_steps, y_steps))
                    replies.append(idle.raw)
                    self._check_motor_power(f407, replies.append)
                    if idle.x_busy or idle.y_busy:
                        raise TimeoutError("电机在读取上限内仍有轴 BUSY")
                    # 固件对零步轴可能保留旧计数；只核对本次确实运动的轴。
                    if (x_steps and idle.x_sent != x_steps) or (y_steps and idle.y_sent != y_steps):
                        raise Stage2ProtocolError("INCOMPLETE_MOTION", idle.raw)
                    sent.append(line)
                    self._emit_motion("segment_completed", x_sent=x_steps, y_sent=y_steps)
                    in_flight = None
                # 持久化提交须在连接关闭前进行；提交失败仍由同一串口尝试 STOP。
                result = Stage2TransmitResult("STEP_OK v0.3", tuple(sent), tuple(replies), False)
                self._check_stop()
                if on_completed is not None:
                    on_completed(result)
                self._check_stop()
            except (Exception, KeyboardInterrupt) as exc:
                reason = "OPERATOR_STOPPED" if self._stop_requested.is_set() else _reason_code(exc)
                stopped = self._stop_into(replies)
                self._invalidate_power_on_error(reason)
                raise Stage2TransmitError(
                    reason,
                    str(exc),
                    sent_lines=tuple(sent),
                    in_flight_line=None if reason == "JOG_AUTHORIZATION_REVOKED" else in_flight,
                    replies=tuple(replies),
                    stopped=stopped,
                    motion_attempted=self._motion_attempted,
                ) from exc
        finally:
            self._active_segment = None
            self.close()
        return result

    def _identify_firmware(self, record: Callable[[str], None] | None = None) -> bool:
        """Return whether this connection is F407. An ambiguous peer cannot move."""
        info = self._exchange(encode_firmware_info())
        if record is not None:
            record(info.raw)
        if is_f407_info(info.raw):
            self._boot_id = f407_boot_id(info.raw)
            self._loss_count = None
            return True
        if info.raw in {"MCV1|ERR|SYSTEM|BAD_FORMAT", "ERR: BAD_CMD"}:
            legacy = self._exchange(encode_firmware_status())
            if record is not None:
                record(legacy.raw)
            if is_f103_status(legacy.raw):
                self._emit("firmware", "F103 legacy: no wire ARM")
                return False
            raise Stage2ProtocolError("FIRMWARE_UNIDENTIFIED", legacy.raw)
        raise Stage2ProtocolError("FIRMWARE_UNIDENTIFIED", info.raw)

    def read_motor_power(self, record: Callable[[str], None] | None = None) -> Stage2Reply:
        """Read only. Callers own the connection/lease and HELLO handshake."""
        info = self._exchange(encode_firmware_info())
        if record is not None:
            record(info.raw)
        boot_id = f407_boot_id(info.raw)
        if boot_id is None:
            raise Stage2ProtocolError("MOTOR_POWER_UNKNOWN", "未能核实控制板启动标识")
        reply = self._exchange(encode_read_z())
        if record is not None:
            record(reply.raw)
        if reply.kind != "Z":
            raise Stage2ProtocolError("BAD_READZ", reply.raw)
        return replace(reply, boot_id=boot_id)

    def _check_motor_power(self, f407: bool, record=None, *, moving_z=False) -> Stage2Reply | None:
        if self.motor_power_guard is None and not self.verify_upper:
            return None
        if not f407:
            raise Stage2ProtocolError("MOTOR_POWER_UNKNOWN", "固件无法核实电机供电，禁止运动")
        reply = self.read_motor_power(record)
        # Observe loss/reboot even when power has returned. No bridge callback
        # runs while the writer lock or a motion dispatch guard is held.
        allowed = self.motor_power_guard is None or self.motor_power_guard(reply) is True
        self._power_denied = (
            not allowed or reply.motor_power is not True or reply.boot_id != self._boot_id
            or reply.power_loss_count is None
            or (self._loss_count is not None and self._loss_count != reply.power_loss_count)
        )
        if reply.boot_id != self._boot_id:
            raise Stage2ProtocolError("MOTOR_BOARD_RESTART", "控制板已重启，请核实位置并重新归零")
        if reply.motor_power is None or reply.power_loss_count is None:
            raise Stage2ProtocolError("MOTOR_POWER_UNKNOWN", "未收到电机电源状态，禁止运动")
        if self._power_denied:
            raise Stage2ProtocolError("MOTOR_POWER_LOST", "电机电源未接通或供电已中断，请核实位置并重新归零")
        self._loss_count = reply.power_loss_count
        if self.verify_upper and reply.z_up is not False:
            raise Stage2ProtocolError("Z_UPPER_LIMIT", "Z 上限位触发，停止并重新核实位置")
        if not moving_z and reply.z_busy:
            raise Stage2ProtocolError("Z_BUSY", "Z 轴仍忙，禁止运动")
        return reply

    def _invalidate_power_on_error(self, reason: str) -> None:
        # The last positive reading cannot authorize a retry after an unreadable
        # port/board or a rejected ARM/start. Preserve actual loss observations.
        if (self.motor_power_guard is None or self._power_denied or
                reason in {"OPERATOR_STOPPED", "Z_GUARD_REVOKED", "JOG_AUTHORIZATION_REVOKED",
                           "Z_UPPER_LIMIT", "Z_BUSY", "Z_REFERENCE", "Z_LIMIT"}):
            return
        try:
            self.motor_power_guard(None)
        except Exception:
            logger.exception("电源状态失效通知异常，保留原始串口错误")

    def _authorize_firmware(
        self, f407: bool, record: Callable[[str], None] | None = None,
    ) -> None:
        if not self.armed:
            raise PermissionError("Stage 2 未武装，拒绝发送固件授权")
        self._check_motor_power(f407, record)
        if not f407:
            return
        reply = self._exchange(encode_arm())
        if record is not None:
            record(reply.raw)
        if reply.raw in {"ERR: FAULT", "ERR: ESTOP"}:
            raise Stage2ProtocolError(reply.raw.split()[-1], reply.raw)
        if reply.raw == "ERR: POWER_OFF":
            raise Stage2ProtocolError("MOTOR_POWER_LOST", "电机电源未接通")
        classification = classify_arm_reply(reply.raw)
        if classification == "armed":
            self._check_motor_power(f407, record)
            return
        if classification == "ambiguous":
            status = self._exchange(encode_firmware_status())
            if record is not None:
                record(status.raw)
            if has_f407_motion_grant(status.raw):
                self._check_motor_power(f407, record)
                return
            raise Stage2ProtocolError("ARM_REJECTED", status.raw)
        raise Stage2ProtocolError("ARM_REJECTED", reply.raw)

    def close(self) -> None:
        session = self._session
        owns = self._owns_connection
        with self._write_lock:
            connection = self._connection
            self._connection = None
        if session is not None:
            session.release(self._lease)
        if not owns or connection is None:
            return
        closer = getattr(connection, "close", None)
        if callable(closer):
            try:
                closer()
            except Exception:
                pass

    def _clear_input(self) -> None:
        # 板子刚上电时会先吐横幅；握手前清掉，避免把横幅当成 HELLO 的回复。
        connection = self._ensure_connection()
        reset = getattr(connection, "reset_input_buffer", None)
        if callable(reset):
            reset()

    def _wait_idle_xy(self, steps: int) -> Stage2Reply:
        # 按较长那一轴的步数和当前脉冲频率等它走完，不要在脉冲结束前连续读满就判定失败。
        deadline = time.monotonic() + idle_wait_seconds(steps, self.speed_hz)
        last = Stage2Reply("STEP2", "", x_busy=True, y_busy=True)
        while time.monotonic() < deadline:
            last = self._exchange(encode_read_xy())
            if last.kind == "STEP2":
                self._emit_motion("segment_feedback", x_sent=last.x_sent, y_sent=last.y_sent,
                                  x_busy=last.x_busy, y_busy=last.y_busy)
            if last.kind == "STEP2" and not last.x_busy and not last.y_busy:
                return last
            if self.motor_power_guard is not None:
                self._check_motor_power(True)
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                break
            time.sleep(min(0.05, remaining))
        return last

    def _stop_into(self, replies: list[str]) -> bool:
        from contextlib import nullcontext
        cancel = getattr(self._session, "cancellation", None)
        with cancel.stopping() if cancel is not None else nullcontext():
            return self._stop_without_cancel(replies)

    def _stop_without_cancel(self, replies: list[str]) -> bool:
        # A stop requested before opening a connection must not open one just
        # for cleanup, either. Only the transmit thread reads the confirmation.
        if self._connection is None:
            return False
        try:
            stopped = self._exchange(encode_stop())
            replies.append(stopped.raw)
        except Exception:
            return False
        return stopped.kind == "STEP_STOPPED"

    def _exchange(self, payload: bytes) -> Stage2Reply:
        readonly_reply = _FIRMWARE_QUERIES.get(payload)
        if readonly_reply is None and (b"MCV1" in payload or b"PUMP" in payload):
            raise Stage2ProtocolError("UNSAFE_LINE", "步进口拒绝喷水报文")
        stopping = payload == encode_stop()
        if not stopping:
            self._check_stop()
        connection = self._ensure_connection()
        with self._locked_write() as written:
            if not stopping:
                self._check_stop()
            dispatch = payload == encode_arm() or payload.startswith((b"MOVEXY ", b"PULSEZ "))
            guard = self.motion_write_guard if dispatch else None
            with guard() if guard is not None else nullcontext():
                if dispatch:
                    self._check_stop()
                if payload.startswith(b"MOVEXY "):
                    # An attempted write can fail after sending a partial command.
                    self._motion_attempted = True
                self._write_payload(connection, payload, written)
        sent = payload.decode("ascii", errors="replace").strip()
        self._emit("tx", sent)
        foreign_seen = False
        for _ in range(self._read_limit):
            if not stopping:
                self._check_stop()
            raw = connection.readline()
            if raw:
                self._debug_frame("RX", raw)
                text = raw.decode("ascii", errors="strict").strip() if isinstance(raw, bytes) else raw.strip()
                self._emit("rx", text)
            if not stopping:
                self._check_stop()
            if not raw:
                break
            # The common firmware may report an aborted pump before the STEP
            # STOP reply. Keep tolerance here; the STEP parser stays strict.
            if text.startswith("MCV1|"):
                if readonly_reply and (
                    text.startswith(readonly_reply) or text.startswith("MCV1|ERR|SYSTEM|")
                ):
                    return Stage2Reply("FIRMWARE_QUERY", text)
                foreign_seen = True
                continue
            reply = parse_stage2_reply(raw)
            if stopping and (
                reply.kind in {"STEP_OK", "STEP2_START", "STEP2", "ARMED", "Z"}
                or reply.raw in {"ERR: ARM_REJECTED", "ERR: BOOT_UNAVAILABLE", "ERR: BAD_CMD", "ERR: POWER_OFF"}
            ):
                continue  # Replies already queued before the immediate STOP.
            return reply
        if foreign_seen:
            raise Stage2ProtocolError("WRONG_PROTOCOL", "读取上限/超时内没有收到步进回复")
        raise TimeoutError("RESPONSE_TIMEOUT_OR_READ_LIMIT")

    @contextmanager
    def _locked_write(self):
        # Capture the bytes accepted by write(), but keep logging handlers out of the lock.
        written: list[bytes] = []
        try:
            with self._write_lock:
                yield written
        finally:
            for data in written:
                self._debug_frame("TX", data)

    def _debug_frame(self, direction: str, data: bytes | str) -> None:
        if self._session is not None or not isinstance(data, bytes) or not data:
            return
        try:
            if logger.isEnabledFor(logging.DEBUG):
                logger.debug("%s %s", direction, data.hex())
        except Exception:
            pass  # Diagnostics must not interrupt serial traffic or STOP.

    @staticmethod
    def _write_payload(connection: Any, payload: bytes, written: list[bytes]) -> None:
        count = connection.write(payload)
        written.append(payload[:count] if isinstance(count, int) else payload)
        if isinstance(count, int) and count != len(payload):
            raise OSError("串口写入不完整，需重新核对设备状态")
        flush = getattr(connection, "flush", None)
        if callable(flush):
            flush()

    def _emit(self, phase: str, message: str) -> None:
        callback = self.on_progress
        if callback is None:
            return
        try:
            callback({"phase": phase, "message": message})
        except Exception as exc:
            print(f"[画面] 更新失败，步进继续：{exc}", flush=True)

    def _emit_motion(self, phase: str, **values: object) -> None:
        if self.on_motion_progress is None or self._active_segment is None:
            return
        try:
            self.on_motion_progress({**self._active_segment, "phase": phase, **values})
        except Exception as exc:
            print(f"[画面] 位置显示更新失败：{exc}", flush=True)

    def _ensure_connection(self) -> Any:
        if self._connection is not None:
            return self._connection
        if self._session is not None:
            self._owns_connection = False
            self._connection = self._session.acquire("stage2", self._lease)
            return self._connection
        if self._external_connection is not None:
            self._owns_connection = False
            self._connection = self._external_connection
            return self._connection
        from microcleaning.control_system.serial.f103_session import F103SessionBusy, com_occupied_by_session

        if self.port and com_occupied_by_session(self.port):
            raise F103SessionBusy(f"{self.port} 已由单串口会话占用，拒绝再打开")
        self._owns_connection = True
        if self._serial_factory is not None:
            self._connection = self._serial_factory()
            return self._connection
        self._connection = open_serial_port(self.port, self.baudrate, self.timeout)
        return self._connection


def _reason_code(exc: BaseException) -> str:
    if getattr(exc, "reason_code", None):
        return exc.reason_code
    if isinstance(exc, Stage2ProtocolError):
        return exc.reason_code
    if isinstance(exc, KeyboardInterrupt):
        return "INTERRUPTED"
    if isinstance(exc, TimeoutError):
        return "TIMEOUT"
    if isinstance(exc, PermissionError) and exc.args == ("JOG_AUTHORIZATION_REVOKED",):
        return "JOG_AUTHORIZATION_REVOKED"
    if isinstance(exc, OSError):
        return "SERIAL_IO_ERROR"
    return type(exc).__name__.upper()
