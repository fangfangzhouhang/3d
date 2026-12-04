"""Regression and integration tests for S1 (XY scale single source), S2 (scan travel pre-check),
and S3(d) (archived report navigation safety)."""

from __future__ import annotations

import importlib
import json
import re
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from demo import manual_jog, xy_scale, xy_scan
from demo.jog_panel import position_text
from demo.web_bridge import Bridge, IntentError, Server, VERSION
from demo.workflow_archive import WorkflowArchive
from microcleaning.control_system.planning.stage2_position import Stage2Position


def _wait_until(predicate, timeout=6.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("condition not met before timeout")


class ScaleSingleSourceTests(unittest.TestCase):
    def test_single_source_placeholder_comment_and_no_legacy_literals(self):
        project = Path(__file__).resolve().parents[1]
        scale_src = (project / "demo" / "xy_scale.py").read_text(encoding="utf-8")
        self.assertEqual(xy_scale.STEPS_PER_MM, 320.0)
        self.assertEqual(xy_scale.Z_STEPS_PER_MM, 1000.0)
        self.assertIn(
            "待实测标定——驱动现为 5000 脉冲/转，导程待 5000 步行程实测定案，标定后只改此处",
            scale_src,
        )

        manual_src = (project / "demo" / "manual_jog.py").read_text(encoding="utf-8")
        self.assertNotRegex(manual_src, r"\b320\b")
        self.assertIn("demo.xy_scale.STEPS_PER_MM", manual_src)

        for rel in (
            "demo/jog_panel.py",
            "demo/xy_scan.py",
            "demo/web_bridge.py",
            "webui/pages.js",
            "webui/app.js",
            "webui/knob-controls.js",
            "webui/xy-scale.js",
            "webui/xy-scale-constants.js",
            "tools/kiosk/kiosk.json",
            "tools/kiosk/config.py",
        ):
            src = (project / rel).read_text(encoding="utf-8")
            self.assertIsNone(
                re.search(r"\b320(?:\.0)?\b", src),
                f"unexpected literal 320 remaining in {rel}",
            )

    def test_changing_single_source_updates_jog_ledger_and_scan_plan_together(self):
        base_plan = xy_scan.plan_scan(3, 3)
        base_last = base_plan.tiles[-1]

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(xy_scale, "STEPS_PER_MM", 640.0):
                importlib.reload(manual_jog)
                try:
                    # 1. 点动预设与标签同步翻倍
                    self.assertEqual(manual_jog.STEP_PRESETS, (64, 320, 640, 3200, 6400, 12800))
                    self.assertEqual(manual_jog.STEP_LABELS, ("0.1 mm", "0.5 mm", "1 mm", "5 mm", "10 mm", "20 mm"))
                    specs = xy_scale.xy_gear_specs()
                    self.assertEqual(specs[2]["value"], 640)
                    self.assertEqual(specs[2]["detail"], "640 步")

                    # 2. 账本显示同步变化（640 步 = 1.00 mm；Z 仍保持 1000 步/mm）
                    pos = Stage2Position(True, 640, -320, None, None, None, "", z_steps=1000)
                    text = position_text(pos)
                    self.assertIn("≈1.00 mm", text)
                    self.assertIn("≈-0.50 mm", text)
                    self.assertIn("≈1.000 mm", text)

                    # 3. 扫描计划步数同步翻倍
                    scaled_plan = xy_scan.plan_scan(3, 3)
                    self.assertEqual(scaled_plan.steps_per_mm, 640.0)
                    self.assertAlmostEqual(
                        scaled_plan.tiles[-1].x_steps / base_last.x_steps,
                        2.0,
                        delta=0.02,
                    )

                    # 4. Bridge snapshot + HTTP /xy-scale-constants.js + scan_previews 同步变化
                    bridge = Bridge(tmp, mode="mock", tick=0.01)
                    try:
                        snap = bridge.snapshot()
                        self.assertEqual(snap["steps_per_mm"], 640)
                        self.assertEqual(snap["z_steps_per_mm"], 1000)
                        self.assertEqual(snap["scan_previews"]["3"]["steps_per_mm"], 640)
                    finally:
                        bridge.close()
                finally:
                    pass
            importlib.reload(manual_jog)
            self.assertEqual(manual_jog.STEP_PRESETS[2], 320)


class ScanTravelPrecheckTests(unittest.TestCase):
    def _armed_bridge(self, root: Path, scan_config: dict):
        config_path = root / "kiosk.json"
        config_path.write_text(
            json.dumps({"pin": None, "port": 0, "scan": scan_config}, ensure_ascii=False),
            encoding="utf-8",
        )
        bridge = Bridge(root / "bridge", mode="mock", config_path=config_path, tick=0.01)
        self.addCleanup(bridge.close)

        def send(intent, args=None):
            return bridge.submit(
                {"protocol": VERSION, "request_id": str(uuid4()), "intent": intent, "args": args or {}}
            )

        def answer(value=True):
            _wait_until(lambda: bool(bridge.snapshot().get("confirmation")))
            conf = bridge.snapshot()["confirmation"]
            send("confirm", {"id": conf["id"], "answer": value})

        send("camera.open")
        _wait_until(lambda: not bridge.snapshot()["busy"] and bridge.snapshot()["camera"])
        send("zero")
        answer(True)
        _wait_until(lambda: not bridge.snapshot()["busy"] and bridge.snapshot()["position"]["known"])
        send("arm", {"mode": "session"})
        _wait_until(lambda: not bridge.snapshot()["busy"] and bridge.snapshot()["armed"])
        return bridge, send

    def test_out_of_range_scan_is_rejected_with_zero_serial_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            # 3x3 covers roughly X[0, +704], Y[-754, 0] steps at 320 steps/mm.
            # Allowing up to X <= 500 must reject before any serial write.
            bridge, send = self._armed_bridge(
                Path(tmp),
                {"xy_travel_box_steps": [-1000, 500, -1000, 1000]},
            )
            preview = bridge.snapshot()["scan_previews"]["3"]
            self.assertIs(preview["in_range"], False)
            self.assertIsNotNone(preview["range_error"])

            writes_before = list(bridge.serial.writes)
            opens_before = bridge.serial.opens
            with self.assertRaises(IntentError) as ctx:
                send("detect", {"size_mm": 3})
            self.assertEqual(ctx.exception.code, "SCAN_OUT_OF_RANGE")
            self.assertIn("#", str(ctx.exception))
            self.assertRegex(str(ctx.exception), r"\(\d+,\s*-?\d+\)")
            self.assertEqual(bridge.serial.writes, writes_before)
            self.assertEqual(bridge.serial.opens, opens_before)
            self.assertNotEqual(bridge.snapshot()["phase"], "scanning")

    def test_in_range_scan_starts_and_larger_preset_still_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            # 3x3 max is (704, -754); 5x5 max is (1352, -1356).
            bridge, send = self._armed_bridge(
                Path(tmp),
                {"xy_travel_box_steps": [-1000, 1000, -1000, 1000]},
            )
            previews = bridge.snapshot()["scan_previews"]
            self.assertIs(previews["3"]["in_range"], True)
            self.assertIs(previews["5"]["in_range"], False)

            with self.assertRaises(IntentError) as ctx:
                send("detect", {"size_mm": 5})
            self.assertEqual(ctx.exception.code, "SCAN_OUT_OF_RANGE")
            self.assertEqual(bridge.serial.writes, [])

            send("detect", {"size_mm": 3})
            deadline = time.monotonic() + 25.0
            seen_confirm = set()
            while time.monotonic() < deadline:
                snap = bridge.snapshot()
                if not snap["busy"] and snap["phase"] == "review":
                    break
                conf = snap.get("confirmation")
                if conf is not None and conf["id"] not in seen_confirm:
                    seen_confirm.add(conf["id"])
                    send("confirm", {"id": conf["id"], "answer": True})
                time.sleep(0.01)
            state = bridge.snapshot()
            self.assertEqual(state["phase"], "review")
            manifest_path = Path(tmp) / "bridge" / "scans" / state["scan"]["artifact_id"] / "scan_manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["footprint"]["tile_count"], state["scan"]["total"])
            self.assertEqual(manifest["footprint"]["disclosure"], previews["3"]["disclosure"])

    def test_invalid_travel_box_raises_scan_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            bridge, send = self._armed_bridge(
                Path(tmp),
                {"xy_travel_box_steps": [500, 100, -1000, 1000]},
            )
            with self.assertRaises(IntentError) as ctx:
                send("detect", {"size_mm": 3})
            self.assertEqual(ctx.exception.code, "SCAN_CONFIG")


class ArchiveReportBackButtonTests(unittest.TestCase):
    def test_archive_report_html_has_fixed_back_nav_and_offline_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "archive"
            scan_dir = Path(tmp) / "scan"
            scan_dir.mkdir(parents=True)
            (scan_dir / "panorama.png").write_bytes(b"png")
            (scan_dir / "panorama_preview.png").write_bytes(b"preview")
            (scan_dir / "scan_manifest.json").write_text(
                json.dumps({"panorama_file": "panorama.png", "preview": {"file": "panorama_preview.png"}, "tiles": []}),
                encoding="utf-8",
            )
            report = {
                "protocol": "mcv-workflow-report-v1",
                "run_id": "a" * 24,
                "mode": "mock",
                "status": "completed",
                "started_at": 1700000000.0,
                "ended_at": 1700000005.0,
                "scan": {"tile_count": 20},
                "targets": [],
                "spray": {"rounds": 1},
                "recheck": {"passed": True},
            }
            archive = WorkflowArchive(root, None)
            try:
                status = archive.create(report, scan_dir)
                html = (root / ("a" * 24) / "report.html").read_text(encoding="utf-8")
                self.assertIn("position:fixed", html)
                self.assertIn('id="workbench-back-link" href="/" hidden', html)
                self.assertIn('id="workbench-offline-note"', html)
                self.assertIn('<script src="/report-nav.js" defer></script>', html)
                hashes = json.loads((root / ("a" * 24) / "sha256.json").read_text(encoding="utf-8"))
                self.assertIn("report.html", hashes)
                self.assertEqual(status["run_id"], "a" * 24)
            finally:
                archive.close()
