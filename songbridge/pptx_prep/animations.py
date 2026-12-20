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
