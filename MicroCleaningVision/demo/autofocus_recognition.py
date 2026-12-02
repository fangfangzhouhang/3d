"""Reserved recognition interface for a formally saved autofocus image."""

from collections.abc import Mapping
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Protocol, TypedDict

from demo.capture_store import _write_json


# exp/cured-uncured-framework@6772a3c, configs/classes_v2.json and label_spec_v2.md.
CLASSES_V2 = frozenset(("cured_structure", "uncured_target", "substrate", "ignore_uncertain"))


class RecognitionInstance(TypedDict):
    id: int | str
    label: str
    mask: str
    confidence: float


class Recognizer(Protocol):
    def __call__(self, photo_path: Path, sidecar: Mapping) -> list[RecognitionInstance]:
        """Return predicted instances with mask PNG paths relative to the result JSON."""


def empty_recognizer(photo_path: Path, sidecar: Mapping) -> list[RecognitionInstance]:
    """Default implementation for an installation with no model connected."""
    return []


def recognition_output_path(photo_path: Path) -> Path:
    """Provide a photo-local result folder without adding a top-level B1 sidecar."""
    return photo_path.with_name(f"{photo_path.stem}.recognition") / "recognition.json"


def _mask_reference(value):
    if not isinstance(value, str) or any(char in value for char in ("\\", ":", "\x00")):
        return False
    return (all(part not in ("", ".", "..") for part in value.split("/"))
            and PurePosixPath(value).suffix.lower() == ".png")


def _validated_instances(rows):
    if not isinstance(rows, list):
        raise ValueError("recognizer must return an instance list")
    instances = []
    ids = set()
    for row in rows:
        if not isinstance(row, Mapping) or not {"id", "label", "mask", "confidence"} <= row.keys():
            raise ValueError("recognition instance is missing required fields")
        instance_id, label, mask, confidence = (row[key] for key in ("id", "label", "mask", "confidence"))
        if not (type(instance_id) is int or isinstance(instance_id, str) and instance_id.strip()):
            raise ValueError("recognition instance id is invalid")
        if instance_id in ids:
            raise ValueError("recognition instance ids must be unique per photo")
        if not isinstance(label, str) or label not in CLASSES_V2:
            raise ValueError("recognition label is not in classes_v2")
        if not _mask_reference(mask):
            raise ValueError("recognition mask must be a relative PNG path")
        if type(confidence) not in (int, float) or not 0 <= confidence <= 1:
            raise ValueError("recognition confidence must be between 0 and 1")
        ids.add(instance_id)
        instances.append(dict(id=instance_id, label=label, mask=mask, confidence=float(confidence)))
    return instances


def run_recognition(photo_path: Path, sidecar: Mapping, recognizer: Recognizer | None = None) -> dict:
    """Persist predictions, returning per-view status without invalidating the photo."""
    adapter = empty_recognizer if recognizer is None else recognizer
    stage = "inference"
    try:
        photo_path = Path(photo_path)
        prediction = adapter(photo_path, MappingProxyType(dict(sidecar)))
        stage = "validation"
        instances = _validated_instances(prediction)
        stage = "write"
        destination = recognition_output_path(photo_path)
        destination.parent.mkdir(exist_ok=True)
        _write_json(destination, instances)
    except Exception as exc:
        return dict(recognition="error", recognition_path=None, instance_count=None,
                    recognition_error=f"{stage}: {type(exc).__name__}")

    status = "not_connected" if adapter is empty_recognizer else "connected"
    return dict(recognition=status, recognition_path=destination.as_posix(),
                instance_count=len(instances), recognition_error=None)
