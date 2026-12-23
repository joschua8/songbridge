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

from .ooxml import find, int_attr, local
from .text import DEFAULT_INS, ParaInfo

EMU_PER_PT = 12700
LINE_FACTOR = 1.2
# Umbruch nach Leerzeichen und nach Bindestrichen zwischen Buchstaben („Haus-kreis“, aber nicht „9-17“)
_TOKENS = re.compile(r"\S+?(?<=[^\W\d]-)(?=[^\W\d])|\S+\s*|\s+")
_MEASURE = 100   # Messgröße in px; Breiten werden linear skaliert


@lru_cache(maxsize=256)
def _font(typeface: str, bold: bool, italic: bool):
    hit = fonts.font_file(typeface, max(700 if bold else 400, fonts._style_of(typeface)[0]), italic)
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
    max_line: float = 0.0    # breiteste Zeile in pt
    max_word: float = 0.0    # breitestes Wort inkl. Einzug in pt
    lines: int = 0           # Zeilen insgesamt
    min_lines: int = 0       # davon durch Absätze/feste Umbrüche vorgegeben


def measure(paras: list[ParaInfo], box_w_emu: int, box_h_emu: int, bodypr, scale: float = 1.0,
            tolerance: float = 0.03, width_safety: float = 1.0, wrap: bool | None = None, text_w=text_width) -> Fit:
    """Passt der Text (alle Größen × scale) in die Box? width_safety < 1 rechnet mit einer schmaleren Box
    (Reserve für andere Zeichenbreiten in ProPresenter). text_w: Messfunktion wie text_width."""

    def run_width(text, run, size):
        w = text_w(text.upper() if run.caps else text, run.typeface, size, run.bold, run.italic)
        return None if w is None else w + max(0.0, run.spacing) * scale * len(text)

    ins = {k: int_attr(bodypr, k, v) for k, v in DEFAULT_INS.items()}
    avail_w = (box_w_emu - ins["lIns"] - ins["rIns"]) / EMU_PER_PT * width_safety
    avail_h = (box_h_emu - ins["tIns"] - ins["bIns"]) / EMU_PER_PT
    if wrap is None:
        wrap = bodypr is None or bodypr.get("wrap", "square") != "none"
    vert = bodypr is not None and bodypr.get("vert", "horz") not in ("horz", "")
    if vert:
        return Fit(True, 0, avail_h, avail_w, False, False)
    total = 0.0
    overflow = False
    measurable = True
    max_line = 0.0
    max_word = 0.0
    n_lines = min_lines = 0
    for pi, para in enumerate(paras):
        width = avail_w - (para.mar_l / EMU_PER_PT)
        first_w = width - para.indent / EMU_PER_PT
        lines: list[float] = []      # max. Schriftgröße je Zeile
        cur_w, cur_max, line_w = 0.0, 0.0, first_w
        empty = True
        for run in para.runs:
            if run.text == "\n":
                max_line = max(max_line, cur_w)
                lines.append(cur_max or para.end_size * scale)
                cur_w, cur_max, line_w = 0.0, 0.0, width
                continue
            size = run.size * scale
            for token in _TOKENS.findall(run.text):
                w = run_width(token, run, size)
                if w is None:
                    measurable = False
                    w = len(token) * size * 0.5
                w_bare = w - (run_width(token[len(token.rstrip()):], run, size) or 0)
                empty = False
                if wrap and cur_w > 0 and cur_w + w_bare > line_w + 0.01:
                    max_line = max(max_line, cur_w)
                    lines.append(cur_max)
                    cur_w, cur_max, line_w = 0.0, 0.0, width
                if w_bare > line_w + 0.01:
                    overflow = True
                max_word = max(max_word, w_bare + (avail_w - line_w))
                cur_w += w
                cur_max = max(cur_max, size)
        max_line = max(max_line, cur_w + (para.mar_l + para.indent) / EMU_PER_PT)
        if cur_max or empty:
            lines.append(cur_max or para.end_size * scale)
        n_lines += len(lines)
        min_lines += 1 + sum(run.text == "\n" for run in para.runs)
        for ls in lines:
            if para.ln_pts is not None:
                total += para.ln_pts * scale
            else:
                total += ls * LINE_FACTOR * (para.ln_pct if para.ln_pct is not None else 1.0)
        first_size = lines[0] if lines else para.end_size * scale
        for kind, val in (para.spc_bef,) if pi else ():
            total += val if kind == "pts" else val * first_size * LINE_FACTOR
        kind, val = para.spc_aft
        if pi < len(paras) - 1:
            total += val if kind == "pts" else val * first_size * LINE_FACTOR
    fits = (not overflow or not wrap) and total <= avail_h * (1 + tolerance)
    return Fit(fits, total, avail_h, avail_w, overflow, measurable, max_line, max_word, n_lines, min_lines)


