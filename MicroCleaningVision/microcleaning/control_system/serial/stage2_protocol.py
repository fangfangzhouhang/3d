"""Stage 2 步进口的文本协议 v0.3 与 F407 只读身份/状态查询。

共用约定：说明文档/硬件组/串口协议与参数.md

固件握手版本：
    HELLO → STEP_OK v0.3
双轴命令：
    MOVEXY <Nx> <FWD|REV> <Ny> <FWD|REV> → STEP2_START X=.. .. Y=.. ..
    READXY                              → STEP2 X=.. BX=.. Y=.. BY=..
Z 轴命令：
    PULSEZ <N> <UP|DOWN>                 → STEPZ_START N=.. ..
    PULSEZ <N> DOWN <Z> <floor> <cap>   → STEPZ_START N=.. DOWN（受限下行）
    READZ                               → Z UP=.. DOWN=.. SENT=.. BUSY=.. [POWER=.. LOSS=..]
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal


class Stage2ProtocolError(ValueError):
    def __init__(self, reason_code: str, detail: str) -> None:
        super().__init__(f"{reason_code}: {detail}")
        self.reason_code = reason_code


@dataclass(frozen=True)
class Stage2Reply:
    kind: str
    raw: str
    # 单轴（PULSE/READ）字段
    steps: int | None = None
    direction: str | None = None
    busy: bool | None = None
    sent: int | None = None
    # 双轴扩展字段
    x_steps: int | None = None
    x_direction: str | None = None
    y_steps: int | None = None
    y_direction: str | None = None
    x_sent: int | None = None
    x_busy: bool | None = None
    y_sent: int | None = None
    y_busy: bool | None = None
    # Z 轴扩展字段
    z_steps: int | None = None
    z_direction: str | None = None
    z_up: bool | None = None
    z_down: bool | None = None
    z_sent: int | None = None
    z_busy: bool | None = None
    motor_power: bool | None = None
    power_loss_count: int | None = None
    boot_id: str | None = None  # Bound by the link using INFO, never fabricated from READZ.


_HELLO_REPLY = "STEP_OK v0.3"
_PULSE_REPLY = re.compile(r"^STEP_START N=(\d+) (FWD|REV)$")
_READ_REPLY = re.compile(r"^STEP_SENT=(\d+) BUSY=([01])(?: FREQ=\d+)?$")
_XY_START_REPLY = re.compile(r"^STEP2_START X=(\d+) (FWD|REV) Y=(\d+) (FWD|REV)$")
_XY_READ_REPLY = re.compile(r"^STEP2 X=(\d+) BX=([01]) Y=(\d+) BY=([01])$")
_Z_START_REPLY = re.compile(r"^STEPZ_START N=([0-9]+) (UP|DOWN)$")
_Z_READ_REPLY = re.compile(
    r"^Z UP=([01]) DOWN=([01]) SENT=([0-9]+) BUSY=([01])"
    r"(?: POWER=([01]) LOSS=([0-9]{1,10}))?$"
)
_F407_INFO = re.compile(
    r"MCV1\|INFO\|FW=3\.3\.3\|BOOT=([0-9A-F]{32})\|CAPS=XYZ,ARM1,DISARM,FLUID_OFF"
)
_F103_STATUS = re.compile(r"MCV1\|STATUS\|ESTOP=[01]\|PUMP=[01]")
_F407_STATUS = re.compile(
    r"MCV1\|STATUS\|ESTOP=UNKNOWN\|PUMP=(?:NOT_ENABLED|UNKNOWN|OFF|ON|FAULT)"
    r"\|SAFETY=([A-Z_]+)\|FAULTS=([0-9A-F]{8})"
    r"\|VALVE=(?:NOT_ENABLED|UNKNOWN|CLOSED|OPEN|FAULT)"
    r"\|FLUID=(?:IDLE|PREPARE|RUNNING|STOPPING|FAULT)\|LAST=[0-9A-F]{8}"
)

_DIRECTIONS = {"FWD", "REV"}


def _check_steps(steps: int) -> None:
    if not isinstance(steps, int) or isinstance(steps, bool) or steps <= 0 or steps > 20000:
        raise Stage2ProtocolError("BAD_STEPS", "脉冲数必须是 1 到 20000 的整数")


def _check_direction(direction: str) -> None:
    if direction not in _DIRECTIONS:
        raise Stage2ProtocolError("BAD_DIRECTION", "方向只能是 FWD 或 REV")


def _no_unsafe(line: str, *, reason_detail: str) -> None:
    if "MCV1" in line or "PUMP" in line:
        raise Stage2ProtocolError("UNSAFE_LINE", reason_detail)


def encode_hello() -> bytes:
    return b"HELLO\r\n"


def encode_arm() -> bytes:
    return b"ARM\r\n"


def encode_firmware_info() -> bytes:
    return b"MCV1|INFO\r\n"


def encode_firmware_status() -> bytes:
    return b"MCV1|STATUS\r\n"


def classify_arm_reply(text: str) -> Literal["armed", "ambiguous", "unsupported", "rejected"]:
    if text == "ARMED":
        return "armed"
    if text == "ERR: ARM_REJECTED":
        return "ambiguous"
    if text == "ERR: BAD_CMD":
        return "unsupported"
    return "rejected"


def is_f407_info(text: str) -> bool:
    return _F407_INFO.fullmatch(text) is not None


def f407_boot_id(text: str) -> str | None:
    """Boot identity requires a complete supported INFO reply, not a substring."""
    match = _F407_INFO.fullmatch(text)
    return match.group(1) if match else None


def is_f103_status(text: str) -> bool:
    return _F103_STATUS.fullmatch(text) is not None


def has_f407_motion_grant(text: str) -> bool:
    match = _F407_STATUS.fullmatch(text)
    return match is not None and match.groups() == ("AUTHORIZED", "00000000")


def f407_idle_without_fault(text: str) -> bool:
    match = _F407_STATUS.fullmatch(text)
    return match is not None and match.groups() == ("DISARMED", "00000000")


def encode_guarded_down(steps: int, z: int, floor: int, cap: int) -> bytes:
    """The legacy command stays forbidden without a physical lower switch."""
    _check_steps(steps)
    _check_steps(cap)
    if (type(z) is not int or type(floor) is not int or not 0 <= floor <= z <= 20000
            or steps > min(cap, z - floor)):
        raise Stage2ProtocolError("Z_SOFT_LIMIT", "下行超过单次上限或账本可用行程，未发送")
    return f"PULSEZ {steps} DOWN {z} {floor} {cap}\r\n".encode("ascii")


def encode_read() -> bytes:
    return b"READ\r\n"


def encode_read_xy() -> bytes:
    return b"READXY\r\n"


def encode_read_z() -> bytes:
    return b"READZ\r\n"


def encode_stop() -> bytes:
    return b"STOP\r\n"


def encode_pulse(steps: int, direction: str) -> bytes:
    _check_steps(steps)
    _check_direction(direction)
    line = f"PULSE {steps} {direction}\r\n"
    _no_unsafe(line, reason_detail="禁止把喷水写进步进口")
    return line.encode("ascii")


def encode_pulse_z(steps: int, direction: str) -> bytes:
    _check_steps(steps)
    if not isinstance(direction, str) or direction not in ("UP", "DOWN"):
        raise Stage2ProtocolError("BAD_DIRECTION", "Z 方向只能是 UP 或 DOWN")
    line = f"PULSEZ {steps} {direction}\r\n"
    _no_unsafe(line, reason_detail="禁止把喷水写进步进口")
    return line.encode("ascii")


def encode_move_xy(
    steps_x: int,
    dir_x: str,
    steps_y: int,
    dir_y: str,
) -> bytes:
    """双轴同时运动命令。任一轴步数可为 0（该轴不动），方向仍需合法。"""

    if not isinstance(steps_x, int) or isinstance(steps_x, bool) or not 0 <= steps_x <= 20000:
        raise Stage2ProtocolError("BAD_STEPS_X", "X 脉冲数必须是 0 到 20000 的整数")
    if not isinstance(steps_y, int) or isinstance(steps_y, bool) or not 0 <= steps_y <= 20000:
        raise Stage2ProtocolError("BAD_STEPS_Y", "Y 脉冲数必须是 0 到 20000 的整数")
    _check_direction(dir_x)
    _check_direction(dir_y)
    line = f"MOVEXY {steps_x} {dir_x} {steps_y} {dir_y}\r\n"
    _no_unsafe(line, reason_detail="禁止把喷水写进步进口")
    return line.encode("ascii")


def parse_stage2_reply(raw: bytes | str) -> Stage2Reply:
    if isinstance(raw, bytes):
        text = raw.decode("ascii", errors="strict").strip()
    else:
        text = raw.strip()
    if text.startswith("MCV1"):
        raise Stage2ProtocolError("WRONG_PROTOCOL", "收到喷水协议，当前口应是 Stage 2")
    if text == _HELLO_REPLY:
        return Stage2Reply("STEP_OK", text)
    if text.startswith("STEP_OK"):
        raise Stage2ProtocolError(
            "WRONG_VERSION",
            f"固件握手版本不符：{text}，需要 v0.3，请重新编译烧录",
        )
    if text == "STEP_STOPPED":
        return Stage2Reply("STEP_STOPPED", text)
    if text == "ARMED":
        return Stage2Reply("ARMED", text)
    if text.startswith("ERR"):
        return Stage2Reply("ERR", text)

    xy_start = _XY_START_REPLY.match(text)
    if xy_start:
        return Stage2Reply(
            "STEP2_START",
            text,
            x_steps=int(xy_start.group(1)),
            x_direction=xy_start.group(2),
            y_steps=int(xy_start.group(3)),
            y_direction=xy_start.group(4),
        )

    xy_read = _XY_READ_REPLY.match(text)
    if xy_read:
        return Stage2Reply(
            "STEP2",
            text,
            x_sent=int(xy_read.group(1)),
            x_busy=xy_read.group(2) == "1",
            y_sent=int(xy_read.group(3)),
            y_busy=xy_read.group(4) == "1",
        )

    z_start = _Z_START_REPLY.match(text)
    if z_start:
        return Stage2Reply("STEPZ_START", text, z_steps=int(z_start.group(1)), z_direction=z_start.group(2))

    z_read = _Z_READ_REPLY.match(text)
    if z_read:
        losses = int(z_read.group(6)) if z_read.group(6) is not None else None
        if losses is not None and losses > 0xFFFFFFFF:
            raise Stage2ProtocolError("BAD_READZ", "电机电源事件计数无效")
        return Stage2Reply(
            "Z",
            text,
            z_up=z_read.group(1) == "1",
            z_down=z_read.group(2) == "1",
            z_sent=int(z_read.group(3)),
            z_busy=z_read.group(4) == "1",
            motor_power=None if losses is None else z_read.group(5) == "1",
            power_loss_count=losses,
        )

    pulse = _PULSE_REPLY.match(text)
    if pulse:
        return Stage2Reply("STEP_START", text, steps=int(pulse.group(1)), direction=pulse.group(2))

    read = _READ_REPLY.match(text)
    if read:
        return Stage2Reply("STEP_SENT", text, sent=int(read.group(1)), busy=read.group(2) == "1")

    if text.startswith("SPEED="):
        return Stage2Reply("SPEED", text)
    raise Stage2ProtocolError("BAD_REPLY", text)
