"""Schriften: installierte erkennen, fehlende finden und durch die ähnlichste installierte ersetzen.

ProPresenter zeigt eine Schrift nur, wenn sie auf dem PC installiert ist. Präsentationen kommen aber aus vielen
Quellen (Lieder-.pro, .pro/.pptx am ChurchTools-Termin) und nutzen oft Schriften, die hier fehlen. Dieses Modul
  * liest die Schriftdateien des Systems (kleiner sfnt-Parser, keine Zusatzpakete),
  * sucht zu einer fehlenden Schrift die ähnlichste installierte (Zuordnungstabelle, dann Schriftklasse),
  * schreibt .pro (Protobuf + RTF-\\fonttbl) und .pptx (typeface=…) mit den ersetzten Schriften neu.
"""

from __future__ import annotations

import html
import io
import json
import os
import re
import struct
import sys
import tempfile
import threading
import zipfile
from contextlib import contextmanager
from pathlib import Path
from xml.sax.saxutils import escape

from songbridge import paths

SETTINGS_FILE = paths.DATA_DIR / "font_settings.json"

# ----------------------------------------------------------------------------- Einstellungen

def load_overrides() -> dict[str, str]:
    """Eigene Zuordnungen {fehlende Schrift: Ersatz} aus font_settings.json – fehlende/kaputte Datei -> leer."""
    try:
        raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return _clean_overrides(raw.get("overrides")) if isinstance(raw, dict) else {}


def _clean_overrides(value) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {" ".join(str(k).split()): " ".join(str(v).split()) for k, v in value.items()
            if isinstance(k, str) and isinstance(v, str) and k.strip() and v.strip()}


# ----------------------------------------------------------------------------- Namen

def _norm(name: str) -> str:
    """Groß-/Kleinschreibung, Leerzeichen, Bindestriche und Unterstriche egal."""
    return re.sub(r"[\s\-_]+", "", str(name or "")).casefold()


_STYLE_WORDS = (r"regular|roman|book|normal|bold|italic|oblique|ital|light|medium|semibold|demibold|extrabold|"
                r"extralight|ultralight|thin|bolditalic|boldoblique|lightitalic|mediumitalic")
_STYLE_WORDS_DASH = _STYLE_WORDS + r"|black|heavy|ultra|extra|semi|demi|condensed|cond"
_STRIP_DASH = re.compile(r"[-_]+(?:(?:" + _STYLE_WORDS_DASH + r")[\s_-]*)+$", re.I)
_STRIP_SPACE = re.compile(r"\s+(?:(?:" + _STYLE_WORDS + r")\s*)+$", re.I)
_STRIP_MT = re.compile(r"(?:PS)?MT$")


def norm_family(name: str) -> str:
    """Vergleichsschlüssel einer Schrift ohne Schnitt („Montserrat-Bold“ -> „montserrat“)."""
    return _norm(strip_style(name) or name)


def strip_style(name: str) -> str:
    """„Montserrat-BoldItalic“ -> „Montserrat“, „Arial-BoldMT“ -> „Arial“, „Open Sans Bold Italic“ -> „Open Sans“."""
    s = " ".join(str(name or "").split())
    for _ in range(3):
        new = _STRIP_MT.sub("", s).strip() if len(s) > 4 and not s.endswith(" MT") else s
        new = _STRIP_DASH.sub("", new)
        new = _STRIP_SPACE.sub("", new)
        new = re.sub(r"[-_\s]+$", "", new)
        if new == s or not new:
            break
        s = new
    return s


def _style_of(name: str) -> tuple[int, bool]:
    """(Gewicht 100-900, kursiv) aus dem Schnitt, der im Namen steckt („Montserrat-SemiBoldItalic“ -> 600, True)."""
    low = str(name or "").casefold()
    t = re.sub(r"[\s_-]+", "", low.rsplit("-", 1)[-1] if "-" in low else low)
    italic = bool(re.search(r"italic|oblique|kursiv", t)) or t.endswith("ital")
    weight = 400
    for words, w in ((("extrablack", "ultrablack", "black", "heavy"), 900), (("extrabold", "ultrabold"), 800),
                     (("semibold", "demibold", "demi"), 600), (("bold",), 700),
                     (("extralight", "ultralight", "thin", "hairline"), 200), (("light",), 300), (("medium",), 500)):
        if any(x in t for x in words):
            weight = w
            break
    return weight, italic


# ----------------------------------------------------------------------------- sfnt-Parser

_MAC_ROMAN = "mac_roman"


