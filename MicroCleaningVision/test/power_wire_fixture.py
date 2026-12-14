"""PC3-aware board and wire assertions for tests of the real bridge route.

All responses are local fixtures. Polls may occur before a confirmation,
so distinguish those read-only sessions from any actual authorization.
"""
from fake_f407 import PoweredF407


class PowerLoopback(PoweredF407):
    z_up = z_down = z_short = False

    def __init__(self, scenario="success"):
        super().__init__()
        self.scenario = scenario

    def readline(self):
        if self.scenario == "motion-timeout" and self.writes[-1] == b"READXY\r\n":
            return b""
        return super().readline()

    def _reply(self, command):
        if command != "READZ":
            return super()._reply(command)
        reply = super()._reply(command)
        reply = reply.replace("UP=0", f"UP={int(self.z_up)}").replace("DOWN=0", f"DOWN={int(self.z_down)}")
        if self.z_short and self._counts["Z"]:
            count = self._counts["Z"]
            reply = reply.replace(f"SENT={count} ", f"SENT={count - 1} ")
        return reply

    def _pulsez(self, fields):
        if len(fields) != 6 or fields[2] != "DOWN":
            return super()._pulsez(fields)
        denial = self._motion_denial()
        if denial:
            return denial
        n, z, floor, cap = (int(fields[i]) for i in (1, 3, 4, 5))
        if self.z_up or not (1 <= n <= min(z - floor, cap) and 0 <= floor < z <= 20000):
            return "ERR: Z_LIMIT"
        self._active = {"Z": n}
        self.safety = "EXECUTING"
        return f"STEPZ_START N={n} DOWN"


def action_frames(writes):
    """Remove only exact poll sessions. Never filter out ARM, STOP or moves."""
    poll = [b"HELLO\r\n", b"MCV1|INFO\r\n", b"READZ\r\n"]
    sessions = []
    for frame in list(writes):
        if frame == poll[0]:
            sessions.append([])
        if not sessions:
            sessions.append([])
        sessions[-1].append(frame)
    result = []
    for i, session in enumerate(sessions):
        if session == poll or (i == len(sessions) - 1 and session == poll[:len(session)]):
            continue
        result.extend(session)
    return result


def expected_motion(command, *, guarded_z=False):
    """Exact phase ordering for a motion accepted on a PC3-capable board."""
    pair = ["MCV1|INFO", "READZ"]
    lines = ["HELLO", "MCV1|INFO", *pair, "ARM", *pair, command]
    if command.startswith("MOVEXY"):
        lines.append("READXY")
    lines.extend(pair)
    if guarded_z or command.startswith("PULSEZ ") and command.endswith(" UP"):
        lines.extend(["MCV1|STATUS", "MCV1|INFO"])
    return [(line + "\r\n").encode("ascii") for line in lines]