@dataclass
class FitResult:
    scale: float = 1.0          # Faktor auf die Schriftgrößen
    grown: bool = False         # Feld vergrößert
    widened: bool = False       # Feld verbreitert (Text ohne Umbruch)
    fits: bool = True
    measurable: bool = True


def original_layout(sp, paras: list[ParaInfo], text_w) -> Fit | None:
    """Umbruch im Original (vor dem Ersetzen der Schriften, Feld unverändert); None = Schrift nicht messbar."""
    ext, bp = find(sp, "p:spPr/a:xfrm/a:ext"), find(sp, "p:txBody/a:bodyPr")
    if ext is None or bp is None:
        return None
    r = measure(paras, int_attr(ext, "cx"), int_attr(ext, "cy"), bp, 1.0, width_safety=1.01, text_w=text_w)
    return r if r.measurable and r.lines else None


# Lage der ersten Grundlinie bei festem Zeilenabstand: PowerPoint setzt sie 0,2 × Schriftgröße über das Zeilenende,
# ProPresenter immer 0,95 × Schriftgröße unter die Feldoberkante (an Screenshots aus ProPresenter ausgemessen)
_PP_ASCENT, _FIXED_DESCENT = 0.95, 0.2
_BASELINE = 0.8      # Lage der Grundlinie in der Zeile, von oben


def _line_budget(layout: Fit, exact_height: bool) -> int:
    """So viele Zeilen hatte der Text im Original. Ist die Originalschrift unbekannt (oder knapp gemessen), verrät es
    die Feldhöhe – aber nur bei Feldern, die PowerPoint an den Text anpasst; in andere darf Text überlaufen."""
    if not exact_height or layout.lines <= layout.min_lines or layout.height <= layout.avail_h * 1.1:
        return layout.lines
    return max(layout.min_lines, round(layout.lines * layout.avail_h / layout.height))