def _read_tables(fh, base: int) -> dict[str, tuple[int, int]]:
    fh.seek(base)
    head = fh.read(12)
    if len(head) < 12:
        return {}
    if head[:4] not in (b"\x00\x01\x00\x00", b"OTTO", b"true", b"typ1"):
        return {}
    num = struct.unpack(">H", head[4:6])[0]
    if not 0 < num < 200:
        return {}
    raw = fh.read(16 * num)
    tables = {}
    for i in range(len(raw) // 16):
        tag, _chk, off, ln = struct.unpack(">4sIII", raw[i * 16:i * 16 + 16])
        tables[tag.decode("latin-1")] = (off, ln)
    return tables


def _names(data: bytes) -> dict[int, str]:
    """name-Tabelle -> {NameID: String}; bevorzugt Englisch (Windows 0x409, Mac 0), sonst irgendein Eintrag."""
    if len(data) < 6:
        return {}
    _fmt, count, str_off = struct.unpack(">HHH", data[:6])
    best: dict[int, tuple[int, str]] = {}
    for i in range(min(count, 2000)):
        rec = data[6 + i * 12:18 + i * 12]
        if len(rec) < 12:
            break
        plat, enc, lang, nid, ln, off = struct.unpack(">HHHHHH", rec)
        if nid not in (1, 2, 4, 6, 16, 17):
            continue
        raw = data[str_off + off:str_off + off + ln]
        try:
            if plat in (0, 3):
                text = raw.decode("utf-16-be")
                rank = 0 if (plat == 3 and lang == 0x409) else 2
            elif plat == 1 and enc == 0:
                text = raw.decode(_MAC_ROMAN)
                rank = 1 if lang == 0 else 3
            else:
                continue
        except (UnicodeDecodeError, LookupError):
            continue
        text = text.strip("\x00 ").strip()
        if not text:
            continue
        if nid not in best or rank < best[nid][0]:
            best[nid] = (rank, text)
    return {k: v[1] for k, v in best.items()}


_MONO_HINT = re.compile(r"mono|courier|consolas|menlo|monaco|lucida console|typewriter|code\b|terminal|fixed", re.I)
_SCRIPT_HINT = re.compile(r"script|hand|brush|calligra|cursive|marker|signature|chancery|zapfino|snell|"
                          r"bradley|segoe print|comic|noteworthy|papyrus", re.I)
_SERIF_HINT = re.compile(r"serif|roman|garamond|georgia|times|palatino|bookman|baskerville|didot|caslon|"
                         r"playfair|merriweather|lora|cambria|minion|century schoolbook|constantia|"
                         r"book antiqua|bodoni|cochin|hoefler|charter", re.I)
_DISPLAY_HINT = re.compile(r"impact|poster|stencil|bebas|bauhaus|jokerman|chiller|showcard|algerian|"
                           r"broadway|haettenschweiler|black ops|titling|rockwell extra", re.I)


def _category(family: str, panose: bytes | None, fam_class: int | None) -> str:
    """serif / sans / mono / script / display – aus Panose, sFamilyClass und Namens-Hinweisen."""
    if panose and len(panose) >= 10 and panose[3] == 9 and panose[0] == 2:
        return "mono"
    if _MONO_HINT.search(family) and not re.search(r"sans", family, re.I) or re.search(r"\bmono\b", family, re.I):
        return "mono"
    if panose and len(panose) >= 10:
        kind = panose[0]
        if kind == 3:
            return "script"
        if kind == 4:
            return "display"
    hi = (fam_class >> 8) if fam_class else 0
    if hi == 10:
        return "script"
    if hi == 9:
        return "display"
    if _SCRIPT_HINT.search(family):
        return "script"
    if _DISPLAY_HINT.search(family):
        return "display"
    if re.search(r"sans|gothic|grotesk", family, re.I):
        return "sans"
    if panose and len(panose) >= 10 and panose[0] == 2:
        if 2 <= panose[1] <= 10:
            return "serif"
        if 11 <= panose[1] <= 15:
            return "sans"
    if hi in (1, 2, 3, 4, 5, 7):
        return "serif"
    if hi == 8:
        return "sans"
    if _SERIF_HINT.search(family):
        return "serif"
    return "sans"


def _parse_font(fh, base: int) -> dict | None:
    tables = _read_tables(fh, base)
    if "name" not in tables:
        return None
    off, ln = tables["name"]
    if not 0 < ln < 4_000_000:
        return None
    fh.seek(off)
    names = _names(fh.read(ln))
    family = names.get(16) or names.get(1)
    if not family:
        return None
    weight, italic, panose, fam_class = None, None, None, None
    if "OS/2" in tables:
        off, ln = tables["OS/2"]
        fh.seek(off)
        os2 = fh.read(min(ln, 96))
        if len(os2) >= 64:
            weight = struct.unpack(">H", os2[4:6])[0]
            fam_class = struct.unpack(">h", os2[30:32])[0]
            panose = os2[32:42]
            italic = bool(struct.unpack(">H", os2[62:64])[0] & 1)
    style = names.get(17) or names.get(2) or "Regular"
    w, it = _style_of("x-" + style)
    if not weight or not 1 <= weight <= 1000:
        weight = w
    if italic is None:
        italic = it
    return {
        "family": family,
        "legacy_family": names.get(1) or family,
        "style": style,
        "full": names.get(4) or "",
        "postscript": [names[6]] if names.get(6) else [],
        "weight": int(weight),
        "italic": bool(italic),
        "category": _category(family, panose, fam_class),
    }


def _parse_file(path: Path) -> list[dict]:
    out = []
    try:
        with open(path, "rb") as fh:
            head = fh.read(12)
            bases = [0]
            if head[:4] == b"ttcf" and len(head) >= 12:
                n = struct.unpack(">I", head[8:12])[0]
                if not 0 < n < 100:
                    return []
                raw = fh.read(4 * n)
                bases = list(struct.unpack(f">{len(raw) // 4}I", raw))
            for i, base in enumerate(bases):
                try:
                    rec = _parse_font(fh, base)
                except (struct.error, OSError, ValueError):
                    rec = None
                if rec:
                    rec["file"] = str(path)
                    rec["index"] = i
                    out.append(rec)
    except (OSError, ValueError, struct.error):
        return []
    return out


_custom_dirs: list[Path] | None = None


def set_font_dirs(dirs) -> None:
    """Schriftordner festlegen (z. B. die des ProPresenter-PCs zum Testen auf dem Mac); None = Systemstandard.
    Setzt den Zwischenspeicher zurück. Umgebungsvariablen (%LOCALAPPDATA% …) und ~ werden aufgelöst."""
    global _custom_dirs, _cache
    with _lock:
        _custom_dirs = None if dirs is None else [Path(os.path.expandvars(os.path.expanduser(str(d)))) for d in dirs]
        _cache = None


def font_dirs() -> list[Path]:
    if _custom_dirs is not None:
        return list(_custom_dirs)
    home = Path.home()
    if sys.platform == "darwin":
        dirs = [Path("/System/Library/Fonts"), Path("/System/Library/Fonts/Supplemental"), Path("/Library/Fonts"),
                home / "Library" / "Fonts"]
    elif sys.platform.startswith("win"):
        win = os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows"
        local = os.environ.get("LOCALAPPDATA") or str(home / "AppData" / "Local")
        dirs = [Path(win) / "Fonts", Path(local) / "Microsoft" / "Windows" / "Fonts"]
    else:
        dirs = [Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), home / ".fonts",
                home / ".local" / "share" / "fonts"]
    return dirs


