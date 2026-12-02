"""Batch autofocus through the kiosk's normal, confirmed motion intents."""

from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction
from itertools import pairwise
from math import ceil, floor
from pathlib import Path
import secrets
import threading

from demo.autofocus import FocusConfig, run_focus
from demo.autofocus_recognition import run_recognition
from demo.dataset_acquisition import AcquisitionError, _gray_png, _number, _sdk_sample, prepare_exposure, write_photo
from demo.dataset_capture import ROLES, preview_gray
from demo.dataset_exposure import acquisition_config
from microcleaning.control_system.planning.stage2_axes import MAX_PULSE_STEPS
from microcleaning.control_system.planning.stage2_position import Z_MAX_STEPS, Z_MIN_STEPS


@dataclass(frozen=True)
class ViewTarget:
    id: str
    x_pulses: int
    y_pulses: int


@dataclass(frozen=True)
class Optics:
    pulses_per_mm: float
    mock_exposure: float | None
    mock_gain: int | None


def _targets(args, maximum):
    mode = args.keys() - {"group_id", "role"}
    if mode == {"targets"}:
        raw = args["targets"]
        if not isinstance(raw, list) or not 0 < len(raw) <= maximum:
            raise ValueError("视野数量超出对焦配置上限")
        fields = {"id", "x_pulses", "y_pulses"}
        targets = []
        for entry in raw:
            if not isinstance(entry, dict) or entry.keys() != fields:
                raise ValueError("视野须包含 id、x_pulses、y_pulses")
            if not isinstance(entry["id"], str) or not entry["id"].strip() or len(entry["id"]) > 64:
                raise ValueError("视野 ID 须为非空字符串（最多 64 字）")
            if type(entry["x_pulses"]) is not int or type(entry["y_pulses"]) is not int:
                raise ValueError("XY 目标必须为参考账本中的绝对整数脉冲坐标")
            targets.append(ViewTarget(**entry))
        if len({target.id for target in targets}) != len(targets):
            raise ValueError("视野 ID 不能重复")
        return targets
    if mode == {"grid"}:
        grid = args["grid"]
        if not isinstance(grid, dict) or grid.keys() != {"x_pulses", "y_pulses"}:
            raise ValueError("网格须包含 x_pulses、y_pulses 两个坐标数组")
        xs, ys = grid["x_pulses"], grid["y_pulses"]
        if (not isinstance(xs, list) or not isinstance(ys, list) or not 0 < len(xs) * len(ys) <= maximum
                or any(type(value) is not int for value in (*xs, *ys))
                or len(set(xs)) != len(xs) or len(set(ys)) != len(ys)):
            raise ValueError("网格轴须为无重复的整数脉冲坐标，视野数须在配置上限内")
        return [ViewTarget(f"r{row + 1}c{column + 1}", xs[column], y)
                for row, y in enumerate(ys)
                for column in (range(len(xs)) if row % 2 == 0 else reversed(range(len(xs))))]
    raise ValueError("请且仅提供 targets 或 grid")


def _xyz(position):
    values = tuple(position[axis] for axis in ("x_steps", "y_steps", "z_steps"))
    if not position["known"] or any(type(value) is not int for value in values):
        raise AcquisitionError("AUTOFOCUS_POSITION_REQUIRED", "请先确认 XY 与 Z 参考位置")
    return values


