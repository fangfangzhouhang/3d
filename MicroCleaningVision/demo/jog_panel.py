"""触屏点动页的无头逻辑：模式门、人工确认桥、JogController 装配与输入意图层。

本模块不 import tkinter。线程模型与工作台既有约定一致（参照
``workbench_events.ConfirmationBroker``）：``jog()`` 在 worker 线程执行，
人工确认回调在 worker 线程被调用，经队列 + Event 桥回 Tk 主线程弹窗；
请求单次有效、超时自动拒绝、迟到回复无效、取消后回复无效。

模式语义与 ``closed_loop_station`` 的三模式一致：Mock 全功能（假串口 +
独立账本）；Real 按现有 Stage2 资源路径接真实 JogController；仅连接
模式不装配控制器，整页点动与归零禁用。

输入意图层（兼容框架）：任何输入设备（触摸按钮、键盘、未来更换的触摸
屏或其他外设）都先把操作翻译成与设备无关的意图（``JogIntent`` 与
``JogIntentSink`` 的 arm/jog/stop/set_zero），再进入同一个
``demo.manual_jog.JogController``——唯一的运动执行者。输入层不接触串
口、不拼协议、不绕过 motion_gate 与人工确认；换输入设备只换适配器，
换触摸屏只换显示/触控硬件与系统缩放，都不改本层与执行层。
"""

from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
from uuid import uuid4

from demo import xy_scale as _xy_scale
from demo.manual_jog import JogController
from demo.xy_scale import STEPS_PER_MM, Z_STEPS_PER_MM
from microcleaning.control_system.planning.stage2_axes import parse_movexy_line
from microcleaning.control_system.planning.stage2_position import DEFAULT_POSITION_PATH, load_position, set_zero


CONFIRM_TIMEOUT_SECONDS = 20.0

G0_WARNING = "G0 物理急停未过关：实机点动前须完成急停验收；本页操作不替代急停装置。"
CONNECT_ONLY_REASON = "仅连接模式禁用点动与归零：该模式只连接设备、预览与采图，禁止运动。"
RUNTIME_ACTIVE_REASON = "清洗任务进行中，设备由任务占用，点动禁用；任务结束后再用本页。"
BUSY_REASON = "上一次点动尚未结束，请等待结果。"
POSITION_UNKNOWN_REASON = "位置未知：先人工对位并归零，再点动。"


# ── 输入意图层 ──────────────────────────────────────────────

def _direction_of(value: int):
    return None if value == 0 else ("FWD" if value > 0 else "REV")


@dataclass(frozen=True)
class JogIntent:
    """一次点动意图：方向向量（每轴 -1/0/+1，不全为 0）+ 正整数步数。

    与输入设备无关：触摸盘的八个方向键、键盘 WASD/方向键都先翻译成本
    对象。步数只校验为正整数；固件单条上限由执行层整条拒绝（不截断），
    本层不预裁剪，以免两处口径漂移。
    """

    dx: int
    dy: int
    steps: int
    # Optional unequal axis magnitudes. None keeps the original shared count.
    axis_steps: tuple[int, int] | None = None
    from_knob: bool = False

    def __post_init__(self):
        for value in (self.dx, self.dy):
            if isinstance(value, bool) or value not in (-1, 0, 1):
                raise ValueError("方向向量每轴只能是 -1/0/+1")
        if self.dx == 0 and self.dy == 0:
            raise ValueError("点动意图至少选择一个运动轴")
        if isinstance(self.steps, bool) or not isinstance(self.steps, int) or self.steps <= 0:
            raise ValueError("点动步数必须是正整数")
        if self.axis_steps is not None:
            if (not isinstance(self.axis_steps, tuple) or len(self.axis_steps) != 2
                    or any(isinstance(n, bool) or not isinstance(n, int) or n < 0 for n in self.axis_steps)
                    or max(self.axis_steps) != self.steps
                    or any((n > 0) != (direction != 0)
                        for n, direction in zip(self.axis_steps, (self.dx, self.dy)))):
                raise ValueError("每轴步数须为非负整数，匹配方向，且最大值等于 steps")

    def dirs(self):
        """翻译为执行层的 (X 方向, Y 方向)；未动轴为 None。"""
        return _direction_of(self.dx), _direction_of(self.dy)


