"""Loopback-only Web Kiosk bridge v1. Transport uses the Python standard library.
Existing engine modules retain their existing NumPy/OpenCV dependencies.
Mock is the default. Real mode uses an explicitly configured serial port for jogs.
"""
from __future__ import annotations
import argparse
import base64
import copy
import hmac
import json
import logging
import math
import mimetypes
import os
import re
import secrets
import shutil
import threading
import time
from collections import OrderedDict
from contextlib import nullcontext
from hashlib import sha256
from datetime import datetime
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from demo.capture_store import CaptureStore
from demo import kiosk_evidence as evidence_store, kiosk_exit, xy_profile
from demo.dataset_capture import (PNG_PREFIX, ROLES, complete_group, focus_threshold,
                                  dataset_filename, laplacian_variance, new_group, preview_focus)
from demo.light_controller import LightController
from demo.z_soft_limit import ZSoftLimit
from demo.focus_run import FocusRun, active_focus, failure_message
from demo.focus_observation import FocusFrames, activity, low_confidence_message
from demo.run_package import DatasetError, RunPackageStore, export_image
from demo.workflow_archive import WorkflowArchive, scan_inventory
from tools.kiosk.config import load_config
from tools.kiosk.local_volume import require_local_volume

VERSION = "mcv-web-v1"
GUIDE_TOPICS = frozenset(("1", "2", "3", "4", "5", "6", "xy"))
TREATMENT_VERSION = "mcv-treatment-v1"
PROJECT = Path(__file__).resolve().parents[1]
WEBROOT = PROJECT / "webui"
DEFAULT_CONFIG = PROJECT / "tools" / "kiosk" / "kiosk.json"
DEFAULT_RUN_ARCHIVE_DIR = r"D:\ArkData\大创\实测数据"
PASS_RATE = 90  # Percent, compared with the unrounded per-target rate.
SPRAY_COVERAGE_RADIUS_MM = 1.2  # Mock nominal footprint; replace after physical measurement.
# Script areas only: no measured pixels or physical removal evidence.
MOCK_AREA_BEFORE = {"T1": 120, "T2": 86, "T3": 210, "T5": 64, "T6": 150}
MOCK_AREA_AFTER = ({"T2": 3, "T3": 122, "T6": 98}, {"T3": 8})
# Delta 8: deterministic Mock-only nozzle and spray model. These values never
# enter a pump/controller API and are not measured positioning/cleaning data.
MOCK_TARGET_INITIAL_OFFSETS_MM = {"T3": (.45, -.30), "T6": (-.38, .22)}
MOCK_SPRAY_REDUCTION_BANDS = ((.1, .70), (.3, .40), (math.inf, .10))
TARGET_HISTORY_SOURCES = ("脚本轮次", "处理台点喷", "单目标复检")


def _area_verdict(area_before, area_after):
    """Keep full percent precision for decisions/means; round only for display."""
    rate = (1 - area_after / area_before) * 100
    return dict(rate=rate, rate_display=int(rate + .5), area_before=area_before,
        area_after=area_after, passed=rate >= PASS_RATE)


def _target_history_entry(target, round_number, area_after, source, *, kind=None, **metadata):
    before = target["area_before"]
    geometry = bool(target.get("shape") or all(key in target for key in ("cx", "cy", "r")))
    return dict(round=round_number, source=source, kind=kind or source,
        **_area_verdict(before, area_after), area_unit="mm2" if geometry else "mock_script_area",
        area_evidence="Mock 全景几何面积，非实测标定" if geometry else "Mock 历史脚本面积，非物理 mm²",
        evidence="synthetic_ui_scenario", physical_effect_verified=False, **metadata)


def normalize_target_history(record):
    """Return a read-only archive copy with a compatible per-target history.

    Old reports have only immutable rounds/verdicts. Reconstruct script entries
    from those observations, without inventing manual operations or changing a
    round/summary. This function does not restore any controller/position state.
    """
    result = copy.deepcopy(record)
    for target in result.get("targets", []):
        if not target.get("history"):
            rows = [dict(row, round=round_record["round"])
                for round_record in result.get("rounds", [])
                for row in round_record.get("per_target", []) if row.get("id") == target.get("id")]
            if not rows:
                rows = list(target.get("verdicts", []))
            if "area_before" not in target and rows:
                target["area_before"] = rows[0]["area_before"]
            initial = _target_history_entry(target, 0, target["area_before"], "脚本轮次", kind="initial")
            initial["sequence"] = 0
            history = [initial]
            for row in rows:
                entry = _target_history_entry(target, row["round"], row["area_after"], "脚本轮次",
                    kind="script_round")
                entry["sequence"] = len(history)
                history.append(entry)
            target["history"] = history
        target["latest"] = copy.deepcopy(target["history"][-1])
    if isinstance(result.get("report"), dict):
        result["report"] = normalize_target_history(result["report"])
    return result

def _position_with_z(position):
    """Old Mock archives omit Z; a missing reference is still unknown."""
    return {"z_steps": None, **position} if isinstance(position, dict) else position


class IntentError(ValueError):
    def __init__(self, code, message, status=409):
        self.code, self.status = code, status
        super().__init__(message)


class EmptyTargetProvider:
    def detect(self, panorama, manifest):
        return []


from demo.calibration_wizard import CalibrationWizard