def ensure_fits(sp, paras: list[ParaInfo], slide_size: tuple[int, int], min_scale: float = 0.4,
                height_safety: float = 0.85, width_safety: float = 0.95, step: float = 0.02,
                original: Fit | None = None, replaced: bool = False) -> FitResult:
    """Sorgt mit Reserve dafür, dass der Text in sein Feld passt und nicht öfter umbricht als im Original – auch wenn
    ProPresenter etwas anders setzt.

    1. Feld auf den sichtbaren Teil der Folie kürzen.
    2. „Kein Umbruch“ (wrap=none) gibt es in ProPresenter nicht: Feld so breit machen, dass die längste Zeile
       mit Reserve passt, und Umbruch einschalten.
    3. Mehr Zeilen als im Original oder Umbruch mitten im Wort: Feld verbreitern. Bei Ersatzschrift nur wenig
       (sonst wächst der Text über Bilder und Nachbarn), dafür die Schrift verkleinern.
    4. Text braucht mehr als height_safety der Höhe: Feld (innerhalb der Folie) erhöhen – je nach Verankerung
       nach unten, oben oder zu beiden Seiten.
    5. Reicht das nicht: Schrift schrittweise verkleinern (höchstens bis min_scale).

    original: Ergebnis von original_layout; replaced: Schrift wurde durch eine mit anderen Zeichenbreiten ersetzt.
    """
    res = FitResult()
    xf = find(sp, "p:spPr/a:xfrm")
    ext, off = find(xf, "a:ext"), find(xf, "a:off")
    bp = find(sp, "p:txBody/a:bodyPr")
    if xf is None or ext is None or off is None or bp is None:
        res.measurable = False
        return res
    if bp.get("vert", "horz") not in ("horz", ""):
        res.measurable = False
        return res
    SW, SH = slide_size
    rotated = bool(int_attr(xf, "rot"))
    top_y = int_attr(off, "y")
    x, y, w, h = int_attr(off, "x"), int_attr(off, "y"), int_attr(ext, "cx"), int_attr(ext, "cy")
    if x >= SW or y >= SH or x + w <= 0 or y + h <= 0:
        return res                   # neben der Folie abgelegte Notizen bleiben dort
    layout = original or measure(paras, w, h, bp, 1.0, width_safety=1.01)
    max_lines = _line_budget(layout, find(bp, "a:spAutoFit") is not None)
    if not rotated:
        vx, vy = max(x, 0), max(y, 0)
        vw, vh = max(1, min(x + w, SW) - vx), max(1, min(y + h, SH) - vy)
        x, y, w, h = vx, vy, vw, vh
    ins_w = int_attr(bp, "lIns", DEFAULT_INS["lIns"]) + int_attr(bp, "rIns", DEFAULT_INS["rIns"])
    ins_h = int_attr(bp, "tIns", DEFAULT_INS["tIns"]) + int_attr(bp, "bIns", DEFAULT_INS["bIns"])

    algn = paras[0].ppr.get("algn", "l") if paras and paras[0].ppr is not None else "l"

    def widen(need_w):
        nonlocal x, w
        nw = min(need_w, SW)
        if nw <= w:
            return
        nx = x - (nw - w) / 2 if algn == "ctr" else (x + w - nw if algn == "r" else x)
        x, w = max(0, min(nx, SW - nw)), nw
        res.widened = True

    def place(nx, ny, nw, nh):
        off.set("x", str(round(nx)))
        off.set("y", str(round(ny)))
        ext.set("cx", str(round(nw)))
        ext.set("cy", str(round(nh)))

    # 2. ohne Umbruch -> breit genug machen, Umbruch an
    if bp.get("wrap") == "none":
        natural = original or measure(paras, 10 ** 9, h, bp, 1.0, wrap=False)
        if not rotated:
            widen(natural.max_line * EMU_PER_PT / width_safety + ins_w)
        bp.set("wrap", "square")

    # Ersatzschrift: Zeilen ohne automatischen Umbruch bleiben im ursprünglichen Feld bzw. so breit wie im Original
    max_ink = max(original.max_line * 1.04, original.avail_w * width_safety) \
        if original and replaced and original.lines == original.min_lines else 1e9

    def lines_ok(scale, box_w=None):
        r = measure(paras, box_w or w, h, bp, scale, 0.0, width_safety)
        return r, not r.overflow_word and r.lines <= max_lines and r.max_line <= max_ink

    def check(scale):
        r, ok = lines_ok(scale)
        return r, ok and r.height <= (h - ins_h) / EMU_PER_PT * height_safety

    def widen_for_lines(scale, limit) -> bool:
        """Kleinste Breite bis `limit`, bei der die Zeilen des Originals (mit Reserve) stehen bleiben."""
        nw = w
        while nw < limit:
            nw = min(nw * 1.02, limit)
            if lines_ok(scale, nw)[1]:
                widen(min(nw * 1.03, limit))  # Verbreitern sieht man nicht, also etwas Luft dazugeben
                return True
        return False

    r, ok = lines_ok(1.0)
    res.measurable = r.measurable
    if not r.measurable:
        place(x, y, w, h)
        return res
    scale = 1.0
    # 3. Zeilen wie im Original; breiter nur, soweit der Text dabei an seiner Stelle bleibt
    if not ok and not rotated:
        room = 2 * min(x + w / 2, SW - x - w / 2) if algn == "ctr" else x + w if algn == "r" else SW - x
        limit = min(room, w * (1.1 if replaced else 1.25))
        ok = widen_for_lines(1.0, limit)
        if not ok and replaced:
            widen(limit)
        elif not ok and r.overflow_word:
            widen(r.max_word * EMU_PER_PT / width_safety + ins_w + EMU_PER_PT)
            ok = lines_ok(1.0)[1]
    # Ohne Maße der Originalschrift ist nicht sicher, dass der Text dort in die Breite passte: nur mäßig verkleinern
    floor = min_scale if original and not original.overflow_word else max(min_scale, 0.8)
    while not ok and scale - step >= floor - 1e-9:
        scale = round(scale - step, 4)
        ok = lines_ok(scale)[1]
    if not ok:
        r, _ = lines_ok(scale)
        if r.overflow_word and not rotated:
            widen(r.max_word * EMU_PER_PT / width_safety + ins_w + EMU_PER_PT)
            r, _ = lines_ok(scale)
        max_lines, max_ink = max(max_lines, r.lines), 1e9
    # Einzelne Zeile, oben verankert (z. B. eine Beschriftung unter einem Bild): Ihre Grundlinie bleibt, wo sie war.
    # Am unteren Folienrand darf dafür das Feld (nicht der Text) über die Folie hinausragen.
    full = measure(paras, w, h, bp, 1.0, 0.0, wrap=False)
    keeps_baseline = (not rotated and bp.get("anchor", "t") == "t" and layout.lines == 1
                      and y + int_attr(bp, "tIns", DEFAULT_INS["tIns"]) + full.height * _BASELINE * EMU_PER_PT <= SH)
    # 4. Leerzeilen am Ende weglassen (oben verankert sieht man sie nicht), dann Feld erhöhen
    r, ok = check(scale)
    if not ok and bp.get("anchor", "t") == "t" and _drop_trailing_empty(paras):
        r, ok = check(scale)
    if not ok and not rotated and not r.overflow_word:
        need_h = r.height * EMU_PER_PT / height_safety + ins_h
        anchor = bp.get("anchor", "t")
        if anchor == "b":
            ny = max(0, y + h - need_h)
        elif anchor == "ctr":
            ny = max(0, y - (need_h - h) / 2)
        else:
            ny = y
        nh = need_h if keeps_baseline else min(need_h, SH - ny)
        if nh > h:
            y, h = ny, nh
            res.grown = True
        r, ok = check(scale)
    # 5. Schrift verkleinern
    while not ok and scale - step >= min_scale - 1e-9:
        scale = round(scale - step, 4)
        r, ok = check(scale)
    size = max((run.size for run in paras[0].runs if run.text.strip()), default=0.0)
    if paras[0].ln_pts and size and not rotated and bp.get("anchor", "t") == "t":
        base = top_y + (paras[0].ln_pts - _FIXED_DESCENT * size) * EMU_PER_PT
        if keeps_baseline:
            base = min(base, SH - 0.03 * size * EMU_PER_PT)       # nicht unter den Folienrand
        y = max(0.0, base - _PP_ASCENT * size * scale * EMU_PER_PT)
        if r.lines == 1:
            # damit PowerPoint die Zeile an dieselbe Stelle setzt
            _set_line_pts(paras[0], (_PP_ASCENT + _FIXED_DESCENT) * size)
    elif keeps_baseline and r.lines == 1:
        y += max(0.0, full.height - r.height) * _BASELINE * EMU_PER_PT
    place(x, y, w, h)
    apply_scale(paras, scale)
    res.scale, res.fits = scale, ok
    # PowerPoint soll die Box nicht wieder schrumpfen/wachsen lassen
    for c in list(bp):
        if local(c) == "spAutoFit":
            bp.remove(c)
    return res


