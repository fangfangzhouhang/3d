"""Mock bridge and injected light transport integration tests."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from demo.web_bridge import Bridge, IntentError, VERSION


def send(bridge, action, args=None, *, request_id=None):
    return bridge.submit(dict(protocol=VERSION, request_id=request_id or str(uuid4()),
                              intent=action, args=args if args is not None else {}))


class BridgeLightTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = self.root / "kiosk.json"
        self.config.write_text('{"light_default_percent": 50}', encoding="utf-8")
        self.config.with_name("kiosk.local.json").write_text(
            json.dumps({"light_default_percent": 27, "light_port": "COM21"}), encoding="utf-8")

    def bridge(self, **options):
        bridge = Bridge(self.root / "output", config_path=self.config, tick=.01, **options)
        self.addCleanup(bridge.close)
        return bridge

    def test_mock_preset_is_not_an_applied_command_and_legacy_light_keeps_preview_behavior(self):
        factory = Mock(side_effect=AssertionError("Mock must never open a serial port"))
        bridge = self.bridge(light_serial_factory=factory)
        self.assertEqual(bridge.snapshot()["light"], {
            "available": True, "percent": 27, "module_present": None,
            "enabled": False, "restore_percent": 27,
        })
        self.assertTrue(send(bridge, "light.probe")["available"])
        self.assertEqual(send(bridge, "light.set", {"percent": 65})["percent"], 65)
        send(bridge, "light", {"enabled": False})
        self.assertFalse(bridge.snapshot()["preview_light"])
        self.assertEqual(bridge.snapshot()["light"]["percent"], 65)
        self.assertTrue(bridge.snapshot()["light"]["enabled"])
        factory.assert_not_called()

    def test_clamping_receipts_release_off_state_and_validate_exact_arguments(self):
        bridge = self.bridge()
        for requested, applied in ((400, 100), (-4, 0)):
            with self.subTest(requested=requested):
                receipt = send(bridge, "light.set", {"percent": requested})
                self.assertTrue(receipt["clamped"])
                self.assertEqual(receipt["requested_percent"], requested)
                self.assertEqual(receipt["percent"], applied)
                self.assertIn(f"{applied}%", receipt["message"])
        self.assertFalse(bridge.snapshot()["light"]["enabled"])
        self.assertEqual(bridge.snapshot()["light"]["restore_percent"], 100)
        for invalid in ({}, {"percent": True}, {"percent": 2.5}, {"percent": 30, "channel": "F0"}):
            with self.subTest(invalid=invalid), self.assertRaises(IntentError) as caught:
                send(bridge, "light.set", invalid)
            self.assertEqual(caught.exception.code, "INVALID_ARGS")

    def test_mock_light_request_ids_are_deduplicated_and_reserved_across_intents(self):
        bridge = self.bridge()
        request_id = str(uuid4())
        first = send(bridge, "light.set", {"percent": 18}, request_id=request_id)
        later = send(bridge, "light.set", {"percent": 18}, request_id=request_id)
        self.assertFalse(first["duplicate"])
        self.assertTrue(later["duplicate"])
        with self.assertRaises(IntentError) as caught:
            send(bridge, "light", {"enabled": True}, request_id=request_id)
        self.assertEqual(caught.exception.code, "REQUEST_ID_REUSED")

    def test_real_light_open_failure_is_lazy_and_cannot_authorize_motion(self):
        factory = Mock(side_effect=OSError("fake open failure"))
        from fake_f407 import PoweredF407
        board = PoweredF407()
        with patch("microcleaning.control_system.serial.serial_port.open_serial_port", return_value=board) as stage:
            bridge = self.bridge(mode="real", serial_port="COM25", light_serial_factory=factory)
            self.assertFalse(bridge.snapshot()["light"]["available"])
            self.assertIsNone(bridge.snapshot()["light"]["enabled"])
            factory.assert_not_called()
            self.assertFalse(send(bridge, "light.probe")["available"])
            with self.assertRaises(IntentError) as caught:
                send(bridge, "light.set", {"percent": 34})
            self.assertEqual(caught.exception.code, "LIGHT_UNAVAILABLE")
            self.assertEqual(bridge.snapshot()["phase"], "idle")
            self.assertFalse(bridge.snapshot()["busy"])
            # A read-only motor supply poll is required, even if the light is unavailable.
            self.assertTrue(stage.called and board.writes)
            self.assertTrue(all(line in board.READ_ONLY for line in board.writes))

    def test_real_equal_port_disables_light_and_only_polls_stage(self):
        factory = Mock()
        from fake_f407 import PoweredF407
        board = PoweredF407()
        with patch("microcleaning.control_system.serial.serial_port.open_serial_port", return_value=board) as stage:
            bridge = self.bridge(mode="real", serial_port=r"\\.\com21", light_serial_factory=factory)
            self.assertFalse(send(bridge, "light.probe")["available"])
            self.assertFalse(bridge.snapshot()["light"]["available"])
            factory.assert_not_called()
            # A read-only motor supply poll is required, even if the light is unavailable.
            self.assertTrue(stage.called and board.writes)
            self.assertTrue(all(line in board.READ_ONLY for line in board.writes))

    def test_stop_and_state_run_while_lighting_operation_is_waiting(self):
        bridge = self.bridge()
        entered = threading.Event()
        release = threading.Event()

        def waiting(_):
            entered.set()
            return release.wait(5)

        with patch.object(bridge.light_controller, "set_percent", side_effect=waiting):
            with ThreadPoolExecutor(max_workers=2) as pool:
                light = pool.submit(send, bridge, "light.set", {"percent": 50})
                try:
                    self.assertTrue(entered.wait(2))
                    self.assertTrue(pool.submit(send, bridge, "stop").result(timeout=2)["accepted"])
                    self.assertTrue(pool.submit(bridge.snapshot).result(timeout=2)["stopped"])
                    self.assertFalse(light.done())
                finally:
                    release.set()
                self.assertTrue(light.result(timeout=2)["accepted"])
