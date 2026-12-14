"""Host-side Z descent budget, in pulses above the confirmed lowest point.

No hardware claims are inferred from a configured software limit.  Only a
known, idle ledger and an explicitly clear installed upper switch qualify.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from microcleaning.control_system.planning.stage2_position import Z_MAX_STEPS, Z_MIN_STEPS


@dataclass(frozen=True)
class ZSoftLimit:
    upper: Callable[[], bool | None]
    required: bool
    floor_steps: int | None = None
    max_down_steps: int | None = None
    error: str = ""

    @classmethod
    def from_config(cls, cfg, upper):
        """A partial/mistyped opt-in must never fall back to an unguarded command."""
        config = cfg.get("z_soft_limit", {"enabled": False})
        fitted = cfg.get("z_lower_limit_fitted") is True
        if not isinstance(config, dict) or type(config.get("enabled")) is not bool:
            return cls(upper, True, error="Z 软件限位开关无效，禁止下行")
        if not config["enabled"]:
            # Missing inventory is never evidence of a fitted switch.
            required = not fitted
            return cls(upper, required, error="Z 下限位未装，软件限位未启用" if not fitted else "")
        if cfg.get("z_upper_limit_fitted") is not True or cfg.get("z_lower_limit_fitted") is not False:
            return cls(upper, True, error="Z 软件限位要求已确认安装上限位且未装下限位")
        floor, cap = config.get("floor_steps"), config.get("max_down_steps")
        if (set(config) != {"enabled", "floor_steps", "max_down_steps"}
                or type(floor) is not int or not Z_MIN_STEPS <= floor < Z_MAX_STEPS
                or type(cap) is not int or not 1 <= cap <= Z_MAX_STEPS):
            return cls(upper, True, error="请核对 Z 软件下界和单次下行上限，均须配置有效整数步数")
        return cls(upper, True, floor, cap)

    @property
    def enabled(self):
        return self.floor_steps is not None

    def check(self, position, steps=1):
        """Return the first denial and actual available distance, never a clipped move."""
        remaining = None
        if not self.enabled:
            code, reason = "Z_SOFT_CONFIG", self.error or "Z 软件限位未启用"
        elif (position.get("known") is not True or position.get("status") != "READY"
              or position.get("pending_motion") is not None or not position.get("reference_epoch")
              or type(position.get("z_steps")) is not int
              or not Z_MIN_STEPS <= position["z_steps"] <= Z_MAX_STEPS):
            code, reason = "POSITION_UNKNOWN", "Z 位置未知，请核实最低点并重新人工归零"
        else:
            margin = position["z_steps"] - self.floor_steps
            remaining = max(0, margin)
            signal = self.upper()
            if signal is not False:
                code = "Z_UPPER_LIMIT"
                reason = "Z 上限位已触发，禁止下行" if signal is True else "Z 上限位信号未知，禁止下行"
            elif margin < 0:
                code, reason = "Z_SOFT_FLOOR", f"当前低于软件下界 {-margin} 步，请核对零点和配置"
            elif steps > margin:
                code, reason = "Z_SOFT_FLOOR", f"下行 {steps} 步将越过软件下界，请核对零点或减小步数"
            elif steps > self.max_down_steps:
                code, reason = "Z_SOFT_CAP", f"请求下行 {steps} 步，单次最多 {self.max_down_steps} 步"
            else:
                return None, "", remaining
        available = "未知" if remaining is None else f"{remaining} 步"
        return code, f"{reason}；下行余量{available}", remaining

    def snapshot(self, position):
        code, reason, remaining = self.check(position)
        return dict(enabled=self.enabled, ready=code is None, reason=reason,
                    remaining_steps=remaining, floor_steps=self.floor_steps,
                    max_down_steps=self.max_down_steps)
