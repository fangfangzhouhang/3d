"""Kiosk lifecycle tests use fake processes; never invoke Windows shutdown."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from tools.kiosk.launcher import Supervisor

class SupervisorTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.s=Supervisor({},Path(self.temp.name)/"config.json",self.temp.name)
        self.s.session="session"
        self.s.bridge=Mock();self.s.bridge.poll.return_value=None
        self.s.browser=Mock();self.s.browser.poll.return_value=None
        self.s.start_bridge=Mock()
        self.s.start_browser=Mock()
        self.s.close_browser=Mock()
        self.s.stop_process=Mock()
        self.addCleanup(self.temp.cleanup);self.addCleanup(self.s.log.close)

    def command(self,action,session="session"):
        self.s.control.write_text(json.dumps(dict(command=action,session=session)))

    @patch("tools.kiosk.launcher.health",return_value={"session":"session"})
    def test_browser_crash_restarts_only_browser(self,health):
        self.s.browser.poll.return_value=1
        self.assertTrue(self.s.step())
        self.s.start_browser.assert_called_once()
        self.s.start_bridge.assert_not_called()

    @patch("tools.kiosk.launcher.health",return_value=None)
    def test_bridge_crash_restarts_no_replayed_intents(self,health):
        self.assertTrue(self.s.step())
        self.s.start_bridge.assert_called_once()
        self.s.start_browser.assert_not_called()

    @patch("tools.kiosk.launcher.health")
    def test_maintenance_exit_flag_precedes_teardown_and_no_restart(self,health):
        self.command("exit")
        self.s.close_browser.side_effect=lambda:self.assertTrue(self.s.exit_flag.exists())
        self.assertFalse(self.s.step())
        self.assertTrue(self.s.exiting)
        self.assertFalse(self.s.step())
        self.s.start_bridge.assert_not_called();self.s.start_browser.assert_not_called()
        health.assert_not_called()

    def test_persisted_exit_flag_prevents_resurrection(self):
        self.s.exit_flag.write_text("exit")
        with patch("tools.kiosk.launcher.health") as health:
            self.assertFalse(self.s.step())
            health.assert_not_called()

    def test_restart_ui_preserves_bridge(self):
        self.command("restart_ui")
        self.assertTrue(self.s.step())
        self.s.close_browser.assert_called_once()
        self.s.start_browser.assert_called_once()
        self.s.start_bridge.assert_not_called()
        self.assertFalse(self.s.exit_flag.exists())

    @patch("tools.kiosk.launcher.subprocess.run")
    def test_reboot_is_only_invoked_for_explicit_session_command(self,run):
        self.command("reboot","old-session")
        self.assertIsNone(self.s.consume_control());run.assert_not_called()
        self.command("reboot")
        self.assertFalse(self.s.step())
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0],["shutdown","/r","/t","10"])

    @patch("tools.kiosk.launcher.health",return_value={"session":"foreign"})
    def test_unknown_service_session_not_managed(self,health):
        with self.assertRaises(RuntimeError):self.s.step()
        self.s.start_bridge.assert_not_called()

    @patch("tools.kiosk.launcher.edge_path",return_value="edge.exe")
    def test_browser_has_dedicated_profile_and_local_kiosk_url(self,edge):
        self.s.start_browser=Supervisor.start_browser.__get__(self.s)
        self.s.popen=Mock()
        self.s.start_browser()
        args=self.s.popen.call_args.args[0]
        self.assertIn("--kiosk",args)
        self.assertIn("http://127.0.0.1:8765/",args)
        self.assertEqual(args.count("--overscroll-history-navigation=0"),1)
        self.assertTrue(any(x.startswith("--user-data-dir=") for x in args))

if __name__=="__main__":unittest.main()

