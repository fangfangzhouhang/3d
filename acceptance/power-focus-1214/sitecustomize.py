"""Deny physical serial opens and replace enumeration before importing application code."""
import serial
import serial.tools.list_ports as ports
def blocked(*args, **kwargs):
    raise AssertionError("Hardware disabled during offline acceptance")
def empty(*args, **kwargs):
    return []
serial.Serial.open = blocked
ports.comports = empty
if hasattr(ports, "list_ports_windows"):
    ports.list_ports_windows.comports = empty

