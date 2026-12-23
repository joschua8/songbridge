"""Lied-Konvertierung .sng -> .pro: Jede Zeile kommt genau einmal, an der richtigen Stelle und unverändert an.

Die erwarteten Folien stehen ausgeschrieben im Test, damit ein Fehler im Export nicht zugleich die Erwartung ändert.
"""

from __future__ import annotations

import random

import pytest
from songs import read_pro, sng

from songbridge.propresenter.export import ExportStyle, TextStyle, song_to_pro
from songbridge.songs.sng import build_sng, parse_sng, read_sng


def convert(text: str, **style):
    return read_pro(song_to_pro(parse_sng(text), ExportStyle(**style), name="Testlied")[1])


MORGEN = sng("Der Morgen über Köln", [
    ("Verse 1", ["Früh am Morgen geht die Tür,", "Licht fällt auf den Straßenstein.", "Übers Dach ruft leis das Tier,", "und der Tag darf größer sein."]),
    ("Chorus 1", ["Komm, wir gehen los,", "der Weg ist groß."]),
    ("Verse 2", ["Mittags steht die Sonne still,", "Schatten werden kurz und klein."]),
    ("Bridge", ["Bleib noch hier."]),
], order="Verse 1,Chorus 1,Verse 2,Chorus 1,Bridge,Chorus 1", Author="Erika Beispiel", CCLI="1234567",
    **{"(c)": "2026 Beispielverlag"})


def test_every_line_is_in_the_right_group_and_order():
    pro = convert(MORGEN)
    assert pro.name == "Testlied"
    assert {n: g.lines for n, g in pro.groups.items()} == {
        "Blank": [],
        "Title": ["Der Morgen über Köln", "Erika Beispiel", "© 2026 Beispielverlag · CCLI 1234567"],
        "Verse 1": ["Früh am Morgen geht die Tür,", "Licht fällt auf den Straßenstein.", "Übers Dach ruft leis das Tier,", "und der Tag darf größer sein."],
        "Chorus": ["Komm, wir gehen los,", "der Weg ist groß."],
        "Verse 2": ["Mittags steht die Sonne still,", "Schatten werden kurz und klein."],
        "Bridge": ["Bleib noch hier."],
    }


def test_arrangement_follows_verse_order():
    assert convert(MORGEN).arrangement == ["Blank", "Title", "Verse 1", "Chorus", "Verse 2", "Chorus", "Bridge", "Chorus"]


def test_title_author_copyright_and_ccli_number():
    ccli = convert(MORGEN).ccli
    assert (ccli.song_title, ccli.author) == ("Der Morgen über Köln", "Erika Beispiel")
    assert (ccli.copyright_year, ccli.publisher, ccli.song_number) == (2026, "Beispielverlag", 1234567)


def test_translation_stays_below_its_line():
    pro = convert(sng("Zwei Sprachen", [
        ("Verse 1", ["Der Himmel ist weit", "The sky is wide", "Das Feld ist grün", "The field is green", "Der Bach ist kalt", "The brook is cold"]),
    ], LangCount="2"))
    slides = pro.groups["Verse 1"].slides
    assert [ln for s in slides for ln in s] == [
        ("main", "Der Himmel ist weit"), ("trans", "The sky is wide"),
        ("main", "Das Feld ist grün"), ("trans", "The field is green"),
        ("main", "Der Bach ist kalt"), ("trans", "The brook is cold")]
    assert all(s[0][0] == "main" and s[-1][0] == "trans" for s in slides)     # kein Paar über zwei Folien verteilt


@pytest.mark.parametrize("line", [
    "Äpfel, Öl, Übermut und Straße", "Ça va, garçon? Où est l'été", "Łódź, Dvořák, Čeština", "„Komm“, sagt sie – und geht …",
    "It’s ‘quoted’ and “double”", "Pfad C:\\temp {geschweift} 100 %", "Слава і мир", "主は良い", "Tanz 🎶 weiter", "10 000 Gründe",
])
def test_special_characters_survive(line):
    assert convert(sng("Zeichen", [("Verse 1", [line, "zweite Zeile"])])).groups["Verse 1"].lines == [line.replace("\u00a0", " "), "zweite Zeile"]


def test_section_missing_in_verse_order_is_kept():
    pro = convert(sng("Rest", [("Verse 1", ["eins"]), ("Verse 2", ["zwei"])], order="Verse 1"))
    assert pro.groups["Verse 2"].lines == ["zwei"]
    assert pro.arrangement == ["Blank", "Title", "Verse 1"]


