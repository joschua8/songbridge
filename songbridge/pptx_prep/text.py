"""Text: geerbte Formatierung auflösen und fest an die Folie schreiben, Autofit einrechnen, Text einpassen.

ProPresenter liest beim Import vor allem, was direkt an der Folie steht. Was aus Layout/Master/Theme geerbt wird
(Position der Platzhalter, Schriftgröße, Design-Schriften „+mj-lt“, Schemafarben) geht dabei teilweise verloren.
Deshalb schreiben wir die wirksamen Werte explizit an jeden Absatz/Textlauf.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field

from lxml import etree

from .colors import ColorContext, rgb_to_hex
from .ooxml import NS, Package, SlideChain, ensure_child, find, findall, int_attr, local, q, set_child

FILL_TAGS = {"noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill"}
BULLET_TAGS = {"buNone", "buAutoNum", "buChar", "buBlip"}
DEFAULT_INS = {"lIns": 91440, "rIns": 91440, "tIns": 45720, "bIns": 45720}


# ----------------------------------------------------------------------------- Platzhalter


def ph_of(sp):
    """(Typ, Index) des Platzhalters oder None."""
    ph = sp.find("./*/p:nvPr/p:ph", NS)
    if ph is None:
        return None
    return ph.get("type", "obj" if ph.get("idx") else "body"), ph.get("idx")


def _match_ph(tree, ph_type: str, idx: str | None, by_idx: bool):
    if tree is None:
        return None
    norm = {"ctrTitle": "title", "subTitle": "body", "obj": "body"}
    cands = []
    for sp in tree.iter(q("p:sp"), q("p:pic"), q("p:graphicFrame")):
        info = ph_of(sp)
        if info is None:
            continue
        t, i = info
        if by_idx and idx is not None and i == idx:
            return sp
        cands.append((t, sp))
    for t, sp in cands:
        if t == ph_type:
            return sp
    for t, sp in cands:
        if norm.get(t, t) == norm.get(ph_type, ph_type):
            return sp
    return None


def inherited_phs(pkg: Package, chain: SlideChain, sp) -> list:
    """[Layout-Platzhalter, Master-Platzhalter] passend zum Platzhalter `sp` (fehlende -> None)."""
    info = ph_of(sp)
    if info is None:
        return []
    t, idx = info
    lay = _match_ph(find(pkg.xml(chain.layout), "p:cSld/p:spTree"), t, idx, True) if chain.layout else None
    mt = ph_of(lay)[0] if lay is not None else t
    mas = _match_ph(find(pkg.xml(chain.master), "p:cSld/p:spTree"), mt, None, False) if chain.master else None
    return [lay, mas]


def effective_xfrm(pkg, chain, sp):
    """xfrm der Form oder – bei Platzhaltern ohne eigene Position – vom Layout/Master."""
    xf = find(sp, "p:spPr/a:xfrm")
    if xf is not None and find(xf, "a:off") is not None:
        return xf, True
    for ph in inherited_phs(pkg, chain, sp):
        pxf = find(ph, "p:spPr/a:xfrm")
        if pxf is not None and find(pxf, "a:off") is not None:
            return pxf, False
    return None, False


# ----------------------------------------------------------------------------- Formatvorlagen zusammenführen


@dataclass
class Level:
    """Wirksame Absatz-/Zeichenformatierung einer Gliederungsebene."""
    ppr_attrs: dict = field(default_factory=dict)
    ppr_children: dict = field(default_factory=dict)   # Gruppe -> Element (lnSpc, spcBef, bullet …)
    rpr_attrs: dict = field(default_factory=dict)
    rpr_children: dict = field(default_factory=dict)   # fill / latin / ea / cs / effectLst …

    def copy(self) -> "Level":
        return Level(dict(self.ppr_attrs), dict(self.ppr_children), dict(self.rpr_attrs), dict(self.rpr_children))

    def merge_ppr(self, ppr) -> None:
        if ppr is None:
            return
        self.ppr_attrs.update(ppr.attrib)
        for c in ppr:
            n = local(c)
            if n == "defRPr":
                self.merge_rpr(c)
            elif n in BULLET_TAGS:
                self.ppr_children["bullet"] = c
            elif n in ("buFont", "buFontTx"):
                self.ppr_children["buFont"] = c
            elif n in ("buClr", "buClrTx"):
                self.ppr_children["buClr"] = c
            elif n in ("buSzPct", "buSzPts", "buSzTx"):
                self.ppr_children["buSz"] = c
            elif n in ("lnSpc", "spcBef", "spcAft"):
                self.ppr_children[n] = c

    def merge_rpr(self, rpr) -> None:
        if rpr is None:
            return
        for k, v in rpr.attrib.items():
            if k not in ("lang", "altLang", "dirty", "err", "smtClean", "smtId", "noProof", "bmk"):
                self.rpr_attrs[k] = v
        for c in rpr:
            n = local(c)
            if n in FILL_TAGS:
                self.rpr_children["fill"] = c
            elif n in ("latin", "ea", "cs", "sym", "effectLst", "highlight", "ln"):
                self.rpr_children[n] = c


def _merge_lststyle(levels: list[Level], lst) -> None:
    if lst is None:
        return
    base = find(lst, "a:defPPr")
    for i in range(9):
        if base is not None:
            levels[i].merge_ppr(base)
        levels[i].merge_ppr(find(lst, f"a:lvl{i + 1}pPr"))


def text_levels(pkg: Package, chain: SlideChain, sp) -> list[Level]:
    """Wirksame Formatierung je Ebene 1–9 für die Textform `sp` (ohne Absatz-/Lauf-Eigenschaften)."""
    levels = [Level() for _ in range(9)]
    _merge_lststyle(levels, find(pkg.xml(pkg.presentation), "p:defaultTextStyle"))
    info = ph_of(sp)
    master = pkg.xml(chain.master) if chain.master else None
    if info is not None and master is not None:
        t = info[0]
        style = "titleStyle" if t in ("title", "ctrTitle") else \
            "otherStyle" if t in ("dt", "ftr", "sldNum", "hdr") else "bodyStyle"
        _merge_lststyle(levels, find(master, f"p:txStyles/p:{style}"))
        for ph in reversed(inherited_phs(pkg, chain, sp)):
            if ph is not None:
                _merge_lststyle(levels, find(ph, "p:txBody/a:lstStyle"))
    style = find(sp, "p:style")
    if style is not None:
        fref = find(style, "a:fontRef")
        if fref is not None:
            for lv in levels:
                idx = fref.get("idx", "minor")
                lat = etree.Element(q("a:latin"))
                lat.set("typeface", "+mj-lt" if idx == "major" else "+mn-lt")
                lv.rpr_children["latin"] = lat
                if len(fref):
                    sf = etree.Element(q("a:solidFill"))
                    sf.append(copy.deepcopy(fref[0]))
                    lv.rpr_children["fill"] = sf
    _merge_lststyle(levels, find(sp, "p:txBody/a:lstStyle"))
    return levels


def body_props(pkg: Package, chain: SlideChain, sp) -> tuple[dict, object]:
    """Zusammengeführte bodyPr-Attribute und das wirksame Autofit-Element (oder None)."""
    attrs: dict = {}
    autofit = None
    chain_bp = [find(ph, "p:txBody/a:bodyPr") for ph in reversed(inherited_phs(pkg, chain, sp)) if ph is not None]
    chain_bp.append(find(sp, "p:txBody/a:bodyPr"))
    for bp in chain_bp:
        if bp is None:
            continue
        attrs.update(bp.attrib)
        for c in bp:
            if local(c) in ("noAutofit", "normAutofit", "spAutoFit"):
                autofit = c
    return attrs, autofit


# ----------------------------------------------------------------------------- Theme-Schriften


def theme_fonts(pkg: Package, chain: SlideChain) -> dict[str, str]:
    """{"+mj-lt": "Calibri Light", "+mn-lt": "Calibri", "+mj-ea": …}"""
    out = {}
    if not chain.theme:
        return out
    fs = find(pkg.xml(chain.theme), "a:themeElements/a:fontScheme")
    for key, tag in (("mj", "a:majorFont"), ("mn", "a:minorFont")):
        f = find(fs, tag)
        for script, el in (("lt", "a:latin"), ("ea", "a:ea"), ("cs", "a:cs")):
            e = find(f, el)
            if e is not None:
                out[f"+{key}-{script}"] = e.get("typeface", "")
    return out


# ----------------------------------------------------------------------------- Run-Modell (fürs Ausmessen)


@dataclass
class RunInfo:
    text: str
    size: float              # pt
    typeface: str
    bold: bool
    italic: bool
    rpr: object = None       # a:rPr des Laufs (zum Schreiben)
    spacing: float = 0.0     # Zeichenabstand in pt (spc)
    caps: bool = False       # Großbuchstaben (cap="all")


@dataclass
class ParaInfo:
    runs: list[RunInfo]
    level: int
    mar_l: int               # EMU
    indent: int
    ln_pct: float | None     # 1.0 = einfach
    ln_pts: float | None
    spc_bef: tuple[str, float]   # ("pct", Faktor) / ("pts", pt)
    spc_aft: tuple[str, float]
    end_size: float
    ppr: object = None


def _spacing(el) -> tuple[str, float]:
    if el is None:
        return ("pts", 0.0)
    pct = find(el, "a:spcPct")
    if pct is not None:
        return ("pct", int_attr(pct, "val", 0) / 100000)
    pts = find(el, "a:spcPts")
    return ("pts", int_attr(pts, "val", 0) / 100)


def has_text(sp) -> bool:
    return any((t.text or "").strip() for t in sp.iter(q("a:t")))


def materialize(pkg: Package, chain: SlideChain, sp, ctx: ColorContext, tfonts: dict[str, str]) -> list[ParaInfo]:
    """Geerbte Werte an Absätze/Läufe schreiben (Größe, Schrift, Farbe, fett/kursiv, Ausrichtung, Abstände,
    Aufzählung), Platzhalter-Position und Textrahmen-Ränder an die Form. -> Absatzmodell fürs Ausmessen."""
    levels = text_levels(pkg, chain, sp)
    txbody = find(sp, "p:txBody")
    paras: list[ParaInfo] = []
    if txbody is None:
        return paras

    # Position (Platzhalter erben sie sonst vom Layout)
    xf, own = effective_xfrm(pkg, chain, sp)
    sppr = find(sp, "p:spPr")
    if sppr is None:
        sppr = etree.Element(q("p:spPr"))
        nv = sp[0] if len(sp) else None
        sp.insert(1 if nv is not None else 0, sppr)
    if xf is not None and not own:
        set_child(sppr, copy.deepcopy(xf))

    # Textrahmen
    attrs, autofit = body_props(pkg, chain, sp)
    bp = find(txbody, "a:bodyPr")
    if bp is None:
        bp = etree.Element(q("a:bodyPr"))
        txbody.insert(0, bp)
    for k in ("lIns", "rIns", "tIns", "bIns"):
        bp.set(k, str(attrs.get(k, DEFAULT_INS[k])))
    for k in ("anchor", "wrap", "vert", "anchorCtr", "rtlCol", "numCol", "spcCol"):
        if k in attrs:
            bp.set(k, attrs[k])
    if autofit is not None and find(bp, "a:" + local(autofit)) is None:
        set_child(bp, copy.deepcopy(autofit))

    for p in findall(txbody, "a:p"):
        ppr = find(p, "a:pPr")
        lvl = int_attr(ppr, "lvl", 0)
        eff = levels[min(8, max(0, lvl))].copy()
        eff.merge_ppr(ppr)
        if ppr is None:
            ppr = ensure_child(p, "a:pPr")
        # Absatz fest schreiben
        for k in ("algn", "marL", "indent", "rtl", "fontAlgn"):
            if k in eff.ppr_attrs:
                ppr.set(k, eff.ppr_attrs[k])
        for k in ("lnSpc", "spcBef", "spcAft"):
            if k in eff.ppr_children and find(ppr, "a:" + k) is None:
                set_child(ppr, copy.deepcopy(eff.ppr_children[k]))
        bullet = eff.ppr_children.get("bullet")
        if bullet is not None and not any(local(c) in BULLET_TAGS for c in ppr):
            if local(bullet) != "buNone":
                for k in ("buClr", "buSz", "buFont"):
                    if k in eff.ppr_children and not any(local(c).startswith(k) for c in ppr):
                        el = copy.deepcopy(eff.ppr_children[k])
                        if k == "buFont" and el.get("typeface", "").startswith("+"):
                            el.set("typeface", tfonts.get(el.get("typeface")[:6], el.get("typeface")))
                        if k == "buClr":
                            col = ctx.resolve(el)
                            if col:
                                el = _srgb_fill(col, "a:buClr")
                        set_child(ppr, el)
            set_child(ppr, copy.deepcopy(bullet))

        runs: list[RunInfo] = []
        for r in p:
            n = local(r)
            if n == "br":
                info = _write_run(r, eff, ctx, tfonts)
                info.text = "\n"
                runs.append(info)
                continue
            if n not in ("r", "fld"):
                continue
            info = _write_run(r, eff, ctx, tfonts)
            t = find(r, "a:t")
            info.text = (t.text or "") if t is not None else ""
            runs.append(info)
        end = find(p, "a:endParaRPr")
        end_eff = eff.copy()
        end_eff.merge_rpr(end)
        end_size = int(end_eff.rpr_attrs.get("sz", 1800)) / 100
        ppr_final = find(p, "a:pPr")
        lnspc = find(ppr_final, "a:lnSpc")
        ln_pct = ln_pts = None
        if lnspc is not None:
            kind, val = _spacing(lnspc)
            if kind == "pct":
                ln_pct = val
            else:
                ln_pts = val
        paras.append(ParaInfo(runs, lvl, int_attr(ppr_final, "marL", 0), int_attr(ppr_final, "indent", 0),
                              ln_pct, ln_pts, _spacing(find(ppr_final, "a:spcBef")),
                              _spacing(find(ppr_final, "a:spcAft")), end_size, ppr_final))
        if ppr_final is not None and not len(ppr_final) and not ppr_final.attrib:
            p.remove(ppr_final)
    return paras


def _srgb_fill(col, tag="a:solidFill"):
    el = etree.Element(q(tag))
    c = etree.SubElement(el, q("a:srgbClr"))
    c.set("val", rgb_to_hex(col))
    if col[3] < 0.999:
        a = etree.SubElement(c, q("a:alpha"))
        a.set("val", str(round(col[3] * 100000)))
    return el


def _write_run(r, eff: Level, ctx: ColorContext, tfonts: dict[str, str]) -> RunInfo:
    rpr = find(r, "a:rPr")
    if rpr is None:
        rpr = etree.Element(q("a:rPr"))
        r.insert(0, rpr)
    e = eff.copy()
    e.merge_rpr(rpr)
    sz = int(e.rpr_attrs.get("sz", 1800))
    rpr.set("sz", str(sz))
    for k in ("b", "i"):
        if e.rpr_attrs.get(k) in ("1", "true") and rpr.get(k) is None:
            rpr.set(k, "1")
    for k in ("cap", "spc", "baseline", "u", "strike", "kern"):
        if k in e.rpr_attrs and rpr.get(k) is None:
            rpr.set(k, e.rpr_attrs[k])
    # Farbe fest (ProPresenter kennt keine Schemafarben)
    fill = e.rpr_children.get("fill")
    if fill is not None and local(fill) == "solidFill":
        col = ctx.resolve(fill)
        if col is not None:
            set_child(rpr, _srgb_fill(col))
    elif fill is None:
        col = ctx.resolve(etree.fromstring(f'<a:schemeClr xmlns:a="{NS["a"]}" val="tx1"/>'))
        set_child(rpr, _srgb_fill(col))
    elif find(rpr, "a:" + local(fill)) is None:
        set_child(rpr, copy.deepcopy(fill))
    # Schrift fest (Design-Schriften „+mj-lt“ auflösen)
    face = ""
    for script in ("latin", "ea", "cs"):
        el = e.rpr_children.get(script)
        if el is None:
            if script != "latin":
                continue
            el = etree.Element(q("a:latin"))
            el.set("typeface", "+mn-lt")
        tf = el.get("typeface", "")
        if tf.startswith("+"):
            tf = tfonts.get(tf[:6], "") or (tfonts.get("+mn-lt", "Calibri") if script == "latin" else "")
        if script == "latin":
            face = tf
        if not tf:
            continue
        own = find(rpr, "a:" + script)
        if own is None:
            own = copy.deepcopy(el)
            set_child(rpr, own)
        own.set("typeface", tf)
    if e.rpr_children.get("effectLst") is not None and find(rpr, "a:effectLst") is None:
        set_child(rpr, copy.deepcopy(e.rpr_children["effectLst"]))
    return RunInfo("", sz / 100, face, e.rpr_attrs.get("b") in ("1", "true"),
                   e.rpr_attrs.get("i") in ("1", "true"), rpr, int_attr(rpr, "spc") / 100, rpr.get("cap") == "all")


# ----------------------------------------------------------------------------- Autofit einrechnen


def bake_autofit(sp, paras: list[ParaInfo]) -> tuple[float, float] | None:
    """normAutofit fontScale/lnSpcReduction in echte Größen/Zeilenabstände umrechnen und entfernen.
    -> (fontScale, lnSpcReduction) oder None, wenn nichts zu tun war."""
    bp = find(sp, "p:txBody/a:bodyPr")
    na = find(bp, "a:normAutofit")
    if na is None:
        return None
    fs = int_attr(na, "fontScale", 100000) / 100000
    lr = int_attr(na, "lnSpcReduction", 0) / 100000
    bp.remove(na)
    if fs >= 0.9999 and lr <= 0:
        return (1.0, 0.0)
    for para in paras:
        for run in para.runs:
            if run.rpr is not None and run.rpr.get("sz"):
                run.size = max(1.0, round(run.size * fs * 2) / 2)
                run.rpr.set("sz", str(round(run.size * 100)))
        para.end_size = max(1.0, round(para.end_size * fs * 2) / 2)
        if lr > 0:
            pct = (para.ln_pct if para.ln_pct is not None else 1.0) - lr
            para.ln_pct = max(0.1, pct)
            if para.ln_pts is None:
                _set_ln_pct(para, para.ln_pct)
        # Abstände vor/nach in Punkt werden von PowerPoint mitskaliert
        for attr in ("spc_bef", "spc_aft"):
            kind, val = getattr(para, attr)
            if kind == "pts" and val:
                setattr(para, attr, ("pts", val * fs))
                _set_spacing(para, "spcBef" if attr == "spc_bef" else "spcAft", val * fs)
    return fs, lr


def _set_ln_pct(para: ParaInfo, pct: float) -> None:
    ppr = para.ppr
    if ppr is None:
        return
    ln = etree.Element(q("a:lnSpc"))
    v = etree.SubElement(ln, q("a:spcPct"))
    v.set("val", str(round(pct * 100000)))
    set_child(ppr, ln)


def _set_spacing(para: ParaInfo, tag: str, pts: float) -> None:
    if para.ppr is None:
        return
    el = etree.Element(q("a:" + tag))
    v = etree.SubElement(el, q("a:spcPts"))
    v.set("val", str(round(pts * 100)))
    set_child(para.ppr, el)


__all__ = ["materialize", "bake_autofit", "has_text", "ph_of", "effective_xfrm", "theme_fonts", "ParaInfo",
           "RunInfo", "body_props"]
