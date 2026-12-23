"""Kleine OOXML-Hilfen: .pptx als Paket lesen/schreiben, Beziehungen auflösen, Elemente in Schema-Reihenfolge einfügen.

Bewusst ohne python-pptx: wir brauchen Zugriff auf Master/Layout/Theme und schreiben XML-Teile gezielt neu, alle
anderen Teile (Medien, Notizen, Erweiterungen) bleiben Byte für Byte erhalten.
"""

from __future__ import annotations

import posixpath
import zipfile
from dataclasses import dataclass, field

from lxml import etree

NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "pr": "http://schemas.openxmlformats.org/package/2006/relationships",
    "ct": "http://schemas.openxmlformats.org/package/2006/content-types",
    "a14": "http://schemas.microsoft.com/office/drawing/2010/main",
    "p14": "http://schemas.microsoft.com/office/powerpoint/2010/main",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
}
SVG_NS = "http://schemas.microsoft.com/office/drawing/2016/SVG/main"      # a:ext mit asvg:svgBlip
REL_IMAGE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
REL_LAYOUT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout"
REL_MASTER = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster"
REL_THEME = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme"


def q(tag: str) -> str:
    """„a:srgbClr“ -> „{http://…/main}srgbClr“."""
    prefix, local = tag.split(":", 1)
    return f"{{{NS[prefix]}}}{local}"


def local(el) -> str:
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def find(el, path: str):
    return None if el is None else el.find(path, NS)


def findall(el, path: str) -> list:
    return [] if el is None else el.findall(path, NS)


def xpath(el, path: str) -> list:
    return [] if el is None else el.xpath(path, namespaces=NS)


def int_attr(el, name: str, default: int = 0) -> int:
    if el is None:
        return default
    v = el.get(name)
    try:
        return int(v) if v is not None else default
    except ValueError:
        return default


# Reihenfolge der Kindelemente laut Schema – neue Elemente müssen an der richtigen Stelle stehen,
# sonst meldet PowerPoint die Datei als beschädigt.
FILL_TAGS = ("noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill")
ORDER = {
    "spPr": ("xfrm", "custGeom", "prstGeom", *FILL_TAGS, "ln", "effectLst", "effectDag", "scene3d", "sp3d",
             "extLst"),
    "rPr": ("ln", *FILL_TAGS, "effectLst", "effectDag", "highlight", "uLnTx", "uLn", "uFillTx", "uFill",
            "latin", "ea", "cs", "sym", "hlinkClick", "hlinkMouseOver", "rtl", "extLst"),
    "pPr": ("lnSpc", "spcBef", "spcAft", "buClrTx", "buClr", "buSzTx", "buSzPct", "buSzPts", "buFontTx", "buFont",
            "buNone", "buAutoNum", "buChar", "buBlip", "tabLst", "defRPr", "extLst"),
    "bodyPr": ("prstTxWarp", "noAutofit", "normAutofit", "spAutoFit", "scene3d", "sp3d", "flatTx", "extLst"),
    "txBody": ("bodyPr", "lstStyle", "p"),
}
ORDER["defRPr"] = ORDER["endParaRPr"] = ORDER["rPr"]
for _n in range(1, 10):
    ORDER[f"lvl{_n}pPr"] = ORDER["pPr"]
ORDER["defPPr"] = ORDER["pPr"]
GROUPS = {"fill": set(FILL_TAGS), "autofit": {"noAutofit", "normAutofit", "spAutoFit"},
          "bullet": {"buNone", "buAutoNum", "buChar", "buBlip"}, "geom": {"custGeom", "prstGeom"},
          "buFont": {"buFontTx", "buFont"}, "buClr": {"buClrTx", "buClr"}, "buSz": {"buSzTx", "buSzPct", "buSzPts"}}


def _group_of(name: str) -> set[str]:
    for g in GROUPS.values():
        if name in g:
            return g
    return {name}


def set_child(parent, new_el, prefix: str = "a"):
    """Kind setzen (ersetzt ein vorhandenes gleicher Art, z. B. eine Füllung die andere) in Schema-Reihenfolge."""
    order = ORDER.get(local(parent))
    name = local(new_el)
    same = _group_of(name)
    for c in list(parent):
        if local(c) in same:
            parent.remove(c)
    if not order or name not in order:
        parent.append(new_el)
        return new_el
    rank = order.index(name)
    for i, c in enumerate(parent):
        ln = local(c)
        if ln in order and order.index(ln) > rank:
            parent.insert(i, new_el)
            return new_el
    parent.append(new_el)
    return new_el


def ensure_child(parent, tag: str):
    """Kind holen oder in Schema-Reihenfolge anlegen (tag mit Präfix, z. B. „a:pPr“)."""
    el = parent.find(q(tag))
    if el is None:
        el = etree.Element(q(tag))
        if local(parent) == "p" and tag == "a:pPr":
            parent.insert(0, el)
        elif local(parent) == "r" and tag == "a:rPr":
            parent.insert(0, el)
        else:
            set_child(parent, el)
    return el


# ----------------------------------------------------------------------------- Paket


@dataclass
class Rel:
    id: str
    type: str
    target: str          # aufgelöster Teilname (ohne führenden /) bzw. externe URL
    external: bool = False