def _set_line_pts(para: ParaInfo, value: float) -> None:
    para.ln_pts = value
    pts = find(para.ppr, "a:lnSpc/a:spcPts")
    if pts is not None:
        pts.set("val", str(round(value * 100)))


def _drop_trailing_empty(paras: list[ParaInfo]) -> bool:
    """Leere Absätze am Ende aus Modell und Datei entfernen (einer bleibt immer stehen)."""
    dropped = False
    while len(paras) > 1 and not any(run.text.strip() for run in paras[-1].runs):
        p = paras[-1].ppr.getparent() if paras[-1].ppr is not None else None
        if p is None or p.getparent() is None:
            break
        p.getparent().remove(p)
        paras.pop()
        dropped = True
    return dropped


def apply_scale(paras: list[ParaInfo], scale: float) -> None:
    if scale >= 0.9999:
        return
    for para in paras:
        if para.ln_pts is not None:          # fester Zeilenabstand muss mitschrumpfen
            _set_line_pts(para, para.ln_pts * scale)
        for run in para.runs:
            if run.rpr is not None and run.text != "\n":
                run.size = max(1.0, round(run.size * scale * 2) / 2)
                run.rpr.set("sz", str(round(run.size * 100)))
                if run.spacing:
                    run.spacing *= scale
                    run.rpr.set("spc", str(round(run.spacing * 100)))
        end = para.ppr.getparent().find("{http://schemas.openxmlformats.org/drawingml/2006/main}endParaRPr") \
            if para.ppr is not None and para.ppr.getparent() is not None else None
        if end is not None and end.get("sz"):
            end.set("sz", str(max(100, round(int(end.get("sz")) * scale))))


