"""App settings (``app_settings.json``) and ProPresenter aliases (``pp_aliases.json``).

The paths are module attributes, read at call time, so tests can redirect them with ``monkeypatch``.
``app_settings.json`` may hold the ChurchTools login token and is therefore written with mode 0o600.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from songbridge import churchtools as dl
from songbridge import paths
from songbridge.fileio import atomic_write_json

APP_SETTINGS_PATH = Path(os.environ.get("APP_SETTINGS", paths.DATA_DIR / "app_settings.json"))
ALIASES_PATH = paths.DATA_DIR / "pp_aliases.json"  # gelöschte Duplikate -> behaltene Präsentation (für den Abgleich)


def load_app_settings() -> dict[str, Any]:
    """ChurchTools-Adresse, Benutzername und (nur wenn gewünscht) Login-Token."""
    data: dict[str, Any] = {"ct_url": dl.DEFAULT_URL, "ct_user": "", "ct_token": "", "auto_update": True}
    try:
        saved = json.loads(APP_SETTINGS_PATH.read_text(encoding="utf-8"))
        if isinstance(saved, dict):
            data.update({k: str(saved[k]).strip() for k in data if isinstance(saved.get(k), str)})
            if isinstance(saved.get("auto_update"), bool):
                data["auto_update"] = saved["auto_update"]
    except (OSError, ValueError):
        pass
    return data


def save_app_settings(**changes: Any) -> dict[str, Any]:
    changes = {k: v if isinstance(v, bool) else (v or "").strip() for k, v in changes.items()}
    data = {**load_app_settings(), **changes}
    atomic_write_json(APP_SETTINGS_PATH, data, mode=0o600)  # enthält ggf. den Login-Token
    return data


def load_aliases() -> dict[str, str]:
    try:
        data = json.loads(ALIASES_PATH.read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_aliases(aliases: dict[str, str]) -> None:
    """Schreibt die Zuordnung gelöschter Duplikate (gleiche Formatierung wie bisher)."""
    atomic_write_json(ALIASES_PATH, aliases, indent=1, sort_keys=True)
