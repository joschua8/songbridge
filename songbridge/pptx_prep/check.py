"""Fertige Datei mit dem Original vergleichen: Was ist anders, auf welcher Folie, und wie sieht es vorher/nachher aus?

Unabhängig von der Aufbereitung selbst. Benutzt von der App („Abweichungen anzeigen“) und von tests/check_pptx.py.
"""

from __future__ import annotations

import base64
import io
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree
from PIL import Image, ImageChops, ImageStat

from songbridge import fonts, i18n

from . import backends
from .embedded import EmbeddedFonts
from .ooxml import Package, findall, q
from .report import STRONG_SHRINK

VISIBLE_DIFF = 12          # ab dieser mittleren Abweichung (0–255) gilt eine Folie als sichtbar anders


@dataclass
class Finding:
    text: str
    slide: int | None = None     # Nummer in der fertigen Datei; None = betrifft die ganze Datei
    error: bool = True           # False = Hinweis
    flag: bool = True            # Folie gilt deswegen als auffällig (False: nur dazuschreiben, kommt auf vielen vor)

    def __str__(self) -> str:
        return i18n.t("pptxCheck.onSlide", slide=self.slide, text=self.text) if self.slide else self.text


@dataclass
class Pair:
    """Eine Folie der fertigen Datei und die Originalfolie, aus der sie entstanden ist."""
    original: int
    result: int
    before: Image.Image
    after: Image.Image
    diff: float
    split: bool = False    # aus einer animierten Folie entstanden, Vergleich nur ungefähr
    last: bool = True      # letzter Schritt der Animation (zeigt meist alles)


# ------------------------------------------------------------------ Struktur und Text


def _norm(text: str) -> str:
    return " ".join(text.replace("\u00a0", " ").replace("\u000b", " ").split())


def slide_texts(root) -> set[str]:
    """Alle Absätze einer Folie (Textfelder, Tabellen, Gruppen), Zeilenumbrüche als Leerzeichen."""
    out = set()
    for p in root.iter(q("a:p")):
        text = "".join(" " if el.tag == q("a:br") else (el.text or "") for el in p.iter(q("a:t"), q("a:br")))
        out.add(_norm(text))
    return out - {""}


def slide_map(count: int, splits: list) -> list[list[int]]:
    """Originalfolie (Position) -> Nummern der Ergebnisfolien; animierte Folien werden zu mehreren."""
    steps = {original: n for original, _first, n, *_ in splits}
    out, number = [], 1
    for original in range(1, count + 1):
        n = steps.get(original, 1)
        out.append(list(range(number, number + n)))
        number += n
    return out


def check_package(path: Path) -> list[str]:
    """Ist die Datei in sich heil (alles lesbar, kein Verweis ins Leere)?"""
    errors = []
    with zipfile.ZipFile(path) as z:
        if bad := z.testzip():
            return [i18n.t("pptxCheck.damaged", part=bad)]
        names = z.namelist()
        if len(names) != len(set(names)):
            errors.append(i18n.t("pptxCheck.duplicateParts"))
        for n in names:
            if n.endswith((".xml", ".rels")):
                try:
                    etree.fromstring(z.read(n))
                except etree.XMLSyntaxError as exc:
                    errors.append(i18n.t("pptxCheck.badXml", part=n, error=exc))
    if errors:
        return errors
    pkg = Package.load(path)
    for part in pkg.slides():
        errors += [i18n.t("pptxCheck.missingPart", part=part, target=r.target) for r in pkg.rels(part).values()
                   if not r.external and not pkg.has(r.target)]
    ids = [s.get("id") for s in findall(pkg.xml(pkg.presentation), "p:sldIdLst/p:sldId")]
    if len(ids) != len(set(ids)):
        errors.append(i18n.t("pptxCheck.duplicateIds"))
    return errors


def _boxes(root) -> dict[str, tuple[int, int, int, int]]:
    out = {}
    for sp in findall(root, "p:cSld/p:spTree/p:sp"):
        off, ext, nv = (next(sp.iter(q(t)), None) for t in ("a:off", "a:ext", "p:cNvPr"))
        if off is not None and ext is not None and nv is not None and slide_texts(sp) and ext.get("cx"):
            x, y = int(off.get("x")), int(off.get("y"))
            out[nv.get("id")] = (x, y, x + int(ext.get("cx")), y + int(ext.get("cy")))
    return out


