"""Scale contract on a configured mock bridge. No serial or camera calls."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from demo.web_bridge import Bridge, VERSION
from demo.xy_scale import xy_step_presets
from tools.kiosk.config import load_config, local_config_path


class ConfiguredScaleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "kiosk.json"

    def configure(self, base, local):
        self.path.write_text(json.dumps(base), encoding="utf-8")
        local_config_path(self.path).write_text(json.dumps(local), encoding="utf-8")
        bridge = Bridge(self.path.parent / "mock", config_path=self.path)
        self.addCleanup(bridge.close)
        return bridge

    def test_local_scale_preserves_scan_parameters(self):
        box = [-10, 10, -10, 10]
        overrides = {"xy_steps_per_mm": 640}
        scan = {"x_direction": -1, "overlap": 0.25, "xy_travel_box_steps": box}
        bridge = self.configure({"scan": scan}, {"scan": overrides})
        self.assertEqual(load_config(self.path)[0]["scan"], {**scan, **overrides})
        preview = bridge.snapshot()["scan_previews"]["3"]
        self.assertEqual(preview["travel_box_steps"], box)
        self.assertEqual(preview["x_offset_steps"], -1692)
        self.assertEqual(preview["steps_per_mm"], 640)
        local_config_path(self.path).write_text('{"scan":{"xy_travel_box_steps":null}}')
        self.assertIsNone(load_config(self.path)[0]["scan"]["xy_travel_box_steps"])

    def test_confirmation_uses_active_xy_and_fixed_z(self):
        bridge = self.configure({}, {"scan": {"xy_steps_per_mm": 640}})
        req = SimpleNamespace(lines=["MOVEXY 640 FWD 320 REV", "PULSEZ 1000 UP"])
        lines = bridge.confirm.motion_lines(req, {})
        self.assertEqual(lines[:3], ["X 轴正向 640 步（≈1.00 mm）",
                                    "Y 轴反向 320 步（≈0.50 mm）",
                                    "Z 轴上行 1,000 步（≈1.000 mm）"])
        self.assertNotIn("xy_scale_warning", bridge.snapshot())

    def test_conflict_includes_warning_and_disables_preview(self):
        bridge = self.configure({"xy_steps_per_mm": 500}, {"scan": {"xy_steps_per_mm": 640}})
        state = bridge.snapshot()
        self.assertIn("不一致", state["xy_scale_warning"])
        self.assertFalse(state.get("scan_previews"))
        req = SimpleNamespace(lines=["MOVEXY 640 FWD 0 FWD"])
        self.assertIn("名义值", "\n".join(bridge.confirm.motion_lines(req, {})))

    def capture_sidecar(self, bridge):
        def send(action, **args):
            return bridge.submit(dict(protocol=VERSION, request_id=uuid4().hex, intent=action, args=args))

        send("camera.open")  # Synthetic MockFrames only.
        bridge.position_cache.update(known=True, x_steps=640, y_steps=-320, z_steps=1250)
        group_id = send("dataset.open", design_id="D1", batch_id="B1", resin_batch="R1",
                        category="未固化")["group_id"]
        event = send("dataset.capture", group_id=group_id, role="pre_develop")
        send("dataset.close", group_id=group_id)
        return json.loads(Path(event["path"]).with_suffix(".json").read_bytes())

    def test_conflicting_scale_keeps_only_known_z_in_saved_sidecar(self):
        bridge = self.configure({"xy_steps_per_mm": 500}, {"scan": {"xy_steps_per_mm": 640}})
        photo = self.capture_sidecar(bridge)
        self.assertIsNone(photo["stage_x"])
        self.assertIsNone(photo["stage_y"])
        self.assertEqual(photo["stage_z"], 1.25)
        self.assertIn("不一致", photo["xy_scale_warning"])

    def test_valid_scale_preserves_sidecar_contract(self):
        bridge = self.configure({}, {"scan": {"xy_steps_per_mm": 640}})
        photo = self.capture_sidecar(bridge)
        self.assertEqual((photo["stage_x"], photo["stage_y"], photo["stage_z"]), (1, -0.5, 1.25))
        self.assertNotIn("xy_scale_warning", photo)

    def test_positive_half_pulses_match_web_gears(self):
        self.assertEqual(xy_step_presets(325)[:2], (33, 163))
        self.assertEqual(xy_step_presets(320.5)[2], 321)
