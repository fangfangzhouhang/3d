"""Run the two offline protocol peers with the same request transcript."""
import argparse
import subprocess

MATCHING = (
    "HELLO", "HELLO ", "READ", "READXY", "READZ", "INVALID",
    "MCV1|PING", "MCV1|PING|", "MCV1|PUMP|job-1|99",
    "MCV1|PUMP|job-1|2001", "MCV1|PUMP|invalid id|100", "CLEAR",
    "SPEED 0", "SPEED 20001", "SPEED 4294967296", "SPEED 500",
    "PULSE 0", "PULSEZ 20001 UP", "PULSEZ 1 REV", "PULSE -1", "MOVE 0",
    "MOVEXY 2 FWD", "ARM", "ARM", "PULSE 2 REV", "READ", "@XY 2",
    "READ", "MOVEXY 1 FWD 1 REV", "STOP", "READ", "ARM",
    "MOVEXY 1 FWD 2 REV", "@XY 2", "READXY", "@XY 2", "READXY",
    "STOP", "ARM", "MOVEXY 0 FWD 0 REV", "READXY", "TO_NEEDLE", "MCV1|STOP", "ARM",
    "TO_SCOPE", "A" * 64, "ARM", "PULSEZ 1", "READZ", "STOP", "ARM",
    "MOVE 1", "READ", "STOP",
)
DELIBERATE = {
    "MCV1|STATUS": (
        b"MCV1|STATUS|ESTOP=0|PUMP=0\r\n",
        b"MCV1|STATUS|ESTOP=UNKNOWN|PUMP=NOT_ENABLED|SAFETY=DISARMED|FAULTS=00000000"
        b"|VALVE=NOT_ENABLED|FLUID=IDLE|LAST=00000000\r\n",
    ),
    "MCV1|PUMP|job-1|100": (
        b"MCV1|ACK|job-1\r\n",
        b"MCV1|ERR|job-1|NOT_ENABLED\r\n",
    ),
    "PULSE 1": (b"STEP_START N=1 FWD\r\n", b"ERR: ARM_REQUIRED\r\n"),
    "PUMP ON": (b"PUMP_ON\r\n", b"ERR: NOT_ENABLED\r\n"),
    "PUMP OFF": (b"PUMP_OFF\r\n", b"ERR: NOT_ENABLED\r\n"),
    "MCV1|TXSTAT": (
        b"MCV1|ERR|SYSTEM|BAD_FORMAT\r\n",
        b"MCV1|TXSTAT|REJECTED=0|NORMAL_FULL=0|CRITICAL_FULL=0|DROPPED=0\r\n",
    ),
}


def run(executable, extra, commands):
    result = subprocess.run([executable, *extra],
                            input=("\n".join(commands) + "\n").encode("ascii"),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    # Windows CRT may add a second CR while writing existing firmware CRLF.
    parts = result.stdout.replace(b"\r\r\n", b"\r\n").replace(b"@END\r\n", b"@END\n").split(b"@END\n")
    assert parts[-1] == b"" and len(parts) == len(commands) + 1, result.stdout
    return parts[:-1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("f103")
    parser.add_argument("f407")
    parser.add_argument("fluid_fixture")
    args = parser.parse_args()
    old = run(args.f103, [], MATCHING)
    new = run(args.f407, ["--peer"], MATCHING)
    for command, left, right in zip(MATCHING, old, new):
        if command == "READZ":
            assert left.endswith(b"\r\n") and right == left[:-2] + b" POWER=1 LOSS=0\r\n"
            print(f"EXTEND {command} -> {right!r}")
        else:
            assert left == right, (command, left, right)
            print(f"MATCH {command} -> {right!r}")
    for command, expected in DELIBERATE.items():
        left = run(args.f103, [], [command])[0]
        right = run(args.f407, ["--peer"], [command])[0]
        assert (left, right) == expected, (command, left, right)
        print(f"DIFF {command} -> old {left!r}, new {right!r}")
    crossing = ("ARM", "PULSEZ 10 UP", "PULSE 1 FWD", "READZ")
    left = run(args.f103, [], crossing)
    right = run(args.f407, ["--peer"], crossing)
    assert left[:2] == right[:2]
    assert left[2:] == [b"STEP_START N=1 FWD\r\n", b"Z UP=0 DOWN=0 SENT=0 BUSY=0\r\n"]
    assert right[2:] == [b"ERR: BUSY\r\n", b"Z UP=0 DOWN=0 SENT=0 BUSY=1 POWER=1 LOSS=0\r\n"]
    print(f"DIFF Z then XY -> old {left[2:]!r}, new {right[2:]!r}")
    shot = ("ARM", "PULSE 1", "@XY 2", "PULSE 1")
    left = run(args.f103, [], shot)
    right = run(args.f407, ["--peer"], shot)
    assert left[:3] == right[:3]
    assert left[3] == b"STEP_START N=1 FWD\r\n" and right[3] == b"ERR: ARM_REQUIRED\r\n"
    print(f"DIFF one-shot after completion -> old {left[3]!r}, new {right[3]!r}")
    extended = MATCHING.count("READZ")
    print(f"PASS {len(MATCHING)-extended} matching steps, {extended} checked power extensions and {len(DELIBERATE)+2} documented differences")

    first = run(args.f407, ["--peer"], ("MCV1|INFO", "ARM", "PULSE 2", "READ"))
    second = run(args.f407, ["--peer-next"], ("MCV1|INFO", "READ", "PULSE 1"))
    assert b"BOOT=10203040102030411020304210203043|" in first[0]
    assert b"BOOT=50607080506070815060708250607083|" in second[0]
    assert first[-1] == b"STEP_SENT=0 BUSY=1\r\n"
    assert second[1:] == [b"STEP_SENT=0 BUSY=0\r\n", b"ERR: ARM_REQUIRED\r\n"]
    pump_first = run(args.fluid_fixture, ["--peer"], ("ARM", "MCV1|PUMP|before-reset|100", "MCV1|STATUS"))
    pump_second = run(args.fluid_fixture, ["--peer-next"], ("MCV1|STATUS",))
    assert pump_first[1] == b"MCV1|ACK|before-reset\r\n"
    assert b"|VALVE=OPEN|FLUID=PREPARE|" in pump_first[-1]
    assert b"|PUMP=OFF|SAFETY=DISARMED|" in pump_second[0] and b"|VALVE=CLOSED|FLUID=IDLE|" in pump_second[0]
    print("PASS fresh firmware process changes modeled Boot ID and restores neither motion nor an accepted fluid job")


if __name__ == "__main__":
    main()