def test_unnamed_sections_become_verses_and_chorus():
    text = "#Title=Ohne Namen\n---\nerste Zeile\n---\nalle singen mit\n---\nzweite Zeile\n---\nalle singen mit\n"
    pro = convert(text)
    assert {n: g.lines for n, g in pro.groups.items() if n not in ("Blank", "Title")} == {
        "Verse 1": ["erste Zeile"], "Chorus": ["alle singen mit"], "Verse 2": ["zweite Zeile"]}
    assert pro.arrangement[2:] == ["Verse 1", "Chorus", "Verse 2", "Chorus"]


def test_stage_directions_are_removed_but_sung_brackets_stay():
    pro = convert(sng("Hinweise", [("Chorus 1", ["(2x)", "Wir singen", "(wir singen)", "[Bridge]"])]))
    assert pro.groups["Chorus"].lines == ["Wir singen", "(wir singen)"]


def test_repeated_line_inside_a_section_stays_repeated():
    pro = convert(sng("Kanon", [("Chorus 1", ["Halleluja", "Halleluja", "Halleluja", "wir gehn"])]))
    assert pro.groups["Chorus"].lines == ["Halleluja", "Halleluja", "Halleluja", "wir gehn"]


def test_old_windows_file_without_utf8(tmp_path):
    path = tmp_path / "alt.sng"
    path.write_bytes("#Title=Grüße\r\n---\r\nVerse 1\r\nGrüße für Jörg\r\n".encode("cp1252"))
    pro = read_pro(song_to_pro(read_sng(path), ExportStyle())[1])
    assert pro.groups["Verse 1"].lines == ["Grüße für Jörg"]


def _random_song(rng: random.Random) -> tuple[str, dict[str, list[str]], list[str]]:
    words = "Haus Bäume Straße Öl über Licht, Tal; Weg. Stein! Meer? grün – weiß (leise) Ruf's Çelik ñandú".split()
    names = rng.sample(["Verse 1", "Verse 2", "Verse 3", "Pre-Chorus 1", "Chorus 1", "Chorus 2", "Bridge 1", "Ending 1"], rng.randint(1, 6))
    n = 0
    sections = {}
    for name in names:
        lines = []
        for _ in range(rng.randint(1, 11)):
            n += 1                                   # fortlaufende Nummer: jede Zeile ist eindeutig wiederzufinden
            lines.append(f"{' '.join(rng.choices(words, k=rng.randint(1, 7)))} Z{n}")
        sections[name] = lines
    return sng("Zufall", list(sections.items()), order=",".join(o := names + rng.choices(names, k=3))), sections, o


@pytest.mark.parametrize("style", [
    {}, {"smart_breaks": False}, {"slide_break": "paragraph"}, {"lines_per_slide": 1}, {"lines_per_slide": 7},
    {"title_slide": False, "blank_first": False}, {"outline": True, "shadow": True, "letter_spacing": 2.0, "line_spacing": 1.3},
    {"main": TextStyle(font="Arial", color="#ffcc00")},
], ids=lambda s: ",".join(s) or "standard")
def test_no_setting_loses_doubles_or_moves_a_line(style):
    renamed = {"Pre-Chorus 1": "Pre-Chorus", "Chorus 1": "Chorus", "Bridge 1": "Bridge", "Ending 1": "Outro"}
    for seed in range(25):
        text, sections, order = _random_song(random.Random(seed))
        pro = convert(text, **style)
        lyrics = {n: g.lines for n, g in pro.groups.items() if n not in ("Blank", "Title")}
        assert lyrics == {renamed.get(n, n): lines for n, lines in sections.items()}, f"Lied {seed}"
        assert [a for a in pro.arrangement if a not in ("Blank", "Title")] == [renamed.get(n, n) for n in order]
        limit = style.get("lines_per_slide", 4)
        if style.get("slide_break") != "paragraph":
            assert all(len(s) <= limit for n in lyrics for s in pro.groups[n].slides)


def test_saving_an_edited_song_changes_nothing():
    song = parse_sng(MORGEN)
    again = parse_sng(build_sng(song))
    assert (again.sections, again.order, again.title, again.author, again.copyright, again.ccli) == (
        song.sections, song.order, song.title, song.author, song.copyright, song.ccli)
