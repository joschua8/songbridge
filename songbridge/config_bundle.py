"""Sicherungsdatei (Konfigurations-Bundle): bauen, lesen und prüfen (US-1, docs/architecture.md 6).

Bauen, Lesen und Prüfen sind reine Funktionen. Geschrieben wird nur in ``apply`` (alles oder nichts, mit
Sicherung vorher) – Vergleichen (``diff``), Pfad-Hinweise und die Liste der Sicherungen lesen nur.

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
* ``diff`` zeigt je Bereich, was sich ändern würde; ``apply`` sichert den aktuellen Stand nach
  ``backup/einstellungen/`` (eine Datei im Exportformat, die letzten 30 bleiben, E7), schreibt alle
  Zieldateien erst als Temp-Dateien und ersetzt sie dann nacheinander; scheitert ein Schritt, werden die
  schon ersetzten Dateien zurückgeschrieben (AK-1.5, AK-1.6). ``ct_token`` bleibt unangetastet,
  Schlüsselbund-Passwörter werden nie berührt.
* ``path_warnings`` nennt Pfade, die es auf diesem Rechner nicht gibt; sie werden trotzdem übernommen (E4).
"""

from __future__ import annotations

import copy
import hashlib
import itertools
import json
import os
import re
import stat
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from songbridge import app_settings, fileio, paths, settings_schema, settings_store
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
    # auto_update: der tolerante Lader übernimmt auch einen Text („no“); der Start prüft nur die Wahrheit des
    # Werts. Hier wie dort als bool, damit die eigene Sicherung immer importierbar ist.
    general = {"ct_url": app.get("ct_url", ""), "ct_user": app.get("ct_user", ""),
               "auto_update": bool(app.get("auto_update", True))}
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


# ------------------------------------------------------------------------------ Vergleichen

STATUS_CHANGED = "changed"
STATUS_SAME = "same"
STATUS_MISSING = "missing"  # Bereich ist nicht in der Datei – bleibt beim Anwenden, wie er ist


@dataclass
class FieldChange:
    """Ein Feld, das sich ändern würde: ``path`` = Registerpfad (bei Zuordnungen ``aliases.<Name>``)."""

    path: str
    label: str
    old: Any
    new: Any

    def to_dict(self) -> dict[str, Any]:
        return {"path": self.path, "label": self.label, "old": self.old, "new": self.new}


@dataclass
class SectionDiff:
    section: str
    label: str
    status: str                            # changed | same | missing
    changes: list[FieldChange] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"section": self.section, "label": self.label, "status": self.status,
                "changes": [c.to_dict() for c in self.changes]}


def _source(state: State, section: str) -> Mapping[str, Any]:
    if section == "format":
        return state.format
    if section in ("playlist", "paths"):
        return state.playlist
    return state.general


def _new_state(current: State, sections: Mapping[str, Mapping[str, Any]]) -> State:
    """Stand nach dem Übernehmen von ``sections`` – genau so normalisiert, wie SongBridge ihn wieder liest."""
    fmt = copy.deepcopy(current.format)
    if "format" in sections:
        fmt = export.ExportStyle.from_dict(copy.deepcopy(dict(sections["format"]))).to_dict()
    pl = copy.deepcopy(current.playlist)
    if "playlist" in sections or "paths" in sections:
        if "playlist" in sections:
            pl.update({k: copy.deepcopy(v) for k, v in sections["playlist"].items() if k not in PATH_KEYS})
        if "paths" in sections:
            pl.update({k: v for k, v in sections["paths"].items() if k in PATH_KEYS})
        pl = playlist.PlaylistSettings.from_dict(pl).to_dict()
    general = dict(current.general)
    if "churchtools" in sections:
        for key in ("ct_url", "ct_user"):
            if key in sections["churchtools"]:
                general[key] = str(sections["churchtools"][key]).strip()  # wie save_app_settings
    if "updates" in sections and "auto_update" in sections["updates"]:
        general["auto_update"] = bool(sections["updates"]["auto_update"])
    aliases = dict(sections["aliases"]) if "aliases" in sections else dict(current.aliases)
    return State(format=fmt, playlist=pl, general=general, aliases=aliases)


