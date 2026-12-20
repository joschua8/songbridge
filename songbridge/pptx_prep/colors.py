"""DrawingML-Farben in feste RGBA-Werte auflösen.

* schemeClr über die Farbzuordnung (clrMap von Master, clrMapOvr von Layout/Folie) und das Theme,
* sysClr über lastClr, prstClr über eine Tabelle, scrgbClr/hslClr umgerechnet,
* Farbmodifikatoren alpha, alphaMod, alphaOff, lumMod, lumOff, shade, tint, satMod, satOff, hueMod, hueOff,
  comp, inv, gray.
"""

from __future__ import annotations

import colorsys
from dataclasses import dataclass, field

from .ooxml import NS, SlideChain, find, local

RGBA = tuple[float, float, float, float]   # 0..1

_DEFAULT_MAP = {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2", "accent1": "accent1",
                "accent2": "accent2", "accent3": "accent3", "accent4": "accent4", "accent5": "accent5",
                "accent6": "accent6", "hlink": "hlink", "folHlink": "folHlink"}
_SYS = {"window": "FFFFFF", "windowText": "000000", "btnFace": "F0F0F0", "btnText": "000000",
        "highlight": "0078D7", "highlightText": "FFFFFF", "menu": "F0F0F0", "menuText": "000000",
        "grayText": "6D6D6D", "3dDkShadow": "696969", "3dLight": "E3E3E3"}
_PRESET = {"black": "000000", "white": "FFFFFF", "red": "FF0000", "green": "008000", "blue": "0000FF",
           "yellow": "FFFF00", "cyan": "00FFFF", "magenta": "FF00FF", "gray": "808080", "grey": "808080",
           "silver": "C0C0C0", "maroon": "800000", "navy": "000080", "olive": "808000", "purple": "800080",
           "teal": "008080", "orange": "FFA500", "lime": "00FF00", "dkGray": "A9A9A9", "ltGray": "D3D3D3",
           "darkGray": "A9A9A9", "lightGray": "D3D3D3", "brown": "A52A2A", "gold": "FFD700", "pink": "FFC0CB"}
COLOR_TAGS = {"srgbClr", "schemeClr", "sysClr", "prstClr", "scrgbClr", "hslClr"}


