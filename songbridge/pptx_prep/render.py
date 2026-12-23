"""Reiner Python-Renderer (Pillow) für die Nicht-Text-Elemente einer Folie.

Unterstützt: Folienhintergrund (Farbe, Verlauf, Bild, Theme-Stil) aus Folie/Layout/Master, Bilder inkl. Zuschnitt
(a:srcRect, auch negativ), SVG und Strecken (a:fillRect), Transparenz (alphaModFix), einfarbige Füllungen, lineare und
runde Verläufe mit Transparenz, Rechtecke, abgerundete Rechtecke, Ellipsen, einfache Vielecke und freie Formen
(custGeom), Linien, Umrisse, äußere Schatten, Drehung, Spiegelung (flipH/flipV), Gruppen und useBgFill.
Was nicht unterstützt wird, landet in `warnings` (für den Bericht).
"""

from __future__ import annotations

import io
import math
import struct
from dataclasses import dataclass, field

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from .colors import RGBA, ColorContext
from .ooxml import NS, SVG_NS, Package, SlideChain, find, findall, int_attr, local, q

EMU_PER_PX_96 = 9525
SS = 2  # Überabtastung für glatte Kanten von Masken


@dataclass
class Fill:
    kind: str                                   # solid, grad, blip, none, bg, unsupported
    color: RGBA | None = None
    stops: list[tuple[float, RGBA]] = field(default_factory=list)
    angle: float = 0.0                          # Grad, im Uhrzeigersinn, 0 = von links nach rechts
    path: str = ""                              # „“ = linear, sonst circle/rect/shape
    scaled: bool = False
    image: str | None = None                    # Teilname des Bildes
    src_rect: tuple[float, float, float, float] = (0, 0, 0, 0)
    fill_rect: tuple[float, float, float, float] = (0, 0, 0, 0)
    tile: bool = False
    alpha: float = 1.0
    gray: bool = False
    bright: float = 0.0
    contrast: float = 0.0
    note: str = ""


def _pct(el, name: str) -> float:
    return int_attr(el, name, 0) / 100000


