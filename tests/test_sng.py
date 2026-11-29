"""Characterization tests for the .sng reader/writer (songbridge/songs/sng.py, T05).

They pin today's behaviour of parse_sng, read_sng, build_sng and norm_title, using the fixtures in
tests/fixtures/sng. Expected values were taken from the current implementation.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from songbridge.songs.sng import (
    MANUAL_EDITOR,
    Section,
    Song,
    build_sng,
    norm_title,
    parse_sng,
    read_sng,
    read_text,
)

BOM = "﻿"


def _sng(fixtures_dir: Path, name: str) -> Path:
    return fixtures_dir / "sng" / name


def _labels(song: Song) -> list[str]:
    return [s.label for s in song.sections]


# ------------------------------------------------------------------------------- read_sng: fixtures


def test_read_einsprachig(fixtures_dir: Path) -> None:
    song = read_sng(_sng(fixtures_dir, "einsprachig.sng"))
    assert song.title == "Morgenlicht über dem Feld"
    assert song.author == "Testautor A"
    assert song.ccli == "1000001"
    assert song.copyright == "2026 Testverlag"
    assert song.editor == ""
    assert not song.manual
    assert song.lang_count == 1
    assert song.order == ["Verse 1", "Chorus 1", "Verse 2", "Chorus 1"]
    assert song.sections == [
        Section("Verse 1", ["Früh am Tag erwacht das Land", "Tau liegt still auf Gras und Sand"]),
        Section("Chorus 1", ["Du bist da, du bist nah", "Jeden Morgen neu und klar"]),
        Section("Verse 2", ["Mittags steht die Sonne hoch", "Und dein Friede trägt mich noch"]),
    ]
    assert [s.label for s in song.ordered_sections()] == song.order
    assert list(song.headers) == ["LangCount", "Title", "Author", "CCLI", "(c)", "VerseOrder"]


def test_read_bom_crlf_and_slide_break(fixtures_dir: Path) -> None:
    """UTF-8 with BOM, CRLF line ends, and a "--" slide break inside a section (-> empty line)."""
    song = read_sng(_sng(fixtures_dir, "bom.sng"))
    assert song.title == "Mit BOM und Folienwechsel"
    assert "LangCount" in song.headers  # BOM is not part of the first header key
    assert song.sections == [
        Section("Verse 1", ["Erste Folie, erste Zeile", "Erste Folie, zweite Zeile", "",
                            "Zweite Folie, erste Zeile", "Zweite Folie, zweite Zeile"]),
        Section("Chorus 1", ["Singt und dankt mit frohem Mut", "Alles, was er tut, ist gut"]),
    ]
    assert b"\r\n" in _sng(fixtures_dir, "bom.sng").read_bytes()
    assert not any("\r" in ln for s in song.sections for ln in s.lines)


def test_read_cp1252_fallback(fixtures_dir: Path) -> None:
    song = read_sng(_sng(fixtures_dir, "cp1252.sng"))
    assert song.title == "Altes Lied für Grüße"
    assert song.author == "Käthe Müller"
    assert song.copyright == "© 1998 Testverlag"
    assert song.sections == [
        Section("Verse 1", ["Grüße schick ich übers Meer", "Fröhlich klingt’s von weit her"]),
        Section("Verse 2", ["Süß und leise – Gute Nacht", "Bis der Morgen neu erwacht"]),
    ]


def test_read_umlaute_and_label_without_number(fixtures_dir: Path) -> None:
    song = read_sng(_sng(fixtures_dir, "umlaute.sng"))
    assert song.title == "Größer als die Nacht"
    assert song.author == "Jürgen Weiß"
    assert _labels(song) == ["Verse 1", "Chorus 1", "Bridge"]
    assert song.order == ["Verse 1", "Chorus 1", "Bridge"]
    assert song.sections[2].lines == ["Öffne, Schöpfer, unser Ohr"]
    assert song.sections[1].lines[2] == "Ärger, Müh und Plag"


def test_read_manuell_with_textless_section(fixtures_dir: Path) -> None:
    song = read_sng(_sng(fixtures_dir, "manuell.sng"))
    assert song.editor == MANUAL_EDITOR
    assert song.manual
    assert song.headers["Version"] == "3"
    assert _labels(song) == ["Verse 1", "Chorus 1", "Verse 2", "Instrumental 1"]
    assert song.sections[3].lines == []
    assert song.order == ["Verse 1", "Chorus 1", "Verse 2", "Chorus 1", "Instrumental 1"]


def test_read_zweisprachig(fixtures_dir: Path) -> None:
    song = read_sng(_sng(fixtures_dir, "zweisprachig.sng"))
    assert song.lang_count == 2
    assert song.title == "Brücke aus Licht"
    assert song.sections[0].lines == [
        "Du baust eine Brücke aus Licht",
        "You build a bridge made of light",
        "Und ich gehe und fürchte mich nicht",
        "And I walk on and I'm not afraid",
    ]
    assert len(song.sections[1].lines) == 4


def test_read_text_decodings(tmp_path: Path) -> None:
    p = tmp_path / "x.sng"
    p.write_bytes(b"\xef\xbb\xbf#Title=\xc3\xbc")
    assert read_text(p) == "#Title=ü"
    p.write_bytes(b"#Title=\xfc\x81")  # invalid UTF-8; 0x81 is undefined in cp1252 -> replacement char
    assert read_text(p) == "#Title=ü�"


# ------------------------------------------------------------------------------- parse_sng: edge cases


@pytest.mark.parametrize("text", ["", "   \n\t\n", "\r\n\r\n"])
def test_parse_empty_or_whitespace(text: str) -> None:
    assert parse_sng(text) == Song()


def test_parse_headers_only() -> None:
    song = parse_sng("#Title=Nur Kopf\n#Author= A \n#Kein Gleichheitszeichen\nfreier Text")
    assert song.title == "Nur Kopf"
    assert song.author == "A"  # values are stripped
    assert song.headers == {"Title": "Nur Kopf", "Author": "A"}
    assert song.sections == []


def test_parse_text_without_separator_is_dropped() -> None:
    """Without any "---"/"--" line everything is header area; lyrics there are ignored."""
    assert parse_sng("Text ohne Kopfzeilen\nzweite Zeile").sections == []


def test_parse_missing_headers() -> None:
    song = parse_sng("---\nVerse 1\nZeile\n---\nChorus\nRefrain")
    assert (song.title, song.author, song.ccli, song.copyright, song.editor) == ("", "", "", "", "")
    assert song.lang_count == 1
    assert song.order == []
    assert _labels(song) == ["Verse 1", "Chorus"]
    assert song.ordered_sections() == song.sections


@pytest.mark.parametrize(("value", "expected"), [("abc", 1), ("0", 1), ("-3", 1), ("3", 3), ("", 1)])
def test_parse_langcount(value: str, expected: int) -> None:
    assert parse_sng(f"#LangCount={value}").lang_count == expected


def test_parse_last_duplicate_header_wins() -> None:
    assert parse_sng("#Title=A\n#Title=B").title == "B"


def test_parse_header_lines_after_first_separator_are_lyrics() -> None:
    song = parse_sng("#Title=A\n---\nVerse 1\nZeile\n#VerseOrder=Verse 1")
    assert song.order == []
    assert song.sections == [Section("Verse 1", ["Zeile", "#VerseOrder=Verse 1"])]


def test_parse_bom_in_string_drops_first_header() -> None:
    """parse_sng itself does not strip a BOM (read_text does): the first line no longer starts with "#"
    and is ignored."""
    song = parse_sng(BOM + "#LangCount=2\n#Title=T\n---\nVerse 1\nx")
    assert song.lang_count == 1
    assert song.headers == {"Title": "T"}


def test_parse_line_endings_cr_and_double_cr() -> None:
    a = parse_sng("#Title=A\r---\rVerse 1\rx\ry\r")
    b = parse_sng("#Title=A\r\r\n---\r\r\nVerse 1\r\r\nx\r\r\ny\r\r\n")
    assert a.sections == b.sections == [Section("Verse 1", ["x", "y"])]


def test_parse_separator_variants() -> None:
    """"--", "---", "----" and trailing blanks all split blocks; "- -" or text after dashes does not."""
    song = parse_sng("#Title=A\n---  \nVerse 1\na\n----\nChorus 1\nb\n-- x\n- -")
    assert song.sections == [Section("Verse 1", ["a"]), Section("Chorus 1", ["b", "-- x", "- -"])]


def test_parse_slide_breaks_without_label_join_previous_section() -> None:
    song = parse_sng("#Title=A\n---\nVerse 1\na\n--\nb\n---\nb2\n---\nChorus\nc")
    assert song.sections == [Section("Verse 1", ["a", "", "b", "", "b2"]), Section("Chorus", ["c"])]
    assert song.order == []


def test_parse_empty_blocks_are_skipped() -> None:
    song = parse_sng("#Title=A\n---\n\n---\nVerse 1\na\n\n\n---\n---\nChorus 1\nb")
    assert song.sections == [Section("Verse 1", ["a"]), Section("Chorus 1", ["b"])]


@pytest.mark.parametrize(
    "label",
    ["Verse 1", "verse", "Chorus 2", "Pre-Chorus", "Bridge", "Unbekannt", "Unknown 2a", "Teil 3", "Part",
     "Strophe 4", "Refrain", "Instrumental 1", "Misc 1", "  Intro  ", "Ende"],
)
def test_parse_known_section_labels(label: str) -> None:
    song = parse_sng(f"#Title=A\n---\n{label}\nZeile")
    assert song.sections == [Section(label.strip(), ["Zeile"])]


def test_parse_unknown_label_is_lyrics_and_gets_generated_label() -> None:
    """A first line that is no known label (and not in VerseOrder) is already lyrics."""
    song = parse_sng("#Title=A\n---\nMein Teil\nx\n---\nVerse 1\ny")
    assert song.sections == [Section("Verse 2", ["Mein Teil", "x"]), Section("Verse 1", ["y"])]
    assert song.order == ["Verse 2", "Verse 1"]


def test_parse_unknown_label_listed_in_verseorder_is_a_label() -> None:
    song = parse_sng("#Title=A\n#VerseOrder=Mein Teil\n---\nMein Teil\nx")
    assert song.sections == [Section("Mein Teil", ["x"])]
    assert song.order == ["Mein Teil"]


def test_parse_unlabeled_song_repeated_text_becomes_chorus() -> None:
    song = parse_sng("#Title=A\n#VerseOrder=egal\n---\nStrophe eins\n---\nKehrreim\n---\nStrophe zwei\n---\nKehrreim")
    assert song.sections == [
        Section("Verse 1", ["Strophe eins"]),
        Section("Chorus 1", ["Kehrreim"]),
        Section("Verse 2", ["Strophe zwei"]),
    ]
    assert song.order == ["Verse 1", "Chorus 1", "Verse 2", "Chorus 1"]  # header VerseOrder replaced


def test_parse_unlabeled_repeat_compares_case_and_space_insensitive() -> None:
    song = parse_sng("#Title=A\n---\nZeile  A\n---\nZeile b\n---\nzeile a")
    assert _labels(song) == ["Chorus 1", "Verse 1"]
    assert song.order == ["Chorus 1", "Verse 1", "Chorus 1"]


def test_parse_ordered_sections_falls_back_when_order_has_unknown_label() -> None:
    song = parse_sng("#Title=A\n#VerseOrder=Verse 1,Fehlt\n---\nVerse 1\na\n---\nChorus 1\nb")
    assert song.order == ["Verse 1", "Fehlt"]
    assert song.ordered_sections() == song.sections


def test_parse_undouble_double_spaced_block() -> None:
    """A block with exactly one empty line after every text line is collapsed (label directly above)."""
    song = parse_sng("#Title=A\n---\nVerse 1\n\na\n\nb\n\nc\n")
    assert song.sections == [Section("Verse 1", ["a", "b", "c"])]


def test_parse_no_undouble_when_label_is_directly_followed_by_text() -> None:
    song = parse_sng("#Title=A\n---\nVerse 1\na\n\nb\n\nc\n\nd")
    assert song.sections == [Section("Verse 1", ["a", "", "b", "", "c", "", "d"])]


def test_parse_no_undouble_for_real_paragraphs() -> None:
    song = parse_sng("#Title=A\n---\nVerse 1\n\na\nb\n\nc\nd")
    assert song.sections == [Section("Verse 1", ["", "a", "b", "", "c", "d"])]


def test_parse_strips_trailing_spaces_and_trailing_empty_lines() -> None:
    song = parse_sng("#Title=A\n---\nVerse 1\na   \n  b\n\n\n")
    assert song.sections == [Section("Verse 1", ["a", "  b"])]


# ------------------------------------------------------------------------------- build_sng


def test_build_exact_output() -> None:
    song = Song(
        title="Titel", author="Autor", ccli="123", copyright="(c) Verlag",
        sections=[Section("Verse 1", ["a", "", "b"]), Section("Chorus 1", ["c"])],
        order=["Verse 1", "Chorus 1", "Verse 1"], lang_count=2,
    )
    assert build_sng(song) == (
        BOM
        + "#LangCount=2\n#Title=Titel\n#Editor=Liederverwaltung (manuell)\n#Version=3\n#Author=Autor\n#CCLI=123\n"
        "#(c)=(c) Verlag\n#VerseOrder=Verse 1,Chorus 1,Verse 1\n"
        "---\nVerse 1\na\n\nb\n---\nChorus 1\nc\n"
    )


def test_build_empty_song() -> None:
    assert build_sng(Song()) == BOM + "#LangCount=1\n#Title=\n#Editor=Liederverwaltung (manuell)\n#Version=3\n"


def test_build_defaults_order_and_keeps_extra_headers() -> None:
    song = Song(
        title="  a\n b ", editor="ChurchTools", lang_count=0,
        headers={"BackgroundImage": "bg.jpg", "Title": "alt", "Leer": "", "Version": "9"},
        sections=[Section("Verse 1", ["l"]), Section("Bridge", [])],
    )
    assert build_sng(song) == (
        BOM + "#LangCount=1\n#Title=a b\n#Editor=ChurchTools\n#Version=3\n#VerseOrder=Verse 1,Bridge\n"
        "#BackgroundImage=bg.jpg\n---\nVerse 1\nl\n---\nBridge\n"
    )


@pytest.mark.parametrize("name", ["bom.sng", "cp1252.sng", "einsprachig.sng", "manuell.sng", "umlaute.sng",
                                  "zweisprachig.sng"])
def test_round_trip_through_file(name: str, fixtures_dir: Path, tmp_path: Path) -> None:
    """read -> build -> write -> read keeps everything except that a missing Editor becomes "manuell"."""
    original = read_sng(_sng(fixtures_dir, name))
    text = build_sng(original)
    target = tmp_path / name
    target.write_text(text, encoding="utf-8")
    again = read_sng(target)
    for attr in ("title", "author", "ccli", "copyright", "sections", "order", "lang_count"):
        assert getattr(again, attr) == getattr(original, attr), attr
    assert again.editor == (original.editor or MANUAL_EDITOR)
    assert again.headers["Version"] == "3"
    assert {k: v for k, v in again.headers.items() if k not in ("Editor", "Version")} == \
        {k: v for k, v in original.headers.items() if k not in ("Editor", "Version")}
    assert build_sng(again) == text  # stable after the first rewrite
    assert target.read_bytes().startswith(b"\xef\xbb\xbf")


def test_round_trip_in_memory_loses_langcount_because_of_bom(fixtures_dir: Path) -> None:
    """parse_sng(build_sng(song)) without a file: the leading BOM hides the "#LangCount" line,
    so it falls back to 1.
    (The app always reads through read_text / utf-8-sig decoding, which strips the BOM.)"""
    original = read_sng(_sng(fixtures_dir, "zweisprachig.sng"))
    again = parse_sng(build_sng(original))
    assert again.lang_count == 1
    assert again.sections == original.sections
    assert again.order == original.order


def test_round_trip_songs_dir(songs_dir: Path) -> None:
    files = sorted(songs_dir.glob("*.sng"))
    assert len(files) == 6
    for path in files:
        song = read_sng(path)
        copy = path.with_suffix(".neu.sng")
        copy.write_text(build_sng(song), encoding="utf-8")
        assert read_sng(copy).sections == song.sections, path.name


def test_round_trip_keeps_fixture_unchanged(fixtures_dir: Path, tmp_path: Path) -> None:
    src = _sng(fixtures_dir, "manuell.sng")
    before = src.read_bytes()
    shutil.copyfile(src, tmp_path / "m.sng")
    read_sng(tmp_path / "m.sng")
    assert src.read_bytes() == before


# ------------------------------------------------------------------------------- norm_title


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Größer als die Nacht", "grösser als die nacht"),
        ("  Herr, ich komme -- zu dir!  ", "herr ich komme zu dir"),
        ("10.000 Reasons (Bless the Lord)", "10 000 reasons bless the lord"),
        ("Über_alles", "über_alles"),  # \w keeps underscores
        ("ÄRGER", "ärger"),
        ("", ""),
        ("!!! ???", ""),
    ],
)
def test_norm_title(title: str, expected: str) -> None:
    assert norm_title(title) == expected


def test_norm_title_matches_variants() -> None:
    assert norm_title("Morgenlicht über dem Feld") == norm_title("MORGENLICHT  ÜBER DEM FELD.")
