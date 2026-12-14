"""调用既有授权/串口实现，执行一轮去程—短喷—回原观察位。"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from typing import Callable
from pathlib import Path

from microcleaning.contracts import ActionRequest, ExecutionReceipt, Observation, SafetyDecision, SafetyOutcome, StateEstimate
from microcleaning.control_system.planning.stage2_axes import parse_movexy_line
from microcleaning.control_system.planning.stage2_geometry import CycleGeometry
from microcleaning.control_system.planning.stage2_position import (
    PositionLifecycleError, Stage2Position, begin_motion, load_position, mark_unknown, record_completed, record_not_started,
)
from microcleaning.control_system.safety.fixed_rule import DEFAULT_IN_PLACE_DURATION_MS, FixedActionPolicy, PUMP_IN_PLACE_RULE_VERSION, propose_pump_in_place
from microcleaning.control_system.safety.governor import approve_human_gate, evaluate_action
from microcleaning.control_system.safety.motion_gate import MotionRequest, approve_motion_gate, evaluate_motion, motion_request_digest
from microcleaning.control_system.serial.f103_session import F103SerialSession, F103StepThenPumpResult
from microcleaning.control_system.serial.stage2_link import (
    MIN_SPEED_HZ, SerialFactory, Stage2SerialLink, Stage2TransmitError, Stage2TransmitResult, _reason_code, idle_wait_seconds,
)
from microcleaning.control_system.serial.stage2_protocol import (
    Stage2ProtocolError, encode_hello, encode_pulse_z, encode_read_z,
    encode_firmware_info, encode_firmware_status, encode_guarded_down, f407_idle_without_fault,
)
from microcleaning.control_system.serial.stm32_serial import STM32SerialController
from microcleaning.vision.contamination import ContaminationMeasurement
from microcleaning.vision.state_estimator import estimate_state


@dataclass
class CycleExecution:
    status: str
    reasons: tuple[str, ...]
    state: StateEstimate
    request: ActionRequest
    pump_decision: SafetyDecision | None = None
    motion_decision: SafetyDecision | None = None
    return_decision: SafetyDecision | None = None
    session_result: F103StepThenPumpResult | None = None
    return_result: Stage2TransmitResult | None = None
    return_error: Stage2TransmitError | None = None
    returned_at: str | None = None
    used_abs_steps: tuple[int, int] = (0, 0)
    device_probe: dict | None = None
    outbound_result: Stage2TransmitResult | None = None
    stop_evidence: dict | None = None
    position_lifecycle: list[dict] = field(default_factory=list)

    @property
    def receipt(self) -> ExecutionReceipt | None:
        return None if self.session_result is None else self.session_result.receipt

    def to_dict(self) -> dict[str, object]:
        session = self.session_result
        return {
            "status": self.status, "reasons": self.reasons, "state": asdict(self.state),
            "pump_request": asdict(self.request), "pump_decision": None if self.pump_decision is None else asdict(self.pump_decision),
            "motion_decision": None if self.motion_decision is None else asdict(self.motion_decision),
            "return_decision": None if self.return_decision is None else asdict(self.return_decision),
            "session": None if session is None else {
                "serial_opened": session.serial_opened, "pump_called": session.pump_called, "pump_bytes": session.pump_bytes,
                "output_finished": session.output_finished, "stopped": session.stopped,
                "motion_reason": session.motion_reason, "pump_reason": session.pump_reason,
                "motion_result": None if session.motion_result is None else session.motion_result.to_dict(),
                "motion_error": None if session.motion_error is None else session.motion_error.to_dict(),
                "receipt": None if session.receipt is None else asdict(session.receipt),
            },
            "return_result": None if self.return_result is None else self.return_result.to_dict(),
            "return_error": None if self.return_error is None else self.return_error.to_dict(),
            "returned_at": self.returned_at, "used_abs_steps": self.used_abs_steps, "device_probe": self.device_probe,
            "outbound_result": None if self.outbound_result is None else self.outbound_result.to_dict(),
            "stop_evidence": self.stop_evidence,
            "position_lifecycle": self.position_lifecycle,
        }


class HardwareExecutor:
    def __init__(self, *, session: F103SerialSession, link: Stage2SerialLink,
                 controller: STM32SerialController, position_path: str | Path,
                 confirm: Callable[[dict], bool], pump_duration_ms: int = DEFAULT_IN_PLACE_DURATION_MS,
                 on_position: Callable[[dict], None] | None = None) -> None:
        self.session, self.link, self.controller = session, link, controller
        self.position_path = Path(position_path)
        self.confirm = confirm
        self.pump_duration_ms = pump_duration_ms
        self._motion_uncertain = False
        self.on_position = on_position
        self._active_motion: dict | None = None
        self._position_invalid = False
        self.link.on_motion_progress = self._motion_progress
        self.cancellation = getattr(session, "cancellation", None)

    def _check_cancel(self) -> None:
        if self.cancellation is not None:
            self.cancellation.check()

    def execute(self, *, geometry: CycleGeometry, observation: Observation,
                measurement: ContaminationMeasurement, preview: dict,
                stage: Callable[[str], None]) -> CycleExecution:
        self._check_cancel()
        state = estimate_state(observation, measurement)
        request = propose_pump_in_place(state, FixedActionPolicy(duration_ms=self.pump_duration_ms, version=PUMP_IN_PLACE_RULE_VERSION))
        if request is None:
            raise ValueError("NO_SELECTED_TARGET_FOR_PUMP")
        # 绑定这一轮几何与目标，但仍保留 PUMP_IN_PLACE 的禁止 XY 含义。
        request = replace(request, constraints={**request.constraints, "cycle_target_id": preview["target_id"],
            "outbound_request_id": geometry.outbound_request.request_id, "return_request_id": geometry.return_request.request_id})
        result = CycleExecution("HUMAN", (), state, request)
        outbound = evaluate_motion(geometry.outbound_request)
        returning = evaluate_motion(geometry.return_request)
        result.motion_decision, result.return_decision = outbound, returning
        denied = tuple(outbound.reason_codes if outbound.outcome is SafetyOutcome.DENY else ()) + tuple(returning.reason_codes if returning.outcome is SafetyOutcome.DENY else ())
        if geometry.reasons or denied:
            result.reasons = geometry.reasons + denied
            return result
        if not self.link.armed:
            result.reasons = ("EXPLICIT_MOTION_ARM_REQUIRED",)
            return result
        if not self._same_reference(geometry.observation_position, preview):
            result.reasons = ("POSITION_CHANGED_BEFORE_AUTHORIZATION",)
            return result
        if not self.controller.arm_pump:
            self._run_motion_only(result, geometry, observation, preview, stage, request)
            return result
        self._run_spray_cycle(result, geometry, observation, preview, stage, request, outbound, returning)
        return result

    def _run_spray_cycle(self, result, geometry, observation, preview, stage, request, outbound, returning) -> None:
        """去程、针头重合、短喷、回原位各自等人确认。重合确认之前不发 PUMP。"""

        stage("AUTHORIZE")
        facts = {**preview, "geometry": geometry.to_dict(), "include_pump": True, "pump_request": asdict(request)}
        if not self.confirm({**facts, "phase": "move"}):
            result.reasons = ("HUMAN_DECLINED",)
            return
        result.motion_decision = approve_motion_gate(geometry.outbound_request, outbound, confirmed=True)
        try:
            stage("PROBE_DEVICE")
            self._probe(result)
            looked = evaluate_action(result.state, request)
            if looked.outcome is SafetyOutcome.DENY:
                result.pump_decision = looked
                result.reasons = looked.reason_codes
                return
            if not self._same_reference(geometry.observation_position, preview):
                result.reasons = ("POSITION_CHANGED_AFTER_AUTHORIZATION",)
                return
            stage("MOVE")
            sent, position = self._tracked_motion(result, geometry.outbound, geometry.outbound_request,
                                                   result.motion_decision, observation.task_id, "outbound")
            result.used_abs_steps = _absolute(sent.sent_lines)
            if tuple(sent.sent_lines) != tuple(geometry.outbound.lines) or position.xy() != geometry.execution_position:
                self._motion_uncertain = True
                raise RuntimeError("EXECUTION_POSITION_MISMATCH")
            self._motion_uncertain = False
            stage("ALIGN_AT_NOZZLE")
            if not self.confirm({**facts, "phase": "align"}):
                self._return_without_spray(result, geometry, observation, preview, stage, facts, returning)
                return
            stage("PROBE_DEVICE")
            self._probe(result)
            pump_human = evaluate_action(result.state, request)
            result.pump_decision = pump_human
            if pump_human.outcome is SafetyOutcome.DENY:
                result.reasons = pump_human.reason_codes
                return
            result.pump_decision = approve_human_gate(result.state, request, pump_human, confirmed=True)
            self.controller.validate_allow(request, result.pump_decision)
            result.return_decision = approve_motion_gate(geometry.return_request, returning, confirmed=True)
            _require_current_return_approval(geometry.return_request, result.return_decision)
            stage("PUMP")
            # 即使等待 ACK/DONE 中取消，仍保留已完成去程及调用事实；TX/ACK 由 serial.json 证明。
            result.session_result = F103StepThenPumpResult(self.session.is_open, True, self.session.pump_bytes,
                False, False, motion_result=sent, pump_reason="OUTPUT_NOT_CONFIRMED")
            receipt = self.controller.execute(request, result.pump_decision)
            output_finished = bool(receipt.success and receipt.controller_state == "DONE")
            stopped = False
            if not output_finished:
                try:
                    done = self.controller.stop()
                    stopped = done.kind == "DONE" and done.action_id == "STOP"
                except Exception:
                    stopped = False
            result.session_result = F103StepThenPumpResult(
                serial_opened=self.session.is_open, pump_called=True, pump_bytes=self.session.pump_bytes,
                output_finished=output_finished, stopped=stopped, receipt=receipt, motion_result=sent,
                pump_reason=None if output_finished else (receipt.error_code or "PUMP_OUTPUT_NOT_FINISHED"),
            )
            self.controller.close()
            if not output_finished:
                result.status = "ERROR"
                result.reasons = (result.session_result.pump_reason or "PUMP_OUTPUT_NOT_FINISHED",)
                return
            stage("AUTHORIZE_RETURN")
            if not self.confirm({**facts, "phase": "return"}):
                result.status = "HUMAN"
                result.reasons = ("HUMAN_DECLINED_RETURN",)
                return
            self._ensure_return_token(result, geometry, returning)
            stage("RETURN")
            self._transmit_return(result, geometry, observation)
            result.status, result.reasons = "RETURNED", ("PUMP_DONE_AND_RETURN_CONFIRMED",)
        except (Exception, KeyboardInterrupt) as exc:
            if isinstance(exc, Stage2TransmitError):
                self._motion_uncertain = exc.motion_attempted
            result.status = "CANCELLED" if self.cancellation is not None and self.cancellation.event.is_set() else "ERROR"
            result.reasons = ("INTERRUPTED" if isinstance(exc, KeyboardInterrupt) else getattr(exc, "reason_code", str(exc) or type(exc).__name__),)
            result.stop_evidence = self._stop()
            if isinstance(exc, Stage2TransmitError):
                result.stop_evidence["motion_stop_confirmed"] = exc.stopped
            if self._motion_uncertain:
                self._invalidate_position(result, observation.task_id, result.reasons[0])
            self.session.failed = True
            self.session.close()
        finally:
            self.controller.close()
            if result.status != "RETURNED":
                self.session.close()

    def _return_without_spray(self, result, geometry, observation, preview, stage, facts, returning) -> None:
        """人没有确认重合时不喷水。仍可单独确认是否回到原观察位。"""

        result.reasons = ("HUMAN_DECLINED_SPRAY",)
        if not self.confirm({**facts, "phase": "return_without_spray"}):
            result.status = "HUMAN"
            result.reasons = ("HUMAN_DECLINED_SPRAY", "HUMAN_DECLINED_RETURN")
            return
        stage("RETURN")
        self._ensure_return_token(result, geometry, returning)
        self._transmit_return(result, geometry, observation)
        result.status = "HUMAN"
        result.reasons = ("HUMAN_DECLINED_SPRAY", "RETURNED_WITHOUT_SPRAY")

    def _ensure_return_token(self, result, geometry, evaluated) -> None:
        decision = result.return_decision
        if decision is not None and decision.outcome is SafetyOutcome.ALLOW:
            try:
                _require_current_return_approval(geometry.return_request, decision)
                return
            except PermissionError:
                pass
        result.return_decision = approve_motion_gate(geometry.return_request, evaluated, confirmed=True)

    def _transmit_return(self, result, geometry, observation) -> None:
        if load_position(self.position_path).xy() != geometry.return_request.position_before_steps:
            self._motion_uncertain = True
            raise RuntimeError("POSITION_CHANGED_BEFORE_RETURN")
        try:
            back, position = self._tracked_motion(result, geometry.returning, geometry.return_request,
                                                  result.return_decision, observation.task_id, "return")
        except Stage2TransmitError as exc:
            result.return_error = exc
            self._motion_uncertain = exc.motion_attempted
            raise
        result.used_abs_steps = tuple(a + b for a, b in zip(result.used_abs_steps, _absolute(back.sent_lines)))
        if tuple(back.sent_lines) != geometry.returning.lines or position.xy() != geometry.observation_position:
            raise RuntimeError("RETURN_NOT_COMPLETED_AT_ORIGINAL_OVERVIEW")
        self._motion_uncertain = False
        result.returned_at = datetime.now(timezone.utc).isoformat()

    def _probe(self, result) -> None:
        pong = self.controller.ping()
        status = self.controller.status()
        result.device_probe = {"pong": pong.raw, "status": status.raw,
            "interlock_evidence": "MCV1_STATUS_ONLY; physical wiring remains field acceptance"}
        facts = {**result.state.device_state, "controller_connected": pong.kind == "PONG" and status.kind == "STATUS",
            "interlock_ok": not status.estop_active and not status.pump_active,
            "e_stop_active": bool(status.estop_active), "pump_active": bool(status.pump_active)}
        result.state = replace(result.state, device_state=facts)
        self.controller.close()

    def _run_motion_only(self, result, geometry, observation, preview, stage, request) -> None:
        """只走去程和回程。没有喷水武装时不发 PUMP，也不把脉冲计数写成清洗结果。"""

        stage("AUTHORIZE")
        if not self.confirm({**preview, "phase": "move", "geometry": geometry.to_dict(), "include_pump": False, "pump_request": asdict(request)}):
            result.reasons = ("HUMAN_DECLINED",)
            return
        result.motion_decision = approve_motion_gate(geometry.outbound_request, result.motion_decision, confirmed=True)
        result.return_decision = approve_motion_gate(geometry.return_request, result.return_decision, confirmed=True)
        try:
            stage("MOVE")
            sent, position = self._tracked_motion(result, geometry.outbound, geometry.outbound_request,
                                                   result.motion_decision, observation.task_id, "outbound")
            result.used_abs_steps = _absolute(sent.sent_lines)
            if tuple(sent.sent_lines) != tuple(geometry.outbound.lines) or position.xy() != geometry.execution_position:
                self._motion_uncertain = True
                raise RuntimeError("EXECUTION_POSITION_MISMATCH")
            self._motion_uncertain = False
            stage("RETURN")
            self._transmit_return(result, geometry, observation)
            result.status, result.reasons = "MOVED", ("MOTION_COMPLETED_NO_PUMP",)
        except (Exception, KeyboardInterrupt) as exc:
            result.status = "CANCELLED" if self.cancellation is not None and self.cancellation.event.is_set() else "ERROR"
            result.reasons = ("INTERRUPTED" if isinstance(exc, KeyboardInterrupt) else getattr(exc, "reason_code", str(exc) or type(exc).__name__),)
            result.stop_evidence = self._stop()
            if isinstance(exc, Stage2TransmitError):
                result.stop_evidence["motion_stop_confirmed"] = exc.stopped
            if self._motion_uncertain:
                self._invalidate_position(result, observation.task_id, result.reasons[0])
            self.session.failed = True
            self.session.close()
        finally:
            if result.status != "MOVED":
                self.session.close()

    def _stop(self) -> dict:
        evidence = {"requested_at": datetime.now(timezone.utc).isoformat(), "pump_stop_confirmed": False,
                    "serial_was_open": self.session.is_open}
        if self.session.is_open:
            try:
                done = self.controller.stop()
                evidence.update(pump_stop_confirmed=done.kind == "DONE" and done.action_id == "STOP",
                                replies=list(self.controller.stop_replies))
            except Exception as exc:
                evidence["error"] = str(exc)
            finally:
                self.controller.close()
        return evidence

    def _tracked_motion(self, result, dispatch, request, decision, task_id, direction):
        """去/回程共用同一持久化生命周期；提交失败不得继续喷水。"""
        self._motion_uncertain = False
        moving = begin_motion(self.position_path, dispatch.lines, run_id=task_id,
                              motion_id=request.request_id, expected_before=request.position_before_steps)
        self._motion_uncertain = True
        self._active_motion = {"pending": moving.pending_motion, "segment_index": None,
                               "segment_line": None, "estimated_xy": tuple(moving.pending_motion["before_steps"])}
        result.position_lifecycle.append({"phase": "pending", "direction": direction,
                                          "position": moving.to_dict()})
        self._emit_position()
        try:
            sent = self.link.transmit(dispatch, request=request, decision=decision)
        except Stage2TransmitError as exc:
            if direction == "return":
                result.return_error = exc
            if not exc.motion_attempted:
                record_not_started(self.position_path, run_id=task_id, motion_id=request.request_id)
                self._motion_uncertain = False
                self._active_motion = None
                self._emit_position()
            raise
        # 保留完成回执后才写盘：即使提交失败，档案仍能说明运动实际回过什么。
        if direction == "return":
            result.return_result = sent
        else:
            result.outbound_result = sent
        position = record_completed(self.position_path, sent.sent_lines, run_id=task_id,
                                    motion_id=request.request_id)
        result.position_lifecycle.append({"phase": "committed", "direction": direction,
                                          "motion_id": request.request_id, "position": position.to_dict()})
        self._motion_uncertain = False
        self._active_motion = None
        self._emit_position()
        return sent, position

    def _invalidate_position(self, result, task_id, reason):
        self._position_invalid = True
        try:
            position = mark_unknown(self.position_path, run_id=task_id, reason=reason)
            result.position_lifecycle.append({"phase": "uncertain", "position": position.to_dict()})
        except Exception as exc:
            # 已成功写入的 MOVING 仍留在盘上；写失败不能掩盖 STOP 或丢失执行回执。
            if result.stop_evidence is None:
                result.stop_evidence = {}
            result.stop_evidence["position_persistence_error"] = str(exc)
            result.position_lifecycle.append({"phase": "uncertain_write_failed", "error": str(exc),
                                              "position": self.position_snapshot})
        self._emit_position()

    @property
    def position_snapshot(self) -> dict:
        position = load_position(self.position_path)
        active = self._active_motion
        pending = None if active is None else active["pending"]
        if pending is None:
            pending = position.pending_motion
        confirmed = position.xy()
        if active is not None and not self._position_invalid:
            confirmed = tuple(pending["before_steps"])
        return {"status": "POSITION_UNCERTAIN" if self._position_invalid else position.status,
            "known": position.known and not self._position_invalid,
            "confirmed_xy_steps": None if self._position_invalid else confirmed,
            "estimated_xy_steps": None if self._position_invalid or active is None else active["estimated_xy"],
            "before_xy_steps": None if pending is None else pending.get("before_steps"),
            "expected_xy_steps": None if pending is None else pending.get("expected_steps"),
            "motion_id": None if pending is None else pending.get("motion_id"),
            "segment_index": None if active is None else active.get("segment_index"),
            "segment_line": None if active is None else active.get("segment_line"),
            "reference_epoch": position.reference_epoch or position.zero_set_at,
            "zero_set_at": position.zero_set_at, "updated_at": position.updated_at,
            "note": position.note, "evidence": "command_pulses_not_physical_feedback"}

    def _motion_progress(self, event):
        active = self._active_motion
        if active is None or event.get("motion_id") != active["pending"]["motion_id"]:
            return
        index = event["segment_index"]
        lines = active["pending"]["lines"]
        if not isinstance(index, int) or not 0 <= index < len(lines):
            return
        active["segment_index"], active["segment_line"] = index, event["segment_line"]
        # READXY 每段计数会清零；零步轴可能残留上段计数，不能累计原始回复。
        origin = list(active["pending"]["before_steps"])
        for line in lines[:index]:
            dx, dy = parse_movexy_line(line)
            origin[0] += dx
            origin[1] += dy
        delta = parse_movexy_line(lines[index])
        counts = (event.get("x_sent"), event.get("y_sent"))
        for axis, signed in enumerate(delta):
            if signed == 0:
                continue
            count = counts[axis]
            if not isinstance(count, int) or isinstance(count, bool) or not 0 <= count <= abs(signed):
                active["estimated_xy"] = None
                self._emit_position()
                return
            origin[axis] += count if signed > 0 else -count
        active["estimated_xy"] = tuple(origin)
        self._emit_position()

    def _emit_position(self):
        if self.on_position is None:
            return
        try:
            self.on_position(self.position_snapshot)
        except Exception as exc:
            print(f"[画面] 位置显示更新失败：{exc}", flush=True)

    def close(self) -> None:
        try:
            self.link.close()
        finally:
            try:
                self.controller.close()
            finally:
                self.session.close()

    def _same_reference(self, xy, preview) -> bool:
        position = load_position(self.position_path)
        return not self._position_invalid and position.xy() == xy and position.zero_set_at == preview["position_zero_set_at"]


def _absolute(lines: tuple[str, ...]) -> tuple[int, int]:
    deltas = [parse_movexy_line(line) for line in lines]
    return sum(abs(x) for x, _ in deltas), sum(abs(y) for _, y in deltas)


def _require_current_return_approval(request, decision) -> None:
    """不消费回程令牌；最终发送仍由原 require_motion_allow 校验和消费。"""
    if (decision.outcome is not SafetyOutcome.ALLOW or not decision.approval_token
        or decision.action_id != request.request_id or decision.request_digest != motion_request_digest(request)
        or decision.policy_version != request.rule_version):
        raise PermissionError("RETURN_APPROVAL_INVALID")
    expires = datetime.fromisoformat(decision.expires_at or "")
    if expires.tzinfo is None or datetime.now(timezone.utc) >= expires:
        raise PermissionError("RETURN_APPROVAL_EXPIRED_BEFORE_PUMP")

@dataclass(frozen=True)
class ZJogExecution:
    """A standalone Z jog's pulse evidence and final ledger state."""

    position: Stage2Position
    sent_lines: tuple[str, ...]
    replies: tuple[str, ...]
    error: Stage2TransmitError | None
    firmware_rejected: bool = False
    position_error: str | None = None

    def to_dict(self) -> dict[str, object]:
        protocol = "stage2-pulsez-v0.3"
        return {
            "protocol": protocol,
            "sent_lines": list(self.sent_lines),
            "replies": list(self.replies),
            "error": None if self.error is None else {**self.error.to_dict(), "protocol": protocol},
            "firmware_rejected": self.firmware_rejected,
            "position_error": self.position_error,
        }


