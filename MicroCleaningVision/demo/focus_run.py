"""Worker-local consent for one bounded motion plan. Never supplied by the web client."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from secrets import token_hex
from typing import Callable

_segment = ContextVar("autofocus_segment", default=None)


def active_focus():
    return _segment.get()


@dataclass
class FocusRun:
    controller: object
    origin: object
    lines: list[str]
    run_id: str = field(default_factory=lambda: token_hex(12))
    scope: str = "autofocus"
    permit: Callable[[], bool] | None = None
    approved: bool = False
    prompted: bool = False
    count: int = 0

    def __post_init__(self):
        if self.scope not in ("autofocus", "scan", "calibration"):
            raise ValueError("Unknown motion plan")
        self.grant = self.controller.session_grant
        self.expected = self.origin

    def valid(self):
        return (self.grant is not None and self.grant == self.controller.session_grant
                and (self.permit is None or self.permit() is True))

    @contextmanager
    def segment(self):
        # Only the synchronous planner -> jog call may use this consent.
        # Ordinary jogs and fixed-height positioning stay outside.
        if active_focus() is not None or not self.valid():
            raise PermissionError("JOG_AUTHORIZATION_REVOKED")
        self.count += 1
        token = _segment.set(self)
        try:
            yield
        finally:
            _segment.reset(token)

    def confirm(self, dialog):
        if not self.valid() or self.controller.get_position() != self.expected:
            raise PermissionError("POSITION_CHANGED")
        if not self.prompted:
            self.prompted = True
            self.approved = dialog._ask("motion", self.lines, scope=self.scope) is True
        if not self.approved or not self.valid():
            return False
        if self.controller.get_position() != self.expected:
            raise PermissionError("POSITION_CHANGED")
        return True

    def audit(self):
        if self.scope != "autofocus":
            return dict(authorization=self.scope + "_run", run_id=self.run_id,
                        segment=self.count, run_approved=self.approved)
        return dict(authorization="autofocus_run", focus_run_id=self.run_id,
                    focus_segment=self.count, run_approved=self.approved)


def failure_message(reason, detail):
    """Keep the original reason in evidence, show actionable Chinese on screen."""
    messages = {
        "Z_UPPER_LIMIT": "Z 上限位触发或信号异常，请检查限位并重新核实位置",
        "Z_LIMIT": "Z 限位阻止了移动，请检查限位状态与安全范围",
        "Z_END_UNSAFE": "Z 轴结束状态异常，请检查限位和设备故障",
        "Z_GUARD_REVOKED": "下行授权或上限位状态已变化，请检查后重新对焦",
        "Z_REFERENCE": "控制板的下行参考已失效，请核实安全位置后重新归零",
        "POSITION_CHANGED": "对焦参考位置已改变，请核实位置后重新对焦",
        "JOG_HUMAN_DECLINED": "本次对焦未获确认或确认超时，未启动运动",
        "JOG_NOT_ARMED": "武装已解除或空闲超时，请核实位置后重新武装",
        "JOG_AUTHORIZATION_REVOKED": "授权已撤销或空闲超时，请核实位置后重新武装",
        "FOCUS_SETTINGS_CHANGED": "曝光、增益或照明已变化，请检查后重新对焦",
        "invalid_frame": "相机画面无效，请检查相机后重试",
        "invalid_z_readback": "Z 高度未知，请核实参考位置后重试",
        "stop_requested": "对焦已停止，请核实位置后重试",
        "single_step_limit": "下一段超出单次移动上限，已中止对焦",
        "total_travel_limit": "本次对焦将超出累计行程上限，已中止",
    }
    if reason in messages:
        return messages[reason]
    if detail and any("\u4e00" <= c <= "\u9fff" for c in detail):
        return detail
    return "对焦中止，请检查相机、通信与位置后重试"
