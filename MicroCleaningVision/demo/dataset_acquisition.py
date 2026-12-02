"""Dataset-only exposure preparation and Z scan orchestration."""

import base64
from dataclasses import dataclass, replace
from datetime import datetime
from fractions import Fraction
from math import isfinite
import secrets
import threading

from demo.dataset_capture import PNG_PREFIX, laplacian_variance, preview_gray
from demo.dataset_exposure import ExposureDeviceError, ExposurePolicy, acquisition_config, brightness, tune_exposure
from microcleaning.control_system.planning.stage2_axes import MAX_PULSE_STEPS
from microcleaning.control_system.planning.stage2_position import Z_MAX_STEPS, Z_MIN_STEPS


SCAN_REPORT = "focus-scan.json"
BRIGHTNESS_FIELDS = ("mean_gray", "p95_gray", "saturation_ratio")
SETTINGS = ("light_percent", "exposure_us", "gain")


class AcquisitionError(ValueError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def _number(config, key, *, zero=False):
    value = config[key]
    if type(value) not in (int, float) or not isfinite(value) or (value < 0 if zero else value <= 0):
        raise AcquisitionError("FOCUS_CONFIG_INVALID", f"对焦扫描配置缺失或无效 · {key}")
    return value


@dataclass(frozen=True)
class FocusPlan:
    positions: range
    xy: tuple[int, int]
    center: int
    pulses_per_mm: float
    settle_seconds: float
    frame_timeout: float
    mock_exposure: float | None
    mock_gain: int | None


def focus_plan(config, mode, position):
    pulses_key = "z_pulses_per_mm" if mode == "real" else "mock_z_pulses_per_mm"
    pulses_per_mm = _number(config, pulses_key)
    step = Fraction(str(_number(config, "step_um")))
    half_range = Fraction(str(_number(config, "half_range_um")))
    intervals = half_range / step
    maximum = config["max_frames"]
    if type(maximum) is not int or intervals.denominator != 1 or not 3 <= 2 * intervals + 1 <= maximum:
        raise AcquisitionError("FOCUS_CONFIG_INVALID", "扫描半范围须为步长的整数倍，且总帧数在配置上限内")
    # Round once to an integral pulse: the entire series keeps the same actual step.
    stride = round(step * Fraction(str(pulses_per_mm)) / 1000)
    half_steps = int(intervals) * stride
    if stride < 1 or half_steps > MAX_PULSE_STEPS:
        raise AcquisitionError("FOCUS_CONFIG_INVALID", "扫描步长不足一脉冲，或首段超过固件步数上限")
    x, y, z = (position[key] for key in ("x_steps", "y_steps", "z_steps"))
    if not position["known"] or any(type(value) is not int for value in (x, y, z)):
        raise AcquisitionError("FOCUS_POSITION_REQUIRED", "请建立有效的 XY 与 Z 参考位置")
    if not Z_MIN_STEPS <= z - half_steps <= z + half_steps <= Z_MAX_STEPS:
        raise AcquisitionError("FOCUS_Z_RANGE", "扫描窗口超出 Z 行程，请先点动至允许的中心位置")
    mock_exposure, mock_gain = None, None
    if mode == "mock":
        mock_exposure, mock_gain = _number(config, "mock_exposure_us"), _number(config, "mock_gain", zero=True)
        if type(mock_gain) is not int:
            raise AcquisitionError("FOCUS_CONFIG_INVALID", "mock_gain 须为整数")
    return FocusPlan(range(z - half_steps, z + half_steps + 1, stride), (x, y), z, pulses_per_mm,
                     _number(config, "settle_seconds", zero=True), _number(config, "fresh_frame_timeout_seconds"),
                     mock_exposure, mock_gain)


def _gray_png(gray):
    import cv2

    ok, png = cv2.imencode(".png", gray)
    if not ok:
        raise ExposureDeviceError("灰度帧编码失败")
    return PNG_PREFIX + base64.b64encode(png).decode("ascii")


def _sdk_sample(bridge, timeout, settings=None):
    provider = bridge._camera_provider
    try:
        if settings is None:
            sample = provider.refresh_capture_frame(timeout=timeout)
        else:
            sample = provider.apply_capture_settings(*settings, timeout=timeout)
    except (AttributeError, RuntimeError, TimeoutError, OSError, ValueError) as exc:
        raise ExposureDeviceError("无法取得采用当前设置的新相机帧") from exc
    frame, _ = bridge._encode_frame(sample.frame)
    return frame, sample.exposure_us, sample.gain


def _with_camera_limits(policy, provider):
    if provider is None or not hasattr(provider, "capture_limits"):
        return policy
    limits = provider.capture_limits()
    if not limits:
        return policy
    return replace(policy,
                   exposure_min_us=max(policy.exposure_min_us, limits["exposure_us"][0]),
                   exposure_max_us=min(policy.exposure_max_us, limits["exposure_us"][1]),
                   gain_min=max(policy.gain_min, limits["gain"][0]),
                   gain_max=min(policy.gain_max, limits["gain"][1]))


def prepare_exposure(bridge, directory, frame, sidecar, *, scan=None, alive=lambda: True):
    """Tune from the current view; return the exact frame measured and its settings."""
    import numpy as np

    policy = ExposurePolicy.from_config(bridge._dataset_exposure_config)
    source = sidecar["source"]
    refresh = None
    if source == "camera":
        policy = _with_camera_limits(policy, bridge._camera_provider)
        refresh = getattr(bridge._camera_provider, "refresh_capture_frame", None)
    original = preview_gray(frame)
    selected = frame
    gray = original

    def sample():
        if not alive():
            raise ExposureDeviceError("采集已停止")
        return gray

    def apply(next_settings):
        nonlocal selected, gray, current
        if not alive():
            raise ExposureDeviceError("采集已停止")
        changed_light = next_settings["light_percent"] != current["light_percent"]
        if changed_light:
            if bridge.mode == "real" and source != "camera":
                raise ExposureDeviceError("相机替代帧无法用于实机自动调光")
            if not bridge.light_controller.set_percent(next_settings["light_percent"]):
                raise ExposureDeviceError("照明设置未发送成功")
        if source == "camera":
            camera_settings = None if changed_light else (next_settings["exposure_us"], next_settings["gain"])
            selected, exposure, gain = _sdk_sample(bridge, policy.fresh_frame_timeout_seconds, camera_settings)
            gray = preview_gray(selected)
            next_settings = {**next_settings, "exposure_us": exposure, "gain": gain}
        else:
            delta = (next_settings["light_percent"] - mock_reference) * policy.mock_gray_per_percent
            gray = np.clip(original.astype(np.float32) + delta, 0, 255).astype(np.uint8)
            selected = _gray_png(gray)
        current = next_settings.copy()
        return current

    with bridge._light_intent_lock:
        sidecar["light_percent"] = bridge._dataset_light_percent()
        current = {key: sidecar[key] for key in SETTINGS}
        mock_reference = current["light_percent"] or 0
        if scan is not None and bridge.mode == "mock":
            current.update(exposure_us=scan.mock_exposure, gain=scan.mock_gain)
        try:
            if not alive():
                raise ExposureDeviceError("采集已停止")
            if scan is not None and source == "camera":
                # Establish and verify a host setting before locking a real scan.
                setting = current["light_percent"]
                if setting is None or not bridge.light_controller.snapshot()["available"]:
                    setting = setting if setting is not None else policy.initial_light_percent
                    if not bridge.light_controller.set_percent(setting):
                        raise ExposureDeviceError("照明设置未发送成功")
                    current["light_percent"] = setting
            if refresh is not None:
                selected, exposure, gain = _sdk_sample(bridge, policy.fresh_frame_timeout_seconds)
                gray = preview_gray(selected)
                current.update(exposure_us=exposure, gain=gain)
            tuning = policy
            if scan is not None and bridge.mode == "mock":
                # The fixture simulates illumination only. Its camera settings are fixed.
                tuning = replace(policy, exposure_min_us=scan.mock_exposure, exposure_max_us=scan.mock_exposure,
                                 gain_min=scan.mock_gain, gain_max=scan.mock_gain)
            report = tune_exposure(tuning, current, sample, apply)
        except ExposureDeviceError as exc:
            report = {"status": "exposure_failed", "reason": "setting_failed", "detail": str(exc),
                      "settings": current, "frames": []}
    report["source"] = source
    sidecar["captured_at"] = datetime.now().astimezone().isoformat(timespec="milliseconds")
    with bridge.lock:
        bridge.state["dataset"]["exposure"] = report
        bridge._publish()
    bridge.capture_store.dataset_diagnostic(directory, sidecar["file"] + ".exposure.json", report)
    return selected, gray, report


def write_photo(bridge, directory, frame, gray, sidecar):
    sidecar["focus_score"] = laplacian_variance(gray)
    stats = brightness(gray)
    sidecar.update({key: stats[key] for key in BRIGHTNESS_FIELDS})
    destination = bridge.capture_store.save_dataset_photo(directory, frame, sidecar)
    photo = {key: sidecar[key] for key in ("file", "role", "focus_score")}
    photo["qualified"] = photo["focus_score"] >= bridge.state["dataset"]["focus_threshold"]
    with bridge.lock:
        bridge.state["dataset"]["last_photo"] = photo
        bridge._log(f"已保存采集图 · {sidecar['file']} · {sidecar['role']}")
    return destination, photo


def _scan_alive(bridge, generation):
    return bridge._alive(generation) and bridge.controller.arm_mode == "session" and bridge.controller.armed


def _scan_move(bridge, plan, target, generation):
    with bridge.changed:
        if not _scan_alive(bridge, generation):
            raise AcquisitionError("FOCUS_CANCELLED", "扫描已停止或解除武装")
        pulse = target - bridge.position_cache["z_steps"]
        before = bridge.ledger_sequence
        # Use the regular Z intent, including its existing per-move confirmation and step ceiling.
        bridge.submit({"protocol": bridge.state["protocol"], "request_id": secrets.token_hex(16), "intent": "jog",
                       "args": {"direction": "UP" if pulse > 0 else "DOWN", "steps": abs(pulse)}})
        bridge.changed.wait_for(lambda: not bridge.worker_busy)
        if not _scan_alive(bridge, generation):
            raise AcquisitionError("FOCUS_CANCELLED", "扫描已停止、拒绝移动或解除武装")
        position = bridge.position_cache
        if (bridge.ledger_sequence != before + 1 or not position["known"] or position["z_steps"] != target
                or (position["x_steps"], position["y_steps"]) != plan.xy):
            raise AcquisitionError("FOCUS_MOVE_INCOMPLETE", "运动账本未确认目标 Z 或固定 XY")


def run_scan(bridge, directory, plan, generation):
    with bridge.lock:
        status = bridge.state["dataset"]["scan"].copy()
    try:
        with bridge.lock:
            frame, sidecar = bridge._dataset_photo_context("focus_frame", scan=plan)
        if bridge.mode == "real" and sidecar["source"] != "camera":
            raise AcquisitionError("FOCUS_CAMERA_REQUIRED", "实机对焦扫描需要真实相机帧")
        frame, gray, report = prepare_exposure(bridge, directory, frame, sidecar, scan=plan,
                                               alive=lambda: _scan_alive(bridge, generation))
        if report["status"] != "qualified":
            raise AcquisitionError("EXPOSURE_FAILED", "自动调光未进入曝光合格带")
        locked = report["settings"]
        status.update(settings=locked, center_pulses=plan.center, z_pulses_per_mm=plan.pulses_per_mm)
        for target in plan.positions:
            _scan_move(bridge, plan, target, generation)
            bridge.closed.wait(plan.settle_seconds)
            with bridge.lock:
                if not _scan_alive(bridge, generation):
                    raise AcquisitionError("FOCUS_CANCELLED", "扫描已停止或解除武装")
                _, sidecar = bridge._dataset_photo_context("focus_frame", scan=plan)
            if bridge.mode == "real":
                frame, exposure, gain = _sdk_sample(bridge, plan.frame_timeout)
                if sidecar["source"] != "camera" or (exposure, gain) != (locked["exposure_us"], locked["gain"]):
                    raise AcquisitionError("FOCUS_SETTINGS_CHANGED", "失去真实相机帧或成像参数发生变化")
                gray = preview_gray(frame)
                sidecar["captured_at"] = datetime.now().astimezone().isoformat(timespec="milliseconds")
            with bridge.lock:
                if not _scan_alive(bridge, generation) or bridge._dataset_light_percent() != locked["light_percent"]:
                    raise AcquisitionError("FOCUS_CANCELLED", "扫描已停止或照明设定发生变化")
                if bridge.mode == "real" and not bridge.light_controller.snapshot()["available"]:
                    raise AcquisitionError("FOCUS_SETTINGS_CHANGED", "照明控制已断开，扫描停止")
            sidecar.update(locked)
            write_photo(bridge, directory, frame, gray, sidecar)
            status["captured"] += 1
            with bridge.lock:
                bridge.state["dataset"]["scan"] = status.copy()
                bridge._publish()
        status.update(status="complete", message="扫描完成，可关组归档")
    except (ExposureDeviceError, OSError, ValueError) as exc:
        reason = getattr(exc, "code", None)
        if not bridge._alive(generation) or reason == "FOCUS_CANCELLED":
            status.update(status="cancelled", message="扫描已停止，已拍文件仅留本机")
        elif reason == "EXPOSURE_FAILED":
            status.update(status="exposure_failed", message=str(exc))
        else:
            status.update(status="failed", message=str(exc))
    finally:
        if status["status"] == "running":
            status.update(status="failed", message="扫描异常结束，已拍文件仅留本机")
        try:
            bridge.capture_store.dataset_diagnostic(directory, SCAN_REPORT, status)
        except (OSError, ValueError):
            status.update(status="failed", message="扫描报告无法落盘，已拍文件仅留本机")
        with bridge.lock:
            bridge.state["dataset"]["scan"] = status
            bridge._publish()


def start_scan(bridge, directory, plan):
    bridge.state["dataset"]["scan"] = dict(status="running", captured=0, total=len(plan.positions),
                                          message="正在准备曝光与逐点扫描")
    worker = threading.Thread(target=run_scan, args=(bridge, directory, plan, bridge.generation),
                              name="dataset-focus-scan", daemon=True)
    bridge._dataset_scan_thread = worker
    worker.start()
    bridge._publish()