_FONT_EXT = {".ttf", ".otf", ".ttc", ".otc"}
_cache: list[dict] | None = None
_index: dict[str, set[str]] | None = None   # normierter Name -> Familien
_fam_index: dict[str, list[dict]] | None = None  # normierte Familie -> Schnitte
_lock = threading.Lock()


def _scan() -> list[dict]:
    seen: set[str] = set()
    out: list[dict] = []
    for d in font_dirs():
        try:
            if not d.is_dir():
                continue
            for dirpath, _dirs, files in os.walk(d, followlinks=True):
                for fn in files:
                    if os.path.splitext(fn)[1].lower() not in _FONT_EXT:
                        continue
                    p = Path(dirpath) / fn
                    try:
                        key = str(p.resolve())
                    except OSError:
                        key = str(p)
                    if key in seen:
                        continue
                    seen.add(key)
                    out.extend(_parse_file(p))
        except OSError:
            continue
    return out


def installed_fonts(refresh: bool = False) -> list[dict]:
    """Alle installierten Schnitte: {family, legacy_family, style, full, postscript:[…], weight, italic, category, file}."""
    global _cache, _index, _fam_index
    with _lock:
        if _cache is None or refresh:
            try:
                _cache = _scan()
            except Exception:  # nie abstürzen – dann eben „nichts installiert“
                _cache = []
            idx: dict[str, set[str]] = {}
            fam: dict[str, list[dict]] = {}
            for rec in _cache:
                for name in [rec["family"], rec["legacy_family"], rec["full"], *rec["postscript"]]:
                    if name:
                        idx.setdefault(_norm(name), set()).add(rec["family"])
                fam.setdefault(_norm(rec["family"]), []).append(rec)
                if _norm(rec["legacy_family"]) != _norm(rec["family"]):
                    fam.setdefault(_norm(rec["legacy_family"]), []).append(rec)
            _index, _fam_index = idx, fam
        return _cache


def installed_families(refresh: bool = False) -> list[str]:
    return sorted({r["family"] for r in installed_fonts(refresh)}, key=str.casefold)


def _family_lookup(name: str) -> str | None:
    """Installierte Familie zu Familien-, PostScript- oder Vollname (ohne Schnitt-Nachsilben), sonst None."""
    installed_fonts()
    assert _index is not None
    for cand in (name, strip_style(name)):
        key = _norm(cand)
        if key and key in _index:
            fams = _index[key]
            # Familie bevorzugt, deren Name selbst passt
            for f in sorted(fams):
                if _norm(f) == key:
                    return f
            return sorted(fams)[0]
    return None


def is_installed(name: str) -> bool:
    """Familienname oder PostScript-Name; Groß-/Kleinschreibung, Leerzeichen, Bindestriche und Schnittnamen egal."""
    if not str(name or "").strip():
        return True  # nichts angegeben = nichts zu ersetzen
    return _family_lookup(name) is not None


# ----------------------------------------------------------------------------- Zuordnung

