"""The SongBridge MCP tools (docs/architecture.md 7.4, ux-flows 3.3–3.6, AK-2.2, AK-2.4, AK-2.5).

`build_registry(client)` returns the ten tools, all named `songbridge_…`. Every tool talks to the running
SongBridge through `SongBridgeClient`; failures there raise `SongBridgeError` (a `ToolError`), which the
protocol layer turns into an `isError` result with the German text – the handlers simply let it propagate.

Deliberately missing (AK-2.5): tools that delete anything, write to the ProPresenter library or control
ProPresenter live. Secrets never leave SongBridge: the schema endpoint only reports *whether* a password
or login token is saved, and the tools pass on nothing else about them.

Answers are German texts written for Claude: changes as „vorher → nachher“ with the change number, read
tools with field paths so Claude can call `songbridge_update_settings` right away. Most answers also carry
`structuredContent` with the raw data.
"""

from __future__ import annotations

import difflib
import json
import os
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from songbridge.mcp.client import SongBridgeClient
from songbridge.mcp.protocol import JsonDict, ToolError, ToolRegistry, ToolResult

PREFIX = "songbridge_"
MAX_IMPORT_BYTES = 5 * 1024 * 1024  # wie config_bundle.MAX_BYTES (ohne den Import von Flask-Modulen)
SEARCH_DEFAULT_LIMIT = 10
SUGGEST_CUTOFF = 0.6  # difflib-Ähnlichkeit für Vorschläge („Wey Meiker“ → „Way Maker“)
CHANGES_DEFAULT_LIMIT = 10
UNDO_LOOKBACK = 200  # so viele Protokolleinträge durchsucht undo_change ohne Nummer (API-Höchstwert)
SAMPLE_TITLE = "Beispieltitel"
EXPORTS_DIRNAME = "exports"
DIFF_LINES_PER_SECTION = 40
SECTIONS = ("format", "playlist", "general")
BUNDLE_SECTIONS = ("format", "playlist", "paths", "updates", "aliases")  # ohne churchtools (E8)
SECTION_LABELS = {"format": "Formatierung (Export & Folien)", "playlist": "Playlist, Pfade und Makro-Regeln",
                  "general": "Allgemein (ChurchTools-Adresse/-Benutzer, Updates)"}
SOURCE_LABELS = {"mcp": "Claude", "ui": "SongBridge-Oberfläche"}

MSG_EMPTY_LIBRARY = "Die Liederdatenbank ist leer – erst Lieder aus ChurchTools importieren."
MSG_NOTHING_TO_UNDO = "Es gibt keine Änderung, die rückgängig gemacht werden kann."
MSG_NO_CHANGES = "Claude hat noch nichts geändert."  # ux-flows 3.5 (leeres Protokoll)
MSG_CORRUPT_LOG = "Hinweis: Ältere Einträge des Protokolls konnten nicht gelesen werden."

# Server instructions for `initialize` (T30 may pass them to McpServer).
SERVER_INSTRUCTIONS = (
    "SongBridge bereitet Lieder aus ChurchTools für ProPresenter auf. Mit diesen Werkzeugen kannst du die "
    "Einstellungen von SongBridge lesen und ändern (z. B. Formatierung der Titelfolie), Lieder suchen und "
    "anzeigen, eine Vorschau mit den aktuellen Einstellungen erzeugen und die Einstellungsdatei exportieren "
    "oder importieren. Lies bei unklaren Bitten zuerst songbridge_get_settings und frage nach, statt zu raten "
    "(z. B. „größer“: Titel oder Liedtext?). Löschen, Schreiben in die ProPresenter-Bibliothek und Live-Steuern "
    "sind nicht möglich. Passwörter siehst du nie."
)


# ------------------------------------------------------------------------------------- helpers


def _json(value: Any, limit: int | None = None) -> str:
    text = json.dumps(value, ensure_ascii=False, separators=(", ", ": "))
    if limit is not None and len(text) > limit:
        return text[: limit - 1] + "…"
    return text


def _show(value: Any, *, nullable: bool = False, inherited: Any = None, has_inherited: bool = False,
          unit: str = "", limit: int | None = 200) -> str:
    """A value for the user: „an (true)“, „130 pt“, „„Arial““, „wie Liedtext (an)“."""
    if value is None:
        if nullable:
            if has_inherited:
                return f"wie Liedtext ({_show(inherited, unit=unit, limit=limit)})"
            return "wie Liedtext"
        return "null"
    if isinstance(value, bool):
        return "an (true)" if value else "aus (false)"
    if isinstance(value, int | float):
        number = f"{value:g}" if isinstance(value, float) else str(value)
        return f"{number} {unit}" if unit and unit != "×" else (f"{number}×" if unit == "×" else number)
    if isinstance(value, str):
        return f"„{value}“" if value else "leer"
    return _json(value, limit)


