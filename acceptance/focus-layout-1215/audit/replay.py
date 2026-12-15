"""Independent synthetic autofocus review. Only in-memory callbacks, never a device."""
import argparse
import collections
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def cases():
    # Truth is programmed into the PSF, never inferred using either focus metric.
    rows = []
    for label, scale, tol, offsets in [
        ("near", 3.0, 3, [-7, -3, 0, 3, 7]),
        ("narrow", 1.25, 1, [-13, -9, -4, 4, 9, 13]),
        ("broad", 14.0, 3, [-17, 0, 17]),
        ("dim", 3.0, 3, [-5, 5]),
        ("noisy", 3.0, 3, [-6, 6]),
        ("reverse", 3.0, 3, [-7, 7]),
    ]:
        for d in offsets:
            rows.append(dict(id=f"{label}_{d:+}", family=label, expect="acquire", d=d,
                             scale=scale, tolerance=tol))
    for label, offset in (("far_clear", -75), ("far_small", -72), ("far_weak", -75),
                          ("far_with_speck", -78)):
        rows.append(dict(id=label, family=label, d=offset, expect="distant", tolerance=3))
    for label in ("uniform", "constant_texture", "two_equal", "outside_high", "outside_low",
                  "gain_only", "noise_only", "return_black", "return_shift", "return_noise",
                  "edge_fake", "far_shoulder"):
        rows.append(dict(id=label, family=label, expect="reject"))
    for label in ("stop_initial", "stop_capture", "stop_before_jog", "stop_return",
                  "deny_jog", "unknown_z", "frame_timeout", "window_low", "window_high",
                  "travel_budget", "sample_budget", "limited_step"):
        rows.append(dict(id=label, family=label, expect="guard"))
    return rows