@dataclass(frozen=True)
class ZJogIntent:
    """独立点动台的一条 Z 指令，与既有 XY 意图互斥。"""

    direction: str
    steps: int
    from_knob: bool = False

    def __post_init__(self):
        if self.direction not in ("UP", "DOWN"):
            raise ValueError("Z 方向只能是 UP 或 DOWN")
        if isinstance(self.steps, bool) or not isinstance(self.steps, int) or self.steps <= 0:
            raise ValueError("点动步数必须是正整数")

    @property
    def delta_steps(self) -> int:
        return self.steps if self.direction == "UP" else -self.steps


#: 八方向名 → 向量；触摸盘与任何方向类输入共用这一张表。
DIRECTION_VECTORS = {
    "north": (0, 1), "south": (0, -1), "east": (1, 0), "west": (-1, 0),
    "northeast": (1, 1), "northwest": (-1, 1),
    "southeast": (1, -1), "southwest": (-1, -1),
}


def intent_for_direction(name: str, steps: int) -> JogIntent:
    try:
        dx, dy = DIRECTION_VECTORS[name]
    except KeyError:
        raise ValueError(f"未知方向名：{name}") from None
    return JogIntent(dx, dy, steps)


class JogIntentSink(Protocol):
    """意图接收端：输入适配器只依赖这四个动作 + 位置读取。

    实现者负责把意图送进既有安全链（默认一次性武装或显式持续会话、人工确认、motion_gate、
    账本）；适配器不得因 sink 之外的原因自行发送任何运动命令。
    """

    def arm(self, *, mode: str = "once") -> bool: ...
    def disarm(self, reason: str = "DISARM") -> None: ...
    def jog(self, intent: JogIntent | ZJogIntent) -> bool: ...
    def stop(self) -> None: ...
    def set_zero(self, *, confirmed: bool = False) -> bool: ...
    def position(self): ...


class ControllerJogSink:
    """把 ``manual_jog.JogController`` 适配为意图接收端。

    向量→FWD/REV 的翻译只发生在这里。``jog()`` 同步执行并以「是否真发
    送」返回 bool，完整结果保存在 ``last_result`` 供调用方呈现。
    """

    def __init__(self, controller: JogController) -> None:
        self._controller = controller
        self.last_result = None

    def arm(self, *, mode: str = "once") -> bool:
        return self._controller.arm(mode=mode)

    def disarm(self, reason: str = "DISARM") -> None:
        self._controller.disarm(reason)

    def jog(self, intent: JogIntent | ZJogIntent) -> bool:
        if isinstance(intent, ZJogIntent):
            self.last_result = self._controller.jog_z(intent.direction, intent.steps, from_knob=intent.from_knob)
        else:
            dx_dir, dy_dir = intent.dirs()
            self.last_result = self._controller.jog(dx_dir, dy_dir, intent.steps,
                axis_steps=intent.axis_steps, from_knob=intent.from_knob)
        return self.last_result.status == "sent"

    def stop(self) -> None:
        self._controller.stop()

    def set_zero(self, *, confirmed: bool = False, include_z: bool = False) -> bool:
        try:
            self._controller.set_zero(confirmed=confirmed, include_z=include_z)
            return True
        except PermissionError:
            return False

    def position(self):
        return self._controller.get_position()


def jog_mode(args) -> str:
    """与 closed_loop_station 三模式同口径的判定；未知一律按 Mock 软件模式。"""
    if getattr(args, "connect_only", False):
        return "connect_only"
    if getattr(args, "real", False):
        return "real"
    return "mock"


def mode_banner(mode: str) -> str:
    return {
        "mock": "MOCK · 软件模拟：假串口点动，不连接真实电机。",
        "real": "REAL · 实物模式：点动经现有运动关卡与人工确认后才发送。",
        "connect_only": "真实设备·仅连接：本页只显示状态，点动与归零禁用。",
    }[mode]


def jog_block_reason(*, mode: str, runtime_active: bool, busy: bool, position_known: bool) -> str | None:
    """返回不可点动的中文原因；None 表示可点动。纯函数，供 UI 与测试共用。"""
    if mode == "connect_only":
        return CONNECT_ONLY_REASON
    if runtime_active:
        return RUNTIME_ACTIVE_REASON
    if busy:
        return BUSY_REASON
    if not position_known:
        return POSITION_UNKNOWN_REASON
    return None


