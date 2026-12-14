"""Offline F407 RC2 serial fixture for the Stage 2 motion path."""

from __future__ import annotations

from collections import deque
from threading import Lock


class FakeF407:
    """Keep board authorization and per-motion counts across host port opens."""

    def __init__(self) -> None:
        self.writes: list[bytes] = []
        self.replies: list[bytes] = []
        self.boot_id = "3A" * 16
        self.safety = "DISARMED"
        self.closed = False
        self._counts = {"X": 0, "Y": 0, "Z": 0}
        self._active: dict[str, int] = {}
        self._pending: deque[bytes] = deque()
        self._lock = Lock()

    def open(self, **_serial_options) -> FakeF407:
        with self._lock:
            self.closed = False
        return self

    def close(self) -> None:
        with self._lock:
            self.closed = True

    def flush(self) -> None:
        pass

    def reset_input_buffer(self) -> None:
        with self._lock:
            self._pending.clear()

    def readline(self) -> bytes:
        with self._lock:
            return self._pending.popleft() if self._pending else b""

    def write(self, data: bytes) -> int:
        with self._lock:
            if self.closed:
                raise OSError("The fake F407 serial connection is closed")
            self.writes.append(data)
            assert data.endswith(b"\r\n"), data
            reply = (self._reply(data[:-2].decode("ascii")) + "\r\n").encode("ascii")
            self.replies.append(reply)
            self._pending.append(reply)
        return len(data)

    def _reply(self, command: str) -> str:
        if command == "HELLO":
            return "STEP_OK v0.3"
        if command == "MCV1|INFO":
            return f"MCV1|INFO|FW=3.3.3|BOOT={self.boot_id}|CAPS=XYZ,ARM1,DISARM,FLUID_OFF"
        if command == "MCV1|STATUS":
            faults = "00000008" if self.safety == "FAULT_LATCHED" else "00000000"
            return (
                f"MCV1|STATUS|ESTOP=UNKNOWN|PUMP=NOT_ENABLED|SAFETY={self.safety}"
                f"|FAULTS={faults}|VALVE=NOT_ENABLED|FLUID=IDLE|LAST={faults}"
            )
        if command == "ARM":
            if self.safety == "FAULT_LATCHED":
                return "ERR: FAULT"
            if self.boot_id in {"PENDING", "UNAVAILABLE"}:
                return "ERR: BOOT_UNAVAILABLE"
            if self.safety != "DISARMED":
                return "ERR: ARM_REJECTED"
            self.safety = "AUTHORIZED"
            return "ARMED"
        if command in {"STOP", "DISARM"}:
            self._active.clear()
            if self.safety == "FAULT_LATCHED":
                return "ERR: FAULT"
            self.safety = "DISARMED"
            return "STEP_STOPPED" if command == "STOP" else "DISARMED"
        if command == "READXY":
            self._complete({"X", "Y"})
            return (
                f"STEP2 X={self._counts['X']} BX={int('X' in self._active)} "
                f"Y={self._counts['Y']} BY={int('Y' in self._active)}"
            )
        if command == "READZ":
            self._complete({"Z"})
            return f"Z UP=0 DOWN=0 SENT={self._counts['Z']} BUSY={int('Z' in self._active)}"
        if command.startswith("MOVEXY "):
            return self._movexy(command.split())
        if command.startswith("PULSEZ "):
            return self._pulsez(command.split())
        return "ERR: BAD_CMD"

    def _complete(self, axes: set[str]) -> None:
        # Targeted tests use immediate completion at the first position query.
        for axis in axes & self._active.keys():
            self._counts[axis] = self._active.pop(axis)
        if self.safety == "EXECUTING" and not self._active:
            self.safety = "DISARMED"

    def _motion_denial(self) -> str | None:
        if self.safety == "FAULT_LATCHED":
            return "ERR: FAULT"
        if self.safety == "EXECUTING":
            return "ERR: BUSY"
        if self.safety != "AUTHORIZED":
            return "ERR: ARM_REQUIRED"
        return None

    def _movexy(self, fields: list[str]) -> str:
        if len(fields) != 5:
            return "ERR: BAD_MOVEXY"
        _, nx, dx, ny, dy = fields
        if not (self._valid_count(nx) and self._valid_count(ny)):
            return "ERR: BAD_MOVEXY"
        if dx not in {"FWD", "REV"} or dy not in {"FWD", "REV"}:
            return "ERR: BAD_MOVEXY"
        denial = self._motion_denial()
        if denial:
            return denial
        self._active = {axis: int(count) for axis, count in (("X", nx), ("Y", ny)) if int(count)}
        if self._active:
            self.safety = "EXECUTING"
        return f"STEP2_START X={nx} {dx} Y={ny} {dy}"

    def _pulsez(self, fields: list[str]) -> str:
        if len(fields) != 3:
            return "ERR: BAD_PULSEZ"
        _, count, direction = fields
        if not self._valid_count(count) or int(count) == 0 or direction not in {"UP", "DOWN"}:
            return "ERR: BAD_PULSEZ"
        denial = self._motion_denial()
        if denial:
            return denial
        if direction == "DOWN":
            return "ERR: Z_LIMIT"
        self._active = {"Z": int(count)}
        self.safety = "EXECUTING"
        return f"STEPZ_START N={count} UP"

    @staticmethod
    def _valid_count(text: str) -> bool:
        return text.isdecimal() and int(text) <= 20_000


class PoweredF407(FakeF407):
    """Offline board with the PC3 status extension; retain legacy byte fixtures."""

    READ_ONLY = {b"HELLO\r\n", b"MCV1|INFO\r\n", b"MCV1|STATUS\r\n",
                 b"READZ\r\n", b"READXY\r\n"}
    motor_power = True
    power_loss_count = 0

    def _reply(self, command):
        if command == "READZ":
            return (super()._reply(command)
                    + f" POWER={int(self.motor_power)} LOSS={self.power_loss_count}")
        if not self.motor_power and (command == "ARM" or command.startswith(("PULSEZ ", "MOVEXY "))):
            return "ERR: POWER_OFF"
        return super()._reply(command)