@dataclass
class Package:
    """Alle Teile einer .pptx im Speicher. XML-Teile werden bei Bedarf geparst und beim Speichern serialisiert."""
    parts: dict[str, bytes]
    infos: dict[str, zipfile.ZipInfo]
    order: list[str]
    _xml: dict[str, object] = field(default_factory=dict)

    @classmethod
    def load(cls, path) -> "Package":
        with zipfile.ZipFile(path) as z:
            infos = {i.filename: i for i in z.infolist()}
            parts = {n: z.read(n) for n in infos}
            return cls(parts, infos, list(infos))

    def copy(self) -> "Package":
        pkg = Package(dict(self.parts), dict(self.infos), list(self.order))
        for name, tree in self._xml.items():
            pkg.parts[name] = etree.tostring(tree, xml_declaration=True, encoding="UTF-8", standalone=True)
        return pkg

    def xml(self, name: str):
        if name not in self._xml:
            self._xml[name] = etree.fromstring(self.parts[name])
        return self._xml[name]

    def has(self, name: str) -> bool:
        return name in self.parts

    @staticmethod
    def rels_name(part: str) -> str:
        d, f = posixpath.split(part)
        return posixpath.join(d, "_rels", f + ".rels")

    def rels(self, part: str) -> dict[str, Rel]:
        name = self.rels_name(part)
        if name not in self.parts:
            return {}
        out = {}
        base = posixpath.dirname(part)
        for r in self.xml(name):
            ext = r.get("TargetMode") == "External"
            tgt = r.get("Target", "")
            if not ext:
                tgt = tgt.lstrip("/") if tgt.startswith("/") else posixpath.normpath(posixpath.join(base, tgt))
            out[r.get("Id")] = Rel(r.get("Id"), r.get("Type", ""), tgt, ext)
        return out

    def related(self, part: str, rel_type: str) -> str | None:
        for r in self.rels(part).values():
            if r.type == rel_type and not r.external:
                return r.target
        return None

    def target(self, part: str, rid: str) -> str | None:
        r = self.rels(part).get(rid)
        return None if r is None or r.external else r.target

    def add_rel(self, part: str, rel_type: str, target_part: str) -> str:
        name = self.rels_name(part)
        if name not in self.parts:
            root = etree.Element(q("pr:Relationships"), nsmap={None: NS["pr"]})
            self.parts[name] = b""
            self.order.append(name)
            self._xml[name] = root
        root = self.xml(name)
        ids = {r.get("Id") for r in root}
        n = 1
        while f"rId{n}" in ids:
            n += 1
        rid = f"rId{n}"
        rel = etree.SubElement(root, q("pr:Relationship"))
        rel.set("Id", rid)
        rel.set("Type", rel_type)
        rel.set("Target", posixpath.relpath(target_part, posixpath.dirname(part)))
        return rid

    def add_part(self, name: str, data: bytes) -> None:
        if name not in self.parts:
            self.order.append(name)
        self.parts[name] = data
        self._xml.pop(name, None)

    def unique_name(self, pattern: str) -> str:
        """„ppt/media/propresenter_bg{n}.png“ -> erster freier Name."""
        n = 1
        while pattern.format(n=n) in self.parts:
            n += 1
        return pattern.format(n=n)

    def ensure_default_content_type(self, ext: str, ctype: str) -> None:
        root = self.xml("[Content_Types].xml")
        for d in root.findall(q("ct:Default")):
            if d.get("Extension", "").lower() == ext.lower():
                return
        el = etree.Element(q("ct:Default"))
        el.set("Extension", ext)
        el.set("ContentType", ctype)
        root.insert(0, el)

    def save(self, path) -> None:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            # [Content_Types].xml zuerst (manche Programme erwarten das)
            names = sorted(self.order, key=lambda n: n != "[Content_Types].xml")
            for name in names:
                if name in self._xml:
                    data = etree.tostring(self._xml[name], xml_declaration=True, encoding="UTF-8", standalone=True)
                else:
                    data = self.parts[name]
                info = self.infos.get(name)
                if info is not None:
                    zi = zipfile.ZipInfo(name, date_time=info.date_time)
                    zi.compress_type = zipfile.ZIP_STORED if name.lower().endswith((".jpg", ".jpeg", ".png")) \
                        and info.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
                else:
                    zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                    zi.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(zi, data)

    # ------------------------------------------------------------------ Präsentationsstruktur

    @property
    def presentation(self) -> str:
        return "ppt/presentation.xml"

    def slide_size(self) -> tuple[int, int]:
        sz = find(self.xml(self.presentation), "p:sldSz")
        return int_attr(sz, "cx", 12192000), int_attr(sz, "cy", 6858000)

    def slides(self) -> list[str]:
        """Teilnamen der Folien in Präsentationsreihenfolge."""
        pres = self.xml(self.presentation)
        out = []
        for sid in findall(pres, "p:sldIdLst/p:sldId"):
            t = self.target(self.presentation, sid.get(q("r:id")))
            if t:
                out.append(t)
        return out

    def layout_of(self, slide: str) -> str | None:
        return self.related(slide, REL_LAYOUT)

    def master_of(self, layout: str) -> str | None:
        return self.related(layout, REL_MASTER)

    def theme_of(self, master: str) -> str | None:
        return self.related(master, REL_THEME)


@dataclass
class SlideChain:
    """Folie mit Layout, Master und Theme (Vererbungskette)."""
    pkg: Package
    slide: str
    layout: str | None
    master: str | None
    theme: str | None
    number: int = 0

    @classmethod
    def of(cls, pkg: Package, slide: str, number: int = 0) -> "SlideChain":
        layout = pkg.layout_of(slide)
        master = pkg.master_of(layout) if layout else None
        theme = pkg.theme_of(master) if master else None
        return cls(pkg, slide, layout, master, theme, number)

    def parts(self) -> list[str]:
        """Folie, Layout, Master – vom speziellsten zum allgemeinsten."""
        return [p for p in (self.slide, self.layout, self.master) if p]