def position_text(position) -> str:
    """账本位置的人读文本：步数 + 毫米估算；未知时明确说明。"""
    scale = _xy_scale.xy_steps_per_mm()
    xy = position.xy()
    z = position.z_steps
    if xy is None:
        return "位置未知（账本无有效零点） · Z 位置未知"
    x, y = xy
    z_text = "Z 位置未知" if z is None else f"Z {z:,} 步（≈{z / Z_STEPS_PER_MM:.3f} mm）"
    return f"X {x:,} 步（≈{x / scale:.2f} mm） · Y {y:,} 步（≈{y / scale:.2f} mm） · {z_text} · 账本估算"


def _axis_text(steps: int, direction: str, axis: str, scale: float) -> str:
    if steps == 0:
        return f"{axis} 轴不移动"
    way = "正向" if direction == "FWD" else "反向"
    return f"{axis} 轴{way} {steps:,} 步（≈{_xy_scale.format_jog_distance(steps, scale)}）"


def plan_display_lines(request, plan: dict, *, xy_steps_per_mm: float | None = None,
                       y_steps_per_mm: float | None = None) -> list[str]:
    """确认弹窗展示行：方向/步数/毫米/位置前→后，全部来自 request 与 plan。"""
    scale = (_xy_scale.xy_steps_per_mm() if xy_steps_per_mm is None
             else _xy_scale.validate_steps_per_mm(xy_steps_per_mm))
    lines: list[str] = []
    for line in request.lines:
        if line.startswith("PULSEZ "):
            _, count, direction = line.split()
            steps = int(count)
            way = "上行" if direction == "UP" else "下行"
            lines.append(f"Z 轴{way} {steps:,} 步（≈{steps / Z_STEPS_PER_MM:.3f} mm）")
        else:
            dx, dy = parse_movexy_line(line)
            lines.append(_axis_text(abs(dx), "FWD" if dx >= 0 else "REV", "X", scale))
            lines.append(_axis_text(abs(dy), "FWD" if dy >= 0 else "REV", "Y", y_steps_per_mm or scale))
    before, after = plan.get("position_before"), plan.get("position_after")
    if before is not None and after is not None:
        lines.append(
            f"账本位置：({before[0]:,}, {before[1]:,}) 步 → ({after[0]:,}, {after[1]:,}) 步（账本估算）"
        )
    z_before, z_after = plan.get("position_z_before"), plan.get("position_z_after")
    if z_before is not None and z_after is not None:
        lines.append(f"Z 账本位置：{z_before:,} → {z_after:,} 步（账本估算）")
    lines.append("确认后才会打开串口发送；拒绝或超时都不会运动。")
    return lines