# Bekannte Schriften -> (Klasse, Ersatzkandidaten in Reihenfolge). Erster installierter gewinnt.
_SANS_BASE = ["Segoe UI", "Helvetica Neue", "Arial"]
_TABLE: dict[str, tuple[str, list[str]]] = {
    "Montserrat": ("sans", ["Avenir Next", "Century Gothic", "Verdana", "Arial"]),
    "Open Sans": ("sans", ["Segoe UI", "Helvetica Neue", "Arial"]),
    "Roboto": ("sans", _SANS_BASE),
    "Lato": ("sans", ["Segoe UI", "Helvetica Neue", "Arial"]),
    "Raleway": ("sans", ["Century Gothic", "Avenir Next", "Segoe UI", "Arial"]),
    "Poppins": ("sans", ["Century Gothic", "Avenir Next", "Segoe UI", "Arial"]),
    "Source Sans Pro": ("sans", ["Segoe UI", "Helvetica Neue", "Arial"]),
    "Source Sans 3": ("sans", ["Segoe UI", "Helvetica Neue", "Arial"]),
    "Nunito": ("sans", ["Verdana", "Segoe UI", "Avenir Next", "Arial"]),
    "Nunito Sans": ("sans", ["Segoe UI", "Avenir Next", "Arial"]),
    "Inter": ("sans", _SANS_BASE),
    "PT Sans": ("sans", ["Segoe UI", "Helvetica Neue", "Arial"]),
    "Ubuntu": ("sans", ["Segoe UI", "Helvetica Neue", "Arial"]),
    "Work Sans": ("sans", ["Segoe UI", "Helvetica Neue", "Arial"]),
    "Fira Sans": ("sans", ["Segoe UI", "Helvetica Neue", "Arial"]),
    "Noto Sans": ("sans", _SANS_BASE),
    "Oswald": ("sans", ["Arial Narrow", "Impact", "Helvetica Neue Condensed Bold", "Arial"]),
    "Bebas Neue": ("display", ["Impact", "Arial Narrow", "Helvetica Neue Condensed Bold", "Arial Black", "Arial"]),
    "Anton": ("display", ["Impact", "Arial Narrow", "Arial Black", "Arial"]),
    "Playfair Display": ("serif", ["Georgia", "Times New Roman"]),
    "Merriweather": ("serif", ["Georgia", "Times New Roman"]),
    "Lora": ("serif", ["Georgia", "Times New Roman"]),
    "Cambria": ("serif", ["Caladea", "Georgia", "Times New Roman"]),
    "Garamond": ("serif", ["Georgia", "Times New Roman"]),
    "Palatino": ("serif", ["Palatino Linotype", "Book Antiqua", "Georgia", "Times New Roman"]),
    # metrisch kompatible Ersatzschriften zuerst (gleiche Zeichenbreiten -> gleicher Umbruch)
    "Calibri": ("sans", ["Carlito", "Segoe UI", "Helvetica Neue", "Arial"]),
    "Calibri Light": ("sans", ["Carlito", "Segoe UI Light", "Segoe UI", "Arial"]),
    "Arial": ("sans", ["Arimo", "Liberation Sans", "Helvetica Neue", "Helvetica"]),
    "Arial Narrow": ("condensed", ["Liberation Sans Narrow", "Arimo", "Roboto Condensed"]),
    "Times New Roman": ("serif", ["Tinos", "Liberation Serif", "Times", "Georgia"]),
    "Courier New": ("mono", ["Cousine", "Liberation Mono", "Courier"]),
    "Georgia": ("serif", ["Gelasio", "Times New Roman", "Liberation Serif"]),
    "Aptos": ("sans", ["Segoe UI", "Carlito", "Helvetica Neue", "Arial"]),
    "Aptos Display": ("sans", ["Segoe UI", "Carlito", "Helvetica Neue", "Arial"]),
    "Aptos Black": ("sans", ["Segoe UI Black", "Arial Black", "Helvetica Neue", "Arial"]),
    "Akzidenz Grotesk": ("sans", ["Helvetica Neue", "Helvetica", "Arial", "Arimo", "Liberation Sans"]),
    "AkzidenzGrotesk": ("sans", ["Helvetica Neue", "Helvetica", "Arial", "Arimo", "Liberation Sans"]),
    "Akzidenz-Grotesk BQ": ("sans", ["Helvetica Neue", "Helvetica", "Arial", "Arimo", "Liberation Sans"]),
    "Rockwell": ("slab", ["Rockwell Nova", "Roboto Slab", "Zilla Slab", "Arvo", "Courier New"]),
    "Rockwell Nova": ("slab", ["Rockwell", "Roboto Slab", "Zilla Slab", "Arvo"]),
    "Roboto Slab": ("slab", ["Rockwell", "Zilla Slab", "Arvo"]),
    "Museo Slab": ("slab", ["Rockwell", "Roboto Slab", "Zilla Slab", "Arvo"]),
    "Roboto Condensed": ("condensed", ["Arial Narrow", "Liberation Sans Narrow"]),
    "Candara": ("sans", ["Segoe UI", "Helvetica Neue", "Arial"]),
    "Corbel": ("sans", ["Segoe UI", "Helvetica Neue", "Arial"]),
    "Avenir": ("sans", ["Century Gothic", "Segoe UI", "Arial"]),
    "Avenir Next": ("sans", ["Century Gothic", "Segoe UI", "Arial"]),
    "Helvetica": ("sans", ["Arial"]),
    "Helvetica Neue": ("sans", ["Arial"]),
    "Gill Sans": ("sans", ["Gill Sans MT", "Calibri", "Arial"]),
    "Futura": ("sans", ["Century Gothic", "Avenir Next", "Arial"]),
    "Segoe UI": ("sans", ["Helvetica Neue", "Arial"]),
    "SF Pro": ("sans", ["Segoe UI", "Helvetica Neue", "Arial"]),
    "San Francisco": ("sans", ["Segoe UI", "Helvetica Neue", "Arial"]),
    "Courier": ("mono", ["Courier New", "Menlo", "Consolas"]),
    "Source Code Pro": ("mono", ["Consolas", "Menlo", "Courier New"]),
    "Fira Code": ("mono", ["Consolas", "Menlo", "Courier New"]),
    "Roboto Mono": ("mono", ["Consolas", "Menlo", "Courier New"]),
    "Dancing Script": ("script", ["Segoe Script", "Brush Script MT", "Snell Roundhand", "Georgia"]),
    "Pacifico": ("script", ["Segoe Script", "Brush Script MT", "Snell Roundhand", "Georgia"]),
    "Lobster": ("script", ["Segoe Script", "Brush Script MT", "Snell Roundhand", "Georgia"]),
    "Great Vibes": ("script", ["Segoe Script", "Brush Script MT", "Snell Roundhand", "Georgia"]),
    "Amatic SC": ("script", ["Segoe Print", "Bradley Hand", "Segoe Script", "Georgia"]),
    "Caveat": ("script", ["Segoe Print", "Bradley Hand", "Segoe Script", "Georgia"]),
}
_TABLE_NORM = {_norm(k): v for k, v in _TABLE.items()}

# Paare mit denselben Zeichenbreiten: Umbruch und Aussehen bleiben (praktisch) gleich
_SAME_METRICS = {_norm(k): {_norm(x) for x in v} for k, v in {
    "Calibri": ["Carlito"], "Cambria": ["Caladea"], "Georgia": ["Gelasio"],
    "Arial": ["Arimo", "Liberation Sans", "Helvetica"], "Helvetica": ["Arial", "Arimo", "Liberation Sans"],
    "Arial Narrow": ["Liberation Sans Narrow"], "Times New Roman": ["Tinos", "Liberation Serif", "Times"],
    "Courier New": ["Cousine", "Liberation Mono", "Courier"]}.items()}


def same_metrics(missing: str, replacement: str) -> bool:
    return _norm(replacement) in _SAME_METRICS.get(norm_family(missing), ())