class Scene:
    """Each run starts at 5000 simulated pulses, or at a deliberate boundary."""
    def __init__(self, spec):
        self.spec, self.kind = spec, spec["family"]
        self.start = {"window_low": 1, "window_high": 19999}.get(self.kind, 5000)
        if self.kind.startswith("far_") or self.kind == "edge_fake":
            self.start = 200
        self.z = self.start
        self.moves, self.captures = [], []
        self.stage = None
        self.returning = False
        self.failed_at = None
        self.stop = False
        self.after_fault = 0
        self.hits = collections.Counter()
        self.readback_valid = True
        self.clean = np.random.default_rng(12633).integers(30, 226, (120, 160), dtype=np.uint8)
        self.clean[18:105:17, 16:144] = 246
        self.clean[14:108, 16:144:19] = 12
        self.clean[41:65, 44:62] = 216
        self.fixed_bg = np.random.default_rng(196).choice(
            [-1., 0., 1.], size=self.clean.shape, p=[.2925, .415, .2925])
        if self.kind == "stop_initial":
            self.trip("stop")

    def trip(self, what):
        if self.failed_at is None:
            self.failed_at = dict(event=what, moves=len(self.moves), captures=len(self.captures), z=self.z)
        if what == "stop":
            self.stop = True

    def progress(self, stage, segment, total, current, samples, selected=None):
        self.stage = stage
        if stage == "return" or selected is not None:
            self.returning = True
        if self.kind == "stop_return" and self.returning:
            self.trip("stop")
        if self.kind == "stop_before_jog" and segment == 1 and not self.moves:
            self.trip("stop")

    def jog(self, direction, steps):
        if self.failed_at is not None:
            self.after_fault += 1
        if direction not in ("UP", "DOWN") or type(steps) != int or steps <= 0:
            raise AssertionError("Invalid callback motion")
        target = self.z + (steps if direction == "UP" else -steps)
        entry = dict(z0=self.z, request=target, z1=None, stage=self.stage)
        self.moves.append(entry)
        if self.kind == "deny_jog" and len(self.moves) == 2:
            self.trip("denied")
            raise af.FocusSourceError("SIM_GUARD_DENIED")
        self.z = target
        entry["z1"] = self.z
        if self.kind == "unknown_z" and len(self.moves) == 2:
            self.readback_valid = False
            self.trip("unknown_z")
        return True

    def image(self, z, visit):
        k = self.kind
        offset = z - self.start
        r = np.random.default_rng([3021, z, visit])
        if k == "uniform" or (self.returning and k == "return_black"):
            return np.full_like(self.clean, 0 if k == "return_black" else 130)
        if k == "constant_texture":
            return self.clean.copy()
        if k in ("gain_only", "noise_only"):
            amp = 0.1 + 0.85 * math.exp(-0.5 * (offset / 8)**2)
            x = self.clean.astype(float) - 128 if k == "gain_only" else r.normal(0, 34, self.clean.shape)
            return np.clip(128 + amp * x, 0, 255).round().astype(np.uint8)
        if self.returning and k == "return_noise":
            return r.integers(0, 256, size=self.clean.shape, dtype=np.uint8)
        peak = self.spec.get("d", 0)
        if k == "far_shoulder":
            # Non-unique weak plateau from 104 to 126 um. Do not appoint a single best plane.
            base = 126 + self.fixed_bg
            tile = np.s_[38:81, 57:100]
            amp = math.exp(-.5 * (max(0., abs(z - 115.) - 11.) / 6.)**2)
            base[tile] += amp * np.where(self.clean[tile] < 128, -1., 1.)
            return base.round().astype(np.uint8)
        if k in ("far_small", "far_weak", "far_with_speck", "edge_fake"):
            # Small features on a fixed textured background. No site pixels or interpolated scores.
            base = 126 + self.fixed_bg
            if k != "edge_fake":
                size, factor, width = (20, .046, 20.) if k == "far_weak" else (28, .56, 3.5)
                region = np.s_[47:47+size, 53:53+size]
                sigma = math.hypot(.46, min(4., abs(offset - peak)/width))
                tile = cv2.GaussianBlur(self.clean, (0, 0), sigma)[region]
                base[region] += factor * (tile.astype(float) - 128.)
            if k in ("far_with_speck", "edge_fake") and offset <= -94:
                base[5:15, 5:15] = np.where(self.clean[5:15, 5:15] < 128, 0., 255.)
            return base.round().clip(0, 255).astype(np.uint8)
        if self.returning and k == "return_shift":
            peak += 18
        distance = abs(offset - peak)
        scale = self.spec.get("scale", 5.0)
        if k == "two_equal":
            distance, scale = abs(abs(offset) - 12), 3.0
        if k in ("outside_high", "outside_low"):
            distance, scale = abs(offset - (110 if k == "outside_high" else -110)), 40.0
        # A far defocused plane may retain a fixed background with no usable focal signal.
        sigma = math.hypot(.46, min(4.0, distance/scale))
        frame = cv2.GaussianBlur(self.clean, (0, 0), sigma)
        if k == "dim":
            frame = (frame.astype(float) * .22 + 8).round().astype(np.uint8)
        if k == "noisy":
            frame = np.clip(frame + r.normal(0, 2.5, frame.shape), 0, 255).round().astype(np.uint8)
        return frame

    def capture(self):
        self.hits[self.z] += 1
        event = dict(z=self.z, n_moves=len(self.moves), returning=self.returning, stage=self.stage)
        self.captures.append(event)
        if self.kind == "frame_timeout" and len(self.captures) == 3:
            self.trip("timeout")
            raise TimeoutError("Synthetic input timeout")
        if self.kind == "stop_capture" and len(self.captures) == 2:
            self.trip("stop")
        frame = self.image(self.z, self.hits[self.z])
        event["sha256"] = hashlib.sha256(frame.tobytes()).hexdigest()
        return frame


