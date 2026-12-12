"""Only for local offline tests. No serial opens, enumerations, or physical camera."""
import serial
from serial.tools import list_ports
import cv2

def denied(*args, **kwargs):
    raise AssertionError("Offline audit prohibits device access")
serial.Serial = serial.serial_for_url = denied
list_ports.comports = list_ports.grep = lambda *a, **kw: []
cv2.VideoCapture = denied
cv2.setNumThreads(1)
OFFLINE_GUARD = True