class Renderer:
    def __init__(self, pkg: Package, chain: SlideChain, width_px: int, height_px: int):
        self.pkg = pkg
        self.chain = chain
        self.ctx = ColorContext.for_chain(chain)
        self.cx, self.cy = pkg.slide_size()
        self.W, self.H = width_px, height_px
        self.scale = width_px / self.cx
        self.warnings: list[str] = []
        self.unrendered: set[str] = set()   # cNvPr-IDs von Folienelementen, die nicht gezeichnet werden konnten
        self._top_id = ""                   # Element der obersten Ebene, das gerade gezeichnet wird
        self._bg: Image.Image | None = None
        theme = pkg.xml(chain.theme) if chain.theme else None
        fmt = find(theme, "a:themeElements/a:fmtScheme")
        self.fill_styles = [c for c in (find(fmt, "a:fillStyleLst") if fmt is not None else []) if isinstance(c.tag, str)]
        self.bg_styles = [c for c in (find(fmt, "a:bgFillStyleLst") if fmt is not None else []) if isinstance(c.tag, str)]
        self.ln_styles = [c for c in (find(fmt, "a:lnStyleLst") if fmt is not None else []) if isinstance(c.tag, str)]
        self.effect_styles = [c for c in (find(fmt, "a:effectStyleLst") if fmt is not None else [])
                              if isinstance(c.tag, str)]

    def warn(self, msg: str) -> None:
        if msg not in self.warnings:
            self.warnings.append(msg)

    # ------------------------------------------------------------------ Füllungen lesen

    def parse_fill(self, fill_el, part: str, ph: RGBA | None = None) -> Fill:
        name = local(fill_el)
        if name == "noFill":
            return Fill("none")
        if name == "solidFill":
            return Fill("solid", color=self.ctx.resolve(fill_el, ph) or (0, 0, 0, 1))
        if name == "gradFill":
            stops = []
            for gs in findall(fill_el, "a:gsLst/a:gs"):
                stops.append((int_attr(gs, "pos", 0) / 100000, self.ctx.resolve(gs, ph) or (0, 0, 0, 1)))
            stops.sort(key=lambda s: s[0])          # Stopps stehen oft unsortiert in der Datei
            lin = find(fill_el, "a:lin")
            path = find(fill_el, "a:path")
            f = Fill("grad", stops=stops)
            if path is not None:
                f.path = path.get("path", "circle")
            else:
                f.angle = int_attr(lin, "ang", 0) / 60000
                f.scaled = (lin.get("scaled") in ("1", "true")) if lin is not None else False
            if not stops:
                return Fill("none")
            return f
        if name == "blipFill":
            blip = find(fill_el, "a:blip")
            rid = blip.get(q("r:embed")) if blip is not None else None
            target = self.pkg.target(part, rid) if rid else None
            if not target:
                # PowerPoint für Mac speichert SVG-Formfüllungen ohne das PNG daneben
                svg = fill_el.find(".//{" + SVG_NS + "}svgBlip")
                rid = svg.get(q("r:embed")) if svg is not None else None
                target = self.pkg.target(part, rid) if rid else None
            if not target:
                return Fill("unsupported", note="Bild ohne eingebettete Datei (verknüpft)")
            src = find(fill_el, "a:srcRect")
            fr = find(fill_el, "a:stretch/a:fillRect")
            f = Fill("blip", image=target,
                     src_rect=tuple(_pct(src, k) for k in ("l", "t", "r", "b")) if src is not None else (0, 0, 0, 0),
                     fill_rect=tuple(_pct(fr, k) for k in ("l", "t", "r", "b")) if fr is not None else (0, 0, 0, 0),
                     tile=find(fill_el, "a:tile") is not None)
            for eff in (blip if blip is not None else []):
                en = local(eff)
                if en == "alphaModFix":
                    f.alpha = int_attr(eff, "amt", 100000) / 100000
                elif en == "grayscl":
                    f.gray = True
                elif en == "lum":
                    f.bright = int_attr(eff, "bright", 0) / 100000
                    f.contrast = int_attr(eff, "contrast", 0) / 100000
                elif en in ("extLst",):
                    continue
                elif en:
                    self.warn(f"Bildeffekt „{en}“ wird nicht nachgebildet")
            return f
        if name == "pattFill":
            fg = self.ctx.resolve(find(fill_el, "a:fgClr"), ph) or (0, 0, 0, 1)
            bg = self.ctx.resolve(find(fill_el, "a:bgClr"), ph) or (1, 1, 1, 1)
            self.warn("Musterfüllung als Mischfarbe angenähert")
            return Fill("solid", color=tuple((a + b) / 2 for a, b in zip(fg, bg)))  # type: ignore[arg-type]
        if name == "grpFill":
            return Fill("none")
        return Fill("unsupported", note=name)

    def first_fill(self, parent, part: str, ph: RGBA | None = None) -> Fill | None:
        for c in (parent if parent is not None else []):
            if local(c) in ("noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill"):
                return self.parse_fill(c, part, ph)
        return None

    def style_fill(self, ref, part: str) -> Fill:
        """fillRef/bgRef: Index in die Füll-Stile des Themes, phClr = Farbe der Referenz."""
        if ref is None:
            return Fill("none")
        idx = int_attr(ref, "idx", 0)
        ph = self.ctx.resolve(ref)
        if idx == 0:
            return Fill("none")
        lst, i = (self.bg_styles, idx - 1001) if idx >= 1001 else (self.fill_styles, idx - 1)
        if 0 <= i < len(lst):
            # Theme-Teil für Bildbeziehungen
            return self.parse_fill(lst[i], self.chain.theme or part, ph)
        return Fill("solid", color=ph or (1, 1, 1, 1))

    def background_fill(self) -> tuple[Fill, str]:
        for part in self.chain.parts():
            bg = find(self.pkg.xml(part), "p:cSld/p:bg")
            if bg is None:
                continue
            pr = find(bg, "p:bgPr")
            if pr is not None:
                return self.first_fill(pr, part) or Fill("none"), part
            ref = find(bg, "p:bgRef")
            if ref is not None:
                return self.style_fill(ref, part), part
        return Fill("solid", color=(1, 1, 1, 1)), self.chain.slide

    # ------------------------------------------------------------------ Füllungen malen

    def paint(self, fill: Fill, w: int, h: int) -> Image.Image | None:
        w, h = max(1, w), max(1, h)
        if fill.kind == "none":
            return None
        if fill.kind == "solid":
            return Image.new("RGBA", (w, h), _rgba8(fill.color))
        if fill.kind == "grad":
            return gradient_image(fill, w, h)
        if fill.kind == "blip":
            return self.blip_image(fill, w, h)
        if fill.kind == "bg":
            bg = self.background()
            return bg.copy()
        self.warn(f"Füllung „{fill.note}“ wird nicht unterstützt")
        return None

    def load_image(self, name: str, size: tuple[float, float] = (0, 0)) -> Image.Image | None:
        """size: so groß wird das ganze Bild gezeichnet (nur für Vektorgrafik wichtig)."""
        data = self.pkg.parts.get(name)
        if data is None:
            return None
        if name.lower().endswith(".emf") and (bitmap := emf_bitmap(data)) is not None:
            return bitmap
        if name.lower().endswith(".svg") and (bitmap := svg_bitmap(data, size)) is not None:
            return bitmap
        if name.lower().endswith((".emf", ".wmf", ".svg")):
            self.warn(f"Bildformat {name.rsplit('.', 1)[-1].upper()} wird im Python-Renderer nicht unterstützt")
            return None
        try:
            # EXIF-Drehung nicht anwenden: PowerPoint schreibt sie beim Einfügen als rot an das Bild
            return Image.open(io.BytesIO(data)).convert("RGBA")
        except Exception:
            self.warn(f"Bild „{name.rsplit('/', 1)[-1]}“ konnte nicht gelesen werden")
            return None

    def blip_image(self, fill: Fill, w: int, h: int) -> Image.Image | None:
        (sl, st, sr, sb), (fl, ft, fr, fb) = fill.src_rect, fill.fill_rect
        im = self.load_image(fill.image or "", (w * (1 - fl - fr) / max(0.01, 1 - sl - sr),
                                                h * (1 - ft - fb) / max(0.01, 1 - st - sb)))
        if im is None:
            return None
        if fill.gray:
            im = Image.merge("RGBA", (*ImageOps.grayscale(im.convert("RGB")).convert("RGB").split(), im.getchannel("A")))
        if fill.bright or fill.contrast:
            im = _bright_contrast(im, fill.bright, fill.contrast)
        out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        if fill.tile:
            tile = im
            for y in range(0, h, max(1, tile.height)):
                for x in range(0, w, max(1, tile.width)):
                    out.alpha_composite(tile, (x, y))
        else:
            out = crop_and_stretch(im, fill.src_rect, fill.fill_rect, w, h)
        if fill.alpha < 1:
            a = out.getchannel("A").point(lambda v: round(v * fill.alpha))
            out.putalpha(a)
        return out

    def background(self) -> Image.Image:
        if self._bg is None:
            fill, part = self.background_fill()
            img = None
            if fill.kind != "none":
                img = self.paint(fill, self.W, self.H) if fill.kind != "bg" else None
            base = Image.new("RGBA", (self.W, self.H), (255, 255, 255, 255))
            if img is not None:
                base.alpha_composite(img)
            self._bg = base
        return self._bg

    # ------------------------------------------------------------------ Elemente

    def render(self, slide_xml=None) -> Image.Image:
        """Ganze Folie ohne Text: Hintergrund, Master-/Layout-Grafiken, Folienelemente."""
        canvas = self.background().copy()
        sld = slide_xml if slide_xml is not None else self.pkg.xml(self.chain.slide)
        show_master = sld.get("showMasterSp") not in ("0", "false")
        if show_master and self.chain.layout:
            lay = self.pkg.xml(self.chain.layout)
            if self.chain.master and lay.get("showMasterSp") not in ("0", "false"):
                self.draw_tree(canvas, find(self.pkg.xml(self.chain.master), "p:cSld/p:spTree"), self.chain.master,
                               _IDENTITY, skip_placeholders=True)
            self.draw_tree(canvas, find(lay, "p:cSld/p:spTree"), self.chain.layout, _IDENTITY,
                           skip_placeholders=True)
        self.draw_tree(canvas, find(sld, "p:cSld/p:spTree"), self.chain.slide, _IDENTITY, skip_placeholders=False)
        return canvas

    def draw_tree(self, canvas, tree, part, tf, skip_placeholders):
        if tree is None:
            return
        top = tf is _IDENTITY and part == self.chain.slide
        for el in tree:
            if top:
                nv = el.find(".//p:cNvPr", NS)
                self._top_id = nv.get("id", "") if nv is not None else ""
            self.draw_element(canvas, el, part, tf, skip_placeholders)
        if top:
            self._top_id = ""

    def not_drawn(self) -> None:
        """Das Element fehlt im Hintergrundbild und muss deshalb als eigenes Element auf der Folie bleiben."""
        if self._top_id:
            self.unrendered.add(self._top_id)

    def draw_element(self, canvas, el, part, tf, skip_placeholders):
        name = local(el)
        if name == "AlternateContent":
            fb = find(el, "mc:Fallback")
            if fb is not None:
                for c in fb:
                    self.draw_element(canvas, c, part, tf, skip_placeholders)
            return
        if name in ("nvGrpSpPr", "grpSpPr", "extLst", ""):
            return
        if skip_placeholders and el.find(".//p:nvPr/p:ph", NS) is not None:
            return
        if name == "grpSp":
            xf = find(el, "p:grpSpPr/a:xfrm")
            if xf is not None and (int_attr(xf, "rot") or xf.get("flipH") == "1" or xf.get("flipV") == "1"):
                self.warn("Gedrehte/gespiegelte Gruppen werden ohne Drehung gezeichnet")
            self.draw_tree(canvas, el, part, _group_tf(tf, xf), skip_placeholders)
            return
        if name == "graphicFrame":
            preview = el.find(".//p:oleObj/p:pic", NS)      # eingebettetes Objekt (PDF, Excel …) bringt ein Vorschaubild mit
            if preview is not None:
                self.draw_element(canvas, preview, part, tf, skip_placeholders)
                return
            self.not_drawn()
            self.warn("Tabellen/Diagramme/SmartArt werden im Python-Renderer nicht gezeichnet")
            return
        if name not in ("sp", "pic", "cxnSp"):
            if name:
                self.warn(f"Element „{name}“ wird nicht unterstützt")
            return
        sppr = find(el, "p:spPr")
        xf = find(sppr, "a:xfrm")
        if xf is None:
            return  # ohne Position (erbt vom Layout) – Platzhalter ohne Inhalt
        off, ext = find(xf, "a:off"), find(xf, "a:ext")
        x0, y0 = tf.apply(int_attr(off, "x"), int_attr(off, "y"))
        w_emu, h_emu = int_attr(ext, "cx") * tf.sx, int_attr(ext, "cy") * tf.sy
        x, y = x0 * self.scale, y0 * self.scale
        w, h = w_emu * self.scale, h_emu * self.scale
        wi, hi = max(1, round(w)), max(1, round(h))
        style = find(el, "p:style")

        # Füllung
        if name == "pic":
            fill = self.parse_fill(find(el, "p:blipFill"), part)
            fill.kind = "blip" if fill.kind == "blip" else fill.kind
            if find(el, "p:blipFill/a:blip") is not None and find(el, "p:blipFill/a:srcRect") is None:
                fill.src_rect = (0, 0, 0, 0)
        elif el.get("useBgFill") in ("1", "true"):
            fill = Fill("bg")
        else:
            fill = self.first_fill(sppr, part)
            if fill is None:
                fill = self.style_fill(find(style, "a:fillRef"), part) if style is not None else Fill("none")
            if name == "cxnSp":
                fill = Fill("none")

        geom = find(sppr, "a:prstGeom")
        prst = geom.get("prst", "rect") if geom is not None else ("custom" if find(sppr, "a:custGeom") is not None
                                                                  else "rect")
        if fill.kind == "unsupported":
            self.not_drawn()
        mask = self.geometry_mask(sppr, prst, wi, hi)

        layer = Image.new("RGBA", (wi, hi), (0, 0, 0, 0))
        if fill.kind == "bg":
            bg = self.background()
            region = bg.crop((round(x), round(y), round(x) + wi, round(y) + hi))
            layer = region.copy()
        else:
            painted = self.paint(fill, wi, hi)
            if painted is not None:
                layer = painted
            elif fill.kind == "blip":
                self.not_drawn()
        if mask is not None:
            layer.putalpha(ImageChops.multiply(layer.getchannel("A"), mask))

        # Umriss
        ln = find(sppr, "a:ln")
        ln_fill = self.first_fill(ln, part) if ln is not None else None
        ln_w = int_attr(ln, "w", -1) if ln is not None else -1
        if ln_fill is None and style is not None:
            ref = find(style, "a:lnRef")
            idx = int_attr(ref, "idx", 0)
            if idx > 0 and idx - 1 < len(self.ln_styles):
                st = self.ln_styles[idx - 1]
                ln_fill = self.first_fill(st, part, self.ctx.resolve(ref))
                if ln_w < 0:
                    ln_w = int_attr(st, "w", 9525)
        if name == "cxnSp" and ln_fill is None:
            ln_fill = Fill("solid", color=(0, 0, 0, 1))
        if ln_fill is not None and ln_fill.kind == "solid":
            lw = max(1, round((ln_w if ln_w > 0 else 9525) * self.scale))
            self.draw_outline(layer, prst, sppr, ln_fill.color, lw, name == "cxnSp", mask)
        elif ln_fill is not None and ln_fill.kind not in ("none",):
            self.warn("Umriss mit Verlauf/Bild wird nicht unterstützt")

        # Spiegeln, Drehen
        if xf.get("flipH") in ("1", "true"):
            layer = ImageOps.mirror(layer)
        if xf.get("flipV") in ("1", "true"):
            layer = ImageOps.flip(layer)
        rot = int_attr(xf, "rot") / 60000
        cxp, cyp = x + w / 2, y + h / 2
        if rot % 360:
            layer = layer.rotate(-rot, resample=Image.BICUBIC, expand=True)
        px, py = round(cxp - layer.width / 2), round(cyp - layer.height / 2)

        # Effekte
        eff = find(sppr, "a:effectLst")
        if eff is None and style is not None:
            ref = find(style, "a:effectRef")
            idx = int_attr(ref, "idx", 0)
            if idx > 0 and idx - 1 < len(self.effect_styles):
                eff = find(self.effect_styles[idx - 1], "a:effectLst")
        if eff is not None:
            for e in eff:
                en = local(e)
                if en == "outerShdw":
                    self.draw_shadow(canvas, layer, px, py, e)
                elif en:
                    self.warn(f"Effekt „{en}“ wird nicht nachgebildet")
        _paste(canvas, layer, px, py)

    # ------------------------------------------------------------------ Geometrie

    def geometry_mask(self, sppr, prst: str, w: int, h: int) -> Image.Image | None:
        if prst == "rect":
            return None
        W, H = w * SS, h * SS
        m = Image.new("L", (W, H), 0)
        d = ImageDraw.Draw(m)
        av = {g.get("name"): g.get("fmla", "") for g in findall(sppr, "a:prstGeom/a:avLst/a:gd")}

        def adj(name, default):
            v = av.get(name, "")
            return int(v.split()[1]) if v.startswith("val ") else default

        if prst in ("ellipse", "flowChartConnector"):
            d.ellipse((0, 0, W - 1, H - 1), fill=255)
        elif prst in ("roundRect", "flowChartAlternateProcess"):
            r = min(W, H) * adj("adj", 16667) / 100000
            d.rounded_rectangle((0, 0, W - 1, H - 1), radius=r, fill=255)
        elif prst == "triangle":
            a = adj("adj", 50000) / 100000
            d.polygon([(W * a, 0), (W, H), (0, H)], fill=255)
        elif prst == "rtTriangle":
            d.polygon([(0, 0), (W, H), (0, H)], fill=255)
        elif prst == "diamond":
            d.polygon([(W / 2, 0), (W, H / 2), (W / 2, H), (0, H / 2)], fill=255)
        elif prst == "parallelogram":
            o = min(W, H) * adj("adj", 25000) / 100000
            d.polygon([(o, 0), (W, 0), (W - o, H), (0, H)], fill=255)
        elif prst in ("star4", "star5", "star6", "star8", "star10", "star12"):
            n = int(prst[4:])
            inner = {4: 0.38, 5: 0.38, 6: 0.5, 8: 0.6, 10: 0.7, 12: 0.75}[n]
            pts = []
            for k in range(2 * n):
                ang = -math.pi / 2 + k * math.pi / n
                rad = 1 if k % 2 == 0 else inner
                pts.append((W / 2 + W / 2 * rad * math.cos(ang), H / 2 + H / 2 * rad * math.sin(ang)))
            d.polygon(pts, fill=255)
        elif prst in ("hexagon", "octagon", "pentagon"):
            n = {"hexagon": 6, "octagon": 8, "pentagon": 5}[prst]
            off = -math.pi / 2 if prst == "pentagon" else (0 if prst == "hexagon" else math.pi / 8)
            d.polygon([(W / 2 + W / 2 * math.cos(off + k * 2 * math.pi / n),
                        H / 2 + H / 2 * math.sin(off + k * 2 * math.pi / n)) for k in range(n)], fill=255)
        elif prst in ("rightArrow", "leftArrow"):
            head = min(W, H * 1.0) * adj("adj2", 50000) / 100000
            t0, t1 = H * (0.5 - adj("adj1", 50000) / 200000), H * (0.5 + adj("adj1", 50000) / 200000)
            pts = [(0, t0), (W - head, t0), (W - head, 0), (W, H / 2), (W - head, H), (W - head, t1), (0, t1)]
            if prst == "leftArrow":
                pts = [(W - x, y) for x, y in pts]
            d.polygon(pts, fill=255)
        elif prst in ("homePlate", "chevron"):
            o = min(W, H) * adj("adj", 50000) / 100000
            pts = [(0, 0), (W - o, 0), (W, H / 2), (W - o, H), (0, H)]
            if prst == "chevron":
                pts.append((o, H / 2))
            d.polygon(pts, fill=255)
        elif prst in ("line", "straightConnector1"):
            return Image.new("L", (w, h), 0)
        elif prst == "custom":
            for polys in self.custom_paths(sppr, W, H):
                # Teilflächen eines Pfads heben sich gegenseitig auf: eine innere Kontur ist ein Loch
                shape = Image.new("1", (W, H), 0)
                for poly in polys:
                    part_mask = Image.new("1", (W, H), 0)
                    ImageDraw.Draw(part_mask).polygon(poly, fill=1)
                    shape = ImageChops.logical_xor(shape, part_mask)
                m.paste(255, mask=shape)
        else:
            self.warn(f"Form „{prst}“ als Rechteck angenähert")
            return None
        return m.resize((w, h), Image.LANCZOS)

    def custom_paths(self, sppr, W, H) -> list[list[list[tuple[float, float]]]]:
        """Je a:path die Liste seiner geschlossenen Konturen."""
        paths: list[list[list[tuple[float, float]]]] = []
        for path in findall(sppr, "a:custGeom/a:pathLst/a:path"):
            pw, ph = int_attr(path, "w", 0) or None, int_attr(path, "h", 0) or None
            sx = W / pw if pw else 1
            sy = H / ph if ph else 1
            polys: list[list[tuple[float, float]]] = []
            cur: list[tuple[float, float]] = []
            for cmd in path:
                pts = [(int_attr(pt, "x") * sx, int_attr(pt, "y") * sy) for pt in findall(cmd, "a:pt")]
                c = local(cmd)
                if c == "moveTo":
                    if len(cur) >= 3:
                        polys.append(cur)
                    cur = pts[:1]
                elif c == "lnTo":
                    cur += pts
                elif c in ("cubicBezTo", "quadBezTo") and cur:
                    p0 = cur[-1]
                    ctrl = [p0, *pts]
                    for i in range(1, 13):
                        cur.append(_bezier(ctrl, i / 12))
                elif c == "arcTo":
                    self.warn("Bögen in freien Formen werden angenähert")
                elif c == "close" and cur:
                    if len(cur) >= 3:
                        polys.append(cur)
                    cur = []
            if len(cur) >= 3:
                polys.append(cur)
            paths.append(polys)
        return paths

    def draw_outline(self, layer, prst, sppr, color, lw, is_line, mask=None):
        w, h = layer.size
        ol = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(ol)
        c = _rgba8(color)
        if is_line or prst in ("line", "straightConnector1"):
            d.line((0, 0, w - 1, h - 1), fill=c, width=lw)
        elif mask is not None:
            # Umriss = Form minus nach innen geschrumpfte Form (passt zu jeder Geometrie)
            size = max(3, (lw // 2) * 2 + 1)
            edge = ImageChops.subtract(mask, mask.filter(ImageFilter.MinFilter(size)))
            ol = Image.new("RGBA", (w, h), c[:3] + (0,))
            ol.putalpha(edge.point(lambda v: round(v * c[3] / 255)))
        else:
            d.rectangle((0, 0, w - 1, h - 1), outline=c, width=lw)
        layer.alpha_composite(ol)

    def draw_shadow(self, canvas, layer, px, py, e):
        color = self.ctx.resolve(e) or (0, 0, 0, 0.35)
        blur = int_attr(e, "blurRad") * self.scale
        dist = int_attr(e, "dist") * self.scale
        ang = math.radians(int_attr(e, "dir") / 60000)
        dx, dy = dist * math.cos(ang), dist * math.sin(ang)
        pad = int(blur * 2) + 2
        a = layer.getchannel("A").point(lambda v: round(v * color[3]))
        sh = Image.new("RGBA", (layer.width + 2 * pad, layer.height + 2 * pad), (0, 0, 0, 0))
        solid = Image.new("RGBA", layer.size, _rgba8((*color[:3], 1)))
        solid.putalpha(a)
        sh.paste(solid, (pad, pad))
        if blur > 0:
            sh = sh.filter(ImageFilter.GaussianBlur(blur / 2))
        _paste(canvas, sh, round(px + dx - pad), round(py + dy - pad))


# ----------------------------------------------------------------------------- Hilfen


@dataclass(frozen=True)
class _TF:
    sx: float = 1.0
    sy: float = 1.0
    tx: float = 0.0
    ty: float = 0.0

    def apply(self, x: float, y: float) -> tuple[float, float]:
        return x * self.sx + self.tx, y * self.sy + self.ty


_IDENTITY = _TF()


def _group_tf(tf: _TF, xf) -> _TF:
    if xf is None:
        return tf
    off, ext = find(xf, "a:off"), find(xf, "a:ext")
    choff, chext = find(xf, "a:chOff"), find(xf, "a:chExt")
    cx, cy = int_attr(ext, "cx", 1), int_attr(ext, "cy", 1)
    ccx, ccy = int_attr(chext, "cx", 0) or cx, int_attr(chext, "cy", 0) or cy
    sx, sy = (cx / ccx if ccx else 1), (cy / ccy if ccy else 1)
    # Kind-Koordinate -> Gruppen-Koordinate -> Eltern-Koordinate
    gx = int_attr(off, "x") - int_attr(choff, "x") * sx
    gy = int_attr(off, "y") - int_attr(choff, "y") * sy
    return _TF(tf.sx * sx, tf.sy * sy, tf.tx + gx * tf.sx, tf.ty + gy * tf.sy)


def _rgba8(c) -> tuple[int, int, int, int]:
    c = c or (0, 0, 0, 1)
    return tuple(max(0, min(255, round(v * 255))) for v in c)  # type: ignore[return-value]


def _paste(canvas: Image.Image, layer: Image.Image, x: int, y: int) -> None:
    """alpha_composite mit Beschneiden an den Folienrändern (auch negative Positionen)."""
    l, t = max(0, x), max(0, y)
    r, b = min(canvas.width, x + layer.width), min(canvas.height, y + layer.height)
    if r <= l or b <= t:
        return
    canvas.alpha_composite(layer.crop((l - x, t - y, r - x, b - y)), (l, t))


_EMF_SETUP = {1, 9, 10, 11, 12, 14, 16, 17, 18, 19, 20, 21, 22, 24, 25, 27, 33, 34, 58, 70, 98}
_EMF_STRETCHDIBITS = 81


def emf_bitmap(data: bytes) -> Image.Image | None:
    """Bild aus einer EMF-Datei, die nur aus einem einzigen, formatfüllenden Bitmap besteht (z. B. die Vorschau
    eines eingebetteten PDFs). Echte Vektorgrafik -> None."""
    try:
        left, top, right, bottom = struct.unpack_from("<4i", data, 8)
        pos, found = 0, None
        while pos < len(data):
            kind, size = struct.unpack_from("<II", data, pos)
            if size < 8:
                return None
            if kind == _EMF_STRETCHDIBITS and found is None:
                found = pos
            elif kind == 70 and data[pos + 12:pos + 16] == b"EMF+":
                return None
            elif kind not in _EMF_SETUP:
                return None
            if kind == 14:
                break
            pos += size
        if found is None:
            return None
        off_bmi, cb_bmi, off_bits, cb_bits = struct.unpack_from("<4I", data, found + 48)
        cx, cy = struct.unpack_from("<2i", data, found + 72)
        if abs(cx) < 0.95 * (right - left) or abs(cy) < 0.95 * (bottom - top):
            return None
        bmi = data[found + off_bmi:found + off_bmi + cb_bmi]
        bits = data[found + off_bits:found + off_bits + cb_bits]
        head = b"BM" + struct.pack("<IHHI", 14 + len(bmi) + len(bits), 0, 0, 14 + len(bmi))
        return Image.open(io.BytesIO(head + bmi + bits)).convert("RGB").convert("RGBA")
    except (struct.error, OSError, ValueError):
        return None


_SVG_MAX = 4096


def svg_bitmap(data: bytes, size: tuple[float, float]) -> Image.Image | None:
    """SVG in der Größe zeichnen, in der es auf der Folie steht. Unlesbar -> None."""
    try:
        import resvg_py
    except ImportError as exc:
        # Nicht still weitermachen: ProPresenter zeigt die Grafik sonst gar nicht
        raise RuntimeError("Für die SVG-Grafiken dieser PowerPoint fehlt das Python-Paket resvg-py. "
                           "Bitte „pip install -r requirements.txt“ ausführen und SongBridge neu starten.") from exc
    try:
        text = data.decode("utf-8-sig")
        fonts = {"skip_system_fonts": "<text" not in text}     # Schriften zu laden dauert, wird selten gebraucht
        im = Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=text, width=64, **fonts))))
        w = max(size[0], size[1] * im.width / im.height, 1)
        w *= min(1, _SVG_MAX / max(w, w * im.height / im.width))
        im = Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=text, width=max(1, round(w)), **fonts))))
        return im.convert("RGBA")
    except (ValueError, OSError):
        return None


