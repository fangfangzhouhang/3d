"""离线验证端口诊断、字节日志和维护脚本参数。"""

import logging
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from microcleaning.control_system.serial.f103_session import F103SerialSession
from microcleaning.control_system.serial.stage2_link import Stage2SerialLink, Stage2TransmitError
from microcleaning.control_system.serial.stm32_serial import STM32SerialController

from .test_stage2_link import ScriptedStage2, _send


def _ping_stm32(port):
    STM32SerialController(port=port).ping()


def _transmit_stage2(port):
    _send(Stage2SerialLink(port=port, armed=True))


def _open_f103(port):
    session = F103SerialSession(port=port)
    try:
        session.acquire("mcv1", object())
    finally:
        session.close()


@pytest.fixture(params=[_ping_stm32, _transmit_stage2, _open_f103], ids=["stm32", "stage2", "f103"])
def open_port(request):
    return request.param


@pytest.fixture
def port_list(monkeypatch):
    from serial.tools import list_ports

    enumerate_ports = Mock(return_value=[SimpleNamespace(device="COM7"), SimpleNamespace(device="COM24")])
    monkeypatch.setattr(list_ports, "comports", enumerate_ports)
    return enumerate_ports


def test_open_failure_lists_available_ports(monkeypatch, open_port, port_list):
    import serial

    unavailable = "COM999"
    open_serial = Mock(side_effect=serial.SerialException("port does not exist"))
    monkeypatch.setattr(serial, "Serial", open_serial)

    with pytest.raises((serial.SerialException, Stage2TransmitError)) as error:
        open_port(unavailable)

    assert str(error.value).endswith("可用串口：COM24, COM7")
    assert unavailable in str(error.value)
    assert "port does not exist" in str(error.value)
    assert open_serial.call_args.kwargs["port"] == unavailable


def test_missing_port_lists_available_ports_without_opening(monkeypatch, open_port, port_list):
    import serial

    open_serial = Mock()
    monkeypatch.setattr(serial, "Serial", open_serial)
    with pytest.raises(PermissionError, match="可用串口：COM24, COM7"):
        open_port(None)
    open_serial.assert_not_called()


def test_empty_port_list_does_not_hide_open_failure(monkeypatch, port_list):
    import serial

    port_list.return_value = []
    monkeypatch.setattr(serial, "Serial", Mock(side_effect=serial.SerialException("port does not exist")))
    with pytest.raises(serial.SerialException, match="port does not exist.*可用串口：无"):
        _ping_stm32("COM999")


def test_stage2_debug_records_crlf_in_both_directions(caplog):
    link = Stage2SerialLink(armed=True, connection=ScriptedStage2())
    with caplog.at_level(logging.DEBUG, logger=Stage2SerialLink.__module__):
        _send(link)

    assert (Stage2SerialLink.__module__, logging.DEBUG, "TX " + b"HELLO\r\n".hex()) in caplog.record_tuples
    assert (Stage2SerialLink.__module__, logging.DEBUG, "RX " + b"STEP_OK v0.3\r\n".hex()) in caplog.record_tuples


@pytest.mark.parametrize("shared", [False, True], ids=["direct", "session"])
def test_stm32_debug_keeps_original_bytes_and_logs_once(caplog, shared):
    response = b"MCV1|PONG\r\n"
    raw = Mock(spec=["write", "readline"])
    raw.write.side_effect = len
    raw.readline.return_value = response
    session = F103SerialSession(connection=raw) if shared else None
    controller = STM32SerialController(session=session) if shared else STM32SerialController(connection=raw)
    module = F103SerialSession.__module__ if shared else STM32SerialController.__module__

    try:
        with caplog.at_level(logging.INFO):
            assert controller.ping().kind == "PONG"
        assert not caplog.records

        with caplog.at_level(logging.DEBUG):
            assert controller.ping().kind == "PONG"
        assert caplog.record_tuples == [
            (module, logging.DEBUG, "TX " + b"MCV1|PING\n".hex()),
            (module, logging.DEBUG, "RX " + response.hex()),
        ]
        if session is not None:
            assert session.serial_events[-1]["line"] == "MCV1|PONG"
    finally:
        controller.close()
        if session is not None:
            session.close()


def test_f103_debug_keeps_bytes_read_while_draining(caplog):
    response = b"MCV1|PONG\r\n"
    raw = Mock(spec=["in_waiting", "read"])
    raw.in_waiting = len(response)
    raw.read.return_value = response
    session = F103SerialSession(connection=raw)
    lease = object()
    try:
        session.acquire("mcv1", lease)
        with caplog.at_level(logging.DEBUG, logger=F103SerialSession.__module__):
            session.release(lease)
    finally:
        session.close()

    raw.read.assert_called_once_with(len(response))
    assert (F103SerialSession.__module__, logging.DEBUG, "RX drain " + response.hex()) in caplog.record_tuples


def test_center_object_requires_explicit_port(monkeypatch, capsys, port_list):
    from scripts import center_object

    monkeypatch.setattr(sys, "argv", ["center_object.py"])
    with pytest.raises(SystemExit) as error:
        center_object.main()

    assert error.value.code == 2
    stderr = capsys.readouterr().err
    assert "请显式指定 --serial-port" in stderr
    assert "可用串口：COM24, COM7" in stderr

    monkeypatch.setattr(sys, "argv", ["center_object.py", "--serial-port", "COM24"])
    with pytest.raises(SystemExit) as error:
        center_object.main()

    assert error.value.code == 2
    assert "仅允许 --maintenance-mode --no-spray" in capsys.readouterr().err
