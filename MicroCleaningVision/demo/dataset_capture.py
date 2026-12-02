"""Metadata contract for dataset photos captured by the kiosk."""

import base64
from datetime import datetime
import math
import re
import uuid


DATASET_INBOX = "dataset_inbox"
DEFAULT_FOCUS_THRESHOLD = 20.0  # Provisional; adjust against on-site images.
ROLES = frozenset(("pre_develop", "golden_clean", "post_spray", "recheck"))
GROUP_TYPES = ("process", "focus_stack")
REQUIRED_FIELDS = ("part_id", "design_id", "batch_id", "resin_batch")
OPTIONAL_FIELDS = ("operator", "calibration_id", "scale_um_per_px", "device", "notes")
_PART_ID = re.compile(r"[\w-][\w.-]{0,47}")
GROUP_ID = re.compile(r"grp-[0-9]{8}-[\w-][\w.-]{0,47}-[0-9]{1,39}")
PNG_PREFIX = "data:image/png;base64,"


def focus_threshold(configured):
    if type(configured) in (int, float) and 0 <= configured < math.inf:
        return float(configured)
    return DEFAULT_FOCUS_THRESHOLD


def _registration_fields(args, fields):
    if set(args).difference(fields):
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


def new_group(args):
    group_type = args.get("group_type", "process")
    if group_type not in GROUP_TYPES:
        raise ValueError("group_type 须为 process 或 focus_stack")
    fields = _registration_fields({key: value for key, value in args.items() if key != "group_type"},
                                  REQUIRED_FIELDS + OPTIONAL_FIELDS)
    part_id = fields["part_id"]
    if not _PART_ID.fullmatch(part_id):
        raise ValueError("零件编号限 1–48 个字母、数字、下划线、连字符或点，首位不能是点")
    now = datetime.now().astimezone()
    # A decimal identifier needs no shared counter across captures, stations or restarts.
    return dict(group_id=f"grp-{now:%Y%m%d}-{part_id}-{uuid.uuid4().int}",
                created_at=now.isoformat(timespec="milliseconds"), group_type=group_type, **fields)


def complete_group(group, args):
    changes = _registration_fields(args, OPTIONAL_FIELDS)
    return {**group, **{key: changes[key] for key in args}}


def laplacian_variance(gray):
    import cv2

    return round(float(cv2.Laplacian(gray, cv2.CV_64F).var()), 1)


def preview_gray(frame):
    import cv2
    import numpy as np

    png = base64.b64decode(frame.removeprefix(PNG_PREFIX), validate=True)
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("实时预览帧格式错误")
    gray = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        raise ValueError("无法解码实时预览帧")
    return gray