class _ZJogLink(Stage2SerialLink):
    """Use the existing Stage 2 connection and cancellation for standalone Z."""

    soft_guard: Callable[[], bool] | None = None

    def _write_payload(self, connection, payload: bytes, written: list[bytes]) -> None:
        motion = payload.startswith(b"PULSEZ ")
        if motion:
            # Inside the controller's dispatch guard. Never replace that guard.
            if self.soft_guard is not None and self.soft_guard() is not True:
                raise Stage2ProtocolError("Z_GUARD_REVOKED", "授权或上限位状态变化，已取消下行")
            self._motion_attempted = True
        super()._write_payload(connection, payload, written)
        if motion and written[-1] != payload:
            raise OSError("PULSEZ 写入不完整，位置不可信")

    def _stop_without_cancel(self, replies: list[str]) -> bool:
        # request_stop writes at most once on this connection. The sole reader
        # drains any earlier READZ or PULSEZ reply before accepting STEP_STOPPED.
        if not self.request_stop():
            return False
        try:
            for _ in range(self._read_limit):
                raw = self._connection.readline()
                if not raw:
                    break
                self._debug_frame("RX", raw)
                text = raw.decode("ascii", errors="replace").strip() if isinstance(raw, bytes) else raw.strip()
                replies.append(text)
                if text == "STEP_STOPPED":
                    return True
        except Exception:
            return False
        return False

    def _wait_idle_z(self, steps: int) -> None:
        # READZ does not give the global speed. Pace polling and allow any
        # firmware speed while requiring the pulse counter to keep progressing.
        deadline = time.monotonic() + idle_wait_seconds(steps, MIN_SPEED_HZ)
        progress_interval = max(self.timeout, 1.0)
        progress_deadline = time.monotonic() + progress_interval
        last_sent = 0
        while time.monotonic() < min(deadline, progress_deadline):
            reply = self._check_motor_power(True, moving_z=True)
            if reply is None:
                reply = self._exchange(encode_read_z())
            if reply.kind != "Z":
                raise Stage2ProtocolError("BAD_READZ", reply.raw)
            if not last_sent <= reply.z_sent <= steps:
                raise Stage2ProtocolError("BAD_Z_COUNT", reply.raw)
            if not reply.z_busy:
                if reply.z_sent != steps:
                    raise Stage2ProtocolError("INCOMPLETE_MOTION", reply.raw)
                return
            if reply.z_sent > last_sent:
                last_sent = reply.z_sent
                progress_deadline = time.monotonic() + progress_interval
            self._stop_requested.wait(0.05)
        self._check_stop()
        raise TimeoutError("READZ 在等待范围内未报告完整运动")


