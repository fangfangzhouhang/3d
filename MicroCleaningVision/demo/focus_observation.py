"""Kiosk autofocus observations, kept separate from motor commands and scan images."""
from __future__ import annotations

import hashlib
import math
import shutil
import time

from demo.autofocus import FocusSourceError


_STACK_BUDGET = 256 * 1024**2
_DISK_RESERVE = 1024**3


def _disk_free(folder):
    return shutil.disk_usage(folder).free


def activity(stage, samples):
    if stage == "positioning":
        return "positioning"
    last = samples[-1] if samples else {}
    action = last.get("action") or last.get("phase")
    if action in ("recover", "verify"):
        return action
    if stage == "return":
        return "return"
    if action in ("reverse", "refine", "origin"):
        return action
    return "refine" if stage == "fine" else "search"


def low_confidence_message(report, *, calibration=False):
    reason = report.get("reason") or ""
    if "edge" in reason:
        cause = "清晰区贴近搜索边界，请手动调近后重试"
    elif "competing" in reason or "inconsistent" in reason:
        cause = "有多个焦面或峰位不一致，请对准同一层细节"
    elif reason.startswith("final_score"):
        cause = "回焦复拍不一致，请检查振动和画面"
    elif "budget" in reason or reason == "total_travel_limit":
        cause = "已到搜索预算，请手动调近再试"
    else:
        cause = "清晰度变化不足，请对准有纹理的区域"
    z = report.get("recovery_z_um")
    if z is not None:
        label = "起点" if report.get("recovery_target") == "origin" else "候选位"
        location = f"已回到{label} {z:g} µm" if report.get("recovery_verified") else f"{label} {z:g} µm，回位图像未核实"
    else:
        location = "请核对当前位置"
    return "置信度低，" + location + "。" + cause + ("，标定需重新对焦" if calibration else "")


class FocusFrames:
    """Keep a small scalar trace. Raw pixels are local, optional and bounded."""

    def __init__(self, folder=None):
        self.folder = folder
        self.trace = []
        self.warning = None
        self._shape = self._sequence = None
        self._started = time.monotonic()
        self._remaining = _STACK_BUDGET
        self._capacity_stop = None

    def observe(self, shot, z_steps):
        import numpy as np

        frame = shot.frame
        if (not isinstance(frame, np.ndarray) or frame.dtype != np.uint8 or not frame.size
                or frame.ndim not in (2, 3) or frame.ndim == 3 and frame.shape[2] not in (1, 3)
                or self._shape is not None and self._shape != frame.shape):
            raise FocusSourceError("invalid_frame", "取帧失败或图像尺寸改变，请检查相机")
        seq = getattr(shot, "sequence", None)
        if ((seq is not None and (type(seq) is not int or seq < 0))
                or self._sequence is not None and (seq is None or seq <= self._sequence)):
            raise FocusSourceError("FOCUS_FRAME_STALE", "相机帧未更新，已停止对焦")
        if not math.isfinite(shot.exposure_us) or shot.exposure_us <= 0 or not math.isfinite(shot.gain):
            raise FocusSourceError("FOCUS_SETTINGS_CHANGED")
        self._shape, self._sequence = frame.shape, seq
        item = dict(index=len(self.trace), z_steps=z_steps, sequence=seq,
                    frame_size=[frame.shape[1], frame.shape[0]],
                    elapsed_s=round(time.monotonic() - self._started, 4))
        self.trace.append(item)
        if self.folder and not self.warning:
            self._keep(frame, item)

    def _fits(self, size, stage):
        if size > self._remaining:
            self.warning = "焦栈诊断单次保存额度不足，后续仅记录读数"
            self._capacity_stop = dict(reason="stack_budget", stage=stage, required_bytes=size,
                                       remaining_bytes=self._remaining)
            return False
        free = _disk_free(self.folder)
        if free < _DISK_RESERVE + size:
            self.warning = "焦栈诊断磁盘预留空间不足，后续仅记录读数"
            self._capacity_stop = dict(reason="disk_reserve", stage=stage, required_bytes=size,
                                       free_bytes=free, reserve_bytes=_DISK_RESERVE)
            return False
        return True

    def _keep(self, frame, item):
        import cv2

        try:
            # No pruning, overwriting or writing images to the public report tree.
            if item["index"] == 0:
                self.folder.mkdir(parents=True, exist_ok=False)
            # Preserve the raw-frame preflight. PNG can grow, and space can
            # change during encoding. Charge only bytes actually saved.
            if not self._fits(frame.nbytes, "frame"):
                return
            ok, raw = cv2.imencode(".png", frame, [cv2.IMWRITE_PNG_COMPRESSION, 1])
            if not ok:
                self.warning = "焦栈诊断图像无法保存，后续仅记录读数"
                return
            if not self._fits(raw.nbytes, "png"):
                return
            name = f"{item['index']:03d}-z{item['z_steps']}.png"
            with (self.folder / name).open("xb") as dst:
                dst.write(memoryview(raw))
            self._remaining -= raw.nbytes
            item.update(file=name, sha256=hashlib.sha256(raw).hexdigest())
        except (OSError, ValueError, cv2.error):
            self.warning = "焦栈诊断图像保存失败，后续仅记录读数"

    def summary(self):
        result = dict(frames=self.trace, save_requested=self.folder is not None,
                      warning=self.warning, elapsed_s=round(time.monotonic() - self._started, 4))
        if self._capacity_stop is not None:
            result["capacity_stop"] = self._capacity_stop
        return result