def _bezier(pts, t):
    while len(pts) > 1:
        pts = [((1 - t) * a[0] + t * b[0], (1 - t) * a[1] + t * b[1]) for a, b in zip(pts, pts[1:])]
    return pts[0]


def _bright_contrast(im: Image.Image, bright: float, contrast: float) -> Image.Image:
    k = 1 + contrast if contrast <= 0 else 1 / max(0.01, 1 - contrast)

    def f(v):
        x = v / 255 + bright
        x = (x - 0.5) * k + 0.5
        return max(0, min(255, round(x * 255)))
    lut = [f(v) for v in range(256)]
    r, g, b, a = im.split()
    return Image.merge("RGBA", (r.point(lut), g.point(lut), b.point(lut), a))


def crop_and_stretch(im: Image.Image, src_rect, fill_rect, w: int, h: int) -> Image.Image:
    """Bild nach a:srcRect zuschneiden (negativ = Rand hinzufügen) und in die Fläche abzüglich a:fillRect strecken."""
    W, H = im.size
    l, t, r, b = src_rect
    box = (l * W, t * H, W - r * W, H - b * H)
    bw, bh = box[2] - box[0], box[3] - box[1]
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    fl, ft, fr, fb = fill_rect
    dx0, dy0 = fl * w, ft * h
    dw, dh = w * (1 - fl - fr), h * (1 - ft - fb)
    if bw <= 0 or bh <= 0 or dw <= 0 or dh <= 0:
        return out
    # Ausschnitt direkt beim Skalieren (box) – vermeidet doppeltes Resampling; außerhalb = transparent
    il, it = max(0.0, box[0]), max(0.0, box[1])
    ir, ib = min(float(W), box[2]), min(float(H), box[3])
    if ir <= il or ib <= it:
        return out
    sx, sy = dw / bw, dh / bh
    tw, th = max(1, round((ir - il) * sx)), max(1, round((ib - it) * sy))
    part = im.resize((tw, th), Image.LANCZOS, box=(il, it, ir, ib))
    out.alpha_composite(part, (round(dx0 + (il - box[0]) * sx), round(dy0 + (it - box[1]) * sy)))
    return out


