"""PowerPoint für den ProPresenter-Import vorbereiten: <name>.pptx -> <name>_propresenter.pptx (+ Bericht).

Ablauf je Datei
  1. Schriften zählen (inkl. Design-Schriften aus dem Theme), fehlende über die Zuordnung ersetzen; Gruppen mit
     Text auflösen.
  2. Je Folie: Textelemente (bleiben bearbeitbar) und Nicht-Text-Elemente trennen.
  3. Eine „Nur-Hintergrund“-Kopie rendern (PowerPoint/COM, LibreOffice oder Python) -> ein Bild je Folie.
  4. Nicht-Text-Elemente entfernen, Bild als unterstes Element einsetzen, Master-Grafiken ausblenden.
  5. Geerbte Textformatierung fest an die Folie schreiben, Autofit einrechnen, mit Ersatzschrift einpassen.
  6. Animationen melden (und Effekte entfernter Formen austragen), Bericht schreiben.
Die Originaldatei wird nie verändert.
"""

from __future__ import annotations

import io
import json
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree

from songbridge import fonts, paths

from . import animations, backends, fit
from .colors import ColorContext, rgb_to_hex
from .embedded import EmbeddedFonts
from .groups import flatten_text_groups
from .ooxml import NS, REL_IMAGE, SVG_NS, Package, SlideChain, find, findall, int_attr, local, q, set_child
from .text import bake_autofit, effective_xfrm, has_text, materialize, ph_of, theme_fonts

CONFIG_FILE = paths.DATA_DIR / "pptx_propresenter.json"


