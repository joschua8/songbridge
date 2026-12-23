"""Gruppen mit Text auflösen: Die Kinder kommen einzeln an dieselbe Stelle der Folie.

Text in einer Gruppe ließe sich sonst weder einpassen noch von den Grafiken der Gruppe trennen (Canva-Exporte stecken
fast jeden Text in eine Gruppe). Schriftgrößen bleiben gleich: PowerPoint skaliert sie in Gruppen nicht mit.
"""

from __future__ import annotations

import copy
import math

from .ooxml import FILL_TAGS, find, int_attr, local, q, set_child
from .text import has_text, ph_of

_SHAPES = ("sp", "pic", "cxnSp", "graphicFrame", "grpSp")
_META = ("nvGrpSpPr", "grpSpPr", "extLst")


def _xfrm(el):
    path = {"graphicFrame": "p:xfrm", "grpSp": "p:grpSpPr/a:xfrm"}.get(local(el), "p:spPr/a:xfrm")
    xf = find(el, path)
    return xf if xf is not None and find(xf, "a:off") is not None and find(xf, "a:ext") is not None else None


def _can_flatten(grp) -> bool:
    xf = _xfrm(grp)
    ch = find(xf, "a:chExt")
    if ch is None or find(xf, "a:chOff") is None or not int_attr(ch, "cx") or not int_attr(ch, "cy"):
        return False
    if xf.get("flipV") in ("1", "true"):
        return False                 # stellt Text auf den Kopf
    for c in grp:
        n = local(c)
        if n in _META or not n:
            continue
        if n not in _SHAPES or (_xfrm(c) is None and ph_of(c) is None):
            return False
        if n == "grpSp" and not _can_flatten(c):
            return False
    return True


def _place(child, grp_xf) -> None:
    """Position des Kindes aus Gruppen- in Folienkoordinaten umrechnen (Skalierung, Spiegelung, Drehung)."""
    xf = _xfrm(child)
    if xf is None:
        return
    off, ext = find(xf, "a:off"), find(xf, "a:ext")
    goff, gext, choff, chext = (find(grp_xf, t) for t in ("a:off", "a:ext", "a:chOff", "a:chExt"))
    gw, gh = int_attr(gext, "cx"), int_attr(gext, "cy")
    sx, sy = gw / int_attr(chext, "cx"), gh / int_attr(chext, "cy")
    w, h = int_attr(ext, "cx"), int_attr(ext, "cy")
    # Mitte relativ zur Gruppenmitte
    mx = (int_attr(off, "x") + w / 2 - int_attr(choff, "x")) * sx - gw / 2
    my = (int_attr(off, "y") + h / 2 - int_attr(choff, "y")) * sy - gh / 2
    rot = int_attr(xf, "rot")
    if 45 <= (rot / 60000) % 180 < 135:       # quer gedreht: Breite liegt auf der senkrechten Achse
        sx, sy = sy, sx
    w, h = w * sx, h * sy
    if grp_xf.get("flipH") in ("1", "true"):
        mx, rot = -mx, -rot
        if xf.get("flipH") in ("1", "true"):
            del xf.attrib["flipH"]
        else:
            xf.set("flipH", "1")
    grot = int_attr(grp_xf, "rot")
    a = math.radians(grot / 60000)
    mx, my = mx * math.cos(a) - my * math.sin(a), mx * math.sin(a) + my * math.cos(a)
    rot = (rot + grot) % 21600000
    if rot:
        xf.set("rot", str(rot))
    else:
        xf.attrib.pop("rot", None)
    off.set("x", str(round(int_attr(goff, "x") + gw / 2 + mx - w / 2)))
    off.set("y", str(round(int_attr(goff, "y") + gh / 2 + my - h / 2)))
    ext.set("cx", str(round(w)))
    ext.set("cy", str(round(h)))


def _flatten(grp) -> set[str]:
    parent = grp.getparent()
    grp_xf = _xfrm(grp)
    fill = next((c for c in find(grp, "p:grpSpPr") if local(c) in FILL_TAGS and local(c) != "grpFill"), None)
    ids = {grp.find(".//" + q("p:cNvPr")).get("id", "")}
    for child in list(grp):
        if local(child) not in _SHAPES:
            continue
        _place(child, grp_xf)
        pr = find(child, "p:grpSpPr" if local(child) == "grpSp" else "p:spPr")
        if fill is not None and pr is not None and find(pr, "a:grpFill") is not None:
            set_child(pr, copy.deepcopy(fill))
        grp.addprevious(child)           # Stapelreihenfolge bleibt
        if local(child) == "grpSp":
            ids |= _flatten(child)
    parent.remove(grp)
    return ids


def flatten_text_groups(tree) -> set[str]:
    """Alle Gruppen mit Text direkt auf der Folie auflösen. -> IDs der aufgelösten Gruppen (für Animationen)."""
    ids: set[str] = set()
    for el in list(tree):
        if local(el) == "grpSp" and has_text(el) and _can_flatten(el):
            ids |= _flatten(el)
    return ids