def _field_changes(section: str, old: State, new: State) -> list[FieldChange]:
    changes = []
    if section == "aliases":
        for name in sorted(set(old.aliases) | set(new.aliases)):
            before, after = old.aliases.get(name), new.aliases.get(name)
            if before != after:
                changes.append(FieldChange(f"aliases.{name}", f"Zuordnung „{name}“", before, after))
        return changes
    for keys, path in SECTION_FIELDS[section].items():
        _, before = _get_path(_source(old, section), keys)
        _, after = _get_path(_source(new, section), keys)
        if before != after:
            f = settings_schema.get_field(path)
            changes.append(FieldChange(path, f.label if f else path, copy.deepcopy(before), copy.deepcopy(after)))
    return changes


def diff(current: State, incoming: CheckedBundle) -> list[SectionDiff]:
    """Je Bereich (in ``SECTION_ORDER``): geändert / gleich / nicht in der Datei, mit Feldliste alt → neu.

    Verglichen wird mit dem Stand, den SongBridge nach dem Übernehmen lesen würde (normalisiert).
    """
    new = _new_state(current, incoming.sections)
    out = []
    for name in SECTION_ORDER:
        if name not in incoming.sections:
            out.append(SectionDiff(name, SECTION_LABELS[name], STATUS_MISSING))
            continue
        changes = _field_changes(name, current, new)
        out.append(SectionDiff(name, SECTION_LABELS[name], STATUS_CHANGED if changes else STATUS_SAME, changes))
    return out


def current_rev(state: State | None = None) -> str:
    """Revision über alle Bereiche inkl. Zuordnungen (Schutz zwischen Vorschau und Übernehmen)."""
    aliases = (state or read_state()).aliases
    text = json.dumps({"revs": settings_store.revs(), "aliases": aliases}, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:settings_store.REV_LENGTH]


# ------------------------------------------------------------------------------ Pfade

# Feld → Prüfung wie bei PUT /api/playlist/settings (pp_api ist eine Netzwerkadresse, kein Pfad).
_PATH_CHECKS: dict[str, Callable[[Path], bool]] = {
    "show_root": lambda p: (p / "Libraries").is_dir(),
    "song_library": lambda p: p.is_dir(),
    "macros_file": lambda p: p.exists(),
    "silence_dir": lambda p: p.is_dir(),
}


@dataclass
class PathWarning:
    key: str                               # Feld in playlist_settings.json, z. B. "silence_dir"
    path: str                              # Registerpfad, z. B. "playlist.silence_dir"
    label: str
    value: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {"key": self.key, "path": self.path, "label": self.label, "value": self.value, "message": self.message}


def path_warnings(state: State | None = None) -> list[PathWarning]:
    """Gesetzte Pfade, die es auf diesem Rechner nicht gibt (AK-1.8). Leer = automatisch, kein Hinweis.

    Solche Pfade werden trotzdem übernommen (E4); die Oberfläche bietet [Pfad leeren] an.
    """
    pl = (state or read_state()).playlist
    out = []
    for key, ok in _PATH_CHECKS.items():
        value = pl.get(key)
        if not isinstance(value, str) or not value:
            continue
        try:
            exists = ok(Path(value).expanduser())
        except (OSError, RuntimeError, ValueError):  # z. B. ~unbekannt, ungültige Zeichen
            exists = False
        if exists:
            continue
        f = settings_schema.get_field(f"playlist.{key}")
        label = f.label if f else key
        if key == "show_root":
            message = f"„{label}“: Im Ordner „{value}“ gibt es auf diesem Rechner keinen Unterordner „Libraries“."
        elif key == "macros_file":
            message = f"„{label}“: Die Datei „{value}“ gibt es auf diesem Rechner nicht."
        else:
            message = f"„{label}“: Den Ordner „{value}“ gibt es auf diesem Rechner nicht."
        out.append(PathWarning(key, f"playlist.{key}", label, value, message))
    return out