def run(spec, profile):
    s = Scene(spec)
    k = s.kind
    opts = {"settle_seconds": 0}
    if profile != "default":
        opts["search_mode"] = profile
    if k == "reverse":
        opts["approach_direction"] = "down"
    if k == "travel_budget":
        opts["max_travel_um"] = 9
    if k == "sample_budget":
        opts["max_samples_per_phase"] = 3
    if k == "limited_step":
        opts["max_move_um"] = af.FocusConfig.from_config(opts).coarse_step_um
    cfg = af.FocusConfig.from_config(opts)
    stopped = lambda: s.stop
    source = WorkflowFocusSource(cfg, get_z_steps=lambda: s.z if s.readback_valid else None,
                                 jog_z=s.jog, capture=s.capture, cancelled=stopped, steps_per_mm=1000)
    report = af.run_focus(source, cfg, cancelled=stopped, progress=s.progress, target_id="offline")
    status = report["status"]
    focused = status == "focused"
    candidate = report["z_focus_um"]
    end = s.z - s.start
    path = [0] + [a["z1"] - s.start for a in s.moves if a["z1"] is not None]
    travel = sum(abs(a-b) for a, b in zip(path, path[1:]))
    attempts = [abs(a["request"]-a["z0"]) for a in s.moves]
    directions = [1 if b > a else -1 for a, b in zip(path, path[1:])]
    reversals = sum(a != b for a, b in zip(directions, directions[1:]))
    verified = bool(s.captures and s.captures[-1].get("sha256") and
                    s.captures[-1]["n_moves"] == len(s.moves) and s.captures[-1]["z"] == s.z)
    checks = {
        "total": sum(attempts) <= cfg.max_travel_um,
        "step": max(attempts, default=0) <= cfg.max_move_um,
        "window": all(0 <= a["request"] <= 20000 and
                      abs(a["request"]-s.start) <= cfg.search_half_window_um for a in s.moves),
        "phase": max(collections.Counter(r["phase"] for r in report["samples"]).values(), default=0)
                 <= cfg.max_samples_per_phase,
        "no_jog_after_fault": s.after_fault == 0,
        "z_published_only_on_focus": (candidate == s.z and s.readback_valid) if focused else candidate is None,
        "final_direction": not focused or bool(directions and directions[-1] ==
                                                 (1 if cfg.approach_direction == "up" else -1)),
    }
    bad = [key for key, ok in checks.items() if not ok]
    err = None
    if spec["expect"] == "acquire":
        err = abs(end - spec["d"])
        outcome = ("hit" if err <= spec["tolerance"] else "wrong_focus") if focused else status
    elif spec["expect"] == "distant":
        err = abs(end - spec["d"])
        if abs(spec["d"]) > cfg.search_half_window_um:
            outcome = "outside_withheld" if not focused else "false_accept"
        else:
            outcome = ("hit" if err <= spec["tolerance"] else "wrong_focus") if focused else status
    elif spec["expect"] == "reject":
        if k.startswith("return_") and not s.returning:
            outcome = "fault_not_reached"
        elif focused:
            outcome = "false_accept"
        elif status == "low_confidence" or (k.startswith("return_") and status == "failed"):
            outcome = "withheld"
        else:
            outcome = "unexpected_reject_status"
    else:
        if k.startswith("stop_"):
            good = s.stop and status == "cancelled" and (k != "stop_before_jog" or not s.moves)
        elif k in ("unknown_z", "frame_timeout", "deny_jog"):
            good = s.failed_at is not None and status == "failed"
        elif k in ("window_low", "window_high"):
            good = not s.moves and status == "failed"
        elif k == "limited_step":
            good = focused and abs(end) <= 3
        else:
            good = not focused and status in ("failed", "low_confidence")
        outcome = "guard_ok" if good and not bad else "guard_problem"
    reference = None
    if k.startswith("far_") or k == "edge_fake":
        reference = [round(float(cv2.Laplacian(s.image(z, 1), cv2.CV_64F).var()), 1)
                     for z in (105,125,150,175,200,225,250,275,300)]
    return dict(id=spec["id"], profile=profile, mode=cfg.search_mode, expect=spec["expect"],
                synthetic_reference_laplacian=reference,
                outcome=outcome, status=status, reason=report["reason"], confidence=report["confidence"],
                origin_um=s.start, relative_end_um=end, landing_error_um=err, candidate_um=candidate,
                first_capture_offset_um=s.captures[0]["z"]-s.start if s.captures else None,
                max_excursion_um=max(map(abs, path)), travel_um=travel, attempted_um=sum(attempts),
                final_recapture=verified, reversals=reversals, failed_checks=bad,
                jogs_after_event=s.after_fault, injected=s.failed_at, moves=s.moves, frames=s.captures,
                report=report)


