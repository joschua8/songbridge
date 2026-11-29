"""Reading and writing the settings sections, with revisions against lost updates (architecture.md 4.3).

Sections (as in ``settings_schema.SECTIONS``):

* ``format``   – ``ExportStyle`` in ``export_settings.json``
* ``playlist`` – ``PlaylistSettings`` in ``playlist_settings.json``
* ``general``  – ``ct_url``, ``ct_user``, ``auto_update`` from ``app_settings.json`` (never ``ct_token``)

``rev(section)`` is a content hash of the stored section: the first 12 hex characters of SHA-256 over
the section as SongBridge reads it (normalized, canonical JSON). It is the same in every process and
changes exactly when the stored values change, no matter who wrote them (browser, Claude, import).
A missing or unreadable file reads as the defaults and therefore has the revision of the defaults.

``write_section(..., base_rev=...)`` checks the revision and writes under one lock, so an open browser
tab with an old state cannot silently overwrite a change made in the meantime (conflict W1).
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Mapping
from typing import Any

from songbridge import app_settings
from songbridge.propresenter import export, playlist
from songbridge.settings_schema import SECTIONS

REV_LENGTH = 12
GENERAL_KEYS = ("ct_url", "ct_user", "auto_update")  # ct_token is deliberately not part of any section

_LOCK = threading.RLock()

SectionValue = Mapping[str, Any] | export.ExportStyle | playlist.PlaylistSettings | None


class StaleRevisionError(Exception):
    """``base_rev`` does not match the stored revision; nothing was written."""

    def __init__(self, section: str, current_rev: str) -> None:
        super().__init__(f"Einstellungen „{section}“ wurden inzwischen geändert (aktuelle Revision {current_rev}).")
        self.section = section
        self.current_rev = current_rev


def _check_section(section: str) -> None:
    if section not in SECTIONS:
        raise ValueError(f"Unbekannter Bereich „{section}“ (erlaubt: {', '.join(SECTIONS)}).")


def read_section(section: str) -> dict[str, Any]:
    """Stored values of a section (normalized like the app reads them; defaults if the file is missing)."""
    _check_section(section)
    if section == "format":
        data: dict[str, Any] = export.load_style().to_dict()
        return data
    if section == "playlist":
        data = playlist.load_settings().to_dict()
        return data
    cfg = app_settings.load_app_settings()
    return {k: cfg[k] for k in GENERAL_KEYS}


def read_all() -> dict[str, dict[str, Any]]:
    """All sections: ``{"format": {...}, "playlist": {...}, "general": {...}}`` (shape for ``settings_schema``)."""
    return {section: read_section(section) for section in SECTIONS}


def _canonical(data: Any) -> Any:
    """Equal values hash equally: ``85`` and ``85.0`` (from_dict turns some ints into floats) are the same."""
    if isinstance(data, float) and data.is_integer():
        return int(data)
    if isinstance(data, Mapping):
        return {str(k): _canonical(v) for k, v in data.items()}
    if isinstance(data, list | tuple):
        return [_canonical(v) for v in data]
    return data


def _hash(data: Any) -> str:
    text = json.dumps(_canonical(data), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:REV_LENGTH]


def rev(section: str) -> str:
    """Revision of the stored section (content hash, stable across processes, not time-based)."""
    return _hash(read_section(section))


def revs() -> dict[str, str]:
    return {section: rev(section) for section in SECTIONS}


def combined_rev() -> str:
    """One revision over all sections; changes when any section changes."""
    return _hash(revs())


def _general_changes(values: Mapping[str, Any]) -> dict[str, Any]:
    changes: dict[str, Any] = {}
    for key in GENERAL_KEYS:
        if key not in values:
            continue
        value = values[key]
        expected: type = bool if key == "auto_update" else str
        if not isinstance(value, expected):
            raise ValueError(f"general.{key}: falscher Typ {type(value).__name__}")
        changes[key] = value
    return changes


def write_section(section: str, values: SectionValue, base_rev: str | None = None) -> str:
    """Store a section and return its new revision.

    ``format``/``playlist``: ``values`` is the whole section (a dataclass instance is stored as is, anything
    else goes through the tolerant ``from_dict`` exactly like the PUT endpoints do today). ``general``: only
    the keys in ``GENERAL_KEYS`` that are present are changed; ``ct_token`` is never touched.
    Strict validation and path checks are the caller's job. ``base_rev``: if given and different from the
    stored revision, ``StaleRevisionError`` is raised and nothing is written.
    """
    _check_section(section)
    with _LOCK:
        if base_rev is not None:
            current = rev(section)
            if base_rev != current:
                raise StaleRevisionError(section, current)
        if section == "format":
            style = values if isinstance(values, export.ExportStyle) else export.ExportStyle.from_dict(_as_dict(values))
            export.save_style(style)
        elif section == "playlist":
            settings = (values if isinstance(values, playlist.PlaylistSettings)
                        else playlist.PlaylistSettings.from_dict(_as_dict(values)))
            playlist.save_settings(settings)
        else:
            if not isinstance(values, Mapping):
                raise ValueError("general: Werte müssen ein Objekt sein")
            app_settings.save_app_settings(**_general_changes(values))
        return rev(section)


def _as_dict(values: SectionValue) -> dict[str, Any] | None:
    if isinstance(values, dict):
        return values
    if isinstance(values, Mapping):
        return dict(values)
    return None
