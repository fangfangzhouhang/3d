"""Real-mode bridge acceptance using an in-memory F103 protocol peer."""

import json
from pathlib import Path
from queue import Empty, Queue
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from demo.web_bridge import Bridge, IntentError, VERSION


class PumpProtocolPeer:
    """Represent the board output and command replies without opening a port."""

    def __init__(self):
        self.timeout = 2.0
        self.replies = Queue()
        self.writes = []
        self.pulses = []
        self.estop_latched = False
        self.hold_output = False
        self.active_action_id = None
        self.pump_started = Event()
        self.pump_stopped = Event()
        self.closed = False

    def write(self, payload):
        if self.closed:
            raise AssertionError("test used a closed serial connection")
        self.writes.append(payload)
        line = payload.decode("ascii").strip()
        if line == "MCV1|STATUS":
            active = int(self.active_action_id is not None)
            self.reply(f"MCV1|STATUS|ESTOP={int(self.estop_latched)}|PUMP={active}")
        elif line.startswith("MCV1|PUMP|"):
            _, _, action_id, duration = line.split("|")
            if self.estop_latched:
                self.reply(f"MCV1|ERR|{action_id}|ESTOP")
            elif self.active_action_id is not None:
                self.reply(f"MCV1|ERR|{action_id}|BUSY")
            else:
                self.pulses.append((action_id, int(duration), time.monotonic()))
                self.active_action_id = action_id
                self.reply(f"MCV1|ACK|{action_id}")
                self.pump_started.set()
                if not self.hold_output:
                    self.active_action_id = None
                    self.reply(f"MCV1|DONE|{action_id}")
        elif line == "MCV1|STOP":
            if self.active_action_id is not None:
                self.reply(f"MCV1|ERR|{self.active_action_id}|STOPPED")
            self.active_action_id = None
            self.reply("MCV1|ACK|STOP")
            self.reply("MCV1|DONE|STOP")
            self.pump_stopped.set()
        else:
            raise AssertionError(f"pump test emitted an unexpected command: {line}")
        return len(payload)

    def reply(self, line):
        self.replies.put((line + "\r\n").encode("ascii"))

    def readline(self):
        try:
            return self.replies.get(timeout=self.timeout)
        except Empty:
            return b""

    def reset_input_buffer(self):
        while True:
            try:
                self.replies.get_nowait()
            except Empty:
                return

    def close(self):
        self.closed = True


