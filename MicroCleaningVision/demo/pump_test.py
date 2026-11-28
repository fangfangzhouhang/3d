"""Authorize, schedule and record a manually confirmed fluid-output test."""

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

from demo.fluid_output import FluidOutputBackend
from microcleaning.contracts import ActionRequest, SafetyOutcome, StateEstimate
from microcleaning.control_system.orchestration.workbench_events import OperationCancelled
from microcleaning.control_system.safety.fixed_rule import IN_PLACE_TARGET_MM, NOZZLE_FIXED_FRAME, PUMP_IN_PLACE
from microcleaning.control_system.safety.governor import ReplaySafetyLimits, approve_human_gate, evaluate_action


DURATION_PRESETS_MS = (300, 5000, 10000, 30000)
REPEAT_INTERVAL_SECONDS = 2
TEST_LIMITS = ReplaySafetyLimits(max_in_place_duration_ms=max(DURATION_PRESETS_MS))


def _timestamp():
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class PumpTestPlan:
    request_id: str
    duration_ms: int
    repeats: int

    def run(self, *, backend: FluidOutputBackend, confirm, cancellation, log_path):
        run_id = uuid4().hex
        result = dict(run_id=run_id, request_id=self.request_id, started_at=_timestamp(),
                      duration_ms=self.duration_ms, repeats=self.repeats, completed_repeats=0,
                      status="started", reason_code=None, stop_confirmed=None)
        _append_record(log_path, result)
        try:
            with backend.session(cancellation) as output:
                self._run(output, backend.confirmation_lines, confirm, cancellation, result)
        except OperationCancelled:
            result.update(status="interrupted", reason_code="STOPPED")
        except Exception as exc:
            result.update(status="interrupted", reason_code=getattr(exc, "reason_code", type(exc).__name__))
        result["finished_at"] = _timestamp()
        try:
            _append_record(log_path, result)
        except OSError:
            result["log_error"] = "PUMP_TEST_LOG_WRITE_FAILED"
        return result

    def _run(self, output, confirmation_lines, confirm, cancellation, result):
        may_be_active = False
        try:
            cancellation.check()
            state = output.status()
            if state.estop_latched or state.active:
                result.update(status="rejected", reason_code="ESTOP" if state.estop_latched else "BUSY")
                return
            if not confirm("pump_test", [
                *confirmation_lines,
                f"每次 {self.duration_ms} ms，重复 {self.repeats} 次，间隔固定 {REPEAT_INTERVAL_SECONDS} 秒。",
            ]):
                cancellation.check()
                result.update(status="rejected", reason_code="HUMAN_DECLINED")
                return

            for index in range(self.repeats):
                if index and cancellation.event.wait(REPEAT_INTERVAL_SECONDS):
                    cancellation.check()
                cancellation.check()
                state = output.status()
                if state.estop_latched or state.active:
                    result.update(status="interrupted" if index else "rejected",
                                  reason_code="ESTOP" if state.estop_latched else "BUSY")
                    return
                state = StateEstimate(
                    state_id=f"{result['run_id']}_{index}", task_id=result["run_id"], observation_id="",
                    target_centroid_mm=None, target_area_px=0, coordinate_frame=NOZZLE_FIXED_FRAME,
                    uncertainty_mm=None, calibration_version="", calibration_valid=False,
                    device_state={"controller_connected": True, "interlock_ok": True,
                                  "e_stop_active": False, "observation_quality_ok": False},
                )
                request = ActionRequest(
                    action_id=f"pumptest_{uuid4().hex[:16]}", task_id=state.task_id, state_id=state.state_id,
                    target_centroid_mm=IN_PLACE_TARGET_MM, coordinate_frame=NOZZLE_FIXED_FRAME,
                    primitive=PUMP_IN_PLACE, duration_ms=self.duration_ms, pressure=0.30,
                    constraints={"xy_motion": False, "purpose": "pump_test", "pulse_index": index + 1,
                                 "repeats": self.repeats, "repeat_interval_seconds": REPEAT_INTERVAL_SECONDS},
                    expected_effect="timed fluid output", rule_version="pump-test-v1",
                )
                human = evaluate_action(state, request, TEST_LIMITS)
                if human.outcome is not SafetyOutcome.HUMAN:
                    result.update(status="interrupted", reason_code="PUMP_SAFETY_DENIED")
                    return
                approval = approve_human_gate(state, request, human, confirmed=True, limits=TEST_LIMITS)
                may_be_active = True
                receipt = output.pulse(request, approval)
                may_be_active = receipt.output_may_be_active
                cancellation.check()
                if not receipt.completed:
                    result.update(status="interrupted" if index or receipt.reason_code != "ESTOP" else "rejected",
                                  reason_code=receipt.reason_code or "PUMP_OUTPUT_NOT_CONFIRMED")
                    return
                result["completed_repeats"] += 1
            result.update(status="completed")
        finally:
            if may_be_active or cancellation.event.is_set():
                try:
                    result["stop_confirmed"] = output.stop()
                except Exception:
                    result["stop_confirmed"] = False


def _append_record(path, record):
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")