# ------------------------------------------------------------------------------ Sicherungen

REASONS = ("vor-import", "vor-wiederherstellung")
KEEP_BACKUPS = 30
_BACKUP_RE = re.compile(r"(\d{4}-\d{2}-\d{2})_(\d{2})(\d{2})(\d{2})_([a-z]+(?:-[a-z]+)*)(?:_(\d+))?\.json")


def backup_dir() -> Path:
    """``<Datenordner>/backup/einstellungen`` (zur Laufzeit gelesen, damit Tests umlenken können)."""
    return paths.DATA_DIR / "backup" / "einstellungen"


@dataclass
class BackupInfo:
    name: str
    created: str                           # lokale Zeit „JJJJ-MM-TTTHH:MM:SS“ (aus dem Dateinamen)
    reason: str
    size: int

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "created": self.created, "reason": self.reason, "size": self.size}


def _backup_key(match: re.Match[str]) -> tuple[str, str, str, str, int]:
    return match[1], match[2], match[3], match[4], int(match[6] or 1)


def _backup_files() -> list[tuple[re.Match[str], Path]]:
    """Alle Sicherungsdateien, neueste zuerst."""
    try:
        entries = list(backup_dir().iterdir())
    except OSError:
        return []
    found = [(m, p) for p in entries if (m := _BACKUP_RE.fullmatch(p.name)) and p.is_file()]
    found.sort(key=lambda item: _backup_key(item[0]), reverse=True)
    return found


def list_backups() -> list[BackupInfo]:
    """Sicherungen in ``backup/einstellungen/``, neueste zuerst (es bleiben höchstens ``KEEP_BACKUPS``)."""
    out = []
    for m, p in _backup_files():
        try:
            size = p.stat().st_size
        except OSError:
            continue
        out.append(BackupInfo(p.name, f"{m[1]}T{m[2]}:{m[3]}:{m[4]}", m[5], size))
    return out


def load_backup(name: str) -> CheckedBundle:
    """Sicherung lesen und prüfen. Nur Dateinamen wie aus ``list_backups`` (kein Pfad), sonst ``FileNotFoundError``."""
    if not isinstance(name, str) or not _BACKUP_RE.fullmatch(name):
        raise FileNotFoundError(name)
    return load_bundle((backup_dir() / name).read_bytes())


def _prune_backups() -> None:
    for _, p in _backup_files()[KEEP_BACKUPS:]:
        _unlink(p)


_tmp_counter = itertools.count()


