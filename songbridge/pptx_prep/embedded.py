"""In der PowerPoint eingebettete Schriften lesen, um zu wissen, wie breit der Text im Original war.

Fehlt eine Schrift auf diesem Computer, zeigen ihre Zeichenbreiten trotzdem, wo das Original umbricht und welche
installierte Schrift ihr am nächsten kommt. Lesbar sind unkomprimierte Einbettungen (Canva, Google Präsentationen).
Komprimierte (MicroType Express, von PowerPoint selbst) werden übergangen.
"""

from __future__ import annotations

import io
import struct

from PIL import ImageFont

from songbridge import fonts

from .ooxml import Package, find, findall, q

_SFNT = (b"\x00\x01\x00\x00", b"OTTO", b"true")
_COMPRESSED, _XOR = 0x4, 0x10000000
_MEASURE = 100

# Auswahl für „gleich breit“: gut lesbare Schriften, die es auf vielen Rechnern gibt
_CANDIDATES = ["Arial", "Segoe UI", "Helvetica Neue", "Calibri", "Carlito", "Verdana", "Tahoma", "Trebuchet MS",
               "Century Gothic", "Arial Narrow", "Liberation Sans Narrow", "Bahnschrift", "Bahnschrift Condensed",
               "Barlow Condensed", "Roboto Condensed", "Franklin Gothic Medium Cond", "Avenir Next Condensed",
               "Liberation Sans", "Impact"]


def sfnt_bytes(data: bytes) -> bytes | None:
    """.fntdata (EOT oder reine Schriftdatei) -> TrueType/OpenType-Daten; None, wenn nicht lesbar."""
    if data[:4] in _SFNT:
        return data
    if len(data) < 82 or struct.unpack("<H", data[34:36])[0] != 0x504C:
        return None
    size, flags = struct.unpack("<I", data[4:8])[0], struct.unpack("<I", data[12:16])[0]
    if flags & _COMPRESSED or not 0 < size < len(data):
        return None
    raw = data[-size:]
    if flags & _XOR:
        raw = bytes(b ^ 0x50 for b in raw)
    return raw if raw[:4] in _SFNT else None


class EmbeddedFonts:
    def __init__(self, pkg: Package):
        self._faces: dict[str, dict[str, object]] = {}
        self._files: dict[str, list[bytes]] = {}       # Familie -> lesbare Schriftdateien
        self.typefaces: set[str] = set()               # alle eingebetteten Namen, auch nicht lesbare
        self._by_name: dict[str, dict[str, bytes]] = {}   # Name in der Präsentation -> Schnitt -> Schriftdatei
        for ef in findall(pkg.xml(pkg.presentation), "p:embeddedFontLst/p:embeddedFont"):
            name = find(ef, "p:font")
            if name is None:
                continue
            typeface = name.get("typeface", "")
            self.typefaces.add(typeface)
            faces = {}
            for style in ("regular", "bold", "italic", "boldItalic"):
                ref = find(ef, f"p:{style}")
                part = pkg.target(pkg.presentation, ref.get(q("r:id"))) if ref is not None else None
                raw = sfnt_bytes(pkg.parts[part]) if part in pkg.parts else None
                if raw:
                    self._by_name.setdefault(typeface, {})[style] = raw
                    self._files.setdefault(fonts.norm_family(name.get("typeface", "")), []).append(raw)
                    try:
                        faces[style] = ImageFont.truetype(io.BytesIO(raw), _MEASURE)
                    except OSError:
                        continue
            if faces:
                self._faces[fonts._norm(name.get("typeface", ""))] = faces

    def installable(self, family: str) -> list[bytes]:
        """Vollständige, zum Installieren freigegebene Schriftdateien dieser Familie."""
        key = fonts.norm_family(family)
        return [raw for raw in self._files.get(key, [])
                if (rec := fonts.installable(raw)) and fonts.norm_family(rec["family"]) == key]

    def readable(self, typeface: str) -> bool:
        return typeface in self._by_name

    def missing_files(self) -> list[bytes]:
        """Eingebettete Schriften, die auf diesem Computer fehlen, für fonts.temporary() passend benannt."""
        return [fonts.renamed(raw, typeface, style) for typeface, styles in self._by_name.items()
                if not fonts.is_installed(typeface) for style, raw in styles.items()]

    def width(self, text: str, typeface: str, size: float, bold=False, italic=False) -> float | None:
        """Breite in pt oder None, wenn die Schrift nicht (lesbar) eingebettet ist."""
        faces = self._faces.get(fonts._norm(typeface))
        if not faces:
            return None
        for style in ("boldItalic" if bold and italic else "bold" if bold else "italic" if italic else "regular",
                      "bold" if bold else "regular", "regular"):
            if style in faces:
                return faces[style].getlength(text.replace("\t", "    ")) * size / _MEASURE
        return None

    def similar(self, samples: list[tuple[str, str, bool, bool]], prefer: list[str], width) -> str | None:
        """Installierte Schrift, deren Zeichenbreiten am besten passen (höchstens 10 % daneben).

        samples: (Text, Schriftname, fett, kursiv) aus der Präsentation; prefer: dort schon benutzte, installierte
        Schriften, die bei ähnlicher Breite gewinnen, weil sie zum Design passen; width: Messfunktion."""
        want = [self.width(t, f, 100, b, i) for t, f, b, i in samples]
        if not want or None in want or not sum(want):
            return None
        best: tuple[float, str] | None = None
        for fam in dict.fromkeys([*prefer, *_CANDIDATES]):
            got = [width(t, fam, 100, b, i) for t, _f, b, i in samples]
            if None in got:
                continue
            off = sum(abs(g - w) for g, w in zip(got, want)) / sum(want)
            rank = off - (0.05 if fam in prefer else 0)
            if off <= 0.10 and (best is None or rank < best[0]):
                best = rank, fam
        return fonts._family_lookup(best[1]) if best else None
