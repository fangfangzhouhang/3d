"""Metadata and filename contract for dataset photos captured by the kiosk."""

import base64
from datetime import datetime
import math
import re
import uuid


DATASET_INBOX = "dataset_inbox"
DEFAULT_FOCUS_THRESHOLD = 20.0  # Provisional; adjust against on-site images.
ROLES = frozenset(("pre_develop", "golden_clean", "post_spray", "recheck"))
CATEGORY_DIRS = {"已固化的标准件": "cured_standard", "未固化": "uncured"}
REQUIRED_FIELDS = ("design_id", "batch_id", "resin_batch", "category")
OPTIONAL_FIELDS = ("operator", "calibration_id", "scale_um_per_px", "notes")
_FILENAME_IDS = {"part_id": "part", "device": "device", "setup_id": "setup"}
FILENAME_FIELDS = tuple(_FILENAME_IDS)
_FILENAME_ID = re.compile(r"[\w-][\w.-]{0,47}")
GROUP_ID = re.compile(r"grp-[0-9]{8}-[\w-][\w.-]{0,47}-[0-9]{1,39}")
PNG_PREFIX = "data:image/png;base64,"


def focus_threshold(configured):
    if type(configured) in (int, float) and 0 <= configured < math.inf:
        return float(configured)
    return DEFAULT_FOCUS_THRESHOLD


def _registration_fields(args, fields):
    if not isinstance(args, dict) or set(args).difference(fields):
        raise ValueError("样本组登记含有未知字段")
    values = {}
    for field in fields:
        value = args.get(field)
        if isinstance(value, str):
            value = value.strip() or None
        if field == "scale_um_per_px":
            if value is not None and (type(value) not in (int, float) or not 0 < value < math.inf):
                raise ValueError("标定尺度须为正数（µm/px）")
        elif value is not None and (not isinstance(value, str) or len(value) > (1000 if field == "notes" else 128)):
            raise ValueError(f"样本组字段 {field} 过长或格式错误")
        if field in REQUIRED_FIELDS and value is None:
            raise ValueError(f"样本组字段 {field} 必填")
        values[field] = value
    return values


def dataset_filename(group, filename):
    """Prefix a B1 basename with the identifiers frozen when opening a new group."""
    if "category" not in group:  # Historic B1 groups never had prefixed files.
        return filename
    prefix = []
    for field, label in _FILENAME_IDS.items():
        value = group.get(field)
        if value is None:
            continue
        if not isinstance(value, str) or not _FILENAME_ID.fullmatch(value):
            raise ValueError(f"{field} 限 1–48 个字母、数字、下划线、连字符或点，首位不能是点")
        prefix.append(f"{label}-{value}__")
    return "".join(prefix) + filename


def new_group(args):
    fields = _registration_fields(args, REQUIRED_FIELDS + FILENAME_FIELDS + OPTIONAL_FIELDS)
    if fields["category"] not in CATEGORY_DIRS:
        raise ValueError("请选择「已固化的标准件」或「未固化」")
    example = dataset_filename(fields, "camera-20000101T000000Z-0000000000.png")
    # Keep space below the Windows component limit for a sibling temporary file.
    if len(example.encode("utf-16-le")) // 2 > 240:
        raise ValueError("样本组文件名过长，请缩短零件、设备或设置编号")
    part_id = fields["part_id"] or "unassigned"
    now = datetime.now().astimezone()
    # A decimal identifier needs no shared counter across captures, stations or restarts.
    return dict(group_id=f"grp-{now:%Y%m%d}-{part_id}-{uuid.uuid4().int}",
                created_at=now.isoformat(timespec="milliseconds"), **fields)


def complete_group(group, args):
    fields = OPTIONAL_FIELDS + (("device",) if "category" not in group else ())
    changes = _registration_fields(args, fields)
    return {**group, **{key: changes[key] for key in args}}


def laplacian_variance(gray):
    import cv2

    return round(float(cv2.Laplacian(gray, cv2.CV_64F).var()), 1)


def preview_focus(frame):
    import cv2
    import numpy as np

    png = base64.b64decode(frame.removeprefix(PNG_PREFIX), validate=True)
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("实时预览帧格式错误")
    gray = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        raise ValueError("无法解码实时预览帧")
    return laplacian_variance(gray)