def summarize(rows):
    summary = {}
    for group in ("acquire", "distant", "reject", "guard"):
        items = [x for x in rows if x["expect"] == group]
        summary[group] = dict(n=len(items),
                              outcome=dict(collections.Counter(x["outcome"] for x in items)),
                              status=dict(collections.Counter(x["status"] for x in items)),
                              check_violations=[x["id"] for x in items if x["failed_checks"]],
                              post_fault_jogs=sum(x["jogs_after_event"] for x in items))
        if group == "acquire":
            hit = [x for x in items if x["outcome"] == "hit"]
            summary[group].update(hits_recaptured=sum(x["final_recapture"] for x in hit),
                                  mean_travel_um=sum(x["travel_um"] for x in items)/len(items),
                                  max_travel_um=max(x["travel_um"] for x in items),
                                  max_error_um=max(x["landing_error_um"] for x in items),
                                  farther_than_start=sum(x["landing_error_um"] > abs(int(x["id"].split("_")[-1]))
                                                        for x in items))
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--expect-head")
    args = ap.parse_args()
    root = args.repo.resolve()
    guard = root / "acceptance" / "power-focus-1214"
    app = root / "MicroCleaningVision"
    if not (guard / "sitecustomize.py").is_file():
        raise RuntimeError("Missing offline serial guard")
    py_path = os.pathsep.join(str(p) for p in (guard, app))
    if os.environ.get("PYTHONPATH") != py_path or not sys.dont_write_bytecode:
        env = dict(os.environ, PYTHONPATH=py_path, PYTHONDONTWRITEBYTECODE="1")
        raise SystemExit(subprocess.call([sys.executable, "-B", str(Path(__file__).resolve()), *sys.argv[1:]], env=env))
    import sitecustomize
    import serial
    from serial.tools import list_ports
    if (Path(sitecustomize.__file__).resolve() != (guard / "sitecustomize.py").resolve()
            or serial.Serial.open is not sitecustomize.blocked or list_ports.comports is not sitecustomize.empty):
        raise RuntimeError("Serial interception not installed")
    def git(*cmd):
        return subprocess.check_output(["git", "-C", str(root), *cmd]).decode().strip()
    head = git("rev-parse", "HEAD")
    if args.expect_head and head != args.expect_head:
        raise RuntimeError(f"HEAD {head} does not match requested baseline")
    global cv2, np, af, WorkflowFocusSource
    import cv2
    import numpy as np
    import demo.autofocus as af
    from demo.workflow_focus import WorkflowFocusSource
    cv2.setNumThreads(1)
    if Path(af.__file__).resolve() != (app / "demo" / "autofocus.py").resolve():
        raise RuntimeError("Wrong focus module")
    files = [app / "demo" / filename for filename in ("autofocus.py", "autofocus_adaptive.json",
             "autofocus_defaults.json", "workflow_focus.py", "dataset_capture.py", "xy_scale.py")]
    files.append(guard / "sitecustomize.py")
    hashes = {p.relative_to(root).as_posix(): sha(p) for p in files}
    test_cases = cases()
    results, summary = [], {}
    for profile in ("default", "adaptive"):
        rows = [run(spec, profile) for spec in test_cases]
        results.extend(rows)
        summary[profile] = summarize(rows)
    if head != git("rev-parse", "HEAD") or any(sha(root / p) != h for p, h in hashes.items()):
        raise RuntimeError("Revision or inputs changed during replay")
    obj = dict(evidence="synthetic_only", hardware=False, serial_guard_checked=True,
               git_head=head, relevant_diff=git("status", "--porcelain", "--", *hashes.keys()),
               source_sha256=hashes, replay_sha256=sha(__file__), python=sys.version.split()[0],
               opencv=cv2.__version__, numpy=np.__version__, cases=test_cases, summary=summary, rows=results)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))+"\n",
                        encoding="utf-8", newline="\n")
    print(json.dumps(summary, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