def _time(ts: Any) -> str:
    if not isinstance(ts, str):
        return "?"
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return ts
    return dt.astimezone().strftime("%d.%m.%Y %H:%M")


def _inherit_source(path: str) -> str | None:
    """Field whose value applies when a title field is null: format.title.bold → format.main.bold."""
    if path.startswith("format.title."):
        return "format.main." + path[len("format.title."):]
    return None


def _fields_by_path(schema: Mapping[str, Any]) -> dict[str, JsonDict]:
    fields = schema.get("fields")
    if not isinstance(fields, list):
        return {}
    return {str(f["path"]): f for f in fields if isinstance(f, dict) and isinstance(f.get("path"), str)}


def _dict(value: Any) -> JsonDict:
    return value if isinstance(value, dict) else {}


def _str_list(value: Any) -> list[str]:
    return [str(v) for v in value] if isinstance(value, list) else []


def _bundle_bytes(file_path: str) -> tuple[Path, bytes]:
    """Read a local settings file (.json, ≤ 5 MB) – the same checks for preview and apply."""
    raw = file_path.strip()
    if not raw:
        raise ToolError("Bitte den Pfad zur Einstellungsdatei (.json) angeben.")
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = Path.home() / path
    if not path.exists():
        raise ToolError(f"Die Datei „{path}“ gibt es nicht. Bitte den vollständigen Pfad angeben.")
    if not path.is_file():
        raise ToolError(f"„{path}“ ist keine Datei.")
    if path.suffix.lower() != ".json":
        raise ToolError(f"„{path.name}“ ist keine SongBridge-Einstellungsdatei (erwartet wird eine .json-Datei).")
    try:
        size = path.stat().st_size
        if size > MAX_IMPORT_BYTES:
            raise ToolError(f"„{path.name}“ ist zu groß für eine Einstellungsdatei (höchstens 5 MB).")
        with path.open("rb") as fh:
            content = fh.read(MAX_IMPORT_BYTES + 1)
    except OSError as exc:
        raise ToolError(f"„{path}“ konnte nicht gelesen werden ({exc.strerror or exc}).") from None
    if len(content) > MAX_IMPORT_BYTES:
        raise ToolError(f"„{path.name}“ ist zu groß für eine Einstellungsdatei (höchstens 5 MB).")
    return path, content


def _export_dir(data_dir: Path) -> Path:
    downloads = Path.home() / "Downloads"
    if downloads.is_dir():
        return downloads
    target = data_dir / EXPORTS_DIRNAME
    target.mkdir(parents=True, exist_ok=True)
    return target


def _unique_path(folder: Path, filename: str) -> Path:
    name = Path(filename).name or "songbridge-einstellungen.json"
    candidate = folder / name
    stem, suffix, n = candidate.stem, candidate.suffix, 2
    while candidate.exists():
        candidate = folder / f"{stem} ({n}){suffix}"
        n += 1
    return candidate


def _write_new_file(path: Path, content: bytes) -> None:
    tmp = path.with_name(path.name + ".part")
    try:
        with tmp.open("wb") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        tmp.replace(path)
    except OSError as exc:
        tmp.unlink(missing_ok=True)
        raise ToolError(f"Die Datei konnte nicht nach „{path.parent}“ geschrieben werden "
                        f"({exc.strerror or exc}).") from None


def _change_lines(change: Mapping[str, Any], fields: Mapping[str, JsonDict]) -> list[str]:
    """„- Titelfolie: Fett (format.title.bold): wie Liedtext (an) → an (true)“ per changed field."""
    lines = []
    for item in change.get("changes") or []:
        if not isinstance(item, dict):
            continue
        path = str(item.get("path", ""))
        info = fields.get(path, {})
        source = _inherit_source(path)
        source_value = fields.get(source, {}).get("value") if source else None
        has_source = bool(source) and "value" in fields.get(source or "", {})
        unit = str(info.get("unit") or "")
        nullable = bool(info.get("nullable")) or source is not None

        def show(value: Any, *, _n: bool = nullable, _u: str = unit, _s: Any = source_value,
                 _h: bool = has_source) -> str:
            return _show(value, nullable=_n, inherited=_s, has_inherited=_h, unit=_u)

        label = str(info.get("label") or path)
        lines.append(f"- {label} ({path}): {show(item.get('before'))} → {show(item.get('after'))}")
    return lines


def _style_line(style: Mapping[str, Any]) -> str:
    parts = [str(style.get("font", "?"))]
    if isinstance(style.get("size"), int | float):
        parts.append(f"{style['size']:g} pt")
    parts.append("fett" if style.get("bold") else "nicht fett")
    parts.append("kursiv" if style.get("italic") else "nicht kursiv")
    if style.get("uppercase"):
        parts.append("Großbuchstaben")
    parts.append(f"Farbe {style.get('color', '?')}")
    return ", ".join(parts)


