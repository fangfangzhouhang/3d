"""Independent UART control for the kiosk's PFS123B work light."""

from __future__ import annotations

import logging
from threading import Event, Lock, Thread
from time import monotonic

HELLO = b"\xaa" + bytes(24) + bytes.fromhex("ef 5e 55")
HELLO_REPLY = bytes.fromhex("dd d0 04 00 03 01 02 03 0d 0a")
LED_COMMAND = 0xA0
PRESENCE_REPORT = 0xD1
_READ_TIMEOUT = 0.05
_WRITE_TIMEOUT = 0.12
_HELLO_TIMEOUT = 0.35
_POLL_INTERVAL = 0.10
_LOG = logging.getLogger(__name__)


def build_frame(command: int, data: bytes) -> bytes:
    """Build a BB frame including its command/length/data checksum."""
    payload = bytes((command, len(data))) + data
    return b"\xbb" + payload + bytes((sum(payload) & 0xFF, 0x55))


class _FrameReader:
    """Retain partial reports between reads and resynchronize after bad frames."""

    def __init__(self):
        self._buffer = bytearray()

    def feed(self, chunk: bytes):
        self._buffer.extend(chunk)
        while self._buffer:
            start = self._buffer.find(b"\xbb")
            if start < 0:
                self._buffer.clear()
                return
            del self._buffer[:start]
            if len(self._buffer) < 3:
                return
            command, length = self._buffer[1:3]
            if command == PRESENCE_REPORT and length != 1:
                del self._buffer[0]
                continue
            end = 5 + length
            if len(self._buffer) < end:
                return
            frame = bytes(self._buffer[:end])
            if frame[-1] != 0x55 or frame[-2] != sum(frame[1:-2]) & 0xFF:
                del self._buffer[0]
                continue
            del self._buffer[:end]
            yield command, frame[3:-2]


def _serial_factory(**settings):
    import serial

    return serial.Serial(**settings)


class LightController:
    """Hold observed connection state separately from potentially slow serial I/O."""

    def __init__(self, port="COM21", baud=38400, default_percent=50, *,
                 mock=False, serial_factory=None, on_change=None):
        self._port = port.strip() if isinstance(port, str) else ""
        self._baud = baud if type(baud) is int and baud > 0 else None
        self._mock = mock
        self._serial_factory = serial_factory or _serial_factory
        self._on_change = on_change
        self._serial = None
        self._frames = _FrameReader()
        self._state_lock = Lock()
        self._io_lock = Lock()
        self._closed = Event()
        self._poller = None
        preset = min(100, max(0, default_percent)) if type(default_percent) is int else 50
        self._state = dict(available=mock, percent=preset, module_present=None,
                           enabled=False if mock else None, restore_percent=preset or 50)

    def snapshot(self) -> dict:
        with self._state_lock:
            return self._state.copy()

    def _update(self, **changes) -> bool:
        with self._state_lock:
            changed = any(self._state[key] != value for key, value in changes.items())
            self._state.update(changes)
            return changed

    def _notify(self, changed: bool) -> None:
        if changed and self._on_change is not None:
            try:
                self._on_change()
            except Exception:
                _LOG.exception("Could not publish light status")

    def _read_reports(self, data: bytes) -> bool:
        changed = False
        for command, payload in self._frames.feed(data):
            if command == PRESENCE_REPORT:
                changed |= self._update(module_present=payload == b"\x00")
        return changed

    @staticmethod
    def _write(port, data: bytes) -> None:
        if port.write(data) != len(data):
            raise OSError("short lighting UART write")

    def _read_handshake(self, port) -> bytes:
        buffer = bytearray()
        deadline = monotonic() + _HELLO_TIMEOUT
        while not self._closed.is_set() and monotonic() < deadline:
            buffer.extend(port.read(min(max(port.in_waiting, 1), 256)))
            offset = buffer.find(HELLO_REPLY)
            if offset >= 0:
                # Preserve complete or partial unsolicited frames alongside the reply.
                return bytes(buffer[:offset] + buffer[offset + len(HELLO_REPLY):])
        raise OSError("unexpected lighting handshake reply")

    @staticmethod
    def _close_port(port) -> None:
        try:
            port.close()
        except Exception:
            _LOG.warning("Could not close lighting UART")

    def _connect(self) -> bool:
        if self._serial is not None or not self._port or self._baud is None:
            return False
        port = None
        try:
            port = self._serial_factory(port=self._port, baudrate=self._baud,
                                        timeout=_READ_TIMEOUT, write_timeout=_WRITE_TIMEOUT)
            if self._closed.is_set():
                self._close_port(port)
                return False
            self._write(port, HELLO)
            unsolicited = self._read_handshake(port)
        except Exception as error:
            if port is not None:
                self._close_port(port)
            _LOG.warning("Lighting UART unavailable (%s)", type(error).__name__)
            return False
        self._serial = port
        self._frames = _FrameReader()
        changed = self._update(available=True)
        changed |= self._read_reports(unsolicited)
        if self._poller is None:
            self._poller = Thread(target=self._poll_reports, name="kiosk-light", daemon=True)
            try:
                self._poller.start()
            except RuntimeError:
                self._poller = None
                _LOG.warning("Lighting UART report reader could not start")
        return changed

    def _disconnect(self) -> bool:
        port, self._serial = self._serial, None
        if port is not None:
            self._close_port(port)
        return self._update(available=False)

    def _poll_reports(self) -> None:
        try:
            while not self._closed.wait(_POLL_INTERVAL):
                with self._io_lock:
                    changed = False
                    if self._serial is not None and not self._closed.is_set():
                        try:
                            waiting = min(self._serial.in_waiting, 256)
                            if waiting:
                                changed = self._read_reports(self._serial.read(waiting))
                        except Exception as error:
                            _LOG.warning("Lighting UART read failed (%s)", type(error).__name__)
                            changed = self._disconnect()
                self._notify(changed)
        finally:
            with self._io_lock:
                changed = self._disconnect()
            self._notify(changed)

    def probe(self) -> bool:
        """Open on first use and verify the board without changing illumination."""
        with self._io_lock:
            if self._closed.is_set():
                return False
            changed = False if self._mock else self._connect()
            available = self._mock or self._serial is not None
        self._notify(changed)
        return available

    def set_percent(self, percent: int) -> bool:
        """Send one brightness command. This board does not acknowledge LED writes."""
        with self._io_lock:
            if self._closed.is_set():
                return False
            changed = False if self._mock else self._connect()
            sent = self._mock or self._serial is not None
            if sent and not self._mock:
                command = build_frame(LED_COMMAND, bytes((0xE6, round(percent * 127 / 100))))
                try:
                    self._write(self._serial, command)
                except Exception as error:
                    _LOG.warning("Lighting UART write failed (%s)", type(error).__name__)
                    changed |= self._disconnect()
                    sent = False
            if sent:
                state = dict(percent=percent, enabled=percent > 0)
                if percent:
                    state["restore_percent"] = percent
                changed |= self._update(**state)
        self._notify(changed)
        return sent

    def close(self) -> None:
        self._closed.set()
        # The reader also closes any port owned by a request that was already active.
        changed = False
        if self._io_lock.acquire(timeout=_WRITE_TIMEOUT):
            try:
                changed = self._disconnect()
            finally:
                self._io_lock.release()
        self._notify(changed)
        if self._poller is not None:
            self._poller.join(_WRITE_TIMEOUT)