class WebPumpTestAcceptance(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.peer = PumpProtocolPeer()
        self.open_serial = self.enterContext(patch("serial.Serial", return_value=self.peer))
        self.bridge = Bridge(
            self.root / "output", mode="real", serial_port="COM987",
            timeout=3, tick=.01, config_path=self.root / "kiosk.json",
        )
        self.addCleanup(self.bridge.close)

    def send(self, intent, args=None, *, request_id=None):
        return self.bridge.submit({
            "protocol": VERSION,
            "request_id": request_id or uuid4().hex,
            "intent": intent,
            "args": {} if args is None else args,
        })

    def pump(self, duration_ms=300, repeats=1, *, request_id=None):
        return self.send("pump.test", {"duration_ms": duration_ms, "repeats": repeats},
                         request_id=request_id)

    def wait_for(self, predicate):
        with self.bridge.changed:
            if not self.bridge.changed.wait_for(lambda: predicate(self.bridge.snapshot()), timeout=5):
                self.fail(f"bridge state did not converge: {self.bridge.snapshot()}")
            return self.bridge.snapshot()

    def confirm(self, kind, *, answer=True):
        pending = self.wait_for(lambda state: state["confirmation"] is not None)["confirmation"]
        self.assertEqual(pending["kind"], kind)
        self.send("confirm", {"id": pending["id"], "answer": answer})

    def arm(self):
        if not self.bridge.snapshot()["position"]["known"]:
            self.send("zero")
            self.confirm("zero")
            self.wait_for(lambda state: not state["busy"])
        self.send("arm")

    def terminal_log(self):
        state = self.wait_for(lambda state: not state["busy"])
        rows = [row for row in state["logs"] if "pump_test" in row]
        self.assertTrue(rows, state["logs"])
        self.assertIsInstance(rows[-1]["time"], (int, float))
        record = rows[-1]["pump_test"]
        log_path = self.root / "output" / "pump_tests.jsonl"
        self.assertEqual(json.loads(log_path.read_text(encoding="utf-8").splitlines()[-1]), record)
        return state, record

    def test_unarmed_request_is_rejected_without_opening_serial(self):
        with self.assertRaises(IntentError) as caught:
            self.pump()
        self.assertEqual(caught.exception.code, "JOG_NOT_ARMED")
        self.open_serial.assert_not_called()

    def test_off_preset_duration_is_rejected_without_a_partial_pulse(self):
        for duration in (0, 301, 2000, 29999, 30001, True, 300.0):
            with self.subTest(duration=duration):
                self.arm()
                with self.assertRaises(IntentError) as caught:
                    self.pump(duration_ms=duration)
                self.assertEqual(caught.exception.code, "INVALID_PUMP_DURATION")
        self.open_serial.assert_not_called()
        self.assertEqual(self.peer.writes, [])

    def test_repeat_count_outside_one_to_ten_is_rejected_whole(self):
        for repeats in (0, 11, True, 1.0):
            with self.subTest(repeats=repeats):
                self.arm()
                with self.assertRaises(IntentError) as caught:
                    self.pump(repeats=repeats)
                self.assertEqual(caught.exception.code, "INVALID_PUMP_REPEATS")
        self.open_serial.assert_not_called()
        self.assertEqual(self.peer.writes, [])

    def test_stop_cuts_off_the_live_output_and_cancels_remaining_repeats(self):
        self.peer.hold_output = True
        self.arm()
        self.pump(duration_ms=30000, repeats=2)
        self.confirm("pump_test")
        self.assertTrue(self.peer.pump_started.wait(2), self.peer.writes)
        self.assertIsNotNone(self.peer.active_action_id)
        # In-flight long pulses must outlast the ordinary 2 s reply timeout.
        self.assertFalse(self.peer.pump_stopped.wait(2.1), self.peer.writes)
        self.assertTrue(self.bridge.snapshot()["busy"])

        self.send("stop")
        self.assertTrue(self.peer.pump_stopped.wait(1), self.peer.writes)
        self.assertIsNone(self.peer.active_action_id)
        state, record = self.terminal_log()
        self.assertTrue(state["stopped"])
        self.assertEqual(record["status"], "interrupted")
        self.assertEqual(record["reason_code"], "STOPPED")
        self.assertEqual(record["completed_repeats"], 0)
        self.assertTrue(record["stop_confirmed"])
        self.assertEqual(len(self.peer.pulses), 1)
        self.assertEqual(self.peer.writes.count(b"MCV1|STOP\n"), 1)
        self.open_serial.assert_called_once()

    def test_estop_latch_rejects_the_request_before_any_pump_output(self):
        self.peer.estop_latched = True
        self.arm()
        self.pump(duration_ms=5000)
        state = self.wait_for(lambda state: state["confirmation"] is not None or not state["busy"])
        if state["busy"]:
            self.confirm("pump_test")
        _, record = self.terminal_log()

        self.assertEqual(record["status"], "rejected")
        self.assertEqual(record["reason_code"], "ESTOP")
        self.assertEqual(record["completed_repeats"], 0)
        self.assertIn(b"MCV1|STATUS\n", self.peer.writes)
        self.assertFalse(any(payload.startswith(b"MCV1|PUMP|") for payload in self.peer.writes))
        self.assertIsNone(self.peer.active_action_id)

    def test_concurrent_request_and_retry_are_rejected_without_queuing(self):
        self.peer.hold_output = True
        self.arm()
        request_id = uuid4().hex
        self.pump(duration_ms=10000, request_id=request_id)
        self.confirm("pump_test")
        self.assertTrue(self.peer.pump_started.wait(2), self.peer.writes)

        for retry_id in (None, request_id):
            with self.subTest(retry_id=retry_id), self.assertRaises(IntentError) as caught:
                self.pump(duration_ms=10000, request_id=retry_id)
            self.assertEqual(caught.exception.code, "BUSY")

        self.send("stop")
        self.terminal_log()
        self.assertEqual(len(self.peer.pulses), 1)
        self.open_serial.assert_called_once()

    def test_human_confirmation_binds_each_preset_and_repeats_use_two_second_gap(self):
        for duration, repeats in ((300, 1), (5000, 1), (10000, 1), (30000, 2)):
            with self.subTest(duration=duration):
                peer = PumpProtocolPeer()
                self.open_serial.return_value = peer
                self.arm()
                self.pump(duration_ms=duration, repeats=repeats)
                self.wait_for(lambda state: state["confirmation"] is not None)
                self.assertEqual(peer.pulses, [])
                self.confirm("pump_test")

                state, record = self.terminal_log()
                self.assertFalse(state["armed"])
                self.assertEqual(record["status"], "completed")
                self.assertEqual(record["duration_ms"], duration)
                self.assertEqual(record["repeats"], repeats)
                self.assertEqual(record["completed_repeats"], repeats)
                self.assertEqual([pulse[1] for pulse in peer.pulses], [duration] * repeats)
                self.assertEqual(len({pulse[0] for pulse in peer.pulses}), repeats)
                if repeats == 2:
                    self.assertGreaterEqual(peer.pulses[1][2] - peer.pulses[0][2], 2.0)

    def test_human_rejection_never_writes_pump(self):
        self.arm()
        self.pump(duration_ms=5000)
        self.confirm("pump_test", answer=False)
        state, record = self.terminal_log()

        self.assertFalse(state["armed"])
        self.assertEqual(record["status"], "rejected")
        self.assertFalse(any(payload.startswith(b"MCV1|PUMP|") for payload in self.peer.writes))


if __name__ == "__main__":
    unittest.main()
