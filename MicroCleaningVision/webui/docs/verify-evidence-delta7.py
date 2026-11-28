"""Bind browser captures to the delivered sources without upgrading NOT_RUN."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from PIL import Image


DOCS = Path(__file__).resolve().parent
PROJECT = DOCS.parent.parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(name):
    return json.loads((DOCS / name).read_text(encoding="utf-8-sig"))


def verify_png(name, expected):
    path = DOCS / name
    assert path.resolve().parent == DOCS, name
    assert digest(path) == expected, f"Changed capture: {name}"
    with Image.open(path) as image:
        assert image.size == (1920, 1080), name
    return dict(file=name, sha256=expected)


def main():
    sources, captures, scenarios = [], [], []
    for name in ("editor-lifecycle-delta7.json", "lifecycle-delta7.json", "pixel-pairs-delta7.json"):
        qa = read(name)
        assert qa["evidence"] == "synthetic_ui_scenario", name
        assert qa["physical_effect_verified"] is False, name
        assert qa["pageErrors"] == [], name
        assert not any(item["name"].startswith("maintenance.") for item in qa["intents"]), name
        for path, expected in qa["sourceFiles"].items():
            assert digest(PROJECT / path) == expected, f"Stale QA source: {name}: {path}"
            sources.append(dict(evidence=name, file=path, sha256=expected))
        for capture in qa["captures"]:
            if "files" in capture:
                for key in ("before", "after"):
                    captures.append(verify_png(capture["files"][key], capture["screenshotSha256"][key]))
            else:
                captures.append(verify_png(capture["file"], capture["sha256"]))
        for control in qa.get("renderingControls", []):
            for key, filename in control["files"].items():
                captures.append(verify_png(filename, control["screenshotSha256"][key]))
        scenarios.append(dict(file=name, sha256=digest(DOCS / name)))
    editor = read("editor-lifecycle-delta7.json")
    pixels = read("pixel-comparison-delta7.json")
    archive_binding = editor.get("checks", {}).get("archive")
    archive = None
    if editor["integration"] == "PASS":
        assert archive_binding and archive_binding["allFieldsMatch"]
        archive_path = DOCS / archive_binding["file"]
        assert digest(archive_path) == archive_binding["sha256"], "Changed report archive"
        report = read(archive_binding["file"])
        assert report["evidence"] == "synthetic_ui_scenario"
        assert report["physical_effect_verified"] is False
        archive = dict(file=archive_binding["file"], sha256=archive_binding["sha256"])
    browser_acceptance = ("INCOMPLETE" if editor["integration"] != "PASS" else
                          "PASS" if pixels["strictAcceptance"] == "PASS" else "REVIEW_REQUIRED")
    result = dict(integrity="PASS", evidence="synthetic_ui_scenario", physical_effect_verified=False,
                  sourceBindingsChecked=len(sources), screenshotBindingsChecked=len(captures),
                  sourceBindings=sources, captures=captures, scenarios=scenarios, archive=archive,
                  editorIntegration=editor["integration"], pixelAcceptance=pixels["strictAcceptance"],
                  browserAcceptance=browser_acceptance,
                  overallAcceptanceSource="test-comparison-delta7.json")
    destination = DOCS / "evidence-integrity-delta7.json"
    destination.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items()
                      if key not in ("sourceBindings", "captures", "scenarios")}, indent=2))


if __name__ == "__main__":
    main()
