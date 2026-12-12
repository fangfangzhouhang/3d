"""Standard-library kiosk config. Secrets are accepted only from the local sibling."""
import json
from pathlib import Path

PIN_WARNING = "WARNING: maintenance PIN local configuration missing or invalid; maintenance unlock disabled"

def local_config_path(config_path):
    path = Path(config_path)
    return path.with_name(path.stem + ".local" + path.suffix)

def load_config(config_path):
    """Base settings then local overrides; a tracked/base PIN is always ignored.

    Missing or malformed local config fails closed for maintenance, while the
    ordinary Mock preview and supervisor keep working. Never log a PIN or file
    contents. A PIN is a 4-12 digit string so leading zeros remain meaningful.
    """
    path = Path(config_path)
    config = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    config["pin"] = None
    warning = PIN_WARNING
    try:
        local = json.loads(local_config_path(path).read_text(encoding="utf-8-sig"))
        if not isinstance(local, dict):
            raise ValueError("Local config must be an object")
        # Partial deployment overrides must preserve the configured directions,
        # overlap and travel box. Explicit keys (including null) still override.
        if isinstance(config.get("scan"), dict) and isinstance(local.get("scan"), dict):
            local["scan"] = {**config["scan"], **local["scan"]}
        config.update({key: value for key, value in local.items() if key != "pin"})
        pin = local.get("pin")
        if isinstance(pin, str) and 4 <= len(pin) <= 12 and pin.isascii() and pin.isdecimal():
            config["pin"] = pin
            warning = None
    except (OSError, ValueError, UnicodeError):
        pass
    return config, warning


def resolve_xy_steps_per_mm(config=None):
    """Resolve XY steps/mm via demo.xy_scale single source with optional config override."""
    from demo.xy_scale import resolve_xy_steps_per_mm as _resolve

    return _resolve(config)
