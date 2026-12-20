"""Meldungen des Dienstes auf Deutsch und Englisch.

Die Texte stehen in de.json und en.json, nach Schlüssel. Platzhalter wie {name} werden mit str.format gefüllt.
Die Sprache stellt die App in den Einstellungen ein (`language` in app_settings.json); ohne Angabe gilt Deutsch.
Fehler gehen als {"error": {"code", "params", "message"}} an die Oberfläche, `message` schon übersetzt.
"""

from __future__ import annotations

import json
from pathlib import Path

LANGUAGES = ("de", "en")
DEFAULT = "de"
_DIR = Path(__file__).resolve().parent
CATALOG: dict[str, dict[str, str]] = {
    lang: json.loads((_DIR / f"{lang}.json").read_text(encoding="utf-8")) for lang in LANGUAGES
}
_current = DEFAULT


def set_language(lang: str | None) -> str:
    """Sprache umstellen; Unbekanntes und Leeres -> Deutsch."""
    global _current
    _current = lang if lang in CATALOG else DEFAULT
    return _current


def language() -> str:
    return _current


def t(key: str, lang: str | None = None, **params) -> str:
    """Text zum Schlüssel in der aktuellen Sprache. Fehlt er dort, gilt Deutsch, sonst der Schlüssel selbst."""
    text = CATALOG.get(lang or _current, {}).get(key) or CATALOG[DEFAULT].get(key) or key
    try:
        return text.format(**params)
    except (KeyError, IndexError, ValueError):
        return text


class Message(Exception):
    """Fehler mit Schlüssel und Parametern; str() gibt den Text in der aktuellen Sprache."""

    def __init__(self, code: str, **params):
        self.code, self.params = code, params
        super().__init__(code)

    def __str__(self) -> str:
        return t(self.code, **self.params)


def payload(code: str, **params) -> dict:
    """Fehlerobjekt für die Oberfläche."""
    return {"code": code, "params": {k: str(v) for k, v in params.items()}, "message": t(code, **params)}