def _cell_paras(txbody, tfonts: dict[str, str]) -> list[ParaInfo]:
    """Absatzmodell einer Tabellenzelle aus den direkt gesetzten Werten (Standard 18 pt, Theme-Schrift)."""
    from .ooxml import findall
    from .text import RunInfo, _spacing
    paras = []
    for p in findall(txbody, "a:p"):
        ppr = find(p, "a:pPr")
        runs = []
        for r in p:
            n = local(r)
            if n not in ("r", "fld", "br"):
                continue
            rpr = find(r, "a:rPr")
            lat = find(rpr, "a:latin")
            face = lat.get("typeface", "") if lat is not None else "+mn-lt"
            if face.startswith("+"):
                face = tfonts.get(face[:6], "") or tfonts.get("+mn-lt", "Calibri")
            t = find(r, "a:t")
            runs.append(RunInfo("\n" if n == "br" else ((t.text or "") if t is not None else ""),
                                int_attr(rpr, "sz", 1800) / 100, face,
                                (rpr.get("b") if rpr is not None else None) in ("1", "true"),
                                (rpr.get("i") if rpr is not None else None) in ("1", "true"), rpr))
        end = find(p, "a:endParaRPr")
        lnspc = find(ppr, "a:lnSpc")
        kind, val = _spacing(lnspc) if lnspc is not None else ("pct", 1.0)
        paras.append(ParaInfo(runs, 0, int_attr(ppr, "marL", 0), int_attr(ppr, "indent", 0),
                              val if kind == "pct" else None, val if kind == "pts" else None,
                              _spacing(find(ppr, "a:spcBef")), _spacing(find(ppr, "a:spcAft")),
                              int_attr(end, "sz", 1800) / 100, ppr))
    return paras


def fit_table(frame, slide_size, tfonts, height_safety=0.85, width_safety=0.95, min_scale=0.5,
              step: float = 0.02) -> tuple[float, bool]:
    """Zeilenhöhen an den tatsächlichen Inhalt anpassen (PowerPoint lässt Zeilen still mitwachsen, ProPresenter
    nicht) und die Tabellenhöhe nachziehen; passt sie dann nicht auf die Folie, Schrift verkleinern.
    -> (Faktor, Zeilen vergrößert?)"""
    from .ooxml import NS
    tbl = frame.find(".//a:tbl", NS)
    cols = [int_attr(c, "w") for c in tbl.findall("a:tblGrid/a:gridCol", NS)]
    rows = tbl.findall("a:tr", NS)
    off, ext = frame.find("p:xfrm/a:off", NS), frame.find("p:xfrm/a:ext", NS)
    if off is None or ext is None or not cols:
        return 1.0, False
    cells = []
    for tr in rows:
        rc = []
        ci = 0
        for tc in tr.findall("a:tc", NS):
            span = int(tc.get("gridSpan", "1"))
            w = sum(cols[ci:ci + span])
            ci += span
            if tc.get("hMerge") or tc.get("vMerge") or int(tc.get("rowSpan", "1")) > 1:
                continue
            tcpr = tc.find("a:tcPr", NS)
            body = tc.find("a:txBody", NS)
            if body is None:
                continue
            ins = {"lIns": int_attr(tcpr, "marL", 91440), "rIns": int_attr(tcpr, "marR", 91440),
                   "tIns": int_attr(tcpr, "marT", 45720), "bIns": int_attr(tcpr, "marB", 45720)}
            bp = etree_body(ins)
            rc.append((w, bp, _cell_paras(body, tfonts), ins["tIns"] + ins["bIns"]))
        cells.append(rc)

    def heights(scale):
        hs = []
        for tr, rc in zip(rows, cells):
            need = int_attr(tr, "h")
            for w, bp, paras, ins_h in rc:
                r = measure(paras, w, 10 ** 9, bp, scale, 0.0, width_safety)
                need = max(need, round(r.height * EMU_PER_PT / height_safety + ins_h))
            hs.append(need)
        return hs

    y0 = int_attr(off, "y")
    scale = 1.0
    hs = heights(scale)
    while y0 + sum(hs) > slide_size[1] and scale - step >= min_scale - 1e-9:
        scale = round(scale - step, 4)
        hs = heights(scale)
    grown = any(h != int_attr(tr, "h") for h, tr in zip(hs, rows))
    for h, tr in zip(hs, rows):
        tr.set("h", str(h))
    ext.set("cy", str(sum(hs)))
    if scale < 0.9999:
        for rc in cells:
            for _w, _bp, paras, _i in rc:
                apply_scale(paras, scale)
    return scale, grown


def etree_body(ins: dict):
    from lxml import etree

    from .ooxml import q
    bp = etree.Element(q("a:bodyPr"))
    for k, v in ins.items():
        bp.set(k, str(v))
    return bp