@dataclass
class Options:
    renderer: str = "auto"                 # auto | powerpoint | libreoffice | python
    font_dirs: list[str] | None = None     # None = Schriftordner dieses PCs
    font_map: dict = field(default_factory=dict)   # fehlende Schrift -> Ersatz oder [Kandidaten …]
    min_font_scale: float = 0.5            # Untergrenze beim Verkleinern (Anteil der Originalgröße)
    fit_height_safety: float = 0.85        # Text darf höchstens 85 % der Feldhöhe brauchen (Reserve für ProPresenter)
    fit_width_safety: float = 0.95         # … und 95 % der Breite
    fit_tolerance: float = 0.03
    split_animations: bool = True          # Klick-Animationen -> eine Folie je Schritt
    height_px: int = 1080                  # Bildhöhe; Breite nach Seitenverhältnis (16:9 -> 1920)
    image_format: str = "jpeg"             # jpeg | png
    jpeg_quality: int = 90
    suffix: str = "_propresenter"

    @classmethod
    def load(cls, path: Path | None = None, **overrides) -> "Options":
        """Einstellungen aus JSON (oder YAML, falls PyYAML installiert ist) + Überschreibungen."""
        data: dict = {}
        p = Path(path) if path else CONFIG_FILE
        if p.exists():
            text = p.read_text(encoding="utf-8")
            if p.suffix.lower() in (".yaml", ".yml"):
                try:
                    import yaml
                except ImportError as exc:
                    raise RuntimeError("Für YAML-Einstellungen wird PyYAML benötigt (pip install pyyaml)") from exc
                data = yaml.safe_load(text) or {}
            else:
                data = json.loads(text)
        data.update({k: v for k, v in overrides.items() if v is not None})
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class SlideReport:
    number: int
    origin: str = ""        # „Original 7, Schritt 2/4“ (nur wenn abweichend von der Nummer)
    hidden: bool = False
    bg_image: bool = False                                 # Hintergrundbild eingesetzt
    bg_fixed: bool = False                                 # einfarbiger Hintergrund als feste Farbe geschrieben
    merged: list[str] = field(default_factory=list)       # Namen der zusammengefassten Elemente
    fills_moved: list[str] = field(default_factory=list)  # Textfelder, deren Füllung/Rahmen ins Bild wanderte
    removed_empty: int = 0
    kept_other: list[str] = field(default_factory=list)   # Tabellen, Gruppen mit Text …
    shrunk: list[tuple[str, float, bool]] = field(default_factory=list)   # (Feld, Faktor, passt?)
    resized: list[str] = field(default_factory=list)                     # Felder vergrößert/verbreitert
    autofit: list[tuple[str, float, float]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    animation: str = ""
    animation_removed: int = 0

    @property
    def label(self) -> str:
        return f"{self.number}" + (f" ({self.origin})" if self.origin else "")


@dataclass
class Report:
    source: Path
    target: Path
    renderer: str = ""
    renderer_note: str = ""
    fonts: list[dict] = field(default_factory=list)
    missing: list[dict] = field(default_factory=list)   # sichtbar ersetzte Schriften: {name, replacement, slides, installable}
    faces: dict = field(default_factory=dict)           # nicht installierte Schnitte: {(vorher, nachher): Folien}
    slides: list[SlideReport] = field(default_factory=list)
    general: list[str] = field(default_factory=list)
    unrendered: dict = field(default_factory=dict)   # Folie -> IDs, die der Python-Renderer nicht zeichnen konnte
    splits: list = field(default_factory=list)       # (Original, erste neue Nummer, Schritte, ignoriert, Beschreibung)

    def text(self) -> str:
        from .report import format_report
        return format_report(self)


# ----------------------------------------------------------------------------- Einteilung

TEXT, GRAPHIC, EMPTY_PH, KEEP = "text", "graphic", "empty", "keep"


def _name(el) -> str:
    nv = el.find(".//p:cNvPr", NS)
    return (nv.get("name") if nv is not None else "") or local(el)


def _id(el) -> str:
    nv = el.find(".//p:cNvPr", NS)
    return nv.get("id", "") if nv is not None else ""


def classify(el) -> str:
    n = local(el)
    if n in ("nvGrpSpPr", "grpSpPr", "extLst", ""):
        return ""
    if n == "sp":
        if has_text(el):
            return TEXT
        return EMPTY_PH if ph_of(el) is not None else GRAPHIC
    if n == "graphicFrame":
        uri = (el.find(".//a:graphicData", NS).get("uri", "") if el.find(".//a:graphicData", NS) is not None else "")
        if uri.endswith("/table") or has_text(el) or uri.endswith("/diagram"):
            return KEEP     # Tabelle / SmartArt: bleibt als bearbeitbares Element
        return GRAPHIC      # Diagramm, OLE …
    if n == "grpSp" or n == "AlternateContent":
        return KEEP if has_text(el) else GRAPHIC
    if n in ("pic", "cxnSp", "contentPart"):
        return GRAPHIC
    return GRAPHIC


def _has_visible_fill(sp) -> bool:
    if sp.get("useBgFill") in ("1", "true"):
        return True
    sppr = find(sp, "p:spPr")
    fill = next((c for c in (sppr if sppr is not None else []) if local(c) in
                 ("noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill")), None)
    if fill is not None:
        if local(fill) != "noFill":
            return True
    else:
        ref = find(sp, "p:style/a:fillRef")
        if ref is not None and int_attr(ref, "idx", 0) > 0:
            return True
    ln = find(sppr, "a:ln")
    ln_fill = next((c for c in (ln if ln is not None else []) if local(c) in
                    ("noFill", "solidFill", "gradFill", "pattFill")), None)
    if ln_fill is not None:
        return local(ln_fill) != "noFill"
    ref = find(sp, "p:style/a:lnRef")
    return ref is not None and int_attr(ref, "idx", 0) > 0


def _bbox(pkg, chain, el):
    if local(el) == "graphicFrame":
        xf = find(el, "p:xfrm")
    elif local(el) == "grpSp":
        xf = find(el, "p:grpSpPr/a:xfrm")
    else:
        xf, _own = effective_xfrm(pkg, chain, el) if local(el) == "sp" else (find(el, "p:spPr/a:xfrm"), True)
    off, ext = find(xf, "a:off"), find(xf, "a:ext")
    if off is None or ext is None:
        return None
    x, y = int_attr(off, "x"), int_attr(off, "y")
    return x, y, x + int_attr(ext, "cx"), y + int_attr(ext, "cy")


def _overlap(a, b) -> bool:
    return a is not None and b is not None and a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _shown_design_parts(pkg: Package, chain: SlideChain) -> list[str]:
    """Layout/Master, deren eigene Formen auf der Folie zu sehen sind (Master zuunterst)."""
    if pkg.xml(chain.slide).get("showMasterSp") in ("0", "false") or not chain.layout:
        return []
    parts = [chain.layout]
    if chain.master and pkg.xml(chain.layout).get("showMasterSp") not in ("0", "false"):
        parts.insert(0, chain.master)
    return parts


def _design_text_shapes(pkg: Package, part: str) -> list:
    """Textfelder (keine Platzhalter) direkt auf Layout/Master, z. B. ein Motto oben rechts."""
    tree = find(pkg.xml(part), "p:cSld/p:spTree")
    return [el for el in (tree if tree is not None else []) if classify(el) == TEXT and ph_of(el) is None]


def _adopt_design_text(pkg: Package, chain: SlideChain) -> list[str]:
    """Text vom Layout/Master als bearbeitbares Textfeld auf die Folie holen (sonst landet er im Hintergrundbild).
    -> Namen der übernommenen Felder."""
    from copy import deepcopy
    sld = pkg.xml(chain.slide)
    tree = find(sld, "p:cSld/p:spTree")
    ids = [int(x.get("id")) for x in tree.iter(q("p:cNvPr")) if (x.get("id") or "").isdigit()]
    next_id = max(ids + [1]) + 1
    first = next((i for i, el in enumerate(tree) if local(el) not in ("nvGrpSpPr", "grpSpPr")), len(tree))
    names = []
    for part in _shown_design_parts(pkg, chain):
        for el in _design_text_shapes(pkg, part):
            cp = deepcopy(el)
            nv = cp.find(".//p:cNvPr", NS)
            nv.set("id", str(next_id))
            next_id += 1
            for ext in nv.findall(q("a:extLst")):
                nv.remove(ext)
            nvpr = cp.find("p:nvSpPr/p:nvPr", NS)
            if nvpr is not None:
                nvpr.attrib.pop("userDrawn", None)
            tree.insert(first, cp)
            first += 1
            names.append(nv.get("name", ""))
    return names


def _master_has_graphics(pkg: Package, chain: SlideChain) -> bool:
    sld = pkg.xml(chain.slide)
    if sld.get("showMasterSp") in ("0", "false"):
        return False
    parts = [chain.layout] if chain.layout else []
    if chain.layout and chain.master and pkg.xml(chain.layout).get("showMasterSp") not in ("0", "false"):
        parts.append(chain.master)
    for part in parts:
        tree = find(pkg.xml(part), "p:cSld/p:spTree")
        for el in (tree if tree is not None else []):
            k = classify(el)
            if ph_of(el) is not None or local(el) == "nvGrpSpPr":
                continue
            # Text von Layout/Master wird auf die Folie übernommen; nur seine Füllung zählt als Grafik
            if k in (GRAPHIC, KEEP) or (k == TEXT and _has_visible_fill(el)):
                return True
    return False


def _background_is_plain(pkg: Package, chain: SlideChain) -> bool:
    for part in chain.parts():
        bg = find(pkg.xml(part), "p:cSld/p:bg")
        if bg is None:
            continue
        pr = find(bg, "p:bgPr")
        if pr is not None:
            return any(local(c) in ("solidFill", "noFill") for c in pr)
        ref = find(bg, "p:bgRef")
        idx = int_attr(ref, "idx", 0)
        return idx in (0, 1001)  # 1001 = erster Hintergrundstil, im Office-Theme eine Volltonfarbe
    return True


# ----------------------------------------------------------------------------- Schriften


# a:font (Schriften je Schriftsystem im Theme, z. B. Japanisch) bleibt unberührt – nur für andere Schriftsysteme
_TYPEFACE_TAGS = ("latin", "ea", "cs", "sym", "buFont")
_FONT_PARTS = ("ppt/slides/", "ppt/slideLayouts/", "ppt/slideMasters/", "ppt/theme/", "ppt/notesSlides/",
               "ppt/notesMasters/")


def _typeface_elements(pkg: Package):
    for name in pkg.order:
        if name.endswith(".xml") and name.startswith(_FONT_PARTS) and "/_rels/" not in name:
            root = pkg.xml(name)
            for el in root.iter():
                if isinstance(el.tag, str) and el.get("typeface") is not None and \
                        etree.QName(el).namespace == NS["a"] and local(el) in _TYPEFACE_TAGS:
                    yield name, el


def count_fonts(pkg: Package, resolver) -> list[dict]:
    """Alle verwendeten Schriften (Design-Schriften aufgelöst) mit Anzahl und ggf. Ersatz."""
    use = fonts._Usage(resolver)
    for name, el in _typeface_elements(pkg):
        face = el.get("typeface", "")
        if not face.strip():
            continue
        if face.startswith("+") or local(el) in ("ea", "cs"):
            continue   # Theme-Verweis (zählt über die Theme-Schrift) bzw. asiatische/komplexe Schrift
        use.add(face)
    return [{"name": i["name"], "count": i["count"], "installed": i["installed"], "replacement": i["replacement"],
             "reason": i["reason"]} for i in sorted(use.items.values(), key=lambda i: -i["count"])]


def replace_fonts(pkg: Package, resolver) -> set:
    """Fehlende Schriften überall ersetzen. -> Menge der geänderten Elemente."""
    changed = set()
    for _name, el in _typeface_elements(pkg):
        face = el.get("typeface", "")
        if not face.strip() or face.startswith("+"):
            continue
        res = resolver.lookup(face)
        if not res:
            continue
        el.set("typeface", res[1])
        for a in ("panose", "pitchFamily", "charset"):
            el.attrib.pop(a, None)
        changed.add(el)
    return changed


def _use_exact_faces(pkg: Package, parts: list[str]) -> dict[tuple[str, str], list[int]]:
    """Auf den Folien nur Schnitte nennen, die es auf diesem Computer gibt. -> {(vorher, nachher): Foliennummern}"""
    changed: dict[tuple[str, str], list[int]] = {}
    for n, part in enumerate(parts, 1):
        for r in pkg.xml(part).iter(q("a:r"), q("a:fld")):
            rpr = find(r, "a:rPr")
            lat = find(rpr, "a:latin")
            face = lat.get("typeface", "") if lat is not None else ""
            if not face.strip() or face.startswith("+"):
                continue
            bold, italic = (rpr.get(k) in ("1", "true") for k in ("b", "i"))
            new = fonts.exact_face(face, bold, italic)
            if new is None or new == face:
                continue
            for tag in ("a:latin", "a:ea", "a:cs", "a:sym"):
                el = find(rpr, tag)
                if el is not None and el.get("typeface") == face:
                    el.set("typeface", new)
                    for a in ("panose", "pitchFamily", "charset"):
                        el.attrib.pop(a, None)
            slides = changed.setdefault((face, new), [])
            if n not in slides:
                slides.append(n)
    return changed


def _prefer_similar(resolver, embedded: EmbeddedFonts, texts: list) -> None:
    """Für fehlende, aber eingebettete Schriften die installierte Schrift mit den ähnlichsten Zeichenbreiten nehmen."""
    samples: dict[str, list] = {}
    present: list[str] = []
    for paras in texts:
        for run in (r for p in paras for r in p.runs if r.text.strip() and r.typeface):
            if fonts.is_installed(run.typeface):
                present.append(run.typeface)
            else:
                samples.setdefault(resolver.family_key(run.typeface), []).append(
                    (run.text.strip(), run.typeface, run.bold, run.italic))
    for fam, items in samples.items():
        best = embedded.similar(items[:200], list(dict.fromkeys(present)), fit.text_width)
        if best:
            resolver.prefer(fam, best, "ähnliche Zeichenbreite wie die eingebettete Schrift")


def _missing_on_slides(pkg: Package, parts: list[str], resolver, embedded: EmbeddedFonts) -> list[dict]:
    """Fehlende Schriften, die auf den Folien wirklich zu sehen sind und deren Ersatz anders aussieht."""
    out: dict[str, dict] = {}
    for n, part in enumerate(parts, 1):
        for r in pkg.xml(part).iter(q("a:r")):
            lat = find(r, "a:rPr/a:latin")
            t = find(r, "a:t")
            face = lat.get("typeface", "") if lat is not None else ""
            if face.startswith("+") or t is None or not (t.text or "").strip():
                continue
            hit = resolver.lookup(face)
            if not hit or fonts.same_metrics(hit[0], hit[1]):
                continue
            key = "".join(c for c in hit[0].casefold() if c.isalnum())   # „AlbraGrotesk“ = „Albra Grotesk“
            item = out.setdefault(key, {"name": hit[0], "replacement": hit[1], "slides": [],
                                           "installable": bool(embedded.installable(hit[0]))})
            if n not in item["slides"]:
                item["slides"].append(n)
    return list(out.values())


# ----------------------------------------------------------------------------- Hauptfunktion


def output_path(src: Path, opts: Options) -> Path:
    return src.with_name(src.stem + opts.suffix + ".pptx")


def prepare(src, dst=None, opts: Options | None = None, log=print) -> Report:
    opts = opts or Options.load()
    src = Path(src)
    dst = Path(dst) if dst else output_path(src, opts)
    if src.resolve() == dst.resolve():
        raise ValueError("Ziel darf nicht die Originaldatei sein")
    if opts.font_dirs is not None:
        fonts.set_font_dirs(opts.font_dirs)
        fit.clear_cache()
    report = Report(src, dst)
    pkg = Package.load(src)
    cx, cy = pkg.slide_size()
    H = int(opts.height_px)
    W = round(H * cx / cy)

    resolver = fonts._Resolver(opts.font_map or None)
    embedded = EmbeddedFonts(pkg)

    # Animationen vorher beschreiben (Originalnummern), dann ggf. in Einzelfolien aufteilen
    described = {part: animations.describe(pkg.xml(part)) for part in pkg.slides()}
    origin: dict[str, str] = {}
    split_first: dict = {}
    split_parts: set[str] = set()
    if opts.split_animations:
        splits = animations.split_slides(pkg)
        split_parts = {p for info in splits for p in info.parts}
        split_first = {info.parts[0]: info for info in splits}
        for info in splits:
            for i, p in enumerate(info.parts, 1):
                origin[p] = f"Original {info.original}, Schritt {i}/{len(info.parts)}"
        if splits:
            log(f"{len(splits)} animierte Folie(n) in Einzelschritte aufgeteilt")
        orig_no = 0
        for p in pkg.slides():
            if p in described:
                orig_no += 1
                if p not in split_parts:
                    origin[p] = f"Original {orig_no}"

    slides = pkg.slides()
    plans = []
    for n, part in enumerate(slides, 1):
        chain = SlideChain.of(pkg, part, n)
        sld = pkg.xml(part)
        sr = SlideReport(n, hidden=sld.get("show") in ("0", "false"))
        adopted = _adopt_design_text(pkg, chain)
        sr.animation_removed += animations.remove_targets(
            sld, flatten_text_groups(find(sld, "p:cSld/p:spTree")))
        o = origin.get(part, "")
        sr.origin = "" if o == f"Original {n}" else o
        report.slides.append(sr)
        if part in split_first:
            info = split_first[part]
            report.splits.append((info.original, n, len(info.parts), info.ignored, described.get(part, "")))
        elif part not in split_parts:
            sr.animation = described.get(part, "")
        tree = find(sld, "p:cSld/p:spTree")
        items = [(el, classify(el)) for el in tree]
        items = [(el, k) for el, k in items if k]
        graphics = [el for el, k in items if k == GRAPHIC]
        filled_text = [el for el, k in items if k == TEXT and _has_visible_fill(el)]
        merge = bool(graphics or filled_text or _master_has_graphics(pkg, chain)
                     or not _background_is_plain(pkg, chain))
        if adopted and not merge:
            sld.set("showMasterSp", "0")     # Layout/Master-Text steht jetzt auf der Folie, nicht doppelt zeigen
        plans.append((n, part, chain, items, merge))

    # ---------------------------------------------- Hintergrund rendern (aus einer Nur-Hintergrund-Kopie)
    merge_numbers = [n for n, *_r, m in plans if m]
    images: dict = {}
    if merge_numbers:
        bg_pkg = pkg.copy()
        for dpart in {p for _n, sp, ch, *_r in plans for p in ch.parts()[1:]}:
            if dpart.startswith(("ppt/slideLayouts/", "ppt/slideMasters/")):
                for el in _design_text_shapes(bg_pkg, dpart):
                    _strip_text(el)          # steht als bearbeitbarer Text auf der Folie
        for n, part, chain, items, merge in plans:
            sld = bg_pkg.xml(part)
            sld.attrib.pop("show", None)              # ausgeblendete Folien trotzdem rendern
            timing = find(sld, "p:timing")
            if timing is not None:
                sld.remove(timing)
            tree = find(sld, "p:cSld/p:spTree")
            for el in list(tree):
                k = classify(el)
                if k in (EMPTY_PH, KEEP):
                    tree.remove(el)
                elif k == TEXT:
                    _strip_text(el)
        images = _render(bg_pkg, [p for n, p, *_r, m in plans if m], merge_numbers, W, H, opts, report)

    # ---------------------------------------------- Folien umbauen
    text_paras: list = []   # (SlideReport, Form, Absätze)
    for (n, part, chain, items, merge), sr in zip(plans, report.slides):
        sld = pkg.xml(part)
        tree = find(sld, "p:cSld/p:spTree")
        ctx = ColorContext.for_chain(chain)
        tfonts = theme_fonts(pkg, chain)
        removed_ids: set[str] = set()
        text_shapes = []
        for el, kind in items:
            if kind == EMPTY_PH:
                tree.remove(el)
                removed_ids.add(_id(el))
                sr.removed_empty += 1
            elif kind == KEEP:
                sr.kept_other.append(_name(el))
                if local(el) == "grpSp":
                    sr.warnings.append(f"Gruppe „{_name(el)}“ enthält Text und bleibt unverändert erhalten "
                                       "(Grafiken darin werden nicht in den Hintergrund übernommen).")
            elif kind == TEXT:
                text_shapes.append(el)

        if merge:
            # Stapelreihenfolge: Grafik über Text?
            order = [(el, k) for el, k in items if k in (TEXT, KEEP, GRAPHIC)]
            for i, (el, k) in enumerate(order):
                if k != GRAPHIC:
                    continue
                gb = _bbox(pkg, chain, el)
                for el2, k2 in order[:i]:
                    if k2 in (TEXT, KEEP) and _overlap(gb, _bbox(pkg, chain, el2)):
                        sr.warnings.append(f"„{_name(el)}“ lag über dem Text „{_name(el2)}“ und ist jetzt im "
                                           "Hintergrund (der Text verdeckt es nun).")
            keep_ids = report.unrendered.get(n, set())
            for el, k in items:
                if k == GRAPHIC and _id(el) in keep_ids:
                    sr.kept_other.append(_name(el))
                    sr.warnings.append(f"„{_name(el)}“ konnte nicht ins Hintergrundbild gerendert werden und bleibt "
                                       "als eigenes Element erhalten (mit PowerPoint-Renderer wäre es im Bild).")
                elif k == GRAPHIC:
                    sr.merged.append(_name(el))
                    removed_ids.add(_id(el))
                    tree.remove(el)
            for el in text_shapes:
                if _has_visible_fill(el):
                    sr.fills_moved.append(_name(el))
                    _remove_shape_fill(el)
            _insert_background(pkg, part, sld, tree, images[n], W, H, opts)
            sld.set("showMasterSp", "0")
            sr.bg_image = True
        else:
            sr.bg_fixed = _fix_plain_background(pkg, chain, sld)

        if removed_ids:
            sr.animation_removed += animations.remove_targets(sld, removed_ids)

        # Text fest formatieren + Autofit einrechnen
        for el in text_shapes:
            paras = materialize(pkg, chain, el, ctx, tfonts)
            baked = bake_autofit(el, paras)
            if baked and (baked[0] < 0.9999 or baked[1] > 0):
                sr.autofit.append((_name(el), baked[0], baked[1]))
            text_paras.append((sr, el, paras))

    # ---------------------------------------------- Schriften ersetzen und einpassen
    def original_width(text, face, size, bold=False, italic=False):
        if fonts.is_installed(face):
            return fit.text_width(text, face, size, bold, italic)
        width = embedded.width(text, face, size, bold, italic)
        if width is None and (hit := resolver.lookup(face)) and fonts.same_metrics(hit[0], hit[1]):
            width = fit.text_width(text, hit[1], size, bold, italic)
        return width

    _prefer_similar(resolver, embedded, [paras for _sr, _el, paras in text_paras])
    report.fonts = count_fonts(pkg, resolver)
    log(f"{len(report.fonts)} Schriften gefunden, {sum(1 for f in report.fonts if not f['installed'])} fehlen")
    report.missing = _missing_on_slides(pkg, [p[1] for p in plans], resolver, embedded)
    originals = [fit.original_layout(el, paras, original_width) if paras else None for _sr, el, paras in text_paras]
    replace_fonts(pkg, resolver)
    report.faces = _use_exact_faces(pkg, [p[1] for p in plans])
    for (sr, el, paras), original in zip(text_paras, originals):
        if not paras:
            continue
        replaced = False
        for p in paras:
            for run in p.runs:
                lat = find(run.rpr, "a:latin") if run.rpr is not None else None
                if lat is not None:
                    new = lat.get("typeface", run.typeface)
                    replaced |= new != run.typeface and not fonts.same_metrics(run.typeface, new)
                    run.typeface = new
        res = fit.ensure_fits(el, paras, (cx, cy), opts.min_font_scale, opts.fit_height_safety,
                              opts.fit_width_safety, original=original, replaced=replaced)
        if res.scale < 0.9999 or not res.fits:
            sr.shrunk.append((_name(el), res.scale, res.fits))
        if res.grown or res.widened:
            sr.resized.append(_name(el))
    for sr, part in zip(report.slides, [p[1] for p in plans]):
        for frame in pkg.xml(part).iter(q("p:graphicFrame")):
            if frame.find(".//a:tbl", NS) is not None:
                scale, grown = fit.fit_table(frame, (cx, cy), theme_fonts(pkg, SlideChain.of(pkg, part)),
                                             opts.fit_height_safety, opts.fit_width_safety, opts.min_font_scale)
                if scale < 0.9999:
                    sr.shrunk.append((_name(frame), scale, True))
                if grown:
                    sr.resized.append(_name(frame))

    hidden = sum(animations.finish_hidden(pkg.xml(p)) for p in slides)
    if hidden:
        log(f"{hidden} Absatz/Absätze in frühen Animationsschritten ausgeblendet")
    pkg.save(dst)
    log(f"Gespeichert: {dst}")
    return report


def _render(bg_pkg: Package, parts: list[str], numbers: list[int], W: int, H: int, opts: Options,
            report: Report) -> dict:
    choice = opts.renderer
    if choice == "auto":
        choice = "powerpoint" if backends.powerpoint_available() else "python"
    warnings: dict[int, list[str]] = {}
    if choice in ("powerpoint", "libreoffice"):
        with tempfile.TemporaryDirectory(prefix="sb-bg-") as tmp:
            path = Path(tmp) / "hintergrund.pptx"
            _use_fallback_images(bg_pkg, parts)
            bg_pkg.save(path)
            try:
                imgs = (backends.render_powerpoint if choice == "powerpoint" else backends.render_libreoffice)(
                    path, numbers, W, H)
                report.renderer = {"powerpoint": "PowerPoint (COM)", "libreoffice": "LibreOffice"}[choice]
                return imgs
            except RuntimeError as exc:
                report.renderer_note = f"{choice} nicht nutzbar ({exc}) – Python-Renderer verwendet."
    imgs = backends.render_python(bg_pkg, parts, numbers, W, H, warnings, report.unrendered)
    report.renderer = "Python (Pillow)"
    for sr in report.slides:
        for w in warnings.get(sr.number, []):
            sr.warnings.append(f"Python-Renderer: {w}")
    return imgs


def _use_fallback_images(pkg: Package, parts: list[str]) -> None:
    """SVG in Formfüllungen (Canva-Export) durch das mitgelieferte PNG ersetzen. Echte Bilder (p:pic) behalten ihr SVG.

    Auf einem Rechner fehlten im fertigen Hintergrund genau die Formen, deren Füllung zusätzlich als SVG vorliegt."""
    for part in {p for s in parts for p in SlideChain.of(pkg, s).parts()}:
        for sppr in pkg.xml(part).iter(q("p:spPr")):
            blip = find(sppr, "a:blipFill/a:blip")
            if blip is None or not blip.get(q("r:embed")):
                continue
            lst = find(blip, "a:extLst")
            for ext in list(lst if lst is not None else []):
                if ext.find(f"{{{SVG_NS}}}svgBlip") is not None:
                    lst.remove(ext)
            if lst is not None and not len(lst):
                blip.remove(lst)


def _strip_text(sp) -> None:
    """Text aus einer Form entfernen (Füllung/Rahmen bleiben für das Hintergrundbild)."""
    body = find(sp, "p:txBody")
    if body is None:
        return
    for p in findall(body, "a:p"):
        body.remove(p)
    etree.SubElement(body, q("a:p"))


def _remove_shape_fill(sp) -> None:
    sp.attrib.pop("useBgFill", None)
    sppr = find(sp, "p:spPr")
    set_child(sppr, etree.Element(q("a:noFill")))
    ln = etree.Element(q("a:ln"))
    etree.SubElement(ln, q("a:noFill"))
    set_child(sppr, ln)
    eff = find(sppr, "a:effectLst")
    if eff is not None:
        sppr.remove(eff)
    set_child(sppr, etree.Element(q("a:effectLst")))
    # Stil-Verweise auf Füllung/Linie/Effekt neutralisieren (Schriftfarbe bleibt fest am Text)
    style = find(sp, "p:style")
    if style is not None:
        for tag in ("a:lnRef", "a:fillRef", "a:effectRef"):
            ref = find(style, tag)
            if ref is not None:
                ref.set("idx", "0")


def _fix_plain_background(pkg: Package, chain: SlideChain, sld) -> bool:
    """Einfarbigen Hintergrund (oft Schemafarbe über Theme/Farbzuordnung geerbt) als feste Farbe an die Folie
    schreiben – ProPresenter kennt weder Theme noch clrMapOvr."""
    from .render import Renderer
    fill, _part = Renderer(pkg, chain, 16, 9).background_fill()
    if fill.kind != "solid" or fill.color is None:
        return False
    csld = find(sld, "p:cSld")
    old = find(csld, "p:bg")
    if old is not None:
        csld.remove(old)
    bg = etree.fromstring(f'<p:bg xmlns:p="{NS["p"]}" xmlns:a="{NS["a"]}"><p:bgPr><a:solidFill>'
                          f'<a:srgbClr val="{rgb_to_hex(fill.color)}"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>')
    csld.insert(0, bg)
    return True


def _insert_background(pkg: Package, part: str, sld, tree, image, W: int, H: int, opts: Options) -> None:
    buf = io.BytesIO()
    if opts.image_format == "png":
        image.save(buf, "PNG")
        ext, ctype = "png", "image/png"
    else:
        image.convert("RGB").save(buf, "JPEG", quality=int(opts.jpeg_quality), subsampling=0)
        ext, ctype = "jpeg", "image/jpeg"
    media = pkg.unique_name("ppt/media/propresenter_hintergrund{n}." + ext)
    pkg.add_part(media, buf.getvalue())
    pkg.ensure_default_content_type(ext, ctype)
    rid = pkg.add_rel(part, REL_IMAGE, media)
    cx, cy = pkg.slide_size()
    ids = [int(e.get("id")) for e in sld.iter(q("p:cNvPr")) if (e.get("id") or "").isdigit()]
    new_id = max(ids + [1]) + 1
    pic = etree.fromstring(
        f'<p:pic xmlns:p="{NS["p"]}" xmlns:a="{NS["a"]}" xmlns:r="{NS["r"]}">'
        f'<p:nvPicPr><p:cNvPr id="{new_id}" name="ProPresenter-Hintergrund" '
        f'descr="Hintergrund (Bilder, Formen und Verläufe dieser Folie zusammengefasst)"/>'
        f'<p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
        f'<p:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
        f'<p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')
    pos = 0
    for i, c in enumerate(tree):
        if local(c) in ("nvGrpSpPr", "grpSpPr"):
            pos = i + 1
    tree.insert(pos, pic)
    # Folienhintergrund = mittlere Bildfarbe (falls ein Programm den Hintergrund getrennt übernimmt)
    avg = image.convert("RGB").resize((1, 1), 2).getpixel((0, 0))
    csld = find(sld, "p:cSld")
    old = find(csld, "p:bg")
    if old is not None:
        csld.remove(old)
    bg = etree.fromstring(f'<p:bg xmlns:p="{NS["p"]}" xmlns:a="{NS["a"]}"><p:bgPr><a:solidFill>'
                          f'<a:srgbClr val="{rgb_to_hex([v / 255 for v in avg])}"/></a:solidFill><a:effectLst/>'
                          f'</p:bgPr></p:bg>')
    csld.insert(0, bg)