class Bridge(CalibrationWizard):
    _wizard_error = IntentError

    def __init__(self, output_root, *, mode="mock", timeout=20, tick=.45,
                 config_path=None, control_path=None, serial_port=None, arm_clock=None,
                 light_serial_factory=None, target_provider=None):
        if mode not in ("mock", "real"):
            raise IntentError("MODE_NOT_ALLOWED", "仅支持 Mock 和显式配置串口的 Real 点动", 403)
        # Validate the volume before resolve, directory creation or any board polling.
        try:
            require_local_volume(output_root)
        except ValueError as exc:
            raise IntentError("LOCAL_OUTPUT_REQUIRED", str(exc), 400) from exc
        self.config_path = Path(config_path or DEFAULT_CONFIG)
        real_config = None
        if mode == "real":
            from microcleaning.control_system.serial.serial_port import available_ports_message

            real_config = load_config(self.config_path)
            if serial_port is None:
                serial_port = real_config[0].get("serial_port")
            if not isinstance(serial_port, str) or not serial_port.strip():
                raise IntentError("MODE_NOT_ALLOWED",
                    "Real 点动缺少串口号。请通过 --serial-port 或 kiosk 配置的 serial_port 显式指定端口。"
                    f"{available_ports_message()}", 403)
            serial_port = serial_port.strip()
        from demo.jog_panel import JogConfirmBridge, ControllerJogSink
        from demo.autofocus import FocusConfig
        from demo.manual_jog import JogController
        from demo.closed_loop_fixture import MockF103Serial, MockFrames
        from demo.image_ops import FrozenSegmenter
        from microcleaning.control_system.planning.stage2_position import mark_unknown
        self.root = Path(output_root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        # Edge kiosk sessions are private. Keep display choices outside run
        # records and device configuration, with no user or machine details.
        self._guide_lock = threading.Lock()
        self._guide_path = self.root / "hidden-guides.json"
        try:
            choices = json.loads(self._guide_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            choices = {}
        self._hidden_guides = frozenset(topic for topic in GUIDE_TOPICS
                                        if isinstance(choices, dict) and choices.get(topic) is True)
        self.dataset = RunPackageStore(os.environ.get("MCV_DATA_DIR") or PROJECT / "data")
        self.dataset_sources = {}
        self.session = secrets.token_hex(12)
        self.token = secrets.token_urlsafe(32)
        self.lock = threading.RLock()
        self.changed = threading.Condition(self.lock)
        self.closed = threading.Event()
        self.timeout, self.tick = timeout, tick
        self._arm_clock = arm_clock or time.monotonic
        self._last_arm_idle_remaining = None
        self.mode = mode
        self.motor_power = None
        self._power_identity = None
        self._lost_reference = False
        self._unowned_z_busy = False
        self._lost_to_motion = False
        self._awaiting_motion = False
        self._awaiting_z = False
        self.target_provider = target_provider if target_provider is not None else EmptyTargetProvider()
        self._focus_config = FocusConfig.from_config({"search_mode": "robust"})
        self.confirm = JogConfirmBridge(timeout=timeout)
        self.frames = MockFrames("success")
        self.segmenter = FrozenSegmenter(use_tuned_policy=False)
        saved = None
        if mode == "mock":
            self.serial = MockF103Serial(self.frames)
            self.position_path = self.root / "jog_position.json"
            serial_factory = self.serial.factory
            confirm_motion = self.confirm.ask
            try:
                candidate = json.loads((self.root / "session_state.json").read_text(encoding="utf-8"))
                if candidate.get("schema") == "mcv-web-session-v2" and candidate.get("mode") == "mock":
                    saved = candidate
            except (OSError, ValueError, AttributeError):
                pass
        else:
            from microcleaning.control_system.serial.serial_port import open_serial_port

            self.serial = None
            self.position_path = self.root / "real_jog_position.json"
            serial_factory = partial(open_serial_port, serial_port, 115200, 2.0)

            def confirm_motion(request, plan):
                return self.confirm._ask("motion", [
                    f"实机点动 · {serial_port} · 确认后将驱动真实载物台。",
                    *self.confirm.motion_lines(request, plan),
                ])
        # Restore only completed Mock pulse accounting, never an arm/confirmation
        # or physical reference. A torn pair of archive/ledger files is unknown.
        from microcleaning.control_system.planning.stage2_position import load_position
        if (not saved or not saved.get("manual_contexts")
                or load_position(self.position_path).to_dict() != _position_with_z(saved.get("position"))):
            mark_unknown(self.position_path, run_id=self.session, reason="Web bridge restarted; establish a new human reference")
        self.z_soft_limit = (ZSoftLimit.from_config(real_config[0], lambda: (self._z_limits or {}).get("up"))
                             if real_config else None)
        self.controller = JogController(
            stage2_calibration=PROJECT / "firmware" / "system_config" / "calibration" / "mm_per_px.json",
            position_path=self.position_path, output_root=self.root / "jog",
            serial_port=serial_port if mode == "real" else None,
            serial_factory=serial_factory, confirm=partial(self._confirm_jog_motion, confirm_motion),
            confirm_canceller=self.confirm.cancel_all, arm_clock=self._arm_clock,
            on_session_disarm=self._session_disarmed, on_knob_motion_start=self._prepare_jog_motion,
            z_soft_limit=self.z_soft_limit,
            motor_power_guard=self._observe_power if self.mode == "real" else None)
        self.sink = ControllerJogSink(self.controller)
        self._serial_factory = serial_factory
        self._jog_confirm = confirm_motion
        self.adjust_sink = None
        self.adjust_controller = None
        self.adjust_position_path = self.root / "adjustment_position.json"
        self.adjust_moves = []
        self.position_cache = self.sink.position().to_dict()
        self.adjust_position_cache = None
        self.generation = 0
        self.worker = None
        self.worker_busy = False
        self.seen = OrderedDict()
        self._camera_capture_lock = threading.Lock()
        self._dataset_intent_lock = threading.Lock()
        self._light_intent_lock = threading.Lock()
        self.instances = {}
        self.pin_attempts = []
        self.maintenance_until = 0
        self._cal_focus_in_progress = False
        self.control_path = Path(control_path).resolve() if control_path else None
        cfg, pin_warning = real_config if real_config is not None else load_config(self.config_path)
        self.pin = cfg["pin"]
        self._save_focus_stack = cfg.get("focus_save_stack") is True
        self._top_xy_steps_per_mm = cfg.get("xy_steps_per_mm")
        self._scan_config = cfg.get("scan", {})
        try:
            self.confirm.xy_display_scale = self._xy_steps_per_mm(strict=True)
        except (TypeError, ValueError) as exc:
            self.confirm.xy_scale_warning = f"XY 配置无效，毫米估算退回名义值（{exc}）"
        self._serial_port = serial_port if mode == "real" else None
        self.z_upper_limit_fitted = cfg.get("z_upper_limit_fitted") is True
        self.z_lower_limit_fitted = cfg.get("z_lower_limit_fitted") is True
        self._z_limits = self._build_z_limits()
        self._z_polling = False
        self._camera_provider = None
        self._camera_publisher = None
        self._preview_deadline = None
        self._camera_settings = dict(sdk_dir=cfg.get("camera_sdk_dir"),
            exposure_us=cfg.get("camera_exposure_us", 20000), gain=cfg.get("camera_gain"))
        try:
            self.xy_startup_digest = xy_profile.configuration_digest(self, cfg)
        except (ValueError, TypeError, OSError):
            # Invalid configs can still open maintenance, but cannot activate a profile.
            self.xy_startup_digest = None
        xy_profile.restore(self)
        self.state = dict(protocol=VERSION, session=self.session, revision=0, mode=mode,
            phase="idle", step=-1, camera=False, pump=False, stopped=False,
            selected=None, targets=[], report=None, confirmation=None, frame=None,
            focus=None, preview_light=True, logs=[], error=None, adjustment=None, treatment=None,
            adjustment_history=[], panorama=None, current_round=0, rounds=[], recheck=None,
            evidence="mock" if mode == "real" else "synthetic_ui_scenario", physical_effect_verified=False)
        self.state["dataset"] = dict(group=None, last_photo=None,
                                     focus_threshold=focus_threshold(cfg.get("dataset_focus_threshold")))
        self.state["scan"] = None
        self.state["target_focus"] = None
        self.state["scan_focus"] = None
        self.state["workflow"] = None
        light_port = cfg.get("light_port", "COM21")
        if mode == "real" and isinstance(light_port, str):
            windows_prefix = chr(92) * 2 + "." + chr(92)
            normalize = lambda port: port.strip().upper().removeprefix(windows_prefix)
            if normalize(light_port) == normalize(serial_port):
                logging.getLogger(__name__).warning("照明接口和位移台接口配置相同，照明已禁用")
                light_port = None
        self.light_controller = LightController(light_port, cfg.get("light_baud", 38400),
            cfg.get("light_default_percent", 50), mock=mode == "mock",
            serial_factory=light_serial_factory, on_change=self._publish)
        default_capture_dir = self.root / ("camera-captures" if mode == "real" else "mock-camera-captures")
        capture_paths = {}
        for key in ("capture_dir", "archive_dir"):
            value = cfg.get(key)
            candidate = Path(value) if isinstance(value, str) and value.strip() and "\0" not in value else None
            capture_paths[key] = candidate if candidate is not None and candidate.is_absolute() else None
            if value is not None and capture_paths[key] is None:
                self._log(f"存证配置 {key} 不是有效绝对路径，已忽略")
        # Mock sessions never mount a configured production library or resume its queue.
        if mode == "mock":
            capture_paths = {"capture_dir": None, "archive_dir": None}
        self.capture_store = CaptureStore(default_capture_dir, **capture_paths,
            on_change=self._publish, export=export_image)
        archive_setting = "run_archive_dir" if mode == "real" else "mock_run_archive_dir"
        default_destination = DEFAULT_RUN_ARCHIVE_DIR if mode == "real" else None
        path_value = cfg.get(archive_setting, default_destination)
        destination = (Path(path_value) if isinstance(path_value, str)
                       and path_value.strip() and "\0" not in path_value else None)
        if destination is not None and not destination.is_absolute():
            destination = None
        if path_value is not None and destination is None:
            self._log("报告共享目录不是有效绝对路径；报告会保留在本机待同步")
        self.workflow_archive = WorkflowArchive(self.root / "workflow-runs", destination,
                                                on_change=self._workflow_archive_changed)
        self._dataset_directory = None
        self._dataset_recovery_failed = False
        try:
            self._dataset_directory, self.state["dataset"]["group"] = self.capture_store.recover_open_dataset()
        except (OSError, ValueError):
            self._dataset_recovery_failed = True
            self._log("无法读取本机采集会话 · 请检查采集目录后重启桥")
        self.manual_contexts = {}
        self.manual_seen = OrderedDict()
        self.ledger_sequence = 0
        if saved:
            self.dataset_sources = copy.deepcopy(saved.get("dataset_sources", {}))
            for key in ("targets", "rounds", "recheck", "report", "phase", "panorama", "selected", "current_round", "camera", "adjustment_history", "adjustment"):
                if key in saved:
                    self.state[key] = copy.deepcopy(saved[key])
            # Older Mock archives omitted the UI step and encoded no scan as {}.
            legacy_steps = {"review": 2, "recheck_decision": 6, "done": 7}
            self.state["step"] = saved.get("step", legacy_steps.get(self.state["phase"], -1))
            if self.state["panorama"] == {}:
                self.state["panorama"] = None
            self.manual_contexts = copy.deepcopy(saved.get("manual_contexts", {}))
            self.state["treatment"] = copy.deepcopy(saved.get("treatment"))
            self.ledger_sequence = saved.get("ledger_sequence", 0)
            if self.state["adjustment"] is not None:
                self.adjust_controller = JogController(
                    stage2_calibration=PROJECT / "firmware" / "system_config" / "calibration" / "mm_per_px.json",
                    position_path=self.adjust_position_path, output_root=self.root / "adjustment_jog",
                    serial_factory=self.serial.factory, confirm=self.confirm.ask, confirm_canceller=self.confirm.cancel_all,
                    arm_clock=self._arm_clock, on_session_disarm=self._session_disarmed)
                self.adjust_sink = ControllerJogSink(self.adjust_controller)
                self.adjust_position_cache = self.adjust_sink.position().to_dict()
                from demo.jog_panel import JogIntent
                self.adjust_moves = [JogIntent(row["dx"], row["dy"], row["steps"],
                    axis_steps=tuple(row["axis_steps"]) if row["axis_steps"] is not None else None)
                    for row in saved.get("adjust_moves", [])]
                adjustment = self.state["adjustment"]
                adjustment["base_position"] = _position_with_z(adjustment["base_position"])
                if self.adjust_position_cache != _position_with_z(saved.get("adjust_position")):
                    self.state["adjustment"]["invalidated"] = True
            if self.state["panorama"]:
                panorama = self.state["panorama"]
                if panorama.get("evidence") == "mock_scan" and panorama.get("artifact_id"):
                    panorama["frame"] = self._scan_frame_url(panorama["artifact_id"])
                else:
                    panorama["frame"] = self._panorama_frame("MOCK · 恢复已保存状态")
                self.state["frame"] = panorama["frame"]
            if saved.get("phase") == "scanning" and saved.get("workflow"):
                # A previous process was interrupted before it published a scan.
                self.state.update(phase="live", step=1, panorama=None, frame=None, targets=[],
                    error="上次扫描中断，请核对位置后重新扫描",
                    scan=dict(status="failed", failed_run_id=saved["workflow"]["run_id"]))
                self.dataset_sources = {}
            elif (saved.get("scan") or {}).get("status") == "failed":
                self.state.update(phase="live", step=1, scan=saved["scan"], panorama=None, frame=None,
                                  error=saved["scan"].get("failure_message", "上次扫描失败，请重新扫描"))
            elif saved.get("workflow") and saved.get("scan"):
                w, scan = saved["workflow"], saved["scan"]
                run = w.get("run_id")
                if (not isinstance(run, str) or not re.fullmatch(r"[a-f0-9]{24}", run)
                        or run != scan.get("artifact_id")
                        or self.state["panorama"] and self.state["panorama"].get("artifact_id") != run):
                    self.state.update(phase="live", step=1, panorama=None, frame=None, targets=[], selected=None,
                                      scan=dict(status="failed"), error="扫描记录与本轮不一致，请重新扫描")
                    self.dataset_sources = {}
                else:
                    self.state.update(workflow=w, scan=scan)
                    self._restore_workflow_report(w)
        if mode == "mock":
            self._log("Web Kiosk 已启动 · Mock · 未连接真实设备")
        else:
            # Restore diagnostic information only. No camera, position or session is resumed.
            try:
                notice = json.loads((self.root / "real_scan_notice.json").read_bytes())
                if notice.get("status") == "failed":
                    self.state.update(error=notice["failure_message"], scan=notice)
                elif notice.get("status") == "history":
                    w = notice["workflow"]
                    run = w["run_id"]
                    if not re.fullmatch(r"[a-f0-9]{24}", run) or run != notice["scan"]["artifact_id"]:
                        raise ValueError("invalid previous run")
                    self._restore_workflow_report(w, history_only=True)
                    self.state.update(phase="done", step=7, workflow=w, scan=notice["scan"],
                                      targets=notice["targets"], selected=notice.get("selected"),
                                      error=notice.get("error"), camera=False, panorama=None)
            except FileNotFoundError:
                pass
            except (OSError, ValueError, AttributeError, KeyError):
                self._log("上次扫描状态无法读取，请检查存储")
            self._log(f"Web Kiosk 已启动 · Real 点动 · {serial_port} · 等待归零、武装和确认")
        previous = self.state.get("workflow")
        if previous:
            self.state["scan_focus"] = copy.deepcopy(previous.get("scan_focus"))
            previous.setdefault("visits", [])
            previous.setdefault("decisions", [])
            if mode == "mock" and previous.get("adaptive"):
                self._focus_config = FocusConfig.from_config({"search_mode": "adaptive"})
            for item in self.state["targets"]:
                focus = item.get("focus") or {}
                if focus.get("status") in ("positioning", "focusing"):
                    focus.update(status="cancelled", message="上次对焦中断，请重新采集")
                    item["Z_focus"] = None
        if pin_warning:
            logging.getLogger(__name__).warning(pin_warning)
            self._log("警告：未配置有效的本机维护 PIN，维护解锁已禁用")
        if self.mode == "real" or self._z_limits_enabled():
            self.refresh_z_limits()
        self.poller = threading.Thread(target=self._poll, name="web-state", daemon=True)
        self.poller.start()

    def _restore_workflow_report(self, workflow, *, history_only=False):
        key = workflow.get("recovery_id") or workflow["run_id"]
        report, saved = self.workflow_archive.verified_report(key)
        if report:
            workflow.update(stage="done", report=report, error=None)
            # Power may have failed after committing the report but before
            # replacing the earlier session snapshot.
            self._restore_verified_visits(workflow, saved)
        elif history_only or workflow["stage"] in ("simulating", "reporting", "done"):
            workflow.update(stage="report_failed", report=None,
                            error="运行中断或本机报告校验失败。可保存已有记录或重新开始。")
            if self.workflow_archive.status(key):
                # Never change or overwrite an existing, damaged report bundle.
                workflow["recovery_id"] = secrets.token_hex(12)
        if history_only:
            workflow["history_only"] = True

    @staticmethod
    def _restore_verified_visits(workflow, report):
        recheck = report.get("recheck") or {}
        if "visits" in recheck:
            workflow.update(visits=recheck["visits"], decisions=recheck["decisions"],
                            warnings=report.get("warnings", []))

    def _log(self, message, *, operator_message=None, knob_jog=None):
        self.state["logs"].append(dict(id=secrets.token_hex(4), time=time.time(), message=message))
        if operator_message is not None:
            self.state["logs"][-1]["operator_message"] = operator_message
        if knob_jog is not None:
            self.state["logs"][-1]["knob_jog"] = knob_jog
        self.state["logs"] = self.state["logs"][-100:]
        self._publish()

    def _publish(self):
        with self.changed:
            self.state["revision"] += 1
            self.changed.notify_all()

    def _session_disarmed(self, reason):
        with self.lock:
            self._log("持续武装已解除：" + reason)

    def _workflow_arm_context(self, *, preparing=False):
        """Validate the live bridge and reference, never a client-supplied run."""
        s, w = self.state, self.state.get("workflow")
        p = self.adjust_position_cache if self.adjust_sink else self.position_cache
        if (s["stopped"] or not p or not p.get("known") or not p.get("reference_epoch")
                or s.get("treatment") and not self.adjust_sink):
            return False
        if w is None:
            return bool(preparing and not self.adjust_sink and s["phase"] == "live" and s["camera"])
        return (w.get("stage") == "ready" and isinstance(w.get("visits"), list)
                and w.get("session") == self.session and not w.get("history_only")
                and w.get("reference_epoch") == p["reference_epoch"])

    def _check_arm_session(self, *, refresh_positions=False):
        """Run at request/state boundaries, using the published cache while busy."""
        controller = self.adjust_controller or self.controller
        if controller.arm_mode != "session":
            return
        if refresh_positions and not self.worker_busy:
            self._refresh_positions()
        controller.expire_arm_session()
        if controller.arm_mode == "session":
            position = self.adjust_position_cache if self.adjust_sink else self.position_cache
            if self.state["stopped"]:
                controller.disarm("STOPPED")
            elif not position["known"]:
                controller.disarm("POSITION_UNKNOWN")

    def _save_session(self):
        """Persist current target history separately from generated reports.

        Report files and their round summaries remain immutable. The session
        archive holds the live target ledger after a report has been generated.
        No position/arming/token data is restored from this file.
        """
        if self.mode == "real":
            from demo.capture_store import _write_json
            if self.state.get("workflow") and (self.state.get("scan") or {}).get("artifact_id"):
                _write_json(self.root / "real_scan_notice.json", dict(status="history",
                    **{k: self.state[k] for k in ("workflow", "scan", "targets", "selected", "phase", "error")}))
            return
        if self.state.get("treatment"):
            self.manual_contexts[self.state["treatment"].get("target_id") or "@platform"] = copy.deepcopy(self.state["treatment"])
        archive = dict(schema="mcv-web-session-v2", protocol=VERSION, mode="mock",
            targets=copy.deepcopy(self.state["targets"]), rounds=copy.deepcopy(self.state["rounds"]),
            recheck=copy.deepcopy(self.state["recheck"]), report=copy.deepcopy(self.state["report"]),
            phase=self.state["phase"], step=self.state["step"], selected=self.state["selected"], current_round=self.state["current_round"],
            camera=self.state["camera"], adjustment_history=copy.deepcopy(self.state["adjustment_history"]),
            adjustment=copy.deepcopy(self.state["adjustment"]), adjust_position=copy.deepcopy(self.adjust_position_cache),
            adjust_moves=[dict(dx=move.dx, dy=move.dy, steps=move.steps, axis_steps=move.axis_steps) for move in self.adjust_moves],
            treatment=copy.deepcopy(self.state["treatment"]), manual_contexts=copy.deepcopy(self.manual_contexts),
            position=copy.deepcopy(self.position_cache), ledger_sequence=self.ledger_sequence,
            evidence="synthetic_ui_scenario", physical_effect_verified=False,
            panorama=({key: value for key, value in self.state["panorama"].items() if key != "frame"}
                      if self.state["panorama"] else None),
            dataset_sources=copy.deepcopy(self.dataset_sources))
        if self.state["workflow"] is not None:
            archive.update(workflow=self.state["workflow"], scan=self.state["scan"])
        elif (self.state["scan"] or {}).get("status") == "failed":
            archive.update(scan=self.state["scan"], panorama=None)
        destination = self.root / "session_state.json"
        temporary = destination.with_name(".session_state." + secrets.token_hex(8) + ".tmp")
        try:
            with temporary.open("w", encoding="utf-8") as handle:
                json.dump(archive, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)

    def load_report(self, path):
        """Read a local Mock report/session archive; never resume device state."""
        with self.lock:
            destination = Path(path)
            if not destination.is_absolute():
                destination = self.root / destination
            destination = destination.resolve()
            if (not destination.is_relative_to(self.root) or not destination.is_file()
                    or not (destination.name == "session_state.json"
                        or destination.name.startswith("report_") and destination.suffix == ".json")):
                raise IntentError("ARCHIVE_DENIED", "只能读取本次输出目录内已保存的 Mock 归档", 403)
            try:
                record = json.loads(destination.read_text(encoding="utf-8"))
                if (not isinstance(record, dict) or record.get("protocol") != VERSION
                        or record.get("mode") != "mock" or not isinstance(record.get("targets"), list)):
                    raise ValueError("not a Mock archive")
                normalized = normalize_target_history(record)
                for target in normalized["targets"]:
                    if not isinstance(target.get("id"), str) or not target["id"]:
                        raise ValueError("invalid target id")
                    for entry in target["history"]:
                        before, after = entry["area_before"], entry["area_after"]
                        if (any(isinstance(v, bool) or not isinstance(v, (int, float))
                                or not math.isfinite(v) for v in (before, after))
                                or before <= 0 or after < 0 or entry["source"] not in TARGET_HISTORY_SOURCES):
                            raise ValueError("invalid history")
                return normalized
            except (ValueError, TypeError, KeyError, AttributeError, IndexError, ZeroDivisionError, OverflowError) as exc:
                raise IntentError("INVALID_ARCHIVE", "Mock 归档格式或逐目标历史无效", 400) from exc

    @staticmethod
    def _initial_history(target):
        entry = _target_history_entry(target, 0, target["area_before"], "脚本轮次", kind="initial", sequence=0)
        target["history"] = [entry]
        target["latest"] = copy.deepcopy(entry)

    def _append_history(self, target, area_after, source, *, kind=None, **metadata):
        if not target.get("history"):
            self._initial_history(target)
        entry = _target_history_entry(target, self.state["current_round"], area_after, source,
            kind=kind, sequence=len(target["history"]), time=time.time(), **metadata)
        target["history"].append(entry)
        target["latest"] = copy.deepcopy(entry)
        return entry

    def _treatment_target(self, args):
        if set(args) != {"id"} or not isinstance(args.get("id"), str) or not args["id"]:
            raise IntentError("INVALID_ARGS", "需要且仅接受目标编号 id", 400)
        target = next((t for t in self.state["targets"] if t["id"] == args["id"]), None)
        if target is None:
            raise IntentError("TARGET_UNKNOWN", "目标不存在", 400)
        return target

    def _refresh_treatment(self, treatment=None):
        treatment = treatment if treatment is not None else self.state["treatment"]
        if treatment is None:
            return
        base = treatment["base_position"]
        position = self.adjust_position_cache if self.adjust_sink else self.position_cache
        # JogController owns the sole displacement ledger. The panorama uses
        # Y down while JogIntent uses Y up; convert only the presentation delta.
        valid = bool(base.get("known") and position.get("known")
            and base.get("reference_epoch") == position.get("reference_epoch"))
        invalidated = bool(base.get("known") and not valid)
        xy_steps_per_mm = self._xy_steps_per_mm()
        ledger = {axis: (position[axis + "_steps"] - base[axis + "_steps"]) / xy_steps_per_mm if valid else 0
            for axis in ("x", "y")}
        delta = dict(x=ledger["x"], y=-ledger["y"])
        offset, reference = treatment["initial_offset_mm"], treatment["reference_mm"]
        nozzle = {axis: reference[axis] + offset[axis] + delta[axis] for axis in ("x", "y")}
        treatment.update(ledger_delta_mm=ledger, delta_mm=delta, position_known=valid,
            invalidated=invalidated, nozzle_mm=None if invalidated else nozzle,
            distance_mm=None if invalidated else math.hypot(nozzle["x"] - reference["x"], nozzle["y"] - reference["y"]))

    def _sync_current_target(self, target):
        recheck = self.state["recheck"]
        if recheck is None:
            return
        for index, row in enumerate(recheck["per_target"]):
            if row["id"] == target["id"]:
                recheck["per_target"][index] = dict(id=target["id"], **copy.deepcopy(target["latest"]))
        # The current decision set follows the live ledger. Its original mean,
        # included_ids and the deep-copied rounds/report summaries do not change.
        recheck["below_ids"] = [t["id"] for t in self.state["targets"]
            if t["included"] and not t["latest"]["passed"]]
        recheck["latest_target_state"] = True

    def _treatment_action(self, action, args):
        if action == "target.leave":
            if args:
                raise IntentError("INVALID_ARGS", "离开处理台不接受参数", 400)
            self.sink.disarm()
            self.state["treatment"] = None
            self._publish()
            return
        target = self._treatment_target(args)
        if self.state["phase"] not in ("review", "recheck_decision", "done"):
            raise IntentError("INVALID_PHASE", "请等待当前流程结束后查看目标详情")
        if action == "target.enter":
            if self.state["panorama"] is None:
                raise IntentError("PANORAMA_REQUIRED", "请先扫描全图")
            self.sink.disarm()
            reference = dict(x=target["gx"], y=target["gy"])
            if target.get("shape") or all(key in target for key in ("cx", "cy", "r")):
                from webui.shape_bridge import annotation_fields
                shape = target.get("shape", "circle")
                keys = ("cx", "cy", "r") if shape == "circle" else ("points",)
                fields = annotation_fields(dict(shape=shape, **{key: target[key] for key in keys}), self.state["panorama"])
                reference = dict(x=fields["gx"], y=fields["gy"])
            offset = MOCK_TARGET_INITIAL_OFFSETS_MM.get(target["id"], (0, 0))
            self.state["treatment"] = dict(active=True, target_id=target["id"], reference_mm=reference,
                base_position=copy.deepcopy(self.position_cache), initial_offset_mm=dict(x=offset[0], y=offset[1]),
                readonly=not target["included"] or self.state["recheck"] is None,
                nozzle_evidence="scripted_mock_nozzle", image_source="synthetic_residual_from_history",
                evidence="synthetic_ui_scenario", physical_effect_verified=False)
            self.state["selected"] = target["id"]
            self._refresh_treatment()
            self._publish()
            return
        if not target["included"]:
            raise IntentError("TARGET_EXCLUDED", "已排除目标只可查看，不能点喷或单目标复检")
        if self.state["recheck"] is None:
            raise IntentError("RECHECK_REQUIRED", "请先完成至少一轮清洗复检")
        treatment = self.state["treatment"]
        if treatment is None or treatment["target_id"] != target["id"]:
            raise IntentError("TREATMENT_REQUIRED", "请先进入这个目标的处理台")
        self._refresh_treatment()
        if treatment["invalidated"]:
            raise IntentError("POSITION_UNKNOWN", "处理台参考已失效，请人工对位并重新归零")
        latest = target["latest"]
        after = latest["area_after"]
        metadata = {}
        if action == "target.spray":
            distance = treatment["distance_mm"]
            # Small epsilon only resolves binary arithmetic at the inclusive
            # 0.1/0.3 boundaries; it is not a larger treatment tolerance.
            reduction = next(fraction for boundary, fraction in MOCK_SPRAY_REDUCTION_BANDS
                if distance <= boundary + 1e-12)
            after *= 1 - reduction
            metadata = dict(distance_mm=distance, reduction_fraction=reduction,
                nozzle_mm=copy.deepcopy(treatment["nozzle_mm"]), reference_mm=copy.deepcopy(treatment["reference_mm"]),
                initial_offset_mm=copy.deepcopy(treatment["initial_offset_mm"]),
                delta_mm=copy.deepcopy(treatment["delta_mm"]), ledger_delta_mm=copy.deepcopy(treatment["ledger_delta_mm"]))
            target["cleaned"] = True
            source = "处理台点喷"
        else:
            source = "单目标复检"
        self._append_history(target, after, source, **metadata)
        self._sync_current_target(target)
        self._save_session()
        self._log(f"{target['id']} {source} · Mock 残留 {after:.6f} · 清洗率 {target['latest']['rate_display']}% · 非实物效果")

    def _power_reason(self):
        if self.mode != "real" or self.motor_power is True and not self._lost_reference:
            return ""
        if self.motor_power is False:
            return "电机电源未接通，请检查供电和感知线，恢复后重新归零并武装"
        if self.motor_power is None:
            return "电机电源信号未知，请检查通信和固件，恢复后重新归零并武装"
        if self._unowned_z_busy:
            return "Z 轴仍在运动，禁止归零和武装，请停稳后核实位置并重新归零"
        if self._lost_to_motion:
            return "曾检测到未结束的 Z 轴运动，请核实位置并重新归零、武装"
        return "电机电源曾中断或控制板已重启，请重新归零并武装"

    def _discard_power_reference(self):
        """Call only while idle or after the ledger writer has finished."""
        from microcleaning.control_system.planning.stage2_position import mark_unknown
        reason = self._power_reason()
        self._invalidate_cached_positions()
        paths = [self.position_path]
        if self.adjust_sink:
            paths.append(self.adjust_position_path)
            self.state["adjustment"]["invalidated"] = True
        for path in paths:
            mark_unknown(path, run_id=self.session, reason=reason)
        self._refresh_positions()

    def _observe_power(self, reply, *, idle_poll=False):
        """Same sample contract for the idle poller and the sole motion owner.

        Do not write a MOVING ledger from the serial callback. The worker
        finalizer invalidates both ledgers after the executor finishes.
        """
        with self.lock:
            before = self.motor_power, self._power_identity
            valid = (reply is not None and reply.boot_id and type(reply.power_loss_count) is int
                     and type(reply.motor_power) is bool)
            identity = (reply.boot_id, reply.power_loss_count) if valid else None
            self.motor_power = reply.motor_power if valid else None
            self._power_identity = identity
            if reply is not None:
                self._z_limits = self._build_z_limits(up=reply.z_up, down=reply.z_down)
            else:
                self._z_limits = self._build_z_limits()
            changed = before != (self.motor_power, identity)
            interrupted = before[0] is True and (self.motor_power is not True or before[1] != identity)
            # A poll without an active serial owner must never establish a
            # reference while the previous controller is still issuing pulses.
            # An executor reading BUSY on its own in-flight move is expected.
            if idle_poll:
                was_busy = self._unowned_z_busy
                self._unowned_z_busy = bool(valid and reply.motor_power and reply.z_busy is not False)
                changed |= was_busy != self._unowned_z_busy
                if self._unowned_z_busy and not was_busy:
                    self._lost_to_motion = True
                    interrupted = True
            if interrupted:
                self._lost_reference = True
                self._invalidate_cached_positions()
                for controller in (self.controller, self.adjust_controller):
                    if controller is not None:
                        controller.disarm(self._power_reason())
                self.confirm.cancel_event.set()
                self.state.update(confirmation=None, error=self._power_reason())
                if not self.worker_busy:
                    self._discard_power_reference()
                self._log(self._power_reason())
            elif changed:
                if self._lost_reference:
                    self.state["error"] = self._power_reason()
                self._publish()
            allowed = self.motor_power is True and not self._lost_reference
            if allowed and active_focus() and not idle_poll:
                # Check the fresh READZ paired with this ARM / write / busy poll.
                # Keep the executor's existing distinction between an explicit
                # firmware refusal (no move) and an interrupted partial move.
                from microcleaning.control_system.serial.stage2_protocol import Stage2ProtocolError
                task = {"scan": "扫描", "calibration": "标定", "autofocus": "对焦"}[active_focus().scope]
                if reply.z_up is not False:
                    raise Stage2ProtocolError("Z_UPPER_LIMIT", "Z 上限位触发或信号未知，已中止" + task)
                if self.z_lower_limit_fitted and reply.z_down is not False:
                    raise Stage2ProtocolError("Z_LIMIT", "Z 下限位触发或信号未知，已中止" + task)
            return allowed

    def _z_limits_enabled(self):
        return self.z_upper_limit_fitted or self.z_lower_limit_fitted

    def _build_z_limits(self, *, up=None, down=None):
        limits = {}
        if self.z_upper_limit_fitted:
            limits["up"] = up
        if self.z_lower_limit_fitted:
            limits["down"] = down
        return limits if limits else None

    def _read_z_limits_connection(self, conn, *, handshake: bool):
        from microcleaning.control_system.serial.stage2_protocol import (
            Stage2ProtocolError, encode_hello, encode_read_z, parse_stage2_reply,
        )

        reset = getattr(conn, "reset_input_buffer", None)
        if callable(reset):
            reset()
        if handshake:
            conn.write(encode_hello())
            flush = getattr(conn, "flush", None)
            if callable(flush):
                flush()
            hello = self._read_stage2_reply(conn, parse_stage2_reply)
            if hello.kind != "STEP_OK":
                raise Stage2ProtocolError("NO_HELLO", hello.raw)
            from microcleaning.control_system.serial.stage2_link import Stage2SerialLink
            return Stage2SerialLink(connection=conn).read_motor_power()
        conn.write(encode_read_z())
        flush = getattr(conn, "flush", None)
        if callable(flush):
            flush()
        reply = self._read_stage2_reply(conn, parse_stage2_reply)
        if reply.kind != "Z":
            raise Stage2ProtocolError("BAD_READZ", reply.raw)
        return self._build_z_limits(up=bool(reply.z_up), down=bool(reply.z_down))

    @staticmethod
    def _read_stage2_reply(conn, parse_stage2_reply):
        for _ in range(10):
            raw = conn.readline()
            if not raw:
                raise TimeoutError("READZ_TIMEOUT")
            text = raw.decode("ascii", errors="strict").strip() if isinstance(raw, bytes) else raw.strip()
            if not text:
                continue
            return parse_stage2_reply(raw)
        raise TimeoutError("READZ_TIMEOUT")

    def refresh_z_limits(self, *, before_arm=False, after_zero_confirmation=False):
        if self.mode != "real" and not self._z_limits_enabled():
            return None
        with self.lock:
            if before_arm:
                while self._z_polling and not self.closed.is_set():
                    self.changed.wait(.05)
            # A waiting manual jog holds the device lease but has not opened
            # the port. Its owner waits for our poll to finish before dispatch.
            borrowed = self._awaiting_motion and not before_arm
            if (self.closed.is_set() or self._z_polling
                    or self.worker_busy and not (borrowed or after_zero_confirmation)):
                return copy.deepcopy(self._z_limits)
            self._z_polling = True
            confirming_z = borrowed and self._awaiting_z
            mode = self.mode
            serial_obj = self.serial
            serial_port = self._serial_port
            position_path = self.position_path
            serial_timeout = min(float(self.timeout), 2.0)
        values = self._build_z_limits()
        sample = None
        try:
            if mode == "mock":
                values = self._read_z_limits_connection(serial_obj, handshake=False)
            else:
                from microcleaning.control_system.serial.resource_lease import ResourceLease, device_resources
                from microcleaning.control_system.serial.serial_port import open_serial_port

                lease = ResourceLease(device_resources(serial_port, position_path)) if serial_port and not borrowed else nullcontext()
                with lease:
                    conn = open_serial_port(serial_port, 115200, serial_timeout)
                    try:
                        sample = self._read_z_limits_connection(conn, handshake=True)
                        values = self._build_z_limits(up=sample.z_up, down=sample.z_down)
                    finally:
                        try:
                            conn.close()
                        except Exception:
                            pass
        except Exception as exc:
            values = self._build_z_limits()
            sample = None
            if mode == "real":
                with self.lock:
                    detail = f"电源与限位读取失败 · {self._serial_port} · {exc}"
                    if detail != getattr(self, "_last_power_error", None):
                        self._last_power_error = detail
                        self._log(detail)
        finally:
            with self.lock:
                self._z_polling = False
                changed = self._z_limits != values
                if mode == "real":
                    if sample is not None:
                        self._last_power_error = None
                    self._observe_power(sample, idle_poll=True)
                    if confirming_z and sample is not None and sample.z_up is True:
                        # A sampled hit invalidates this pending decision even if
                        # the switch releases before the operator responds.
                        reason = "Z 上限位已触发，本次确认已取消，请核实位置"
                        (self.adjust_controller or self.controller).disarm(reason)
                        self.confirm.cancel_event.set()
                        self.state.update(confirmation=None, error=reason)
                        self._log(reason)
                self._z_limits = values
                if changed:
                    self.state["revision"] += 1
                self.changed.notify_all()
        return copy.deepcopy(values)

    def _poll(self):
        last_z_poll = time.monotonic()
        while not self.closed.wait(.08):
            with self.lock:
                controller = self.adjust_controller or self.controller
                if controller.workflow_armed or (self.worker_busy and any(
                        (self.state.get(key) or {}).get("scope") == "autofocus" and
                        self.state[key].get("status") in ("positioning", "focusing")
                        for key in ("scan_focus", "target_focus"))):
                    controller.expire_arm_session()
                request = self.confirm.poll_request()
                if request and request["kind"] == "motion" and not controller.motion_authorized():
                    # Independent cleanup: a rejected HTTP answer must not
                    # signal the worker or be recast as a negative reply.
                    self.confirm.cancel_event.set()
                    request = None
                current = None
                if request and request["deadline"] > time.monotonic():
                    current = dict(id=request["id"], kind=request["kind"], lines=request["lines"],
                        expires_at=time.time() + request["deadline"] - time.monotonic())
                    if request.get("scope") in ("autofocus", "scan", "calibration"):
                        current["scope"] = request["scope"]
                previous = self.state["confirmation"]
                # Deadline uses wall time for the browser; stable once published.
                if (previous or {}).get("id") != (current or {}).get("id"):
                    self.state["confirmation"] = current
                    self._publish()
            if (self.mode == "real" or self._z_limits_enabled()) and time.monotonic() - last_z_poll >= .24:
                last_z_poll = time.monotonic()
                self.refresh_z_limits()

    def hide_guide(self, payload):
        from demo.capture_store import _write_json
        if (not isinstance(payload, dict) or set(payload) != {"topic"}
                or not isinstance(payload["topic"], str) or payload["topic"] not in GUIDE_TOPICS):
            raise IntentError("INVALID_GUIDE", "无效的教程名称", 400)
        # This separate lock serializes only preference writes. Disk I/O
        # never holds the lock used by STOP or hardware control.
        with self._guide_lock:
            updated = self._hidden_guides | {payload["topic"]}
            if updated != self._hidden_guides:
                try:
                    _write_json(self._guide_path, {topic: True for topic in sorted(updated)})
                except OSError as exc:
                    raise IntentError("GUIDE_SAVE_FAILED", "本机无法保存教程偏好", 500) from exc
                with self.lock:
                    self._hidden_guides = updated
                    self._publish()
            return {"hidden_guides": sorted(updated)}

    def snapshot(self):
        with self.lock:
            # Windows may deny os.replace while a reader holds the destination
            # open. The worker owns ledger writes; an SSE/HTTP snapshot during
            # that operation must only read the last published in-memory copy.
            if not self.worker_busy:
                self._refresh_positions()
            self._check_arm_session()
            self._refresh_treatment()
            active_controller = self.adjust_controller or self.controller
            armed, arm_mode, remaining = active_controller.arm_state()
            # SSE already requests a lazy snapshot every second. Publish only
            # when its displayed integer changes; no timer/thread is added.
            if arm_mode == "session" and remaining != self._last_arm_idle_remaining:
                self._publish()
            self._last_arm_idle_remaining = remaining
            data = copy.deepcopy(self.state)
            data["hidden_guides"] = sorted(self._hidden_guides)
            data["calibration_focus"] = self._cal_focus_in_progress
            if data["workflow"] is not None:
                blocked = self._workflow_blocked()
                data["workflow"].update(ready=not blocked, blocked_reason=blocked)
            data["light"] = self.light_controller.snapshot()
            data["capture"] = self.capture_store.snapshot()
            data["dataset"].update(self.capture_store.dataset_snapshot())
            data["focus_requirements"] = self._focus_requirements()
            data["focus_requirements"]["preflight_reason"] = self._prefocus_reason(data["focus_requirements"])
            data["focus_requirements"].update(strategy=self._focus_config.search_mode,
                score=self._focus_config.score_method, coarse=self._focus_config.coarse_step_um,
                fine=self._focus_config.fine_step_um, half=self._focus_config.search_half_window_um)
            if data["adjustment"] is not None:
                data["adjustment"]["provisional_position"] = copy.deepcopy(self.adjust_position_cache)
            from demo import xy_scale
            xy_steps_per_mm = self._xy_steps_per_mm()
            z_steps_per_mm = xy_scale.Z_STEPS_PER_MM
            position = copy.deepcopy(self.position_cache)
            z_steps = position["z_steps"]
            position["z_mm"] = None if z_steps is None else z_steps / z_steps_per_mm
            data.update(position=position, armed=armed, arm_mode=arm_mode,
                arm_scope="workflow" if active_controller.workflow_armed else None,
                arm_idle_remaining_s=remaining,
                busy=self.worker_busy, steps_per_mm=xy_scale.scale_number(xy_steps_per_mm),
                y_steps_per_mm=xy_scale.scale_number(self._y_steps_per_mm()),
                xy_profile=copy.deepcopy(self.xy_profile),
                z_steps_per_mm=xy_scale.scale_number(z_steps_per_mm), max_steps=20000,
                spray_coverage_radius_mm=SPRAY_COVERAGE_RADIUS_MM,
                csrf_token=self.token, maintenance=self.maintenance_until > time.monotonic(),
                kiosk_managed=self.control_path is not None)
            if self.confirm.xy_scale_warning:
                data["xy_scale_warning"] = self.confirm.xy_scale_warning
            scan_previews = self._scan_previews()
            if scan_previews is not None:
                data["scan_previews"] = scan_previews
            if self._z_limits_enabled():
                data["z_limits"] = copy.deepcopy(self._z_limits)
            # A legacy config with no inventory cannot assert a sensor is absent.
            if self.z_soft_limit and (self._z_limits_enabled() or self.z_soft_limit.required):
                data["z_limit_fitted"] = dict(up=self.z_upper_limit_fitted, down=self.z_lower_limit_fitted)
                ledger = self.adjust_position_cache if self.adjust_sink else self.position_cache
                data["z_soft_limit"] = self.z_soft_limit.snapshot(ledger or {})
            data.update(motor_power_required=self.mode == "real", motor_power=self.motor_power,
                        motor_power_reason=self._power_reason())
            data["ledger_sequence"] = self.ledger_sequence
            targets = data["targets"]
            data.update(target_count=len(targets),
                detected_count=sum(t["source"] == "detected" for t in targets),
                manual_count=sum(t["source"] == "manual" for t in targets),
                included_count=sum(t["included"] for t in targets),
                excluded_count=sum(not t["included"] for t in targets), rounds_count=len(data["rounds"]))
            return data

    def _active_sink(self):
        return self.adjust_sink or self.sink

    def _refresh_positions(self):
        """Publish ledger readback only before/after, never during its writer."""
        self.position_cache = self.sink.position().to_dict()
        self.adjust_position_cache = self.adjust_sink.position().to_dict() if self.adjust_sink else None
        for controller, position in ((self.controller, self.position_cache),
                (self.adjust_controller, self.adjust_position_cache)):
            if controller is not None and controller.arm_mode == "session" and not position["known"]:
                controller.disarm("POSITION_UNKNOWN")

    def _invalidate_cached_positions(self):
        for position in (self.position_cache, self.adjust_position_cache):
            if position is not None:
                position.update(known=False, x_steps=None, y_steps=None, z_steps=None,
                    status="POSITION_UNCERTAIN", note="STOP; human reference required")

    @staticmethod
    def _copy_position(position, destination):
        """Copy an existing ledger snapshot atomically; never invent a receipt.

        Fine adjustment has its own provisional ledger, still owned by the
        unchanged JogController. Only explicit commit publishes that completed
        snapshot as the workflow ledger.
        """
        temporary = destination.with_name("." + destination.name + "." + secrets.token_hex(8) + ".tmp")
        try:
            with temporary.open("w", encoding="utf-8") as handle:
                json.dump(position.to_dict(), handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)

    def _adjust_enter(self):
        from demo.jog_panel import ControllerJogSink
        from demo.manual_jog import JogController
        if self.state["adjustment"] is not None:
            raise IntentError("ADJUSTMENT_ACTIVE", "已在人工微调中")
        if self.state["treatment"] is not None:
            context = self.state["treatment"]
            self.manual_contexts[context.get("target_id") or "@platform"] = copy.deepcopy(context)
            self.state["treatment"] = None
        if self.state["phase"] not in ("idle", "live", "review", "done", "recheck_decision"):
            raise IntentError("INVALID_PHASE", "请等待当前流程结束后再进入人工微调")
        preserve = self.controller.workflow_armed and self._workflow_arm_context()
        if not preserve:
            self.sink.disarm()
        base = self.sink.position()
        self._copy_position(base, self.adjust_position_path)
        self.adjust_controller = JogController(
            stage2_calibration=PROJECT / "firmware" / "system_config" / "calibration" / "mm_per_px.json",
            position_path=self.adjust_position_path, output_root=self.root / "adjustment_jog",
            serial_port=self._serial_port, serial_factory=self._serial_factory,
            confirm=partial(self._confirm_jog_motion, self._jog_confirm) if self.mode == "real" else self.confirm.ask,
            confirm_canceller=self.confirm.cancel_all, arm_clock=self._arm_clock,
            on_session_disarm=self._session_disarmed, on_knob_motion_start=self._prepare_jog_motion,
            z_soft_limit=self.z_soft_limit,
            motor_power_guard=self._observe_power if self.mode == "real" else None)
        self.adjust_sink = ControllerJogSink(self.adjust_controller)
        if preserve and not self.controller.transfer_workflow_arm(self.adjust_controller):
            self.controller.disarm("ADJUSTMENT_AUTH_EXPIRED")
        self.adjust_moves = []
        target_id = self.state["selected"]
        if not target_id and self.state["targets"]:
            target_id = self.state["targets"][0]["id"]
        self.state["adjustment"] = dict(active=True, step="align",
            base_position=base.to_dict(), delta_steps=dict(x=0, y=0), delta_mm=dict(x=0, y=0),
            target_id=target_id, return_phase=self.state["phase"], return_step=self.state["step"],
            cancelling=False, remaining_moves=0, invalidated=False,
            view=dict(width_mm=12.5, height_mm=9.375, x_positive="right", y_positive="up",
                evidence="synthetic_ui_scenario"))
        if self.mode == "real":
            adjustment = self.state["adjustment"]
            adjustment["delta_steps"]["z"] = 0
            adjustment["delta_mm"]["z"] = 0
            adjustment.update(last_move=None, moves=[], rollback_blocked=None)
            adjustment["view"]["evidence"] = "firmware_pulse_ledger"
        if self.state["panorama"] is not None:
            view = self.state["panorama"]["range_mm"]
            self.state["adjustment"]["view"].update(width_mm=view["width"], height_mm=view["height"])
        self._log("进入人工微调 · 自动定位已暂停 · 主账本等待确认")

    def _y_steps_per_mm(self):
        return self.xy_profile["y_steps_per_mm"] if self.xy_profile else self._xy_steps_per_mm()

    def _scan_scales(self):
        from demo.xy_scan import FRAME_WIDTH_PX, FRAME_HEIGHT_PX
        active = self.xy_profile
        if not active:
            return {}
        x, y = active["x_um_per_pixel"] / 1000, active["y_um_per_pixel"] / 1000
        return dict(y_steps_per_mm=active["y_steps_per_mm"], pixel_pitch_mm=x, y_pixel_pitch_mm=y,
                    field_width_mm=FRAME_WIDTH_PX * x, field_height_mm=FRAME_HEIGHT_PX * y)

    def _xy_steps_per_mm(self, *, strict=False):
        if getattr(self, "xy_profile", None):
            return self.xy_profile["x_steps_per_mm"]
        from demo import xy_scale

        try:
            return xy_scale.resolve_xy_steps_per_mm({
                "xy_steps_per_mm": getattr(self, "_top_xy_steps_per_mm", None),
                "scan": self._scan_config,
            })
        except (TypeError, ValueError):
            if strict:
                raise
            return xy_scale.xy_steps_per_mm()

    def _scan_previews(self):
        from demo.xy_scan import find_out_of_range_tile, parse_xy_travel_box_steps, plan_scan, scan_footprint

        try:
            config = self._scan_config
            if not isinstance(config, dict):
                return None
            signs = (config.get("x_direction", 1), config.get("y_direction", -1))
            if any(type(sign) is not int or sign not in (-1, 1) for sign in signs):
                return None
            overlap = config.get("overlap", 0.2)
            travel_box = parse_xy_travel_box_steps(config.get("xy_travel_box_steps"))
            steps_per_mm = self._xy_steps_per_mm(strict=True)
        except (TypeError, ValueError):
            return None
        pos = self.position_cache
        origin = (pos["x_steps"], pos["y_steps"]) if pos.get("known") else None
        previews = {}
        for size in (3, 5):
            try:
                plan = plan_scan(size, size, overlap=overlap, steps_per_mm=steps_per_mm, **self._scan_scales())
            except (TypeError, ValueError):
                return None
            footprint = scan_footprint(plan, x_direction=signs[0], y_direction=signs[1], origin_xy=origin)
            out = (
                None if (travel_box is None or origin is None)
                else find_out_of_range_tile(plan, origin, travel_box, x_direction=signs[0], y_direction=signs[1])
            )
            previews[str(size)] = {
                **footprint,
                "size_mm": size,
                "travel_box_steps": list(travel_box) if travel_box is not None else None,
                "in_range": None if (travel_box is None or origin is None) else (out is None),
                "range_error": None if out is None else (
                    f"{size}×{size} mm 第 #{out[0].index} 格 ({out[1]}, {out[2]}) 步超出行程范围"
                ),
            }
        return previews

    def _adjust_delta(self, dx, dy, dz=0):
        from demo import xy_scale

        xy_steps_per_mm = self._xy_steps_per_mm()
        adjustment = self.state["adjustment"]
        delta = adjustment["delta_steps"]
        delta["x"] += dx
        delta["y"] += dy
        if "z" in delta:
            delta["z"] += dz
        adjustment["delta_mm"] = {
            axis: value / (xy_scale.Z_STEPS_PER_MM if axis == "z" else
                           self._y_steps_per_mm() if axis == "y" else xy_steps_per_mm)
            for axis, value in delta.items()
        }

    def _adjust_finish(self, outcome):
        adjustment = self.state["adjustment"]
        record = dict(outcome=outcome, time=time.time(),
            base_position=copy.deepcopy(adjustment["base_position"]),
            delta_steps=copy.deepcopy(adjustment["delta_steps"]),
            cancelled_delta_steps=(copy.deepcopy(adjustment.get("cancel_delta_steps"))
                if outcome == "cancelled" else None),
            reversed_intents=(adjustment.get("cancel_move_count", 0) - len(self.adjust_moves)
                if adjustment["cancelling"] else 0),
            position=self.sink.position().to_dict(), evidence="synthetic_ui_scenario",
            physical_effect_verified=False)
        if self.mode == "real" or self.state["workflow"] is not None:
            evidence = "firmware_pulse_ledger" if self.mode == "real" else "mock_pulse_ledger"
            record.update(target_id=adjustment["target_id"], evidence=evidence,
                          moves=copy.deepcopy(adjustment.get("moves", [])))
            target = next((item for item in self.state["targets"] if item["id"] == record["target_id"]), None)
            if target is not None:
                record["focus_attempt"] = (target.get("focus") or {}).get("attempt_id")
                target.setdefault("manual_adjustments", []).append(copy.deepcopy(record))
        self.state["adjustment_history"].append(record)
        if not (not adjustment.get("invalidated") and self._workflow_arm_context()
                and self.adjust_controller.transfer_workflow_arm(self.controller)):
            self.adjust_sink.disarm()
        self.adjust_sink = self.adjust_controller = None
        self.adjust_moves = []
        treatment = self.state["treatment"]
        if (self.mode == "mock" and self.state["workflow"] is not None
                and treatment and treatment.get("adjustment")
                and treatment.get("target_id") == adjustment.get("target_id")):
            # The six-step slide is a child of this adjustment. Its committed
            # position is already in the record above. Do not leave it open
            # as an independent treatment session after the adjustment ends.
            self.state["treatment"] = None
        elif treatment is not None:
            treatment["adjustment"] = False
        self.state.update(phase=adjustment["return_phase"], step=adjustment["return_step"], adjustment=None)
        self._refresh_positions()
        self._refresh_treatment()
        self._save_session()

    def _adjust_action(self, action):
        if action == "adjust.enter":
            self._adjust_enter()
            return
        adjustment = self.state["adjustment"]
        if adjustment is None:
            raise IntentError("ADJUSTMENT_REQUIRED", "请先进入人工微调")
        delta = adjustment["delta_steps"]
        moved = any(delta.values())
        if action == "adjust.exit":
            if not self.adjust_controller.workflow_armed:
                self._active_sink().disarm()
            if moved or adjustment["invalidated"]:
                adjustment["step"] = "confirm"
                self._publish()
            else:
                self._adjust_finish("exit_zero_delta")
                self._log("退出人工微调 · 净偏移为零，账本未变")
            return
        if adjustment["invalidated"]:
            raise IntentError("POSITION_UNKNOWN", "微调位置已失效；请人工对位并重新归零")
        if adjustment["cancelling"] and action != "adjust.cancel":
            raise IntentError("ADJUSTMENT_CANCELLING", "请逐次武装并完成剩余撤销移动")
        if action == "adjust.next":
            if not moved:
                raise IntentError("NO_ADJUSTMENT", "偏移为零，无需确认修正")
            if not self.adjust_controller.workflow_armed:
                self.adjust_sink.disarm()
            adjustment["step"] = "confirm"
        elif action == "adjust.back":
            if not self.adjust_controller.workflow_armed:
                self.adjust_sink.disarm()
            adjustment["step"] = "align"
        elif action == "adjust.commit":
            if adjustment["step"] != "confirm" or not moved:
                raise IntentError("ADJUSTMENT_CONFIRM_REQUIRED", "请先核对非零偏移再确认修正")
            base = adjustment["base_position"]
            current, provisional = self.sink.position(), self.adjust_sink.position()
            expected = None if not base["known"] else (base["x_steps"] + delta["x"], base["y_steps"] + delta["y"])
            expected_z = None if base["z_steps"] is None else base["z_steps"] + delta.get("z", 0)
            if (current.to_dict() != base or expected is None or provisional.xy() != expected
                    or self.mode == "real" and provisional.z_steps != expected_z
                    or provisional.reference_epoch != current.reference_epoch):
                raise IntentError("ADJUSTMENT_POSITION_CHANGED", "账本或参考点已变化，不能提交微调")
            self._copy_position(provisional, self.position_path)
            xy_steps_per_mm = self._xy_steps_per_mm()
            message = (f"人工微调修正 ΔX {delta['x'] / xy_steps_per_mm:+.2f} mm（{delta['x']:+d} 步） / "
                       f"ΔY {delta['y'] / self._y_steps_per_mm():+.2f} mm（{delta['y']:+d} 步）")
            if "z" in delta:
                message += f" / ΔZ {delta['z']:+d} 步"
            self._adjust_finish("committed")
            self._log(message)
            return
        elif action == "adjust.cancel":
            if adjustment["step"] != "confirm":
                raise IntentError("ADJUSTMENT_CONFIRM_REQUIRED", "请先进入确认步骤再撤销")
            if not moved:
                self._adjust_finish("cancelled")
                self._log("人工微调撤销完成 · 净偏移为零，账本未变")
                return
            if not adjustment["cancelling"]:
                self.adjust_sink.disarm()
                adjustment.update(cancelling=True, remaining_moves=len(self.adjust_moves),
                    cancel_delta_steps=copy.deepcopy(delta), cancel_move_count=len(self.adjust_moves))
                if self.mode == "real":
                    adjustment["rollback_blocked"] = None
                self._log("撤销移动已准备 · 每个反向意图均须武装一次并人工确认")
                return
            if not self.adjust_controller.armed:
                raise IntentError("JOG_NOT_ARMED", "请先武装一次，再执行下一步撤销")
            from demo.jog_panel import JogIntent, ZJogIntent
            original = self.adjust_moves[-1]
            if isinstance(original, ZJogIntent):
                inverse = ZJogIntent("DOWN" if original.direction == "UP" else "UP", original.steps)
            else:
                inverse = JogIntent(-original.dx, -original.dy, original.steps, axis_steps=original.axis_steps)
            self._launch(lambda gen: self._jog(gen, inverse, rollback=True))
            return
        else:
            raise IntentError("UNKNOWN_INTENT", "未知微调意图", 400)
        self._publish()

    @staticmethod
    def _encode_frame(image):
        # Both sources use the existing BGR -> grayscale PNG preview contract.
        import cv2
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        ok, encoded = cv2.imencode(".png", gray)
        if not ok:
            raise RuntimeError("Preview frame encoding failed")
        frame = "data:image/png;base64," + base64.b64encode(encoded).decode("ascii")
        return frame, laplacian_variance(gray)

    def _frame(self):
        self.state["frame"], self.state["focus"] = self._encode_frame(self.frames.preview())

    def _start_camera_preview(self):
        if self._camera_provider is not None or self.closed.is_set():
            return
        from demo.mv_camera import MindVisionFrames

        self._camera_provider = MindVisionFrames(**self._camera_settings)
        if self._camera_publisher is None or not self._camera_publisher.is_alive():
            self._camera_publisher = threading.Thread(target=self._publish_camera_preview,
                name="web-camera-preview", daemon=True)
            self._camera_publisher.start()

    def _restart_camera(self, generation):
        with self.lock:
            previous = self._camera_provider
            self._camera_provider = None
            self._preview_deadline = None
            if self._preview_active():
                self.state.update(frame=None, focus=None, capture_frame_stale=True)
                self._publish()
        if previous is not None:
            previous.close()
            owner = getattr(previous, "_worker", None)
            if owner is not None and owner.is_alive():
                with self.lock:
                    self._camera_provider = previous
                raise RuntimeError("原相机仍在释放设备，请稍后再试")
        with self.lock:
            if self._alive(generation):
                self.state["camera"] = True
                self._start_camera_preview()
                self._log("相机已请求重新取流；保留当前全图和审核目标")

    def _preview_active(self):
        return (not self.closed.is_set() and self.state["camera"]
            and self.state["phase"] in ("idle", "live", "stopped") and self.state["panorama"] is None)

    def _publish_scan_preview(self, image, source, scan_id):
        # A separate, bounded thumbnail. Never relabel a panorama or a fallback as live.
        import cv2
        view = None
        if image is not None:
            h, w = image.shape[:2]
            ratio = min(1., 640 / w, 420 / h)
            if ratio < 1.:
                image = cv2.resize(image, (max(1, round(w * ratio)), max(1, round(h * ratio))),
                                   interpolation=cv2.INTER_AREA)
            ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 78])
            if ok:
                view = dict(src="data:image/jpeg;base64," + base64.b64encode(encoded).decode("ascii"),
                            source=source)
        with self.lock:
            if (self.state["phase"] == "scanning" and not self.closed.is_set()
                    and (self.state.get("workflow") or {}).get("run_id") == scan_id
                    and self.state.get("scan_preview") != view):
                self.state["scan_preview"] = view
                self._publish()

    def _publish_camera_preview(self):
        last_provider = None
        last_image = None
        last_error = None
        while not self.closed.wait(.08):
            with self.lock:
                provider = self._camera_provider
                scan_id = ((self.state["workflow"] or {}).get("run_id")
                           if self.mode == "real" and self.state["phase"] == "scanning" else None)
                if provider is None or not (scan_id or self._preview_active()):
                    continue
                fallback = self.frames
                has_frame = self.state["frame"] is not None
            if provider is not last_provider:
                last_provider, last_image, last_error = provider, None, None

            image = provider.preview()
            if scan_id:
                if image is not last_image or image is None or self.state.get("scan_preview") is None:
                    self._publish_scan_preview(image, "camera", scan_id)
                last_image = image
                continue
            source = "camera" if image is not None else "mock"
            key = image if image is not None else fallback
            error = provider.error if source == "mock" else None
            if key is last_image and has_frame:
                # The SDK delivers a new immutable array per sample. Pixel-identical
                # images are valid. Only a stalled provider reuses the same object.
                if source == "camera" and self._preview_deadline is not None and time.monotonic() > self._preview_deadline:
                    with self.lock:
                        if (provider is self._camera_provider and self._preview_active()
                                and not self.state.get("capture_frame_stale")):
                            self.state.update(capture_frame_stale=True, focus=None)
                            self._publish()
                if error and error != last_error:
                    with self.lock:
                        if (self._preview_active() and fallback is self.frames
                                and provider is self._camera_provider):
                            self._log(f"MindVision 相机不可用，当前使用 Mock 替代帧：{error}")
                    last_error = error
                continue

            # Acquisition and PNG encoding never hold the bridge state lock.
            frame, focus = self._encode_frame(image if image is not None else fallback.preview())
            with self.lock:
                if (not self._preview_active() or fallback is not self.frames
                        or provider is not self._camera_provider):
                    continue
                if source == "camera" and provider.preview() is None:
                    continue  # Discard a frame superseded by a stream failure during encoding.
                changed_source = self.state["frame"] is None or self.state["evidence"] != source
                self._preview_deadline = time.monotonic() + 3 if source == "camera" else None
                self.state.update(frame=frame, focus=focus, evidence=source, capture_frame_stale=False)
                last_image, last_error = key, error
                if changed_source:
                    if source == "camera":
                        self._log("MindVision 相机预览已就绪 · 当前为真实相机帧")
                    else:
                        detail = f"：{error}" if error else " · 等待相机首帧"
                        self._log("当前使用 Mock 替代帧" + detail)
                else:
                    self._publish()

    def _launch(self, operation):
        while self._z_polling and not self.closed.is_set():
            self.changed.wait(.05)
        if self.worker_busy:
            raise IntentError("BUSY", "上一项操作尚未结束")
        self._refresh_positions()
        self.worker_busy = True
        self._motion_cancelled = False
        self.confirm.reset_cancel()
        generation = self.generation
        def run():
            try:
                operation(generation)
            except Exception as exc:
                with self.lock:
                    if not self._motion_cancelled and (self.adjust_controller or self.controller).arm_mode == "session":
                        self._active_sink().disarm("WORKER_EXECUTION_ERROR: " + str(exc))
                    message = str(exc)
                    for key in ("scan_focus", "target_focus"):
                        focus = self.state.get(key) or {}
                        if focus.get("scope") == "autofocus" and focus.get("status") in ("positioning", "focusing"):
                            message = "对焦异常中止，请检查设备、相机和存储后重试"
                            focus.update(status="failed", Z_focus=None, best_z_um=None,
                                         current_z_um=None, reason="FOCUS_EXECUTION_ERROR", message=message)
                    self.state["error"] = message
                    self._log("操作失败：" + message)
            finally:
                with self.lock:
                    if self._lost_reference:
                        self._discard_power_reference()
                        message = self._power_reason()
                        previous = self.state.get("error")
                        self.state["error"] = (f"{message}。{previous}" if previous and message not in previous
                                               else previous or message)
                    self._refresh_positions()
                    self.worker_busy = False
                    self.state.pop("scan_preview", None)
                    self.state["confirmation"] = None
                    self._publish()
        self.worker = threading.Thread(target=run, name="web-intent-owner", daemon=True)
        self.worker.start()
        self._publish()

    def _alive(self, generation):
        return generation == self.generation and not self.closed.is_set() and not self.state["stopped"]

    def _pause(self, generation):
        self.closed.wait(self.tick)
        return self._alive(generation)

    def _confirm_jog_motion(self, ask, request, plan):
        focus = active_focus()
        with self.lock:
            self._awaiting_motion = self.mode == "real" and not (focus and focus.approved)
            self._awaiting_z = self._awaiting_motion and (focus is not None or request.lines[0].startswith("PULSEZ "))
        try:
            approved = focus.confirm(self.confirm) if focus else ask(request, plan)
        finally:
            with self.lock:
                self._awaiting_motion = False
                self._awaiting_z = False
                while self._z_polling and not self.closed.is_set():
                    self.changed.wait(.05)
        if not approved or self._power_reason():
            return False
        if focus:
            if not focus.valid() or self.closed.is_set() or self.state["stopped"]:
                return False
            if self.z_upper_limit_fitted and (self._z_limits or {}).get("up") is not False:
                raise PermissionError("Z_UPPER_LIMIT")
        self._prepare_jog_motion()
        return True

    def _prepare_jog_motion(self):
        with self.lock:
            # The worker is about to invalidate the ledger for motion. The
            # snapshot uses a cache so it cannot read the file during writes.
            cache = self.adjust_position_cache if self.adjust_sink else self.position_cache
            if cache is not None:
                cache["z_steps"] = None
            self._publish()

    def _zero(self, generation):
        include_z = (self.adjust_sink is None or self.mode == "real") and not (self.state["treatment"] or {}).get("active")
        identity = self._power_identity
        answer = self.confirm.ask_zero(include_z=include_z)
        if answer and self.mode == "real":
            self.refresh_z_limits(after_zero_confirmation=True)
            if self._unowned_z_busy:
                raise IntentError("Z_BUSY", self._power_reason())
            if self.motor_power is not True or identity != self._power_identity:
                raise IntentError("MOTOR_POWER_LOST", self._power_reason() or "供电状态变化，请重新确认归零")
        with self.lock:
            if answer and generation == self.generation and not self.closed.is_set():
                if self._active_sink().set_zero(confirmed=True, include_z=include_z):
                    if self._lost_reference:
                        self._lost_reference = False
                        self._lost_to_motion = False
                        self.state["error"] = None
                    adjustment = self.state["adjustment"]
                    if adjustment is not None:
                        reference = self.adjust_sink.position()
                        self._copy_position(reference, self.position_path)
                        self.adjust_moves = []
                        adjustment.update(base_position=reference.to_dict(), delta_steps=dict(x=0, y=0),
                            delta_mm=dict(x=0, y=0), step="align", cancelling=False,
                            remaining_moves=0, invalidated=False)
                        if self.mode == "real":
                            adjustment["delta_steps"]["z"] = adjustment["delta_mm"]["z"] = 0
                            adjustment.update(last_move=None, moves=[], rollback_blocked=None)
                        if self.state["stopped"]:
                            adjustment.update(return_phase="idle", return_step=-1)
                    self.state["stopped"] = False
                    if self.state["phase"] == "stopped":
                        self.state["phase"] = "idle"
                        if self.mode == "real":
                            self.state["error"] = None
                    self._refresh_positions()
                    treatment = self.state["treatment"]
                    if treatment is not None:
                        treatment["base_position"] = copy.deepcopy(self.position_cache)
                        self._refresh_treatment()
                    self._log("人工参考点已记为零点 · 不执行自动回零")
                    self._save_session()
            else:
                self._log("归零已取消或超时")

    def _request_z_jog(self, args, *, knob_request_id=None):
        from demo.jog_panel import ZJogIntent
        from microcleaning.control_system.planning.stage2_axes import MAX_PULSE_STEPS
        from microcleaning.control_system.planning.stage2_position import Z_MAX_STEPS, Z_MIN_STEPS

        adjustment = self.state["adjustment"]
        if (adjustment is not None and self.mode != "real") or (self.state["treatment"] or {}).get("active"):
            raise IntentError("Z_INDEPENDENT_JOG_ONLY", "Z 轴仅支持独立点动，请先退出微调或人工处理")
        sink = self._active_sink()
        controller = self.adjust_controller or self.controller
        if adjustment is not None and (adjustment["step"] != "align" or adjustment["cancelling"]):
            sink.disarm("ADJUSTMENT_ALIGNMENT_REQUIRED")
            raise IntentError("ADJUSTMENT_ALIGNMENT_REQUIRED", "仅对位步骤允许新的点动")
        try:
            if set(args) != {"direction", "steps"}:
                raise ValueError("Z 点动仅接受 direction 和 steps")
            intent = ZJogIntent(args["direction"], args["steps"], from_knob=knob_request_id is not None)
        except ValueError as exc:
            sink.disarm("INVALID_JOG")
            self._publish()
            raise IntentError("INVALID_JOG", str(exc), 400) from exc
        if not controller.armed:
            raise IntentError("JOG_NOT_ARMED", "请先武装一次，再申请 Z 点动")
        position = sink.position()
        error = None
        if intent.steps > MAX_PULSE_STEPS:
            error = IntentError("JOG_STEPS_OVER_FIRMWARE_CAP", f"单条 PULSEZ 固件上限 {MAX_PULSE_STEPS} 步")
        elif intent.direction == "DOWN" and self.z_soft_limit and self.z_soft_limit.required:
            code, message, _ = self.z_soft_limit.check(position.to_dict(), intent.steps)
            if code:
                error = IntentError(code, message)
        elif position.xy() is None or position.z_steps is None:
            error = IntentError("POSITION_UNKNOWN", "Z 位置未知：请先确认 Z 在最低点并人工归零")
        elif (not intent.from_knob and not Z_MIN_STEPS <= position.z_steps + intent.delta_steps <= Z_MAX_STEPS
                or intent.from_knob and not Z_MIN_STEPS <= position.z_steps <= Z_MAX_STEPS):
            error = IntentError("Z_RANGE", f"目标超出 Z 行程 {Z_MIN_STEPS}–{Z_MAX_STEPS} 步，整条拒绝")
        if error is not None:
            sink.disarm(error.code)
            self._publish()
            raise error
        self._launch(lambda gen: self._jog(gen, intent, knob_request_id=knob_request_id))

    def _request_home_z(self, args):
        # Reserved skeleton for physical-limit Z homing; only lower limit enables homing.
        if args:
            raise IntentError("INVALID_ARGS", "Z 寻零不接受参数", 400)
        if not self.z_lower_limit_fitted:
            raise IntentError("Z_HOME_NOT_ENABLED", "未安装 Z 下限位传感器（z_lower_limit_fitted=false），Z 寻零未启用")
        raise IntentError("Z_HOME_NOT_IMPLEMENTED", "Z 寻零运动逻辑尚未实现，待实体限位联调立项", 501)

    def _jog(self, generation, intent, *, rollback=False, knob_request_id=None):
        from demo import xy_scale
        from demo.jog_panel import ZJogIntent

        xy_steps_per_mm = self._xy_steps_per_mm()
        z_steps_per_mm = xy_scale.Z_STEPS_PER_MM
        is_z = isinstance(intent, ZJogIntent)
        sink = self._active_sink()
        sent = sink.jog(intent)
        with self.lock:
            if generation != self.generation:
                from microcleaning.control_system.planning.stage2_position import mark_unknown
                mark_unknown(self.position_path, run_id=self.session, reason="Stopped; establish reference again")
                if self.adjust_sink:
                    mark_unknown(self.adjust_position_path, run_id=self.session, reason="Stopped during adjustment")
            result = sink.last_result
            completed = sent and generation == self.generation
            at_boundary = result and result.status == "no_motion" and generation == self.generation
            actual_steps = None
            if completed:
                actual_steps = result.actual_steps if result and result.actual_steps is not None else intent.steps
            if is_z:
                label = "Z+ 上" if intent.direction == "UP" else "Z− 下"
                if completed:
                    action = f"{label} 点动 {actual_steps} 步（{xy_scale.format_jog_distance(actual_steps, z_steps_per_mm)}）"
                    if actual_steps != intent.steps:
                        action += f" · 削边：请求 {intent.steps} 步，实际 {actual_steps} 步"
                elif at_boundary:
                    action = f"{label} 点动 0 步（0.00 mm）"
                else:
                    action = f"{label} 点动 {intent.steps} 步"
            elif intent.axis_steps is not None:
                x = intent.dx * intent.axis_steps[0]
                y = intent.dy * intent.axis_steps[1]
                x_mm = f"（{x / xy_steps_per_mm:+.2f} mm）" if completed else ""
                y_mm = f"（{y / self._y_steps_per_mm():+.2f} mm）" if completed else ""
                action = f"合成点动 · X {x:+d} 步{x_mm} / Y {y:+d} 步{y_mm}"
            else:
                direction = " / ".join(("+" if value > 0 else "−") + axis
                    for axis, value in (("X", intent.dx), ("Y", intent.dy)) if value)
                action = f"向 {direction} 点动 {intent.steps} 步"
                if completed:
                    distance = ("XY 配置无效，距离未知" if self.confirm.xy_scale_warning
                                else xy_scale.format_jog_distance(intent.steps,
                                    self._y_steps_per_mm() if intent.dy and not intent.dx else xy_steps_per_mm))
                    if self.xy_profile and intent.dx and intent.dy:
                        distance = f"X {distance} / Y {xy_scale.format_jog_distance(intent.steps, self._y_steps_per_mm())}"
                    action += f"（{distance}）"
            controller = self.adjust_controller or self.controller
            cancelled = controller.workflow_armed and result and result.status == "declined"
            self._motion_cancelled = bool(cancelled)
            if not completed and not at_boundary and not cancelled and controller.arm_mode == "session":
                sink.disarm(", ".join(result.reason_codes) if result else "JOG_EXECUTION_FAILED")
            adjustment = self.state["adjustment"]
            if adjustment is not None:
                if self.mode == "real" and result is not None:
                    move = dict(status=result.status, reason_code=next(iter(result.reason_codes), None),
                                message=result.message, requested_steps=intent.steps,
                                actual_steps=actual_steps if completed or result.status == "failed" else 0)
                    if is_z:
                        move.update(axis="z", direction=intent.direction)
                    else:
                        counts = intent.axis_steps or (intent.steps, intent.steps)
                        move.update(dx=intent.dx * counts[0], dy=intent.dy * counts[1])
                    adjustment["last_move"] = move
                    adjustment["moves"].append(move)
                    if rollback and (getattr(result.motion, "firmware_rejected", False)
                                     or is_z and result.status == "denied" and self.z_soft_limit
                                     and self.z_soft_limit.required):
                        adjustment.update(cancelling=False, remaining_moves=0, rollback_blocked=result.message)
                position = sink.position()
                if position.xy() is None or (is_z and position.z_steps is None):
                    from microcleaning.control_system.planning.stage2_position import mark_unknown
                    mark_unknown(self.position_path, run_id=self.session, reason="Adjustment position uncertain")
                    adjustment["invalidated"] = True
                elif completed:
                    if is_z:
                        self._adjust_delta(0, 0, actual_steps if intent.direction == "UP" else -actual_steps)
                    else:
                        counts = intent.axis_steps or (intent.steps, intent.steps)
                        self._adjust_delta(intent.dx * counts[0], intent.dy * counts[1])
                    if rollback:
                        self.adjust_moves.pop()
                        adjustment["remaining_moves"] = len(self.adjust_moves)
                    else:
                        self.adjust_moves.append(ZJogIntent(intent.direction, actual_steps) if is_z else intent)
            self._refresh_positions()
            # On real links _observe_power owns the latest paired sample.
            # Replaying an earlier READZ after a disconnect can falsely turn
            # an unknown switch back into a reassuring "clear" indication.
            if self.mode == "mock" and self._z_limits_enabled() and is_z and result and getattr(result, "motion", None):
                from microcleaning.control_system.serial.stage2_protocol import Stage2ProtocolError, parse_stage2_reply

                for raw_reply in reversed(getattr(result.motion, "replies", ()) or ()):
                    try:
                        parsed = parse_stage2_reply(raw_reply)
                    except Stage2ProtocolError:
                        continue
                    if parsed.kind == "Z":
                        self._z_limits = self._build_z_limits(up=bool(parsed.z_up), down=bool(parsed.z_down))
                        break
            if completed:
                self.ledger_sequence += 1
            self._refresh_treatment()
            message = result.message if result else ("Mock 点动完成" if sent else "点动未执行")
            if self.mode == "real" and result and result.status == "failed" and generation == self.generation:
                error = result.motion.error if result.motion else None
                detail = str(error) if error is not None else result.message
                self.state.update(stopped=True, phase="stopped", pump=False, confirmation=None, error=detail)
                message = "实机点动失败：" + detail
            knob_jog = None
            if knob_request_id is not None:
                if result and result.knob_session:
                    action += " · 会话内免确认"
                if at_boundary:
                    outcome, actual_steps = "at_boundary", 0
                elif completed:
                    outcome = "full" if actual_steps == intent.steps else "clipped"
                else:
                    outcome = "rejected"
                knob_jog = dict(request_id=knob_request_id, outcome=outcome,
                                requested_steps=intent.steps, actual_steps=actual_steps)
            suffix = " · 已到边，未执行" if at_boundary else (" · 已完成" if completed else " · 未完成")
            self._log(message, operator_message=action + suffix, knob_jog=knob_jog)
            self._save_session()
            if adjustment is not None and rollback and completed and not any(adjustment["delta_steps"].values()):
                cancelled = adjustment["cancel_delta_steps"]
                count = adjustment["cancel_move_count"] - len(self.adjust_moves)
                self._adjust_finish("cancelled")
                self._log(f"人工微调撤销完成 · 原 ΔX {cancelled['x'] / xy_steps_per_mm:+.2f} mm（{cancelled['x']:+d} 步） / "
                    f"ΔY {cancelled['y'] / self._y_steps_per_mm():+.2f} mm（{cancelled['y']:+d} 步） · "
                    f"{count} 次反向点动已确认，Δ 清零，账本未变")

    @staticmethod
    def _target(target_id, source, gx, gy):
        target = dict(id=target_id, source=source, included=True, gx=gx, gy=gy,
            x=gx / 30 * 100, y=gy / 20 * 100, verdicts=[], approved=True, cleaned=False,
            area=None, area_before=MOCK_AREA_BEFORE.get(target_id, MOCK_AREA_BEFORE["T6"]),
            name="人工补标目标" if source == "manual" else "Mock 脚本检出目标")
        Bridge._initial_history(target)
        return target

    def _annotate_target(self, args):
        """Commit one validated manual contour; cancellation never reaches here."""
        from webui.shape_bridge import GeometryError, annotation_fields
        if self.state["phase"] != "review" or self.state["panorama"] is None:
            raise IntentError("INVALID_PHASE", "仅全图审核阶段允许保存补标轮廓")
        target = None
        if "id" in args:
            target_id = args["id"]
            if not isinstance(target_id, str) or not target_id:
                raise IntentError("INVALID_ARGS", "改形状需要已有人工目标编号", 400)
            target = next((t for t in self.state["targets"] if t["id"] == target_id), None)
            if target is None:
                raise IntentError("TARGET_UNKNOWN", "目标不存在", 400)
            if target["source"] != "manual":
                raise IntentError("TARGET_NOT_MANUAL", "仅人工补标目标可以改形状", 403)
        try:
            fields = annotation_fields(args.get("geometry"), self.state["panorama"])
        except GeometryError as exc:
            raise IntentError("INVALID_GEOMETRY", str(exc), 400) from exc
        # Finish every check before changing the ledger. Shape parameters are
        # normalized by the pure geometry module; client-supplied areas/IDs are
        # never copied into target fields.
        if target is None:
            target_id = f"T{len(self.state['targets']) + 1}"
            target = self._target(target_id, "manual", fields["gx"], fields["gy"])
            target.update(fields)
            self.state["targets"].append(target)
            operation = "人工补标"
        else:
            if (target.get("focus") and any(target.get(k) != fields.get(k)
                                            for k in ("shape", "points", "cx", "cy", "r", "gx", "gy"))):
                target.pop("focus")
                target["Z_focus"] = None
                if (self.state["target_focus"] or {}).get("target_id") == target["id"]:
                    self.state["target_focus"] = None
            for key in ("shape", "points", "cx", "cy", "r"):
                target.pop(key, None)
            target.update(fields)
            operation = "人工目标改形状"
        self._initial_history(target)
        self.state["selected"] = target["id"]
        evidence = self.state["panorama"].get("evidence")
        coordinate_label = "Mock 全景坐标换算，非实测标定"
        if evidence in {"real_scan", "mock_scan"}:
            target["coordinate_evidence"] = evidence
            coordinate_label = "按实拍拼图尺度换算" if evidence == "real_scan" else "按模拟拼图尺度换算"
        self._save_session()
        self._log(f"{operation} {target['id']} · {target['shape']} · "
            f"面积 {target['area_before']:.6f} mm² · {coordinate_label}")

    def _panorama_frame(self, caption):
        """Deterministic illustration, not stitched camera pixels or inference.

        The sixth spot is deliberately absent from the detected list so an
        operator can mark it in the lower straight groove at (17.4, 11.9) mm.
        Seams illustrate stitching; 255 frames is scripted metadata only.
        """
        cleared = {t["id"] for t in self.state["targets"]
            if t["verdicts"] and t["verdicts"][-1]["passed"]}
        spots = [("T1", 360, 240), ("T2", 792, 208), ("T3", 729.6, 384),
                 ("T4", 888, 496), ("T5", 408, 560), ("T6", 696, 476)]
        stains = "".join(f'<ellipse cx="{x}" cy="{y}" rx="19" ry="13" fill="#454545" opacity=".7"/>'
            for target_id, x, y in spots if target_id not in cleared)
        svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="800" viewBox="0 0 1200 800" preserveAspectRatio="none">