def compare(src: Path, dst: Path, splits: list) -> list[Finding]:
    """Original und Ergebnis vergleichen: Folienzahl, Text, Lage der Textfelder."""
    a, b = Package.load(src), Package.load(dst)
    before, after = a.slides(), b.slides()
    mapping = slide_map(len(before), splits)
    expected = sum(map(len, mapping))
    if len(after) != expected:
        return [Finding(i18n.t("pptxCheck.slideCount", count=len(after), expected=expected))]
    cx, cy = b.slide_size()
    tol = cx // 100
    found = []
    for part, results in zip(before, mapping):
        got = set().union(*(slide_texts(b.xml(after[r - 1])) for r in results))
        found += [Finding(i18n.t("pptxCheck.textLost", text=t[:80]), results[-1])
                  for t in sorted(slide_texts(a.xml(part)) - got)]
        old = _boxes(a.xml(part))
        for sid, (l, t, r, u) in _boxes(b.xml(after[results[-1] - 1])).items():
            was = old.get(sid)
            inside = was is None or (was[0] >= -tol and was[1] >= -tol and was[2] <= cx + tol and was[3] <= cy + tol)
            # Unten darf das Feld einer Beschriftung etwas überstehen, ihr Text bleibt auf der Folie (fit.ensure_fits)
            if inside and (l < -tol or t < -tol or r > cx + tol or u > cy * 1.1):
                found.append(Finding(i18n.t("pptxCheck.outside"), results[-1]))
    return found


def not_fitting(rep) -> list[Finding]:
    return [Finding(i18n.t("pptxCheck.noFit", box=box), s.number)
            for s in rep.slides for box, _factor, fits in s.shrunk if not fits]


def report_notes(rep) -> list[Finding]:
    """Was die Aufbereitung selbst als sichtbare Änderung kennt, je Folie statt zusammengefasst wie im Bericht."""
    out = [Finding(i18n.t("pptxCheck.fontReplaced", source=f["name"], target=f["replacement"]), n, False, False)
           for f in rep.missing for n in f["slides"]]
    out += [Finding(i18n.t("pptxCheck.fontReplaced", source=old, target=new), n, False, False)
            for (old, new), slides in rep.faces.items() for n in slides]
    for s in rep.slides:
        factors = [factor for _box, factor, fits in s.shrunk if fits]
        if factors and min(factors) < STRONG_SHRINK:
            out.append(Finding(i18n.t("pptxCheck.shrunk", percent=round(min(factors) * 100)), s.number, False))
        warnings = [i18n.t("pptxCheck.nowBehind") if "ist jetzt im Hintergrund" in w else w.removeprefix("Python-Renderer: ")
                    for w in s.warnings]
        out += [Finding(w, s.number, False, False) for w in dict.fromkeys(warnings)]
    return out


# ------------------------------------------------------------------ Bilder


def renderer() -> str:
    return "powerpoint" if backends.powerpoint_available() else "libreoffice" if backends.find_soffice() else ""


def render(path: Path, engine: str, width: int) -> dict[int, Image.Image]:
    """Alle Folien als kleine Bilder; ausgeblendete werden dafür in einer Kopie sichtbar gemacht.

    Eingebettete Schriften, die hier fehlen, bekommt LibreOffice für diesen Lauf dazu: Es liest sie nicht selbst und
    würde das Original sonst mit Ersatzschrift und falschen Umbrüchen zeigen. PowerPoint benutzt sie von sich aus."""
    pkg = Package.load(path)
    for part in pkg.slides():
        pkg.xml(part).attrib.pop("show", None)
    if engine == "libreoffice":
        _loosen_text_boxes(pkg)
    cx, cy = pkg.slide_size()
    with tempfile.TemporaryDirectory(prefix="sb-check-") as tmp:
        copy = Path(tmp) / "folien.pptx"
        pkg.save(copy)
        numbers, height = list(range(1, len(pkg.slides()) + 1)), round(width * cy / cx)
        if engine == "powerpoint":
            return backends.render_powerpoint(copy, numbers, width, height)
        with fonts.temporary(EmbeddedFonts(pkg).missing_files()) as env:
            return backends.render_libreoffice(copy, numbers, width, height, env)


