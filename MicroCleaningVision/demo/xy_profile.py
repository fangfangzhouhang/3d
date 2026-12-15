"""Explicit, reversible activation of verified XY measurements.

The bridge supplies a live, PIN-unlocked wizard result. Never infer activation
from an imported batch, a hardware label alone or a measurement-history entry.
"""
import hashlib
import json
import re
import time

from demo import kiosk_evidence as evidence
from demo.capture_store import _write_json
from demo.xy_scale import validate_steps_per_mm
from microcleaning.control_system.planning.stage2_position import mark_unknown


def _key(value):
    if not isinstance(value, str) or not re.fullmatch("[a-f0-9]{24}", value):
        raise ValueError("标定版本编号无效")
    return value


def configuration_digest(bridge, cfg):
    # Include the actual camera keys read at startup, never a maintenance PIN.
    fields = ("scan", "xy_steps_per_mm", "camera", "camera_sdk_dir", "camera_exposure_us",
              "camera_gain", "serial_port", "z_soft_limit", "z_upper_limit_fitted", "z_lower_limit_fitted")
    values = {key: cfg.get(key) for key in fields}
    values.update(effective_scan=bridge._scan_config, effective_camera=bridge._camera_settings,
                  effective_port=bridge._serial_port, config_path=str(bridge.config_path.resolve()))
    return hashlib.sha256(json.dumps(values, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _configuration(bridge):
    from tools.kiosk.config import load_config
    cfg, _ = load_config(bridge.config_path)
    return configuration_digest(bridge, cfg)


def _check_directions(axes, config):
    # Canvas coordinates increase right/down. A stationary feature must drift
    # left/up as the viewport advances, regardless of motor wiring.
    for axis, default in (("x", 1), ("y", -1)):
        sign = config.get(axis + "_direction", default)
        observed = axes[axis]["direction"]
        if (type(sign) is not int or sign not in (-1, 1)
                or type(observed) is not int or observed != -sign):
            raise ValueError(axis.upper() + " 轴画面位移与扫描方向不符，请核对方向配置并重新标定")


def _record(bridge, entry):
    root = bridge.root
    if (entry["configuration"] != bridge.xy_startup_digest
            or entry["port"] != bridge._serial_port
            or entry["config"] != str(bridge.config_path.resolve())):
        raise ValueError("定位版本与当前设备配置不符")
    version = _key(entry["version"])
    folder = root / "calibration"
    capture = folder / "captures" / _key(entry["capture_id"])
    assets = entry["asset_hashes"]
    if (not isinstance(assets, dict) or capture.is_symlink()
            or not {"hardware.txt", "x-validation.json", "y-validation.json", "batch.json"} <= set(assets)
            or not any(name.endswith(".png") for name in assets)
            or {f.name for f in capture.iterdir()} != set(assets)):
        raise ValueError("原始采集文件不完整")
    for name, expected in assets.items():
        source = capture / name
        if source.is_symlink() or not source.is_file() or evidence.digest(source) != expected:
            raise ValueError("采集图像或独立复测文件发生了变化")
    hardware = (capture / "hardware.txt").read_text(encoding="utf8").strip()
    measured = evidence.summarize(folder / (version + ".xy-candidate.json"))
    if not hardware or hardware != entry["hardware"] or measured["source"] != "bench":
        raise ValueError("标定设备或量测来源不符")
    history = [r for r in evidence.approved(root) if r["version"] == version]
    if (len(history) != 1 or history[0]["hardware"] != hardware
            or measured["sha256"] != entry["sha256"] or history[0]["sha256"] != entry["sha256"]
            or history[0]["new"] != measured["axes"]):
        raise ValueError("候选、批准记录或量测文件发生变化")
    for axis in "xy":
        path = capture / (axis + "-validation.json")
        proof = json.loads(path.read_bytes())
        if (proof["source"] != "bench" or proof["result"] != entry["verification"][axis]
                or proof["focus_id"] != entry["focus_id"] or not proof["result"]):
            raise ValueError("标定独立复测记录不符")
    _check_directions(measured["axes"], bridge._scan_config)
    fields = {}
    for axis, data in measured["axes"].items():
        fields[axis + "_steps_per_mm"] = validate_steps_per_mm(data["steps_per_mm"])
        fields[axis + "_um_per_pixel"] = validate_steps_per_mm(data["um_per_pixel"])
    return dict(version=version, hardware=hardware, can_rollback=True, **fields)


def _path(bridge):
    return bridge.root / "calibration" / "positioning.json"


def _load(bridge):
    path = _path(bridge)
    if not path.is_file():
        return [], []
    events = json.loads(path.read_bytes())
    if not isinstance(events, list):
        raise ValueError("定位版本记录异常")
    stack = []
    for event in events:
        if event["action"] == "apply":
            stack.append(event)
        elif event["action"] == "rollback" and stack and stack[-1]["version"] == event["version"]:
            stack.pop()
        else:
            raise ValueError("定位版本链不连续")
    if stack and (stack[-1]["port"] != bridge._serial_port
                  or stack[-1]["config"] != str(bridge.config_path.resolve())
                  or stack[-1]["configuration"] != _configuration(bridge)):
        raise ValueError("标定关联的控制端口或配置已变化，请重新核实设备")
    return events, stack


def restore(bridge):
    bridge.xy_profile = None
    bridge.xy_profile_error = ""
    if bridge.mode == "real":
        try:
            _, stack = _load(bridge)
            if stack:
                bridge.xy_profile = _record(bridge, stack[-1])
        except (KeyError, IndexError, TypeError, ValueError, OSError, ArithmeticError) as exc:
            bridge.xy_profile_error = "定位标定记录损坏或设备配置不符，请核实后恢复记录，禁止武装"
            bridge.confirm.xy_scale_warning = bridge.xy_profile_error
            return
    sync_display(bridge)


def sync_display(bridge):
    bridge.confirm.xy_display_scale = bridge._xy_steps_per_mm()
    bridge.confirm.y_display_scale = bridge._y_steps_per_mm()


def change(bridge, action, args, error):
    if bridge.maintenance_until <= time.monotonic():
        raise error("MAINTENANCE_LOCKED", "维护授权已过期，请重新输入 PIN", 403)
    if (bridge.mode != "real" or bridge.worker_busy or bridge.adjust_sink or bridge.xy_profile_error
            or bridge.state["phase"] not in ("live", "idle") or bridge.state["treatment"]
            or bridge.state.get("panorama") or bridge.state.get("workflow") or bridge._unowned_z_busy):
        raise error("PROFILE_BLOCKED", "只允许在实机空闲且本轮任务已结束时切换标定")
    apply = action == "calibration.apply"
    keys = {"operator", "confirm", "version"} | ({"hardware"} if apply else set())
    operator = args.get("operator")
    if (set(args) != keys or args.get("confirm") is not True or not isinstance(operator, str)
            or not 1 <= len(operator.strip()) <= 64):
        raise error("PROFILE_CONFIRM", "请核对版本并填写确认人后明确确认")
    try:
        events, stack = _load(bridge)
        current = _record(bridge, stack[-1]) if stack else None
        if current != bridge.xy_profile:
            raise ValueError("当前定位版本已改变，请重新核实")
        version = _key(args["version"])
        event = dict(version=version, operator=operator.strip(), at=evidence.utc(),
                     previous=current["version"] if current else None)
        if apply:
            cal = bridge.state.get("calibration") or {}
            w, c = cal.get("wizard") or {}, cal.get("candidate") or {}
            batch = getattr(bridge, "_cal_batch", None)
            if (cal.get("status") != "approved" or w.get("status") != "verified"
                    or w.get("source") != "bench" or c.get("source") != "bench"
                    or c.get("version") != version or w.get("version") != version
                    or (cal.get("active") or {}).get("version") != version
                    or args["hardware"] != w.get("hardware") or args["hardware"] != c.get("hardware")
                    or not batch or batch.folder.name != c.get("capture_id")
                    or batch.camera is not bridge._camera_provider or batch.generation != bridge.generation
                    or current and (current["version"] == version or current["hardware"] != args["hardware"])):
                raise ValueError("仅能应用当前设备的实拍、双轴复测并人工确认的版本")
            if c["asset_hashes"] != batch.asset_hashes:
                raise ValueError("标定文件版本变化")
            event.update(action="apply", hardware=args["hardware"], sha256=c["sha256"],
                         asset_hashes=c["asset_hashes"], configuration=_configuration(bridge),
                         capture_id=c["capture_id"], verification=w["verification"], focus_id=batch.focus_id,
                         port=bridge._serial_port, config=str(bridge.config_path.resolve()))
            result = _record(bridge, event)
        else:
            if not current or current["version"] != version:
                raise ValueError("回退版本不匹配")
            if len(stack) > 1 and stack[-2]["configuration"] != _configuration(bridge):
                raise ValueError("上一版本配置与当前设备不符")
            event.update(action="rollback")
            result = _record(bridge, stack[-2]) if len(stack) > 1 else None
        if _configuration(bridge) != bridge.xy_startup_digest:
            raise ValueError("相机或运动配置已变化，请重新启动并核实配置")
        if bridge.maintenance_until <= time.monotonic():
            raise ValueError("授权已过期")
        # Retire coordinates before replacing the single atomic source of truth.
        bridge.sink.disarm("XY_CALIBRATION_CHANGED")
        mark_unknown(bridge.position_path, run_id=bridge.session, reason="XY_CALIBRATION_CHANGED")
        bridge._refresh_positions()
        _write_json(_path(bridge), events + [event])
    except (KeyError, IndexError, TypeError, ValueError, OSError, ArithmeticError) as exc:
        detail = str(exc) if isinstance(exc, ValueError) else ""
        if "画面位移" not in detail and "配置" not in detail:
            detail = "请核对设备、版本与复测文件"
        raise error("PROFILE_INVALID", "定位标定未切换，" + detail) from exc
    bridge.xy_profile = result
    sync_display(bridge)
    bridge._clear_calibration()
    bridge.state.pop("knob_jog", None)
    bridge._log(("已应用新标定" if apply else "已恢复上一定位配置") + "，请重新核实位置、归零并武装")
