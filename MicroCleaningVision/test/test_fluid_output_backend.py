"""Exercise the fluid-output plug-in contract with an isolated fake driver."""

from contextlib import contextmanager
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event
import types
import unittest
from unittest.mock import patch
from uuid import uuid4

from demo.fluid_output import FluidOutputStatus, FluidPulseResult
from demo.web_bridge import Bridge, IntentError, VERSION


class FakeFluidSession:
    def __init__(self, *, estop_latched=False, hold_output=False):
        self.estop_latched = estop_latched
        self.hold_output = hold_output
        self.active = False
        self.started = Event()
        self.stopped = Event()
        self.pulses = []
        self.stop_calls = 0

    def status(self):
        return FluidOutputStatus(estop_latched=self.estop_latched, active=self.active)

    def pulse(self, request, approval):
        self.active = True
        self.started.set()
        self.pulses.append((request, approval))
        if self.hold_output:
            self.cancellation.event.wait(5)
            self.cancellation.check()
        self.active = False
        return FluidPulseResult(completed=True)

    def stop(self):
        self.stop_calls += 1
        self.active = False
        self.stopped.set()
        return True


class FakeFluidBackend:
    confirmation_lines = ("alternate test fluid backend",)

    def __init__(self, output):
        self.output = output

    @contextmanager
    def session(self, cancellation):
        self.cancellation = cancellation
        self.output.cancellation = cancellation
        yield self.output


class FluidOutputBackendTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.config_path = self.root / "kiosk.json"
        self.output = FakeFluidSession()
        self.factory_calls = []
        self.backend_module = types.ModuleType("demo.fluid_backends.test_fake")

        def create_backend(options, context):
            self.factory_calls.append((options, context))
            return FakeFluidBackend(self.output)

        self.backend_module.create_backend = create_backend
        self.assertNotIn(self.backend_module.__name__, sys.modules)
        sys.modules[self.backend_module.__name__] = self.backend_module
        self.addCleanup(sys.modules.pop, self.backend_module.__name__)

        self.serial_patch = patch("serial.Serial", side_effect=AssertionError("Unexpected serial open"))
        self.open_serial = self.serial_patch.start()
        self.addCleanup(self.serial_patch.stop)
        self.write_config("test_fake", {"label": "alternate"})
        self.bridge = self.start_bridge()
        self.addCleanup(lambda: self.bridge.close())

    def write_config(self, driver, options):
        self.config_path.write_text(json.dumps({
            "fluid_output_backend": {"driver": driver, "options": options},
        }), encoding="utf-8")

    def start_bridge(self):
        return Bridge(
            self.root / "bridge-output", mode="real", serial_port="COM987",
            timeout=3, tick=.01, config_path=self.config_path,
        )

    def send(self, intent, args=None):
        return self.bridge.submit({
            "protocol": VERSION,
            "request_id": uuid4().hex,
            "intent": intent,
            "args": {} if args is None else args,
        })

    def wait_for(self, predicate):
        with self.bridge.changed:
            if not self.bridge.changed.wait_for(
                    lambda: predicate(self.bridge.snapshot()), timeout=5):
                self.fail(f"bridge state did not converge: {self.bridge.snapshot()}")
            return self.bridge.snapshot()

    def confirm(self, kind, *, answer=True):
        pending = self.wait_for(lambda state: state["confirmation"] is not None)["confirmation"]
        self.assertEqual(pending["kind"], kind)
        self.send("confirm", {"id": pending["id"], "answer": answer})
        return pending

    def arm(self):
        self.send("zero")
        self.confirm("zero")
        self.wait_for(lambda state: not state["busy"])
        self.send("arm")
        self.wait_for(lambda state: state["armed"])

    def pump_test_record(self):
        state = self.wait_for(lambda state: not state["busy"])
        records = [row["pump_test"] for row in state["logs"] if "pump_test" in row]
        self.assertTrue(records, state["logs"])
        return state, records[-1]

    def test_fake_backend_receives_selected_options_and_approved_pulses(self):
        self.arm()
        self.open_serial.reset_mock()
        self.send("pump.test", {"duration_ms": 10000, "repeats": 2})

        pending = self.wait_for(lambda state: state["confirmation"] is not None)["confirmation"]
        confirmation = self.bridge.confirm.poll_request()
        self.assertEqual(confirmation["kind"], "pump_test")
        self.assertIn("alternate test fluid backend", confirmation["lines"])
        self.assertTrue(any("10000 ms" in line and "2 次" in line
                            for line in confirmation["lines"]))
        self.assertEqual(self.output.pulses, [])
        self.send("confirm", {"id": pending["id"], "answer": True})

        state, record = self.pump_test_record()
        self.assertEqual(record["status"], "completed")
        self.assertEqual(record["duration_ms"], 10000)
        self.assertEqual(record["repeats"], 2)
        self.assertEqual(record["completed_repeats"], 2)
        self.assertEqual([request.duration_ms for request, _ in self.output.pulses], [10000, 10000])
        self.assertTrue(all(approval.outcome.value == "ALLOW"
                            for _, approval in self.output.pulses))
        self.assertFalse(state["armed"])
        self.assertEqual(self.factory_calls[0][0], {"label": "alternate"})
        context = self.factory_calls[0][1]
        self.assertEqual(context.motion_port, "COM987")
        self.assertTrue(callable(context.motion_serial_factory))
        self.assertEqual(self.open_serial.call_count, 0)

    def test_stop_cancels_alternate_backend_and_calls_its_stop(self):
        self.output.hold_output = True
        self.arm()
        self.open_serial.reset_mock()
        self.send("pump.test", {"duration_ms": 30000, "repeats": 2})
        self.confirm("pump_test")
        self.assertTrue(self.output.started.wait(2))
        self.assertTrue(self.output.active)

        self.send("stop")
        self.assertTrue(self.output.stopped.wait(2))
        state, record = self.pump_test_record()

        self.assertTrue(state["stopped"])
        self.assertFalse(self.output.active)
        self.assertEqual(self.output.stop_calls, 1)
        self.assertEqual(record["status"], "interrupted")
        self.assertEqual(record["reason_code"], "STOPPED")
        self.assertEqual(record["completed_repeats"], 0)
        self.assertTrue(record["stop_confirmed"])
        self.assertEqual(len(self.output.pulses), 1)
        self.assertEqual(self.open_serial.call_count, 0)

    def test_backend_estop_status_rejects_before_manual_confirmation(self):
        self.arm()
        self.output.estop_latched = True
        self.open_serial.reset_mock()
        self.send("pump.test", {"duration_ms": 5000, "repeats": 1})

        state, record = self.pump_test_record()
        self.assertEqual(record["status"], "rejected")
        self.assertEqual(record["reason_code"], "ESTOP")
        self.assertEqual(record["completed_repeats"], 0)
        self.assertEqual(self.output.pulses, [])
        self.assertEqual(self.output.stop_calls, 0)
        self.assertIsNone(state["confirmation"])
        self.assertEqual(self.open_serial.call_count, 0)

    def test_unavailable_backend_fails_closed_without_confirmation(self):
        self.write_config("missing_test_driver", {})
        self.bridge.close()
        self.bridge = self.start_bridge()
        self.arm()
        self.open_serial.reset_mock()

        with self.assertRaises(IntentError) as caught:
            self.send("pump.test", {"duration_ms": 5000, "repeats": 1})

        self.assertEqual(caught.exception.code, "FLUID_BACKEND_CONFIG")
        self.assertIsNone(self.bridge.snapshot()["confirmation"])
        self.assertEqual(self.open_serial.call_count, 0)
        self.assertEqual(self.factory_calls, [])


if __name__ == "__main__":
    unittest.main()
