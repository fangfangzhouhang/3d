"""真实串口的打开及现场端口诊断。"""

from __future__ import annotations

from typing import Any


def available_ports_message() -> str:
    """列出系统检测到的端口，不尝试打开任何端口。"""

    try:
        from serial.tools import list_ports

        ports = ", ".join(sorted(port.device for port in list_ports.comports()))
    except (ImportError, OSError) as exc:
        return f"可用串口：无法枚举（{exc}）"
    return f"可用串口：{ports or '无'}"


def open_serial_port(port: str | None, baudrate: int, timeout: float) -> Any:
    if not port:
        raise PermissionError(f"未指定串口，拒绝打开 COM。{available_ports_message()}")
    try:
        import serial
    except ImportError as exc:
        raise RuntimeError(
            "缺少 pyserial。确认需要实机通信后运行：\n"
            r".\.venv\Scripts\python.exe -m pip install -r requirements\control-serial.txt"
        ) from exc

    try:
        return serial.Serial(
            port=port,
            baudrate=baudrate,
            bytesize=8,
            parity="N",
            stopbits=1,
            timeout=timeout,
            write_timeout=timeout,
        )
    except OSError as exc:
        raise serial.SerialException(f"无法打开串口 {port!r}：{exc}。{available_ports_message()}") from exc
    except ValueError as exc:
        raise ValueError(f"无法打开串口 {port!r}：{exc}。{available_ports_message()}") from exc