<defs><radialGradient id="surface" cx="40%" cy="35%" r="90%"><stop stop-color="#8f8f8f"/><stop offset="1" stop-color="#626262"/></radialGradient>
<linearGradient id="part" x2=".8" y2="1"><stop stop-color="#9d9d9d"/><stop offset="1" stop-color="#848484"/></linearGradient></defs>
<rect width="1200" height="800" fill="url(#surface)"/>
<rect x="192" y="104" width="792" height="576" rx="18" fill="url(#part)" stroke="#b2b2b2" stroke-width="2"/>
<g fill="#282828" opacity=".35"><rect x="239.52" y="219.2" width="696.96" height="28.8" rx="6"/>
<rect x="239.52" y="461.12" width="696.96" height="28.8" rx="6"/>
<rect x="556.32" y="150.08" width="27.72" height="483.84" rx="6"/></g>
<g fill="none" stroke="#555" stroke-width="3"><circle cx="319" cy="332" r="32"/><circle cx="778" cy="343" r="32"/></g>
{stains}<path d="M400 0V800 M800 0V800 M0 266.67H1200 M0 533.33H1200" stroke="#333" opacity=".2" stroke-width="2" stroke-dasharray="12 5"/>
<rect x="14" y="752" width="650" height="34" rx="6" fill="#0a0a0c" opacity=".86"/>
<text x="28" y="776" fill="#f2f3f5" font-family="serif" font-size="20">{caption}</text></svg>'''
        return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")

    def _detect(self, generation):
        started = time.monotonic()
        with self.lock:
            if not self._alive(generation):
                return
            self.state.update(phase="scanning", step=0, selected=None, targets=[], report=None,
                panorama=None, rounds=[], current_round=0, recheck=None, frame=None, focus=None,
                adjustment_history=[], treatment=None, scan=None, target_focus=None, workflow=None)
            if self.mode == "real":
                self.state["evidence"] = "mock"
            self.manual_contexts.clear()
            self._publish()
        if not self._pause(generation):
            return
        if not self._pause(generation):
            return
        with self.lock:
            if not self._alive(generation):
                return
            coordinates = [(9.0, 6.0), (19.8, 5.2), (18.24, 9.60), (22.2, 12.4), (10.2, 14.0)]
            self.state["targets"] = [self._target(f"T{i}", "detected", gx, gy)
                for i, (gx, gy) in enumerate(coordinates, 1)]
            panorama = dict(frame=self._panorama_frame("MOCK 全图 · 拼接示意 · 非实物效果"),
                range_mm=dict(width=30, height=20), frame_count=255, duration_seconds=240,
                duration_evidence="synthetic_ui_scenario", generated_elapsed_seconds=round(time.monotonic() - started, 3),
                coordinate_system="全图坐标 mm · 原点 = 左上标定点 · X 向右 / Y 向下",
                width_px=1200, height_px=800, seams_are_illustrative=True,
                evidence="synthetic_ui_scenario", physical_effect_verified=False)
            self.state.update(panorama=panorama, frame=panorama["frame"])
            self.dataset_sources = {"panorama_before": panorama["frame"], "panorama_after": None}
            self.state.update(phase="review", step=2)
            self._save_session()
            self._log("Mock 扫描脚本登记 T1–T5 · 255 帧 / 约 4 分钟是合成场景元数据，非实测采集")

    @staticmethod
    def _scan_frame_url(scan_id):
        return f"/api/scans/{scan_id}/panorama_preview.png"

    def _save_scan_checkpoint(self, scan_id=None, message=None):
        if self.mode == "mock":
            self._save_session()
            return
        from demo.capture_store import _write_json
        notice = self.root / "real_scan_notice.json"
        if scan_id:
            _write_json(notice, dict(status="failed", failed_run_id=scan_id,
                                     failure_message=message or "上次扫描中断，请核对位置后重新扫描"))
        elif self.state.get("workflow"):
            self._save_session()
        elif notice.exists():
            _write_json(notice, {})

    def _prefocus_reason(self, requirements):
        # The optional soft-limit policy owns descent authorization. Do not
        # invent a fitted switch when running on the upper-switch-only board.
        if not requirements.get("down_ready", requirements["lower_limit_fitted"]):
            return requirements.get("down_reason") or "Z 下限位未装，下行尚未放行。可人工跳过对焦"
        if not self.position_cache.get("known") or self.position_cache.get("z_steps") is None:
            return "请在扫描起点人工对位并归零"
        if self._z_limits_enabled() and (self._z_limits or {}).get("up") is True:
            return "Z 上限位已触发，请先检查设备"
        if not requirements["camera_ready"]:
            return "对焦需要真实相机画面，请检查连接"
        if not requirements["z_window_ready"]:
            return f"请先粗调 Z 到 {requirements['min_z_um']:g}–{requirements['max_z_um']:g} µm"
        if not requirements["armed_session"] or not self.controller.workflow_armed:
            return "请先启用流程武装，再确认本次对焦"
        return ""

    def _request_scan_focus(self, args, *, skip):
        if args or self.state["phase"] != "live" or self.state["treatment"]:
            raise IntentError("FOCUS_PHASE", "请在新一轮扫描前打开实时画面")
        position = self.sink.position()
        if position.xy() is None or position.z_steps is None or not position.reference_epoch:
            raise IntentError("POSITION_UNKNOWN", "请在扫描起点人工对位并归零")
        reason = self._prefocus_reason(self._focus_requirements())
        if skip:
            previous = self.state["scan_focus"] or {}
            attempt = secrets.token_hex(12)
            record = dict(status="skipped", attempt_id=attempt, target_id="@scan",
                message="已人工跳过对焦，扫描将保持当前 Z 高度", reason="operator_skip",
                skipped_at=evidence_store.utc(), evidence="operator_skip", physical_effect_verified=False,
                previous={key: previous.get(key) for key in
                          ("status", "reason", "message", "attempt_id", "record", "record_sha256")},
                preflight_reason=reason, z_focus_um=None, Z_focus=None, samples=[],
                xy_target_steps=list(position.xy()), z_steps=position.z_steps,
                reference_epoch=position.reference_epoch)
            from demo.capture_store import _write_json
            try:
                path = self.root / "focus" / f"{attempt}.json"
                path.parent.mkdir(parents=True, exist_ok=True)
                _write_json(path, record)
                record.update(record=path.relative_to(self.root).as_posix(),
                              record_sha256=evidence_store.digest(path))
            except OSError as exc:
                raise IntentError("FOCUS_RECORD", "无法保存跳过记录，请检查存储后重试") from exc
            self.state["scan_focus"] = record
            self._log(record["message"])
            return
        if reason:
            raise IntentError("SCAN_FOCUS_BLOCKED", reason)
        if not self.controller.workflow_activity():
            raise IntentError("JOG_NOT_ARMED", "请重新启用流程武装")
        self.state["scan_focus"] = dict(status="focusing", scope="autofocus", message="请确认本次扫描起点对焦",
                                        Z_focus=None, xy_target_steps=list(position.xy()))
        self._launch(lambda gen: self._focus_target(gen, {"id": "@scan"}, position.xy(),
                                                     scan_origin=position))

    @staticmethod
    def _same_scan_origin(position, focus):
        return (focus.get("status") in ("focused", "skipped") and position.xy() is not None
                and list(position.xy()) == focus.get("xy_target_steps")
                and position.reference_epoch and position.reference_epoch == focus.get("reference_epoch")
                and position.z_steps is not None and position.z_steps == focus.get("z_steps"))

    def _request_scan(self, args):
        from demo.xy_scan import find_out_of_range_tile, parse_xy_travel_box_steps, plan_scan, scan_footprint

        if self._cal_focus_in_progress or (self.state.get("calibration") or {}).get("wizard"):
            raise IntentError("CALIBRATION_ACTIVE", "请先结束标定，回到样品起点重新对焦")
        size = args.get("size_mm", 3)
        focus_first = args.get("focus_first", False)
        if (set(args) - {"size_mm", "focus_first"} or type(focus_first) is not bool
                or type(size) is not int or size not in (3, 5)):
            raise IntentError("SCAN_RANGE", "请选择 3×3 mm 或 5×5 mm", 400)
        position = self.sink.position()
        origin = position.xy()
        # Legacy direct scans have no pre-scan choice. A live choice cannot
        # be bypassed by dropping the focus_first field on a retry.
        scan_focus = copy.deepcopy(self.state["scan_focus"])
        if (focus_first or scan_focus) and not self._same_scan_origin(position, scan_focus or {}):
            if self.state["phase"] == "review":
                raise IntentError("STALE_SCAN_FOCUS", "已离开原扫描起点，请开始新一轮并重新确认对焦")
            raise IntentError("STALE_SCAN_FOCUS", "请在当前起点重新对焦或人工确认跳过")
        if origin is None:
            raise IntentError("POSITION_UNKNOWN", "扫描前请先人工对位并归零")
        if scan_focus and not self.controller.workflow_armed:
            raise IntentError("SCAN_NOT_ARMED", "请先启用流程武装，再开始扫描")
        if not self.controller.armed or self.controller.arm_mode != "session":
            raise IntentError("SCAN_NOT_ARMED", "扫描前请启用持续武装，并确认本次扫描")
        if self.mode == "real" and (self._camera_provider is None or self._camera_provider.preview() is None):
            raise IntentError("SCAN_CAMERA_REQUIRED", "扫描需要真实相机新帧，请检查相机连接和实时画面")
        try:
            config = self._scan_config
            if not isinstance(config, dict):
                raise ValueError("scan 必须为对象")
            signs = (config.get("x_direction", 1), config.get("y_direction", -1))
            if any(type(sign) is not int or sign not in (-1, 1) for sign in signs):
                raise ValueError("扫描的轴方向必须是 +1 或 -1")
            travel_box = parse_xy_travel_box_steps(config.get("xy_travel_box_steps"))
            steps_per_mm = self._xy_steps_per_mm(strict=True)
            plan = plan_scan(size, size, overlap=config.get("overlap", 0.2),
                             steps_per_mm=steps_per_mm, **self._scan_scales())
        except (TypeError, ValueError) as exc:
            raise IntentError("SCAN_CONFIG", str(exc), 400) from exc
        if travel_box is not None:
            out = find_out_of_range_tile(plan, origin, travel_box, x_direction=signs[0], y_direction=signs[1])
            if out is not None:
                tile, target_x, target_y = out
                raise IntentError(
                    "SCAN_OUT_OF_RANGE",
                    f"扫描格 #{tile.index}（第 {tile.index + 1}/{plan.total} 格，行 {tile.row + 1} 列 {tile.column + 1}）"
                    f"目标坐标 ({target_x}, {target_y}) 步超出配置行程范围 "
                    f"X[{travel_box[0]}, {travel_box[1]}] Y[{travel_box[2]}, {travel_box[3]}] 步，已拒绝扫描（零串口写入）",
                )
        footprint = scan_footprint(plan, x_direction=signs[0], y_direction=signs[1], origin_xy=origin)

        # Bind the preflight, including the arm generation, before handing off to the worker.
        frozen_scan = copy.deepcopy(config)
        mode, camera, power = self.mode, self._camera_provider, self._power_identity

        def run_scan(generation):
            if (mode != self.mode or camera is not self._camera_provider
                    or frozen_scan != self._scan_config or power != self._power_identity):
                self.controller.disarm("SCAN_PREFLIGHT_CHANGED")
                raise IntentError("SCAN_STALE", "扫描配置、相机或供电已变化，请核实位置并重新武装")
            if self.sink.position() != position or grant != self.controller.session_grant:
                raise IntentError("SCAN_STALE", "扫描起点或武装已变化，请重新确认")
            try:
                self._scan(generation, plan, signs, frozen_scan=frozen_scan, mode=mode, camera=camera,
                           power=power, footprint=footprint, scan_focus=scan_focus)
            except Exception as exc:
                # Only roll back an unfinished scan view. A concurrent stop
                # owns its own phase. Keep any partial files for diagnosis.
                with self.lock:
                    if self._alive(generation) and self.state["phase"] == "scanning":
                        run_id = self.state["workflow"]["run_id"]
                        message = f"扫描失败，请检查存储后重新扫描（{exc}）"
                        self.state["scan"].update(status="failed", failed_run_id=run_id, failure_message=message)
                        self.state.update(phase="live", step=1, workflow=None, panorama=None, frame=None)
                        self.dataset_sources = {}
                        try:
                            self._save_scan_checkpoint(run_id, message)
                        except OSError as write_error:
                            self._log(f"扫描失败记录未能保存（{write_error}）")
                raise  # Retain the normal worker error path.

        # A legacy caller may already have a live continuous grant. Promote
        # it only after this bridge has validated an actual six-step scan.
        if not self.controller.workflow_activity(begin=not scan_focus):
            raise IntentError("SCAN_NOT_ARMED", "扫描前请重新持续武装")
        grant = self.controller.session_grant
        self._launch(run_scan)

    def _scan(self, generation, plan, signs, *, frozen_scan, mode, camera, power,
              footprint=None, scan_focus=None):
        import cv2

        from demo.jog_panel import JogIntent
        from demo.mv_camera import MindVisionFrames
        from demo.xy_scan import MockScanCamera, execute_scan, scan_footprint

        scan_id = secrets.token_hex(12)
        directory = self.root / "scans" / scan_id
        evidence = "real_scan" if mode == "real" else "mock_scan"
        mock_camera = MockScanCamera(plan) if mode == "mock" else None
        initial = self.sink.position()
        origin = initial.xy()
        if footprint is None and origin is not None:
            footprint = scan_footprint(plan, x_direction=signs[0], y_direction=signs[1], origin_xy=origin)
        with self.lock:
            if not self._alive(generation) or origin is None:
                return
            if scan_focus and not self._same_scan_origin(self.sink.position(), scan_focus):
                raise IntentError("STALE_SCAN_FOCUS", "起点已变化，请重新对焦或人工跳过")
            self.state.update(phase="scanning", step=0, selected=None, targets=[], report=None,
                panorama=None, rounds=[], current_round=0, recheck=None, frame=None, focus=None,
                adjustment_history=[], treatment=None, error=None, target_focus=None,
                workflow=dict(run_id=scan_id, started_at=time.time(), stage="ready", report=None, error=None,
                              session=self.session, reference_epoch=self.sink.position().reference_epoch,
                              visits=[], decisions=[], page=2, adaptive=self._focus_config.search_mode == "adaptive"),
                scan=dict(done=0, successful=0, missing=0, total=plan.total, status="scanning",
                          footprint=footprint, rows=plan.rows, columns=plan.columns))
            self.manual_contexts.clear()
            self.dataset_sources = {}
            if scan_focus:
                self.state["workflow"].update(order="focus_first", scan_focus=scan_focus,
                                              page=2, formal=True)
                self.state["scan"]["fixed_z_steps"] = scan_focus["z_steps"]
            # Invalidate the old review before writing any new tiles. If later
            # storage fails too, a restart still sees an interrupted scan.
            self._save_scan_checkpoint(scan_id)
            self._publish()

        abort_message = ""

        def permit():
            # Called again inside the dispatch guard. Cached preview only, no SDK or bridge lock.
            nonlocal abort_message
            if abort_message:
                return False
            if self.mode != mode or self._scan_config != frozen_scan:
                abort_message = "扫描模式、方向或行程配置已变化，请重新核对范围"
            elif self._power_identity != power or self._power_reason():
                abort_message = self._power_reason() or "供电记录变化，请核实位置并重新归零"
            elif camera is not self._camera_provider or (mode == "real" and camera.preview() is None):
                abort_message = "扫描相机信号中断，请检查相机后重新开始"
            return not abort_message

        run = FocusRun(self.controller, initial, [
            ("实机" if self.mode == "real" else "模拟") + " · 仅授权本次 XY 扫描",
            f"{plan.columns} 列 × {plan.rows} 行，共 {plan.total} 格，蛇形连续移动。",
            f"起点 {origin[0]}、{origin[1]} 步，范围 X {footprint['x_offset_steps']:+}、Y {footprint['y_offset_steps']:+} 步。",
            "请核实整个范围的净空。逐段复查，可随时停止。",
        ], scope="scan", run_id=scan_id, permit=permit)
        segment_declined = False

        def cancelled():
            with self.lock:
                if (segment_declined or not self._alive(generation) or not run.valid()
                        or self._power_reason() or self.sink.position() != run.expected):
                    return True
                if scan_focus:
                    current = self.sink.position()
                    if (current.xy() is None or current.z_steps != scan_focus["z_steps"]
                            or current.reference_epoch != scan_focus["reference_epoch"]):
                        return True
                return False

        def move_to(tile):
            nonlocal segment_declined, abort_message
            current = self.sink.position().xy()
            if current is None or cancelled():
                return False
            target = (origin[0] + signs[0] * tile.x_steps, origin[1] + signs[1] * tile.y_steps)
            x, y = (value - before for value, before in zip(target, current))
            if not (x or y):
                return True
            with run.segment():
                self._jog(generation, JogIntent((x > 0) - (x < 0), (y > 0) - (y < 0),
                                               max(abs(x), abs(y)), axis_steps=(abs(x), abs(y))))
            after = self.sink.position()
            result = self.sink.last_result
            if (result is None or result.status != "sent" or after.xy() != target
                    or after.reference_epoch != initial.reference_epoch or after.z_steps != initial.z_steps):
                segment_declined = True
                codes = result.reason_codes if result else ()
                if "Z_UPPER_LIMIT" in codes or "Z_LIMIT" in codes:
                    abort_message = "Z 限位触发或未知，扫描已停止，请检查限位状态"
                elif not abort_message and result and result.status == "declined":
                    abort_message = "扫描已中断，本次未获确认或已超时，请重新核对起点"
                # A rejected post-ARM dispatch already put the UI into stopped.
                # Preserve the protocol error in the log and translate only this refusal.
                with self.lock:
                    if (generation == self.generation and self.state["stopped"]
                            and "JOG_AUTHORIZATION_REVOKED" in str(self.state.get("error"))):
                        abort_message = abort_message or "本次扫描授权已撤销，请核实位置后重新武装"
                        self.state["error"] = abort_message
                return False
            run.expected = after
            return not cancelled()

        def capture(tile):
            nonlocal abort_message
            if mock_camera is not None:
                frame = mock_camera.capture(tile)
                self._publish_scan_preview(frame, "mock", scan_id)
                return frame
            try:
                sample = camera.refresh_capture_frame(timeout=min(self.timeout, 3.0), full_resolution=True)
                frame = sample.frame
                if getattr(frame, "ndim", 0) not in (2, 3):
                    raise ValueError("相机帧无效")
            except Exception:
                if tile.index == 0 or camera.preview() is None:
                    abort_message = "扫描未取得起点图像或相机已掉线，请检查画面后重试"
                raise
            if frame.shape[:2] != (plan.frame_height_px, plan.frame_width_px):
                abort_message = "扫描相机分辨率与标定不符，请检查相机设置"
                raise ValueError(f"实机帧尺寸 {frame.shape[1]}×{frame.shape[0]} 与标定不一致")
            return frame if frame.ndim == 2 else cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

        def progress(record):
            with self.lock:
                self.state["scan"].update(record, done=record["completed"], successful=record["captured"])
                self._publish()

        result = execute_scan(plan, directory, move_to=move_to, capture=capture,
                              cancelled=cancelled, on_progress=progress, evidence=evidence,
                              physical_effect_verified=isinstance(camera, MindVisionFrames))
        manifest = result.manifest
        if abort_message:
            if not (self._motion_cancelled and not run.approved):
                self.controller.disarm("SCAN_INTERRUPTED")
            manifest["interruption"] = abort_message
        manifest.update(authorization="scan_run", confirmation_count=int(run.prompted),
                        run_approved=run.approved, segments_attempted=run.count)
        run.approved = False
        manifest.update(scan_id=scan_id, stage_origin_steps=dict(x=origin[0], y=origin[1]),
                        stage_directions=dict(x=signs[0], y=signs[1]),
                        footprint=scan_footprint(plan, x_direction=signs[0], y_direction=signs[1], origin_xy=origin))
        if self.xy_profile:
            manifest["xy_profile_version"] = self.xy_profile["version"]
        if scan_focus:
            manifest.update(fixed_z_steps=scan_focus["z_steps"], scan_focus_id=scan_focus["attempt_id"],
                            scan_focus_status=scan_focus["status"])
        temporary = result.manifest_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(result.manifest_path)
        sources = scan_inventory(directory)
        with self.lock:
            if manifest["frame_count"]:
                keys = ("range_mm", "width_px", "height_px", "coordinate_system", "frame_count",
                        "evidence", "physical_effect_verified")
                panorama = {name: manifest[name] for name in keys}
                panorama.update(frame=self._scan_frame_url(scan_id), artifact_id=scan_id,
                                stage_origin_steps=manifest["stage_origin_steps"],
                                stage_directions=manifest["stage_directions"],
                                canvas_origin_mm=manifest["canvas_origin_mm"],
                                tile_size_px=dict(width=plan.frame_width_px, height=plan.frame_height_px),
                                steps_per_mm=plan.steps_per_mm)
                if self.xy_profile:
                    panorama.update(y_steps_per_mm=plan.y_steps_per_mm, xy_profile_version=self.xy_profile["version"])
                self.state.update(panorama=panorama, frame=panorama["frame"], evidence=evidence)
                self.dataset_sources = {"panorama_before": str(result.panorama_path), "panorama_after": None}
                if self._alive(generation) and not manifest["stopped"]:
                    self.state["targets"] = self.target_provider.detect(panorama, manifest)
                    self.state.update(phase="review", step=2)
                    if scan_focus:
                        self.state["workflow"]["page"] = 3
            if self._alive(generation) and (manifest["stopped"] or not manifest["frame_count"]):
                self.state.update(phase="live", step=1,
                    error=abort_message or ("扫描已中断，请核对位置和武装后重新扫描" if manifest["stopped"]
                                            else "扫描未取得有效图像，请检查相机"))
            self.state["scan"].update(artifact_id=scan_id, source_sha256=sources,
                                      uncovered_pixel_count=manifest["uncovered_pixel_count"])
            if manifest["uncovered_pixel_count"]:
                self._log(f"扫描存在未覆盖区域 · {manifest['uncovered_pixel_count']} 个透明像素")
            self._save_scan_checkpoint()
            self._log(f"扫描已记录 · {manifest['frame_count']}/{plan.total} 格取图 · {evidence}")

    def _focus_requirements(self):
        from demo.jog_panel import Z_STEPS_PER_MM
        from microcleaning.control_system.planning.stage2_position import Z_MIN_STEPS, Z_MAX_STEPS

        panorama = self.state["panorama"] or {}
        z_steps = self.position_cache.get("z_steps")
        z_um = None if z_steps is None else z_steps * 1000 / Z_STEPS_PER_MM
        half = self._focus_config.search_half_window_um
        lower = Z_MIN_STEPS * 1000 / Z_STEPS_PER_MM + half
        upper = Z_MAX_STEPS * 1000 / Z_STEPS_PER_MM - half
        camera = self._camera_provider
        down_reason = ""
        policy = self.z_soft_limit
        if policy and (policy.required or not self.z_lower_limit_fitted):
            # Budget the entire window and the planner's largest single
            # command. Never chop a command to fit a smaller descent cap.
            code, down_reason, remaining = policy.check(self.position_cache)
            if policy.enabled:
                lower += policy.floor_steps * 1000 / Z_STEPS_PER_MM
                half_steps = math.ceil(half * Z_STEPS_PER_MM / 1000)
                largest = math.ceil(min(2 * half, self._focus_config.max_move_um) * Z_STEPS_PER_MM / 1000)
                if not code and remaining < half_steps:
                    down_reason = f"对焦至少需向下 {half_steps} 步，当前余量 {remaining} 步，请核对最低点和高度"
                elif not code and largest > policy.max_down_steps:
                    down_reason = (f"对焦单次最多需要 {largest} 步，软件上限 {policy.max_down_steps} 步，"
                                   f"当前下行余量 {remaining} 步")
        down_reason = self._power_reason() or down_reason
        return dict(down_ready=not down_reason, down_reason=down_reason,
                    scan_ready=bool(panorama.get("stage_origin_steps") and panorama.get("canvas_origin_mm")),
                    camera_ready=self.mode == "mock" or camera is not None and camera.preview() is not None,
                    lower_limit_fitted=self.mode == "mock" or self.z_lower_limit_fitted,
                    z_window_ready=z_um is not None and lower <= z_um <= upper,
                    min_z_um=lower, max_z_um=upper,
                    armed_session=self.controller.armed and self.controller.arm_mode == "session")

    def _request_target_focus(self, args, *, position_only=False):
        if set(args) != {"id"} or not isinstance(args["id"], str):
            raise IntentError("INVALID_ARGS", "需要已纳入的目标编号", 400)
        if self.state["phase"] != "review" or self.state["selected"] != args["id"]:
            raise IntentError("FOCUS_TARGET_REQUIRED", "请先选中一个已纳入的审核目标")
        target = self._treatment_target(args)
        if not target["included"]:
            raise IntentError("FOCUS_TARGET_EXCLUDED", "目标已排除，请先纳入审核清单")
        self._refresh_positions()
        requirements = self._focus_requirements()
        if not requirements["scan_ready"]:
            raise IntentError("FOCUS_SCAN_REQUIRED", "请先从扫描拼接获得目标位坐标")
        w = self.state.get("workflow") or {}
        fixed = w.get("scan_focus")
        if position_only != bool(fixed):
            raise IntentError("FOCUS_ORDER", "当前流程请沿用本轮扫描的对焦顺序")
        if fixed:
            if (w.get("session") != self.session or w.get("page") != 4
                    or fixed.get("status") not in ("focused", "skipped")
                    or fixed.get("reference_epoch") != self.sink.position().reference_epoch):
                raise IntentError("STALE_REFERENCE", "请进入本轮人工微调，参考点已变时请开始新一轮")
            if self.sink.position().z_steps != fixed["z_steps"]:
                raise IntentError("STALE_SCAN_Z", f"请核对安全高度并手动回到扫描 Z {fixed['z_steps']} 步")
        elif not requirements.get("down_ready", requirements["lower_limit_fitted"]):
            raise IntentError("FOCUS_Z_LOWER_LIMIT", requirements.get("down_reason") or
                              "对焦需 Z 双向运动，当前未确认安装 Z 下限位")
        if not requirements["camera_ready"]:
            raise IntentError("FOCUS_CAMERA_REQUIRED", "对焦需要真实相机新帧")
        if self.sink.position().xy() is None or self.sink.position().z_steps is None:
            raise IntentError("POSITION_UNKNOWN", "请人工归零，建立 XYZ 参考点")
        if not fixed and not requirements["z_window_ready"]:
            raise IntentError("FOCUS_Z_WINDOW", f"请粗调 Z 到 {requirements['min_z_um']:g}–{requirements['max_z_um']:g} µm")
        if fixed and not self.controller.workflow_armed:
            raise IntentError("JOG_NOT_ARMED", "请先启用流程武装，再定位到目标")
        if not requirements["armed_session"]:
            raise IntentError("JOG_NOT_ARMED", "请先持续武装，再移到目标并对焦")
        panorama = self.state["panorama"]
        scale = panorama["steps_per_mm"]
        stage = panorama["stage_origin_steps"]
        directions = panorama["stage_directions"]
        offset = panorama["canvas_origin_mm"]
        destination = (stage["x"] + directions["x"] * round((target["gx"] + offset["x"]) * scale),
                       stage["y"] + directions["y"] * round((target["gy"] + offset["y"]) * panorama.get("y_steps_per_mm", scale)))
        current = self.sink.position().xy()
        if sum(abs(wanted - actual) for wanted, actual in zip(destination, current)) > self._focus_config.max_xy_travel_pulses:
            raise IntentError("FOCUS_XY_TRAVEL", "目标超过本次移位预算，请先用点动移近再对焦")
        if w.get("reference_epoch") and w["reference_epoch"] != self.sink.position().reference_epoch:
            raise IntentError("STALE_REFERENCE", "扫描参考点已变，请重新扫描")
        if fixed:
            self._publish_target_focus(target, "positioning", "移到目标，等待各段运动确认")
        else:
            self._publish_target_focus(target, "positioning", "请确认本次移位与对焦", scope="autofocus")
        self._save_session()
        self._launch(lambda generation: self._focus_target(generation, target, destination, fixed=fixed))

    def _publish_target_focus(self, target, status, message, **details):
        focus = dict(target_id=target["id"], status=status, message=message, Z_focus=None, **details)
        if status == "focused":
            focus["Z_focus"] = details["z_focus_um"]
        target["focus"] = focus
        target["Z_focus"] = focus["Z_focus"]
        self.state["target_focus"] = focus
        self._publish()

    def _focus_target(self, generation, target, destination, *, scan_origin=None, fixed=None):
        from demo.autofocus import FocusSourceError, run_focus
        from demo.jog_panel import JogIntent, ZJogIntent, Z_STEPS_PER_MM
        from demo.workflow_focus import WorkflowFocusSource

        config = self._focus_config
        evidence = "camera_focus" if self.mode == "real" else "mock_focus"
        sample_settings = None
        camera = self._camera_provider
        light = self.light_controller.snapshot()
        start_light = (light["enabled"], light["percent"])

        origin = scan_origin or self.sink.position()
        run = None
        progress = {}
        mode, power = self.mode, self._power_identity
        deadline = self.maintenance_until if self._cal_focus_in_progress else None
        blocked = None

        def permitted():
            # Re-evaluated inside the motion dispatch guard. Cache reads only.
            nonlocal blocked
            if blocked:
                return False
            if deadline is not None and (self.maintenance_until != deadline or time.monotonic() >= deadline):
                blocked = ("FOCUS_PIN_EXPIRED", "维护授权过期，请重新输入 PIN 并核实位置")
            elif self.mode != mode or self._camera_provider is not camera:
                blocked = ("FOCUS_CAMERA_CHANGED", "相机或运行模式已变化，请重新核实画面")
            elif self._power_identity != power or self._power_reason():
                blocked = ("MOTOR_POWER_REFERENCE_LOST", self._power_reason() or "供电参考变化，请重新核实位置")
            elif mode == "real":
                try:
                    if camera is None or camera.preview() is None:
                        blocked = ("FOCUS_CAPTURE", "相机信号中断，请检查连接")
                    elif sample_settings is not None and hasattr(camera, "capture_settings"):
                        if camera.capture_settings() != sample_settings:
                            blocked = ("FOCUS_SETTINGS_CHANGED", "对焦期间曝光或增益已变化，请重试")
                except (RuntimeError, OSError, ValueError):
                    blocked = ("FOCUS_CAPTURE", "相机状态未知，请检查连接")
            return not blocked

        if not fixed:
            z_start = origin.z_steps * 1000 / Z_STEPS_PER_MM if origin.z_steps is not None else None
            xy = "保持扫描起点 XY 不动" if scan_origin else f"先移到目标 XY {destination[0]}、{destination[1]} 步"
            run = FocusRun(self.controller, origin, [
                ("实机" if self.mode == "real" else "模拟") + " · 仅授权本次自动对焦",
                f"{xy}，可在范围内折返补采、回焦复拍或退回起点。",
                f"起始 Z {z_start} µm，搜索范围 ±{config.search_half_window_um:g} µm。",
                "确认后连续移动，每段仍检查安全条件。可随时停止。",
            ], permit=permitted)
        observations = FocusFrames(self.root / "focus-stacks" / run.run_id
                                   if run and mode == "real" and self._save_focus_stack else None)

        def cancelled():
            with self.lock:
                return generation != self.generation or self.closed.is_set()

        def publish(stage, segment, total, z_um, samples, return_z_um=None):
            if not run:
                return
            best = max(samples, key=lambda row: row["score"], default=None)
            with self.lock:
                if not self._alive(generation):
                    return
                progress.update(stage=stage, segment=segment, total_segments=total,
                                activity=activity(stage, samples), peak_z_um=best["z_um"] if best else None,
                                current_z_um=z_um, best_z_um=return_z_um if return_z_um is not None else
                                (best["z_um"] if best else None))
                current = self.state["scan_focus" if scan_origin else "target_focus"]
                # Keep native-tile signatures in the final evidence, out of repeated chart updates.
                chart = [{k: row[k] for k in ("phase", "z_um", "score", "action") if k in row}
                         for row in samples]
                current.update(**progress, samples=chart, scope="autofocus")
                if run.approved:
                    current["message"] = "正在自动对焦，可随时停止"
                self._publish()

        def check_run():
            if not run:
                return
            if cancelled():
                raise FocusSourceError("stop_requested")
            if self._power_reason():
                raise FocusSourceError("MOTOR_POWER_LOST", self._power_reason())
            if not run.valid():
                if blocked:
                    raise FocusSourceError(*blocked)
                raise FocusSourceError("JOG_NOT_ARMED")
            if self.sink.position() != run.expected:
                raise FocusSourceError("POSITION_CHANGED")

        def move(intent):
            if cancelled() or not self.controller.armed:
                raise FocusSourceError("JOG_NOT_ARMED", "运动已停止或武装已解除")
            check_run()
            with run.segment() if run else nullcontext():
                self._jog(generation, intent)
            result = self.sink.last_result
            if result is None or result.status != "sent":
                if blocked:
                    raise FocusSourceError(*blocked)
                reason = result.reason_codes[0] if result is not None and result.reason_codes else "FOCUS_MOVE_FAILED"
                raise FocusSourceError(reason, result.message if result is not None else "没有运动回执")
            if run:
                after = self.sink.position()
                if not after.known or after.reference_epoch != origin.reference_epoch:
                    raise FocusSourceError("POSITION_CHANGED")
                run.expected = after
                check_run()

        def capture():
            nonlocal sample_settings
            check_run()
            try:
                shot = camera.refresh_capture_frame(timeout=config.frame_timeout_seconds,
                                                    full_resolution=config.search_mode == "robust")
            except Exception as exc:
                raise FocusSourceError("FOCUS_CAPTURE", "相机取帧失败或超时，请检查连接后重试") from exc
            check_run()
            if sample_settings is None:
                sample_settings = (shot.exposure_us, shot.gain)
            light = self.light_controller.snapshot()
            if ((shot.exposure_us, shot.gain) != sample_settings
                    or (light["enabled"], light["percent"]) != start_light):
                raise FocusSourceError("FOCUS_SETTINGS_CHANGED", "对焦期间曝光、增益或照明已变化，请重试")
            observations.observe(shot, run.expected.z_steps)
            check_run()
            return shot.frame

        def jog_z(direction, steps):
            move(ZJogIntent(direction, steps))

        result = dict(samples=[], moves=[])
        try:
            if scan_origin:
                current = self.sink.position()
                if (current.xy() != destination or current.z_steps != scan_origin.z_steps
                        or current.reference_epoch != scan_origin.reference_epoch):
                    raise FocusSourceError("POSITION_UNKNOWN", "扫描起点已变化，请重新确认")
                reason = self._prefocus_reason(self._focus_requirements())
                if reason:
                    raise FocusSourceError("SCAN_FOCUS_BLOCKED", reason)
            elif not fixed and self.z_soft_limit and self.z_soft_limit.required:
                with self.lock:
                    self._refresh_positions()
                    ready = self._focus_requirements()
                if not ready["down_ready"] or not ready["z_window_ready"]:
                    raise FocusSourceError("FOCUS_Z_LOWER_LIMIT", ready["down_reason"] or "当前高度不足以对焦")
            check_run()
            xy_segment = 0
            if run and not scan_origin:
                xy_total = sum(math.ceil(abs(t - p) / config.max_xy_step_pulses)
                               for t, p in zip(destination, origin.xy()))
            # Origin focus can never reposition the XY stage.
            for axis, target_steps in enumerate(() if scan_origin else destination):
                current = self.sink.position().xy()
                if current is None:
                    raise FocusSourceError("POSITION_UNKNOWN", "无法确认 XY 位置")
                remaining = target_steps - current[axis]
                while remaining:
                    signed = max(-config.max_xy_step_pulses, min(config.max_xy_step_pulses, remaining))
                    direction = 1 if signed > 0 else -1
                    if run:
                        xy_segment += 1
                        publish("positioning", xy_segment, xy_total, z_start, [])
                    move(JogIntent(direction if axis == 0 else 0, direction if axis == 1 else 0, abs(signed)))
                    after = self.sink.position().xy()
                    if after is None or after[axis] != current[axis] + signed:
                        raise FocusSourceError("FOCUS_XY_INCOMPLETE", "已确认 XY 脉冲与目标位置不一致")
                    current, remaining = after, target_steps - after[axis]
            if fixed:
                current = self.sink.position()
                if (cancelled() or not self.controller.armed or current.xy() != destination
                        or current.z_steps != fixed["z_steps"]
                        or current.reference_epoch != fixed["reference_epoch"]):
                    raise FocusSourceError("STALE_SCAN_Z", "位置或授权变化，请确认后重新定位")
                # An XY receipt refers to the original focus. It is not a second
                # measurement at this target and never requests a Z pulse.
                result = dict(status=fixed["status"], z_focus_um=fixed["Z_focus"],
                              reason=fixed.get("reason"), samples=[], moves=[], source="scan_origin",
                              scan_focus_id=fixed["attempt_id"], z_steps=current.z_steps)
                evidence = "camera_scan_position" if self.mode == "real" else "mock_scan_position"
            else:
                if not scan_origin:
                    with self.lock:
                        self._publish_target_focus(target, "focusing", "XY 已到位，正在采集 Z 焦栈",
                                                   scope="autofocus")
                source = WorkflowFocusSource(config, get_z_steps=lambda: self.sink.position().z_steps,
                    jog_z=jog_z, capture=capture, cancelled=cancelled, steps_per_mm=Z_STEPS_PER_MM,
                    mock_frame=self.frames.preview() if self.mode == "mock" else None)
                result = run_focus(source, config, cancelled=cancelled, target_id=target["id"], progress=publish)
                if result["status"] == "focused":
                    check_run()
                    if not run.approved:
                        raise FocusSourceError("JOG_NOT_ARMED")
                    current = self.sink.position()
                    if (current.xy() != destination or current.reference_epoch != origin.reference_epoch
                            or current.z_steps != round(result["z_focus_um"] * Z_STEPS_PER_MM / 1000)):
                        raise FocusSourceError("STALE_SCAN_Z", "位置或授权变化，请重新核实位置后对焦")
        except Exception as exc:
            # Camera backends can raise their own exception types. Always leave
            # the running state, without making partial samples a valid focus.
            result.update(status="cancelled" if cancelled() else "failed", z_focus_um=None,
                          reason=getattr(exc, "reason", "source_error"), detail=str(exc))
        if run:
            # A protective STOP may have the same low-level reply as a button
            # press. Keep both the observed interlock and the executor outcome.
            with self.lock:
                power_issue = self._power_reason()
            if power_issue and result["status"] != "focused":
                result.update(motion_reason=result.get("reason"), reason="MOTOR_POWER_REFERENCE_LOST",
                              detail=power_issue)
            result.update(observations=observations.summary(),
                          authorization="autofocus_run", run_approved=run.approved,
                          confirmation_count=int(run.prompted), segments_attempted=run.count)
            if progress:
                result.update(progress)
            run.approved = False

        if scan_origin:
            result.update(z_steps=self.sink.position().z_steps, reference_epoch=scan_origin.reference_epoch)
        attempt_id = run.run_id if run else secrets.token_hex(12)
        result.update(target_id=target["id"], xy_target_steps=list(destination), evidence=evidence,
                      attempt_id=attempt_id, light=dict(enabled=start_light[0], percent=start_light[1]),
                      exposure_us=sample_settings[0] if sample_settings else None,
                      gain=sample_settings[1] if sample_settings else None,
                      physical_effect_verified=False)
        record = self.root / "focus" / f"{attempt_id}.json"
        temporary = record.with_suffix(".tmp")

        def prepare_record():
            temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
            return evidence_store.digest(temporary)

        def record_error(exc):
            result["record_error"] = str(exc)
            if result["status"] in ("focused", "skipped"):
                result.update(status="failed", reason="focus_record_failed", z_focus_um=None,
                              detail="对焦记录保存失败，请检查存储路径和可用空间后重试")

        record_path = record_hash = None
        try:
            record.parent.mkdir(parents=True, exist_ok=True)
            record_hash = prepare_record()
        except (OSError, TypeError, ValueError) as exc:
            record_error(exc)
        with self.lock:
            # STOP or disarm can arrive while the trace is being serialized.
            # Revalidate before atomically publishing either the file or the UI.
            if record_hash is not None:
                try:
                    if run and result["status"] in ("focused", "low_confidence"):
                        try:
                            check_run()
                        except Exception as exc:
                            result.update(status="cancelled" if cancelled() else "failed",
                                          reason=getattr(exc, "reason", "source_error"), detail=str(exc),
                                          z_focus_um=None, best_z_um=None, recovery_z_um=None,
                                          recovery_target=None, recovery_verified=False)
                            record_hash = prepare_record()
                    temporary.replace(record)
                    record_path = record.relative_to(self.root).as_posix()
                except (OSError, TypeError, ValueError) as exc:
                    record_error(exc)
            status = result["status"]
            message = ("已对焦" if status == "focused"
                       else result.get("detail") or result.get("reason") or "未取得有效焦点")
            details = dict(reason=result.get("reason"), z_focus_um=result["z_focus_um"],
                confidence=result.get("confidence"), evidence=evidence, record=record_path,
                record_error=result.get("record_error"), record_sha256=record_hash if record_path else None,
                attempt_id=attempt_id, samples=result["samples"], xy_target_steps=list(destination),
                settings=result.get("settings", {}))
            if run:
                details.update(**progress, scope="autofocus")
                if status == "low_confidence" and not cancelled() and self.position_cache.get("known"):
                    for key in ("recovery_z_um", "recovery_target", "recovery_verified"):
                        details[key] = result.get(key)
                if cancelled():
                    status, details["z_focus_um"] = "cancelled", None
                    message = "对焦已停止，请核实位置后重试"
                elif status == "failed":
                    message = self._power_reason() or failure_message(result.get("reason"), result.get("detail"))
                    if self.state["stopped"]:
                        self.state["error"] = message
                elif status == "low_confidence":
                    message = low_confidence_message(result, calibration=self._cal_focus_in_progress)
                if status != "focused":
                    details["best_z_um"] = None
                if not self.position_cache.get("known"):
                    details["current_z_um"] = None
            if scan_origin:
                if cancelled():
                    status, details["z_focus_um"] = "cancelled", None
                message = {"focused": "起点对焦完成，扫描将保持此 Z 高度",
                           "cancelled": "对焦已取消，请核对位置后重试或人工跳过"}.get(
                           status, message)
                self.state["scan_focus"] = dict(status=status, message=message, Z_focus=details["z_focus_um"],
                    z_steps=result["z_steps"], reference_epoch=result["reference_epoch"], **details)
                self._log(message)
            else:
                if fixed:
                    details.update(z_steps=result.get("z_steps"), source="scan_origin",
                                   scan_focus_id=fixed["attempt_id"])
                    if status in ("focused", "skipped"):
                        message = "已到目标位，沿用扫描高度" if status == "focused" else "已到目标位，本轮已跳过对焦"
                self._publish_target_focus(target, status, message, **details)
                self._save_session()
                self._log(f"目标 {target['id']} · {message}")

    def _calibration_action(self, action, args):
        from demo import kiosk_evidence as evidence
        from demo.xy_scan import PIXEL_PITCH_MM

        if self.maintenance_until <= time.monotonic():
            raise IntentError("MAINTENANCE_LOCKED", "维护窗口已过期，请重新输入 PIN", 403)
        cal = self.state.setdefault("calibration", {})
        if action == "calibration.measure" and not args:
            if self._cal_focus_in_progress or cal.get("wizard"):
                raise IntentError("CALIBRATION_ACTIVE", "请先结束当前标定再导入量测")
            cal.clear()
            cal.update(status="measuring")

            def measure(_):
                try:
                    candidate = evidence.measure(self.root)
                    initial = dict.fromkeys(("x", "y"), dict(steps_per_mm=self._xy_steps_per_mm(strict=True),
                                                            um_per_pixel=PIXEL_PITCH_MM * 1000))
                    history = evidence.approved(self.root)
                    active = next((r for r in reversed(history) if r["hardware"] == candidate["hardware"]), None)
                    with self.lock:
                        cal.update(status="candidate", candidate=candidate, initial=initial,
                                   old=active["new"] if active else initial, active=active)
                except Exception as exc:
                    with self.lock:
                        cal.update(status="rejected", error=str(exc))
            self._launch(measure)
        elif action == "calibration.approve" and cal.get("status") == "candidate":
            try:
                record = evidence.approve(self.root, cal["candidate"], args, cal["initial"], cal["old"])
            except (ValueError, OSError) as exc:
                raise IntentError("CALIBRATION_FAILED", str(exc)) from exc
            cal.update(status="approved", active=record)
            self._log("量测版本已人工确认，设备定位配置未改变")
        else:
            raise IntentError("CALIBRATION_REQUIRED", "请先重新量测并检查候选")

    def _six_action(self, action, args):
        from demo import kiosk_evidence as evidence
        from demo.autofocus import FocusConfig

        w = self.state["workflow"]
        if not w or w["stage"] != "ready" or self.state["phase"] != "review":
            raise IntentError("REVIEW_REQUIRED", "请先完成扫描，或结束当前记录")
        w["formal"] = True
        selected = next((t for t in self.state["targets"] if t["id"] == self.state["selected"]), None)
        if action == "workflow.step" and set(args) == {"step"}:
            step = args["step"]
            if type(step) is not int or step not in (1, 2, 3, 4, 5):
                raise IntentError("STEP_REQUIRED", "请选择有效步骤")
            focus_first = w.get("order") == "focus_first"
            if focus_first and step == 1:
                raise IntentError("FOCUS_ORDER", "如需重新对焦，请开始新一轮")
            if (step == 4 or step == 3 and not focus_first) and (not selected or not selected["included"]):
                raise IntentError("TARGET_REQUIRED", "请先选中一个已纳入目标")
            if step == 4 and not focus_first and selected.get("Z_focus") is None:
                raise IntentError("FOCUS_REQUIRED", "请先完成所选目标的对焦")
            if step == 5 and self._workflow_blocked():
                raise IntentError("WORKFLOW_NOT_READY", self._workflow_blocked())
            w["page"] = step
        elif action == "workflow.adaptive" and set(args) == {"enabled"} and type(args["enabled"]) is bool:
            enabled = args["enabled"]
            if enabled and self.mode != "mock":
                raise IntentError("FOCUS_STRATEGY", "旧版自适应只用于模拟对照，实机使用稳健对焦")
            self._focus_config = FocusConfig.from_config({"search_mode": "adaptive" if enabled else "robust"})
            w["adaptive"] = enabled
        elif action == "workflow.align" and not args:
            def rebuild(_):
                try:
                    result = evidence.align(self.root, w["run_id"])
                except Exception as exc:
                    result = dict(success=False, for_positioning=False, reason=str(exc))
                with self.lock:
                    w["alignment"] = result
                    self._save_session()
            self._launch(rebuild)
            return
        elif action == "workflow.decide" and set(args) == {"id", "choice"}:
            if w.get("page") != 5 or not selected or not selected["included"] or selected["id"] != args["id"]:
                raise IntentError("CHECK_REQUIRED", "请在复检页选择本轮目标")
            try:
                evidence.decision(w, selected, args["choice"])
            except ValueError as exc:
                raise IntentError("INVALID_CHOICE", str(exc)) from exc
        elif action == "workflow.visit" and set(args) == {"id"}:
            if w.get("page") != 5 or self._workflow_blocked() or not selected or selected["id"] != args["id"] or not selected["included"]:
                raise IntentError("CHECK_REQUIRED", "请先完成对焦与微调，再选中要复检的目标")
            self._request_visit(w, selected)
            return
        else:
            raise IntentError("INVALID_ARGS", "无效的工作流参数", 400)
        self._save_session()
        self._publish()

    def _request_visit(self, w, target):
        """Only a confirmed, same-reference manual endpoint is eligible. No client coordinates."""
        from demo import kiosk_evidence as evidence
        from demo.jog_panel import Z_STEPS_PER_MM
        from demo.xy_scan import parse_xy_travel_box_steps
        from microcleaning.control_system.planning.stage2_position import Z_MIN_STEPS, Z_MAX_STEPS

        if (w.get("scan_focus") or {}).get("status") == "skipped":
            raise IntentError("VISIT_NOT_READY", "本轮已跳过对焦，不能自动回位，可人工跳过复检并保存")
        requirements = self._focus_requirements()
        if not all(requirements[k] for k in ("camera_ready", "armed_session", "lower_limit_fitted", "scan_ready")):
            raise IntentError("VISIT_NOT_READY", "请检查相机、Z 下限位和持续武装")
        focus = target["focus"]
        record = target["manual_adjustments"][-1]
        current = self.sink.position().to_dict()
        base, end = record["base_position"], record["position"]
        keys = ("x_steps", "y_steps", "z_steps")
        epoch = w.get("reference_epoch")
        if (not epoch or self.session != w.get("session") or focus.get("target_id") != target["id"]
                or record["focus_attempt"] != focus["attempt_id"] or focus["status"] != "focused"
                or record["outcome"] not in ("committed", "exit_zero_delta")
                or any(not p.get("known") or p.get("reference_epoch") != epoch
                       or any(type(p.get(k)) is not int for k in keys) for p in (current, base, end))
                or [base[k] for k in keys[:2]] != focus.get("xy_target_steps")
                or base["z_steps"] != round(target["Z_focus"] * Z_STEPS_PER_MM / 1000)):
            raise IntentError("VISIT_STALE", "位置、参考点或目标已变化，请重新扫描并对焦")
        box = parse_xy_travel_box_steps(self._scan_config.get("xy_travel_box_steps"))
        if self.mode == "real" and not box:
            raise IntentError("VISIT_RANGE", "未配置 XY 行程，请核对配置或跳过走位")
        for p in (current, end):
            if (not Z_MIN_STEPS <= p["z_steps"] <= Z_MAX_STEPS or box and not (
                    box[0] <= p["x_steps"] <= box[1] and box[2] <= p["y_steps"] <= box[3])):
                raise IntentError("VISIT_RANGE", "位置超出行程，请检查参考点")
        travel = sum(abs(current[k] - end[k]) for k in keys[:2])
        if current["z_steps"] != end["z_steps"]:
            raise IntentError("VISIT_Z", f"请先人工确认安全高度，点动到该团 Z {end['z_steps']} 脉冲")
        if not travel:
            raise IntentError("VISIT_SAME", "已在目标位，请先手动点动 XY 到安全起点，再确认回到目标")
        if travel > self._focus_config.max_xy_travel_pulses:
            raise IntentError("VISIT_RANGE", "超过单次移位预算，请先手动移近")
        visit = dict(id=target["id"], attempt_id=focus["attempt_id"], visit_id=secrets.token_hex(12),
                     started=evidence.utc(), start=current, destination=end, arrived=False,
                     ledger_id=w["run_id"] + "-" + focus["attempt_id"], source=self.mode,
                     pump_connected=False, result=dict(decision="review", removal_rate=None,
                                                      gold_passed=None, reasons=["interrupted"]))
        w["visits"].append(visit)
        self._save_session()
        self._launch(lambda g: self._visit(g, visit))

    def _visit(self, generation, visit):
        from demo import kiosk_evidence as evidence
        from demo.jog_panel import JogIntent

        expected = visit["start"].copy()
        sent_any = False
        def interrupted():
            if sent_any:
                raise ValueError("本团已有走位下发，后续操作未完成，请核对位置")
            raise ValueError("位置或授权变化，已中止本团走位")

        def verify():
            pos = self.sink.position().to_dict()
            if (not self._alive(generation) or not self.controller.armed or self.controller.arm_mode != "session"
                    or any(pos[k] != expected[k] for k in ("known", "reference_epoch", "x_steps", "y_steps", "z_steps"))):
                interrupted()

        def light():
            lamp = self.light_controller.snapshot()
            return [lamp["enabled"], lamp["percent"]]

        def capture():
            verify()
            if self.mode == "mock":
                return self.frames.preview(), dict(light=light(), source="mock")
            shot = self._camera_provider.refresh_capture_frame(timeout=self._focus_config.frame_timeout_seconds)
            verify()
            return shot.frame, dict(light=light(), exposure_us=shot.exposure_us, gain=shot.gain)

        try:
            limit = self._focus_config.max_xy_step_pulses
            for key in ("x_steps", "y_steps"):
                while expected[key] != visit["destination"][key]:
                    verify()
                    delta = max(-limit, min(limit, visit["destination"][key] - expected[key]))
                    sign = 1 if delta > 0 else -1
                    self._jog(generation, JogIntent(sign if key == "x_steps" else 0,
                                                   sign if key == "y_steps" else 0, abs(delta)))
                    result = self.sink.last_result
                    if result is None or result.status != "sent":
                        if self._motion_cancelled and not sent_any:
                            raise ValueError("本次回位已取消或确认已超时，未下发走位")
                        if result and result.status in ("declined", "denied") and not self.controller.armed:
                            interrupted()
                        if sent_any:
                            interrupted()
                        raise ValueError("未收到成功走位回执，请检查位置后重试")
                    sent_any = True
                    expected[key] += delta
                    verify()
            with self.lock:
                visit.update(arrived=True, arrival=evidence.utc())
                self._save_session()
            evidence.inspect_frames(self.root, self.mode, visit, capture, light)
        except Exception as exc:
            with self.lock:
                visit.update(error=str(exc))
                visit["result"]["reasons"] = ["capture_failed" if visit["arrived"] else "motion_interrupted"]
            raise
        finally:
            with self.lock:
                self._save_session()

    def _workflow_blocked(self):
        if self.state["workflow"]["stage"] != "ready" or self.worker_busy:
            return "当前运行已有操作或报告"
        if self.state["phase"] != "review" or self.state["adjustment"] is not None:
            return "请先完成扫描、审核和微调"
        included = [target for target in self.state["targets"] if target["included"]]
        if not included:
            return "请先纳入待清洗目标"
        for target in included:
            origin = self.state["workflow"].get("scan_focus")
            if origin:
                focus = target.get("focus") or {}
                if (focus.get("scan_focus_id") != origin.get("attempt_id")
                        or focus.get("status") != origin.get("status")):
                    return f"请先定位到 {target['id']}，再检查微调"
            elif target.get("Z_focus") is None:
                return f"请先给 {target['id']} 自动对焦"
            attempt_id = (target.get("focus") or {}).get("attempt_id")
            if not attempt_id or not any(record.get("focus_attempt") == attempt_id
                       for record in target.get("manual_adjustments", [])):
                return f"请完成 {target['id']} 的微调检查；无需修正时可直接退出微调"
        return ""

    def _workflow_action(self, action, args):
        if args:
            raise IntentError("INVALID_ARGS", "运行报告和模拟处理不接受参数", 400)
        workflow = self.state["workflow"]
        if workflow is None or not (self.state["scan"] or {}).get("artifact_id"):
            raise IntentError("SCAN_REQUIRED", "请先完成扫描或等待中断扫描保存")
        if action == "workflow.finish" and workflow["stage"] == "done":
            return
        if action == "workflow.simulate":
            if self.mode == "real" or workflow.get("formal") or workflow.get("visits") or workflow.get("decisions"):
                raise IntentError("MOCK_ONLY", "脚本仅限独立 Mock 流程")
            reason = self._workflow_blocked()
            if reason:
                raise IntentError("WORKFLOW_NOT_READY", reason)
            targets = [target["id"] for target in self.state["targets"] if target["included"]]
            self.sink.disarm()
            workflow.update(stage="simulating", error=None)
            self._launch(lambda generation: self._simulate_and_report(generation, targets))
        else:
            from demo.kiosk_evidence import finish_decisions
            self.sink.disarm()
            if "decisions" in workflow:
                finish_decisions(workflow, self.state["targets"])
            workflow.update(stage="reporting", error=None)
            try:
                self._save_session()
            except OSError as exc:
                workflow.update(stage="report_failed", error=f"运行状态写入失败，请检查磁盘后重试（{exc}）")
                self._publish()
                raise IntentError("REPORT_FAILED", workflow["error"]) from exc
            self._launch(lambda _generation: self._write_workflow_report())

    def _simulate_and_report(self, generation, targets):
        try:
            self._clean(generation, targets, workflow=True)
        finally:
            with self.lock:
                if not self._alive(generation) or self.state["phase"] != "recheck_decision":
                    self.state["workflow"]["stage"] = "ready"
                    self._publish()
        with self.lock:
            if self.state["workflow"]["stage"] != "simulating":
                return
            self.state["workflow"]["stage"] = "reporting"
            self._publish()
        self._write_workflow_report()

    def _workflow_report_payload(self):
        with self.lock:
            workflow = self.state["workflow"]
            targets = copy.deepcopy(self.state["targets"])
            rounds = copy.deepcopy(self.state["rounds"])
            scan = copy.deepcopy(self.state["scan"])
            stopped = self.state["stopped"]
            sprayed = [target["id"] for target in targets if target["cleaned"]]
            light = self.light_controller.snapshot()
            for target in targets:
                target.setdefault("Z_focus", None)
                target.setdefault("focus", None)
                target.setdefault("manual_adjustments", [])
            report = dict(schema="mcv-workflow-report-v1", run_id=workflow.get("recovery_id", workflow["run_id"]), mode=self.mode,
                started_at=workflow["started_at"], ended_at=workflow.setdefault("ended_at", time.time()),
                status="stopped" if stopped else "completed" if rounds else "incomplete",
                scan=scan, targets=targets,
                spray=dict(status="completed" if rounds else "partial" if sprayed else "missing",
                    source="mock", evidence="synthetic_ui_scenario", target_ids=sprayed),
                recheck=dict(status="completed" if rounds else "missing", source="mock",
                    evidence="synthetic_ui_scenario", rounds=rounds),
                active_adjustment=copy.deepcopy(self.state["adjustment"]),
                light_at_finish={key: light.get(key) for key in ("enabled", "percent", "evidence")},
                operator_error=self.state["error"], physical_effect_verified=False)

            if workflow.get("scan_focus"):
                report.update(order="focus_first", scan_focus=copy.deepcopy(workflow["scan_focus"]))
            if not rounds and "visits" in workflow:
                visits = copy.deepcopy(workflow["visits"])
                current = {v["visit_id"] for t in targets if t["included"] for v in visits
                           if evidence_store.current_visit(v, t)}
                reached = {v["id"] for v in visits if v["arrived"] and v["visit_id"] in current}
                required = {t["id"] for t in targets if t["included"]}
                report.update(
                    status="stopped" if stopped else "completed" if required and required <= reached else "incomplete",
                    alignment=copy.deepcopy(workflow.get("alignment")),
                    spray=dict(status="simulated" if reached else "missing", pump_connected=False,
                               target_ids=sorted(reached), source=self.mode),
                    recheck=dict(status="recorded" if visits else "missing", rounds=rounds, visits=visits,
                                 current_visit_ids=sorted(current), decisions=copy.deepcopy(workflow["decisions"]),
                                 source=self.mode, physical_effect_verified=False))
            return report

    def _write_workflow_report(self):
        report = self._workflow_report_payload()
        try:
            evidence_store.verify_report_records(self.root, report)
            scan = report["scan"]
            directory = self.root / "scans" / scan["artifact_id"]
            try:
                if scan_inventory(directory) != scan.get("source_sha256"):
                    raise ValueError("原始扫描文件校验失败")
                manifest = json.loads((directory / "scan_manifest.json").read_bytes())
                parameters = ("requested_range_mm", "range_mm", "grid", "calibration", "stage_origin_steps",
                              "stage_directions", "duration_seconds", "started_at", "completed_at")
                scan.update(evidence=manifest["evidence"], frame_count=manifest["frame_count"],
                    status="partial" if (manifest["missing_count"] or manifest["stopped"]
                                          or manifest.get("uncovered_pixel_count")) else "completed",
                    uncovered_pixel_count=manifest.get("uncovered_pixel_count"),
                    parameters={key: manifest[key] for key in parameters},
                    panorama="panorama.png", manifest="scan_manifest.json")
            except (OSError, ValueError, KeyError, TypeError) as exc:
                scan.update(status="unverified", error=str(exc), panorama=None, manifest=None)
                report["warnings"].append("原始扫描文件缺失或校验失败，未附图")
                directory = None
            if report["warnings"] and report["status"] != "stopped":
                report["status"] = "incomplete"
            public = self.workflow_archive.create(report, directory)
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            logging.getLogger(__name__).exception("Workflow report %s failed", report["run_id"])
            with self.lock:
                self.state["workflow"].update(stage="report_failed", error=str(exc))
                if not self.state["stopped"]:
                    self.state.update(phase="done", step=7, pump=False)
                self._log("运行已结束，报告生成失败，可重试：" + str(exc))
                self._save_session()
            return
        with self.lock:
            latest = self.workflow_archive.status(report["run_id"]) or public
            self.state["workflow"].update(stage="done", report=latest, error=None, warnings=report["warnings"])
            self._restore_verified_visits(self.state["workflow"], report)
            if not self.state["stopped"]:
                self.state.update(phase="done", step=7, pump=False)
            self._log("运行报告已写入本机")
            self._save_session()

    def _workflow_archive_changed(self, report):
        with self.lock:
            workflow = self.state["workflow"]
            if workflow and workflow.get("recovery_id", workflow["run_id"]) == report["run_id"]:
                workflow["report"] = report
                self._publish()

    def _clean(self, generation, target_ids, *, workflow=False):
        with self.lock:
            if not self._alive(generation):
                return
            return_phase, return_step = self.state["phase"], self.state["step"]
            round_number = len(self.state["rounds"]) + 1
        description = ("喷洗和复检均为模拟。使用当前目标清单，不驱动喷嘴，不拍摄复检照片。" if workflow
                       else "本期工作页只模拟处理结果，不连接真实设备；点动页单独复用安全运动链。")
        approved = self.confirm._ask("clean", [
            f"第 {round_number} 轮将对名单进行 Mock 流转演示：" + "、".join(target_ids), description])
        with self.lock:
            if not approved or not self._alive(generation):
                if self._alive(generation):
                    self.state.update(phase=return_phase, step=return_step)
                self._log("清洗确认已取消或超时")
                return
            self.state.update(phase="cleaning", step=4, current_round=round_number)
            self.state["treatment"] = None
            self._publish()
        if not self._pause(generation):
            return
        for target_id in target_ids:
            with self.lock:
                if not self._alive(generation):
                    return
                self.state.update(phase="cleaning", step=4, pump=not workflow, selected=target_id)
                self._publish()
            if not self._pause(generation):
                return
            with self.lock:
                if not self._alive(generation):
                    return
                # Explicit UI scenario adapter. No motor/pump command channel.
                for target in self.state["targets"]:
                    if target["id"] == target_id:
                        target["cleaned"] = True
                self._log(target_id + " 模拟处理完成")
        with self.lock:
            if not self._alive(generation):
                return
            self.state.update(phase="rechecking", step=5, pump=False)
            self._publish()
        if not self._pause(generation):
            return
        with self.lock:
            if not self._alive(generation):
                return
            cleared, below, per_target = [], [], []
            for target_id in target_ids:
                target = next(t for t in self.state["targets"] if t["id"] == target_id)
                # The same area script applies to every reviewed subset, including
                # an untouched scan. Rewash uses the original before-area as well.
                script = MOCK_AREA_AFTER[min(round_number - 1, len(MOCK_AREA_AFTER) - 1)]
                before, after = target["area_before"], script.get(target_id, 0)
                if target["source"] == "manual" and target.get("shape"):
                    from webui.shape_bridge import target_area_before
                    before = target_area_before(target, self.state["panorama"])
                    # Delta 7 keeps the existing script's residual proportion.
                    # T6 remains 98/150 then 0/150; only its absolute areas change.
                    script_before = MOCK_AREA_BEFORE.get(target_id, MOCK_AREA_BEFORE["T6"])
                    after = before * (after / script_before)
                result = _area_verdict(before, after)
                target["verdicts"].append(dict(round=round_number, **result,
                    verdict="cleared" if result["passed"] else "residual", gx=target["gx"], gy=target["gy"]))
                self._append_history(target, after, "脚本轮次", kind="script_round")
                if workflow and self.mode == "real":
                    target["latest"]["area_evidence"] = "实拍全图标注面积；残余面积为模拟结果"
                    target["history"][-1]["area_evidence"] = target["latest"]["area_evidence"]
                per_target.append(dict(id=target_id, **result))
                (cleared if result["passed"] else below).append(target_id)
            mean_rate = sum(item["rate"] for item in per_target) / len(per_target)
            record = dict(round=round_number, included_ids=list(target_ids), cleared_ids=cleared,
                residual_ids=list(below), below_ids=below, per_target=per_target,
                mean_rate=mean_rate, mean_rate_display=int(mean_rate + .5), pass_rate=PASS_RATE,
                included_count=len(target_ids), cleared_count=len(cleared), residual_count=len(below),
                evidence="synthetic_ui_scenario", physical_effect_verified=False)
            self.state["rounds"].append(copy.deepcopy(record))
            if workflow:
                # Draw the simulated target verdicts over the original scan coordinates.
                self.state["panorama"]["recheck_frame"] = self.state["panorama"]["frame"]
            else:
                self.state["panorama"]["frame"] = self._panorama_frame("MOCK 复检全图 · 与清洗前同坐标对照 · 非实物效果")
                self.dataset_sources["panorama_after"] = self.state["panorama"]["frame"]
            self.state.update(phase="recheck_decision", step=6, recheck=record,
                frame=self.state["panorama"]["frame"])
            self._save_session()
            self._log(f"Mock 第 {round_number} 轮按原坐标复检：平均清洗率 {record['mean_rate_display']}% · "
                f"{len(cleared)} 个达标 / {len(below)} 个未达标 · Mock 脚本面积，非实测去除率 · 等待人工决定")

    def _finish_report(self):
        if self.state["phase"] not in ("recheck_decision", "stopped") or not self.state["rounds"]:
            raise IntentError("RECHECK_REQUIRED", "请先完成复检，再决定生成报告")
        if self.state["phase"] == "stopped" and self.state["report"] and self.state["report"]["rounds"] == self.state["rounds"]:
            return  # The same stopped report is already frozen; do not publish a second package.
        targets = self.state["targets"]
        included = [t for t in targets if t["included"]]
        # Counts describe the included task set; excluded targets remain in the
        # audit list but cannot create a residual warning or inflate before.
        residual = sum(not t["latest"]["passed"] for t in included)
        report = dict(protocol=VERSION, mode=self.state["mode"], evidence="synthetic_ui_scenario",
            before=len(included), processed=sum(t["cleaned"] for t in included), residual=residual,
            physical_effect_verified=False,
            conclusion="Mock 纳入目标全部达标" if residual == 0 else "Mock 复检仍有未达标目标", time=time.time(),
            rounds=copy.deepcopy(self.state["rounds"]), rounds_count=len(self.state["rounds"]),
            excluded_ids=[t["id"] for t in targets if not t["included"]],
            targets=copy.deepcopy(targets), adjustments=copy.deepcopy(self.state["adjustment_history"]),
            rate_definition="逐目标清洗率 = (1 − area_after / area_before) × 100%；每轮平均未取整原值后四舍五入显示",
            area_evidence="Mock 脚本面积 · 非实测去除率", pass_rate=PASS_RATE,
            panorama={key: value for key, value in self.state["panorama"].items() if key != "frame"})
        package = self.dataset.create(report, self.dataset_sources)
        report["run_id"] = package["run_id"]
        destination = self.root / ("report_" + secrets.token_hex(8) + ".json")
        destination.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        self.state.update(phase="stopped" if self.state["stopped"] else "done", step=7, report=report)
        self._save_session()
        self._log("Mock 结果已归档；不代表真实清洗效果")

    def _manual_enter(self, target_id):
        if self.worker_busy or self.state["stopped"]:
            raise IntentError("BUSY", "请等待当前操作完成或先复位")
        if self.state["phase"] not in ("idle", "live", "review", "recheck_decision", "done"):
            raise IntentError("INVALID_PHASE", "当前阶段不可进入人工处理")
        target = self._treatment_target({"id": target_id}) if target_id is not None else None
        if target and self.state["panorama"] is None:
            raise IntentError("PANORAMA_REQUIRED", "请先扫描全图")
        reference = dict(x=0., y=0.) if target is None else dict(x=target["gx"], y=target["gy"])
        if target and (target.get("shape") or "r" in target):
            from webui.shape_bridge import annotation_fields
            shape = target.get("shape", "circle")
            keys = ("cx", "cy", "r") if shape == "circle" else ("points",)
            fields = annotation_fields(dict(shape=shape, **{key: target[key] for key in keys}), self.state["panorama"])
            reference = dict(x=fields["gx"], y=fields["gy"])
        key = target_id or "@platform"
        context = copy.deepcopy(self.manual_contexts.get(key))
        position = self.adjust_position_cache if self.adjust_sink else self.position_cache
        if not context or context["reference_mm"] != reference or context.get("adjustment") != bool(self.adjust_sink):
            offset = MOCK_TARGET_INITIAL_OFFSETS_MM.get(target_id, (0, 0))
            context = dict(active=True, target_id=target_id, reference_mm=reference,
                base_position=copy.deepcopy(position), initial_offset_mm=dict(x=offset[0], y=offset[1]),
                adjustment=bool(self.adjust_sink), nozzle_evidence="scripted_mock_nozzle",
                image_source="synthetic_residual_from_history" if target else "platform_ledger",
                evidence="synthetic_ui_scenario", physical_effect_verified=False)
        context["readonly"] = bool(target and (not target["included"] or self.state["recheck"] is None) and not self.adjust_sink)
        if not (self.adjust_controller and self.adjust_controller.workflow_armed and self._workflow_arm_context()):
            self._active_sink().disarm()
        self.state["treatment"] = context
        if target:
            self.state["selected"] = target_id
        self._refresh_treatment()
        self._save_session()
        self._publish()

    def _manual_state(self, target_id):
        position = self.adjust_position_cache if self.adjust_sink else self.position_cache
        platform = {key: position.get(key) for key in ("known", "x_steps", "y_steps", "reference_epoch", "status")}
        data = dict(id=target_id, mode="platform" if target_id is None else "target",
            position=platform, ledger_sequence=self.ledger_sequence)
        if target_id is None:
            return data
        target = self._treatment_target({"id": target_id})
        latest = target["latest"]
        context = self.state["treatment"] if (self.state["treatment"] or {}).get("target_id") == target_id else self.manual_contexts.get(target_id)
        if context is None:
            offset = MOCK_TARGET_INITIAL_OFFSETS_MM.get(target_id, (0, 0))
            context = dict(base_position=copy.deepcopy(position), reference_mm=dict(x=target["gx"], y=target["gy"]),
                initial_offset_mm=dict(x=offset[0], y=offset[1]), readonly=not target["included"] or self.state["recheck"] is None)
        context = copy.deepcopy(context)
        self._refresh_treatment(context)
        data["target"] = dict(id=target_id, included=target["included"], area_before=target["area_before"],
            residual=latest["area_after"], cleaning_rate=latest["rate"], rate_display=latest["rate_display"],
            verdict="unjudged" if latest["kind"] == "initial" else "passed" if latest["passed"] else "residual",
            spray_count=sum(row["source"] == "处理台点喷" for row in target["history"]), history=copy.deepcopy(target["history"]))
        data["alignment"] = {key: copy.deepcopy(context[key]) for key in
            ("reference_mm", "nozzle_mm", "delta_mm", "distance_mm", "position_known", "invalidated", "readonly")}
        return data

    def treatment_action(self, payload):
        """The five-action manual-treatment contract; engine safety stays intact."""
        with self.lock:
            self._check_arm_session(refresh_positions=True)
        if not isinstance(payload, dict) or set(payload) != {"protocol", "request_id", "action", "args"} or payload.get("protocol") != TREATMENT_VERSION:
            raise IntentError("PROTOCOL_MISMATCH", "需要精确的 mcv-treatment-v1 请求字段", 400)
        action, args, request_id = payload["action"], payload["args"], payload["request_id"]
        if not isinstance(request_id, str) or not 1 <= len(request_id) <= 120 or not isinstance(args, dict):
            raise IntentError("INVALID_ARGS", "需要唯一 request_id 和对象 args", 400)
        if action not in ("enter", "move", "spray", "recheck", "state"):
            raise IntentError("UNKNOWN_ACTION", "人工处理仅接受五个动作", 400)
        if self.mode == "real":
            raise IntentError("REAL_JOG_ONLY", "此处理台入口使用模拟流程；实机移动请在人工微调中执行")
        signature = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        with self.lock:
            kiosk_exit.ensure_open(self, None, IntentError)
            if request_id in self.manual_seen:
                old_signature, response = self.manual_seen[request_id]
                if old_signature != signature:
                    raise IntentError("REQUEST_ID_REUSED", "同一编号不能提交不同动作")
                return copy.deepcopy(response)
            if not self.worker_busy:
                self._refresh_positions()
            if action == "state" and set(args) == {"all"}:
                if args["all"] is not True:
                    raise IntentError("INVALID_ARGS", "all 必须为布尔值 true", 400)
                data = dict(platform=self._manual_state(None), targets=[self._manual_state(t["id"]) for t in self.state["targets"]])
            elif action in ("enter", "state", "spray", "recheck"):
                if set(args) != {"id"} or (args["id"] is not None and (not isinstance(args["id"], str) or not args["id"])):
                    raise IntentError("INVALID_ARGS", "需要且仅接受 id（目标编号或 null）", 400)
                target_id = args["id"]
                if action == "enter":
                    self._manual_enter(target_id)
                elif action in ("spray", "recheck"):
                    if target_id is None:
                        raise IntentError("TARGET_REQUIRED", "无目标模式没有点喷或复检对象", 400)
                    if self.worker_busy:
                        raise IntentError("BUSY", "操作尚未完成")
                    self._treatment_action("target." + action, args)
                data = self._manual_state(target_id)
            else:
                phase = args.get("phase")
                active = self.state["treatment"]
                if active is None:
                    raise IntentError("TREATMENT_REQUIRED", "请先进入处理")
                if phase == "arm" and set(args) == {"phase"}:
                    self.submit(dict(protocol=VERSION, request_id="d10:"+request_id, intent="arm", args={}))
                elif phase == "submit" and set(args) == {"phase", "x_steps", "y_steps"}:
                    x, y = args["x_steps"], args["y_steps"]
                    if any(type(v) is not int for v in (x, y)) or not (x or y) or max(abs(x), abs(y)) > 20000:
                        self._active_sink().disarm()
                        raise IntentError("INVALID_MOVE", "每轴须为整数且每段不超过 20000 步，零位移拒绝", 400)
                    if self.worker_busy or self.state["stopped"] or active.get("invalidated") or active.get("readonly"):
                        self._active_sink().disarm()
                        raise IntentError("MOVE_UNAVAILABLE", "当前操作、停止或参考状态不允许移动")
                    if not self._active_sink().position().known or not (self.adjust_controller or self.controller).armed:
                        self._active_sink().disarm()
                        raise IntentError("JOG_NOT_ARMED", "请先建立参考点并武装一次")
                    adjustment = self.state["adjustment"]
                    if adjustment is not None and (adjustment["step"] != "align" or adjustment["cancelling"]):
                        self._active_sink().disarm()
                        raise IntentError("ADJUSTMENT_ALIGNMENT_REQUIRED", "仅对位步骤允许新的移动；请先完成当前确认或撤销")
                    from demo.jog_panel import JogIntent
                    intent = JogIntent((x > 0)-(x < 0), (y > 0)-(y < 0), max(abs(x), abs(y)), axis_steps=(abs(x),abs(y)))
                    self._launch(lambda gen: self._jog(gen, intent))
                elif phase == "confirm" and set(args) == {"phase", "confirmation_id", "answer"}:
                    if not isinstance(args["confirmation_id"], str) or not args["confirmation_id"] or type(args["answer"]) is not bool:
                        raise IntentError("INVALID_ARGS", "confirmation_id 须为非空字符串，answer 须为布尔值", 400)
                    self.submit(dict(protocol=VERSION, request_id="d10:"+request_id, intent="confirm",
                        args=dict(id=args["confirmation_id"], answer=args["answer"])))
                else:
                    self._active_sink().disarm()
                    raise IntentError("INVALID_ARGS", "提交移动阶段或字段无效", 400)
                current = self.snapshot()
                state = self._manual_state(active["target_id"])
                data = dict(state=state, movement=dict(phase=phase, position=state["position"], ledger_sequence=self.ledger_sequence,
                    confirmation=current["confirmation"], busy=self.worker_busy, armed=current["armed"]))
            response = dict(protocol=TREATMENT_VERSION, request_id=request_id, action=action,
                status="pending" if self.worker_busy or self.state["confirmation"] else "ok", data=data)
            self.manual_seen[request_id] = (signature, copy.deepcopy(response))
            while len(self.manual_seen) > 512:
                self.manual_seen.popitem(last=False)
            return response

    def _capture_source(self):
        """Called under the state lock. A display fallback is never real evidence."""
        if self.mode == "mock":
            return "mock"
        if self.state["stopped"]:
            raise IntentError("CAPTURE_STOPPED", "已停止，请先核对现场并复位")
        if (self.state["evidence"] != "camera" or self._camera_provider is None
                or self.state.get("capture_frame_stale")
                or (self._preview_deadline is not None and time.monotonic() > self._preview_deadline)
                or self._camera_provider.preview() is None):
            raise IntentError("NO_PREVIEW_FRAME", "相机无信号，替代画面不能存证。请重新连接相机")
        return "camera"

    def _capture_preview(self, request_id, signature):
        # The photo uses the frame already published by the preview. File I/O
        # uses a separate lock so saving evidence cannot delay STOP or jog.
        with self._camera_capture_lock:
            with self.lock:
                kiosk_exit.ensure_open(self, None, IntentError)
                if request_id in self.seen:
                    if self.seen[request_id] != signature:
                        raise IntentError("REQUEST_ID_REUSED", "同一编号不能提交不同意图")
                    return {"accepted": True, "duplicate": True}
                frame = self.state["frame"]
                if not self._preview_active() or not isinstance(frame, str) or not frame.startswith("data:image/png;base64,"):
                    raise IntentError("NO_PREVIEW_FRAME", "没有可保存的实时预览帧")
                source = self._capture_source()
                self.seen[request_id] = signature

            stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
            name = f"{source}-{stamp}-{secrets.token_hex(5)}.png"
            try:
                destination, fallback = self.capture_store.save(frame, name)
            except (OSError, ValueError, DatasetError) as exc:
                with self.lock:
                    if self.seen.get(request_id) == signature:
                        self.seen.pop(request_id)
                raise IntentError("PHOTO_SAVE_FAILED", "照片存证失败，请检查本机输出目录", 500) from exc

            default_dir = self.root / ("camera-captures" if self.mode == "real" else "mock-camera-captures")
            saved = destination.relative_to(self.root) if destination.parent == default_dir else destination
            with self.lock:
                while len(self.seen) > 512:
                    self.seen.popitem(last=False)
                if fallback:
                    self._log(f"照片目录不可写，已回退本机默认目录 · {default_dir}")
                label = "真实相机帧" if source == "camera" else "Mock 预览帧"
                self._log(f"已存证 · {label} · {saved.as_posix()}")
            return {"accepted": True, "duplicate": False, "path": saved.as_posix(), "evidence": source}

    def _dataset_photo_context(self, role):
        from demo import xy_scale

        # Never archive a display fallback as measured XY coordinates.
        xy_warning = None
        try:
            xy_steps_per_mm = self._xy_steps_per_mm(strict=True)
        except (TypeError, ValueError) as exc:
            xy_steps_per_mm = None
            xy_warning = f"XY 配置无效，未记录 X/Y 毫米位置（{exc}）"
        z_steps_per_mm = xy_scale.Z_STEPS_PER_MM
        frame = self.state["frame"]
        if not self._preview_active() or not isinstance(frame, str) or not frame.startswith(PNG_PREFIX):
            raise IntentError("NO_PREVIEW_FRAME", "没有可保存的实时预览帧")
        source = self._capture_source()
        exposure, gain = None, None
        if source == "camera" and self._camera_provider is not None:
            exposure, gain = self._camera_provider.capture_settings()
        position = self.adjust_position_cache or self.position_cache
        steps = (position["x_steps"], position["y_steps"], position["z_steps"])
        if not position["known"] or self.worker_busy:
            steps = (None, None, None)
        x, y, z = (None if step is None or per_mm is None else step / per_mm
                   for step, per_mm in zip(steps, (xy_steps_per_mm, self._y_steps_per_mm() if xy_steps_per_mm else None, z_steps_per_mm)))
        light = self.light_controller.snapshot()
        light_percent = (light["percent"] if light["enabled"] else 0) if light["enabled"] is not None else None
        now = datetime.now().astimezone()
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now.timestamp()))
        sidecar = dict(file=f"{source}-{stamp}-{secrets.token_hex(5)}.png", role=role,
                       captured_at=now.isoformat(timespec="milliseconds"), stage_x=x, stage_y=y, stage_z=z,
                       exposure_us=exposure, gain=gain, light_percent=light_percent, source=source)
        if xy_warning:
            sidecar["xy_scale_warning"] = xy_warning
        return frame, sidecar

    @staticmethod
    def _selection_digest(group):
        # Bind the complete local review, including deselections and edits.
        # The browser need not echo hundreds of filenames through the 8 KiB gate.
        proposal = {k: group.get(k) for k in (
            "group_id", "design_id", "batch_id", "resin_batch", "category", "photos")}
        payload = json.dumps(proposal, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":"), allow_nan=False).encode("utf8")
        return sha256(payload).hexdigest()

    def _submit_selection(self, action, args, request_id, signature):
        """Only queue local work here. Never wait for a share under the control lock."""
        gid = args.get("group_id")
        if not isinstance(gid, str) or not gid:
            raise IntentError("INVALID_ARGS", "请选择本机采集组", 400)
        edit = {k: v for k, v in args.items() if k not in ("group_id", "file")}
        if action == "dataset.edit":
            if (not isinstance(args.get("file"), str) or not edit
                    or set(edit) - {"selected", "removed", "retake", "role", "notes", "category"}
                    or any(type(edit[k]) is not bool for k in ("selected", "removed", "retake") if k in edit)
                    or any(not isinstance(edit[k], str) for k in ("role", "notes", "category") if k in edit)):
                raise IntentError("INVALID_ARGS", "选片修改字段无效", 400)
        elif action == "dataset.send":
            files = args.get("files")
            compact = (set(args) == {"group_id", "selection_sha256", "count"}
                       and isinstance(args["selection_sha256"], str)
                       and re.fullmatch(r"[a-f0-9]{64}", args["selection_sha256"])
                       and type(args["count"]) is int and args["count"] > 0)
            if not compact and (set(args) != {"group_id", "files"} or not isinstance(files, list) or not files
                    or not all(isinstance(n, str) and n for n in files) or len(set(files)) != len(files)):
                raise IntentError("INVALID_ARGS", "请先核对本组勾选的原图", 400)
        elif set(args) != {"group_id"}:
            raise IntentError("INVALID_ARGS", "重试只接受原采集组号", 400)
        with self._dataset_intent_lock:
            with self.lock:
                kiosk_exit.ensure_open(self, None, IntentError)
                if request_id in self.seen:
                    if self.seen[request_id] != signature:
                        raise IntentError("REQUEST_ID_REUSED", "同一编号不能提交不同意图")
                    return {"accepted": True, "duplicate": True}
                if self.closed.is_set() or self._dataset_recovery_failed:
                    raise IntentError("DATASET_UNAVAILABLE", "采集目录不可用，请检查本机记录", 503)
                if action != "dataset.edit" and self.mode != "real":
                    raise IntentError("DATASET_SIMULATION", "模拟照片只留本机，不能发往标注库", 409)
                active = self.state["dataset"]["group"]
                self.seen[request_id] = signature
            try:
                if action == "dataset.edit":
                    updated = self.capture_store.selection_edit(gid, args["file"], **edit)
                elif action == "dataset.retry":
                    updated = self.capture_store.selection_retry(gid)
                else:
                    closing = active and active["group_id"] == gid
                    if closing or compact:
                        # Verify under the intent lock before closing or freezing any group.
                        gallery = self.capture_store.selection_list()
                        current = next((g for g in gallery["groups"] if g["group_id"] == gid), None)
                        if not current or not gallery["archive_enabled"]:
                            raise ValueError("采集组或工作台共享目录未就绪，请保留本机照片")
                        chosen = [f for f in current["photos"]
                                  if f["selected"] and not f["removed"] and not f["retake"]]
                        if compact:
                            if (len(chosen) != args["count"] or
                                    self._selection_digest(current) != args["selection_sha256"]):
                                raise ValueError("选片或登记已变化，请重新核对后发送")
                            files = [f["file"] for f in chosen]
                        if (set(files) != {f["file"] for f in chosen}
                                or any(f["source"] != "camera" for f in chosen)):
                            raise ValueError("选片已变化或包含模拟图，请重新核对")
                    if closing:
                        self.capture_store.close_dataset(self._dataset_directory, active)
                        with self.lock:
                            self._dataset_directory = None
                            self.state["dataset"]["group"] = None
                            self._publish()
                    updated = self.capture_store.selection_send(gid, files)
            except (OSError, ValueError) as exc:
                with self.lock:
                    self.seen.pop(request_id, None)
                message = str(exc) if isinstance(exc, ValueError) else "无法保存采集记录，请核对本机存储空间"
                raise IntentError("DATASET_SELECTION_FAILED", message, 409) from exc
            with self.lock:
                while len(self.seen) > 512:
                    self.seen.popitem(last=False)
                self._publish()
            return {"accepted": True, "duplicate": False, "group_id": gid,
                    "state": updated["state"], "submission_id": updated.get("submission_id")}

    def _submit_dataset(self, action, args, request_id, signature):
        # This lock orders dataset intents only. PNG decoding, local disk and
        # the archive worker never hold the bridge lock used by STOP or jog.
        with self._dataset_intent_lock:
            with self.lock:
                kiosk_exit.ensure_open(self, None, IntentError)
                if request_id in self.seen:
                    if self.seen[request_id] != signature:
                        raise IntentError("REQUEST_ID_REUSED", "同一编号不能提交不同意图")
                    return {"accepted": True, "duplicate": True}
                if self.closed.is_set() or self._dataset_recovery_failed:
                    raise IntentError("DATASET_UNAVAILABLE", "采集会话不可用，请检查本机采集目录后重启桥", 503)
                dataset = self.state["dataset"]
                group = dataset["group"]
                if action == "dataset.open":
                    if group is not None:
                        raise IntentError("DATASET_ALREADY_OPEN", "请先关闭当前样本组")
                elif group is None or args.get("group_id") != group["group_id"]:
                    raise IntentError("DATASET_GROUP_MISMATCH", "样本组已关闭或编号不匹配，请刷新当前组")
                if action == "dataset.capture":
                    role = args.get("role")
                    if set(args) != {"group_id", "role"} or not isinstance(role, str) or role not in ROLES:
                        raise IntentError("INVALID_ARGS", "请选择合同中的照片角色", 400)
                    frame, sidecar = self._dataset_photo_context(role)
                    sidecar["file"] = dataset_filename(group, sidecar["file"])
                self.seen[request_id] = signature

            try:
                if action == "dataset.open":
                    group = new_group(args)
                elif action == "dataset.close":
                    group = complete_group(group, {key: value for key, value in args.items() if key != "group_id"})
            except ValueError as exc:
                with self.lock:
                    self.seen.pop(request_id, None)
                raise IntentError("INVALID_ARGS", str(exc), 400) from exc

            result = {"group_id": group["group_id"]}
            try:
                if action == "dataset.open":
                    self._dataset_directory, fallback = self.capture_store.open_dataset(group)
                elif action == "dataset.capture":
                    sidecar["focus_score"] = preview_focus(frame)
                    destination = self.capture_store.save_dataset_photo(self._dataset_directory, frame, sidecar)
                    photo = {key: sidecar[key] for key in ("file", "role", "focus_score")}
                    photo["qualified"] = photo["focus_score"] >= dataset["focus_threshold"]
                    result.update(last_photo=photo, path=destination.as_posix(), evidence=sidecar["source"])
                else:
                    self.capture_store.close_dataset(self._dataset_directory, group)
                    self._dataset_directory = None
            except (OSError, ValueError) as exc:
                with self.lock:
                    self.seen.pop(request_id, None)
                logging.getLogger(__name__).warning("Dataset capture failed (%s)", type(exc).__name__)
                raise IntentError("DATASET_SAVE_FAILED", "采集资料写入失败，请检查本机采集目录", 500) from exc

            with self.lock:
                while len(self.seen) > 512:
                    self.seen.popitem(last=False)
                if action == "dataset.open":
                    dataset.update(group=group, last_photo=None)
                    if fallback:
                        self._log("采集目录不可写，已回退本机默认目录")
                    self._log(f"已开启样本组 · {group['group_id']}")
                elif action == "dataset.capture":
                    dataset["last_photo"] = photo
                    self._log(f"已保存采集图 · {sidecar['file']} · {sidecar['role']}")
                else:
                    dataset["group"] = None
                    self._log(f"已关闭样本组 · {group['group_id']}")
            return {"accepted": True, "duplicate": False, **result}

    def _submit_light(self, action, args, request_id, signature):
        if action == "light.probe":
            if args:
                raise IntentError("INVALID_ARGS", "检查照明连接不接受参数", 400)
        elif set(args) != {"percent"} or type(args["percent"]) is not int:
            raise IntentError("INVALID_ARGS", "照明亮度必须是整数百分比", 400)

        # Serial I/O can wait for the light board. Keep it out of the shared
        # bridge lock and serialize only illumination requests with each other.
        with self._light_intent_lock:
            with self.lock:
                kiosk_exit.ensure_open(self, None, IntentError)
                if request_id in self.seen:
                    if self.seen[request_id] != signature:
                        raise IntentError("REQUEST_ID_REUSED", "同一编号不能提交不同意图")
                    return {"accepted": True, "duplicate": True}
                self.seen[request_id] = signature
            if action == "light.probe":
                result = {"available": self.light_controller.probe()}
            else:
                requested = args["percent"]
                percent = min(100, max(0, requested))
                if not self.light_controller.set_percent(percent):
                    with self.lock:
                        if self.seen.get(request_id) == signature:
                            self.seen.pop(request_id)
                    raise IntentError("LIGHT_UNAVAILABLE", "灯光不可用，请检查照明连接", 503)
                result = {"percent": percent, "requested_percent": requested, "clamped": percent != requested}
                if result["clamped"]:
                    result["message"] = f"亮度超出范围，已限制为 {percent}%"
            with self.lock:
                while len(self.seen) > 512:
                    self.seen.popitem(last=False)
            return {"accepted": True, "duplicate": False, **result}

    def submit(self, payload):
        with self.lock:
            kiosk_exit.ensure_open(self, payload.get("intent") if isinstance(payload, dict) else None, IntentError)
            self._check_arm_session(refresh_positions=True)
        if not isinstance(payload, dict) or payload.get("protocol") != VERSION:
            raise IntentError("PROTOCOL_MISMATCH", "需要 mcv-web-v1 协议", 400)
        request_id = payload.get("request_id")
        if not isinstance(request_id, str) or not 1 <= len(request_id) <= 128:
            raise IntentError("INVALID_REQUEST_ID", "需要唯一 request_id", 400)
        action = payload.get("intent")
        args = payload.get("args", {})
        if not isinstance(args, dict):
            raise IntentError("INVALID_ARGS", "args 必须是对象", 400)
        if action == "arm" and args not in ({}, {"mode": "session"}, {"mode": "session", "scope": "workflow"}):
            raise IntentError("INVALID_ARGS", "arm 仅接受空参数或 mode=session", 400)
        signature = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        if action == "camera.capture":
            if args:
                raise IntentError("INVALID_ARGS", "拍照存证不接受参数", 400)
            return self._capture_preview(request_id, signature)
        if action in ("dataset.edit", "dataset.send", "dataset.retry"):
            return self._submit_selection(action, args, request_id, signature)
        if action in ("dataset.open", "dataset.capture", "dataset.close"):
            return self._submit_dataset(action, args, request_id, signature)
        if action in ("light.set", "light.probe"):
            return self._submit_light(action, args, request_id, signature)
        if self.mode == "real" and action in ("arm", "zero"):
            with self.lock:
                fresh = not self.worker_busy and request_id not in self.seen
                arm_generation = self.generation
            if fresh:
                self.refresh_z_limits(before_arm=True)
        with self.lock:
            kiosk_exit.ensure_open(self, action, IntentError)
            self._check_arm_session()
            if request_id in self.seen:
                if self.seen[request_id] != signature:
                    raise IntentError("REQUEST_ID_REUSED", "同一编号不能提交不同意图")
                return {"accepted": True, "duplicate": True}
            # Explicit session cancellation is immediate even if the existing
            # workflow/busy gate subsequently refuses reset or disarm itself.
            active_controller = self.adjust_controller or self.controller
            was_workflow = active_controller.workflow_armed
            if action == "jog" and active_controller.arm_session_timed_out and not self.state["stopped"]:
                raise IntentError("JOG_NOT_ARMED", "持续武装已空闲超时，请重新武装")
            if action in ("disarm", "reset") and (active_controller.arm_mode == "session" or self.worker_busy):
                active_controller.disarm(action.upper())
            if action == "stop":
                self.generation += 1
                self.state.pop("scan_preview", None)
                self.state.update(stopped=True, phase="stopped", pump=False, confirmation=None)
                self._invalidate_cached_positions()
                self.sink.stop()
                if self.adjust_sink:
                    self.adjust_sink.stop()
                    self.state["adjustment"]["invalidated"] = True
                from microcleaning.control_system.planning.stage2_position import mark_unknown
                mark_unknown(self.position_path, run_id=self.session, reason="STOP; human reference required")
                if self.adjust_sink:
                    mark_unknown(self.adjust_position_path, run_id=self.session, reason="STOP during adjustment")
                if self.mode == "real":
                    self._log("已请求停止实机点动；重新归零后才能点动")
                else:
                    self._log("已停止 Mock 流转；重新归零后才能点动")
            elif action == "disarm" and was_workflow:
                self._publish()
            elif action == "workflow.activity":
                if args or not active_controller.workflow_activity():
                    raise IntentError("NOT_ARMED", "流程未武装或已过期")
            elif action == "confirm":
                pending = self.confirm.poll_request()
                answer = args.get("answer")
                if type(answer) is not bool:
                    raise IntentError("INVALID_ANSWER", "确认必须是布尔值", 400)
                if not pending or pending["id"] != args.get("id") or pending["deadline"] <= time.monotonic():
                    raise IntentError("CONFIRM_EXPIRED", "确认已过期或编号不匹配")
                if pending["kind"] == "motion":
                    try:
                        with active_controller.motion_authorization():
                            accepted = pending["deadline"] > time.monotonic() and self.confirm.reply(answer)
                    except PermissionError:
                        accepted = False
                else:
                    accepted = self.confirm.reply(answer)
                if not accepted:
                    raise IntentError("CONFIRM_EXPIRED", "确认已处理")
                self.state["confirmation"] = None
                self._publish()
            elif action == "maintenance.unlock":
                if self.pin is None:
                    raise IntentError("PIN_NOT_CONFIGURED", "本机维护 PIN 未配置，请联系维护人员", 403)
                now = time.monotonic()
                self.pin_attempts = [t for t in self.pin_attempts if now - t < 60]
                if len(self.pin_attempts) >= 5:
                    raise IntentError("PIN_RATE_LIMIT", "尝试过多，请一分钟后重试", 429)
                self.pin_attempts.append(now)
                if not hmac.compare_digest(str(args.get("pin", "")), self.pin):
                    raise IntentError("PIN_INVALID", "PIN 不正确", 403)
                self.maintenance_until = now + 120
                self._publish()
            elif action == "maintenance.action":
                if self.maintenance_until <= time.monotonic():
                    raise IntentError("MAINTENANCE_LOCKED", "请先输入维护 PIN", 403)
                command = args.get("command")
                if command not in ("continue", "restart_ui", "exit", "reboot"):
                    raise IntentError("INVALID_COMMAND", "未知维护命令", 400)
                if command != "continue":
                    kiosk_exit.request(self, command, IntentError)
                self.maintenance_until = 0
                self._publish()
            else:
                if self.worker_busy:
                    raise IntentError("BUSY", "操作尚未结束；可随时停止")
                if self.mode == "real":
                    if self.xy_profile_error and action in ("arm", "jog", "detect", "scan.focus", "calibration.capture"):
                        raise IntentError("PROFILE_INVALID", self.xy_profile_error)
                    if action in ("arm", "zero") and (not fresh or arm_generation != self.generation):
                        raise IntentError("BUSY", "状态已变，请重新确认")
                    if action in ("arm", "zero") and self._unowned_z_busy:
                        raise IntentError("Z_BUSY", self._power_reason())
                    if action in ("arm", "zero", "jog", "scan.focus") and (
                            self.motor_power is not True or action != "zero" and self._lost_reference):
                        raise IntentError("MOTOR_POWER_LOST", self._power_reason())
                    if action in ("clean", "recheck.rewash", "recheck.finish"):
                        raise IntentError("REAL_CLEAN_NOT_SUPPORTED", "Real 模式仅接通点动，当前桥未接入实机清洗")
                    if action in ("target.enter", "target.leave", "target.spray", "target.recheck"):
                        raise IntentError("REAL_JOG_ONLY", "此动作当前使用模拟处理台；实机移动请进入人工微调")
                adjustment = self.state["adjustment"]
                if adjustment is not None and action not in (
                        "zero", "arm", "disarm", "jog", "light", "adjust.enter", "adjust.next", "adjust.back",
                        "adjust.exit", "adjust.commit", "adjust.cancel") and not (
                        action == "workflow.finish" and self.state["stopped"]):
                    raise IntentError("ADJUSTMENT_ACTIVE", "请先完成或撤销人工微调")
                knob_request_id = None
                if action == "jog" and "source" in args:
                    if ((adjustment is not None and self.mode != "real")
                            or (self.state["treatment"] or {}).get("active")):
                        raise IntentError("INVALID_JOG", "旋钮仅支持独立点动", 400)
                    fields = {"direction", "steps", "source"} if "direction" in args else {"dx", "dy", "steps", "source"}
                    if args["source"] != "knob" or set(args) != fields:
                        self._active_sink().disarm("INVALID_JOG")
                        raise IntentError("INVALID_JOG", "旋钮点动来源或字段无效", 400)
                    knob_request_id = request_id
                    args = {key: value for key, value in args.items() if key != "source"}
                if action == "zero":
                    if self._cal_focus_in_progress or (self.state.get("calibration") or {}).get("wizard"):
                        self.sink.disarm("CALIBRATION_ZERO")
                        self._clear_calibration()
                    if (adjustment is not None and not adjustment["invalidated"]
                            and (any(adjustment["delta_steps"].values()) or adjustment["cancelling"])):
                        raise IntentError("ADJUSTMENT_PENDING", "请先确认或撤销当前偏移，再重记参考点")
                    self._launch(self._zero)
                elif action == "reset":
                    self.generation += 1
                    self.sink.disarm("RESET")
                    if self._focus_config.search_mode != "robust":
                        from demo.autofocus import FocusConfig
                        self._focus_config = FocusConfig.from_config({"search_mode": "robust"})
                    self._clear_calibration()
                    from demo.closed_loop_fixture import MockFrames
                    self.frames = MockFrames("success")
                    if self.mode == "mock":
                        self.serial.frames = self.frames
                    self.instances = {}
                    self.manual_contexts.clear()
                    self.dataset_sources = {}
                    self.state["error"] = None
                    self.state.update(phase="idle", camera=False, pump=False, stopped=False,
                        step=-1, selected=None, targets=[], report=None, frame=None, focus=None,
                        panorama=None, scan=None, target_focus=None, scan_focus=None, current_round=0, rounds=[], recheck=None,
                        adjustment_history=[], treatment=None, workflow=None)
                    if self.mode == "real":
                        self.state["evidence"] = "mock"
                    self._log("工作流已复位；点动仍需有效参考点")
                    self._save_scan_checkpoint()
                elif self.state["stopped"] and action not in ("target.leave", "recheck.finish", "workflow.finish"):
                    raise IntentError("STOPPED", "停止后请先复位或归零")
                elif action == "arm":
                    if self._active_sink().position().xy() is None:
                        raise IntentError("POSITION_UNKNOWN", "位置未知：先人工对位并归零")
                    mode = "session" if args else "once"
                    preparing = args.get("scope") == "workflow"
                    workflow = mode == "session" and self._workflow_arm_context(preparing=preparing)
                    if preparing and not workflow:
                        raise IntentError("WORKFLOW_NOT_READY", "请先准备本轮扫描并确认参考点")
                    if workflow:
                        active_controller.arm(mode="session", workflow=True)
                        self._log("流程已武装：停止、退出流程或连续 10 分钟无操作时解除")
                    else:
                        self._active_sink().arm(mode=mode)
                        self._log("已持续武装：空闲 15 秒后自动解除" if mode == "session"
                            else "已武装：只放行下一次点动尝试")
                elif action == "disarm":
                    self._active_sink().disarm()
                    self._publish()
                elif action in ("target.enter", "target.leave", "target.spray", "target.recheck"):
                    self._treatment_action(action, args)
                elif isinstance(action, str) and action.startswith("adjust."):
                    self._adjust_action(action)
                elif action == "jog" and "direction" in args:
                    self._request_z_jog(args, knob_request_id=knob_request_id)
                elif action == "home_z":
                    self._request_home_z(args)
                elif action == "jog":
                    if adjustment is not None and (adjustment["step"] != "align" or adjustment["cancelling"]):
                        self._active_sink().disarm("ADJUSTMENT_ALIGNMENT_REQUIRED")
                        raise IntentError("ADJUSTMENT_ALIGNMENT_REQUIRED", "仅对位步骤允许新的点动")
                    from demo.jog_panel import JogIntent
                    try:
                        axis_steps = args.get("axis_steps")
                        if axis_steps is not None:
                            if (not isinstance(axis_steps, list) or adjustment is not None
                                    or not (self.state["treatment"] or {}).get("active")):
                                raise ValueError("每轴步数仅接受处理台的双元素列表")
                            axis_steps = tuple(axis_steps)
                        intent = JogIntent(args.get("dx"), args.get("dy"), args.get("steps"), axis_steps=axis_steps,
                                           from_knob=knob_request_id is not None)
                        if intent.from_knob and intent.dx and intent.dy:
                            raise ValueError("旋钮每次只允许一个运动轴")
                    except (ValueError, TypeError) as exc:
                        self._active_sink().disarm("INVALID_JOG")
                        raise IntentError("INVALID_JOG", str(exc), 400) from exc
                    self._launch(lambda gen: self._jog(gen, intent, knob_request_id=knob_request_id))
                elif action == "camera.open":
                    if self.state["phase"] != "idle":
                        raise IntentError("INVALID_PHASE", "新一轮请先复位")
                    self.state.update(camera=True, phase="live")
                    if self.mode == "real":
                        self._start_camera_preview()
                        self._log("显微预览已请求 · 相机不可用时显示 Mock 替代帧")
                    else:
                        self._frame()
                        self._log("Mock 合成画面已打开")
                elif action == "camera.restart":
                    if args or self.mode != "real" or self.state["phase"] not in ("idle", "live", "review"):
                        raise IntentError("CAMERA_RESTART_UNAVAILABLE", "当前流程不能重新请求实机相机")
                    self._launch(self._restart_camera)
                elif action in ("scan.focus", "scan.skipFocus"):
                    calibration = action == "scan.focus" and set(args) == {"calibration"} and args["calibration"] is True
                    if calibration and self.maintenance_until <= time.monotonic():
                        raise IntentError("MAINTENANCE_LOCKED", "请重新输入维护 PIN", 403)
                    if self._cal_focus_in_progress or (self.state.get("calibration") or {}).get("wizard"):
                        if not calibration:
                            raise IntentError("CALIBRATION_ACTIVE", "请先退出标定，回到样品起点重新对焦")
                        self._clear_calibration()
                    if calibration:
                        self.state["scan_focus"] = None
                    self._cal_focus_in_progress = calibration
                    self._request_scan_focus({} if calibration else args, skip=action == "scan.skipFocus")
                elif action == "detect":
                    if self._cal_focus_in_progress or (self.state.get("calibration") or {}).get("wizard"):
                        raise IntentError("CALIBRATION_ACTIVE", "请先结束标定，回到样品起点重新对焦")
                    if self.state["phase"] != "live":
                        raise IntentError("INVALID_PHASE", "请先打开摄像头")
                    if self.mode == "mock" and not args and not self.state["scan_focus"]:
                        self._launch(self._detect)
                    else:
                        self._request_scan(args)
                elif action == "rescan":
                    if self.state["phase"] != "review":
                        raise IntentError("INVALID_PHASE", "仅全图审核时允许重新扫描")
                    if self.mode == "mock" and not args and not self.state["scan_focus"]:
                        self.sink.disarm()
                        self._launch(self._detect)
                    else:
                        self._request_scan(args)
                elif action in ("target.select", "target.review"):
                    if self.state["phase"] != "review" and not (
                            action == "target.select" and self.state["phase"] in ("recheck_decision", "done")):
                        raise IntentError("INVALID_PHASE", "仅审核阶段允许修改目标")
                    target = next((t for t in self.state["targets"] if t["id"] == args.get("id")), None)
                    if target is None:
                        raise IntentError("TARGET_UNKNOWN", "目标不存在", 400)
                    if action == "target.review":
                        included = args.get("included", args.get("approved"))
                        if type(included) is not bool or ("approved" in args and (
                                type(args["approved"]) is not bool or args["approved"] != included)):
                            raise IntentError("INVALID_ARGS", "审核值必须是布尔值", 400)
                        target["included"] = target["approved"] = included
                    self.state["selected"] = target["id"]
                    if action == "target.review":
                        self._save_session()
                    self._publish()
                elif action == "target.annotate":
                    self._annotate_target(args)
                elif action in ("target.focus", "target.position"):
                    self._request_target_focus(args, position_only=action == "target.position")
                elif action in ("workflow.step", "workflow.adaptive", "workflow.align",
                                "workflow.visit", "workflow.decide"):
                    self._six_action(action, args)
                elif action in ("calibration.apply", "calibration.rollback"):
                    xy_profile.change(self, action, args, IntentError)
                elif action in ("calibration.prepare", "calibration.capture", "calibration.cancel"):
                    self._wizard_action(action, args)
                elif action in ("calibration.measure", "calibration.approve"):
                    self._calibration_action(action, args)
                elif action in ("workflow.simulate", "workflow.finish"):
                    self._workflow_action(action, args)
                elif action == "target.add":
                    if self.state["phase"] != "review":
                        raise IntentError("INVALID_PHASE", "仅全图审核阶段允许人工补标")
                    if self.mode == "real":
                        raise IntentError("SHAPE_REQUIRED", "请在全图上画出目标形状后保存")
                    gx, gy = args.get("gx"), args.get("gy")
                    if any(isinstance(v, bool) or not isinstance(v, (int, float))
                            for v in (gx, gy)) or not (0 <= gx <= 30 and 0 <= gy <= 20):
                        raise IntentError("INVALID_COORDINATES", "补标需要范围内的有限全图坐标（mm）", 400)
                    target_id = f"T{len(self.state['targets']) + 1}"
                    self.state["targets"].append(self._target(target_id, "manual", gx, gy))
                    self.state["selected"] = target_id
                    self._save_session()
                    self._log(f"人工补标 {target_id} · 全图坐标 X {gx:.2f} mm / Y {gy:.2f} mm · 默认纳入")
                elif action == "target.close":
                    self.state["selected"] = None
                    self._publish()
                elif action == "clean":
                    if self.state["workflow"] is not None:
                        raise IntentError("WORKFLOW_ACTION_REQUIRED", "请在扫描工作台开始模拟喷洗与复检")
                    targets = [t["id"] for t in self.state["targets"] if t["included"]]
                    if self.state["phase"] != "review" or not targets:
                        raise IntentError("NO_APPROVED_TARGETS", "请先识别并审核至少一个目标")
                    self.sink.disarm()
                    self._launch(lambda gen: self._clean(gen, targets))
                elif action == "recheck.rewash":
                    if self.state["workflow"] is not None:
                        raise IntentError("WORKFLOW_ACTION_REQUIRED", "本次模拟结果和报告可在扫描工作台查看")
                    if self.state["phase"] not in ("recheck_decision", "done") or not self.state["recheck"]:
                        raise IntentError("RECHECK_REQUIRED", "请先完成本轮复检")
                    targets = list(self.state["recheck"]["below_ids"])
                    if not targets:
                        raise IntentError("NO_RESIDUAL_TARGETS", "本轮纳入目标全部达标，请结束并生成报告")
                    self.sink.disarm()
                    self._launch(lambda gen: self._clean(gen, targets))
                elif action == "recheck.finish":
                    if self.state["workflow"] is not None:
                        raise IntentError("WORKFLOW_ACTION_REQUIRED", "请在扫描工作台查看或生成运行报告")
                    self.sink.disarm()
                    self._finish_report()
                elif action == "light":
                    if type(args.get("enabled")) is not bool:
                        raise IntentError("INVALID_ARGS", "开关值必须是布尔值", 400)
                    self.state["preview_light"] = args["enabled"]
                    self._publish()
                else:
                    raise IntentError("UNKNOWN_INTENT", "未知意图", 400)
            if action not in ("arm", "disarm", "stop", "reset", "workflow.activity"):
                (self.adjust_controller or self.controller).workflow_activity()
            self.seen[request_id] = signature
            while len(self.seen) > 512:
                self.seen.popitem(last=False)
            return {"accepted": True, "duplicate": False}

    def close(self):
        self.closed.set()
        with self.lock:
            self.generation += 1
            self.confirm.cancel_all()
            self.sink.stop()
            if self.adjust_sink:
                self.adjust_sink.stop()
            self._publish()
        if self.worker:
            self.worker.join(3)
        self.poller.join(1)
        self.light_controller.close()
        self.capture_store.close()
        self.workflow_archive.close()
        if self._camera_provider is not None:
            self._camera_provider.close()
        if self._camera_publisher is not None:
            self._camera_publisher.join(1)

class Server(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, address, bridge):
        if address[0] != "127.0.0.1":
            raise ValueError("Only 127.0.0.1 is allowed")
        self.bridge = bridge
        super().__init__(address, Handler)
        kiosk_exit.attach(self)

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _allowed(self, *, write=False):
        expected = f"127.0.0.1:{self.server.server_port}"
        if self.headers.get("Host") != expected:
            raise IntentError("HOST_DENIED", "仅允许本机地址", 403)
        origin = self.headers.get("Origin")
        if origin and origin != "http://" + expected:
            raise IntentError("ORIGIN_DENIED", "跨站请求被拒绝", 403)
        supplied = self.headers.get("X-MCV-Token", "")
        if write and (not supplied.isascii() or not hmac.compare_digest(supplied, self.server.bridge.token)):
            raise IntentError("TOKEN_DENIED", "页面会话已过期，请刷新", 403)

    def _headers(self, status, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
        self.end_headers()

    def _json(self, status, payload):
        self._headers(status, "application/json; charset=utf-8")
        self.wfile.write(json.dumps({"protocol": VERSION, **payload}, ensure_ascii=False).encode())

    def _dataset_json(self, payload):
        self._headers(200, "application/json; charset=utf-8")
        self.wfile.write(json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    def _dataset_post(self, path, payload):
        expected = {"run_id"} if path.endswith("request-upload") else {"run_id", "zip_sha256", "remote_path"}
        if not isinstance(payload, dict) or set(payload) != expected:
            raise DatasetError("INVALID_FIELDS", "数据包请求字段不符合接口约定", 400)
        store = self.server.bridge.dataset
        if path.endswith("request-upload"):
            return store.request_upload(payload["run_id"])
        return store.ack(payload["run_id"], payload["zip_sha256"], payload["remote_path"])

    def _capture_read(self, path):
        self._allowed(write=True)
        query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
        bridge = self.server.bridge
        store = bridge.capture_store
        try:
            # Read only registered local files. Transport state is a cached snapshot,
            # never a live share read. STOP and physical guards have a separate lock.
            with bridge._dataset_intent_lock:
                if path == "/api/capture/groups" and not query:
                    result = store.selection_list()
                    for group in result["groups"]:
                        group["selection_sha256"] = bridge._selection_digest(group)
                elif (path == "/api/capture/photo" and set(query) == {"group_id", "file"}
                      and all(len(v) == 1 and v[0] for v in query.values())):
                    result = store.selection_image(query["group_id"][0], query["file"][0])
                else:
                    raise IntentError("INVALID_ARGS", "请指定单个采集组和原始照片名", 400)
        except (OSError, ValueError) as exc:
            raise IntentError("CAPTURE_NOT_FOUND", "无法读取本机照片或记录", 404) from exc
        if isinstance(result, bytes):
            self._headers(200, "image/png")
            self.wfile.write(result)
        else:
            self._json(200, result)

    def do_GET(self):
        try:
            self._allowed()
            path = unquote(urlsplit(self.path).path)
            if path.startswith("/api/capture/"):
                return self._capture_read(path)
            preview = re.fullmatch(r"/api/recheck-preview/([a-f0-9]{24})", path)
            if preview:
                self._allowed(write=True)
                if urlsplit(self.path).query:
                    raise IntentError("INVALID_ARGS", "复检对照不接受路径参数", 400)
                from demo.recheck_preview import read_preview
                try:
                    return self._json(200, read_preview(self.server.bridge, preview[1]))
                except (ValueError, OSError) as exc:
                    raise IntentError("RECHECK_PREVIEW_UNAVAILABLE", "本轮复检图像不可用，请核对记录", 404) from exc
            status = re.fullmatch(r"/workflow-runs/([a-f0-9]{24})/status\.json", path)
            if status:
                report = self.server.bridge.workflow_archive.status(status[1])
                if report is None:
                    raise IntentError("NOT_FOUND", "运行报告状态不存在", 404)
                return self._json(200, report)
            workflow = re.fullmatch(
                r"/workflow-runs/([a-f0-9]{24})/(report\.(?:html|json)|(?:scan_manifest|sha256)\.json|panorama(?:_preview)?\.png)",
                path,
            )
            if workflow:
                root = self.server.bridge.root / "workflow-runs"
                directory = root / workflow[1]
                artifact = (directory / workflow[2]).resolve()
                if artifact.parent != directory or not artifact.is_file():
                    raise IntentError("NOT_FOUND", "运行报告文件不存在", 404)
                media = {".html": "text/html; charset=utf-8", ".json": "application/json; charset=utf-8", ".png": "image/png"}
                with artifact.open("rb") as file:
                    self._headers(200, media[artifact.suffix])
                    shutil.copyfileobj(file, self.wfile)
                return
            aligned = re.fullmatch(r"/api/analysis/([a-f0-9]{24})/preview\.png", path)
            if aligned:
                root = (self.server.bridge.root / "analysis").resolve()
                artifact = (root / aligned[1] / "preview.png").resolve()
                if not artifact.is_relative_to(root) or not artifact.is_file():
                    raise IntentError("NOT_FOUND", "复查图不存在", 404)
                with artifact.open("rb") as image:
                    self._headers(200, "image/png")
                    shutil.copyfileobj(image, self.wfile)
                return
            scan = re.fullmatch(r"/api/scans/([a-f0-9]{24})/(panorama(?:_preview)?\.png)", path)
            if scan:
                root = (self.server.bridge.root / "scans").resolve()
                artifact = (root / scan[1] / scan[2]).resolve()
                if not artifact.is_relative_to(root) or not artifact.is_file():
                    raise IntentError("NOT_FOUND", "扫描全图不存在", 404)
                with artifact.open("rb") as image:
                    self._headers(200, "image/png")
                    shutil.copyfileobj(image, self.wfile)
                return
            if path == "/api/dataset/status":
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                if set(query) != {"run_id"} or len(query["run_id"]) != 1:
                    raise DatasetError("INVALID_FIELDS", "需要唯一 run_id 查询参数", 400)
                store = self.server.bridge.dataset
                with store.lock:
                    status = store.status(query["run_id"][0])
                    manifest = json.loads((store.runs / status["run_id"] / "manifest.json").read_text(encoding="utf-8"))
                    status.update(zip_bytes=len(store._zip(status)), file_count=len(manifest["files"]),
                        dest_label=os.environ.get("MCV_DATASET_DEST_LABEL", r"D:\ShareCache\孙佳俊\数据集\触摸屏"))
                return self._dataset_json(status)
            if path == "/api/dataset/packages":
                return self._dataset_json(self.server.bridge.dataset.packages())
            if path.startswith("/api/dataset/package/"):
                data = self.server.bridge.dataset.download(path.removeprefix("/api/dataset/package/"))
                self._headers(200, "application/zip")
                self.wfile.write(data)
                return
            if path == "/api/health":
                bridge = self.server.bridge
                return self._json(200, {"status": "ok", "mode": bridge.mode, "session": bridge.session, **kiosk_exit.identity()})
            if path == "/api/state":
                if self.server.bridge._z_limits_enabled():
                    self.server.bridge.refresh_z_limits()
                state = self.server.bridge.snapshot()
                state.pop("protocol", None)
                return self._json(200, state)
            if path == "/api/events":
                self._headers(200, "text/event-stream; charset=utf-8")
                last = -1
                while not self.server.bridge.closed.is_set():
                    snapshot = self.server.bridge.snapshot()
                    revision = snapshot["revision"]
                    if revision != last:
                        self.wfile.write(("id: " + str(revision) + "\nevent: state\ndata: " +
                            json.dumps(snapshot, ensure_ascii=False) + "\n\n").encode("utf-8"))
                        last = revision
                    else:
                        # Browser EventSource cannot observe SSE comments. A heartbeat
                        # describes only transport liveness, never a sensor reading.
                        stamp = {"session": snapshot["session"], "revision": revision}
                        self.wfile.write(("event: heartbeat\ndata: " + json.dumps(stamp) + "\n\n").encode())
                    self.wfile.flush()
                    with self.server.bridge.changed:
                        self.server.bridge.changed.wait(timeout=1)
                return
            if path == "/xy-scale-constants.js":
                from demo import xy_scale

                xy_val = xy_scale.scale_number(self.server.bridge._xy_steps_per_mm())
                z_val = xy_scale.scale_number(xy_scale.Z_STEPS_PER_MM)
                body = f"export const DEFAULT_XY_STEPS_PER_MM = {xy_val};\nexport const Z_STEPS_PER_MM = {z_val};\n"
                self._headers(200, "text/javascript; charset=utf-8")
                self.wfile.write(body.encode("utf-8"))
                return
            target = (WEBROOT / ("index.html" if path == "/" else path.lstrip("/"))).resolve()
            if not target.is_relative_to(WEBROOT.resolve()) or not target.is_file() or target.suffix not in (".html", ".js", ".css", ".png", ".webp", ".svg", ".woff2"):
                raise IntentError("NOT_FOUND", "资源不存在", 404)
            mime = {".js": "text/javascript", ".css": "text/css", ".html": "text/html"}.get(target.suffix) or mimetypes.guess_type(target)[0]
            self._headers(200, (mime or "application/octet-stream") + ("; charset=utf-8" if target.suffix in (".js", ".css", ".html") else ""))
            self.wfile.write(target.read_bytes())
        except (IntentError, DatasetError) as exc:
            self._json(exc.status, {"error": exc.code, "message": str(exc)})
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def do_POST(self):
        try:
            self._allowed(write=True)
            path = urlsplit(self.path).path
            if path not in ("/api/intents", "/api/treatment", "/api/guide-hide",
                            "/api/dataset/request-upload", "/api/dataset/ack"):
                raise IntentError("NOT_FOUND", "端点不存在", 404)
            if self.headers.get_content_type() != "application/json":
                raise IntentError("CONTENT_TYPE", "只接受 JSON", 415)
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                raise IntentError("BODY_SIZE", "无效长度", 400)
            if not 0 < length <= 8192:
                raise IntentError("BODY_SIZE", "请求不得超过 8192 字节", 413)
            self.connection.settimeout(3)
            try:
                payload = json.loads(self.rfile.read(length))
            except (ValueError, TimeoutError):
                raise IntentError("INVALID_JSON", "无效 JSON", 400)
            if path.startswith("/api/dataset/"):
                return self._dataset_json(self._dataset_post(path, payload))
            if path == "/api/guide-hide":
                return self._json(200, self.server.bridge.hide_guide(payload))
            result = (self.server.bridge.treatment_action(payload) if path == "/api/treatment"
                      else self.server.bridge.submit(payload))
            kiosk_exit.reply(self, result, payload)
        except (IntentError, DatasetError) as exc:
            self._json(exc.status, {"protocol": TREATMENT_VERSION if urlsplit(self.path).path == "/api/treatment" else VERSION,
                "error": exc.code, "message": str(exc)})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            self._json(500, {"error": "INTERNAL_ERROR", "message": "操作失败，请检查本机日志"})

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--mock", action="store_true")
    modes.add_argument("--real", action="store_true")
    modes.add_argument("--connect-only", action="store_true")
    parser.add_argument("--serial-port", help="Real 点动使用的串口号，也可从 kiosk 配置读取")
    parser.add_argument("--output-root", type=Path, default=PROJECT / "output" / "web_kiosk")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--control-path", type=Path)
    args = parser.parse_args()
    if args.connect_only:
        parser.error("MODE_NOT_ALLOWED: Web Kiosk 不支持仅连接模式")
    mode = "real" if args.real else "mock"
    try:
        bridge = Bridge(args.output_root, mode=mode, config_path=args.config,
                        control_path=args.control_path, serial_port=args.serial_port)
    except IntentError as exc:
        parser.error(f"{exc.code}: {exc}")
    server = Server(("127.0.0.1", args.port), bridge)
    try:
        print(f"{mode.title()} Web Kiosk: http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever(poll_interval=.2)
    except KeyboardInterrupt:
        pass
    finally:
        bridge.close()
        server.server_close()

if __name__ == "__main__":
    main()

