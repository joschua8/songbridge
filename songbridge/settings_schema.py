"""Feldregister: jedes einstellbare Feld mit Typ, Grenzen, Auswahl und deutscher Beschreibung.

Einzige Quelle für die **strikte** Validierung (MCP, Import der Sicherungsdatei), den Schema-Endpunkt und
die Feldbeschreibungen für Claude (docs/architecture.md 4.2).

Namensräume:
  * ``format.*``   = ``ExportStyle`` (``export_settings.json``, Schlüssel ohne Präfix; ``format.main.size``
    = ``{"main": {"size": …}}``, ``format.title.bold`` = ``{"title": {"bold": …}}``)
  * ``playlist.*`` = ``PlaylistSettings`` (``playlist_settings.json``, inkl. Pfade und Makro-Regeln)
  * ``general.*``  = ``ct_url``, ``ct_user`` (nur lesbar über MCP, Entscheidung E8), ``auto_update``

Anders als die toleranten Ladefunktionen (``ExportStyle.from_dict`` & Co., die klemmen und still ersetzen)
lehnt ``validate`` falsche Typen und Werte außerhalb der Grenzen ab und nennt im Fehlertext das Feld und
die erlaubten Werte. Die Ladefunktionen bleiben unverändert.

Nicht im Register – also weder lesbar noch schreibbar darüber: ``ct_token`` und Passwörter.

Zahlenfelder, deren Standardwert in der Dataclass eine ganze Zahl ist, rundet der tolerante Lader auf ganze
Zahlen (z. B. ``outline_width``, ``title_size``, ``main.size``). Sie sind hier deshalb ``int``: ein Wert mit
Nachkommastellen würde beim Speichern still verändert und wird daher abgelehnt.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from songbridge.propresenter.export import FONTS, SLIDE_H, SLIDE_W
from songbridge.propresenter.playlist import MACRO_MODES

Kind = Literal["bool", "int", "float", "str", "color", "enum", "font", "path", "list", "macro_rules", "hotkeys"]

SECTIONS = ("format", "playlist", "general")

_COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}")
_HOTKEY_RE = re.compile(r"[A-Z0-9]")  # wie export._HOTKEY_RE; "" = keine Taste
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
MAX_TEXT = 4096
MAX_LIST = 500
_MACRO_RULE_KEYS = ("match", "uuid", "name", "mode")


@dataclass(frozen=True)
class Field:
    path: str                       # "format.title.bold", "playlist.include_items", "general.auto_update"
    kind: Kind
    label: str                      # deutsch, wie in der Oberfläche
    description: str                # ein Satz für Claude
    nullable: bool = False          # True = null erlaubt („wie Liedtext“)
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] = ()   # nur bei kind="enum"
    choice_labels: tuple[str, ...] = ()
    unit: str = ""
    inherits_from: str | None = None  # bei null gilt der Wert dieses Feldes (für describe → "inherited")
    mcp_writable: bool = True

    @property
    def readonly(self) -> bool:
        """Über MCP nur lesbar (ChurchTools-Adresse/Benutzer, E8)."""
        return not self.mcp_writable

    @property
    def section(self) -> str:
        return self.path.split(".", 1)[0]

    @property
    def keys(self) -> tuple[str, ...]:
        """Schlüssel innerhalb des Bereichs, z. B. ("title", "bold") für "format.title.bold"."""
        return tuple(self.path.split(".")[1:])


@dataclass(frozen=True)
class FieldError:
    path: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {"path": self.path, "message": self.message}


# ------------------------------------------------------------------------------ Register


def _text_fields(prefix: str, group: str) -> list[Field]:
    p = f"format.{prefix}"
    return [
        Field(f"{p}.font", "font", f"{group}: Schriftart", f"Schriftart für {group.lower()} (nur vorinstallierte Schriften)."),
        Field(f"{p}.size", "int", f"{group}: Größe", f"Schriftgröße für {group.lower()} in Punkt.", minimum=8, maximum=300, unit="pt"),
        Field(f"{p}.bold", "bool", f"{group}: Fett", f"{group} fett setzen."),
        Field(f"{p}.italic", "bool", f"{group}: Kursiv", f"{group} kursiv setzen."),
        Field(f"{p}.color", "color", f"{group}: Farbe", f"Schriftfarbe für {group.lower()} als #rrggbb."),
        Field(f"{p}.uppercase", "bool", f"{group}: Großbuchstaben", f"{group} in Großbuchstaben anzeigen."),
    ]


def _title_fields() -> list[Field]:
    inherit = "null = wie Liedtext."
    return [
        Field("format.title.font", "font", "Titelfolie: Schriftart", f"Schriftart des Liedtitels; {inherit}",
              nullable=True, inherits_from="format.main.font"),
        Field("format.title.color", "color", "Titelfolie: Farbe", f"Farbe des Liedtitels als #rrggbb; {inherit}",
              nullable=True, inherits_from="format.main.color"),
        Field("format.title.bold", "bool", "Titelfolie: Fett", f"Liedtitel fett (true) oder nicht fett (false); {inherit}",
              nullable=True, inherits_from="format.main.bold"),
        Field("format.title.italic", "bool", "Titelfolie: Kursiv", f"Liedtitel kursiv (true) oder nicht (false); {inherit}",
              nullable=True, inherits_from="format.main.italic"),
        Field("format.title.uppercase", "bool", "Titelfolie: Großbuchstaben",
              f"Liedtitel in Großbuchstaben (true) oder wie geschrieben (false); {inherit}",
              nullable=True, inherits_from="format.main.uppercase"),
    ]


_FORMAT: list[Field] = [
    Field("format.slide_break", "enum", "Folienumbruch",
          "Neue Folie nach einer festen Zeilenzahl (lines) oder je Absatz der Vorlage (paragraph).",
          choices=("lines", "paragraph"), choice_labels=("Zeilenzahl", "Absatz")),
    Field("format.smart_breaks", "bool", "An Satzenden umbrechen",
          "Beim Umbruch nach Zeilenzahl möglichst an Satzenden statt stur gleichmäßig umbrechen."),
    Field("format.lines_per_slide", "int", "Zeilen pro Folie", "Zeilen je Folie bei einsprachigen Liedern.",
          minimum=1, maximum=12),
    Field("format.pairs_per_slide", "int", "Zeilenpaare (zweisprachig)",
          "Zeilenpaare (Original + Übersetzung) je Folie bei zweisprachigen Liedern.", minimum=1, maximum=6),
    *_text_fields("main", "Liedtext"),
    *_text_fields("translation", "Übersetzung"),
    Field("format.pair_spacing", "int", "Abstand zwischen Zeilenpaaren",
          "Leerraum zwischen den Zeilenpaaren zweisprachiger Lieder in Punkt, 0 = keiner.",
          minimum=0, maximum=200, unit="pt"),
    Field("format.align", "enum", "Ausrichtung horizontal", "Waagerechte Ausrichtung des Textes.",
          choices=("left", "center", "right"), choice_labels=("Links", "Mitte", "Rechts")),
    Field("format.valign", "enum", "Ausrichtung vertikal", "Senkrechte Ausrichtung des Textes in der Textbox.",
          choices=("top", "middle", "bottom"), choice_labels=("Oben", "Mitte", "Unten")),
    Field("format.margin_top", "int", "Rand oben", "Abstand der Textbox vom oberen Folienrand in Pixel (Folie 1920×1080).",
          minimum=0, maximum=SLIDE_H - 50, unit="px"),
    Field("format.margin_bottom", "int", "Rand unten",
          "Abstand der Textbox vom unteren Folienrand in Pixel; Rand oben + unten höchstens 1030.",
          minimum=0, maximum=SLIDE_H - 50, unit="px"),
    Field("format.margin_left", "int", "Rand links", "Abstand der Textbox vom linken Folienrand in Pixel.",
          minimum=0, maximum=SLIDE_W - 50, unit="px"),
    Field("format.margin_right", "int", "Rand rechts",
          "Abstand der Textbox vom rechten Folienrand in Pixel; Rand links + rechts höchstens 1870.",
          minimum=0, maximum=SLIDE_W - 50, unit="px"),
    Field("format.background", "color", "Hintergrund", "Farbe des Folienhintergrunds als #rrggbb."),
    Field("format.box_fill", "bool", "Textbox: Hintergrund füllen", "Die Textbox mit einer Farbe hinterlegen."),
    Field("format.box_color", "color", "Textbox: Füllfarbe", "Füllfarbe der Textbox als #rrggbb."),
    Field("format.box_opacity", "float", "Textbox: Deckkraft", "Deckkraft der Textbox-Füllung von 0 (durchsichtig) bis 1.",
          minimum=0, maximum=1),
    Field("format.shadow", "bool", "Textschatten", "Schatten hinter der Schrift."),
    Field("format.shadow_color", "color", "Schatten: Farbe", "Farbe des Textschattens als #rrggbb."),
    Field("format.shadow_blur", "int", "Schatten: Unschärfe", "Unschärfe (Radius) des Textschattens in Punkt.",
          minimum=0, maximum=50, unit="pt"),
    Field("format.shadow_distance", "int", "Schatten: Abstand", "Versatz des Textschattens nach rechts unten in Punkt.",
          minimum=0, maximum=100, unit="pt"),
    Field("format.shadow_opacity", "float", "Schatten: Deckkraft", "Deckkraft des Textschattens von 0 bis 1.",
          minimum=0, maximum=1),
    Field("format.outline", "bool", "Kontur um die Schrift", "Kontur (Umriss) um die Buchstaben."),
    # Lader klemmt auf 0,5…20, rundet aber vorher auf eine ganze Zahl (int-Standardwert) – 0,5 ist nicht erreichbar
    # (bekannter Fehler, tests/test_settings_files.py). Kleinster speicherbarer Wert ist 1.
    Field("format.outline_width", "int", "Kontur: Stärke", "Stärke der Kontur in Punkt.", minimum=1, maximum=20, unit="pt"),
    Field("format.outline_color", "color", "Kontur: Farbe", "Farbe der Kontur als #rrggbb."),
    Field("format.letter_spacing", "int", "Zeichenabstand", "Zusätzlicher Zeichenabstand in Punkt, negativ = enger.",
          minimum=-10, maximum=50, unit="pt"),
    Field("format.line_spacing", "float", "Zeilenabstand", "Zeilenabstand als Vielfaches, 1 = normal.",
          minimum=0.5, maximum=3, unit="×"),
    Field("format.shrink_to_fit", "bool", "Zu langen Text verkleinern",
          "ProPresenter verkleinert die Schrift, wenn der Text nicht in die Box passt."),
    Field("format.blank_first", "bool", "Leere Folie vor dem Liedtext", "Eine leere Folie an den Anfang jedes Liedes stellen."),
    Field("format.title_slide", "bool", "Titelfolie vor dem Liedtext",
          "Eine Folie mit dem Liedtitel vor den Liedtext stellen (nach der leeren Folie)."),
    Field("format.title_size", "int", "Titelfolie: Titelgröße", "Schriftgröße des Liedtitels auf der Titelfolie in Punkt.",
          minimum=8, maximum=300, unit="pt"),
    *_title_fields(),
    Field("format.title_meta", "bool", "Titelfolie: Autor, © und CCLI-Nr.",
          "Autor, Copyright und CCLI-Nummer unter dem Titel zeigen."),
    Field("format.meta_size", "int", "Titelfolie: Größe der Angaben",
          "Schriftgröße von Autor, Copyright und CCLI-Nummer in Punkt.", minimum=8, maximum=300, unit="pt"),
    Field("format.title_center", "bool", "Titelfolie: senkrecht mittig",
          "Titel senkrecht in der Folienmitte statt in der Liedtext-Box."),
    Field("format.hotkeys_enabled", "bool", "Tastenkürzel setzen",
          "Tastenkürzel (Song-Navigation) auf die erste Folie jeder Gruppe setzen."),
    Field("format.hotkeys", "hotkeys", "Tastenkürzel",
          "Zuordnung Gruppenname → Taste (A–Z, 0–9 oder \"\" für keine); „Chorus“ gilt auch für „Chorus 1“."),
]

_PATH_HINT = "leer = automatisch erkennen."
_PLAYLIST: list[Field] = [
    Field("playlist.show_root", "path", "ProPresenter-Arbeitsordner",
          f"Ordner, der „Libraries“ enthält; {_PATH_HINT}"),
    Field("playlist.song_library", "path", "Lieder-Bibliothek",
          f"Ordner der ProPresenter-Lieder-Bibliothek (…/Libraries/Songs); {_PATH_HINT}"),
    Field("playlist.library_order", "list", "Reihenfolge der Bibliotheken",
          "Namen der bevorzugten ProPresenter-Bibliotheken, zuerst durchsucht."),
    Field("playlist.header_color", "color", "Farbe der Überschriften", "Farbe der Kopfzeilen für Überschriften als #rrggbb."),
    Field("playlist.item_color", "color", "Farbe der Ablaufpunkte", "Farbe der Kopfzeilen für normale Ablaufpunkte als #rrggbb."),
    Field("playlist.include_items", "bool", "Auch normale Ablaufpunkte übernehmen",
          "Normale (rosa) Ablaufpunkte zusätzlich zu den Überschriften als Kopfzeile übernehmen."),
    Field("playlist.include_before", "bool", "Punkte vor dem Gottesdienst", "Ablaufpunkte „vor dem Gottesdienst“ übernehmen."),
    Field("playlist.missing_as_header", "bool", "Fehlende Lieder als Hinweis",
          "Nicht gefundenes Lied als Kopfzeile mit Hinweis statt es wegzulassen."),
    Field("playlist.fuzzy", "bool", "Ähnliche Namen zuordnen", "Lieder mit ähnlichem Namen automatisch zuordnen."),
    Field("playlist.add_lords_prayer", "bool", "Vaterunser unter „Vaterunser“",
          "Das Vaterunser unter dem Ablaufpunkt „Vaterunser“ einfügen."),
    Field("playlist.add_silence", "bool", "Stille-Bild unter „Stille“",
          "Ein Stille-Bild unter dem Ablaufpunkt „Stille“ einfügen."),
    Field("playlist.convert_pdfs", "bool", "PDFs automatisch umwandeln",
          "PDFs am Termin standardmäßig in Folienbilder umwandeln (sonst nur als Zeile zum Anhaken)."),
    Field("playlist.macros_enabled", "bool", "Makros einfügen",
          "Makro-Regeln anwenden; aus = Regeln bleiben gespeichert, werden aber nicht benutzt."),
    Field("playlist.macros_file", "path", "Makrodatei", f"ProPresenter-Makrodatei oder -datenbank; {_PATH_HINT}"),
    Field("playlist.pp_api", "str", "ProPresenter-Netzwerk",
          "Adresse der ProPresenter-Netzwerkschnittstelle (z. B. localhost:1025), um Makros von dort zu holen; leer = aus."),
    Field("playlist.macro_rules", "macro_rules", "Makro-Regeln",
          "Liste von Regeln {match: Text im Ablaufpunkt, uuid: Makro-Kennung, name: Makroname, "
          "mode: header | slide-before | slide-after}."),
    Field("playlist.silence_dir", "path", "Ordner mit Stille-Bildern", "Ordner mit den Stille-Bildern (.jpg/.png); leer = keiner."),
    Field("playlist.embed_songs", "bool", "Lieder in die Playlist-Datei packen",
          "Lieder-Dateien mit in die Playlist packen (unter Windows nötig, unter macOS entstehen Duplikate)."),
]

_GENERAL: list[Field] = [
    Field("general.ct_url", "str", "ChurchTools-Adresse",
          "Adresse der ChurchTools-Instanz; über Claude nur lesbar.", mcp_writable=False),
    Field("general.ct_user", "str", "ChurchTools-Benutzer",
          "Benutzername für ChurchTools; über Claude nur lesbar.", mcp_writable=False),
    Field("general.auto_update", "bool", "Automatisch aktualisieren",
          "Neue SongBridge-Versionen beim Start automatisch installieren."),
]

FIELDS: tuple[Field, ...] = (*_FORMAT, *_PLAYLIST, *_GENERAL)
_BY_PATH: dict[str, Field] = {f.path: f for f in FIELDS}


def get_field(path: str) -> Field | None:
    return _BY_PATH.get(path)


def fields_in(section: str) -> tuple[Field, ...]:
    return tuple(f for f in FIELDS if f.section == section)


# ------------------------------------------------------------------------------ Validierung


def _num(value: float) -> str:
    """Zahl in deutscher Schreibweise: 0.5 → „0,5“, 8.0 → „8“."""
    if float(value).is_integer():
        return str(int(value))
    return f"{value:g}".replace(".", ",")


def _name(f: Field) -> str:
    return f"„{f.label}“ ({f.path})"


def _shown(value: Any) -> str:
    text = repr(value)
    return text if len(text) <= 60 else text[:57] + "…"


def _allowed(f: Field) -> str:
    """Kurzbeschreibung der erlaubten Werte für Fehlertexte."""
    unit = f" {f.unit}" if f.unit and f.unit != "×" else ""
    if f.kind == "bool":
        text = "true oder false"
    elif f.kind in ("int", "float"):
        what = "eine ganze Zahl" if f.kind == "int" else "eine Zahl"
        text = f"{what} von {_num(f.minimum or 0)} bis {_num(f.maximum or 0)}{unit}"
    elif f.kind == "color":
        text = "eine Farbe im Format #rrggbb (z. B. #ffffff)"
    elif f.kind == "enum":
        text = "einer der Werte " + ", ".join(f.choices)
    elif f.kind == "font":
        text = "eine der Schriften " + ", ".join(FONTS)
    elif f.kind in ("str", "path"):
        text = "ein Text"
    elif f.kind == "list":
        text = "eine Liste von Texten"
    elif f.kind == "macro_rules":
        text = "eine Liste von Regeln {match, uuid, name, mode} mit mode " + " | ".join(MACRO_MODES)
    else:
        text = "ein Objekt {Gruppenname: Taste} mit Tasten A–Z, 0–9 oder \"\""
    if f.nullable:
        text += " oder null (wie Liedtext)"
    return text


def _err(f: Field, detail: str) -> FieldError:
    return FieldError(f.path, f"{_name(f)}: {detail}")


def _bad_type(f: Field, value: Any) -> FieldError:
    return _err(f, f"erlaubt ist {_allowed(f)}, erhalten: {_shown(value)}.")


def _check_text(f: Field, value: str) -> FieldError | None:
    if len(value) > MAX_TEXT:
        return _err(f, f"Text ist zu lang (höchstens {MAX_TEXT} Zeichen).")
    if _CONTROL_RE.search(value):
        return _err(f, "Text darf keine Steuerzeichen (z. B. Zeilenumbrüche) enthalten.")
    return None


def _check_macro_rules(f: Field, value: Any) -> FieldError | None:
    if not isinstance(value, list):
        return _bad_type(f, value)
    if len(value) > MAX_LIST:
        return _err(f, f"höchstens {MAX_LIST} Regeln erlaubt.")
    for i, rule in enumerate(value, 1):
        if not isinstance(rule, dict):
            return _err(f, f"Regel {i} muss ein Objekt {{match, uuid, name, mode}} sein, erhalten: {_shown(rule)}.")
        unknown = [str(k) for k in rule if k not in _MACRO_RULE_KEYS]
        if unknown:
            return _err(f, f"Regel {i} hat unbekannte Felder ({', '.join(unknown)}); erlaubt sind "
                           f"{', '.join(_MACRO_RULE_KEYS)}.")
        for key in ("match", "uuid"):
            item = rule.get(key)
            if not isinstance(item, str) or not item.strip():
                return _err(f, f"Regel {i}: „{key}“ muss ein nicht leerer Text sein.")
        if not isinstance(rule.get("name", ""), str):
            return _err(f, f"Regel {i}: „name“ muss ein Text sein.")
        if "mode" in rule and rule["mode"] not in MACRO_MODES:
            return _err(f, f"Regel {i}: „mode“ muss einer der Werte {', '.join(MACRO_MODES)} sein, "
                           f"erhalten: {_shown(rule['mode'])}.")
        for key in _MACRO_RULE_KEYS:
            if isinstance(rule.get(key), str) and (problem := _check_text(f, rule[key])):
                return FieldError(f.path, f"{problem.message[:-1]} (Regel {i}, „{key}“).")
    return None


def _check_hotkeys(f: Field, value: Any) -> FieldError | None:
    if not isinstance(value, dict):
        return _bad_type(f, value)
    if len(value) > MAX_LIST:
        return _err(f, f"höchstens {MAX_LIST} Einträge erlaubt.")
    for name, key in value.items():
        if not isinstance(name, str) or not name.strip():
            return _err(f, f"Gruppenname muss ein nicht leerer Text sein, erhalten: {_shown(name)}.")
        if " ".join(name.split()) != name:
            return _err(f, f"Gruppenname „{name}“ darf keine Leerzeichen am Rand oder doppelte Leerzeichen enthalten.")
        if not isinstance(key, str) or not (key == "" or _HOTKEY_RE.fullmatch(key)):
            return _err(f, f"Taste für „{name}“ muss ein Großbuchstabe A–Z, eine Ziffer 0–9 oder \"\" (keine) sein, "
                           f"erhalten: {_shown(key)}.")
    return None


def validate(path: str, value: Any) -> FieldError | None:
    """Prüft einen Wert **strikt** (kein Klemmen, keine Umwandlung). None = gültig.

    Nur-lesbar (``mcp_writable=False``) wird hier nicht geprüft – das ist Sache des Aufrufers (MCP darf
    nicht schreiben, der Import schon).
    """
    f = _BY_PATH.get(path)
    if f is None:
        return FieldError(path, f"Unbekanntes Feld „{path}“.")
    if value is None:
        return None if f.nullable else _err(f, f"darf nicht leer (null) sein; erlaubt ist {_allowed(f)}.")
    kind = f.kind
    if kind == "bool":
        return None if isinstance(value, bool) else _bad_type(f, value)
    if kind in ("int", "float"):
        if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
            return _bad_type(f, value)
        if kind == "int" and not float(value).is_integer():
            return _err(f, f"erlaubt ist {_allowed(f)} (keine Nachkommastellen), erhalten: {_shown(value)}.")
        lo, hi = f.minimum, f.maximum
        if (lo is not None and value < lo) or (hi is not None and value > hi):
            unit = f" {f.unit}" if f.unit and f.unit != "×" else ""
            return _err(f, f"muss zwischen {_num(lo or 0)} und {_num(hi or 0)}{unit} liegen, erhalten: {_shown(value)}.")
        return None
    if kind == "color":
        if isinstance(value, str) and _COLOR_RE.fullmatch(value):
            return None
        return _bad_type(f, value)
    if kind == "enum":
        return None if isinstance(value, str) and value in f.choices else _bad_type(f, value)
    if kind == "font":
        if not isinstance(value, str):
            return _bad_type(f, value)
        if value not in FONTS:
            shown = value if len(value) <= 60 else value[:57] + "…"
            return _err(f, f"Schrift „{shown}“ ist nicht verfügbar; erlaubt ist {_allowed(f)}.")
        return None
    if kind in ("str", "path"):
        return _check_text(f, value) if isinstance(value, str) else _bad_type(f, value)
    if kind == "list":
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            return _bad_type(f, value)
        if len(value) > MAX_LIST:
            return _err(f, f"höchstens {MAX_LIST} Einträge erlaubt.")
        for item in value:
            if problem := _check_text(f, item):
                return problem
        return None
    if kind == "macro_rules":
        return _check_macro_rules(f, value)
    return _check_hotkeys(f, value)


def validate_many(changes: Mapping[str, Any]) -> list[FieldError]:
    """Alle Werte ``{path: value}`` prüfen; liefert alle Fehler (leer = alles gültig)."""
    return [e for path, value in changes.items() if (e := validate(path, value)) is not None]


def check_margins(format_values: Mapping[str, Any]) -> list[FieldError]:
    """Prüft, ob die Textbox mit diesen Rändern mindestens 50 px groß bleibt (wie der Lader klemmt).

    ``format_values`` = vollständiger ``format``-Bereich nach der Änderung (``ExportStyle.to_dict()``-Form).
    Ränder, die selbst ungültig sind, meldet ``validate``; hier zählen nur gültige Zahlen.
    """
    errors: list[FieldError] = []
    for first, second, limit in (("margin_top", "margin_bottom", SLIDE_H - 50),
                                 ("margin_left", "margin_right", SLIDE_W - 50)):
        a, b = format_values.get(first), format_values.get(second)
        if isinstance(a, bool) or isinstance(b, bool) or not isinstance(a, int | float) or not isinstance(b, int | float):
            continue
        if a + b > limit:
            f, g = _BY_PATH[f"format.{first}"], _BY_PATH[f"format.{second}"]
            errors.append(_err(g, f"„{f.label}“ + „{g.label}“ dürfen zusammen höchstens {limit} px sein, "
                                  f"erhalten: {_num(a)} + {_num(b)}."))
    return errors


# ------------------------------------------------------------------------------ Beschreibung


_MISSING = object()


def get_value(values: Mapping[str, Any], f: Field) -> Any:
    """Wert eines Feldes aus ``{"format": {...}, "playlist": {...}, "general": {...}}``; fehlt er → ``_MISSING``."""
    node: Any = values.get(f.section, _MISSING)
    for key in f.keys:
        if not isinstance(node, Mapping) or key not in node:
            return _MISSING
        node = node[key]
    return node


def describe(values: Mapping[str, Any] | None = None, fonts: Sequence[str] | None = None) -> list[dict[str, Any]]:
    """Felder mit aktuellen Werten für Schema-Endpunkt und Claude.

    ``values``: Bereiche wie bei ``get_value``; enthält er weitere Schlüssel (z. B. ``ct_token``), werden sie
    nie ausgegeben – es zählen nur Felder des Registers. ``fonts``: Schriftnamen für die Auswahl
    (Standard: ``export.FONTS``).
    """
    values = values or {}
    font_names = list(fonts) if fonts is not None else list(FONTS)
    out: list[dict[str, Any]] = []
    for f in FIELDS:
        item: dict[str, Any] = {
            "path": f.path,
            "type": f.kind,
            "label": f.label,
            "description": f.description,
            "nullable": f.nullable,
            "readonly": f.readonly,
            "minimum": f.minimum,
            "maximum": f.maximum,
            "unit": f.unit,
            "choices": list(font_names if f.kind == "font" else f.choices),
            "choiceLabels": list(f.choice_labels),
        }
        if f.kind == "macro_rules":
            item["choices"] = list(MACRO_MODES)  # erlaubte Werte für „mode“
        value = get_value(values, f)
        if value is not _MISSING:
            item["value"] = value
            if value is None and f.inherits_from:
                source = _BY_PATH[f.inherits_from]
                inherited = get_value(values, source)
                if inherited is not _MISSING:
                    item["inherited"] = inherited
        out.append(item)
    return out