_CLASS_DEFAULTS = {
    "sans": ["Arial", "Helvetica Neue", "Segoe UI", "Helvetica", "Liberation Sans", "DejaVu Sans", "Noto Sans"],
    "serif": ["Georgia", "Times New Roman", "Times", "Liberation Serif", "DejaVu Serif", "Noto Serif"],
    "mono": ["Courier New", "Menlo", "Consolas", "Courier", "Liberation Mono", "DejaVu Sans Mono"],
    "script": ["Segoe Script", "Brush Script MT", "Snell Roundhand", "Georgia", "Times New Roman"],
    "display": ["Impact", "Arial Black", "Helvetica Neue", "Arial"],
    "slab": ["Rockwell", "Rockwell Nova", "Roboto Slab", "Zilla Slab", "Arvo", "Courier New", "Georgia"],
    "condensed": ["Arial Narrow", "Liberation Sans Narrow", "Roboto Condensed", "Bahnschrift Condensed",
                  "Helvetica Neue Condensed Bold", "Arial"],
}
_CLASS_LABEL = {"sans": "serifenlos", "serif": "Serifen", "mono": "Festbreite", "script": "Schreibschrift",
                "display": "Display", "slab": "Slab-Serif",
                "condensed": "schmal"}


_SLAB_HINT = re.compile(r"slab|rockwell|museo slab|arvo|clarendon|egyptienne|memphis|serifa|courier", re.I)
_COND_HINT = re.compile(r"condensed|narrow|compressed|cond\b|schmal", re.I)


def _guess_category(name: str) -> str:
    """Schriftklasse einer unbekannten Schrift aus dem Namen."""
    if _COND_HINT.search(name):
        return "condensed"
    if _SLAB_HINT.search(name) and not re.search(r"courier", name, re.I):
        return "slab"
    if re.search(r"mono|code\b|courier|consolas", name, re.I):
        return "mono"
    if _SCRIPT_HINT.search(name):
        return "script"
    if _DISPLAY_HINT.search(name):
        return "display"
    if re.search(r"sans|gothic|grotesk", name, re.I):
        return "sans"
    if _SERIF_HINT.search(name):
        return "serif"
    return "sans"


def _first_installed(cands: list[str]) -> str | None:
    for c in cands:
        fam = _family_lookup(c)
        if fam:
            return fam
    return None


def best_replacement(name: str, installed: list[dict] | None = None, overrides: dict | None = None) -> tuple[str, str]:
    """Ersatzschrift für eine fehlende Schrift -> (Familienname, Grund). `installed`: Ergebnis von installed_fonts()."""
    return _best_replacement_for(name, installed_fonts() if installed is None else installed, overrides)


def _best_replacement_for(name: str, installed: list[dict], overrides: dict | None) -> tuple[str, str]:
    fams = {_norm(r["family"]): r["family"] for r in installed}
    fams.update({_norm(r["legacy_family"]): r["family"] for r in installed})

    def have(n: str) -> str | None:
        return fams.get(_norm(n))

    fam_name = strip_style(name) or name
    ov = {_norm(k): v for k, v in {**load_overrides(), **(overrides or {})}.items()}
    for key in (_norm(fam_name), _norm(name)):
        for cand in ([ov[key]] if isinstance(ov.get(key), str) else ov.get(key) or []):
            if have(cand):
                return have(cand), "Ersatz aus den Einstellungen"
    entry = _TABLE_NORM.get(_norm(fam_name)) or _TABLE_NORM.get(_norm(name))
    if entry:
        for c in entry[1]:
            if have(c):
                return have(c), "ähnliche Schrift (bekannte Zuordnung)"
    cat = entry[0] if entry else _guess_category(fam_name)
    for c in _CLASS_DEFAULTS.get(cat, _CLASS_DEFAULTS["sans"]):
        if have(c):
            return have(c), f"gleiche Schriftart-Klasse ({_CLASS_LABEL[cat]})"
    # irgendeine installierte Schrift der Klasse
    if cat == "slab":
        same = sorted({r["family"] for r in installed if _SLAB_HINT.search(r["family"])}, key=str.casefold)
    elif cat == "condensed":
        same = sorted({r["family"] for r in installed if _COND_HINT.search(r["family"])}, key=str.casefold)
    else:
        same = []
    same = same or sorted({r["family"] for r in installed
                           if r["category"] == {"slab": "serif", "condensed": "sans"}.get(cat, cat)}, key=str.casefold)
    if same:
        return same[0], f"gleiche Schriftart-Klasse ({_CLASS_LABEL[cat]})"
    for c in ("Arial", "Helvetica", "Helvetica Neue"):
        if have(c):
            return have(c), "Standard"
    return "Arial", "Standard"


def replacement_postscript(missing: str, family: str, installed: list[dict] | None = None) -> str:
    """PostScript-Name der Ersatzfamilie zum Schnitt (fett/kursiv, Gewicht) der fehlenden Schrift."""
    installed = installed_fonts() if installed is None else installed
    weight, italic = _style_of(missing)
    faces = [r for r in installed if _norm(r["family"]) == _norm(family) and r["postscript"]]
    if not faces:
        return family
    # Gewicht und Kursiv möglichst genau treffen; Normalfall (400) = Regular
    best = min(faces, key=lambda r: (abs(r["weight"] - weight) + (0 if r["italic"] == italic else 1000), r["style"]))
    return best["postscript"][0]


class _Resolver:
    """Merkt sich je fehlende Schrift die Ersatzschrift (eine Suche je Name und Lauf)."""

    def __init__(self, mapping: dict | None = None):
        self.installed = installed_fonts()
        self.overrides = {**load_overrides(), **(mapping or {})}
        self._cache: dict[str, tuple[str, str] | None] = {}

    def prefer(self, name: str, family: str, reason: str) -> None:
        """Bessere Ersatzschrift für eine fehlende vormerken; eigene Zuordnungen und bekannte Entsprechungen gewinnen."""
        fam = self.family_key(name)
        if _norm(fam) in _TABLE_NORM or {_norm(fam), _norm(name)} & {_norm(k) for k in self.overrides}:
            return
        self._cache[_norm(fam)] = family, reason

    def family_key(self, name: str) -> str:
        return strip_style(name) or name

    def lookup(self, name: str) -> tuple[str, str, str] | None:
        """-> (Anzeigename der fehlenden Familie, Ersatzfamilie, Grund) oder None, wenn installiert/leer."""
        if not str(name or "").strip() or is_installed(name):
            return None
        fam = self.family_key(name)
        key = _norm(fam)
        if key not in self._cache:
            self._cache[key] = best_replacement(fam, self.installed, self.overrides)
        rep, reason = self._cache[key]
        return fam, rep, reason

    def ps(self, name: str, rep: str) -> str:
        return replacement_postscript(name, rep, self.installed)