def execute_z_jog(
    *,
    position_path: Path,
    position_before: Stage2Position,
    request: MotionRequest,
    direction: str,
    steps: int,
    port: str | None,
    baudrate: int,
    timeout: float,
    serial_factory: SerialFactory | None,
    on_link: Callable[[Stage2SerialLink | None], None],
    soft_down: tuple[int, int] | None = None,
    write_guard: Callable[[], bool] | None = None,
    verify_upper: bool = False,
) -> ZJogExecution:
    """Execute one confirmed Z request while the caller owns the resource lease."""
    payload = encode_pulse_z(steps, direction)
    line = payload.decode("ascii").strip()
    if request.lines != (line,) or request.position_before_steps != position_before.xy():
        raise PermissionError("Z_APPROVED_REQUEST_MISMATCH")
    if not port and serial_factory is None:
        raise PermissionError("JOG_SERIAL_PORT_REQUIRED")

    guarded = soft_down is not None
    if guarded:
        if direction != "DOWN" or not position_before.known or not callable(write_guard):
            raise PermissionError("Z_GUARDED_REQUEST_INVALID")
        payload = encode_guarded_down(steps, position_before.z_steps, *soft_down)
        line = payload.decode("ascii").strip()
    link = _ZJogLink(port=port, baudrate=baudrate, timeout=timeout, armed=True, serial_factory=serial_factory)
    link.verify_upper = guarded or verify_upper
    if guarded:
        link.soft_guard = write_guard
    replies: list[str] = []

    def record_reply(event: dict[str, str]) -> None:
        if event["phase"] == "rx":
            replies.append(event["message"])

    link.on_progress = record_reply
    pending = False
    firmware_rejected = False
    sent_lines: tuple[str, ...] = ()
    error = None
    position_error = None
    try:
        on_link(link)
        link._check_stop()
        if load_position(position_path).reference_epoch != position_before.reference_epoch:
            raise PositionLifecycleError("POSITION_CHANGED_BEFORE_MOTION")
        begin_motion(position_path, request.lines, run_id=request.task_id, motion_id=request.request_id,
                     expected_before=request.position_before_steps, expected_z_before=position_before.z_steps)
        pending = True
        link._clear_input()
        hello = link._exchange(encode_hello())
        if hello.kind != "STEP_OK":
            raise Stage2ProtocolError("NO_HELLO", hello.raw)
        identity = []
        f407 = link._identify_firmware(identity.append)
        if link.verify_upper:
            if not f407:
                raise Stage2ProtocolError("Z_FIRMWARE_REQUIRED", "软件限位需要受支持的 F407 固件")
            if guarded and link.motion_write_guard is None:
                raise PermissionError("Z_DISPATCH_GUARD_MISSING")
        link._authorize_firmware(f407)
        start = link._exchange(payload)
        if start.raw == "ERR: POWER_OFF":
            raise Stage2ProtocolError("MOTOR_POWER_LOST", "电机电源未接通")
        if guarded and start.raw in {"ERR: Z_LIMIT", "ERR: Z_REFERENCE"}:
            raise Stage2ProtocolError("Z_REFERENCE", "固件拒绝下行，请核对软件限位并重新人工归零")
        if guarded and start.raw in {"ERR: BAD_CMD", "ERR: BAD_PULSEZ"}:
            raise Stage2ProtocolError("Z_FIRMWARE_REQUIRED", "固件不支持受限下行，未重发旧指令")
        if verify_upper and start.raw == "ERR: Z_LIMIT":
            raise Stage2ProtocolError("Z_UPPER_LIMIT", "上限位触发，位置需重新核对")
        if start.raw == "ERR: Z_LIMIT":
            firmware_rejected = True
            raise Stage2ProtocolError("Z_LIMIT", start.raw)
        if start.raw in {"ERR: BUSY", "ERR: ESTOP", "ERR: FAULT"}:
            raise Stage2ProtocolError(start.raw.split()[-1], start.raw)
        if start.kind != "STEPZ_START" or start.z_steps != steps or start.z_direction != direction:
            raise Stage2ProtocolError("BAD_START", start.raw)
        link._wait_idle_z(steps)
        if link.verify_upper:
            # The last pulse can coincide with a latched fault, even at SENT=N.
            status = link._exchange(encode_firmware_status())
            if not f407_idle_without_fault(status.raw):
                raise Stage2ProtocolError("Z_END_UNSAFE", "Z 轴结束状态异常，请检查上限位与故障")
            if link._exchange(encode_firmware_info()).raw != identity[0]:
                raise Stage2ProtocolError("Z_BOARD_RESTART", "控制板已重启，请核实位置并重新归零")
        link._check_stop()
        record_completed(position_path, request.lines, run_id=request.task_id, motion_id=request.request_id)
        link.close()
        link._check_stop()
        sent_lines = (line,)
    except (Exception, KeyboardInterrupt) as exc:
        reason = "OPERATOR_STOPPED" if link._stop_requested.is_set() else _reason_code(exc)
        firmware_rejected = firmware_rejected and reason != "OPERATOR_STOPPED"
        stopped = not firmware_rejected and link._stop_into(replies)
        # The dispatch context rejects a revoked grant before _write_payload.
        # Other PermissionErrors (including port failures) are I/O errors.
        if (link.verify_upper and not link._motion_attempted and reason != "OPERATOR_STOPPED"
                and isinstance(exc, PermissionError) and exc.args == ("JOG_AUTHORIZATION_REVOKED",)):
            reason = "Z_GUARD_REVOKED"
        link._invalidate_power_on_error(reason)
        cancelled_before_write = reason == "Z_GUARD_REVOKED" and not link._motion_attempted and stopped
        try:
            if (reason in {"OPERATOR_STOPPED", "ESTOP", "FAULT"}
                    or (link._motion_attempted and not firmware_rejected)
                    or (link.verify_upper and pending and not cancelled_before_write)):
                mark_unknown(position_path, run_id=request.task_id, reason=f"Z 点动失败 {reason}；请重新人工归零")
            elif pending:
                record_not_started(position_path, run_id=request.task_id, motion_id=request.request_id)
        except Exception as persistence_exc:
            # A failed lifecycle write must not hide the original failure or wire replies.
            position_error = str(persistence_exc)
        error = Stage2TransmitError(reason, str(exc), sent_lines=(),
                                   in_flight_line=line if link._motion_attempted else None,
                                   replies=tuple(replies), stopped=stopped, motion_attempted=link._motion_attempted)
    finally:
        link.close()
        on_link(None)
    return ZJogExecution(load_position(position_path), sent_lines, tuple(replies), error,
                         firmware_rejected, position_error)
