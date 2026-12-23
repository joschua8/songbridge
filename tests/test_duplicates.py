"""Duplikat-Suche: Was als Duplikat ausgewiesen wird, muss wirklich dasselbe Lied sein."""

from __future__ import annotations

import random
import shutil

import pytest
from songs import read_pro, sng, write_pro

from songbridge.propresenter.export import ExportStyle, TextStyle
from songbridge.propresenter.sync import find_duplicates

ROT = [("Verse 1", ["rot ist der Morgen", "blau ist das Meer", "grün ist das Feld"]), ("Chorus 1", ["wir gehen los", "wir kommen an"])]
STEIN = [("Verse 1", ["Stein auf Stein", "Haus an Haus", "Tür an Tür"]), ("Chorus 1", ["ganz anderer Text", "völlig verschieden"])]


def groups(folder, kind):
    return [g for g in find_duplicates([("Songs", folder)]) if g["kind"] == kind]


def names(found):
    return [sorted(f["file"] for f in g["files"]) for g in found]


def test_real_copy_is_identical(tmp_path):
    a = write_pro(tmp_path / "Farben.pro", sng("Farben", ROT))
    shutil.copy(a, tmp_path / "Farben (2).pro")
    [g] = groups(tmp_path, "duplicate")
    assert g["status"] == "identical"
    assert [(f["file"], f["keep"]) for f in g["files"]] == [("Farben.pro", True), ("Farben (2).pro", False)]
    assert not groups(tmp_path, "name")


@pytest.mark.parametrize("second", ["Halleluja (2)", "Halleluja - Kopie", "Halleluja copy", "halleluja!"])
def test_same_name_with_other_lyrics_is_never_a_duplicate(tmp_path, second):
    write_pro(tmp_path / "Halleluja.pro", sng("Halleluja", ROT))
    write_pro(tmp_path / f"{second}.pro", sng("Halleluja", STEIN))
    assert not groups(tmp_path, "duplicate")
    [g] = groups(tmp_path, "name")
    assert g["status"] == "text" and len(g["files"]) == 2


def test_same_lyrics_under_another_name(tmp_path):
    write_pro(tmp_path / "Farben.pro", sng("Farben", ROT))
    write_pro(tmp_path / "Der Morgen.pro", sng("Der Morgen", ROT))
    [g] = groups(tmp_path, "duplicate")
    assert g["status"] == "minor"                     # Titelfolie weicht ab, also nicht „identisch“


def test_other_formatting_is_layout_only(tmp_path):
    write_pro(tmp_path / "Farben.pro", sng("Farben", ROT))
    write_pro(tmp_path / "Farben (2).pro", sng("Farben", ROT), ExportStyle(main=TextStyle(font="Arial"), lines_per_slide=1))
    [g] = groups(tmp_path, "duplicate")
    assert g["status"] == "layout"


def test_one_changed_line_is_not_a_duplicate(tmp_path):
    other = [("Verse 1", ["rot ist der Morgen", "blau ist das Meer", "grün ist der Wald"]), ROT[1]]
    write_pro(tmp_path / "Farben.pro", sng("Farben", ROT))
    write_pro(tmp_path / "Farben (2).pro", sng("Farben", other))
    write_pro(tmp_path / "Wald.pro", sng("Wald", other[:1]))
    assert not groups(tmp_path, "duplicate")
    assert names(groups(tmp_path, "name")) == [["Farben (2).pro", "Farben.pro"]]


def test_short_text_needs_the_same_name(tmp_path):
    short = [("Verse 1", ["Amen", "Amen, amen"])]
    for n in ("Amen", "Amen (2)", "Schluss"):
        write_pro(tmp_path / f"{n}.pro", sng("Amen", short))
    assert names(groups(tmp_path, "duplicate")) == [["Amen (2).pro", "Amen.pro"]]


