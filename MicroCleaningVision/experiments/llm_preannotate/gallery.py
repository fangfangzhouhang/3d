"""Build a portable, private comparison viewer from an isolated run directory."""

import base64
import json
from pathlib import Path


def _image(root: Path, relative: str) -> str:
    path = (root / relative).resolve(strict=True)
    if not path.is_relative_to(root):
        raise ValueError("Image outside the comparison directory")
    mime = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg"}[path.suffix.lower()]
    return f"data:image/{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def build_gallery(root: Path, rows: list[dict]) -> Path:
    """Embed only display metadata and the five images per sample, never edit an old page."""
    root = Path(root).resolve(strict=True)
    if not rows:
        raise ValueError("No comparison images")
    slides = []
    for row in rows:
        versions = {}
        for key in ("v1", "v1.1", "v2", "v2.1"):
            result = row["versions"][key]
            versions[key] = {k: int(result[k]) for k in ("count", "area", "largest", "boxes")}
            versions[key]["src"] = _image(root, result["overlay"])
        slides.append({"n": int(row["n"]), "name": str(row["name"]),
                       "original": _image(root, row["original"]), "versions": versions})
    template = Path(__file__).with_name("gallery.html").read_text(encoding="utf-8")
    payload = json.dumps(slides, ensure_ascii=True, separators=(",", ":")).replace("<", "\\u003c")
    output = root / "index.html"
    with output.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(template.replace("__ROWS__", payload))
    return output
