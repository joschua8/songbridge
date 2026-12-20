"""Text mit der (Ersatz-)Schrift ausmessen und prüfen, ob er in sein Textfeld passt; sonst verkleinern.

Ausgemessen wird mit Pillow (FreeType) und der tatsächlich installierten Schriftdatei. Der Umbruch wird wie in
PowerPoint wortweise nachgebaut; Zeilenhöhe = 1,2 × Schriftgröße × Zeilenabstand (PowerPoint „einfach“).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from PIL import ImageFont

from songbridge import fonts

from .ooxml import find, int_attr
from .text import DEFAULT_INS, ParaInfo

EMU_PER_PT = 12700
LINE_FACTOR = 1.2
_MEASURE = 100   # Messgröße in px; Breiten werden linear skaliert


@lru_cache(maxsize=256)
def _font(typeface: str, bold: bool, italic: bool):
    hit = fonts.font_file(typeface, 700 if bold else 400, italic)
    if not hit:
        return None
    path, index = hit
    try:
        return ImageFont.truetype(path, _MEASURE, index=index)
    except OSError:
        return None


def clear_cache() -> None:
    _font.cache_clear()


def text_width(text: str, typeface: str, size: float, bold=False, italic=False) -> float | None:
    """Breite in pt, None wenn die Schrift nicht installiert ist."""
    f = _font(typeface, bold, italic)
    if f is None:
        return None
    return f.getlength(text.replace("\t", "    ")) * size / _MEASURE


@dataclass
class Fit:
    fits: bool
    height: float      # benötigte Höhe in pt
    avail_h: float
    avail_w: float
    overflow_word: bool
    measurable: bool


def measure(paras: list[ParaInfo], box_w_emu: int, box_h_emu: int, bodypr, scale: float = 1.0,
            tolerance: float = 0.03) -> Fit:
    """Passt der Text (alle Größen × scale) in die Box?"""
    ins = {k: int_attr(bodypr, k, v) for k, v in DEFAULT_INS.items()}
    avail_w = (box_w_emu - ins["lIns"] - ins["rIns"]) / EMU_PER_PT
    avail_h = (box_h_emu - ins["tIns"] - ins["bIns"]) / EMU_PER_PT
    wrap = bodypr is None or bodypr.get("wrap", "square") != "none"
    vert = bodypr is not None and bodypr.get("vert", "horz") not in ("horz", "")
    if vert:
        return Fit(True, 0, avail_h, avail_w, False, False)
    total = 0.0
    overflow = False
    measurable = True
    for pi, para in enumerate(paras):
        width = avail_w - (para.mar_l / EMU_PER_PT)
        first_w = width - para.indent / EMU_PER_PT
        lines: list[float] = []      # max. Schriftgröße je Zeile
        cur_w, cur_max, line_w = 0.0, 0.0, first_w
        empty = True
        for run in para.runs:
            if run.text == "\n":
                lines.append(cur_max or para.end_size * scale)
                cur_w, cur_max, line_w = 0.0, 0.0, width
                continue
            size = run.size * scale
            for token in re.findall(r"\S+\s*|\s+", run.text):
                w = text_width(token, run.typeface, size, run.bold, run.italic)
                if w is None:
                    measurable = False
                    w = len(token) * size * 0.5
                w_bare = w - (text_width(token[len(token.rstrip()):], run.typeface, size, run.bold, run.italic) or 0)
                empty = False
                if wrap and cur_w > 0 and cur_w + w_bare > line_w + 0.01:
                    lines.append(cur_max)
                    cur_w, cur_max, line_w = 0.0, 0.0, width
                if w_bare > line_w + 0.01:
                    overflow = True
                cur_w += w
                cur_max = max(cur_max, size)
        if cur_max or empty:
            lines.append(cur_max or para.end_size * scale)
        for ls in lines:
            if para.ln_pts is not None:
                total += para.ln_pts
            else:
                total += ls * LINE_FACTOR * (para.ln_pct if para.ln_pct is not None else 1.0)
        first_size = lines[0] if lines else para.end_size * scale
        for kind, val in (para.spc_bef,) if pi else ():
            total += val if kind == "pts" else val * first_size * LINE_FACTOR
        kind, val = para.spc_aft
        if pi < len(paras) - 1:
            total += val if kind == "pts" else val * first_size * LINE_FACTOR
    fits = (not overflow or not wrap) and total <= avail_h * (1 + tolerance)
    return Fit(fits, total, avail_h, avail_w, overflow, measurable)


def shrink_to_fit(sp, paras: list[ParaInfo], min_scale: float, step: float = 0.02,
                  tolerance: float = 0.03, slide_size: tuple[int, int] | None = None) -> tuple[float, Fit]:
    """Schriftgrößen schrittweise verkleinern, bis der Text passt (nicht unter min_scale).
    Ragt das Feld über den Folienrand, zählt nur der sichtbare Teil.
    -> (verwendeter Faktor, letzte Messung). Schreibt die neuen Größen an die Läufe."""
    xf = find(sp, "p:spPr/a:xfrm")
    ext, off = find(xf, "a:ext"), find(xf, "a:off")
    w, h = int_attr(ext, "cx"), int_attr(ext, "cy")
    if slide_size and not int_attr(xf, "rot"):
        x, y = int_attr(off, "x"), int_attr(off, "y")
        vw = max(1, min(x + w, slide_size[0]) - max(x, 0))
        vh = max(1, min(y + h, slide_size[1]) - max(y, 0))
        if (vw, vh) != (w, h):
            # Feld ragt über den Folienrand: auf den sichtbaren Teil verkleinern, damit der Umbruch dort passiert
            off.set("x", str(max(x, 0)))
            off.set("y", str(max(y, 0)))
            ext.set("cx", str(vw))
            ext.set("cy", str(vh))
            w, h = vw, vh
    bp = find(sp, "p:txBody/a:bodyPr")
    result = measure(paras, w, h, bp, 1.0, tolerance)
    if result.fits or not result.measurable:
        return 1.0, result
    if find(bp, "a:spAutoFit") is not None and not result.overflow_word:
        # Form wächst mit dem Text: Box vergrößern statt Schrift verkleinern
        ins = int_attr(bp, "tIns", DEFAULT_INS["tIns"]) + int_attr(bp, "bIns", DEFAULT_INS["bIns"])
        ext.set("cy", str(round(result.height * EMU_PER_PT * 1.02 + ins)))
        return 1.0, measure(paras, w, max(h, int_attr(ext, "cy")), bp, 1.0, tolerance)
    scale = 1.0
    while scale - step >= min_scale - 1e-9:
        scale = round(scale - step, 4)
        result = measure(paras, w, h, bp, scale, tolerance)
        if result.fits:
            break
    apply_scale(paras, scale)
    return scale, result


def apply_scale(paras: list[ParaInfo], scale: float) -> None:
    if scale >= 0.9999:
        return
    for para in paras:
        for run in para.runs:
            if run.rpr is not None and run.text != "\n":
                run.size = max(1.0, round(run.size * scale * 2) / 2)
                run.rpr.set("sz", str(round(run.size * 100)))
        end = para.ppr.getparent().find("{http://schemas.openxmlformats.org/drawingml/2006/main}endParaRPr") \
            if para.ppr is not None and para.ppr.getparent() is not None else None
        if end is not None and end.get("sz"):
            end.set("sz", str(max(100, round(int(end.get("sz")) * scale))))