class _Usage:
    """Zählt die verwendeten Schriften (installiert oder nicht) und deren Ersatz."""

    def __init__(self, resolver: _Resolver):
        self.r = resolver
        self.items: dict[str, dict] = {}

    def add(self, name: str, n: int = 1) -> tuple[str, str, str] | None:
        res = self.r.lookup(name)
        fam = res[0] if res else (strip_style(name) or name)
        it = self.items.setdefault(_norm(fam), {"name": fam, "installed": res is None,
                                                "replacement": res[1] if res else "",
                                                "reason": res[2] if res else "", "count": 0})
        it["count"] += n
        return res


# ----------------------------------------------------------------------------- .pro

_TEXT = "rv.data.Graphics.Text"
_FONT = "rv.data.Graphics.Text.Attributes.Font"
_FONT_ENTRY = re.compile(r"(\\f\d+(?:\\[a-z]+-?\d*)*) ([^;{}\\]+);")


def _fonttbl_spans(rtf: str):
    """(Anfang, Ende) des Inhalts jeder {\\fonttbl …}-Gruppe (mit Klammerzählung)."""
    pos = 0
    while True:
        i = rtf.find("{\\fonttbl", pos)
        if i < 0:
            return
        depth, j = 0, i
        while j < len(rtf):
            c = rtf[j]
            if c == "\\":
                j += 2
                continue
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        yield i + len("{\\fonttbl"), j
        pos = j + 1


def _fix_rtf(rtf: str, use: _Usage, apply: bool) -> str:
    spans = list(_fonttbl_spans(rtf))
    if not spans:
        return rtf
    out, last = [], 0
    for a, b in spans:
        out.append(rtf[last:a])
        seg = rtf[a:b]

        def sub(m):
            name = m.group(2).strip()
            res = use.add(name)
            if res and apply:
                return f"{m.group(1)} {use.r.ps(name, res[1])};"
            return m.group(0)

        out.append(_FONT_ENTRY.sub(sub, seg))
        last = b
    out.append(rtf[last:])
    return "".join(out)


def _walk(msg, use: _Usage, apply: bool) -> bool:
    """Geht durch alle Unternachrichten, ersetzt Schriften (apply) bzw. zählt sie. -> geändert?"""
    changed = False
    full = msg.DESCRIPTOR.full_name
    if full == _FONT:
        fam, nm = msg.family, msg.name
        # Familie vor PostScript-Name prüfen: ist eine der beiden installiert, bleibt die Schrift
        probe = fam if fam and (is_installed(fam) or not nm or not is_installed(nm)) else nm
        res = use.add(probe or fam or nm)
        if res and apply:
            if fam:
                msg.family = res[1]
            msg.name = use.r.ps(nm or fam, res[1])
            changed = True
        return changed
    if full == _TEXT and msg.rtf_data:
        old = msg.rtf_data.decode("latin-1", errors="replace")
        new = _fix_rtf(old, use, apply)
        if apply and new != old:
            msg.rtf_data = new.encode("latin-1", errors="replace")
            changed = True
    for fd, val in msg.ListFields():
        if fd.message_type is None or fd.message_type.GetOptions().map_entry:
            continue
        for sub in ([val] if hasattr(val, "DESCRIPTOR") else val):
            if _walk(sub, use, apply):
                changed = True
    return changed


def _parse_pres(data: bytes):
    import songbridge.propresenter  # noqa: F401  (pb2-Module in den Suchpfad)
    from songbridge.propresenter import proto  # noqa: F401
    import presentation_pb2
    pres = presentation_pb2.Presentation()
    pres.ParseFromString(data)
    return pres


def _report(use: _Usage) -> list[dict]:
    return [{"from": i["name"], "to": i["replacement"], "reason": i["reason"], "count": i["count"]}
            for i in use.items.values() if not i["installed"]]


def fix_pro_bytes(data: bytes, mapping: dict | None = None) -> tuple[bytes, list[dict]]:
    """ProPresenter-7-Präsentation: fehlende Schriften ersetzen -> (Bytes, [{from, to, reason, count}])."""
    try:
        pres = _parse_pres(data)
    except Exception:
        return data, []
    use = _Usage(_Resolver(mapping))
    try:
        changed = _walk(pres, use, True)
    except Exception:
        return data, []
    if not changed:
        return data, []
    return pres.SerializeToString(), _report(use)


# ----------------------------------------------------------------------------- .pptx

_PPTX_PARTS = re.compile(r"^ppt/(slides|slideLayouts|slideMasters|notesSlides|notesMasters|handoutMasters|theme)/[^/]+\.xml$")
_TYPEFACE = re.compile(r'(<a:(?:latin|ea|cs|sym)\b[^>]*?\btypeface=")([^"]*)(")')