def hex_to_rgb(val: str) -> tuple[float, float, float]:
    val = (val or "000000").strip().lstrip("#")
    if len(val) != 6:
        val = "000000"
    return tuple(int(val[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


def rgb_to_hex(c) -> str:
    return "".join(f"{max(0, min(255, round(v * 255))):02X}" for v in c[:3])


@dataclass
class ColorContext:
    """Theme-Farben + aktive Farbzuordnung einer Folie."""
    theme: dict[str, str] = field(default_factory=dict)     # dk1, lt1, accent1 … -> RRGGBB
    clr_map: dict[str, str] = field(default_factory=lambda: dict(_DEFAULT_MAP))

    @classmethod
    def for_chain(cls, chain: SlideChain) -> "ColorContext":
        pkg = chain.pkg
        theme: dict[str, str] = {}
        if chain.theme:
            scheme = find(pkg.xml(chain.theme), "a:themeElements/a:clrScheme")
            for c in (scheme if scheme is not None else []):
                if not isinstance(c.tag, str) or not len(c):
                    continue
                col = c[0]
                if local(col) == "srgbClr":
                    theme[local(c)] = col.get("val", "000000")
                elif local(col) == "sysClr":
                    theme[local(c)] = col.get("lastClr") or _SYS.get(col.get("val", ""), "000000")
        cmap = dict(_DEFAULT_MAP)
        if chain.master:
            m = find(pkg.xml(chain.master), "p:clrMap")
            if m is not None:
                cmap.update(m.attrib)
        # speziellste Überschreibung gewinnt: Folie vor Layout
        for part in (chain.layout, chain.slide):
            if not part:
                continue
            ovr = find(pkg.xml(part), "p:clrMapOvr/a:overrideClrMapping")
            if ovr is not None:
                cmap = dict(_DEFAULT_MAP)
                cmap.update(ovr.attrib)
        return cls(theme, cmap)

    def scheme(self, name: str) -> str:
        """Schemafarbe (bg1, tx1, accent1, dk1 …) -> RRGGBB."""
        name = self.clr_map.get(name, name)
        return self.theme.get(name, {"lt1": "FFFFFF", "dk1": "000000", "lt2": "E7E6E6", "dk2": "44546A",
                                     "accent1": "4472C4"}.get(name, "000000"))

    def resolve(self, el, ph_color: RGBA | None = None) -> RGBA | None:
        """Farbelement (srgbClr …) oder ein Element, das eines enthält (solidFill, gs …) -> RGBA."""
        if el is None:
            return None
        if local(el) not in COLOR_TAGS:
            el = next((c for c in el if local(c) in COLOR_TAGS), None)
            if el is None:
                return None
        kind = local(el)
        if kind == "srgbClr":
            rgb = hex_to_rgb(el.get("val"))
        elif kind == "schemeClr":
            val = el.get("val", "tx1")
            if val == "phClr":
                if ph_color is None:
                    rgb = (0.0, 0.0, 0.0)
                else:
                    return _apply_mods(ph_color, el)
            else:
                rgb = hex_to_rgb(self.scheme(val))
        elif kind == "sysClr":
            rgb = hex_to_rgb(el.get("lastClr") or _SYS.get(el.get("val", ""), "000000"))
        elif kind == "prstClr":
            rgb = hex_to_rgb(_PRESET.get(el.get("val", ""), "000000"))
        elif kind == "scrgbClr":
            rgb = tuple(_lin_to_srgb(int(el.get(k, "0")) / 100000) for k in ("r", "g", "b"))
        elif kind == "hslClr":
            h = int(el.get("hue", "0")) / 21600000
            s = int(el.get("sat", "0")) / 100000
            lum = int(el.get("lum", "0")) / 100000
            rgb = colorsys.hls_to_rgb(h, lum, s)
        else:
            return None
        return _apply_mods((*rgb, 1.0), el)


def _lin_to_srgb(v: float) -> float:
    v = max(0.0, min(1.0, v))
    return 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055


def _srgb_to_lin(v: float) -> float:
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def _clamp(v: float) -> float:
    return max(0.0, min(1.0, v))


def _apply_mods(rgba: RGBA, el) -> RGBA:
    r, g, b, a = rgba
    for m in el:
        name = local(m)
        try:
            v = int(m.get("val", "0")) / 100000
        except ValueError:
            continue
        if name == "alpha":
            a = v
        elif name == "alphaMod":
            a *= v
        elif name == "alphaOff":
            a += v
        elif name in ("lumMod", "lumOff", "satMod", "satOff", "hueMod", "hueOff", "lum", "sat", "hue"):
            h, lum, s = colorsys.rgb_to_hls(r, g, b)
            if name == "lumMod":
                lum *= v
            elif name == "lumOff":
                lum += v
            elif name == "lum":
                lum = v
            elif name == "satMod":
                s *= v
            elif name == "satOff":
                s += v
            elif name == "sat":
                s = v
            elif name == "hueMod":
                h = (h * v) % 1.0
            elif name == "hueOff":
                h = (h + int(m.get("val", "0")) / 21600000) % 1.0
            elif name == "hue":
                h = int(m.get("val", "0")) / 21600000
            r, g, b = colorsys.hls_to_rgb(h % 1.0, _clamp(lum), _clamp(s))
        elif name == "shade":
            # „10 % Schattierung = 10 % der Farbe + 90 % Schwarz“ – Office rechnet im linearen RGB
            r, g, b = (_lin_to_srgb(_srgb_to_lin(c) * v) for c in (r, g, b))
        elif name == "tint":
            # „10 % Tönung = 10 % der Farbe + 90 % Weiß“
            r, g, b = (_lin_to_srgb(_srgb_to_lin(c) * v + (1 - v)) for c in (r, g, b))
        elif name == "comp":
            h, lum, s = colorsys.rgb_to_hls(r, g, b)
            r, g, b = colorsys.hls_to_rgb((h + 0.5) % 1.0, lum, s)
        elif name == "inv":
            r, g, b = 1 - r, 1 - g, 1 - b
        elif name == "gray":
            y = 0.2126 * r + 0.7152 * g + 0.0722 * b
            r = g = b = y
        elif name in ("red", "green", "blue"):
            idx = ("red", "green", "blue").index(name)
            vals = [r, g, b]
            vals[idx] = v
            r, g, b = vals
        elif name in ("redMod", "greenMod", "blueMod", "redOff", "greenOff", "blueOff"):
            idx = ("red", "green", "blue").index(name[:-3])
            vals = [r, g, b]
            vals[idx] = vals[idx] * v if name.endswith("Mod") else vals[idx] + v
            r, g, b = vals
    return _clamp(r), _clamp(g), _clamp(b), _clamp(a)


__all__ = ["ColorContext", "RGBA", "hex_to_rgb", "rgb_to_hex", "COLOR_TAGS", "NS"]
