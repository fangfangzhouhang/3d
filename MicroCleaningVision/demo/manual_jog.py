"""Headless touch-panel jogging through the existing Stage 2 execution path.

``None`` disables an axis; active axes use ``FWD`` or ``REV`` and the same
steps value. Millimetre presets and labels derive from ``demo.xy_scale.STEPS_PER_MM``
(unified XY scale configuration), not measured travel.
By default every attempt consumes arm(), including invalid input and human
rejection. A session arm survives completed jogs until explicitly cleared.
"""

from __future__ import annotations

import math
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Callable, Literal, Protocol
from uuid import uuid4

from demo import SerialFactory
from demo import motion_mode
from demo import xy_scale as _xy_scale
from demo.reporting import _write_json
from demo.z_soft_limit import ZSoftLimit
from demo.focus_run import active_focus
from microcleaning.control_system.orchestration.hardware_executor import ZJogExecution, execute_z_jog
from microcleaning.control_system.planning import stage2_position
from microcleaning.control_system.planning.stage2_axes import MAX_PULSE_STEPS, single_move_dispatch
from microcleaning.control_system.planning.stage2_position import DEFAULT_POSITION_PATH, Z_MAX_STEPS, Z_MIN_STEPS, Stage2Position
from microcleaning.control_system.planning.work_frame import load_motor_calibration
from microcleaning.control_system.safety.motion_gate import MotionRequest, new_motion_request_id
from microcleaning.control_system.serial.resource_lease import ResourceLease, device_resources
from microcleaning.control_system.serial.stage2_link import Stage2SerialLink
from microcleaning.control_system.serial.stage2_protocol import encode_pulse_z


def step_presets(steps_per_mm: float | None = None) -> tuple[int, ...]:
    """Return XY preset step counts synced to demo.xy_scale.STEPS_PER_MM."""
    return _xy_scale.xy_step_presets(steps_per_mm)


def step_labels(steps_per_mm: float | None = None) -> tuple[str, ...]:
    """Return XY preset millimetre labels synced to demo.xy_scale.STEPS_PER_MM."""
    return _xy_scale.xy_step_labels(steps_per_mm)


STEP_PRESETS = step_presets()
STEP_LABELS = step_labels()
# Presets are UI conveniences only: jog() accepts any positive step count.
# The sole cap is the firmware/motion-gate per-line limit MAX_PULSE_STEPS,
# rejected whole (never clipped) in jog() below. Panel cap removed 2026-11-02
# at the project lead's request (1600 steps per jog was too small).
Direction = Literal["FWD", "REV"]
ARM_SESSION_IDLE_SECONDS = 15.0
WORKFLOW_IDLE_SECONDS = 10 * 60


class JogConfirm(Protocol):
    """The caller supplies a human decision for this exact request and plan."""

    def __call__(self, request: MotionRequest, plan: dict) -> bool: ...


@dataclass(frozen=True)
class JogResult:
    status: Literal["sent", "failed", "declined", "denied", "no_motion"]
    reason_codes: tuple[str, ...]
    message: str
    position: Stage2Position
    run_dir: Path | None = None
    motion: motion_mode.Stage2MotionOutcome | ZJogExecution | None = None
    actual_steps: int | None = None
    knob_session: bool = False


