"""Host Stage 2 Z command and reply contract."""

import unittest

from microcleaning.control_system.serial.stage2_protocol import (
    Stage2ProtocolError,
    Stage2Reply,
    encode_pulse_z,
    encode_read_z,
    parse_stage2_reply,
)


class Stage2ZProtocolTests(unittest.TestCase):
    def test_pulse_and_read_commands_use_firmware_words_and_crlf(self):
        self.assertEqual(encode_pulse_z(1, "UP"), b"PULSEZ 1 UP\r\n")
        self.assertEqual(encode_pulse_z(20000, "DOWN"), b"PULSEZ 20000 DOWN\r\n")
        self.assertEqual(encode_read_z(), b"READZ\r\n")

    def test_rejects_non_integer_and_out_of_bounds_pulses(self):
        for steps in (True, 0, -1, 20001, 10.0, "10", None):
            with self.subTest(steps=steps):
                with self.assertRaises(Stage2ProtocolError) as exc:
                    encode_pulse_z(steps, "UP")
                self.assertEqual(exc.exception.reason_code, "BAD_STEPS")

    def test_rejects_invalid_and_injected_directions(self):
        for direction in ("FWD", "up", "", "UP\r\nSTOP", "PUMP", "MCV1", [], None):
            with self.subTest(direction=direction):
                with self.assertRaises(Stage2ProtocolError) as exc:
                    encode_pulse_z(10, direction)
                self.assertEqual(exc.exception.reason_code, "BAD_DIRECTION")

    def test_z_replies_are_separate_from_xy_and_legacy_single_axis(self):
        self.assertEqual(
            parse_stage2_reply(b"STEPZ_START N=10000 DOWN\r\n"),
            Stage2Reply("STEPZ_START", "STEPZ_START N=10000 DOWN", z_steps=10000, z_direction="DOWN"),
        )
        self.assertEqual(
            parse_stage2_reply(b"Z UP=1 DOWN=0 SENT=9801 BUSY=0\r\n"),
            Stage2Reply("Z", "Z UP=1 DOWN=0 SENT=9801 BUSY=0", z_up=True, z_down=False, z_sent=9801, z_busy=False),
        )
        self.assertEqual(
            parse_stage2_reply("Z UP=0 DOWN=1 SENT=0 BUSY=1"),
            Stage2Reply("Z", "Z UP=0 DOWN=1 SENT=0 BUSY=1", z_up=False, z_down=True, z_sent=0, z_busy=True),
        )

    def test_malformed_replies_fail_and_firmware_errors_remain_intact(self):
        for reply in ("Z UP=2 DOWN=0 SENT=0 BUSY=0", "Z UP=0 DOWN=0 SENT=-1 BUSY=0",
                      "Z UP=0 DOWN=0 SENT=0", "STEPZ_START N=10 REV", "STEPZ_START 10 DOWN"):
            with self.subTest(reply=reply):
                with self.assertRaises(Stage2ProtocolError) as exc:
                    parse_stage2_reply(reply)
                self.assertEqual(exc.exception.reason_code, "BAD_REPLY")
        for reason in ("BAD_PULSEZ", "N=0", "N>20000", "BUSY", "Z_LIMIT", "ESTOP"):
            raw = f"ERR: {reason}"
            self.assertEqual(parse_stage2_reply(raw), Stage2Reply("ERR", raw))