def _slide_text(slide: Iterable[Any]) -> str:
    texts = []
    for part in slide:
        if isinstance(part, dict) and part.get("kind") != "gap":
            text = " / ".join(str(part.get("text", "")).splitlines())
            prefix = _PART_LABELS.get(str(part.get("kind")), "")
            texts.append(prefix + text if text else "")
    return " | ".join(t for t in texts if t) or "(leer)"


_PART_LABELS = {"title": "Titel: ", "meta": "klein: ", "trans": "Übersetzung: "}


def _song_matches(song: Mapping[str, Any], words: Sequence[str]) -> bool:
    hay = " ".join(str(song.get(k) or "") for k in ("title", "exportName", "author")).casefold()
    return all(w in hay for w in words)


def _song_line(song: Mapping[str, Any]) -> str:
    title = str(song.get("title") or song.get("id") or "?")
    extra = []
    if song.get("author"):
        extra.append(str(song["author"]))
    if song.get("exportName") and song.get("exportName") != title:
        extra.append(f"in ProPresenter: {song['exportName']}")
    tail = f" – {'; '.join(extra)}" if extra else ""
    return f"- {title}{tail} (song_id: {song.get('id')})"


# ------------------------------------------------------------------------------- descriptions

DESC_GET_SETTINGS = """\
Liest die aktuellen SongBridge-Einstellungen mit Beschreibung, Typ und erlaubten Werten jedes Felds.
Rufe das zuerst auf, wenn du etwas ändern sollst oder die Bitte mehrdeutig ist (z. B. „mach es größer“ –
Titel oder Liedtext?), und frage im Zweifel nach, statt zu raten.

Bereiche (section): "format" = Formatierung beim Export (Liedtext, Übersetzung, Titelfolie, Ränder,
Hintergrund, Tasten), "playlist" = Playlist-Optionen, Pfade und Makro-Regeln, "general" = ChurchTools-Adresse
und -Benutzer (nur lesbar) und automatische Updates. Ohne section kommen alle Bereiche.

Jedes Feld hat einen Pfad wie format.title.bold (Titelfolie fett), format.title_size (Titelgröße in pt),
format.main.size (Schriftgröße des Liedtexts), format.main.font. Die Titelfelder format.title.font/.color/
.bold/.italic/.uppercase dürfen null sein: null = „wie Liedtext“ (dann gilt der Wert von format.main.*; er
steht in Klammern dabei). Passwort und Login-Token werden nie gezeigt – nur ob eines gespeichert ist."""

DESC_UPDATE_SETTINGS = """\
Ändert einzelne SongBridge-Einstellungen. Alle Änderungen eines Aufrufs werden zusammen geprüft, als EINE
Änderung mit Nummer protokolliert und lassen sich zusammen rückgängig machen (songbridge_undo_change).
Ist ein Wert ungültig, wird nichts gespeichert und der Fehler nennt die erlaubten Werte – schlage dann
einen gültigen Wert vor.

changes: Liste von {path, value}, 1–20 Einträge. path wie in songbridge_get_settings, z. B.
- „Mach die Titelfolie fett“ → [{"path": "format.title.bold", "value": true}]
- „Titel kursiv und gelb“ → [{"path": "format.title.italic", "value": true},
  {"path": "format.title.color", "value": "#ffff00"}]
- „Titel wieder wie Liedtext“ → value null bei format.title.* (null = „wie Liedtext“)
- „Liedtext größer“ → format.main.size (ganze Zahl in pt, 8–300)
Farben als #rrggbb. ChurchTools-Adresse/-Benutzer sind nur lesbar.
summary (optional): kurze deutsche Beschreibung für das Protokoll, z. B. „Titelfolie fett“.
Antwort: je Feld vorher → nachher und die Änderungsnummer. Gilt ab dem nächsten Export; sag dem Nutzer, dass
er es mit „mach das rückgängig“ oder in SongBridge unter Einstellungen → Claude (MCP) zurücknehmen kann."""

DESC_LIST_CHANGES = """\
Zeigt die letzten protokollierten Einstellungsänderungen (neueste zuerst) mit Nummer, Zeit, Quelle (Claude
oder SongBridge-Oberfläche), vorher → nachher und ob sie schon rückgängig gemacht wurden.
limit: 1–50 (Standard 10)."""

DESC_UNDO_CHANGE = """\
Macht eine protokollierte Änderung rückgängig (schreibt die vorherigen Werte zurück). Das Rückgängigmachen
wird selbst als neue Änderung protokolliert und kann wieder rückgängig gemacht werden.
change_id: Nummer aus songbridge_update_settings oder songbridge_list_changes, z. B. "c-20261129-104101-3f2a".
Ohne change_id: die neueste Änderung, die noch nicht rückgängig gemacht wurde (und nicht selbst ein
Rückgängig ist) – passt zu „mach das rückgängig“.
Wurde ein Feld seitdem erneut geändert, kommt ein Fehler „Seitdem erneut geändert“. Frag dann den Nutzer und
rufe erst nach seinem Ja erneut mit force=true auf."""