def fix_pptx(path_in, path_out, mapping: dict | None = None) -> list[dict]:
    """PowerPoint-Datei mit ersetzten Schriften neu schreiben; alle anderen Teile unverändert. -> [{from, to, …}]"""
    use = _Usage(_Resolver(mapping))
    with zipfile.ZipFile(path_in) as zin, zipfile.ZipFile(path_out, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if _PPTX_PARTS.match(info.filename):
                try:
                    text = data.decode("utf-8")
                except UnicodeDecodeError:
                    text = None
                if text is not None:
                    def sub(m):
                        face = html.unescape(m.group(2))
                        if not face.strip() or face.startswith("+"):
                            return m.group(0)
                        res = use.add(face)
                        if not res:
                            return m.group(0)
                        return m.group(1) + html.escape(res[1], quote=True) + m.group(3)

                    new = _TYPEFACE.sub(sub, text)
                    if new != text:
                        data = new.encode("utf-8")
            zout.writestr(info, data)
    return _report(use)


# ----------------------------------------------------------------------------- Schriftdateien


def font_file(family: str, weight: int = 400, italic: bool = False) -> tuple[str, int] | None:
    """(Pfad, Index in .ttc) der installierten Schriftdatei, die Familie, Gewicht und Kursiv am besten trifft."""
    fam = _family_lookup(family)
    if not fam:
        return None
    assert _fam_index is not None
    faces = [r for r in _fam_index.get(_norm(fam), []) if r.get("file")]
    if not faces:
        return None
    best = min(faces, key=lambda r: (abs(r["weight"] - weight) + (0 if r["italic"] == italic else 1000), r["style"]))
    return best["file"], int(best.get("index", 0))


def exact_face(name: str, bold: bool = False, italic: bool = False) -> str | None:
    """Name eines wirklich installierten Schnitts, der dem gewünschten am nächsten kommt; None, wenn die Familie fehlt.

    ProPresenter sucht den genauen Namen: Ist von „Barlow Condensed Medium“ nur der fette Schnitt installiert, meldet
    es eine fehlende Schrift, obwohl die Familie da ist."""
    fam = _family_lookup(name)
    if not fam:
        return None
    assert _index is not None and _fam_index is not None
    if _norm(name) in _index:
        return name
    want = max(_style_of(name)[0], 700 if bold else 0)
    face = min(_fam_index[_norm(fam)], key=lambda r: (abs(r["weight"] - want) + (0 if r["italic"] == italic else 1000)))
    return fam if face["weight"] == 400 or not face["full"] else face["full"]


# ----------------------------------------------------------------------------- Installieren

_NEEDED_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789ÄÖÜäöüß.,:;!?-()"


def _table(data: bytes, tag: str) -> bytes:
    off, ln = _read_tables(io.BytesIO(data), 0).get(tag, (0, 0))
    return data[off:off + ln]


def _characters(data: bytes) -> set[int]:
    """Zeichen, die eine Schriftdatei wirklich enthält (cmap-Formate 4 und 12)."""
    cmap = _table(data, "cmap")
    out: set[int] = set()
    for i in range(struct.unpack_from(">H", cmap, 2)[0]):
        platform, _enc, off = struct.unpack_from(">HHI", cmap, 4 + 8 * i)
        fmt = struct.unpack_from(">H", cmap, off)[0]
        if platform not in (0, 3):
            continue
        if fmt == 12:
            for g in range(min(struct.unpack_from(">I", cmap, off + 12)[0], 10_000)):
                first, last, glyph = struct.unpack_from(">III", cmap, off + 16 + 12 * g)
                out.update(c for c in range(first, min(last, 0xFFFF) + 1) if glyph + c - first)
        elif fmt == 4:
            n = struct.unpack_from(">H", cmap, off + 6)[0] // 2
            ends, starts = off + 14, off + 16 + 2 * n
            for s in range(n):
                end, start = (struct.unpack_from(">H", cmap, p + 2 * s)[0] for p in (ends, starts))
                delta = struct.unpack_from(">H", cmap, starts + 2 * n + 2 * s)[0]
                pos = starts + 4 * n + 2 * s
                rng = struct.unpack_from(">H", cmap, pos)[0]
                for c in range(start, min(end, 0xFFFE) + 1):
                    glyph = c
                    if rng:
                        glyph = struct.unpack_from(">H", cmap, pos + rng + 2 * (c - start))[0]
                        if not glyph:
                            continue
                    if (glyph + delta) & 0xFFFF:
                        out.add(c)
    return out


def installable(data: bytes) -> dict | None:
    """Angaben zu einer Schriftdatei, wenn man sie sinnvoll installieren kann, sonst None: Der Hersteller erlaubt es
    (OS/2 fsType „installable“) und sie ist vollständig – viele Programme betten nur die benutzten Zeichen ein."""
    try:
        rec = _parse_font(io.BytesIO(data), 0)
        os2 = _table(data, "OS/2")
        if not rec or len(os2) < 10 or struct.unpack_from(">H", os2, 8)[0] & 0x000F:
            return None
        return rec if {ord(c) for c in _NEEDED_CHARS} <= _characters(data) else None
    except (struct.error, ValueError):
        return None


def user_font_dir() -> Path:
    """Schriftordner des angemeldeten Benutzers (kein Administrator nötig)."""
    home = Path.home()
    if sys.platform == "darwin":
        return home / "Library" / "Fonts"
    if sys.platform.startswith("win"):
        return Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local") / "Microsoft" / "Windows" / "Fonts"
    return home / ".local" / "share" / "fonts"


def install(data: bytes) -> str:
    """Schrift für den angemeldeten Benutzer installieren. -> Familienname. ValueError, wenn nicht erlaubt/unvollständig,
    OSError, wenn das Schreiben scheitert. Vorhandene Dateien werden nie überschrieben."""
    rec = installable(data)
    if rec is None:
        raise ValueError("Schrift nicht installierbar")
    base = re.sub(r"[^A-Za-z0-9_-]+", "", (rec["postscript"] or [rec["full"] or rec["family"]])[0]) or "Schrift"
    ext = ".otf" if data[:4] == b"OTTO" else ".ttf"
    folder = user_font_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path, n = folder / (base + ext), 2
    while path.exists() and path.read_bytes() != data:
        path, n = folder / f"{base}-{n}{ext}", n + 1
    if not path.exists():
        path.write_bytes(data)
    if sys.platform.startswith("win"):
        _register_windows(path, rec, ext)
    installed_fonts(refresh=True)
    return rec["family"]


def _register_windows(path: Path, rec: dict, ext: str) -> None:
    """Windows kennt Benutzerschriften erst nach einem Eintrag in der Registry; laufende Programme werden informiert."""
    import ctypes
    import winreg
    kind = "OpenType" if ext == ".otf" else "TrueType"
    title = rec["full"] or f"{rec['family']} {rec['style']}"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows NT\CurrentVersion\Fonts") as key:
        winreg.SetValueEx(key, f"{title} ({kind})", 0, winreg.REG_SZ, str(path))
    ctypes.windll.gdi32.AddFontResourceW(str(path))
    # WM_FONTCHANGE an alle Fenster, höchstens 1 s je Fenster warten
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001D, 0, 0, 0x0002, 1000, None)


