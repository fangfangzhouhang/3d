"""Offline recognition-contract tests for autofocus's saved-photo hook."""

import json
from pathlib import Path

import pytest

from demo.autofocus_recognition import recognition_output_path, run_recognition


INSTANCE = dict(id=1, label="uncured_target", mask="masks/1.png", confidence=0.9)


@pytest.fixture
def saved_photo(tmp_path):
    photo = tmp_path / "mock-20261202T092000Z-1234567890.png"
    photo.write_bytes(b"original photo fixture")
    sidecar = dict(file=photo.name, role="pre_develop", source="mock", stage_z=0.105)
    photo.with_suffix(".json").write_text(json.dumps(sidecar), encoding="utf-8")
    return photo, sidecar


def test_empty_recognizer_persists_empty_list(saved_photo):
    photo, sidecar = saved_photo

    report = run_recognition(photo, sidecar)

    assert report == dict(recognition="not_connected", recognition_path=recognition_output_path(photo).as_posix(),
                          instance_count=0, recognition_error=None)
    assert json.loads(Path(report["recognition_path"]).read_text(encoding="utf-8")) == []


def test_injected_recognizer_saves_two_instances_per_photo(saved_photo):
    photo, sidecar = saved_photo
    instances = [INSTANCE, dict(id=2, label="cured_structure", mask="masks/2.png", confidence=0.75)]

    def detect(path, metadata):
        assert path == photo and dict(metadata) == sidecar
        return instances

    result = run_recognition(photo, sidecar, detect)
    other = photo.with_name("mock-20261202T092001Z-1234567891.png")
    other.write_bytes(b"another photo fixture")
    other_sidecar = dict(sidecar, file=other.name)
    other.with_suffix(".json").write_text(json.dumps(other_sidecar), encoding="utf-8")
    second_result = run_recognition(other, other_sidecar)

    assert result["recognition"] == "connected" and result["instance_count"] == 2
    assert result["recognition_error"] is None
    assert result["recognition_path"] != second_result["recognition_path"]
    assert json.loads(Path(result["recognition_path"]).read_text(encoding="utf-8")) == instances
    assert {entry.name for entry in photo.parent.glob("*.json")} == {
        photo.with_suffix(".json").name, other.with_suffix(".json").name,
    }


def test_recognizer_exception_keeps_saved_photo(saved_photo):
    photo, sidecar = saved_photo

    def detect(path, metadata):
        raise RuntimeError("model fixture unavailable")

    result = run_recognition(photo, sidecar, detect)

    assert result == dict(recognition="error", recognition_path=None, instance_count=None,
                          recognition_error="inference: RuntimeError")
    assert photo.read_bytes() == b"original photo fixture"
    assert json.loads(photo.with_suffix(".json").read_text(encoding="utf-8")) == sidecar
    assert not recognition_output_path(photo).exists()


@pytest.mark.parametrize("instances", [
    [INSTANCE, INSTANCE],
    [dict(INSTANCE, label="residue")],
    [dict(INSTANCE, mask="../outside.png")],
    [dict(INSTANCE, confidence=float("nan"))],
], ids=["duplicate-id", "legacy-label", "mask-escape", "nonfinite-confidence"])
def test_invalid_prediction_is_reported_without_publishing(saved_photo, instances):
    photo, sidecar = saved_photo

    result = run_recognition(photo, sidecar, lambda path, metadata: instances)

    assert result["recognition"] == "error"
    assert result["recognition_error"] == "validation: ValueError"
    assert not recognition_output_path(photo).exists()


def test_recognition_output_failure_keeps_photo(saved_photo):
    photo, sidecar = saved_photo
    blocked = recognition_output_path(photo).parent
    blocked.write_text("operator file", encoding="utf-8")

    result = run_recognition(photo, sidecar, lambda path, metadata: [INSTANCE])

    assert result["recognition"] == "error"
    assert result["recognition_error"] == "write: FileExistsError"
    assert blocked.read_text(encoding="utf-8") == "operator file"
    assert photo.read_bytes() == b"original photo fixture"