class BridgeFocusSource:
    """The shared autofocus recipe sees one coordinate and a grayscale frame."""

    def __init__(self, bridge, config, optics, generation, *, camera):
        self.bridge = bridge
        self.config = config
        self.optics = optics
        self.generation = generation
        self.camera = camera
        self.settings = None
        self._um_per_pulse = Fraction(1000) / Fraction(str(optics.pulses_per_mm))

    def alive(self):
        bridge = self.bridge
        return bridge._alive(self.generation) and bridge.controller.arm_mode == "session" and bridge.controller.armed

    def require_alive(self):
        if not self.alive():
            raise AcquisitionError("AUTOFOCUS_CANCELLED", "运行已停止或持续武装已解除")

    def _move(self, args, before, after):
        bridge = self.bridge
        with bridge.changed:
            self.require_alive()
            if bridge.worker_busy or _xyz(bridge.position_cache) != before:
                raise AcquisitionError("AUTOFOCUS_POSITION_CHANGED", "运动前位置账本已变化")
            sequence = bridge.ledger_sequence
            bridge.submit({"protocol": bridge.state["protocol"], "request_id": secrets.token_hex(16),
                           "intent": "jog", "args": args})
            bridge.changed.wait_for(lambda: not bridge.worker_busy)
            self.require_alive()
            if bridge.ledger_sequence != sequence + 1 or _xyz(bridge.position_cache) != after:
                raise AcquisitionError("AUTOFOCUS_MOVE_INCOMPLETE", "既有运动回执未确认请求位置")

    def move_xy(self, target):
        for index, coordinate in enumerate((target.x_pulses, target.y_pulses)):
            while True:
                with self.bridge.lock:
                    self.require_alive()
                    before = _xyz(self.bridge.position_cache)
                remaining = coordinate - before[index]
                if not remaining:
                    break
                sign = 1 if remaining > 0 else -1
                steps = min(abs(remaining), self.config.max_xy_step_pulses, MAX_PULSE_STEPS)
                after = list(before)
                after[index] += sign * steps
                self._move({"dx": sign if index == 0 else 0, "dy": sign if index == 1 else 0, "steps": steps},
                           before, tuple(after))

    def _pulse(self, z_um):
        return round(Fraction(str(z_um)) / self._um_per_pulse)

    def _um(self, pulses):
        return float(pulses * self._um_per_pulse)

    def position_um(self):
        with self.bridge.lock:
            self.require_alive()
            return self._um(_xyz(self.bridge.position_cache)[2])

    def quantize_um(self, z_um):
        return self._um(self._pulse(z_um))

    def quantize_within_um(self, z_um, lower_um, upper_um):
        low = ceil(Fraction(str(lower_um)) / self._um_per_pulse)
        high = floor(Fraction(str(upper_um)) / self._um_per_pulse)
        if low > high:
            raise AcquisitionError("AUTOFOCUS_Z_RESOLUTION", "对焦区间内没有可达的整数脉冲位置")
        return self._um(max(low, min(high, self._pulse(z_um))))

    def move_to(self, z_um):
        with self.bridge.lock:
            self.require_alive()
            before = _xyz(self.bridge.position_cache)
        target = self._pulse(z_um)
        step = target - before[2]
        if (not Z_MIN_STEPS <= target <= Z_MAX_STEPS or abs(step) > MAX_PULSE_STEPS
                or abs(step) * self._um_per_pulse > self.config.max_move_um):
            raise AcquisitionError("AUTOFOCUS_Z_LIMIT", "对焦请求超出 Z 行程或单步上限")
        if step:
            self._move({"direction": "UP" if step > 0 else "DOWN", "steps": abs(step)},
                       before, (*before[:2], target))
        return self._um(target)

    def check_window(self):
        center = self.position_um()
        half = self.config.search_half_window_um
        if not self._um(Z_MIN_STEPS) <= center - half <= center + half <= self._um(Z_MAX_STEPS):
            raise AcquisitionError("AUTOFOCUS_Z_WINDOW", "当前位置无法覆盖配置的对焦窗，请先粗定位")
        return center

    def prepare(self, directory, role):
        self.center_um = self.check_window()
        with self.bridge.lock:
            seed, sidecar = self.bridge._dataset_photo_context(role, scan=self.optics)
        if self.camera and sidecar["source"] != "camera":
            raise AcquisitionError("AUTOFOCUS_CAMERA_REQUIRED", "自动对焦需要真实相机帧，当前为替代画面")
        _, self.seed_gray, exposure = prepare_exposure(self.bridge, directory, seed, sidecar,
                                                        scan=self.optics, alive=self.alive)
        self.settings = exposure["settings"]
        return exposure

    def _settle(self, seconds):
        with self.bridge.changed:
            self.bridge.changed.wait_for(lambda: not self.alive(), timeout=seconds)
            self.require_alive()

    def capture_gray(self, settle_seconds):
        self._settle(settle_seconds)
        bridge = self.bridge
        if self.camera:
            frame, exposure, gain = _sdk_sample(bridge, self.config.frame_timeout_seconds)
            if (exposure, gain) != (self.settings["exposure_us"], self.settings["gain"]):
                raise AcquisitionError("AUTOFOCUS_SETTINGS_CHANGED", "相机曝光或增益与本视野锁定值不一致")
            gray = preview_gray(frame)
        else:
            import cv2

            peak = self.center_um + self.config.mock_peak_offset_um
            sigma = abs(self.position_um() - peak) / self.config.mock_blur_scale_um
            gray = cv2.GaussianBlur(self.seed_gray, (0, 0), sigma) if sigma else self.seed_gray
        self.require_alive()
        if (bridge._dataset_light_percent() != self.settings["light_percent"]
                or self.camera and not bridge.light_controller.snapshot()["available"]):
            raise AcquisitionError("AUTOFOCUS_SETTINGS_CHANGED", "照明断开或设定发生变化")
        return gray

    def save(self, directory, role):
        gray = self.capture_gray(self.config.settle_seconds)
        with self.bridge.lock:
            self.require_alive()
            _, sidecar = self.bridge._dataset_photo_context(role, scan=self.optics)
        if self.camera and sidecar["source"] != "camera":
            raise AcquisitionError("AUTOFOCUS_CAMERA_REQUIRED", "正式取样时真实相机不可用")
        sidecar.update(self.settings)
        sidecar["captured_at"] = datetime.now().astimezone().isoformat(timespec="milliseconds")
        path, _ = write_photo(self.bridge, directory, _gray_png(gray), gray, sidecar)
        return path, sidecar


