"""Viele echte PowerPoints auf einmal prüfen – nur lokal, die Originale bleiben unverändert.

    python tests/check_pptx.py ~/Desktop/PowerPoints              # alle .pptx im Ordner (mit Unterordnern)
    python tests/check_pptx.py ~/Desktop/PowerPoints --last 100   # nur die 100 zuletzt geänderten

Bereitet jede Datei wie die App für ProPresenter auf und prüft das Ergebnis: Datei heil, Folienzahl richtig, kein Text
verloren, Text passt mit Reserve ins Feld, nichts ragt aus der Folie. Danach öffnet sich eine Übersicht mit
Vorher/Nachher-Bildern, die auffälligsten Dateien zuerst (Bilder brauchen PowerPoint unter Windows oder LibreOffice).
Neben dem Ordner entsteht „<Ordner>_pruefung“ mit der Übersicht und den fertigen Dateien. Code 1 bei Fehlern.

Ob ProPresenter die Dateien genauso anzeigt, kann nur ProPresenter zeigen: ein paar Dateien von oben dort importieren.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import os
import re
import sys
import tempfile
import webbrowser
import zipfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lxml import etree  # noqa: E402
from PIL import Image, ImageChops, ImageStat  # noqa: E402

from songbridge import fonts, pptx_prep  # noqa: E402
from songbridge.pptx_prep import backends  # noqa: E402
from songbridge.pptx_prep.ooxml import Package, findall, q  # noqa: E402
from songbridge.pptx_prep.report import short_lines  # noqa: E402

THUMB_W = 640
VISIBLE_DIFF = 12          # ab dieser mittleren Abweichung (0–255) gilt eine Folie als sichtbar anders


@dataclass
class Pair:
    original: int
    result: int
    before: str = ""       # Bilddateien relativ zur Übersicht
    after: str = ""
    diff: float = 0.0
    split: bool = False    # aus einer animierten Folie entstanden, Vergleich nur ungefähr


@dataclass
class Check:
    name: str
    out: str = ""
    slides: int = 0
    errors: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    pairs: list[Pair] = field(default_factory=list)

    @property
    def score(self) -> float:
        worst = max((p.diff for p in self.pairs if not p.split), default=0)
        return 1000 * len(self.errors) + 10 * len(self.notes) + worst


# ------------------------------------------------------------------ Prüfungen (unabhängig von der Aufbereitung)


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
            return [f"Datei beschädigt: {bad}"]
        names = z.namelist()
        if len(names) != len(set(names)):
            errors.append("Datei enthält Teile doppelt")
        for n in names:
            if n.endswith((".xml", ".rels")):
                try:
                    etree.fromstring(z.read(n))
                except etree.XMLSyntaxError as exc:
                    errors.append(f"{n} ist kein gültiges XML ({exc})")
    if errors:
        return errors
    pkg = Package.load(path)
    for part in pkg.slides():
        errors += [f"{part} verweist auf fehlenden Teil {r.target}" for r in pkg.rels(part).values()
                   if not r.external and not pkg.has(r.target)]
    ids = [s.get("id") for s in findall(pkg.xml(pkg.presentation), "p:sldIdLst/p:sldId")]
    if len(ids) != len(set(ids)):
        errors.append("Folien-Nummern doppelt vergeben")
    return errors


def _boxes(root) -> dict[str, tuple[int, int, int, int]]:
    out = {}
    for sp in findall(root, "p:cSld/p:spTree/p:sp"):
        off, ext, nv = (next(sp.iter(q(t)), None) for t in ("a:off", "a:ext", "p:cNvPr"))
        if off is not None and ext is not None and nv is not None and slide_texts(sp) and ext.get("cx"):
            x, y = int(off.get("x")), int(off.get("y"))
            out[nv.get("id")] = (x, y, x + int(ext.get("cx")), y + int(ext.get("cy")))
    return out


def compare(src: Path, dst: Path, splits: list) -> list[str]:
    """Original und Ergebnis vergleichen: Folienzahl, Text, Lage der Textfelder."""
    a, b = Package.load(src), Package.load(dst)
    before, after = a.slides(), b.slides()
    mapping = slide_map(len(before), splits)
    expected = sum(map(len, mapping))
    if len(after) != expected:
        return [f"{len(after)} Folien statt {expected}"]
    cx, cy = b.slide_size()
    tol = cx // 100
    errors = []
    for number, (part, results) in enumerate(zip(before, mapping), 1):
        got = set().union(*(slide_texts(b.xml(after[r - 1])) for r in results))
        errors += [f"Folie {number}: Text verloren: „{t[:80]}“" for t in sorted(slide_texts(a.xml(part)) - got)]
        old = _boxes(a.xml(part))
        for sid, (l, t, r, u) in _boxes(b.xml(after[results[-1] - 1])).items():
            was = old.get(sid)
            inside = was is None or (was[0] >= -tol and was[1] >= -tol and was[2] <= cx + tol and was[3] <= cy + tol)
            # Unten darf das Feld einer Beschriftung etwas überstehen, ihr Text bleibt auf der Folie (fit.ensure_fits)
            if inside and (l < -tol or t < -tol or r > cx + tol or u > cy * 1.1):
                errors.append(f"Folie {results[-1]}: ein Textfeld ragt aus der Folie")
    return errors


# ------------------------------------------------------------------ Bilder


def renderer() -> str:
    return "powerpoint" if backends.powerpoint_available() else "libreoffice" if backends.find_soffice() else ""


def render(path: Path, engine: str) -> dict[int, Image.Image]:
    """Alle Folien als kleine Bilder; ausgeblendete werden dafür in einer Kopie sichtbar gemacht."""
    pkg = Package.load(path)
    for part in pkg.slides():
        pkg.xml(part).attrib.pop("show", None)
    cx, cy = pkg.slide_size()
    with tempfile.TemporaryDirectory(prefix="sb-check-") as tmp:
        copy = Path(tmp) / "folien.pptx"
        pkg.save(copy)
        fn = backends.render_powerpoint if engine == "powerpoint" else backends.render_libreoffice
        return fn(copy, list(range(1, len(pkg.slides()) + 1)), THUMB_W, round(THUMB_W * cy / cx))


def _contrast(im: Image.Image) -> float:
    return ImageStat.Stat(im.convert("L")).stddev[0]


def add_images(res: Check, src: Path, dst: Path, splits: list, folder: Path, engine: str) -> None:
    before, after = render(src, engine), render(dst, engine)
    folder.mkdir(parents=True, exist_ok=True)
    for original, results in enumerate(slide_map(len(before), splits), 1):
        result = results[-1]
        a, b = before[original], after[result]
        small = [im.convert("RGB").resize((160, 90)) for im in (a, b)]
        pair = Pair(original, result, split=len(results) > 1,
                    diff=round(sum(ImageStat.Stat(ImageChops.difference(*small)).mean) / 3, 1))
        for im, kind in ((a, "vorher"), (b, "nachher")):
            name = f"{kind}_{original:03}.jpg"
            im.save(folder / name, quality=80)
            setattr(pair, "before" if kind == "vorher" else "after", f"{quote(folder.parent.name)}/{quote(folder.name)}/{name}")
        if not pair.split and _contrast(a) > 15 and _contrast(b) < 3:
            res.errors.append(f"Folie {result} ist nach der Aufbereitung leer")
        res.pairs.append(pair)
    changed = [p.result for p in res.pairs if not p.split and p.diff >= VISIBLE_DIFF]
    if changed:
        res.notes.append(f"Sieht deutlich anders aus als vorher: Folie {', '.join(map(str, changed))}")


# ------------------------------------------------------------------ Ablauf


def check_file(src: Path, name: str, dst: Path, images: Path, engine: str) -> Check:
    res = Check(name)
    digest = hashlib.sha256(src.read_bytes()).digest()
    try:
        opts = pptx_prep.Options.load()
        if not opts.font_map:
            opts.font_map = fonts.load_overrides()
        dst.parent.mkdir(parents=True, exist_ok=True)
        rep = pptx_prep.prepare(src, dst, opts, log=lambda m: None)
    except Exception as exc:  # noqa: BLE001 – ein Absturz ist hier ein Prüfergebnis
        res.errors.append(f"Aufbereitung abgestürzt: {type(exc).__name__}: {exc}")
        return res
    res.out = str(dst)
    res.slides = len(rep.slides)
    if hashlib.sha256(src.read_bytes()).digest() != digest:
        res.errors.append("Originaldatei wurde verändert")
    res.errors += check_package(dst)
    if not res.errors:
        res.errors += compare(src, dst, rep.splits)
    res.errors += [f"Folie {s.number}: Text in „{box}“ passt nicht ins Feld"
                   for s in rep.slides for box, _factor, fits in s.shrunk if not fits]
    res.notes += [x for x in short_lines(rep) if "passt auch verkleinert nicht" not in x]
    if engine and not any("XML" in e or "beschädigt" in e for e in res.errors):
        try:
            add_images(res, src, dst, rep.splits, images, engine)
        except Exception as exc:  # noqa: BLE001
            res.errors.append(f"Ergebnis lässt sich nicht öffnen oder darstellen: {exc}")
    return res


def find_files(folder: Path, last: int | None) -> tuple[list[Path], list[Path]]:
    """-> (.pptx zum Prüfen, übersprungene alte .ppt)"""
    files = [f for f in folder.rglob("*") if f.is_file() and not f.name.startswith(("~$", "."))]
    pptx = [f for f in files if f.suffix.lower() == ".pptx" and not f.stem.endswith("_propresenter")]
    pptx.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    return pptx[:last], [f for f in files if f.suffix.lower() == ".ppt"]


CSS = """:root{color-scheme:light dark}body{font:16px/1.5 system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem}
details{border:1px solid #8885;border-radius:8px;margin:.6rem 0;padding:.6rem 1rem}summary{cursor:pointer;font-weight:600}
.err{color:#d33}.note{color:#b70}.ok{color:#292}.pair{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:1rem 0}
.pair p{grid-column:1/-1;margin:0;font-size:14px}img{width:100%;border:1px solid #8885}li{overflow-wrap:anywhere}"""


def write_overview(results: list[Check], skipped: list[Path], out: Path, engine: str) -> Path:
    esc = html.escape
    bad = sum(bool(r.errors) for r in results)
    noted = sum(bool(r.notes and not r.errors) for r in results)
    parts = [f"<!doctype html><html lang=de><meta charset=utf-8><title>PowerPoint-Prüfung</title><style>{CSS}</style>",
             f"<h1>PowerPoint-Prüfung</h1><p><b>{len(results)} Dateien</b>: <span class=err>{bad} mit Fehlern</span>, "
             f"<span class=note>{noted} zum Ansehen</span>, <span class=ok>{len(results) - bad - noted} unauffällig</span>. "
             "Die auffälligsten stehen oben. Importiere am besten die ersten fünf in ProPresenter; die fertigen Dateien "
             "liegen im Ordner <code>fertig</code>.</p>"]
    if not engine:
        parts.append("<p class=note>Ohne Bilder: Dafür wird PowerPoint (Windows) oder LibreOffice gebraucht.</p>")
    if skipped:
        parts.append(f"<p class=note>Übersprungen (altes Format .ppt): {esc(', '.join(f.name for f in skipped))}</p>")
    for r in results:
        cls, word = ("err", "Fehler") if r.errors else ("note", "ansehen") if r.notes else ("ok", "unauffällig")
        parts.append(f"<details{' open' if r.errors else ''}><summary>{esc(r.name)} · {r.slides} Folien · "
                     f"<span class={cls}>{word}</span></summary><ul>")
        parts += [f"<li class=err>{esc(x)}</li>" for x in r.errors] + [f"<li>{esc(x)}</li>" for x in r.notes]
        parts.append("</ul>")
        for p in sorted(r.pairs, key=lambda p: (p.split, -p.diff)):
            info = "animiert, letzter Schritt" if p.split else f"Abweichung {p.diff:g}"
            parts.append(f"<div class=pair><p>Original-Folie {p.original} → Folie {p.result} ({info})</p>"
                         f"<img loading=lazy alt=vorher src='{p.before}'><img loading=lazy alt=nachher src='{p.after}'></div>")
        parts.append("</details>")
    path = out / "uebersicht.html"
    path.write_text("\n".join(parts), encoding="utf-8")
    return path


def run(folder: Path, out: Path, last: int | None = None, workers: int = 0, log=print) -> list[Check]:
    files, skipped = find_files(folder, last)
    engine = renderer()
    out.mkdir(parents=True, exist_ok=True)
    # PowerPoint lässt sich nur einmal gleichzeitig fernsteuern
    workers = 1 if engine == "powerpoint" else workers or max(1, min(4, (os.cpu_count() or 2) // 2))
    jobs = []
    for n, f in enumerate(files, 1):
        safe = re.sub(r"[^\w .-]", "_", f.stem)[:80]
        stem = f"{n:03} {safe}"
        jobs.append((f, str(f.relative_to(folder)), out / "fertig" / f"{stem}_propresenter.pptx", out / "bilder" / f"{n:03}", engine))
    results = []
    with ProcessPoolExecutor(workers) as pool:
        futures = {pool.submit(check_file, *job): job for job in jobs}
        for done, fut in enumerate(as_completed(futures), 1):
            try:
                r = fut.result()
            except Exception as exc:  # noqa: BLE001 – z. B. Prozess abgestürzt (Speicher)
                r = Check(futures[fut][1], errors=[f"Prüfung abgebrochen: {exc}"])
            results.append(r)
            state = f"{len(r.errors)} Fehler" if r.errors else f"{len(r.notes)} Hinweise" if r.notes else "ok"
            log(f"[{done}/{len(jobs)}] {r.name}: {state}")
    results.sort(key=lambda r: (-r.score, r.name))
    write_overview(results, skipped, out, engine)
    return results


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="PowerPoint-Aufbereitung mit echten Dateien prüfen (nur lokal)")
    ap.add_argument("folder", type=Path, help="Ordner mit den .pptx-Dateien")
    ap.add_argument("--last", type=int, metavar="N", help="nur die N zuletzt geänderten Dateien")
    ap.add_argument("--out", type=Path, help="Zielordner (Standard: <Ordner>_pruefung daneben)")
    ap.add_argument("--workers", type=int, default=0, help="Dateien gleichzeitig")
    ap.add_argument("--no-open", action="store_true", help="Übersicht nicht im Browser öffnen")
    args = ap.parse_args(argv)
    folder = args.folder.expanduser().resolve()
    if not folder.is_dir():
        ap.error(f"Ordner nicht gefunden: {folder}")
    out = (args.out or folder.with_name(folder.name + "_pruefung")).expanduser().resolve()
    if out.is_relative_to(folder):
        ap.error("Der Zielordner darf nicht im geprüften Ordner liegen")
    results = run(folder, out, args.last, args.workers)
    if not results:
        print("Keine .pptx-Dateien gefunden.")
        return 1
    bad = [r for r in results if r.errors]
    for r in bad:
        print(f"\n{r.name}\n" + "\n".join(f"  - {e}" for e in r.errors))
    print(f"\n{len(results)} Dateien geprüft, {len(bad)} mit Fehlern.\nÜbersicht: {out / 'uebersicht.html'}")
    if not args.no_open:
        webbrowser.open((out / "uebersicht.html").as_uri())
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
