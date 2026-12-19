"""Two live UIs on loopback. Only the device boundaries are substituted.

Run with the kiosk Python dependencies installed. Never pass deployment paths,
network shares, device IDs, ports or credentials. Generated charts stay in a
private temp tree. The optional output is a new directory of test screenshots.
"""
import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
from unittest.mock import patch

import cv2
import numpy as np
from server import ReviewServer, Studio
from store import Store
from verify_capture import frame, require


class NoInference:
    @staticmethod
    def capabilities():
        return {"sam": False, "llm": False}


def test_link(kiosk, root, output):
    sys.path.insert(0, str(kiosk.resolve(strict=True)))
    from demo import web_bridge, mv_camera
    from microcleaning.control_system.serial import serial_port
    import serial
    from serial.tools import list_ports

    local, share = root / "local", root / "shared"
    share.mkdir()
    config = root / "kiosk.json"
    config.write_text("{}", encoding="utf-8")
    config.with_name("kiosk.local.json").write_text(json.dumps({
        "capture_dir": str(local), "archive_dir": str(share), "run_archive_dir": None,
        "light_port": None, "serial_port": "TEST-NO-DEVICE",
    }), encoding="utf-8")
    forbidden = []

    def blocked(*args, **kwargs):
        forbidden.append(True)
        raise AssertionError("Device access is forbidden in the software test")

    charts = [cv2.imdecode(np.frombuffer(frame(n), np.uint8), cv2.IMREAD_COLOR) for n in range(1, 6)]

    class FixtureCamera:
        error = None

        def __init__(self, **kwargs):
            pass

        def preview(self):
            # A new chart appears only after the last shot has been durably written.
            return charts[min(4, sum(1 for p in local.rglob("*.png") if p.is_file()))]

        def capture_settings(self):
            return None, None

        def close(self):
            pass

    def serve(stack, httpd):
        worker = threading.Thread(target=httpd.serve_forever, args=(.05,), daemon=True)
        worker.start()
        stack.callback(worker.join, 2)
        stack.callback(httpd.server_close)
        stack.callback(httpd.shutdown)
        return str(httpd.server_port)

    with ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, {"MCV_DATA_DIR": str(root / "test-data")}))
        for owner, attr in ((serial_port, "open_serial_port"), (serial_port, "available_ports_message"),
                            (serial, "Serial"), (list_ports, "comports"), (cv2, "VideoCapture")):
            stack.enter_context(patch.object(owner, attr, blocked))
        stack.enter_context(patch.object(mv_camera, "MindVisionFrames", FixtureCamera))
        # No physical status is claimed, no controller thread opens a port.
        stack.enter_context(patch.object(web_bridge.Bridge, "refresh_z_limits", return_value=None))
        bridge = web_bridge.Bridge(root / "touch", config_path=config, mode="real", light_serial_factory=blocked)
        stack.callback(bridge.close)
        touch_port = serve(stack, web_bridge.Server(("127.0.0.1", 0), bridge))
        studio = Studio(Store(share / "cured_uncured_v1"), share, NoInference())
        stack.callback(studio.close)
        studio.ingest()
        watch = threading.Thread(target=studio.watch, args=(60,), daemon=True)
        watch.start()
        stack.callback(watch.join, 4)
        stack.callback(studio.stopping.set)
        desk_port = serve(stack, ReviewServer(studio, "127.0.0.1", 0))
        result = subprocess.run(["node", str(Path(__file__).parent / "web/link.contract.cjs"),
                                 touch_port, desk_port, str(output)], check=True, text=True,
                                stdout=subprocess.PIPE, encoding="utf-8", timeout=95)
        browser = json.loads(result.stdout)
        [group] = bridge.capture_store.selection_list()["groups"]
        require(group["state"] == "received" and group["received_at"], "kiosk did not see receipt")
        require(len(group["photos"]) == 5, "lost local photos")
        expected = {}
        for n, photo in enumerate(group["photos"], start=1):
            original = bridge.capture_store.selection_image(group["group_id"], photo["file"])
            pixels = cv2.imdecode(np.frombuffer(original, np.uint8), cv2.IMREAD_GRAYSCALE)
            require(np.array_equal(pixels, cv2.cvtColor(charts[n-1], cv2.COLOR_BGR2GRAY)), "wrong original")
            if n in (1, 3, 5):
                expected[photo["file"]] = sha256(original).hexdigest()
        items = studio.store.items()
        require(len(items) == 3 and {r["name"]: r["id"] for r in items} == expected, "wrong charts")
        require(all(r["group"] == group["group_id"] and not r["human_verified"] and r["status"] == "pending"
                    and not r["train_allowed"] for r in items), "wrong provenance")
        require(any("检查边缘" in r["capture"]["notes"] and r["capture"]["role"] == "recheck" for r in items),
                "operator edits missing")
        require(not list(share.glob("camera-*.png")), "unselected files bypassed the picker")
        [receipt] = (share / "dataset_receipts").glob("*.json")
        proof = json.loads(receipt.read_bytes())
        require(proof["submission_id"] == group["submission_id"] and proof["received_at"] == group["received_at"]
                and proof["group_id"] == group["group_id"] and proof["count"] == 3
                and {r["file"]: r["sha256"] for r in proof["photos"]} == expected, "acknowledgement mismatch")
        [registration] = (share / "dataset_inbox" / group["group_id"] / "uncured").glob("*group.json")
        claim = json.loads(registration.read_bytes())["workbench"]
        require(not forbidden and not bridge.snapshot()["armed"], "unexpected hardware control")
        require(bridge.snapshot()["workflow"] is None and not list((root/"touch"/"workflow-runs").glob("*/report.*")),
                "capture started a development workflow")
        metadata_bound = bool(claim.get("metadata_sha256") and
                              proof.get("metadata_sha256") == claim["metadata_sha256"])
        require(metadata_bound, "registration digest is not bound to the receipt")
        return dict(status="PASS", evidence="synthetic charts, two real local HTTP services",
                    bridge_mode="real", physical_devices=False, real_smb=False, live_cloud=False,
                    camera_provider="fixture", serial_calls=0, originals_matched=5, workbench_hashes_matched=3,
                    operator_metadata_bound=metadata_bound, verified=0, formal_workflows=0,
                    kiosk_state=group["state"], receiver_issues=studio.receiver()["issues"], **browser)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kiosk", type=Path, required=True, help="selection-enabled MicroCleaningVision checkout")
    parser.add_argument("--output", type=Path, help="new directory for synthetic browser proof")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="mcv-live-ui-") as tmp:
        output = args.output or Path(tmp) / "screens"
        output.mkdir(parents=True, exist_ok=False)
        report = test_link(args.kiosk, Path(tmp), output.absolute())
        summary = json.dumps(report, ensure_ascii=False, indent=2)
        (output / "link.json").write_text(summary + "\n", encoding="utf-8")
        print(summary)
