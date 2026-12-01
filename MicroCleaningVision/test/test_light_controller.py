from collections import deque
from threading import Event

import pytest

from demo.light_controller import HELLO, HELLO_REPLY, LightController, build_frame


class FakeSerial:
    def __init__(self, *reply_parts):
        self.reply_parts = reply_parts
        self.pending = deque()
        self.writes = []
        self.closed = False
        self.fail_write = False
        self.fail_read = False

    @property
    def in_waiting(self):
        if self.fail_read:
            raise OSError("read error")
        return len(self.pending[0]) if self.pending else 0

    def read(self, size):
        if not self.pending:
            return b""
        data = self.pending.popleft()
        if len(data) > size:
            self.pending.appendleft(data[size:])
        return data[:size]

    def write(self, value):
        self.writes.append(value)
        if value == HELLO:
            self.pending.extend(self.reply_parts)
        elif self.fail_write:
            return len(value) - 1
        return len(value)

    def close(self):
        self.closed = True


def test_frame_builder_preserves_payload_and_modulo_checksum():
    assert build_frame(0xA0, b"\xe6\x40") == bytes.fromhex("bb a0 02 e6 40 c8 55")
    assert build_frame(0xD1, b"\x00") == bytes.fromhex("bb d1 01 00 d2 55")


def test_probe_is_lazy_and_accepts_fragmented_exact_reply_without_turning_on_light():
    presence = build_frame(0xD1, b"\x00")
    port = FakeSerial(b"\xfe" + presence[:3], presence[3:] + HELLO_REPLY[:4], HELLO_REPLY[4:7], HELLO_REPLY[7:])
    opened = []
    controller = LightController(serial_factory=lambda **config: opened.append(config) or port)
    try:
        assert not opened
        assert controller.snapshot() == {
            "available": False, "percent": 50, "module_present": None,
            "enabled": None, "restore_percent": 50,
        }
        assert controller.probe()
        assert controller.probe()
        assert opened == [{"port": "COM21", "baudrate": 38400, "timeout": .05, "write_timeout": .12}]
        assert port.writes == [bytes.fromhex("aa") + bytes(24) + bytes.fromhex("ef 5e 55")]
        assert len(HELLO) == 28
        assert controller.snapshot() == {
            "available": True, "percent": 50, "module_present": True,
            "enabled": None, "restore_percent": 50,
        }
    finally:
        controller.close()
    assert port.closed


@pytest.mark.parametrize(("percent", "command"), [
    (0, "bb a0 02 e6 00 88 55"),
    (50, "bb a0 02 e6 40 c8 55"),
    (100, "bb a0 02 e6 7f 07 55"),
])
def test_brightness_one_write_no_ack_and_cached_level(percent, command):
    port = FakeSerial(HELLO_REPLY)
    controller = LightController(default_percent=35, serial_factory=lambda **_: port)
    try:
        assert controller.set_percent(percent)
        assert port.writes == [HELLO, bytes.fromhex(command)]
        assert controller.snapshot()["percent"] == percent
        assert controller.snapshot()["enabled"] == (percent > 0)
        assert controller.snapshot()["restore_percent"] == (percent or 35)
    finally:
        controller.close()


def test_unsolicited_presence_validates_checksum_and_keeps_partial_frames():
    port = FakeSerial(HELLO_REPLY)
    updated = Event()
    controller = LightController(serial_factory=lambda **_: port, on_change=updated.set)
    try:
        assert controller.probe()
        updated.clear()
        wrong_checksum = bytes.fromhex("bb d1 01 00 d3 55")
        wrong_trailer = bytes.fromhex("bb d1 01 00 d2 54")
        presence = build_frame(0xD1, b"\x00")
        temperature = build_frame(0xC1, b"\x00\x00")
        port.pending.extend([wrong_checksum + wrong_trailer + temperature + presence[:4], presence[4:]])
        assert updated.wait(1)
        assert controller.snapshot()["module_present"] is True
        assert "temperature" not in controller.snapshot()
        updated.clear()
        port.pending.append(build_frame(0xD1, b"\x01"))
        assert updated.wait(1)
        assert controller.snapshot()["module_present"] is False
    finally:
        controller.close()


def test_bad_handshake_never_sends_led_command_and_can_retry(monkeypatch):
    monkeypatch.setattr("demo.light_controller._HELLO_TIMEOUT", 0.02)
    bad = FakeSerial(HELLO_REPLY[:-1] + b"\x0b")
    good = FakeSerial(HELLO_REPLY)
    ports = iter((bad, good))
    controller = LightController(serial_factory=lambda **_: next(ports))
    try:
        assert not controller.set_percent(80)
        assert bad.closed
        assert bad.writes == [HELLO]
        assert not controller.snapshot()["available"]
        assert controller.snapshot()["percent"] == 50
        assert controller.probe()
        assert good.writes == [HELLO]
        assert controller.snapshot()["available"]
    finally:
        controller.close()


def test_open_error_invalid_config_and_partial_write_fail_closed():
    def fail(**_):
        raise OSError("port unavailable")

    controller = LightController(serial_factory=fail)
    assert not controller.probe()
    assert not controller.snapshot()["available"]
    controller.close()

    opened = []
    controller = LightController(port=None, serial_factory=lambda **_: opened.append(True))
    assert not controller.probe()
    assert not opened
    controller.close()

    port = FakeSerial(HELLO_REPLY)
    controller = LightController(serial_factory=lambda **_: port)
    try:
        assert controller.set_percent(20)
        port.fail_write = True
        assert not controller.set_percent(90)
        assert not controller.snapshot()["available"]
        assert controller.snapshot()["percent"] == 20
        assert port.closed
    finally:
        controller.close()


def test_reader_error_degrades_without_losing_last_successful_setting():
    port = FakeSerial(HELLO_REPLY)
    updated = Event()
    controller = LightController(serial_factory=lambda **_: port, on_change=updated.set)
    try:
        assert controller.set_percent(65)
        updated.clear()
        port.fail_read = True
        assert updated.wait(1)
        assert controller.snapshot()["available"] is False
        assert controller.snapshot()["percent"] == 65
        assert port.closed
    finally:
        controller.close()


def test_mock_uses_no_serial_and_notifications_can_read_the_snapshot():
    def unexpected(**_):
        pytest.fail("Mock lighting must not open serial")

    observed = []
    controller = LightController(default_percent=0, mock=True, serial_factory=unexpected,
                                 on_change=lambda: observed.append(controller.snapshot()))
    try:
        assert controller.probe()
        assert controller.snapshot()["restore_percent"] == 50
        assert controller.snapshot()["enabled"] is False
        assert controller.set_percent(75)
        assert controller.set_percent(0)
        assert controller.snapshot()["restore_percent"] == 75
        assert [row["percent"] for row in observed] == [75, 0]
    finally:
        controller.close()
    assert not controller.probe()
    assert not controller.set_percent(100)