DESC_SEARCH_SONGS = """\
Sucht Lieder in der SongBridge-Liederdatenbank nach Titel oder Autor (Groß-/Kleinschreibung egal, alle Wörter
müssen vorkommen), z. B. query "Way Maker". Ohne Treffer kommen ähnliche Titel als Vorschläge („Wey Meiker“ →
„Way Maker“). Die song_id aus dem Ergebnis brauchst du für songbridge_get_song und songbridge_preview_song.
limit: 1–50 (Standard 10)."""

DESC_GET_SONG = """\
Zeigt ein Lied: Titel, Autor, CCLI, Copyright, Name in ProPresenter und den Liedtext je Abschnitt.
song_id aus songbridge_search_songs, z. B. "Way Maker.sng". Ändert nichts."""

DESC_PREVIEW_SONG = """\
Vorschau mit den AKTUELLEN Einstellungen: welche Folien beim Export entstehen und wie Titelfolie und Liedtext
formatiert sind (Schrift, Größe, fett/kursiv, Farbe) – z. B. nach einer Änderung „Zeig mir, wie ‚Way Maker‘
jetzt aussieht“. song_id aus songbridge_search_songs. Ohne song_id: Beispiellied mit dem Titel aus title
(Standard „Beispieltitel“) – so geht die Vorschau der Titelfolie auch ohne Lieder.
only_title_slide=true zeigt nur die Titelfolie. Ändert und exportiert nichts."""

DESC_EXPORT_CONFIG = """\
Speichert alle SongBridge-Einstellungen (Formatierung, Playlist, Pfade, Makro-Regeln, ChurchTools-Adresse,
Updates, Duplikat-Zuordnungen) als Sicherungsdatei (.json) – nie mit Passwort oder Login-Token. Die Datei
landet im Ordner „Downloads“ des Nutzers (gibt es ihn nicht: im SongBridge-Datenordner unter exports).
Antwort: der vollständige Pfad der Datei – nenne ihn dem Nutzer."""

DESC_IMPORT_PREVIEW = """\
Schritt 1 von 2 beim Import einer SongBridge-Einstellungsdatei: prüft die lokale .json-Datei (höchstens 5 MB)
und zeigt, was sich je Bereich ändern würde (vorher → nachher). Ändert NICHTS.
file_path: vollständiger Pfad, z. B. "/Users/anna/Downloads/songbridge-einstellungen-2026-11-29.json"
(~ für den Benutzerordner ist erlaubt).
Zeig dem Nutzer danach die Änderungen und frage ausdrücklich, ob (und welche Bereiche) übernommen werden
sollen. Erst nach seinem Ja: songbridge_import_config_apply mit dem current_rev aus dieser Antwort."""

DESC_IMPORT_APPLY = """\
Schritt 2 von 2: übernimmt eine Einstellungsdatei. NUR aufrufen, nachdem du songbridge_import_config_preview
aufgerufen, dem Nutzer die Vorschau gezeigt und er ausdrücklich zugestimmt hat (z. B. „Ja, übernehmen“) –
nie auf eigene Faust.
file_path: dieselbe Datei wie in der Vorschau. current_rev: der Wert aus der Vorschau (wurde seitdem etwas
geändert, kommt ein Fehler; dann Vorschau erneut zeigen). sections (optional): nur diese Bereiche übernehmen –
format, playlist, paths, updates, aliases; ohne sections alle Bereiche der Datei außer dem ChurchTools-Zugang
(den kann nur der Nutzer selbst in SongBridge importieren).
Vorher wird automatisch eine Sicherung angelegt; zurück geht es in SongBridge unter Einstellungen → Sicherung
→ Wiederherstellen (nicht über songbridge_undo_change)."""


# ----------------------------------------------------------------------------------- registry


