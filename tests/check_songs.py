"""Echte Lieder prüfen – nur lokal, es wird nichts verändert und nichts verschickt.

    python tests/check_songs.py                                  # Liederdatenbank von SongBridge (~/SongBridge/songs)
    python tests/check_songs.py /pfad/zu/songs                   # anderer Ordner mit .sng-Dateien
    python tests/check_songs.py --library "/pfad/Libraries/Songs"  # zusätzlich: Duplikate in ProPresenter nachprüfen

Wandelt jedes Lied im Speicher um und vergleicht das Ergebnis mit dem Rohtext der Datei: keine Zeile verloren, keine
dazugekommen, alles im richtigen Abschnitt, Reihenfolge und Titelangaben stimmen. Endet mit Code 1 bei Fehlern.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]

from songs import read_pro  # noqa: E402

from songbridge import paths  # noqa: E402
from songbridge.propresenter import export, sync  # noqa: E402
from songbridge.songs.sng import is_sng_label, normalize_newlines, read_sng, read_text  # noqa: E402

EXTRA = ("Blank", "Title")


def _clean(line: str) -> str:
    return line.replace("\u00a0", " ").strip()


def raw_lines(text: str, order: list[str]) -> set[str]:
    """Liedzeilen direkt aus dem Dateitext, ohne den Umweg über parse_sng."""
    out: set[str] = set()
    for block in re.split(r"^-{2,}[ \t]*$", normalize_newlines(text), flags=re.M)[1:]:
        lines = [ln for ln in block.strip("\n").split("\n")]
        if lines and (is_sng_label(lines[0]) or lines[0].strip() in order):
            lines = lines[1:]
        out |= {_clean(ln) for ln in lines if ln.strip() and export.cue_line(ln) is None}
    return out - {""}


def check_song(path: Path, style: export.ExportStyle | None = None) -> tuple[list[str], list[str]]:
    """-> (Fehler, Hinweise) für eine .sng-Datei."""
    errors, hints = [], []
    song = read_sng(path)
    pro = read_pro(export.song_to_pro(song, style or export.ExportStyle(), name=path.stem)[1])
    lyrics = {n: g.lines for n, g in pro.groups.items() if n not in EXTRA}

    want, got = raw_lines(read_text(path), song.order), {ln for lines in lyrics.values() for ln in lines}
    errors += [f"Zeile fehlt: {ln}" for ln in sorted(want - got)]
    errors += [f"Zeile steht nicht im Original: {ln}" for ln in sorted(got - want)]

    sections = {s.label: [_clean(ln) for ln in s.lines if ln.strip() and export.cue_line(ln) is None] for s in song.sections}
    if sorted(sections.values()) != sorted(lyrics.values()):
        errors.append("Zeilen stehen im falschen Abschnitt oder in anderer Folge")
    known = [lbl for lbl in song.order if lbl in sections] or list(sections)
    if [lyrics[n] for n in pro.arrangement if n not in EXTRA] != [sections[lbl] for lbl in known]:
        errors.append("Reihenfolge der Abschnitte stimmt nicht")
    if song.title.strip():
        title = " ".join(pro.groups["Title"].lines) if "Title" in pro.groups else ""
        errors += [f"{what} fehlt auf der Titelfolie" for what, v in
                   (("Titel", song.title), ("Autor", song.author), ("Copyright", song.copyright), ("CCLI-Nummer", song.ccli))
                   if " ".join(_clean(v).split()) not in " ".join(title.split())]

    if missing := [lbl for lbl in dict.fromkeys(song.order) if lbl not in sections]:
        hints.append(f"Reihenfolge nennt Abschnitte ohne Text: {', '.join(missing)}")
    if any(n.endswith("(doppelt)") for n in pro.groups):
        hints.append("Zwei Abschnitte bekommen in ProPresenter denselben Namen")
    if not song.title.strip():
        hints.append("Lied hat keinen Titel")
    if not got:
        hints.append("Lied hat keinen Text")
    if song.lang_count >= 2 and (odd := [n for n, lines in lyrics.items() if len(lines) % song.lang_count]):
        hints.append(f"Zweisprachig, aber Zeilen gehen nicht in Paaren auf: {', '.join(odd)}")
    return errors, hints


def check_duplicates(folder: Path) -> tuple[int, int, list[str]]:
    """Jede gemeldete Duplikat-Gruppe am Text der Dateien nachprüfen. -> (Duplikate, nur gleicher Name, Fehler)."""
    def text(path: str) -> set[str]:
        pro = read_pro(Path(path).read_bytes())
        return {n for name, g in pro.groups.items() if name != "Title" for ln in g.lines if (n := sync.norm_line(ln))}

    errors = []
    groups = sync.find_duplicates([(folder.name, folder)])
    dupes = [g for g in groups if g["kind"] == "duplicate"]
    for g in dupes:
        first, *rest = g["files"]
        errors += [f"„{f['file']}“ ist kein Duplikat von „{first['file']}“" for f in rest if text(f["path"]) != text(first["path"])]
    return len(dupes), len(groups) - len(dupes), errors


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Lied-Konvertierung mit echten Liedern prüfen (nur lokal)")
    default = next((d for d in (paths.DATA_DIR / "songs", Path.home() / "SongBridge" / "songs") if d.is_dir()), None)
    ap.add_argument("songs", nargs="?", type=Path, default=default)
    ap.add_argument("--library", type=Path, help="Ordner der ProPresenter-Lieder-Bibliothek (.pro) für die Duplikat-Prüfung")
    args = ap.parse_args(argv)
    if args.songs is None or not args.songs.is_dir():
        ap.error("Ordner mit den .sng-Dateien angeben")
    files = sorted(args.songs.rglob("*.sng"))
    bad = noted = 0
    for path in files:
        try:
            errors, hints = check_song(path)
        except Exception as exc:  # noqa: BLE001 – ein kaputtes Lied soll die anderen nicht aufhalten
            errors, hints = [f"Absturz beim Umwandeln: {exc!r}"], []
        bad += bool(errors)
        noted += bool(hints)
        for kind, items in (("FEHLER ", errors), ("Hinweis", hints)):
            for x in items:
                print(f"{kind} {path.relative_to(args.songs)}: {x}")
    print(f"\n{len(files)} Lieder geprüft: {len(files) - bad} richtig umgewandelt, {bad} mit Fehlern, {noted} mit Hinweisen.")
    dup_errors: list[str] = []
    if args.library:
        dupes, same_name, dup_errors = check_duplicates(args.library)
        print("\n".join(f"FEHLER  {e}" for e in dup_errors))
        print(f"{dupes} Duplikat-Gruppen nachgeprüft, {len(dup_errors)} falsch. {same_name}× gleicher Name mit anderem Text.")
    return 1 if bad or dup_errors or not files else 0


if __name__ == "__main__":
    raise SystemExit(main())
