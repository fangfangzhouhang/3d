"""Operator-led XY metrology. Motion goes only through the existing bridge worker."""
from dataclasses import asdict, dataclass, field
from hashlib import sha256
import json
import math
from pathlib import Path
import secrets
import time

import cv2
import numpy as np

from demo import kiosk_evidence as evidence, xy_scale, xy_scan
from demo.focus_run import FocusRun
from demo.jog_panel import JogIntent
from demo.mv_camera import MindVisionFrames
from microcleaning.vision import xy_calibration as metrology


def _plan(method, pitch):
    # Choose sampling density, never a permissible mechanical travel. Five
    # nominal steps cover >32 pixels even at the high end of both scale guards.
    scale = xy_scale.xy_steps_per_mm()
    um_per_px = xy_scan.PIXEL_PITCH_MM * 1000
    span = math.ceil(48 * scale * um_per_px / 1000)
    step = max(1, math.ceil(span / 2))
    if method == "ruler":
        if type(pitch) not in (float, int) or not 0 < pitch <= 10000:
            raise ValueError("请按测微尺的实际格距填写微米数")
        limit = .45 * pitch * scale * (1 - metrology.STAGE_TOLERANCE) / 1000
        step = min(step, math.ceil(limit) - 1)
        if step < 1:
            raise ValueError("当前格距太密，单步也可能错格，请改用较大格距或纹理法")
    elif method != "texture" or pitch is not None:
        raise ValueError("请选择刻线法并填写格距，或选择不带格距的纹理法")
    intervals = max(2, math.ceil(span / step))
    if intervals > 31:
        raise ValueError("所需帧数过多，请核对标定配置")
    return dict(step_steps=step, extent_steps=intervals * step,
                frames_per_sweep=intervals + 1, sweeps=3)


def _synthetic(axis, step, repeat, pitch):
    """Mock-only moving fixture. Do not source camera evidence from this path."""
    scale = xy_scan.PIXEL_PITCH_MM * 1000
    # The default X+ and Y- scan advances right and down on the mosaic.
    # A fixed feature therefore moves left and up in the next camera frame.
    shift = (-step if axis == "x" else step) * 1000 / (xy_scale.xy_steps_per_mm() * scale)
    height = min(256, xy_scan.FRAME_WIDTH_PX, xy_scan.FRAME_HEIGHT_PX)
    width = xy_scan.FRAME_WIDTH_PX if axis == "x" else xy_scan.FRAME_HEIGHT_PX
    rng = np.random.default_rng(913 + repeat)
    if pitch is None:
        field = rng.integers(25, 225, (height, width), dtype=np.uint8)
        gray = cv2.warpAffine(field, np.float32([[1, 0, shift], [0, 1, 0]]),
                              (width, height), borderMode=cv2.BORDER_REFLECT)
    else:
        y, x = np.ogrid[:height, :width]
        dx = x - width / 2 - shift
        ticks = np.rint(dx * scale / pitch)
        dark = np.clip(4.5 - np.abs(dx - ticks * pitch / scale), 0, 1)
        gray = 155 - 105 * dark * (np.abs(y - height / 2) < height / 4)
        gray = (gray + rng.integers(-2, 3, (height, width))).astype(np.uint8)
    return gray if axis == "x" else gray.T.copy()


def _check_image_direction(source, axis, scan_sign, measured_sign):
    # The fit uses signed ledger steps, not the unsigned distance travelled.
    if source == "bench" and measured_sign != -scan_sign:
        raise ValueError(f"{axis.upper()} 轴画面位移与扫描方向不符，已中止。请核对相机朝向、轴配置和当前位置后重测")


def _validate_image(image, axis, pitch):
    if pitch is not None:
        reading, _, _ = metrology._tick_features(image, axis)
        metrology._check_optics(pitch / reading.pitch_px)
    elif image.std() < 2:
        raise ValueError("纹理不足，请选择清晰的不规则细纹")


