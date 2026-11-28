"""Delta 1 maintenance configuration, no persistent test credentials."""
import json
import secrets
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4
from demo.web_bridge import Bridge, IntentError, VERSION
from tools.kiosk.config import load_config, local_config_path, PIN_WARNING
from tools.kiosk.launcher import load_config as launcher_load_config

class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name) / "kiosk.json"
        self.local = local_config_path(self.base)
        self.pin = "".join(secrets.choice("0123456789") for _ in range(8))
        self.base.write_text(json.dumps({"pin": None, "port": 8765}))

    def write_local(self, value):
        self.local.write_text(json.dumps(value))

    def test_local_overrides_and_both_entrypoints_share_loader(self):
        self.write_local({"pin": self.pin, "port": 9876})
        config, warning = load_config(self.base)
        self.assertEqual(config["pin"], self.pin)
        self.assertEqual(config["port"], 9876)
        self.assertIsNone(warning)
        self.assertIs(launcher_load_config, load_config)

    def test_no_local_pin_never_falls_back_to_base_secret(self):
        self.base.write_text(json.dumps({"pin": self.pin}))
        config, warning = load_config(self.base)
        self.assertIsNone(config["pin"])
        self.assertEqual(warning, PIN_WARNING)
        self.assertNotIn(self.pin, warning)

    def test_missing_malformed_null_or_invalid_local_disables_maintenance(self):
        for raw in ('broken', '[]', '{"pin":null}', '{}', '{"pin":true}',
                    json.dumps({"pin": int(self.pin)}), json.dumps({"pin": self.pin[:2]}),
                    json.dumps({"pin": "密码"}), json.dumps({"pin": self.pin * 2})):
            with self.subTest(raw_type=raw[:1]):
                self.local.write_text(raw, encoding="utf-8")
                config, warning = load_config(self.base)
                self.assertIsNone(config["pin"])
                self.assertEqual(warning, PIN_WARNING)

    def test_leading_zero_is_preserved(self):
        self.write_local({"pin": "0" + self.pin})
        self.assertEqual(load_config(self.base)[0]["pin"], "0" + self.pin)

    def test_bridge_missing_pin_warns_and_fails_closed_but_mock_runs(self):
        with self.assertLogs("demo.web_bridge", level="WARNING") as captured:
            bridge = Bridge(self.temp.name, config_path=self.base)
        self.addCleanup(bridge.close)
        self.assertIn(PIN_WARNING, captured.output[0])
        self.assertIsNone(bridge.pin)
        def submit(intent, args=None):
            return bridge.submit(dict(protocol=VERSION,request_id=str(uuid4()),intent=intent,args=args or {}))
        for candidate in (None, "", self.pin):
            with self.assertRaises(IntentError) as error:
                submit("maintenance.unlock", {"pin": candidate})
            self.assertEqual(error.exception.code, "PIN_NOT_CONFIGURED")
        self.assertFalse(bridge.snapshot()["maintenance"])
        submit("camera.open")
        self.assertTrue(bridge.snapshot()["camera"])
        self.assertTrue(any("维护解锁已禁用" in log["message"] for log in bridge.snapshot()["logs"]))

    def test_bridge_uses_local_pin_without_exposing_it_in_state(self):
        self.write_local({"pin": self.pin})
        bridge = Bridge(self.temp.name, config_path=self.base)
        self.addCleanup(bridge.close)
        bridge.submit(dict(protocol=VERSION,request_id=str(uuid4()),intent="maintenance.unlock",args={"pin":self.pin}))
        snapshot = bridge.snapshot()
        self.assertTrue(snapshot["maintenance"])
        self.assertNotIn(self.pin, json.dumps(snapshot))

    def test_default_tracked_kiosk_config_disables_both_z_limits(self):
        from demo.web_bridge import DEFAULT_CONFIG

        raw = json.loads(DEFAULT_CONFIG.read_text(encoding="utf-8"))
        self.assertNotIn("z_limits_fitted", raw)
        self.assertIs(raw["z_upper_limit_fitted"], False)
        self.assertIs(raw["z_lower_limit_fitted"], False)
        config, _ = load_config(DEFAULT_CONFIG)
        self.assertIs(config["z_upper_limit_fitted"], False)
        self.assertIs(config["z_lower_limit_fitted"], False)
        bridge = Bridge(self.temp.name, config_path=DEFAULT_CONFIG)
        self.addCleanup(bridge.close)
        self.assertFalse(bridge.z_upper_limit_fitted)
        self.assertFalse(bridge.z_lower_limit_fitted)
        self.assertNotIn("z_limits", bridge.snapshot())

    def test_local_override_enables_z_limits_independently_and_fails_closed(self):
        self.write_local({"pin": self.pin, "z_upper_limit_fitted": True})
        upper_only = Bridge(self.temp.name, config_path=self.base)
        self.addCleanup(upper_only.close)
        self.assertTrue(upper_only.z_upper_limit_fitted)
        self.assertFalse(upper_only.z_lower_limit_fitted)
        self.assertEqual(upper_only.snapshot()["z_limits"], {"up": False})

        self.write_local({"pin": self.pin, "z_lower_limit_fitted": True})
        lower_only = Bridge(self.temp.name, config_path=self.base)
        self.addCleanup(lower_only.close)
        self.assertFalse(lower_only.z_upper_limit_fitted)
        self.assertTrue(lower_only.z_lower_limit_fitted)
        self.assertEqual(lower_only.snapshot()["z_limits"], {"down": False})

        self.write_local({"pin": self.pin, "z_upper_limit_fitted": True, "z_lower_limit_fitted": True})
        both = Bridge(self.temp.name, config_path=self.base)
        self.addCleanup(both.close)
        self.assertTrue(both.z_upper_limit_fitted)
        self.assertTrue(both.z_lower_limit_fitted)
        self.assertEqual(both.snapshot()["z_limits"], {"up": False, "down": False})

        # Legacy unified flag must be ignored and never enable either limit or home_z.
        self.write_local({"pin": self.pin, "z_limits_fitted": True})
        legacy = Bridge(self.temp.name, config_path=self.base)
        self.addCleanup(legacy.close)
        self.assertFalse(legacy.z_upper_limit_fitted)
        self.assertFalse(legacy.z_lower_limit_fitted)
        self.assertNotIn("z_limits", legacy.snapshot())
        with self.assertRaises(IntentError) as error:
            legacy.submit(dict(protocol=VERSION, request_id=str(uuid4()), intent="home_z", args={}))
        self.assertEqual(error.exception.code, "Z_HOME_NOT_ENABLED")

        for bad in (None, "true", "false", 1, 0):
            for key in ("z_upper_limit_fitted", "z_lower_limit_fitted"):
                with self.subTest(key=key, bad=bad):
                    self.write_local({"pin": self.pin, key: bad})
                    b = Bridge(self.temp.name, config_path=self.base)
                    try:
                        self.assertFalse(b.z_upper_limit_fitted)
                        self.assertFalse(b.z_lower_limit_fitted)
                        self.assertNotIn("z_limits", b.snapshot())
                    finally:
                        b.close()

if __name__ == "__main__":
    unittest.main()