# ------------------------------------------------------------------ Schriften nur für einen Augenblick


_STYLES = {"regular": "Regular", "bold": "Bold", "italic": "Italic", "boldItalic": "Bold Italic"}


def renamed(data: bytes, family: str, style: str = "regular") -> bytes:
    """Schriftdatei unter dem Namen, den die Präsentation benutzt: „Kelpt Bold“ steckt in der Datei als Familie „Kelpt“,
    Schnitt „Bold“, und würde sonst nicht gefunden. Nur für temporary(), nicht zum Installieren."""
    sub = _STYLES[style]
    full = family if style == "regular" else f"{family} {sub}"
    post = re.sub(r"[^A-Za-z0-9-]+", "", full.replace(" ", "-")) or "Schrift"
    names = {1: family, 2: sub, 3: f"SongBridge {full}", 4: full, 6: post}
    records, strings = b"", b""
    for platform, enc, lang, codec in ((1, 0, 0, _MAC_ROMAN), (3, 1, 0x409, "utf-16-be")):
        for nid, text in names.items():
            raw = text.encode(codec, "replace")
            records += struct.pack(">HHHHHH", platform, enc, lang, nid, len(raw), len(strings))
            strings += raw
    count = len(records) // 12
    tables = {tag: data[off:off + ln] for tag, (off, ln) in _read_tables(io.BytesIO(data), 0).items()}
    tables["name"] = struct.pack(">HHH", 0, count, 6 + len(records)) + records + strings
    tables.pop("DSIG", None)          # Signatur gilt für die geänderte Datei nicht mehr
    if "head" in tables:
        tables["head"] = tables["head"][:8] + bytes(4) + tables["head"][12:]

    def checksum(raw: bytes) -> int:
        raw += bytes(-len(raw) % 4)
        return sum(struct.unpack(f">{len(raw) // 4}I", raw)) & 0xFFFFFFFF

    n = len(tables)
    power = n.bit_length() - 1
    directory = data[:4] + struct.pack(">HHHH", n, 16 << power, power, 16 * n - (16 << power))
    body, pos, head_at = b"", 12 + 16 * n, None
    for tag, raw in sorted(tables.items()):
        if tag == "head":
            head_at = pos + len(body)
        directory += struct.pack(">4sIII", tag.encode("latin-1"), checksum(raw), pos + len(body), len(raw))
        body += raw + bytes(-len(raw) % 4)
    out = directory + body
    if head_at is not None:
        out = out[:head_at + 8] + struct.pack(">I", (0xB1B0AFBA - checksum(out)) & 0xFFFFFFFF) + out[head_at + 12:]
    return out


@contextmanager
def temporary(files: list[bytes]):
    """Schriften nur für die Dauer des Blocks bereitstellen, ohne sie zu installieren. Liefert die Umgebungsvariablen
    für Programme, die sie benutzen sollen. Windows und macOS melden sie dazu bis zum Ende des Blocks an."""
    env = dict(os.environ)
    if not files:
        yield env
        return
    with tempfile.TemporaryDirectory(prefix="sb-schriften-", ignore_cleanup_errors=True) as tmp:
        paths_ = []
        for n, data in enumerate(files):
            path = Path(tmp) / f"{n}{'.otf' if data[:4] == b'OTTO' else '.ttf'}"
            path.write_bytes(data)
            paths_.append(path)
        done = []
        try:
            if sys.platform.startswith("win"):
                import ctypes
                done = [f for f in paths_ if ctypes.windll.gdi32.AddFontResourceW(str(f))]
            elif sys.platform == "darwin":
                done = [f for f in paths_ if _mac_session_font(f, True)]
            else:
                base = os.environ.get("FONTCONFIG_FILE") or "/etc/fonts/fonts.conf"
                conf = Path(tmp) / "fonts.conf"
                conf.write_text(f'<?xml version="1.0"?><fontconfig><include ignore_missing="yes">{escape(base)}</include>'
                                f"<dir>{escape(tmp)}</dir></fontconfig>", encoding="utf-8")
                env["FONTCONFIG_FILE"] = str(conf)
            yield env
        finally:
            for f in done:
                if sys.platform.startswith("win"):
                    ctypes.windll.gdi32.RemoveFontResourceW(str(f))
                else:
                    _mac_session_font(f, False)


def _mac_session_font(path: Path, on: bool) -> bool:
    """Schrift über CoreText für die laufende Sitzung an- oder abmelden (alle Programme sehen sie, nichts bleibt)."""
    import ctypes
    try:
        cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        ct = ctypes.CDLL("/System/Library/Frameworks/CoreText.framework/CoreText")
    except OSError:
        return False
    cf.CFURLCreateFromFileSystemRepresentation.restype = ctypes.c_void_p
    cf.CFURLCreateFromFileSystemRepresentation.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_bool]
    cf.CFRelease.argtypes = [ctypes.c_void_p]
    call = ct.CTFontManagerRegisterFontsForURL if on else ct.CTFontManagerUnregisterFontsForURL
    call.restype, call.argtypes = ctypes.c_bool, [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
    raw = os.fsencode(path)
    url = cf.CFURLCreateFromFileSystemRepresentation(None, raw, len(raw), False)
    if not url:
        return False
    try:
        return bool(call(url, 3, None))          # 3 = kCTFontManagerScopeSession
    finally:
        cf.CFRelease(url)