def _stop_color(stops, t: float) -> tuple[int, int, int, int]:
    if t <= stops[0][0]:
        return _rgba8(stops[0][1])
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        if t <= p1:
            f = 0 if p1 == p0 else (t - p0) / (p1 - p0)
            return _rgba8(tuple(a + (b - a) * f for a, b in zip(c0, c1)))
    return _rgba8(stops[-1][1])


def gradient_image(fill: Fill, w: int, h: int) -> Image.Image:
    """Verlauf in einer Fläche w×h (ohne Spiegelung/Drehung der Form – die kommt danach)."""
    stops = fill.stops
    if len(stops) == 1:
        return Image.new("RGBA", (w, h), _rgba8(stops[0][1]))
    if fill.path:
        # runder/rechteckiger Pfad-Verlauf: Stopp 0 in der Mitte … 100 % außen (vereinfacht)
        n = 256
        lut = [_stop_color(stops, i / (n - 1)) for i in range(n)]
        if fill.path == "circle":
            dist = Image.radial_gradient("L")   # 256×256, 0 in der Mitte, 255 am Rand (Radius 128)
        else:
            lin = Image.linear_gradient("L").resize((256, 256))
            dx = ImageChops.difference(lin.rotate(90), Image.new("L", (256, 256), 128))
            dy = ImageChops.difference(lin, Image.new("L", (256, 256), 128))
            dist = ImageChops.lighter(dx, dy).point(lambda v: min(255, v * 2))
        chans = [dist.point([lut[min(n - 1, v)][k] for v in range(256)]) for k in range(4)]
        return Image.merge("RGBA", chans).resize((w, h), Image.BICUBIC)
    ang = math.radians(fill.angle % 360)
    ca, sa = math.cos(ang), math.sin(ang)
    if fill.scaled:
        # Winkel bezieht sich auf das Einheitsquadrat und wird mit der Form gestreckt
        ca, sa = ca * w, sa * h
        norm = math.hypot(ca, sa) or 1
        ca, sa = ca / norm, sa / norm
    length = abs(w * ca) + abs(h * sa)
    n = max(2, min(4096, round(length)))
    strip = Image.new("RGBA", (n, 1))
    strip.putdata([_stop_color(stops, i / (n - 1)) for i in range(n)])
    diag = math.ceil(math.hypot(w, h)) + 2
    big = strip.resize((n, diag), Image.NEAREST)
    big = big.rotate(-math.degrees(math.atan2(sa, ca)), resample=Image.BICUBIC, expand=True)
    # Mitte des gedrehten Streifens = Mitte der Form; Länge n passt genau auf die Projektion der Form
    cx, cy = big.width / 2, big.height / 2
    return big.crop((round(cx - w / 2), round(cy - h / 2), round(cx - w / 2) + w, round(cy - h / 2) + h))