@dataclass
class _Batch:
    folder: Path
    position: object
    focus_id: str
    camera: object
    generation: int
    mode: str
    scales: dict = field(default_factory=dict)
    sweeps: dict = field(default_factory=dict)
    checks: dict = field(default_factory=dict)
    sample_settings: tuple | None = None
    sequence: int | None = None
    asset_hashes: dict[str, str] = field(default_factory=dict)

    def keep(self, name, data):
        # Commit the bytes supplied by the worker at acquisition time, never a
        # directory-wide baseline computed from files after both axes finish.
        digest = sha256(data).hexdigest()
        with (self.folder / name).open("xb") as output:
            output.write(data)
        self.asset_hashes[name] = digest

    def keep_json(self, name, data):
        self.keep(name, (json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2)
                         + "\n").encode("utf8"))

    def verify_assets(self):
        if self.folder.is_symlink() or {p.name for p in self.folder.iterdir()} != set(self.asset_hashes):
            raise ValueError("标定批次文件发生变化，请重新采集")
        for name, digest in self.asset_hashes.items():
            path = self.folder / name
            if (path.is_symlink() or not path.is_file() or path.stat().st_size > 32_000_000
                    or evidence.digest(path) != digest):
                raise ValueError("标定原图或验证记录发生变化，请重新采集")


def _message(exc):
    text = str(exc)
    if any("\u4e00" <= c <= "\u9fff" for c in text):
        return text.split("，", 1)[-1] if text.startswith("too few") else text
    if "irregular" in text or "ruler rotated" in text or "angles disagree" in text:
        return "刻线间距不匀或方向改变，请摆正并固定参照物"
    if "insufficient motion" in text or "inconsistent stage" in text:
        return "图像位移不足或方向不一致，请核对机械传动与原图"
    if isinstance(exc, OSError):
        return "保存标定记录失败，请检查可用空间和目录权限"
    if "repeated frame" in text:
        return "出现重复帧，请检查相机画面是否刷新"
    if "repeatability" in text:
        return "多遍结果不一致，请检查平台、光照和参照物是否稳定"
    return "图像未通过验证，请检查参照物方向、格距和清晰度，重新准备"


