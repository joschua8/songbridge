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

``apply_field_changes`` / ``undo`` (architecture.md 7.5, AK-2.4) change single fields by registry path
(``format.title.bold``): everything is validated first, then the affected sections are written and **one**
entry with ``before``/``after`` per field goes into the change log (``change_log``). If any change is invalid,
nothing is written; if writing or logging fails, already written sections are restored.
"""

from __future__ import annotations

import copy
import hashlib
import json
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from songbridge import app_settings, change_log, settings_schema
from songbridge.propresenter import export, playlist
from songbridge.settings_schema import SECTIONS, Field, FieldError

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


# ------------------------------------------------------------------------------ field changes + undo

ALL_SECTIONS_LABEL = "alle Bereiche"
MAX_SUMMARY = 300


class FieldChangeError(ValueError):
    """At least one change is invalid (HTTP 400); nothing was written. ``errors`` lists all problems."""

    def __init__(self, errors: Sequence[FieldError]) -> None:
        self.errors = list(errors)
        super().__init__(" ".join(e.message for e in self.errors) + " Nichts gespeichert.")


class ChangeNotFoundError(LookupError):
    """No log entry with this change id (HTTP 404)."""

    def __init__(self, change_id: str) -> None:
        super().__init__(f"Keine Änderung mit der Nummer „{change_id}“ im Protokoll.")
        self.change_id = change_id


class UndoConflictError(Exception):
    """A field of the change was changed again since (HTTP 409); nothing was written (retry with ``force``)."""

    def __init__(self, change_id: str, paths: Sequence[str]) -> None:
        self.change_id = change_id
        self.paths = list(paths)
        super().__init__(f"Seitdem erneut geändert ({', '.join(self.paths)}) – Rückgängig nur mit „trotzdem“ (force).")


def _get_in(values: Mapping[str, Any], f: Field) -> Any:
    node: Any = values.get(f.section)
    for key in f.keys:
        if not isinstance(node, Mapping):
            return None
        node = node.get(key)
    return node


def _set_in(values: dict[str, Any], f: Field, value: Any) -> None:
    node = values.setdefault(f.section, {})
    *parents, last = f.keys
    for key in parents:
        child = node.get(key)
        if not isinstance(child, dict):
            child = node[key] = {}
        node = child
    node[last] = copy.deepcopy(value)


def _same(a: Any, b: Any) -> bool:
    return bool(_canonical(a) == _canonical(b))


def path_problem(key: str, value: str) -> str | None:
    """Existence check of a playlist path field, with the same rules and texts as ``PUT /api/playlist/settings``.

    ``key`` is the key inside the playlist section (``show_root``, ``song_library``, ``silence_dir``,
    ``macros_file``); an empty value means "detect automatically" and is always fine.
    """
    if not value:
        return None
    path = Path(value).expanduser()
    if key == "show_root" and not (path / "Libraries").is_dir():
        return f"Im Ordner „{value}“ gibt es keinen Unterordner „Libraries“."
    if key == "macros_file":
        try:
            playlist.load_macros(path)
        except ValueError as exc:
            return f"Makrodatei „{value}“: {exc}"
    if key in ("song_library", "silence_dir") and not path.is_dir():
        return f"Den Ordner „{value}“ gibt es nicht."
    return None


def _parse_changes(changes: Sequence[Mapping[str, Any]] | Mapping[str, Any]) -> tuple[list[tuple[str, Any]], list[FieldError]]:
    """``[{"path": …, "value": …}, …]`` or ``{path: value}`` → ``[(path, value)]`` plus format errors."""
    errors: list[FieldError] = []
    pairs: list[tuple[str, Any]] = []
    if isinstance(changes, Mapping):
        pairs = [(str(k), v) for k, v in changes.items()]
    elif isinstance(changes, Sequence) and not isinstance(changes, str | bytes):
        for i, item in enumerate(changes, 1):
            if not isinstance(item, Mapping) or not isinstance(item.get("path"), str) or "value" not in item:
                errors.append(FieldError("", f"Änderung {i} muss ein Objekt {{path, value}} sein."))
                continue
            pairs.append((item["path"], item["value"]))
    else:
        return [], [FieldError("", "Änderungen müssen eine Liste von {path, value} sein.")]
    if not pairs and not errors:
        errors.append(FieldError("", "Keine Änderung angegeben."))
    seen: set[str] = set()
    for path, _ in pairs:
        if path in seen:
            errors.append(FieldError(path, f"Feld „{path}“ ist mehrfach angegeben."))
        seen.add(path)
    return pairs, errors


def _shown_value(f: Field, value: Any) -> str:
    if value is None:
        return "wie Liedtext" if f.nullable else "leer"
    if isinstance(value, bool):
        return "an" if value else "aus"
    if isinstance(value, int | float):
        number = str(_canonical(value)).replace(".", ",")
        return f"{number} {f.unit}" if f.unit and f.unit != "×" else number
    if value == "":
        return "leer"
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= 40 else text[:39] + "…"


def _auto_summary(rows: Sequence[tuple[Field, Any, Any]]) -> str:
    text = "; ".join(f"{f.label} {_shown_value(f, before)} → {_shown_value(f, after)}" for f, before, after in rows)
    return text if len(text) <= MAX_SUMMARY else text[: MAX_SUMMARY - 1] + "…"


def _section_values(section: str, values: Mapping[str, Any], fields: Sequence[Field]) -> SectionValue:
    if section == "general":  # only the changed keys – write_section never touches anything else
        return {f.keys[0]: values["general"][f.keys[0]] for f in fields if f.section == "general"}
    result: SectionValue = values[section]
    return result


def _write_and_log(
    pairs: Sequence[tuple[Field, Any]],
    *,
    current: Mapping[str, dict[str, Any]],
    source: str,
    summary: str | None,
    undo_of: str | None,
) -> dict[str, Any]:
    """Validate (margins, paths), write the affected sections, log one entry. Caller holds ``_LOCK``."""
    new = copy.deepcopy(dict(current))
    for f, value in pairs:
        _set_in(new, f, value)
    errors: list[FieldError] = []
    if any(f.section == "format" for f, _ in pairs):
        errors += settings_schema.check_margins(new["format"])
    for f, value in pairs:
        if f.kind == "path" and isinstance(value, str) and (problem := path_problem(f.keys[0], value)):
            errors.append(FieldError(f.path, f"„{f.label}“ ({f.path}): {problem}"))
    if errors:
        raise FieldChangeError(errors)

    fields = [f for f, _ in pairs]
    sections = [s for s in SECTIONS if any(f.section == s for f in fields)]
    written: list[str] = []
    try:
        for section in sections:
            write_section(section, _section_values(section, new, fields))
            written.append(section)
        stored = read_all()
        rows = [(f, _get_in(current, f), _get_in(stored, f)) for f in fields]
        entry: dict[str, Any] = {
            "id": change_log.new_id(),
            "ts": change_log.now_iso(),
            "source": source,
            "summary": (summary or "").strip()[:MAX_SUMMARY] or _auto_summary(rows),
            "changes": [{"path": f.path, "before": before, "after": after} for f, before, after in rows],
            "undo_of": undo_of,
        }
        change_log.append(entry)
    except BaseException:
        for section in written:  # restore what was already written, then report the original error
            try:
                write_section(section, _section_values(section, current, fields))
            except Exception:  # best effort; the original error matters more
                pass
        raise
    return entry


def apply_field_changes(
    changes: Sequence[Mapping[str, Any]] | Mapping[str, Any],
    source: str,
    summary: str | None = None,
    base_rev: str | None = None,
) -> dict[str, Any]:
    """Change single fields (``[{"path": "format.title.bold", "value": True}, …]``) as **one** logged change.

    All changes are checked first: registry path, strict value (``settings_schema.validate``), read-only for
    ``source == "mcp"`` (E8: ``general.ct_url``/``ct_user``), margins of the resulting format section and the
    same existence checks for path fields as ``PUT /api/playlist/settings``. Any problem →
    ``FieldChangeError`` with all problems, nothing written. ``base_rev`` (``combined_rev()``): if given and
    outdated → ``StaleRevisionError``. Returns the log entry (``id``, ``ts``, ``source``, ``summary``,
    ``changes`` with ``before``/``after``, ``undo_of``).
    """
    pairs, errors = _parse_changes(changes)
    checked: list[tuple[Field, Any]] = []
    for path, value in pairs:
        f = settings_schema.get_field(path)
        if f is None:
            errors.append(FieldError(path, f"Unbekanntes Feld „{path}“."))
            continue
        if source == "mcp" and f.readonly:
            errors.append(FieldError(path, f"„{f.label}“ ({f.path}) ist über Claude nur lesbar."))
            continue
        if (problem := settings_schema.validate(path, value)) is not None:
            errors.append(problem)
            continue
        checked.append((f, value))
    if errors:
        raise FieldChangeError(errors)
    with _LOCK:
        if base_rev is not None:
            current_rev = combined_rev()
            if base_rev != current_rev:
                raise StaleRevisionError(ALL_SECTIONS_LABEL, current_rev)
        return _write_and_log(checked, current=read_all(), source=source, summary=summary, undo_of=None)


def undo(change_id: str, force: bool = False, source: str = "mcp") -> dict[str, Any]:
    """Undo a logged change: write its ``before`` values back and log a new entry with ``undo_of = change_id``.

    If a field's stored value is no longer the logged ``after`` value (changed again since, or already
    undone), ``UndoConflictError`` is raised unless ``force``. An undo entry can itself be undone.
    Unknown id → ``ChangeNotFoundError``; values that are no longer valid → ``FieldChangeError``.
    """
    with _LOCK:
        entry = change_log.find(change_id)
        if entry is None:
            raise ChangeNotFoundError(change_id)
        current = read_all()
        pairs: list[tuple[Field, Any]] = []
        errors: list[FieldError] = []
        conflicts: list[str] = []
        for item in entry.get("changes") or []:
            path = item.get("path") if isinstance(item, Mapping) else None
            f = settings_schema.get_field(path) if isinstance(path, str) else None
            if f is None or not isinstance(item, Mapping):
                errors.append(FieldError(str(path or ""), f"Protokolleintrag enthält ein unbekanntes Feld „{path}“."))
                continue
            before = item.get("before")
            if (problem := settings_schema.validate(f.path, before)) is not None:
                errors.append(problem)
                continue
            if not _same(_get_in(current, f), item.get("after")):
                conflicts.append(f.path)
            pairs.append((f, before))
        if errors or not pairs:
            raise FieldChangeError(errors or [FieldError("", "Der Protokolleintrag enthält keine Änderung.")])
        if conflicts and not force:
            raise UndoConflictError(change_id, conflicts)
        summary = f"Rückgängig: {entry.get('summary') or change_id}"
        return _write_and_log(pairs, current=current, source=source, summary=summary, undo_of=change_id)