def _unlink(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def _write_temp(path: Path, text: str, mode: int | None) -> Path:
    """``text`` in eine Temp-Datei neben ``path`` schreiben (wie ``fileio.atomic_write_json``, nur ohne Ersetzen)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    keep_mode = mode
    if keep_mode is None:
        try:
            keep_mode = stat.S_IMODE(path.stat().st_mode)
        except OSError:
            keep_mode = None
    tmp = path.with_name(f"{path.name}.import-{os.getpid()}-{next(_tmp_counter)}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
                 0o600 if mode is not None else 0o666)
    try:
        if keep_mode is not None:
            try:
                if hasattr(os, "fchmod"):
                    os.fchmod(fd, keep_mode)
                else:  # Windows: nur Schreibschutz
                    os.chmod(tmp, keep_mode)
            except OSError:
                pass
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fd = -1  # gehört jetzt fh
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
    except BaseException:
        if fd != -1:
            os.close(fd)
        _unlink(tmp)
        raise
    return tmp


def write_backup(state: State, reason: str, app_version: str, now: datetime | None = None) -> str:
    """Stand als eine Datei im Exportformat nach ``backup/einstellungen/`` sichern; liefert den Dateinamen.

    Behalten werden die letzten ``KEEP_BACKUPS`` (E7). Wirft ``OSError``, wenn das Schreiben scheitert.
    """
    if reason not in REASONS:
        raise ValueError(f"Unbekannter Grund „{reason}“ (erlaubt: {', '.join(REASONS)}).")
    now = now or datetime.now()
    folder = backup_dir()
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"{now.strftime('%Y-%m-%d_%H%M%S')}_{reason}"
    name, n = f"{stem}.json", 1
    while (folder / name).exists():  # mehrere Sicherungen in derselben Sekunde
        n += 1
        name = f"{stem}_{n}.json"
    text = dumps_bundle(build_bundle(state, app_version, now)).decode("utf-8")
    tmp = _write_temp(folder / name, text, None)
    try:
        fileio.replace(tmp, folder / name)
    except BaseException:
        _unlink(tmp)
        raise
    _prune_backups()
    return name


# ------------------------------------------------------------------------------ Anwenden

MSG_KEPT = "Es gilt weiter der vorherige Stand."


class ApplyError(Exception):
    """Übernehmen gescheitert; der vorherige Stand gilt. ``code``: backup_failed | write_failed."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "error": self.message}


@dataclass
class ApplyResult:
    backup: str                            # Dateiname der Sicherung in backup/einstellungen/
    sections: list[str]                    # übernommene Bereiche
    files: list[str]                       # geschriebene Dateien (Namen)
    path_warnings: list[PathWarning] = field(default_factory=list)
    ct_changed: bool = False               # ct_url/ct_user geändert → Aufrufer meldet ChurchTools ab (ct.clear())

    def to_dict(self) -> dict[str, Any]:
        return {"backup": self.backup, "sections": self.sections, "files": self.files,
                "pathWarnings": [w.to_dict() for w in self.path_warnings], "ctChanged": self.ct_changed}


@dataclass
class _Target:
    path: Path
    data: Any
    indent: int
    sort_keys: bool = False
    mode: int | None = None

    def text(self) -> str:
        """Genau der Text, den die jeweilige save_*-Funktion (über ``fileio.atomic_write_json``) schreibt."""
        return json.dumps(self.data, indent=self.indent, ensure_ascii=False, sort_keys=self.sort_keys)


def _targets(chosen: list[str], new: State) -> list[_Target]:
    out = []
    if "format" in chosen:
        out.append(_Target(export.SETTINGS_PATH, new.format, 2))
    if "playlist" in chosen or "paths" in chosen:
        out.append(_Target(playlist.SETTINGS_PATH, new.playlist, 2))
    if "churchtools" in chosen or "updates" in chosen:
        # ct_token bleibt, wie er ist (wie save_app_settings: geladener Stand + Änderungen); Modus 0o600.
        app = {**app_settings.load_app_settings(), **new.general}
        out.append(_Target(app_settings.APP_SETTINGS_PATH, app, 2, mode=0o600))
    if "aliases" in chosen:
        out.append(_Target(app_settings.ALIASES_PATH, new.aliases, 1, sort_keys=True))
    return out


Snapshot = tuple[bytes, int] | None


def _snapshot(path: Path) -> Snapshot:
    try:
        return path.read_bytes(), stat.S_IMODE(path.stat().st_mode)
    except FileNotFoundError:
        return None


def _restore(path: Path, snapshot: Snapshot) -> None:
    """Datei auf den Inhalt vor dem Ersetzen zurücksetzen (gab es sie nicht, wird sie gelöscht)."""
    if snapshot is None:
        path.unlink(missing_ok=True)
        return
    data, mode = snapshot
    tmp = path.with_name(f"{path.name}.restore-{os.getpid()}-{next(_tmp_counter)}")
    try:
        tmp.write_bytes(data)
        try:
            os.chmod(tmp, mode)
        except OSError:
            pass
        fileio.replace(tmp, path)
    except BaseException:
        _unlink(tmp)
        raise


def _write_all(targets: list[_Target]) -> None:
    """Alle Dateien als Temp-Dateien schreiben, dann nacheinander ersetzen; bei einem Fehler alles zurück."""
    snapshots: dict[Path, Snapshot] = {}
    temps: list[tuple[Path, Path]] = []
    replaced: list[Path] = []
    try:
        for t in targets:
            snapshots[t.path] = _snapshot(t.path)
            temps.append((_write_temp(t.path, t.text(), t.mode), t.path))
        for tmp, path in temps:
            fileio.replace(tmp, path)
            replaced.append(path)
    except BaseException as exc:
        not_restored = []
        for path in reversed(replaced):
            try:
                _restore(path, snapshots[path])
            except OSError:
                not_restored.append(path.name)
        for tmp, _ in temps:
            if tmp.exists():
                _unlink(tmp)
        if not isinstance(exc, OSError):
            raise
        reason = exc.strerror or str(exc)
        if not_restored:
            message = (f"Die Einstellungen ließen sich nicht schreiben ({reason}), und {', '.join(not_restored)} "
                       f"ließ sich nicht zurücksetzen. Bitte die letzte Sicherung wiederherstellen.")
        else:
            message = f"Die Einstellungen ließen sich nicht schreiben ({reason}). {MSG_KEPT}"
        raise ApplyError("write_failed", message) from exc


def apply(incoming: CheckedBundle, sections: Iterable[str], reason: str = "vor-import", *,
          app_version: str | None = None, base_rev: str | None = None, now: datetime | None = None) -> ApplyResult:
    """Übernimmt die gewählten Bereiche der geprüften Datei – alles oder nichts (architecture.md 6.3).

    1. Ungültige Datei → ``BundleError``; ``base_rev`` (``current_rev`` zur Vorschau) passt nicht mehr →
       ``settings_store.StaleRevisionError``. In beiden Fällen wird nichts geschrieben.
    2. Aktuellen Stand nach ``backup/einstellungen/`` sichern; scheitert das → ``ApplyError("backup_failed")``.
    3. Alle Zieldateien als Temp-Dateien schreiben, dann nacheinander ``os.replace``.
    4. Fehler in 3 → schon ersetzte Dateien zurückschreiben, ``ApplyError("write_failed")``.

    Bereiche, die die Datei nicht enthält, werden übergangen. ``paths`` und ``playlist`` landen gemeinsam in
    ``playlist_settings.json``. ``ct_token`` in ``app_settings.json`` und der Schlüsselbund bleiben unberührt;
    ``ct.clear()`` bei ``ct_changed`` ist Sache des Aufrufers.
    """
    if not incoming.ok:
        raise incoming.error()
    wanted = set(sections)
    unknown = wanted - set(SECTION_ORDER)
    if unknown:
        raise ValueError(f"Unbekannte Bereiche: {', '.join(sorted(unknown))}.")
    if reason not in REASONS:
        raise ValueError(f"Unbekannter Grund „{reason}“ (erlaubt: {', '.join(REASONS)}).")
    chosen = [name for name in SECTION_ORDER if name in wanted and name in incoming.sections]
    if not chosen:
        raise ValueError("Kein Bereich zum Übernehmen ausgewählt.")
    if app_version is None:
        from songbridge.updater import VERSION
        app_version = str(VERSION)
    with settings_store._LOCK:
        current = read_state()
        if base_rev is not None:
            rev = current_rev(current)
            if base_rev != rev:
                raise settings_store.StaleRevisionError("alle", rev)
        try:
            backup = write_backup(current, reason, app_version, now)
        except OSError as exc:
            raise ApplyError("backup_failed", f"Die Sicherung des aktuellen Stands ließ sich nicht schreiben "
                                              f"({exc.strerror or exc}). Es wurde nichts geändert.") from exc
        new = _new_state(current, {name: incoming.sections[name] for name in chosen})
        targets = _targets(chosen, new)
        _write_all(targets)
    ct_changed = any(current.general.get(k) != new.general.get(k) for k in ("ct_url", "ct_user"))
    return ApplyResult(backup=backup, sections=chosen, files=[t.path.name for t in targets],
                       path_warnings=path_warnings(new), ct_changed=ct_changed)
