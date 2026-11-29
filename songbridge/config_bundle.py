"""Sicherungsdatei (Konfigurations-Bundle): bauen, lesen und prüfen (US-1, docs/architecture.md 6).

Nur reine Funktionen – hier wird nichts geschrieben (Vergleichen und Anwenden: T19).

Format (Version 1)::

    {
      "kind": "songbridge-settings",
      "format_version": 1,
      "app_version": "2026.11.29.57",
      "created": "2026-11-29T10:32:00+01:00",
      "sections": {
        "format":      {…ExportStyle.to_dict()…},
        "playlist":    {…PlaylistSettings.to_dict() ohne Pfadfelder…},
        "paths":       {"show_root": "", "song_library": "", "macros_file": "", "silence_dir": "", "pp_api": ""},
        "churchtools": {"ct_url": "https://…", "ct_user": "…"},
        "updates":     {"auto_update": true},
        "aliases":     {"<gelöschte Präsentation>": "<behaltene>"}
      }
    }

* ``build_bundle`` übernimmt Felder nur über eine **Allowlist** (das Feldregister ``settings_schema``);
  ``ct_token`` und Passwörter kommen nie hinein (AK-1.3).
* ``parse_bundle`` lehnt zu große, kaputte und fremde Dateien mit den Texten aus ux-flows 2.5 ab und hebt
  ältere Formatversionen über ``MIGRATIONS`` an. Eine **neuere** Formatversion wird gelesen (Unbekanntes
  wird ignoriert) und mit einem Hinweis „neuere SongBridge“ versehen (ux-flows 2.5, AK-1.7).
* ``validate_bundle`` prüft jedes vorhandene bekannte Feld **strikt**; unbekannte Felder werden ignoriert
  (Hinweis), fehlende bekommen Standardwerte, Anmeldedaten werden verworfen (Hinweis). Ein einziger
  ungültiger Wert lässt die ganze Datei scheitern (AK-1.6).
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from songbridge import app_settings, settings_schema
from songbridge import churchtools as dl
from songbridge.propresenter import export, playlist
from songbridge.settings_schema import FieldError

KIND = "songbridge-settings"
FORMAT_VERSION = 1
MAX_BYTES = 5 * 1024 * 1024
MAX_ALIASES = 10_000
MAX_DETAILS = 5  # so viele Fehler werden einzeln genannt (ux-flows 2.5)

PATH_KEYS = ("show_root", "song_library", "macros_file", "silence_dir", "pp_api")
SECTION_ORDER = ("format", "playlist", "paths", "churchtools", "updates", "aliases")
SECTION_LABELS: dict[str, str] = {
    "format": "Formatierung",
    "playlist": "Playlist",
    "paths": "Pfade",
    "churchtools": "ChurchTools",
    "updates": "Updates",
    "aliases": "Duplikat-Zuordnungen",
}
CREDENTIAL_KEYS = frozenset({"ct_token", "token", "password", "passwort"})
_META_KEYS = frozenset({"kind", "format_version", "app_version", "created", "sections"})

MSG_UNREADABLE = "Die Datei lässt sich nicht lesen. Ist es die von SongBridge exportierte .json-Datei?"
MSG_FOREIGN = ("Das ist keine SongBridge-Sicherung (Kennung fehlt). Bitte eine Datei wählen, die über "
               "„Einstellungen exportieren“ erstellt wurde.")
MSG_TOO_LARGE = "Das ist keine Einstellungsdatei."
MSG_CREDENTIALS = "Anmeldedaten in der Datei wurden ignoriert."

Bundle = dict[str, Any]
Migration = Callable[[Bundle], Bundle]

# Formatversion n → Funktion, die ein Bundle der Version n in Version n + 1 umwandelt. Heute leer.
MIGRATIONS: dict[int, Migration] = {}


# ------------------------------------------------------------------------------ Feldzuordnung


def _section_fields() -> dict[str, dict[tuple[str, ...], str]]:
    """Bundle-Bereich → {Schlüsselpfad im Bereich: Registerpfad}. Das ist die Allowlist."""
    fmt = {f.keys: f.path for f in settings_schema.fields_in("format")}
    pl = {f.keys: f.path for f in settings_schema.fields_in("playlist") if f.keys[0] not in PATH_KEYS}
    paths: dict[tuple[str, ...], str] = {(k,): f"playlist.{k}" for k in PATH_KEYS}
    return {
        "format": fmt,
        "playlist": pl,
        "paths": paths,
        "churchtools": {("ct_url",): "general.ct_url", ("ct_user",): "general.ct_user"},
        "updates": {("auto_update",): "general.auto_update"},
    }


SECTION_FIELDS = _section_fields()
# Unterobjekte (z. B. format.main, format.title): Schlüssel, die selbst kein Feld sind, aber Felder enthalten.
_GROUPS: dict[str, frozenset[tuple[str, ...]]] = {
    name: frozenset(keys[:i] for keys in spec for i in range(1, len(keys)))
    for name, spec in SECTION_FIELDS.items()
}


def _set_path(target: dict[str, Any], keys: tuple[str, ...], value: Any) -> None:
    node = target
    for key in keys[:-1]:
        child = node.get(key)
        if not isinstance(child, dict):
            child = {}
            node[key] = child
        node = child
    node[keys[-1]] = copy.deepcopy(value)


def _get_path(source: Mapping[str, Any], keys: tuple[str, ...]) -> tuple[bool, Any]:
    node: Any = source
    for key in keys:
        if not isinstance(node, Mapping) or key not in node:
            return False, None
        node = node[key]
    return True, node


# ------------------------------------------------------------------------------ Aktueller Stand


@dataclass
class State:
    """Aktuelle Einstellungen aller Bereiche – ohne Login-Token."""

    format: dict[str, Any]                 # ExportStyle.to_dict()
    playlist: dict[str, Any]               # PlaylistSettings.to_dict() inkl. Pfade
    general: dict[str, Any]                # ct_url, ct_user, auto_update
    aliases: dict[str, str] = field(default_factory=dict)

    def values(self) -> dict[str, Any]:
        """Form für ``settings_schema.get_value``/``describe``."""
        return {"format": self.format, "playlist": self.playlist, "general": self.general}


def read_state() -> State:
    """Liest alle Bereiche über die bestehenden (toleranten) Ladefunktionen."""
    app = app_settings.load_app_settings()
    general = {"ct_url": app.get("ct_url", ""), "ct_user": app.get("ct_user", ""),
               "auto_update": app.get("auto_update", True)}
    return State(
        format=export.load_style().to_dict(),
        playlist=playlist.load_settings().to_dict(),
        general=general,
        aliases=app_settings.load_aliases(),
    )


# ------------------------------------------------------------------------------ Bauen


def build_bundle(state: State, app_version: str, now: datetime | None = None) -> Bundle:
    """Sicherungsdatei aus ``state``. Nur Felder des Registers (Allowlist) – nie Token oder Passwörter."""
    now = now or datetime.now()
    if now.tzinfo is None:
        now = now.astimezone()  # lokale Zeitzone
    created = now.isoformat(timespec="seconds")
    sources: dict[str, Mapping[str, Any]] = {
        "format": state.format,
        "playlist": state.playlist,
        "paths": state.playlist,
        "churchtools": state.general,
        "updates": state.general,
    }
    sections: dict[str, Any] = {}
    for name in SECTION_ORDER:
        if name == "aliases":
            sections[name] = {str(k): str(v) for k, v in state.aliases.items()}
            continue
        out: dict[str, Any] = {}
        for keys in SECTION_FIELDS[name]:
            found, value = _get_path(sources[name], keys)
            if found:
                _set_path(out, keys, value)
        sections[name] = out
    return {
        "kind": KIND,
        "format_version": FORMAT_VERSION,
        "app_version": str(app_version),
        "created": created,
        "sections": sections,
    }


def bundle_filename(now: datetime | None = None) -> str:
    """``SongBridge-Einstellungen-JJJJ-MM-TT.json`` (AK-1.1)."""
    return f"SongBridge-Einstellungen-{(now or datetime.now()).strftime('%Y-%m-%d')}.json"


def dumps_bundle(bundle: Bundle) -> bytes:
    """UTF-8, ``indent=2``."""
    return (json.dumps(bundle, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


# ------------------------------------------------------------------------------ Lesen


class BundleError(Exception):
    """Datei abgelehnt. ``code``: too_large | unreadable | foreign | invalid."""

    def __init__(self, code: str, message: str, details: list[str] | None = None, more: int = 0) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or []
        self.more = more

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "error": self.message, "details": self.details, "more": self.more}


@dataclass
class ParsedBundle:
    format_version: int                    # Version der Datei (vor dem Anheben)
    app_version: str | None
    created: str | None
    sections: dict[str, Any]               # nach den Migrationen, noch ungeprüft
    ignored: list[str] = field(default_factory=list)       # unbekannte Einträge oben in der Datei
    credentials: list[str] = field(default_factory=list)   # verworfene Anmeldedaten oben in der Datei

    @property
    def older(self) -> bool:
        return self.format_version < FORMAT_VERSION

    @property
    def newer(self) -> bool:
        return self.format_version > FORMAT_VERSION

    def notices(self) -> list[str]:
        """Hinweise zur Version (ux-flows 2.5)."""
        if self.older:
            return [f"Ältere Sicherung (Formatversion {self.format_version}) – fehlende Werte bekommen Standardwerte."]
        if self.newer:
            origin = self.app_version or f"Formatversion {self.format_version}"
            return [f"Die Sicherung stammt aus einer neueren SongBridge ({origin}). Erst aktualisieren empfohlen."]
        return []


def migrate(data: Bundle, version: int) -> Bundle:
    """Hebt ``data`` über ``MIGRATIONS`` Schritt für Schritt auf ``FORMAT_VERSION`` an.

    Fehlt ein Schritt, bleibt der Inhalt wie er ist (fehlende Felder → Standardwerte, AK-1.7).
    """
    while version < FORMAT_VERSION:
        step = MIGRATIONS.get(version)
        if step is not None:
            data = step(data)
        version += 1
    return data


def _invalid(detail: str) -> BundleError:
    return BundleError("invalid", f"Die Datei enthält ungültige Werte: {detail} Es wurde nichts geändert.", [detail])


def parse_bundle(raw: bytes) -> ParsedBundle:
    """Rohdaten → ``ParsedBundle``; bei zu großer, kaputter oder fremder Datei ``BundleError``."""
    if len(raw) > MAX_BYTES:
        raise BundleError("too_large", MSG_TOO_LARGE)
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise BundleError("unreadable", MSG_UNREADABLE) from exc
    if not isinstance(data, dict) or data.get("kind") != KIND:
        raise BundleError("foreign", MSG_FOREIGN)
    version = data.get("format_version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 0:
        raise _invalid(f"Formatversion fehlt oder ist keine ganze Zahl ≥ 0 (erhalten: {version!r}).")
    data = migrate(data, version)
    sections = data.get("sections")
    if not isinstance(sections, dict):
        raise _invalid("„sections“ fehlt oder ist kein Objekt.")
    app_version = data.get("app_version")
    created = data.get("created")
    ignored, credentials = [], []
    for key in data:
        if key.lower() in CREDENTIAL_KEYS:
            credentials.append(key)
        elif key not in _META_KEYS:
            ignored.append(key)
    return ParsedBundle(
        format_version=version,
        app_version=app_version if isinstance(app_version, str) else None,
        created=created if isinstance(created, str) else None,
        sections=sections,
        ignored=ignored,
        credentials=credentials,
    )


# ------------------------------------------------------------------------------ Prüfen


def default_sections() -> dict[str, Any]:
    """Standardwerte je Bereich (für fehlende Felder, AK-1.7)."""
    pl = playlist.PlaylistSettings().to_dict()
    return {
        "format": export.ExportStyle().to_dict(),
        "playlist": {k: v for k, v in pl.items() if k not in PATH_KEYS},
        "paths": {k: pl[k] for k in PATH_KEYS},
        "churchtools": {"ct_url": dl.DEFAULT_URL, "ct_user": ""},
        "updates": {"auto_update": True},
        "aliases": {},
    }


@dataclass
class CheckedBundle:
    """Ergebnis von ``validate_bundle``.

    ``sections``: nur die in der Datei vorhandenen Bereiche, vollständig (fehlende Felder = Standardwert).
    ``missing``: Bereiche, die die Datei nicht enthält (werden beim Anwenden nicht angefasst).
    """

    parsed: ParsedBundle
    sections: dict[str, dict[str, Any]] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    errors: list[FieldError] = field(default_factory=list)
    ignored: list[str] = field(default_factory=list)
    credentials: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def notices(self) -> list[str]:
        out = self.parsed.notices()
        if self.ignored:
            n = len(self.ignored)
            out.append("1 unbekannter Eintrag wird ignoriert." if n == 1 else f"{n} unbekannte Einträge werden ignoriert.")
        if self.credentials:
            out.append(MSG_CREDENTIALS)
        return out

    def error(self) -> BundleError:
        """Alle Fehler als eine Meldung (max. ``MAX_DETAILS`` einzeln, Rest „… und N weitere“)."""
        details = [e.message for e in self.errors[:MAX_DETAILS]]
        more = max(0, len(self.errors) - MAX_DETAILS)
        text = " ".join(details)
        if more:
            text += f" … und {more} weitere."
        return BundleError("invalid", f"Die Datei enthält ungültige Werte: {text} Es wurde nichts geändert.",
                           details, more)


def _shown(value: Any) -> str:
    text = repr(value)
    return text if len(text) <= 60 else text[:57] + "…"


class _Checker:
    def __init__(self, result: CheckedBundle) -> None:
        self.result = result

    def error(self, section: str, path: str, message: str) -> None:
        where = f"{section}.{path}" if path else section
        self.result.errors.append(FieldError(where, f"{SECTION_LABELS[section]} → {message}"))

    def walk(self, section: str, data: Mapping[str, Any], out: dict[str, Any], prefix: tuple[str, ...] = ()) -> None:
        spec, groups = SECTION_FIELDS[section], _GROUPS[section]
        for key, value in data.items():
            keys = (*prefix, key)
            dotted = ".".join(keys)
            if key.lower() in CREDENTIAL_KEYS:
                self.result.credentials.append(f"{section}.{dotted}")
            elif keys in spec:
                problem = settings_schema.validate(spec[keys], value)
                if problem is not None:
                    self.error(section, dotted, problem.message)
                else:
                    _set_path(out, keys, value)
            elif keys in groups:
                if isinstance(value, Mapping):
                    self.walk(section, value, out, keys)
                else:
                    self.error(section, dotted, f"„{dotted}“ muss ein Objekt sein, erhalten: {_shown(value)}.")
            else:
                self.result.ignored.append(f"{section}.{dotted}")

    def aliases(self, data: Mapping[str, Any]) -> dict[str, str]:
        out: dict[str, str] = {}
        if len(data) > MAX_ALIASES:
            self.error("aliases", "", f"höchstens {MAX_ALIASES} Einträge erlaubt.")
            return out
        for name, target in data.items():
            if name.lower() in CREDENTIAL_KEYS:
                self.result.credentials.append(f"aliases.{name}")
                continue
            if not isinstance(target, str):
                self.error("aliases", name, f"Zuordnung für „{name}“ muss ein Text sein, erhalten: {_shown(target)}.")
                continue
            bad = [t for t in (name, target) if not t.strip() or len(t) > settings_schema.MAX_TEXT
                   or any(ord(c) < 32 or ord(c) == 127 for c in t)]
            if bad:
                self.error("aliases", name, f"Zuordnung „{_shown(name)}“ → „{_shown(target)}“: Namen müssen "
                                            f"nicht leere Texte ohne Steuerzeichen sein.")
                continue
            out[name] = target
        return out


def validate_bundle(parsed: ParsedBundle) -> CheckedBundle:
    """Prüft alle vorhandenen Felder strikt; füllt fehlende mit Standardwerten auf.

    Ist ``result.ok`` falsch, darf **nichts** übernommen werden (``result.error()`` liefert die Meldung).
    """
    result = CheckedBundle(parsed=parsed, ignored=list(parsed.ignored), credentials=list(parsed.credentials))
    checker = _Checker(result)
    defaults = default_sections()
    for name, data in parsed.sections.items():
        if name.lower() in CREDENTIAL_KEYS:
            result.credentials.append(name)
            continue
        if name not in SECTION_LABELS:
            result.ignored.append(name)
            continue
        if not isinstance(data, Mapping):
            checker.error(name, "", f"Bereich muss ein Objekt sein, erhalten: {_shown(data)}.")
            continue
        if name == "aliases":
            result.sections[name] = checker.aliases(data)
            continue
        out: dict[str, Any] = copy.deepcopy(defaults[name])
        checker.walk(name, data, out)
        result.sections[name] = out
    if "format" in result.sections and not any(e.path.startswith("format.margin") for e in result.errors):
        for problem in settings_schema.check_margins(result.sections["format"]):
            checker.error("format", problem.path.removeprefix("format."), problem.message)
    result.missing = [name for name in SECTION_ORDER if name not in parsed.sections]
    if result.errors:
        result.sections = {}
    return result


def load_bundle(raw: bytes) -> CheckedBundle:
    """``parse_bundle`` + ``validate_bundle``; wirft ``BundleError``, wenn die Datei abgelehnt wird."""
    result = validate_bundle(parse_bundle(raw))
    if not result.ok:
        raise result.error()
    return result
