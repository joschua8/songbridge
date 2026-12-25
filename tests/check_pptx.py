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
import webbrowser
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from songbridge import fonts, pptx_prep  # noqa: E402
from songbridge.pptx_prep import check  # noqa: E402
from songbridge.pptx_prep.check import check_package, compare, renderer  # noqa: E402
from songbridge.pptx_prep.report import short_lines  # noqa: E402

THUMB_W = 640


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


# ------------------------------------------------------------------ Bilder


def add_images(res: Check, src: Path, dst: Path, splits: list, folder: Path, engine: str) -> None:
    pairs = check.image_pairs(src, dst, splits, engine, THUMB_W)
    folder.mkdir(parents=True, exist_ok=True)
    for p in pairs:
        if not p.last:
            continue
        pair = Pair(p.original, p.result, split=p.split, diff=p.diff)
        for im, kind in ((p.before, "vorher"), (p.after, "nachher")):
            name = f"{kind}_{p.original:03}.jpg"
            im.save(folder / name, quality=80)
            setattr(pair, "before" if kind == "vorher" else "after", f"{quote(folder.parent.name)}/{quote(folder.name)}/{name}")
        res.pairs.append(pair)
    for f in check.image_findings(pairs):
        (res.errors if f.error else res.notes).append(str(f))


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
    broken = check_package(dst)
    res.errors += broken
    if not res.errors:
        res.errors += map(str, compare(src, dst, rep.splits))
    res.errors += map(str, check.not_fitting(rep))
    res.notes += [x for x in short_lines(rep) if "passt auch verkleinert nicht" not in x]
    if engine and not broken:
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