def prepare_batch(bridge, args):
    role = args.get("role")
    if not isinstance(role, str) or role not in ROLES:
        raise ValueError("自动对焦正式图须选择已有工艺照片角色")
    config = FocusConfig.from_config(bridge._autofocus_config)
    targets = _targets(args, config.max_views)
    initial = _xyz(bridge.position_cache)
    route = [initial[:2], *((target.x_pulses, target.y_pulses) for target in targets)]
    if sum(abs(x - x0) + abs(y - y0) for (x0, y0), (x, y) in pairwise(route)) > config.max_xy_travel_pulses:
        raise AcquisitionError("AUTOFOCUS_XY_LIMIT", "目标路线超出整批 XY 脉冲预算")
    cfg = acquisition_config("dataset_focus_stack", bridge._dataset_focus_config)
    camera = bridge.mode == "real"
    pulses = _number(cfg, "z_pulses_per_mm" if camera else "mock_z_pulses_per_mm")
    optics = Optics(pulses, None if camera else _number(cfg, "mock_exposure_us"),
                    None if camera else _number(cfg, "mock_gain", zero=True))
    source = BridgeFocusSource(bridge, config, optics, bridge.generation, camera=camera)
    source.check_window()
    _, sidecar = bridge._dataset_photo_context(role, scan=optics)
    if camera and sidecar["source"] != "camera":
        raise AcquisitionError("AUTOFOCUS_CAMERA_REQUIRED", "自动对焦需要真实相机帧，当前为替代画面")
    return source, targets


def run_batch(bridge, directory, source, targets, role, batch_id):
    report = {"batch_id": batch_id, "group_id": directory.name, "photo_role": role,
              "source": "camera" if source.camera else "mock", "status": "running", "views": []}
    report_name = f"{batch_id}.json"
    progress = bridge.state["dataset"]["autofocus"].copy()

    def publish(code):
        keys = ("id", "status", "z_focus_um", "peak_score", "confidence", "reason", "photo", "recognition")
        summary = [{key: view.get(key) for key in keys} for view in report["views"]]
        with bridge.lock:
            progress.update(status=code, processed=len(report["views"]),
                            completed=sum(view["status"] == "focused" for view in report["views"]), views=summary,
                            reason=report.get("reason"))
            bridge.state["dataset"]["autofocus"] = progress.copy()
            bridge._publish()

    def persist():
        bridge.capture_store.dataset_diagnostic(directory, report_name, report)

    try:
        persist()
        for target in targets:
            view = {"id": target.id, "x_pulses": target.x_pulses, "y_pulses": target.y_pulses,
                    "status": "pending", "reason": None, "photo": None, "exposure": None,
                    "z_focus_um": None, "peak_score": None, "confidence": None}
            if report["status"] != "running" or not source.alive():
                view.update(status="not_run", reason="batch_stopped")
            else:
                try:
                    source.check_window()
                    source.move_xy(target)
                    source._settle(source.config.settle_seconds)
                    view["exposure"] = source.prepare(directory, role)
                    source.require_alive()
                    if view["exposure"]["status"] != "qualified":
                        view.update(status="exposure_failed", reason=view["exposure"]["reason"])
                    else:
                        focus = run_focus(source, source.config, cancelled=lambda: not source.alive())
                        view.update({key: focus[key] for key in ("status", "reason", "z_focus_um", "peak_score", "confidence")})
                        view["focus"] = focus
                        if focus["status"] == "focused":
                            # Retain the curve even if the subsequent formal capture fails.
                            index = len(report["views"]) + 1
                            bridge.capture_store.dataset_diagnostic(directory, f"{batch_id}-view-{index}.json", view)
                            photo, sidecar = source.save(directory, role)
                            view["photo"] = Path(photo).name
                            view.update(run_recognition(photo, sidecar, bridge._autofocus_recognizer))
                        elif focus["status"] in ("failed", "cancelled"):
                            report["status"] = focus["status"]
                except (OSError, ValueError, RuntimeError) as exc:
                    status = "failed" if source.alive() else "cancelled"
                    view.update(status=status, reason=getattr(exc, "code", str(exc)))
                    report["status"] = status
            report["views"].append(view)
            persist()
            publish("running")
        if report["status"] == "running":
            report["status"] = "complete" if source.alive() else "cancelled"
        persist()
    except (OSError, ValueError, RuntimeError) as exc:
        report.update(status="failed", reason=str(exc))
        try:
            persist()
        except OSError:
            pass
    finally:
        publish(report["status"] if report["status"] != "running" else "failed")


def start_autofocus(bridge, directory, args):
    source, targets = prepare_batch(bridge, args)
    batch_id = "autofocus-" + secrets.token_hex(12)
    bridge.state["dataset"]["autofocus"] = dict(batch_id=batch_id, status="running", total=len(targets),
                                             processed=0, completed=0)
    worker = threading.Thread(target=run_batch, args=(bridge, directory, source, targets, args["role"], batch_id),
                              name="dataset-autofocus", daemon=True)
    bridge._autofocus_thread = worker
    worker.start()
    bridge._publish()
    return batch_id