def build_registry(client: SongBridgeClient) -> ToolRegistry:
    """The ten SongBridge tools (architecture.md 7.4), bound to ``client``."""
    registry = ToolRegistry()
    read_only: JsonDict = {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}
    writes: JsonDict = {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False}

    # ------------------------------------------------------------------------ get_settings

    @registry.tool(
        PREFIX + "get_settings", DESC_GET_SETTINGS,
        {"type": "object", "properties": {"section": {"type": "string", "enum": list(SECTIONS)}},
         "additionalProperties": False},
        title="Einstellungen lesen", annotations=read_only,
    )
    def get_settings(args: JsonDict) -> ToolResult:
        section = args.get("section")
        schema = client.settings_schema(section if isinstance(section, str) else None)
        password = schema.get("passwordSaved") is True
        token = schema.get("tokenSaved") is True
        fields = [f for f in schema.get("fields") or [] if isinstance(f, dict)]
        lines = [
            "SongBridge-Einstellungen" + (f" ({SECTION_LABELS.get(str(section), section)})" if section else ""),
            f"ChurchTools-Passwort gespeichert: {'ja' if password else 'nein'} · Login-Token gespeichert: "
            f"{'ja' if token else 'nein'} (Werte werden nie gezeigt).",
            "Ändern mit songbridge_update_settings und dem Pfad. null = „wie Liedtext“.",
        ]
        fonts = next((_str_list(f.get("choices")) for f in fields if f.get("type") == "font"), [])
        if fonts:
            lines.append("Verfügbare Schriften (für alle Schrift-Felder): " + ", ".join(fonts))
        current = None
        for f in fields:
            path = str(f.get("path", ""))
            sec = path.split(".", 1)[0]
            if sec != current:
                current = sec
                lines += ["", f"## {SECTION_LABELS.get(sec, sec)}"]
            unit = str(f.get("unit") or "")
            value = _show(f.get("value"), nullable=bool(f.get("nullable")), inherited=f.get("inherited"),
                          has_inherited="inherited" in f, unit=unit, limit=None)
            allowed = [str(f.get("type"))]
            if isinstance(f.get("minimum"), int | float) and isinstance(f.get("maximum"), int | float):
                allowed.append(f"{f['minimum']:g}–{f['maximum']:g}{' ' + unit if unit and unit != '×' else ''}")
            choices = _str_list(f.get("choices"))
            if choices and f.get("type") not in ("font", "macro_rules"):
                labels = _str_list(f.get("choiceLabels"))
                allowed.append("Werte: " + ", ".join(
                    f"{c} ({labels[i]})" if i < len(labels) and labels[i] else c for i, c in enumerate(choices)))
            if f.get("type") == "macro_rules" and choices:
                allowed.append("mode: " + " | ".join(choices))
            if f.get("nullable"):
                allowed.append("null = wie Liedtext")
            if f.get("readonly"):
                allowed.append("nur lesbar")
            lines.append(f"- {path} = {value} · {f.get('label', '')} · {'; '.join(allowed)} · "
                         f"{f.get('description', '')}")
        structured: JsonDict = {
            "section": section or None,
            "fields": fields,
            "passwordSaved": password,
            "tokenSaved": token,
            "rev": schema.get("rev"),
        }
        return ToolResult("\n".join(lines), structured=structured)

    # --------------------------------------------------------------------- update_settings

    @registry.tool(
        PREFIX + "update_settings", DESC_UPDATE_SETTINGS,
        {
            "type": "object",
            "properties": {
                "changes": {
                    "type": "array", "minItems": 1, "maxItems": 20,
                    "items": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string", "minLength": 1,
                                     "description": "Feldpfad, z. B. format.title.bold"},
                            "value": {"description": "Neuer Wert (true/false, Zahl, Text, #rrggbb oder null)"},
                        },
                        "required": ["path", "value"],
                        "additionalProperties": False,
                    },
                },
                "summary": {"type": "string", "maxLength": 200},
            },
            "required": ["changes"],
            "additionalProperties": False,
        },
        title="Einstellungen ändern", annotations={**writes, "idempotentHint": False},
    )
    def update_settings(args: JsonDict) -> ToolResult:
        changes = [{"path": c["path"], "value": c.get("value")} for c in args["changes"]]
        summary = args.get("summary") if isinstance(args.get("summary"), str) else None
        result = client.update_fields(changes, summary=summary)
        change = _dict(result.get("change"))
        fields = _fields_by_path(client.settings_schema())
        lines = [f"Gespeichert als Änderung {change.get('id')} ({change.get('summary', '')}):",
                 *_change_lines(change, fields),
                 "Gilt ab dem nächsten Export. Rückgängig: songbridge_undo_change mit change_id "
                 f"„{change.get('id')}“ – oder in SongBridge unter Einstellungen → Claude (MCP) → Letzte Änderungen."]
        return ToolResult("\n".join(lines), structured={"change": change, "rev": result.get("rev")})

    # ------------------------------------------------------------------------ list_changes

    @registry.tool(
        PREFIX + "list_changes", DESC_LIST_CHANGES,
        {"type": "object", "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 50}},
         "additionalProperties": False},
        title="Letzte Änderungen", annotations=read_only,
    )
    def list_changes(args: JsonDict) -> ToolResult:
        limit = args.get("limit") if isinstance(args.get("limit"), int) else CHANGES_DEFAULT_LIMIT
        data = client.list_changes(limit=limit)
        rows = [r for r in data.get("changes") or [] if isinstance(r, dict)]
        fields = _fields_by_path(client.settings_schema()) if rows else {}
        lines: list[str] = []
        if not rows:
            lines.append(MSG_NO_CHANGES)
        for row in rows:
            state = ""
            if row.get("undone"):
                state = f" · rückgängig gemacht (durch {row.get('undoneBy')})"
            if row.get("undo_of"):
                state += f" · macht {row.get('undo_of')} rückgängig"
            source = SOURCE_LABELS.get(str(row.get("source")), str(row.get("source")))
            lines.append(f"{row.get('id')} · {_time(row.get('ts'))} · {source} · {row.get('summary', '')}{state}")
            lines += ["  " + line for line in _change_lines(row, fields)]
        if data.get("corrupt"):
            lines.append(MSG_CORRUPT_LOG)
        total = data.get("total")
        if isinstance(total, int) and total > len(rows):
            lines.append(f"({len(rows)} von {total} Einträgen gezeigt.)")
        return ToolResult("\n".join(lines), structured={"changes": rows, "total": total,
                                                        "corrupt": bool(data.get("corrupt"))})

    # ------------------------------------------------------------------------- undo_change

    @registry.tool(
        PREFIX + "undo_change", DESC_UNDO_CHANGE,
        {"type": "object",
         "properties": {"change_id": {"type": "string", "minLength": 1}, "force": {"type": "boolean"}},
         "additionalProperties": False},
        title="Änderung rückgängig machen", annotations={**writes, "idempotentHint": False},
    )
    def undo_change(args: JsonDict) -> ToolResult:
        change_id = args.get("change_id")
        if not isinstance(change_id, str) or not change_id.strip():
            rows = client.list_changes(limit=UNDO_LOOKBACK).get("changes") or []
            target = next((r for r in rows if isinstance(r, dict) and not r.get("undone") and not r.get("undo_of")),
                          None)
            if target is None:
                raise ToolError(MSG_NOTHING_TO_UNDO)
            change_id = str(target["id"])
        result = client.undo_change(change_id.strip(), force=args.get("force") is True)
        change = _dict(result.get("change"))
        fields = _fields_by_path(client.settings_schema())
        lines = [f"Änderung {change_id.strip()} rückgängig gemacht (neue Änderung {change.get('id')}):",
                 *_change_lines(change, fields),
                 f"Das lässt sich selbst wieder rückgängig machen (change_id „{change.get('id')}“)."]
        return ToolResult("\n".join(lines), structured={"change": change, "rev": result.get("rev")})

    # ------------------------------------------------------------------------ search_songs

    @registry.tool(
        PREFIX + "search_songs", DESC_SEARCH_SONGS,
        {"type": "object",
         "properties": {"query": {"type": "string", "minLength": 1, "maxLength": 200},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 50}},
         "required": ["query"], "additionalProperties": False},
        title="Lieder suchen", annotations=read_only,
    )
    def search_songs(args: JsonDict) -> ToolResult:
        query = " ".join(str(args["query"]).split())
        limit = args.get("limit") if isinstance(args.get("limit"), int) else SEARCH_DEFAULT_LIMIT
        songs = [s for s in client.list_songs().get("songs") or [] if isinstance(s, dict)]
        if not songs:
            return ToolResult(MSG_EMPTY_LIBRARY, structured={"songs": [], "suggestions": []})
        words = query.casefold().split()
        hits = [s for s in songs if _song_matches(s, words)]
        if hits:
            shown = hits[:limit]
            lines = [f"{len(hits)} Lied{'er' if len(hits) != 1 else ''} zu „{query}“:", *map(_song_line, shown)]
            if len(hits) > len(shown):
                lines.append(f"… und {len(hits) - len(shown)} weitere (Suche genauer fassen oder limit erhöhen).")
            return ToolResult("\n".join(lines), structured={"songs": shown, "total": len(hits), "suggestions": []})
        by_key: dict[str, JsonDict] = {}
        for s in songs:
            for key in (s.get("title"), s.get("exportName")):
                if isinstance(key, str) and key:
                    by_key.setdefault(key.casefold(), s)
        close = difflib.get_close_matches(query.casefold(), list(by_key), n=5, cutoff=SUGGEST_CUTOFF)
        suggestions = list({id(by_key[k]): by_key[k] for k in close}.values())
        if not suggestions:
            return ToolResult(f"Kein Lied zu „{query}“ gefunden, auch nichts Ähnliches.",
                              structured={"songs": [], "suggestions": []})
        titles = ", ".join(str(s.get("title")) for s in suggestions)
        lines = [f"Kein Lied zu „{query}“. Ähnlich: {titles}.", *map(_song_line, suggestions)]
        return ToolResult("\n".join(lines), structured={"songs": [], "suggestions": suggestions})

    # ---------------------------------------------------------------------------- get_song

    @registry.tool(
        PREFIX + "get_song", DESC_GET_SONG,
        {"type": "object", "properties": {"song_id": {"type": "string", "minLength": 1}},
         "required": ["song_id"], "additionalProperties": False},
        title="Lied anzeigen", annotations=read_only,
    )
    def get_song(args: JsonDict) -> ToolResult:
        song = client.get_song(str(args["song_id"]))
        lines = [f"„{song.get('title')}“ (song_id: {song.get('id')})"]
        for key, label in (("author", "Autor"), ("ccli", "CCLI-Nr."), ("copyright", "Copyright"),
                           ("exportName", "Name in ProPresenter")):
            if song.get(key):
                lines.append(f"{label}: {song[key]}")
        if (song.get("langCount") or 1) > 1:
            lines.append(f"Sprachen: {song['langCount']} (Original + Übersetzung)")
        for section in song.get("sections") or []:
            if isinstance(section, dict):
                lines += ["", f"[{section.get('label')}]", *[str(x) for x in section.get("lines") or []]]
        structured = {k: song.get(k) for k in ("id", "title", "author", "ccli", "copyright", "exportName",
                                               "langCount", "sections")}
        return ToolResult("\n".join(lines).rstrip(), structured=structured)

    # ------------------------------------------------------------------------ preview_song

    @registry.tool(
        PREFIX + "preview_song", DESC_PREVIEW_SONG,
        {"type": "object",
         "properties": {"song_id": {"type": "string", "minLength": 1},
                        "title": {"type": "string", "minLength": 1, "maxLength": 200},
                        "only_title_slide": {"type": "boolean"}},
         "additionalProperties": False},
        title="Vorschau", annotations=read_only,
    )
    def preview_song(args: JsonDict) -> ToolResult:
        song_id = args.get("song_id")
        if isinstance(song_id, str) and song_id.strip():
            data = client.export_preview(song_id)
            head = f"Vorschau „{data.get('title')}“ mit den aktuellen Einstellungen"
        else:
            title = args.get("title") if isinstance(args.get("title"), str) else SAMPLE_TITLE
            data = client.send_json("POST", "/api/export/preview", {"title": title or SAMPLE_TITLE})
            head = f"Vorschau mit Beispieltitel „{data.get('title')}“ (kein echtes Lied) und den aktuellen Einstellungen"
        style = _dict(data.get("style"))
        title_style = _dict(data.get("titleStyle"))
        main = _dict(style.get("main"))
        groups = [g for g in data.get("groups") or [] if isinstance(g, dict)]
        title_groups = [g for g in groups if g.get("title")]
        lines = [head + ":"]
        if title_groups:
            lines.append(f"Titelfolie: {_style_line(title_style)}"
                         f"{', senkrecht mittig' if style.get('title_center') else ''}, "
                         f"Ausrichtung {style.get('align', '?')}.")
        else:
            lines.append("Titelfolie: keine (ausgeschaltet über format.title_slide = false, oder das Lied hat "
                         f"keinen Titel). Formatierung wäre: {_style_line(title_style)}.")
        if not args.get("only_title_slide"):
            lines.append(f"Liedtext: {_style_line(main)}, Ausrichtung {style.get('align', '?')}/"
                         f"{style.get('valign', '?')}, Hintergrund {style.get('background', '?')}.")
        shown = title_groups if args.get("only_title_slide") else groups
        for group in shown:
            name = "Titelfolie" if group.get("title") else str(group.get("name"))
            key = f" (Taste {group['hotkey']})" if group.get("hotkey") else ""
            lines.append(f"[{name}]{key}")
            for n, slide in enumerate(group.get("slides") or [], 1):
                lines.append(f"  Folie {n}: {_slide_text(slide if isinstance(slide, list) else [])}")
        if style.get("blank_first") and not args.get("only_title_slide"):
            lines.append("(Davor kommt eine leere Folie – format.blank_first.)")
        structured: JsonDict = {"title": data.get("title"), "sample": bool(data.get("sample")),
                                "titleStyle": title_style, "mainStyle": main,
                                "titleSlide": bool(title_groups), "groups": shown}
        return ToolResult("\n".join(lines), structured=structured)

    # ----------------------------------------------------------------------- export_config

    @registry.tool(
        PREFIX + "export_config", DESC_EXPORT_CONFIG, {"type": "object", "properties": {},
                                                        "additionalProperties": False},
        title="Einstellungen exportieren", annotations={**writes, "idempotentHint": False},
    )
    def export_config(args: JsonDict) -> ToolResult:
        bundle = client.export_bundle()
        target = _unique_path(_export_dir(client.data_dir), bundle.filename)
        _write_new_file(target, bundle.content)
        summary = bundle.summary
        parts = []
        if isinstance(summary.get("macroRules"), int):
            parts.append(f"{summary['macroRules']} Makro-Regeln")
        if isinstance(summary.get("aliases"), int):
            parts.append(f"{summary['aliases']} Duplikat-Zuordnungen")
        lines = [f"Einstellungen gespeichert: {target}",
                 "Enthalten: Formatierung, Playlist, Pfade, ChurchTools-Adresse/-Benutzer, Updates"
                 + (f" ({', '.join(parts)})" if parts else "") + ".",
                 "Passwort und Login-Token sind nicht enthalten. Wiederherstellen: in SongBridge unter "
                 "Einstellungen → Sicherung → Datei importieren (oder hier mit songbridge_import_config_preview)."]
        return ToolResult("\n".join(lines), structured={"path": str(target), "summary": summary})

    # -------------------------------------------------------------------------- import_config

    @registry.tool(
        PREFIX + "import_config_preview", DESC_IMPORT_PREVIEW,
        {"type": "object", "properties": {"file_path": {"type": "string", "minLength": 1}},
         "required": ["file_path"], "additionalProperties": False},
        title="Import prüfen", annotations=read_only,
    )
    def import_config_preview(args: JsonDict) -> ToolResult:
        path, content = _bundle_bytes(str(args["file_path"]))
        data = client.preview_bundle(content)
        meta = _dict(data.get("meta"))
        lines = [f"Vorschau für „{path}“ – es wurde NOCH NICHTS übernommen."]
        origin = [f"erstellt {_time(meta['created'])}" if meta.get("created") else "",
                  f"SongBridge {meta['appVersion']}" if meta.get("appVersion") else ""]
        if any(origin):
            lines.append("Datei: " + ", ".join(o for o in origin if o) + ".")
        lines += [str(n) for n in data.get("notices") or []]
        changed: list[str] = []
        for sec in data.get("sections") or []:
            if not isinstance(sec, dict):
                continue
            label, status = f"{sec.get('label')} ({sec.get('section')})", sec.get("status")
            if status == "missing":
                lines.append(f"- {label}: nicht in der Datei – bleibt, wie es ist.")
                continue
            if status == "same":
                lines.append(f"- {label}: keine Änderung.")
                continue
            changed.append(str(sec.get("section")))
            items = [c for c in sec.get("changes") or [] if isinstance(c, dict)]
            lines.append(f"- {label}: {len(items)} Änderung{'en' if len(items) != 1 else ''}")
            for c in items[:DIFF_LINES_PER_SECTION]:
                lines.append(f"    {c.get('label') or c.get('path')}: {_show(c.get('old'), nullable=True)} → "
                             f"{_show(c.get('new'), nullable=True)}")
            if len(items) > DIFF_LINES_PER_SECTION:
                lines.append(f"    … und {len(items) - DIFF_LINES_PER_SECTION} weitere.")
        for w in data.get("pathWarnings") or []:
            if isinstance(w, dict):
                lines.append(f"Hinweis: {w.get('message') or w.get('label')}")
        rev = data.get("currentRev")
        if changed:
            lines += ["",
                      "Zeig dem Nutzer diese Änderungen und frag, ob sie übernommen werden sollen (alle oder nur "
                      "bestimmte Bereiche). Erst nach seinem ausdrücklichen Ja: songbridge_import_config_apply mit "
                      f"file_path „{path}“, current_rev „{rev}“ und optional sections (z. B. "
                      f"{_json(changed)}). Vorher wird automatisch eine Sicherung angelegt."]
        else:
            lines += ["", "Die Datei entspricht den aktuellen Einstellungen – nichts zu übernehmen."]
        structured = {k: data.get(k) for k in ("meta", "sections", "notices", "pathWarnings", "ignored",
                                               "credentials", "missing", "currentRev")}
        structured["filePath"] = str(path)
        return ToolResult("\n".join(lines), structured=structured)

    @registry.tool(
        PREFIX + "import_config_apply", DESC_IMPORT_APPLY,
        {"type": "object",
         "properties": {"file_path": {"type": "string", "minLength": 1},
                        "sections": {"type": "array", "minItems": 1,
                                     "items": {"type": "string", "enum": list(BUNDLE_SECTIONS)}},
                        "current_rev": {"type": "string", "minLength": 1}},
         "required": ["file_path", "current_rev"], "additionalProperties": False},
        title="Import übernehmen", annotations={**writes, "idempotentHint": False},
    )
    def import_config_apply(args: JsonDict) -> ToolResult:
        path, content = _bundle_bytes(str(args["file_path"]))
        sections = args.get("sections") if isinstance(args.get("sections"), list) else None
        result = client.apply_bundle(content, str(args["current_rev"]), sections)
        applied = _str_list(result.get("sections"))
        lines = [f"Übernommen aus „{path.name}“: {', '.join(applied) if applied else 'nichts'}.",
                 f"Der vorherige Stand ist gesichert als „{result.get('backup')}“ (zurück: in SongBridge unter "
                 "Einstellungen → Sicherung → Wiederherstellen)."]
        for w in result.get("pathWarnings") or []:
            if isinstance(w, dict):
                lines.append(f"Hinweis: {w.get('message') or w.get('label')}")
        if result.get("ctChanged"):
            lines.append("ChurchTools-Adresse oder -Benutzer haben sich geändert – bitte in SongBridge neu anmelden.")
        return ToolResult("\n".join(lines), structured={k: result.get(k) for k in (
            "backup", "sections", "files", "pathWarnings", "ctChanged", "currentRev")})

    return registry
