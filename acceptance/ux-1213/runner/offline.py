"""Loopback-only, synthetic camera and isolated temporary data."""
import argparse
import json
import os
from pathlib import Path
import secrets
import shutil
import sys
import tempfile

import cv2
import serial
import serial.tools.list_ports

def blocked(*args, **kwargs):
    raise RuntimeError("Offline only")

serial.Serial.open = blocked
serial.tools.list_ports.comports = lambda *a, **kw: []
cv2.VideoCapture = blocked
for key in list(os.environ):
    if key.startswith(("MCV_", "MICROCLEANING_")):
        os.environ.pop(key)
here = Path(__file__).resolve().parent
sys.path.insert(0, str(here / "app"))
from demo import mv_camera, xy_scan
mv_camera.load_mvsdk = blocked
from demo.web_bridge import Bridge, Server

parser = argparse.ArgumentParser()
parser.add_argument("--port", type=int, default=0)
parser.add_argument("--data", type=Path)
parser.add_argument("--full-size", action="store_true")
parser.add_argument("--sample", action="store_true")
args = parser.parse_args()
if not 0 <= args.port <= 65535:
    parser.error("Invalid port")
root = args.data.resolve() if args.data else Path(tempfile.mkdtemp(prefix="kiosk-local-"))
if root.is_relative_to(here) or root.is_symlink():
    parser.error("Choose a separate data folder")
if root.exists() and any(root.iterdir()) and not (root / ".offline-only").is_file():
    parser.error("Choose a new data folder")
root.mkdir(parents=True,exist_ok=True)
(root / ".offline-only").touch()
if args.sample:
    inbox = root / "bridge/calibration/inbox"
    if not inbox.exists():
        shutil.copytree(here/"sample",inbox)
    elif not (inbox / "batch.json").exists():
        parser.error("Use a new data folder to import the sample")
os.environ["MCV_DATA_DIR"] = str(root / "data")
pin = str(secrets.randbelow(900000) + 100000)
(root / "kiosk.local.json").write_text(json.dumps({"pin":pin,"port":args.port}),encoding="utf-8")
if not args.full_size:
    native_plan = xy_scan.plan_scan
    def compact(width,height,**settings):
        settings.update(frame_width_px=128,frame_height_px=86,pixel_pitch_mm=.006875)
        return native_plan(width,height,**settings)
    xy_scan.plan_scan = compact
bridge = Bridge(root/"bridge",mode="mock",config_path=root/"kiosk.json",tick=.01,timeout=30)
assert bridge.mode == "mock" and bridge._camera_provider is None
server = Server(("127.0.0.1",args.port),bridge)
try:
    print(json.dumps({"url":f"http://127.0.0.1:{server.server_port}/", "mode":"mock",
                      "data":str(root),"temporary_pin":pin,"compact":not args.full_size}),flush=True)
    server.serve_forever(poll_interval=.2)
except KeyboardInterrupt:
    pass
finally:
    bridge.close()
    server.server_close()
