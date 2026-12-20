"""Animationen (p:timing) erkennen und – wenn Formen entfernt werden – deren Effekte sauber austragen.

Aufbau für später: `steps()` liefert die Klick-Schritte mit den animierten Formen. Daraus lässt sich eine Option
„Animationsschritte nacheinander erscheinen -> einzelne Folien“ bauen (Folie je Schritt duplizieren und die noch
nicht erschienenen Formen entfernen), ohne den Rest der Verarbeitung zu ändern.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .ooxml import NS, find, local, q

_PRESET_CLASS = {"entr": "Eingang", "exit": "Ausgang", "emph": "Hervorhebung", "path": "Animationspfad",
                 "verb": "Aktion", "mediacall": "Medien"}


@dataclass
class Effect:
    shape_id: str
    preset_class: str       # entr / exit / emph / path …
    preset_id: str
    node_type: str          # clickEffect / withEffect / afterEffect


@dataclass
class Step:
    """Ein Klick-Schritt mit allen Effekten, die dabei (gleichzeitig oder direkt danach) laufen."""
    effects: list[Effect] = field(default_factory=list)


def _effect_nodes(timing):
    for ctn in timing.iter(q("p:cTn")):
        if ctn.get("presetClass"):
            yield ctn


def effects(sld) -> list[Effect]:
    timing = find(sld, "p:timing")
    if timing is None:
        return []
    out = []
    for ctn in _effect_nodes(timing):
        tgt = ctn.find(".//p:spTgt", NS)
        out.append(Effect(tgt.get("spid", "") if tgt is not None else "", ctn.get("presetClass", ""),
                          ctn.get("presetID", ""), ctn.get("nodeType", "")))
    return out


def steps(sld) -> list[Step]:
    out: list[Step] = []
    for eff in effects(sld):
        if eff.node_type == "clickEffect" or not out:
            out.append(Step())
        out[-1].effects.append(eff)
    return out


def describe(sld) -> str:
    effs = effects(sld)
    if not effs:
        return ""
    kinds: dict[str, int] = {}
    for e in effs:
        name = _PRESET_CLASS.get(e.preset_class, e.preset_class)
        kinds[name] = kinds.get(name, 0) + 1
    detail = ", ".join(f"{n}× {k}" for k, n in kinds.items())
    clicks = sum(1 for e in effs if e.node_type == "clickEffect")
    return f"{len(effs)} Effekt(e) ({detail}), {clicks} Klick(s)"


def remove_targets(sld, shape_ids: set[str]) -> int:
    """Effekte, die entfernte Formen animieren, austragen (sonst meldet PowerPoint die Datei als beschädigt).
    -> Anzahl entfernter Effekte."""
    timing = find(sld, "p:timing")
    if timing is None or not shape_ids:
        return 0
    removed = 0
    for ctn in list(_effect_nodes(timing)):
        tgts = {t.get("spid") for t in ctn.iter(q("p:spTgt"))}
        if tgts & shape_ids:
            par = ctn.getparent()
            parent = par.getparent() if par is not None else None
            if parent is not None:
                parent.remove(par)
                removed += 1
                _prune(parent)
    # restliche Verweise (Auslöser, Bauliste)
    for el in list(timing.iter(q("p:spTgt"))):
        if el.get("spid") in shape_ids:
            cond = el.getparent()
            while cond is not None and local(cond) not in ("cond", "par", "seq"):
                cond = cond.getparent()
            if cond is not None and cond.getparent() is not None:
                cond.getparent().remove(cond)
    bld = find(timing, "p:bldLst")
    if bld is not None:
        for b in list(bld):
            if b.get("spid") in shape_ids:
                bld.remove(b)
        if not len(bld):
            timing.remove(bld)
    if not list(_effect_nodes(timing)):
        sld.remove(timing)
    return removed


def _prune(child_lst) -> None:
    """Leere Klick-Gruppen (p:par ohne Kinder) nach oben hin entfernen."""
    node = child_lst
    while node is not None and local(node) == "childTnLst" and not len(node):
        ctn = node.getparent()
        par = ctn.getparent() if ctn is not None else None
        up = par.getparent() if par is not None else None
        if par is None or up is None or local(par) != "par":
            break
        up.remove(par)
        node = up


# ----------------------------------------------------------------------------- Aufteilen in Einzelfolien

HIDE_ATTR = "{urn:songbridge:pptx-prep}hide"     # Markierung an a:p: Absatz in diesem Schritt noch unsichtbar
_CT_SLIDE = "application/vnd.openxmlformats-officedocument.presentationml.slide+xml"
_REL_SLIDE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"
_REL_NOTES = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide"


@dataclass
class _Target:
    spid: str
    paras: tuple[int, int] | None      # Absatzbereich (Absatz-Aufbau) oder None = ganze Form


@dataclass
class SplitInfo:
    original: int                   # Foliennummer im Original
    parts: list[str]                # Teilnamen der Schritt-Folien (erste = ursprüngliche Folie)
    ignored: int = 0                # Hervorhebungen/Pfade, die als Einzelbild nicht darstellbar sind


def _main_seq(timing):
    for ctn in timing.iter(q("p:cTn")):
        if ctn.get("nodeType") == "mainSeq":
            return ctn
    return None


def _click_plan(sld):
    """-> (Ereignisse [(Klick, Klasse, Ziel)], Anzahl Klicks) der Hauptsequenz. Klick 0 = beim Öffnen der Folie."""
    timing = find(sld, "p:timing")
    seq = _main_seq(timing) if timing is not None else None
    if seq is None:
        return [], 0
    events, click = [], 0
    for ctn in seq.iter(q("p:cTn")):
        cls = ctn.get("presetClass")
        if not cls:
            continue
        if ctn.get("nodeType") == "clickEffect":
            click += 1
        tgt = ctn.find(".//p:spTgt", NS)
        if tgt is None:
            continue
        rg = tgt.find("p:txEl/p:pRg", NS)
        paras = (int(rg.get("st", 0)), int(rg.get("end", 0))) if rg is not None else None
        events.append((click, cls, _Target(tgt.get("spid", ""), paras)))
    return events, click


def _visible(events, state: int, spid: str, para: int | None) -> bool:
    """Ist Form (bzw. Absatz) im Zustand `state` (nach so vielen Klicks) zu sehen?"""
    shown = True
    first_entry = None
    for click, cls, t in events:
        if t.spid != spid or cls not in ("entr", "exit"):
            continue
        if t.paras is not None and para is not None and not (t.paras[0] <= para <= t.paras[1]):
            continue
        if t.paras is not None and para is None:
            continue          # Absatz-Aufbau betrifft nur einzelne Absätze, nicht die Form als Ganzes
        if cls == "entr" and first_entry is None:
            first_entry = click
            shown = False
        if click <= state:
            shown = cls == "entr"
    return shown


def split_slides(pkg) -> list[SplitInfo]:
    """Folien mit Klick-Animationen (Eingang/Ausgang) in eine Folie je Klick-Schritt aufteilen.
    Schritt k zeigt genau das, was nach k Klicks zu sehen ist; die Animationen selbst werden entfernt."""
    from copy import deepcopy
    import posixpath
    from lxml import etree

    out: list[SplitInfo] = []
    pres = pkg.xml(pkg.presentation)
    sld_lst = find(pres, "p:sldIdLst")
    ids = [int(s.get("id")) for s in sld_lst]
    next_id = max(ids + [255]) + 1
    for number, part in enumerate(pkg.slides(), 1):
        sld = pkg.xml(part)
        events, clicks = _click_plan(sld)
        if clicks == 0 or not any(cls in ("entr", "exit") and click > 0 for click, cls, _t in events):
            continue
        ignored = sum(1 for _c, cls, _t in events if cls not in ("entr", "exit"))
        template = deepcopy(sld)
        for el in (find(template, "p:timing"),):
            if el is not None:
                template.remove(el)
        parts = [part]
        anchor = next(s for s in sld_lst if pkg.target(pkg.presentation, s.get(q("r:id"))) == part)
        for state in range(clicks + 1):
            if state == 0:
                target_part, root = part, sld
                timing = find(sld, "p:timing")
                if timing is not None:
                    sld.remove(timing)
            else:
                target_part = pkg.unique_name("ppt/slides/slide{n}.xml")
                root = deepcopy(template)
                trans = find(root, "p:transition")
                if trans is not None:
                    root.remove(trans)
                pkg.add_part(target_part, b"")
                pkg._xml[target_part] = root
                for r in pkg.rels(part).values():
                    if r.type == _REL_NOTES:
                        continue
                    rels_root = pkg.xml(pkg.rels_name(part))
                    src_rel = next(x for x in rels_root if x.get("Id") == r.id)
                    if pkg.rels_name(target_part) not in pkg.parts:
                        pkg.add_part(pkg.rels_name(target_part), b"")
                        pkg._xml[pkg.rels_name(target_part)] = etree.Element(q("pr:Relationships"),
                                                                             nsmap={None: NS["pr"]})
                    pkg.xml(pkg.rels_name(target_part)).append(deepcopy(src_rel))
                ct = pkg.xml("[Content_Types].xml")
                ov = etree.SubElement(ct, q("ct:Override"))
                ov.set("PartName", "/" + target_part)
                ov.set("ContentType", _CT_SLIDE)
                rid = pkg.add_rel(pkg.presentation, _REL_SLIDE, target_part)
                sid = etree.Element(q("p:sldId"))
                sid.set("id", str(next_id))
                next_id += 1
                sid.set(q("r:id"), rid)
                anchor.addnext(sid)
                anchor = sid
                parts.append(target_part)
            _apply_state(root, events, state)
        out.append(SplitInfo(number, parts, ignored))
    return out


def _apply_state(root, events, state: int) -> None:
    spids = {t.spid for _c, _k, t in events}
    for cnv in list(root.iter(q("p:cNvPr"))):
        spid = cnv.get("id")
        if spid not in spids:
            continue
        shape = cnv.getparent().getparent()
        if not _visible(events, state, spid, None):
            if shape.getparent() is not None:
                shape.getparent().remove(shape)
            continue
        body = find(shape, "p:txBody")
        if body is None:
            continue
        for i, p in enumerate(body.findall(q("a:p"))):
            if not _visible(events, state, spid, i):
                p.set(HIDE_ATTR, "1")


def finish_hidden(root) -> int:
    """Markierte Absätze unsichtbar machen (Text bleibt für Layout und Einpassen erhalten). -> Anzahl."""
    from lxml import etree

    n = 0
    for p in root.iter(q("a:p")):
        if p.get(HIDE_ATTR) is None:
            continue
        del p.attrib[HIDE_ATTR]
        n += 1
        for clr in p.iter(q("a:srgbClr"), q("a:schemeClr"), q("a:sysClr"), q("a:prstClr"), q("a:scrgbClr")):
            for a in clr.findall(q("a:alpha")):
                clr.remove(a)
            etree.SubElement(clr, q("a:alpha")).set("val", "0")
        ppr = find(p, "a:pPr")
        if ppr is not None and find(ppr, "a:buNone") is None:
            for b in list(ppr):
                if local(b) in ("buChar", "buAutoNum", "buBlip"):
                    ppr.replace(b, etree.Element(q("a:buNone")))
    return n