class CalibrationWizard:
    """Bridge mixin. Public operations are dispatched under Bridge.lock."""

    def _clear_calibration(self):
        self._cal_batch = None
        self._cal_focus_in_progress = False
        self.state["calibration"] = {}
        self.state["scan_focus"] = None

    def _cal_ready(self):
        focus = self.state.get("scan_focus") or {}
        position = self.sink.position()
        if (self.state["phase"] != "live" or self.state["treatment"] or self.adjust_sink
                or not self.state["camera"] or self.state["stopped"]):
            raise self._wizard_error("CALIBRATION_PHASE", "请先在新一轮打开相机并建立起点")
        if (not self._cal_focus_in_progress or focus.get("status") != "focused" or not focus.get("attempt_id")
                or not self._same_scan_origin(position, focus)):
            raise self._wizard_error("CALIBRATION_FOCUS", "请在标定起点完成自动对焦，不能跳过")
        if self._power_reason() or not self.controller.workflow_armed:
            raise self._wizard_error("CALIBRATION_ARM", self._power_reason() or "请先启用流程武装")
        if self.mode == "real" and (self._camera_provider is None or self.state["evidence"] != "camera"
                                    or self._camera_provider.preview() is None):
            raise self._wizard_error("CALIBRATION_CAMERA", "标定需实时相机画面，请检查相机")
        return position, focus["attempt_id"]

    def _cal_signs(self, origin, plan):
        cfg = self._scan_config
        signs = (cfg.get("x_direction", 1), cfg.get("y_direction", -1))
        if any(type(s) is not int or s not in (-1, 1) for s in signs):
            raise ValueError("请检查扫描轴方向配置")
        box = xy_scan.parse_xy_travel_box_steps(cfg.get("xy_travel_box_steps"))
        for i, start in enumerate(origin.xy()):
            end = start + signs[i] * plan["extent_steps"]
            if box and not box[i*2] <= min(start, end) <= max(start, end) <= box[i*2+1]:
                raise ValueError("标定路线超出已配置的 XY 行程，请重新确认起点")
        return signs

    def _wizard_action(self, action, args):
        if action == "calibration.cancel" and not args:
            if (self.state.get("calibration") or {}).get("wizard") or getattr(self, "_cal_focus_in_progress", False):
                self._clear_calibration()
                self.sink.disarm("CALIBRATION_EXIT")
            self._publish()
            return
        if self.maintenance_until <= time.monotonic():
            raise self._wizard_error("MAINTENANCE_LOCKED", "维护已超时，请重新输入 PIN", 403)
        position, focus_id = self._cal_ready()
        if action == "calibration.prepare":
            try:
                if set(args) != {"hardware", "ruler_id", "pitch_um", "method"}:
                    raise ValueError("请填写设备编号、参照物和标定方式")
                for key in ("hardware", "ruler_id"):
                    value = args[key]
                    if not isinstance(value, str) or not value.strip() or len(value) > 100 or not value.isprintable():
                        raise ValueError("请输入设备编号和参照物编号，各不超过 100 字")
                plan = _plan(args["method"], args["pitch_um"])
                plan["directions"] = self._cal_signs(position, plan)
                self._xy_steps_per_mm(strict=True)
                capture_id = secrets.token_hex(12)
                folder = self.root / "calibration" / "captures" / capture_id
                folder.mkdir(parents=True)
                batch = _Batch(folder, position, focus_id, self._camera_provider, self.generation, self.mode)
                batch.keep("hardware.txt", args["hardware"].strip().encode("utf8"))
            except (ValueError, OSError) as exc:
                raise self._wizard_error("CALIBRATION_PLAN", _message(exc)) from exc
            self._cal_batch = batch
            wizard = dict(status="ready", axis="x", hardware=args["hardware"].strip(), plan=plan,
                          method=args["method"], pitch_um=float(args["pitch_um"]) if args["pitch_um"] else None,
                          ruler_id=args["ruler_id"].strip(),
                          frames=0, total=plan["sweeps"] * plan["frames_per_sweep"], verification={},
                          source=("bench" if self.mode == "real" and type(self._camera_provider) is MindVisionFrames
                                  else "synthetic"),
                          message="请检查 X 轴方向与行程余量，确认后开始采集")
            self.state["calibration"] = dict(status="ready", wizard=wizard)
            self._publish()
            return
        cal = self.state.get("calibration") or {}
        w = cal.get("wizard") or {}
        batch = getattr(self, "_cal_batch", None)
        axis = {"ready": "x", "x_done": "y"}.get(w.get("status"))
        if not axis or not batch or action != "calibration.capture" or args != {"axis": axis}:
            raise self._wizard_error("CALIBRATION_ORDER", "请按准备、X 轴、Y 轴的顺序标定")
        if (batch.generation != self.generation or batch.position != position or batch.focus_id != focus_id
                or batch.mode != self.mode or batch.camera is not self._camera_provider):
            raise self._wizard_error("CALIBRATION_STALE", "位置、相机或焦点已改变，请重新准备标定")
        try:
            signs = self._cal_signs(position, w["plan"])
            if signs != w["plan"]["directions"]:
                raise ValueError("轴方向变化，请重新准备")
            # Copy effective integer boundaries, including mutable JSON lists.
            box = xy_scan.parse_xy_travel_box_steps(self._scan_config.get("xy_travel_box_steps"))
        except ValueError as exc:
            raise self._wizard_error("CALIBRATION_PLAN", str(exc)) from exc
        w.update(axis=axis, frames=0, status="capturing", message="正在检查首帧及参照物方向")
        cal.update(status="capturing")
        deadline = self.maintenance_until
        power = self._power_identity
        plan = dict(w["plan"])
        self._launch(lambda gen: self._capture_axis(gen, cal, batch, axis, deadline, plan, box, power))

    def _capture_axis(self, gen, cal, batch, axis, deadline, plan, box, power):
        w = cal["wizard"]
        number = "xy".index(axis)
        sign = plan["directions"][number]
        origin = batch.position
        extent = sign * plan["extent_steps"]
        start = origin.xy()[number]
        label = axis.upper()
        failure = ""

        def permitted():
            # Also runs inside motion_authorization before a wire write. Only
            # inspect memory and the camera's cached reference, never the SDK,
            # position files or the bridge lock. Latch any observed revocation.
            nonlocal failure
            if failure:
                return False
            cfg = self._scan_config
            try:
                if self.maintenance_until != deadline or deadline <= time.monotonic():
                    failure = "维护授权已过期或已更换，请核实位置并重新输入 PIN"
                elif (self.mode != batch.mode or self._camera_provider is not batch.camera
                      or not self.state["camera"] or self.state["phase"] != "live"
                      or self._cal_batch is not batch or not self._cal_focus_in_progress
                      or (self.state.get("scan_focus") or {}).get("attempt_id") != batch.focus_id):
                    failure = "标定环境、相机或焦点已变化，请重新准备"
                elif (w["plan"] != plan or self._cal_signs(origin, plan) != plan["directions"]
                      or xy_scan.parse_xy_travel_box_steps(cfg.get("xy_travel_box_steps")) != box):
                    failure = "标定方向或行程设置已变化，请重新核对范围"
                elif self._power_identity != power or self._power_reason():
                    failure = self._power_reason() or "电机供电状态变化，请核实位置"
                elif self.mode == "real" and (self.state["evidence"] != "camera"
                                               or batch.camera.preview() is None):
                    failure = "实时相机信号中断，请检查相机后重新准备"
            except (TypeError, ValueError, KeyError, AttributeError):
                failure = "标定方向、行程或相机信号异常，请重新核实"
            return not failure

        run = FocusRun(self.controller, origin, [
            ("实机" if self.mode == "real" else "模拟") + f" · 仅授权本次 {label} 轴标定",
            f"{label} 从 {start} 到 {start+extent} 步（{extent:+d} 步），三遍往返，保持 Z 不变。",
            "请确认全程净空、方向与行程余量。可随时停止，中止不自动返回。"
        ], scope="calibration", permit=permitted)

        def check():
            if not permitted():
                raise ValueError(failure)
            if not self._alive(gen) or not run.valid():
                raise ValueError(self._power_reason() or "标定已停止或武装已解除，请先核对位置")
            if self._power_reason():
                raise ValueError(self._power_reason())
            if self.sink.position() != run.expected or self._camera_provider is not batch.camera:
                raise ValueError("位置或相机已改变，请重新准备")

        def move(offset):
            check()
            expected = list(origin.xy())
            expected[number] += offset
            delta = expected[number] - run.expected.xy()[number]
            if not delta:
                return
            vector = [0, 0]
            vector[number] = 1 if delta > 0 else -1
            with run.segment():
                self._jog(gen, JogIntent(*vector, abs(delta)))
            result = self.sink.last_result
            after = self.sink.position()
            if result is None or result.status != "sent":
                if result and result.status == "declined":
                    raise ValueError("未确认本轴标定，已取消")
                raise ValueError(self._power_reason() or (result and result.message) or "移动未完成，请检查位置")
            if (after.xy() != tuple(expected) or after.reference_epoch != origin.reference_epoch
                    or after.z_steps != origin.z_steps):
                raise ValueError("位置与回执不一致，标定中止")
            run.expected = after
            check()

        try:
            batch.verify_assets()
            checks, manifests = [], []
            for repeat in range(plan["sweeps"]):
                frames, files = [], []
                for i in range(plan["frames_per_sweep"]):
                    offset = sign * i * plan["step_steps"]
                    move(offset)
                    if self.mode == "real" and self.closed.wait(self._focus_config.settle_seconds):
                        raise ValueError("标定已中止")
                    check()
                    image = self._cal_image(batch, w, axis, offset, repeat)
                    check()
                    if not i:
                        _validate_image(image, axis, w["pitch_um"])
                    name = f"{axis}-{repeat+1}-{i+1}.png"
                    ok, encoded = cv2.imencode(".png", image)
                    if not ok:
                        raise ValueError("无法保存原图，请核对存储空间")
                    batch.keep(name, encoded.tobytes())
                    frames.append((offset, image))
                    files.append([offset, name])
                    with self.lock:
                        stage = "独立验证" if repeat == 2 else "量测"
                        w.update(frames=w["frames"] + 1, message=f"{label} 轴第 {repeat+1} 遍{stage}")
                        self._publish()
                check()
                measured, _ = metrology.measure_sweep(axis, frames, source=w["source"],
                                                     pitch_um=w["pitch_um"], selected=w["method"])
                _check_image_direction(w["source"], axis, sign, 1 if measured.pixels_per_step > 0 else -1)
                checks.append(measured)
                manifests.append(files)
                # No automatic retreat from a failed, uncertain or revoked operation.
                move(0)
            scale, verification = metrology.verify_sweeps(checks)
            _check_image_direction(w["source"], axis, sign, scale.direction)
            check()
            batch.position = run.expected
            batch.sweeps[axis], batch.checks[axis], batch.scales[axis] = manifests[:2], manifests[2], scale
            batch.keep_json(f"{axis}-validation.json",
                            dict(result=verification, frames=manifests[2], reading=asdict(checks[2]),
                                 focus_id=batch.focus_id, authorization=run.run_id, source=w["source"]))
            candidate = self._cal_finish(batch, w) if axis == "y" else None
            with self.lock:
                check()
                w["verification"][axis] = verification
                if candidate:
                    cal.update(**candidate, status="candidate")
                    w.update(status="verified", version=candidate["candidate"]["version"],
                             message="两轴已完成独立验证，请核实设备编号和结果")
                    self.state["scan_focus"] = None
                    self.sink.disarm("CALIBRATION_COMPLETE")
                else:
                    w.update(status="x_done", axis="y", message="X 已验证。请摆好 Y 轴参照物，核对焦面与亮度。"
                             "若需调焦或改光，请重新准备。")
                    cal.update(status="x_done")
                self._publish()
        except Exception as exc:
            with self.lock:
                message = self._power_reason() or failure or _message(exc)
                w.update(status="failed", message=message)
                cal.update(status="failed", error=message)
                self.sink.disarm("CALIBRATION_INTERRUPTED")
                self.state["scan_focus"] = None
                self._log(message)
        finally:
            run.approved = False

    def _cal_image(self, batch, w, axis, offset, repeat):
        if self.mode == "mock":
            return _synthetic(axis, offset, repeat, w["pitch_um"])
        try:
            shot = batch.camera.refresh_capture_frame(timeout=self._focus_config.frame_timeout_seconds,
                                                       full_resolution=True)
        except Exception as exc:
            raise ValueError("相机取帧失败，请检查相机连接") from exc
        if batch.sequence is not None and shot.sequence <= batch.sequence:
            raise ValueError("相机没有刷新，请重新检查画面")
        batch.sequence = shot.sequence
        light = self.light_controller.snapshot()
        settings = shot.exposure_us, shot.gain, light["enabled"], light["percent"]
        if batch.sample_settings is not None and settings != batch.sample_settings:
            raise ValueError("采集期间曝光、增益或光照已改变，请重新准备")
        batch.sample_settings = settings
        image = shot.frame
        if image.shape[:2] != (xy_scan.FRAME_HEIGHT_PX, xy_scan.FRAME_WIDTH_PX):
            raise ValueError("相机分辨率与标定不一致，请检查原图尺寸")
        return image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    def _cal_finish(self, batch, w):
        folder = batch.folder
        batch.keep_json("batch.json", dict(source=w["source"], method=w["method"],
                        pitch_um=w["pitch_um"], ruler_id=w["ruler_id"], **batch.sweeps))
        batch.verify_assets()
        version = secrets.token_hex(12)
        path = folder.parents[1] / (version + ".xy-candidate.json")
        raw = metrology.Candidate(w["source"], w["ruler_id"], w["pitch_um"],
                                  batch.scales["x"], batch.scales["y"], w["method"])
        metrology.save_candidate(path, raw)
        candidate = dict(**evidence.summarize(path), version=version, hardware=w["hardware"],
                         capture_id=folder.name, asset_hashes=dict(batch.asset_hashes),
                         measured_at=evidence.utc())
        if evidence.candidate_hardware(self.root, candidate) != w["hardware"]:
            raise ValueError("设备编号发生变化，请重新准备")
        initial = dict.fromkeys("xy", dict(steps_per_mm=self._xy_steps_per_mm(strict=True),
                                          um_per_pixel=xy_scan.PIXEL_PITCH_MM*1000))
        active = next((r for r in reversed(evidence.approved(self.root)) if r["hardware"] == w["hardware"]), None)
        return dict(candidate=candidate, initial=initial, old=active["new"] if active else initial, active=active)