def _loosen_text_boxes(pkg: Package) -> None:
    """Textfelder 0,5 % breiter (unsichtbar wenig): Canva macht sie auf den Punkt genau so breit wie den Text, und
    LibreOffice bricht dann durch Rundung um, wo PowerPoint noch in eine Zeile setzt."""
    for part in pkg.slides():
        for sp in pkg.xml(part).iter(q("p:sp")):
            off, ext = (next(sp.iter(q(t)), None) for t in ("a:off", "a:ext"))
            if off is None or ext is None or not ext.get("cx") or not slide_texts(sp):
                continue
            extra = int(ext.get("cx")) // 200
            off.set("x", str(int(off.get("x")) - extra // 2))
            ext.set("cx", str(int(ext.get("cx")) + extra))


def fonts_missing_before(src: Path, rep, engine: str) -> list[str]:
    """Schriften, mit denen auch das Vorher-Bild nicht stimmt: hier nicht installiert und nicht aus der Datei nutzbar."""
    pkg = Package.load(src)
    embedded = EmbeddedFonts(pkg)
    families = {fonts.norm_family(m["name"]) for m in rep.missing}
    used = {el.get("typeface", "") for name in pkg.order if name.endswith(".xml") and
            name.startswith(("ppt/slides/slide", "ppt/slideLayouts/slide", "ppt/slideMasters/slide", "ppt/theme/theme"))
            for el in pkg.xml(name).iter(q("a:latin"))}
    return sorted(f for f in used if fonts.norm_family(f) in families and not fonts.is_installed(f)
                  and not (f in embedded.typefaces if engine == "powerpoint" else embedded.readable(f)))


def _contrast(im: Image.Image) -> float:
    return ImageStat.Stat(im.convert("L")).stddev[0]


def image_pairs(src: Path, dst: Path, splits: list, engine: str, width: int) -> list[Pair]:
    """Jede Folie der fertigen Datei neben ihrer Originalfolie."""
    # PowerPoint lässt sich nur einmal gleichzeitig fernsteuern, LibreOffice läuft je Datei mit eigenem Profil
    with ThreadPoolExecutor(1 if engine == "powerpoint" else 2) as pool:
        before, after = pool.map(lambda p: render(p, engine, width), (src, dst))
    pairs = []
    for original, results in enumerate(slide_map(len(before), splits), 1):
        for result in results:
            a, b = before[original], after[result]
            small = [im.convert("RGB").resize((160, 90)) for im in (a, b)]
            diff = round(sum(ImageStat.Stat(ImageChops.difference(*small)).mean) / 3, 1)
            pairs.append(Pair(original, result, a, b, diff, len(results) > 1, result == results[-1]))
    return pairs


def image_findings(pairs: list[Pair]) -> list[Finding]:
    """Animationsschritte zählen nicht: Dort fehlt mit Absicht etwas."""
    out = []
    for p in pairs:
        if p.split:
            continue
        if _contrast(p.before) > 15 and _contrast(p.after) < 3:
            out.append(Finding(i18n.t("pptxCheck.empty"), p.result))
        elif p.diff >= VISIBLE_DIFF:
            out.append(Finding(i18n.t("pptxCheck.looksDifferent"), p.result, False))
    return out


# ------------------------------------------------------------------ Für die App


@dataclass
class Result:
    findings: list[Finding]
    pairs: list[Pair] = field(default_factory=list)
    engine: str = ""
    fonts_before: list[str] = field(default_factory=list)   # fehlen auch im Vorher-Bild
    problem: str = ""      # warum es keine Bilder gibt, obwohl ein Programm dafür da ist


def run(src: Path, dst: Path, rep, width: int = 960) -> Result:
    """Alles prüfen; ohne PowerPoint/LibreOffice oder bei Fehlern darin bleiben die Befunde ohne Bilder."""
    engine = renderer()
    broken = check_package(dst)
    if broken:
        return Result([Finding(x) for x in broken], engine=engine)
    res = Result(compare(src, dst, rep.splits) + not_fitting(rep) + report_notes(rep), engine=engine)
    if engine:
        try:
            res.pairs = image_pairs(src, dst, rep.splits, engine, width)
            res.fonts_before = fonts_missing_before(src, rep, engine)
        except Exception as exc:  # noqa: BLE001 – Bilder sind eine Zugabe, die Befunde gelten trotzdem
            res.problem = i18n.t("pptxCheck.noImages", error=exc)
        res.findings += image_findings(res.pairs)
    return res


def _data_url(im: Image.Image) -> str:
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def to_json(res: Result, rep) -> dict:
    """Für die Oberfläche: je Folie Befunde und Bilder, die auffälligsten zuerst."""
    pairs = {p.result: p for p in res.pairs}
    origin = {first + i: (original, count) for original, first, count, *_ in rep.splits for i in range(count)}
    slides, shift = [], 0
    for s in rep.slides:
        n = s.number
        if n in origin:
            original, count = origin[n]
            shift = n - original
        else:
            original, count = n - shift, 1
        found = [f for f in res.findings if f.slide == n]
        p = pairs.get(n)
        slides.append({"slide": n, "original": original, "split": count > 1, "diff": p.diff if p else None,
                       "flagged": any(f.flag for f in found),
                       "findings": [{"text": f.text, "error": f.error} for f in found],
                       "before": _data_url(p.before) if p else "", "after": _data_url(p.after) if p else ""})
    slides.sort(key=lambda x: (not any(f["error"] for f in x["findings"]), not x["flagged"], not x["findings"], x["split"],
                               -(x["diff"] or 0), x["slide"]))
    return {"engine": res.engine, "problem": res.problem, "fontsBefore": res.fonts_before, "slides": slides,
            "general": [f.text for f in res.findings if f.slide is None]}