class JogConfirmBridge:
    """worker 线程 ↔ Tk 主线程的人工确认桥。

    worker 侧调用 ``ask()`` / ``ask_zero()`` 阻塞等待；主线程用
    ``poll_request()`` 非阻塞取待确认请求、渲染弹窗，再用 ``reply()``
    回填。同一时刻只允许一个待确认请求。
    """

    def __init__(self, timeout: float = CONFIRM_TIMEOUT_SECONDS) -> None:
        self.xy_display_scale: float | None = None
        self.y_display_scale: float | None = None
        self.xy_scale_warning: str | None = None
        self.timeout = float(timeout)
        self.cancel_event = threading.Event()
        self._incoming: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self._current: dict | None = None
        self._answer_event: threading.Event | None = None
        self._answer = False
        self._answered = False
        self._pending_ui: dict | None = None

    # ---- worker 线程侧 ----
    def motion_lines(self, request, plan: dict) -> list[str]:
        lines = plan_display_lines(request, plan, xy_steps_per_mm=self.xy_display_scale,
                                   y_steps_per_mm=self.y_display_scale)
        if self.xy_scale_warning:
            lines.insert(0, self.xy_scale_warning)
        return lines

    def ask(self, request, plan: dict) -> bool:
        return self._ask("motion", self.motion_lines(request, plan))

    def ask_zero(self, *, include_z: bool = False) -> bool:
        lines = [
            "将把当前人工对位点记为零点（不是自动回零）。",
            "请确认载物台已由人对到参考点；记错零点后所有点动位置都是错的。",
        ]
        if include_z:
            lines.append("同时请确认 Z 已在最低点，此处作为 Z = 0。")
        return self._ask("zero", lines)

    def _ask(self, kind: str, lines: list[str], *, scope=None) -> bool:
        if self.cancel_event.is_set():
            return False
        event = threading.Event()
        with self._lock:
            if self._current is not None:
                return False
            self._current = {"id": uuid4().hex, "kind": kind, "lines": list(lines),
                             "deadline": time.monotonic() + self.timeout}
            if scope is not None:
                self._current["scope"] = scope
            self._answer_event, self._answer, self._answered = event, False, False
        self._incoming.put(self._current)
        try:
            deadline = time.monotonic() + self.timeout
            while time.monotonic() < deadline:
                if self.cancel_event.is_set():
                    return False
                if event.wait(0.05):
                    return self._answer
            return False
        finally:
            with self._lock:
                self._current = None
                self._answer_event = None

    # ---- Tk 主线程侧 ----
    def poll_request(self) -> dict | None:
        """返回仍待确认的请求（供弹窗渲染）；已解决或过期返回 None。"""
        try:
            request = self._incoming.get_nowait()
            self._pending_ui = request
        except queue.Empty:
            request = getattr(self, "_pending_ui", None)
        with self._lock:
            current = self._current
        if current is None or request is None or request["id"] != current["id"]:
            self._pending_ui = None
            return None
        if self._answered:
            self._pending_ui = None
            return None
        return request

    def reply(self, answer: bool) -> bool:
        with self._lock:
            if self._current is None or self._answered or self.cancel_event.is_set():
                return False
            self._answer = bool(answer)
            self._answered = True
            event = self._answer_event
        if event is not None:
            event.set()
        return True

    def cancel_all(self) -> None:
        """「停止」的确认侧实现：拒绝待确认请求并置取消标志。

        由 JogController.stop() 经 confirm_canceller 注入调用，是停止在
        确认桥一侧的唯一动作；不声称能停已发出的运动。
        """
        self.reply(False)
        self.cancel_event.set()

    def reset_cancel(self) -> None:
        self.cancel_event.clear()


def build_jog_controller(args, *, confirm, confirm_canceller=None) -> JogController | None:
    """按模式装配 JogController；仅连接模式返回 None（整页禁用）。

    Real 的串口/标定/账本来源与 closed_loop_station 的 Stage2 路径一致：
    显式 --serial-port、--stage2-calibration、--position-path，不扫口。
    Mock 用项目替身串口与独立账本，并以仓库自带 firmware/system_config/calibration/mm_per_px.json
    过运动关卡的标定检查（串口是替身，不产生真实运动）。
    """
    mode = jog_mode(args)
    if mode == "connect_only":
        return None
    output_root = Path(getattr(args, "output_root", Path("output/closed_loop"))) / "manual_jog"
    if mode == "mock":
        from demo.closed_loop_fixture import MockF103Serial, MockFrames
        scenario = getattr(args, "mock_scenario", "success")
        serial = MockF103Serial(MockFrames(scenario), scenario)
        position_path = output_root / "mock_position.json"
        position_path.parent.mkdir(parents=True, exist_ok=True)
        if load_position(position_path).xy() is None:
            set_zero(position_path, include_z=False)
        calibration = Path(__file__).resolve().parents[1] / "firmware" / "system_config" / "calibration" / "mm_per_px.json"
        return JogController(stage2_calibration=calibration, position_path=position_path,
            output_root=output_root / "runs", serial_timeout=float(getattr(args, "serial_timeout", 2.0)),
            serial_factory=serial.factory, confirm=confirm, confirm_canceller=confirm_canceller)
    return JogController(stage2_calibration=getattr(args, "stage2_calibration", None),
        position_path=getattr(args, "position_path", None) or DEFAULT_POSITION_PATH,
        output_root=output_root / "runs", serial_port=getattr(args, "serial_port", None),
        baudrate=int(getattr(args, "baudrate", 115200)),
        serial_timeout=float(getattr(args, "serial_timeout", 2.0)), confirm=confirm,
        confirm_canceller=confirm_canceller)