def test_copy_of_a_namesake_does_not_pull_in_the_other_song(tmp_path):
    """„Lied (2)“ ist eine Kopie von „Anders“, „Lied“ aber ein eigenes Lied."""
    write_pro(tmp_path / "Lied.pro", sng("Lied", ROT))
    write_pro(tmp_path / "Lied (2).pro", sng("Lied", STEIN))
    write_pro(tmp_path / "Anders.pro", sng("Lied", STEIN))
    assert names(groups(tmp_path, "duplicate")) == [["Anders.pro", "Lied (2).pro"]]
    assert names(groups(tmp_path, "name")) == [["Lied (2).pro", "Lied.pro"]]


def test_broken_and_textless_files_are_not_called_duplicates(tmp_path):
    write_pro(tmp_path / "Farben.pro", sng("Farben", ROT))
    (tmp_path / "Farben (2).pro").write_bytes(b"\xff\xff kaputt")
    plain = ExportStyle(title_slide=False)
    write_pro(tmp_path / "Bild.pro", sng("", []), plain)
    write_pro(tmp_path / "Video.pro", sng("", []), plain)
    assert not groups(tmp_path, "duplicate")
    [g] = groups(tmp_path, "name")
    assert [bool(f["error"]) for f in g["files"]] == [False, True]


def test_other_library(tmp_path):
    for lib in ("Songs", "Alt"):
        (tmp_path / lib).mkdir()
        write_pro(tmp_path / lib / "Farben.pro", sng("Farben", ROT))
    [g] = find_duplicates([("Alt", tmp_path / "Alt"), ("Songs", tmp_path / "Songs")], preferred="Songs")
    assert next(f for f in g["files"] if f["keep"])["library"] == "Songs"


def _lyrics(path):
    return {ln.casefold() for n, g in read_pro(path.read_bytes()).groups.items() if n != "Title" for ln in g.lines}


@pytest.mark.parametrize("seed", range(8))
def test_random_library_every_claim_is_true_and_none_is_missing(tmp_path, seed):
    """Bibliothek mit Kopien, Umbenennungen, Namensvettern und fast gleichen Liedern, geprüft gegen den echten Text."""
    rng = random.Random(seed)
    words = "Haus Baum Straße Öl über Licht Tal Weg Stein Meer grün weiß leise Ruf Brot Wind".split()
    titles = ["Halleluja", "Amen", "Morgen", "Abend", "Licht", "Weg"]
    n = 0

    def save(title, sections):
        nonlocal n
        n += 1
        name = f"{rng.choice(titles)} ({n})" if rng.random() < .5 else f"Lied {'abcdefghijklmnopqrstuvwxyzäöüß'[n % 30] * (n // 30 + 1)}"
        write_pro(tmp_path / f"{name}.pro", sng(title, sections))

    for _ in range(12):
        sections = [(f"Verse {v}", [" ".join(rng.choices(words, k=4)) for _ in range(4)]) for v in (1, 2)]
        title = rng.choice(titles)
        save(title, sections)
        if rng.random() < .5:
            save(title, sections)                                     # Kopie
        if rng.random() < .5:
            save(rng.choice(titles), sections)                        # Kopie mit anderem Titel
        if rng.random() < .5:
            save(title, [sections[0], ("Verse 2", ["eine neue Zeile", *sections[1][1][1:]])])   # fast gleich

    claimed = set()
    for g in groups(tmp_path, "duplicate"):
        keep = next(f for f in g["files"] if f["keep"])
        for f in g["files"]:
            if f["keep"]:
                continue
            a, b = tmp_path / keep["file"], tmp_path / f["file"]
            assert _lyrics(a) == _lyrics(b), f"{a.name} / {b.name} sind keine Duplikate"
            if f["status"] == "identical":
                pa, pb = read_pro(a.read_bytes()), read_pro(b.read_bytes())
                assert (pa.groups, pa.arrangement) == (pb.groups, pb.arrangement)
        claimed |= {frozenset((x["file"], y["file"])) for x in g["files"] for y in g["files"] if x is not y}
    files = sorted(tmp_path.glob("*.pro"))
    real = {frozenset((a.name, b.name)) for a in files for b in files if a != b and _lyrics(a) == _lyrics(b)}
    assert claimed == real