class JogController:
    """Synchronous control core; a future UI should call jog() in its worker.

    Configuration follows closed_loop_station: load_motor_calibration(JSON),
    an explicitly supplied port (never scanned), 115200 baud and 2 s timeout.
    A fake serial_factory can replace the port for headless software tests.
    No nozzle offset or image geometry is applied to manual pulse commands.
    Construction never establishes zero, arms motion, or opens a connection.
    """

    def __init__(
        self,
        *,
        stage2_calibration: str | Path | None = None,
        position_path: str | Path = DEFAULT_POSITION_PATH,
        output_root: str | Path = Path("output/manual_jog"),
        serial_port: str | None = None,
        baudrate: int = 115200,
        serial_timeout: float = 2.0,
        serial_factory: SerialFactory | None = None,
        confirm: JogConfirm | None = None,
        confirm_canceller=None,
        arm_clock=None,
        on_session_disarm=None,
        on_knob_motion_start: Callable[[], None] | None = None,
        z_soft_limit: ZSoftLimit | None = None,
        motor_power_guard=None,
    ) -> None:
        if isinstance(baudrate, bool) or not isinstance(baudrate, int) or baudrate <= 0:
            raise ValueError("baudrate must be a positive integer")
        if (isinstance(serial_timeout, bool) or not isinstance(serial_timeout, (int, float))
                or not math.isfinite(serial_timeout) or serial_timeout <= 0):
            raise ValueError("serial_timeout must be finite and positive")
        self._calibration = load_motor_calibration(stage2_calibration) if stage2_calibration is not None else None
        self._position_path = Path(position_path)
        self._output_root = Path(output_root)
        self._serial_port = serial_port
        self._baudrate = baudrate
        self._serial_timeout = serial_timeout
        self._serial_factory = serial_factory
        self._confirm = confirm
        self._confirm_canceller = confirm_canceller
        self._lock = Lock()
        # Serializes revocation with the final command write only. The state
        # lock is never held across I/O or an application callback.
        self._dispatch_lock = Lock()
        self._workflow_arm = False
        self._grant = 0
        self._attempt_grant = None
        self._attempt_workflow = False
        self._armed = False
        self._arm_mode: Literal["once", "session"] | None = None
        self._arm_last_started: float | None = None
        self._arm_session_timed_out = False
        self._arm_clock = arm_clock or time.monotonic
        self._on_session_disarm = on_session_disarm
        self._on_knob_motion_start = on_knob_motion_start
        self._z_soft_limit = z_soft_limit
        self._motor_power_guard = motor_power_guard
        self._busy = False
        self._active_link: Stage2SerialLink | None = None
        self._focus_link = None
        self._stop_requested = False

    @property
    def armed(self) -> bool:
        with self._lock:
            return self._armed

    @property
    def arm_mode(self) -> str | None:
        with self._lock:
            return self._arm_mode

    @property
    def arm_session_timed_out(self) -> bool:
        with self._lock:
            return self._arm_session_timed_out

    def arm_state(self) -> tuple[bool, str | None, int | None]:
        """Return one consistent view; the bridge owns lazy expiry checks."""
        with self._lock:
            remaining = None
            if self._arm_mode == "session":
                remaining = max(0, math.floor(self._idle_limit()
                    - (self._arm_clock() - self._arm_last_started)))
            return self._armed, self._arm_mode, remaining

    def _idle_limit(self):
        return WORKFLOW_IDLE_SECONDS if self._workflow_arm else ARM_SESSION_IDLE_SECONDS

    @property
    def workflow_armed(self):
        with self._lock:
            return self._workflow_arm

    @property
    def session_grant(self):
        with self._lock:
            if (self._arm_mode == "session" and self._armed
                    and self._arm_clock() - self._arm_last_started < self._idle_limit()):
                return self._grant
            return None

    def workflow_activity(self, *, begin=False):
        """Only accepted human input, never snapshots or automated motion."""
        with self._dispatch_lock, self._lock:
            if self._arm_mode != "session" or not (self._workflow_arm or begin):
                return False
            now = self._arm_clock()
            if now - self._arm_last_started >= self._idle_limit():
                return False
            self._workflow_arm = True
            self._arm_last_started = now
            return True

    def transfer_workflow_arm(self, destination):
        """Move a live grant, not a copy, between idle work/adjustment ledgers."""
        with self._lock, destination._lock:
            if (self._busy or destination._busy or not self._workflow_arm
                    or self._arm_clock() - self._arm_last_started >= self._idle_limit()):
                return False
            destination._grant += 1
            destination._armed = destination._workflow_arm = True
            destination._arm_mode = "session"
            destination._arm_session_timed_out = False
            destination._arm_last_started = self._arm_last_started
            self._clear_arm_locked()
            return True

    def arm(self, *, mode: Literal["once", "session"] = "once", workflow=False) -> bool:
        """Arm one attempt or a session; cannot rearm an active operation."""
        if mode not in ("once", "session"):
            raise ValueError("arm mode must be once or session")
        with self._lock:
            if self._busy:
                return False
            changed = self._arm_mode == "session" and mode != "session"
            self._grant += 1
            self._workflow_arm = workflow and mode == "session"
            self._armed = True
            self._arm_mode = mode
            self._arm_session_timed_out = False
            self._arm_last_started = self._arm_clock() if mode == "session" else None
        self._notify_session_disarm(changed, "ARM_MODE_CHANGED")
        return True

    def _clear_arm_locked(self) -> bool:
        was_session = self._arm_mode == "session"
        # A busy nested request cannot revoke an already consumed one-shot
        # grant. STOP still cancels that attempt through _stop_requested.
        if self._armed:
            self._grant += 1
        self._workflow_arm = False
        self._armed = False
        self._arm_mode = None
        self._arm_last_started = None
        return was_session

    def _notify_session_disarm(self, was_session: bool, reason: str) -> None:
        # Application callbacks may acquire the bridge lock. Never invoke them
        # under the controller lock (the bridge also calls us while locked).
        if was_session and self._on_session_disarm is not None:
            self._on_session_disarm(reason)

    def disarm(self, reason: str = "DISARM") -> None:
        with self._dispatch_lock, self._lock:
            was_session = self._clear_arm_locked()
            if self._busy and self._attempt_grant == self._grant:
                # Explicit revocation also cancels a consumed once grant.
                self._grant += 1
            focus_link = self._focus_link
        if focus_link is not None:
            focus_link.request_stop()
        self._notify_session_disarm(was_session, reason)

    def _expire_arm_locked(self) -> bool:
        if self._arm_mode != "session" or self._arm_clock() - self._arm_last_started < self._idle_limit():
            return False
        self._clear_arm_locked()
        # Preserve the timeout reason even if an HTTP/SSE snapshot saw it first.
        # The next successful arm starts a new authorization.
        self._arm_session_timed_out = True
        return True

    def expire_arm_session(self) -> bool:
        """Expire lazily without a timer or an extra device worker."""
        with self._dispatch_lock, self._lock:
            expired = self._expire_arm_locked()
            focus_link = self._focus_link if expired else None
        if focus_link is not None:
            focus_link.request_stop()
        self._notify_session_disarm(expired, "ARM_IDLE_TIMEOUT")
        return expired

    def stop(self) -> Stage2Position:
        """触屏「停止」按钮的单一入口；UI 只调这里，不散写停止逻辑。

        解除武装、取消待确认，并在当前连接写 STOP。返回值只是此时账本
        快照；在途执行器随后完成回执/未知位置处理，并非物理停止证明。
        """
        with self._dispatch_lock, self._lock:
            was_session = self._clear_arm_locked()
            if self._busy:
                self._stop_requested = True
            link = self._active_link
        # Never perform serial IO or call application code under our state lock.
        try:
            if self._confirm_canceller is not None:
                self._confirm_canceller()
        finally:
            try:
                if link is not None:
                    link.request_stop()
            finally:
                self._notify_session_disarm(was_session, "STOP")
        return self.get_position()

    def get_position(self) -> Stage2Position:
        """Reload the existing ledger, including unknown/pending state."""
        return stage2_position.load_position(self._position_path)

    def set_zero(self, *, confirmed: bool = False, include_z: bool = True) -> Stage2Position:
        """Record human-aligned zero using the existing ledger; never home.

        ``confirmed=True`` must come from the operator after alignment. This
        operation needs no serial connection. Only a live six-step grant
        survives a successful manual reference; it never arms a new grant.
        """
        with self._dispatch_lock, self._lock:
            error = "JOG_BUSY" if self._busy else (
                "POSITION_REFERENCE_NOT_CONFIRMED" if confirmed is not True else None)
            preserve = not error and self._workflow_arm and not self._expire_arm_locked()
            was_session = False if preserve else self._clear_arm_locked()
            if error is None:
                self._busy = True
        self._notify_session_disarm(was_session, "ZERO")
        if error is not None:
            raise PermissionError(error)
        completed = False
        try:
            with ResourceLease(device_resources(self._serial_port, self._position_path)):
                position = (stage2_position.set_zero(self._position_path) if include_z else
                            stage2_position.set_zero(self._position_path, include_z=False))
                completed = True
                return position
        finally:
            self._finish(completed=completed)

    def jog(self, dx_dir: Direction | None, dy_dir: Direction | None, steps: int,
            *, axis_steps: tuple[int, int] | None = None, from_knob: bool = False) -> JogResult:
        """Request one MOVEXY; reject over-firmware-cap values without clipping."""
        was_armed, busy, knob_session = self._claim_attempt(from_knob=from_knob)
        if busy:
            # _claim_attempt already handled the nested request. A busy
            # rejection is not an explicit disarm of the original one-shot.
            return JogResult("denied", ("JOG_BUSY",), "已有点动或归零操作进行中", self.get_position())
        run_dir = None
        completed = False
        finish_reason = "JOG_EXECUTION_ERROR"
        try:
            if not was_armed:
                return self._denied("JOG_NOT_ARMED", "请先 arm()；一次武装只允许一次点动尝试")
            if not isinstance(steps, int) or isinstance(steps, bool) or steps <= 0:
                return self._denied("JOG_INVALID_STEPS", "步数必须是正整数")
            if steps > MAX_PULSE_STEPS:
                return self._denied("JOG_STEPS_OVER_FIRMWARE_CAP", f"单条 MOVEXY 固件上限 {MAX_PULSE_STEPS} 步；超限整条拒绝，不截断")
            if any(value is not None and value not in ("FWD", "REV") for value in (dx_dir, dy_dir)):
                return self._denied("JOG_INVALID_DIRECTION", "方向只能是 FWD/REV；未运动轴用 None")
            if dx_dir is None and dy_dir is None:
                return self._denied("JOG_NO_AXIS", "至少选择一个运动轴")
            x_steps, y_steps = steps if dx_dir is not None else 0, steps if dy_dir is not None else 0
            if axis_steps is not None:
                if (not isinstance(axis_steps, tuple) or len(axis_steps) != 2
                        or any(isinstance(n, bool) or not isinstance(n, int) or n < 0 for n in axis_steps)
                        or max(axis_steps) != steps
                        or any((n > 0) != (direction is not None)
                            for n, direction in zip(axis_steps, (dx_dir, dy_dir)))):
                    return self._denied("JOG_INVALID_AXIS_STEPS", "每轴步数须为非负整数，匹配方向，且最大值等于 steps")
                x_steps, y_steps = axis_steps
            with ResourceLease(device_resources(self._serial_port, self._position_path)):
                if self.get_position().xy() is None:
                    return self._denied("POSITION_UNKNOWN", "位置未知；先人工对位，再显式 set_zero(confirmed=True)")
                if not self._serial_port and self._serial_factory is None:
                    return self._denied("JOG_SERIAL_PORT_REQUIRED", "必须显式指定串口或测试工厂，不扫描端口")
                dispatch = single_move_dispatch(
                    x_steps, dx_dir or "FWD",
                    y_steps, dy_dir or "FWD",
                    budget=MAX_PULSE_STEPS,
                )
                run_id = f"jog_{uuid4().hex}"
                run_dir = self._output_root / run_id
                run_dir.mkdir(parents=True, exist_ok=False)
                motion = motion_mode._stage2_move(
                    run_id=run_id, run_dir=run_dir, dispatch=dispatch,
                    start_reference="image_center", calibration=self._calibration,
                    position_path=self._position_path,
                    motion_confirm=self._confirm_motion if self._confirm is not None else None,
                    arm_stage2_xy=was_armed, serial_port=self._serial_port,
                    baudrate=self._baudrate, serial_timeout=self._serial_timeout,
                    serial_factory=self._serial_factory,
                    on_link=self._register_link,
                    knob_session_check=self._authorize_knob_session if knob_session else None,
                )
                if motion.status == "sent":
                    status, reasons, message = "sent", ("JOG_SENT",), "点动完成；位置为脉冲账本估算"
                elif motion.status == "failed":
                    status, reasons, message = "failed", (motion.error.reason_code,), "点动失败；请检查 Stage2 回执与位置状态"
                elif motion.status == "human_declined":
                    status, reasons, message = "declined", ("JOG_HUMAN_DECLINED",), "人工拒绝，未打开串口"
                else:
                    status = "denied"
                    reasons = motion.final_decision.reason_codes
                    message = f"Stage2 未放行：{motion.status}；{', '.join(reasons)}"
                completed = status == "sent" and motion.position_after.known
                finish_reason = "POSITION_UNKNOWN" if status == "sent" and not completed else ", ".join(reasons)
                return JogResult(status, reasons, message, motion.position_after, run_dir, motion,
                                 knob_session=knob_session and status in ('sent', 'failed'))
        except PermissionError as exc:
            finish_reason = str(exc)
            return JogResult("denied", (str(exc),), str(exc), self.get_position(), run_dir)
        except Exception as exc:
            # The existing executor owns STOP and position invalidation. Never
            # reopen a port or restore a stale position from this adapter.
            reason = getattr(exc, "reason_code", "JOG_EXECUTION_ERROR")
            finish_reason = reason
            return JogResult("failed", (reason,), str(exc), self.get_position(), run_dir)
        finally:
            self._finish(completed=completed, reason=finish_reason)

    def jog_z(self, direction: str, steps: int, *, from_knob: bool = False) -> JogResult:
        """Request one Z pulse move, clipping the marked knob route at the ledger edge."""
        was_armed, busy, knob_session = self._claim_attempt(from_knob=from_knob)
        if busy:
            # _claim_attempt already handled the nested request. A busy
            # rejection is not an explicit disarm of the original one-shot.
            return JogResult("denied", ("JOG_BUSY",), "已有点动或归零操作进行中", self.get_position())
        run_dir = None
        completed = False
        finish_reason = "JOG_EXECUTION_ERROR"
        try:
            if not was_armed:
                return self._denied("JOG_NOT_ARMED", "请先 arm()；一次武装只允许一次点动尝试")
            if not isinstance(steps, int) or isinstance(steps, bool) or steps <= 0:
                return self._denied("JOG_INVALID_STEPS", "步数必须是正整数")
            if steps > MAX_PULSE_STEPS:
                return self._denied("JOG_STEPS_OVER_FIRMWARE_CAP",
                                    f"单条 PULSEZ 固件上限 {MAX_PULSE_STEPS} 步；超限整条拒绝，不截断")
            if not isinstance(direction, str) or direction not in ("UP", "DOWN"):
                return self._denied("JOG_INVALID_DIRECTION", "Z 方向只能是 UP 或 DOWN")
            with ResourceLease(device_resources(self._serial_port, self._position_path)):
                before = self.get_position()
                # All routes, including adjustment undo and focus, share this
                # in-lease check BEFORE any knob clipping or confirmation.
                policy = self._z_soft_limit
                if direction == "DOWN" and policy and policy.required:
                    code, reason, _ = policy.check(before.to_dict(), steps)
                    if code:
                        return self._denied(code, reason)
                if before.xy() is None or before.z_steps is None:
                    return self._denied("POSITION_UNKNOWN", "Z 位置未知；请人工对位并确认 Z 已在最低点，再归零")
                target = before.z_steps + (steps if direction == "UP" else -steps)
                if (not Z_MIN_STEPS <= before.z_steps <= Z_MAX_STEPS
                        or not from_knob and not Z_MIN_STEPS <= target <= Z_MAX_STEPS):
                    return self._denied("Z_RANGE", f"Z 目标 {target} 步超出 {Z_MIN_STEPS}–{Z_MAX_STEPS} 步范围")
                if not self._serial_port and self._serial_factory is None:
                    return self._denied("JOG_SERIAL_PORT_REQUIRED", "必须显式指定串口或测试工厂，不扫描端口")

                target = max(Z_MIN_STEPS, min(Z_MAX_STEPS, target))
                actual_steps = abs(target - before.z_steps)
                if actual_steps == 0:
                    if knob_session:
                        self._authorize_knob_session(False)
                    completed = True
                    return JogResult("no_motion", ("JOG_AT_BOUNDARY",), "已到边，未执行", before, actual_steps=0)

                run_id = f"jog_{uuid4().hex}"
                run_dir = self._output_root / run_id
                run_dir.mkdir(parents=True, exist_ok=False)
                result = self._run_z(run_dir, run_id, before, target, direction, actual_steps,
                                     knob_session=knob_session)
                completed = result.status == "sent" and result.position.known
                finish_reason = "POSITION_UNKNOWN" if result.status == "sent" and not completed else ", ".join(result.reason_codes)
                return result
        except PermissionError as exc:
            finish_reason = str(exc)
            return JogResult("denied", (str(exc),), str(exc), self.get_position(), run_dir)
        except Exception as exc:
            reason = getattr(exc, "reason_code", "JOG_EXECUTION_ERROR")
            finish_reason = reason
            return JogResult("failed", (reason,), str(exc), self.get_position(), run_dir)
        finally:
            self._finish(completed=completed, reason=finish_reason)

    def _run_z(self, run_dir: Path, run_id: str, before: Stage2Position,
               target: int, direction: str, steps: int, *, knob_session: bool) -> JogResult:
        line = encode_pulse_z(steps, direction).decode("ascii").strip()
        request = MotionRequest(
            request_id=new_motion_request_id(), task_id=run_id, lines=(line,),
            position_before_steps=before.xy(), start_reference="human_zero",
            rule_version="standalone-z-jog-v1",
        )
        plan = {"stage2_lines": (line,), "position_z_before": before.z_steps, "position_z_after": target}
        # Keep the approved command and ledger reference independent of the
        # display plan passed to the confirmation callback.
        if knob_session:
            self._authorize_knob_session(False)
        confirmed = not knob_session and self._confirm is not None and self._confirm_motion(request, dict(plan))
        approved = knob_session or confirmed
        _write_json(run_dir / "stage2_intent.json", {
            "status": "approved" if approved else "human_pending" if self._confirm is None else "human_declined",
            "written_at": datetime.now(timezone.utc).isoformat(),
            "request": asdict(request),
            "plan": plan,
            "human_confirmed": confirmed and (not active_focus() or active_focus().count == 1),
            **(active_focus().audit() if active_focus() else {}),
            **({"authorization": "knob_session"} if knob_session else {}),
            "armed": True,
            "serial_port": self._serial_port,
            "position_before": before.to_dict(),
            "evidence_boundary": "发送意图，写于打开步进串口之前",
        })
        if not approved:
            if self._confirm is None:
                return JogResult("denied", ("STAGE2_MOTION_REQUIRES_HUMAN",), "点动需要人工确认", before, run_dir)
            return JogResult("declined", ("JOG_HUMAN_DECLINED",), "人工拒绝或取消，未打开串口", before, run_dir)

        if knob_session:
            self._authorize_knob_session(True)
        policy = self._z_soft_limit
        options = {}
        register = self._register_link
        # A board can latch an upper-limit fault on the last counted pulse.
        # Always inspect the final board status on a real link, even when
        # software descent is disabled or its configuration is absent.
        if direction == "UP" and (self._motor_power_guard is not None or policy and policy.enabled):
            options = dict(verify_upper=True)
        if direction == "DOWN" and policy and policy.required:
            current = self.get_position()
            code, reason, _ = policy.check(current.to_dict(), steps)
            if code:
                return self._denied(code, reason)
            if before != current:
                return self._denied("POSITION_CHANGED", "确认期间位置账本已变，请重新核对位置")

            options = dict(soft_down=(policy.floor_steps, policy.max_down_steps),
                           write_guard=lambda: policy.upper() is False and self.motion_authorized())
        if options:
            def register(link):
                if link is not None:
                    # Serialize STOP/disarm against each protected Z write,
                    # including a consumed one-shot grant.
                    link.motion_write_guard = self.motion_authorization
                self._register_link(link)
        motion = execute_z_jog(
            position_path=self._position_path, position_before=before, request=request,
            direction=direction, steps=steps, port=self._serial_port, baudrate=self._baudrate,
            timeout=self._serial_timeout, serial_factory=self._serial_factory, on_link=register, **options,
        )
        if motion.error is None:
            status, reason, message = "sent", "JOG_SENT", "Z 点动完成；位置为脉冲账本估算"
        elif motion.firmware_rejected and motion.position_error is None:
            status, reason, message = "denied", motion.error.reason_code, "固件已拒绝 Z 点动：" + motion.error.detail
        else:
            status, reason, message = "failed", motion.error.reason_code, str(motion.error)
        _write_json(run_dir / "stage2_receipt.json", {
            "status": status,
            "written_at": datetime.now(timezone.utc).isoformat(),
            "request_id": request.request_id,
            **motion.to_dict(),
            "position_before": before.to_dict(),
            "position_after": motion.position.to_dict(),
            "evidence_boundary": "固件回执为已发脉冲与限位状态；不证明台面实际位移",
        })
        return JogResult(status, (reason,), message, motion.position, run_dir, motion,
                         actual_steps=steps if status == "sent" else None, knob_session=knob_session)

    def _claim_attempt(self, *, from_knob: bool) -> tuple[bool, bool, bool]:
        with self._dispatch_lock, self._lock:
            expired = self._expire_arm_locked()
            was_armed = self._armed
            busy = self._busy
            knob_session = from_knob and self._arm_mode == "session" and was_armed and not busy
            was_session = False
            if self._arm_mode != "session" or busy:
                was_session = self._clear_arm_locked()
            elif was_armed and not knob_session and not self._workflow_arm and active_focus() is None:
                # A refused/failed attempt clears this session before returning;
                # only an accepted start can leave the refreshed clock alive.
                self._arm_last_started = self._arm_clock()
            if not busy:
                self._busy = True
                self._stop_requested = False
                # A once grant has already been consumed. Bind the pending
                # operation to this version, not to a later arm with the same mode.
                self._attempt_grant = self._grant if was_armed else None
                self._attempt_workflow = self._workflow_arm
        self._notify_session_disarm(expired, "ARM_IDLE_TIMEOUT")
        self._notify_session_disarm(was_session, "JOG_BUSY")
        return was_armed, busy, knob_session

    def _authorize_knob_session(self, start: bool) -> None:
        # Audit is persisted between the checks. Refresh only right before an
        # actual movement is started, with no refresh for a boundary no-op.
        if start and self._on_knob_motion_start is not None:
            self._on_knob_motion_start()
        with self._lock:
            expired = self._expire_arm_locked()
            allowed = self._arm_mode == "session" and self._armed and not self._stop_requested
            if allowed and start and not self._workflow_arm:
                self._arm_last_started = self._arm_clock()
        self._notify_session_disarm(expired, "ARM_IDLE_TIMEOUT")
        if not allowed:
            raise PermissionError("JOG_NOT_ARMED")

    def _authorized_locked(self):
        if not self._busy or self._stop_requested or self._attempt_grant != self._grant:
            return False
        return (self._arm_mode != "session" or
                self._armed and self._arm_clock() - self._arm_last_started < self._idle_limit())

    def motion_authorized(self):
        with self._lock:
            return self._authorized_locked()

    @contextmanager
    def motion_authorization(self):
        # No Bridge lock, disk access, motion logging or reply wait in this
        # section. A disarm either wins before write or follows a started write.
        with self._dispatch_lock:
            run = active_focus()
            if not self.motion_authorized() or (run and not run.valid()):
                raise PermissionError("JOG_AUTHORIZATION_REVOKED")
            yield

    def _confirm_motion(self, request: MotionRequest, plan: dict) -> bool:
        # Strings/objects must not silently become a human approval through bool().
        with self._lock:
            if not self._authorized_locked():
                return False
        focus = active_focus()
        if focus and (focus.controller is not self or not focus.valid()):
            return False
        confirmed = self._confirm(request, plan) is True
        with self._lock:
            return confirmed and self._authorized_locked()

    def _register_link(self, link: Stage2SerialLink | None) -> None:
        with self._lock:
            self._active_link = link
            stopping = self._stop_requested
            focus = active_focus()
            self._focus_link = link if focus else None
            if link is not None and (self._attempt_workflow or self._motor_power_guard or focus):
                link.motion_write_guard = self.motion_authorization
                link.motor_power_guard = self._motor_power_guard
        # stop() may have happened after confirmation but before registration.
        if link is not None and stopping:
            link.request_stop()

    def _denied(self, code: str, message: str) -> JogResult:
        self.disarm(code)
        return JogResult("denied", (code,), message, self.get_position())

    def _finish(self, *, completed: bool = False, reason: str = "JOG_EXECUTION_ERROR") -> None:
        with self._lock:
            was_session = False
            cancelled = self._workflow_arm and reason == "JOG_HUMAN_DECLINED"
            if (not completed and not cancelled) or self._arm_mode != "session":
                was_session = self._clear_arm_locked()
            self._attempt_grant = None
            self._attempt_workflow = False
            self._busy = False
            self._active_link = None
            self._focus_link = None
        self._notify_session_disarm(was_session, reason)
