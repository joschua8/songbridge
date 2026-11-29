"""Characterization tests for the free-text parser and bilingual detection (songbridge/songs/sng.py, T05).

They pin today's behaviour of parse_freetext, song_to_freetext and detect_bilingual, using the fixtures
in tests/fixtures/freetext and tests/fixtures/sng. Expected values were taken from the current implementation.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from songbridge.songs.sng import (
    Section,
    Song,
    detect_bilingual,
    line_language,
    parse_freetext,
    read_sng,
    song_to_freetext,
)

S = Section


def _text(fixtures_dir: Path, name: str) -> str:
    return (fixtures_dir / "freetext" / name).read_text(encoding="utf-8")


# ------------------------------------------------------------------------------- parse_freetext: fixtures


def test_beispiel(fixtures_dir: Path) -> None:
    sections, order, warnings = parse_freetext(_text(fixtures_dir, "beispiel.txt"))
    assert sections == [
        S("Verse 1", ["Leise fällt der Abendschnee", "Deckt die Wege und den See"]),
        S("Chorus 1", ["Komm und bleib, wenn es dunkel wird", "Sei mein Licht, sei mein guter Hirt"]),
        S("Verse 2", ["Morgen weckt die Sonne mich", "", "Und ich weiß, du hältst auch mich"]),
        S("Interlude 1", []),
    ]
    assert order == ["Verse 1", "Chorus 1", "Verse 2", "Chorus 1", "Interlude 1"]
    assert warnings == []


def test_gesangbuch_numbered_blocks_and_crlf(fixtures_dir: Path) -> None:
    raw = (fixtures_dir / "freetext" / "gesangbuch.txt").read_bytes()
    assert b"\r\n" in raw
    sections, order, warnings = parse_freetext(raw.decode("utf-8"))
    assert sections == [
        S("Verse 1", ["Nun danket alle Gott", "mit Herzen, Mund und Händen"]),
        S("Verse 2", ["Der ewig reiche Gott", "woll uns bei unserm Leben"]),
        S("Verse 3", ["Lob, Ehr und Preis sei Gott", "dem Vater und dem Sohne"]),
    ]
    assert order == ["Verse 1", "Verse 2", "Verse 3"]
    assert warnings == []


def test_wiederholungen(fixtures_dir: Path) -> None:
    sections, order, warnings = parse_freetext(_text(fixtures_dir, "wiederholungen.txt"))
    assert sections == [
        S("Intro 1", []),
        S("Verse 1", ["Erste Zeile", "Zweite Zeile"]),
        S("Chorus 1", ["Refrainzeile"]),
        S("Verse 2", ["Anderer Text"]),
        S("Bridge 1", ["Brückenzeile", "", "nach dem Umbruch"]),
        S("Pre-Chorus 1", ["Vorrefrain"]),
        S("Ending 1", []),
    ]
    assert order == ["Intro 1", "Verse 1", "Chorus 1", "Verse 1", "Verse 2", "Bridge 1", "Pre-Chorus 1", "Ending 1"]
    assert warnings == [
        "„Verse 1“ kommt zweimal mit unterschiedlichem Text vor – zweiter als „Verse 2“ gespeichert.",
        "„Bridge 2“ wird wiederholt, kommt aber vorher nicht vor – ignoriert.",
    ]


def test_zweisprachig_fixture(fixtures_dir: Path) -> None:
    sections, order, warnings = parse_freetext(_text(fixtures_dir, "zweisprachig.txt"))
    assert [s.label for s in sections] == ["Verse 1", "Chorus 1"]
    assert order == ["Verse 1", "Chorus 1", "Chorus 1"]
    assert warnings == []
    assert detect_bilingual(sections) == (
        True,
        "Die Zeilen wechseln sich ab: Deutsch (Original) / Englisch (Übersetzung) – 4 von 4 Zeilenpaaren eindeutig.",
    )


# ------------------------------------------------------------------------------- parse_freetext: edge cases


@pytest.mark.parametrize("text", ["", "   ", "\n\n\t\n", "\r\n\r\n", "--\n--", "  --  "])
def test_empty_input(text: str) -> None:
    assert parse_freetext(text) == ([], [], [])


def test_text_without_labels_becomes_verses() -> None:
    assert parse_freetext("a\nb\n\nc") == ([S("Verse 1", ["a", "b"]), S("Verse 2", ["c"])], ["Verse 1", "Verse 2"], [])


def test_lines_are_stripped_and_blank_only_lines_separate_blocks() -> None:
    assert parse_freetext("  a  \n\tb\n \t \nc") == ([S("Verse 1", ["a", "b"]), S("Verse 2", ["c"])],
                                                    ["Verse 1", "Verse 2"], [])


def test_unlabeled_identical_block_is_repeat() -> None:
    sections, order, _ = parse_freetext("Hallo\nWelt\n\nhallo\n  WELT")
    assert sections == [S("Verse 1", ["Hallo", "Welt"])]
    assert order == ["Verse 1", "Verse 1"]


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("Strophe 1", "Verse 1"), ("Vers 2", "Verse 2"), ("verse", "Verse 1"), ("[Refrain]", "Chorus 1"),
        ("(Chorus 3)", "Chorus 3"), ("Kehrvers:", "Chorus 1"), ("Pre-Chorus", "Pre-Chorus 1"),
        ("Pre Chorus 2", "Pre-Chorus 2"), ("Prerefrain", "Pre-Chorus 1"), ("Brücke", "Bridge 1"),
        ("BRIDGE 4:", "Bridge 4"), ("Zwischenteil", "Interlude 1"), ("Outro", "Ending 1"), ("Schluss", "Ending 1"),
        ("Coda", "Coda 1"), ("Tag", "Tag 1"), ("Misc", "Misc 1"), ("  [ Refrain 2 ] : ", "Chorus 2"),
    ],
)
def test_known_labels(label: str, expected: str) -> None:
    sections, order, warnings = parse_freetext(f"{label}\nText")
    assert sections == [S(expected, ["Text"])]
    assert order == [expected]
    assert warnings == []


@pytest.mark.parametrize("first", ["Foo 1", "Teil 1", "Unbekannt", "Refrain 2x", "Strophe eins", "Chorus 1a"])
def test_unknown_label_is_lyrics(first: str) -> None:
    sections, order, _ = parse_freetext(f"{first}\nbar")
    assert sections == [S("Verse 1", [first, "bar"])]
    assert order == ["Verse 1"]


def test_numbered_block_variants() -> None:
    sections, order, _ = parse_freetext("1. Erste\nZeile\n\n2) Zweite\n\n123. Keine Strophe\n\n1.Kein Leerzeichen")
    assert sections == [
        S("Verse 1", ["Erste", "Zeile"]),
        S("Verse 2", ["Zweite"]),
        S("Verse 3", ["123. Keine Strophe"]),
        S("Verse 4", ["1.Kein Leerzeichen"]),
    ]
    assert order == ["Verse 1", "Verse 2", "Verse 3", "Verse 4"]


def test_slide_breaks() -> None:
    """"--" / "---" inside a block = slide break (empty line); leading, trailing and doubled ones collapse."""
    sections, _, _ = parse_freetext("Strophe 1\n--\n--\na\n---\n--\nb\n--")
    assert sections == [S("Verse 1", ["a", "", "b"])]
    # A block starting with "--" before the label: the label is no longer the first line -> lyrics.
    sections, _, _ = parse_freetext("--\nRefrain\nx")
    assert sections == [S("Chorus 1", ["x"])]
    # "----" and "-" are not slide breaks.
    sections, _, _ = parse_freetext("a\n----\n-\nb")
    assert sections == [S("Verse 1", ["a", "----", "-", "b"])]


def test_label_only_repeat_without_number_uses_last_of_kind() -> None:
    sections, order, warnings = parse_freetext("Refrain\nx\n\nRefrain 2\ny\n\nRefrain")
    assert [s.label for s in sections] == ["Chorus 1", "Chorus 2"]
    assert order == ["Chorus 1", "Chorus 2", "Chorus 2"]
    assert warnings == []


def test_label_only_repeat_of_unknown_section_warns() -> None:
    sections, order, warnings = parse_freetext("Strophe\n\nRefrain\n\nRefrain 3")
    assert (sections, order) == ([], [])
    assert warnings == [
        "„Verse“ wird wiederholt, kommt aber vorher nicht vor – ignoriert.",
        "„Chorus“ wird wiederholt, kommt aber vorher nicht vor – ignoriert.",
        "„Chorus 3“ wird wiederholt, kommt aber vorher nicht vor – ignoriert.",
    ]


def test_textless_types_create_empty_sections() -> None:
    sections, order, warnings = parse_freetext("Intro\n\nIntro 3\n\nInstrumental\n\nIntro")
    assert sections == [S("Intro 1", []), S("Intro 3", []), S("Instrumental 1", [])]
    assert order == ["Intro 1", "Intro 3", "Instrumental 1", "Intro 3"]
    assert warnings == []


def test_coda_and_tag_are_not_textless() -> None:
    sections, _, warnings = parse_freetext("Coda\n\nTag")
    assert sections == []
    assert len(warnings) == 2


def test_same_label_without_number_same_text_is_repeat_other_text_is_new() -> None:
    sections, order, warnings = parse_freetext("Refrain\nx\n\nChorus\nX\n\nRefrain\ny")
    assert sections == [S("Chorus 1", ["x"]), S("Chorus 2", ["y"])]
    assert order == ["Chorus 1", "Chorus 1", "Chorus 2"]
    assert warnings == []


def test_numbered_label_duplicate_with_other_text_warns() -> None:
    sections, order, warnings = parse_freetext("Strophe 1\na\n\nStrophe 1\nA\n\nStrophe 1\nb")
    assert sections == [S("Verse 1", ["a"]), S("Verse 2", ["b"])]
    assert order == ["Verse 1", "Verse 1", "Verse 2"]
    assert warnings == ["„Verse 1“ kommt zweimal mit unterschiedlichem Text vor – zweiter als „Verse 2“ gespeichert."]


def test_explicit_number_advances_counter() -> None:
    sections, _, _ = parse_freetext("Strophe 3\na\n\nb\n\nStrophe\nc")
    assert [s.label for s in sections] == ["Verse 3", "Verse 4", "Verse 5"]


def test_counter_skips_taken_numbers() -> None:
    sections, _, _ = parse_freetext("Strophe 2\na\n\nb\n\nc")
    # Counter jumps to 2 for "Strophe 2"; the next unlabeled blocks continue at 3.
    assert [s.label for s in sections] == ["Verse 2", "Verse 3", "Verse 4"]
    sections, _, _ = parse_freetext("a\n\nStrophe 2\nb\n\nc")
    assert [s.label for s in sections] == ["Verse 1", "Verse 2", "Verse 3"]


# ------------------------------------------------------------------------------- song_to_freetext


@pytest.mark.parametrize("name", ["bom.sng", "cp1252.sng", "einsprachig.sng", "manuell.sng", "zweisprachig.sng"])
def test_song_to_freetext_round_trip(name: str, fixtures_dir: Path) -> None:
    song = read_sng(fixtures_dir / "sng" / name)
    sections, order, warnings = parse_freetext(song_to_freetext(song))
    assert sections == song.sections
    assert order == song.order
    assert warnings == []


def test_song_to_freetext_label_without_number_gets_number(fixtures_dir: Path) -> None:
    song = read_sng(fixtures_dir / "sng" / "umlaute.sng")
    text = song_to_freetext(song)
    assert text.endswith("Bridge\nÖffne, Schöpfer, unser Ohr")
    sections, order, _ = parse_freetext(text)
    assert [s.label for s in sections] == ["Verse 1", "Chorus 1", "Bridge 1"]
    assert [s.lines for s in sections] == [s.lines for s in song.sections]
    assert order == ["Verse 1", "Chorus 1", "Bridge 1"]


def test_song_to_freetext_exact_output(fixtures_dir: Path) -> None:
    song = read_sng(fixtures_dir / "sng" / "bom.sng")
    assert song_to_freetext(song) == (
        "Verse 1\nErste Folie, erste Zeile\nErste Folie, zweite Zeile\n--\nZweite Folie, erste Zeile\n"
        "Zweite Folie, zweite Zeile\n\nChorus 1\nSingt und dankt mit frohem Mut\nAlles, was er tut, ist gut"
    )
    manual = read_sng(fixtures_dir / "sng" / "manuell.sng")
    assert song_to_freetext(manual).endswith("\n\nChorus 1\n\nInstrumental 1")  # repeat = label only


def test_song_to_freetext_empty_song() -> None:
    assert song_to_freetext(Song()) == ""


def test_song_to_freetext_invalid_order_and_paragraph_marks() -> None:
    song = Song(sections=[S("Verse 1", ["", "b", "", "", "c", ""]), S("Chorus 1", ["x"])], order=["Verse 1", "Fehlt"])
    assert song_to_freetext(song) == "Verse 1\nb\n--\nc\n\nChorus 1\nx"


def test_song_to_freetext_appends_sections_missing_from_order() -> None:
    song = Song(sections=[S("Verse 1", ["a"]), S("Chorus 1", ["x"])], order=["Verse 1", "Verse 1"])
    assert song_to_freetext(song) == "Verse 1\na\n\nVerse 1\n\nChorus 1\nx"


def test_song_to_freetext_unknown_label_becomes_lyrics_on_reparse() -> None:
    """Current behaviour: a custom section name (e.g. from a ChurchTools file) is not a free-text label,
    so editing the song as free text turns it into a lyric line."""
    song = Song(sections=[S("Mein Teil", ["a"])], order=["Mein Teil"])
    text = song_to_freetext(song)
    assert text == "Mein Teil\na"
    assert parse_freetext(text) == ([S("Verse 1", ["Mein Teil", "a"])], ["Verse 1"], [])


# ------------------------------------------------------------------------------- detect_bilingual


def test_detect_bilingual_sng_fixtures(fixtures_dir: Path) -> None:
    results = {p.name: detect_bilingual(read_sng(p).sections)[0] for p in sorted((fixtures_dir / "sng").glob("*.sng"))}
    assert results == {
        "bom.sng": False, "cp1252.sng": False, "einsprachig.sng": False, "manuell.sng": False,
        "umlaute.sng": False, "zweisprachig.sng": True,
    }


def test_detect_bilingual_freetext_beispiel_is_not_bilingual(fixtures_dir: Path) -> None:
    sections, _, _ = parse_freetext(_text(fixtures_dir, "beispiel.txt"))
    assert detect_bilingual(sections) == (False, "")


def test_detect_bilingual_english_first() -> None:
    assert detect_bilingual([S("V1", ["You are my God", "Du bist mein Gott", "and I love you", "ich liebe dich"])]) == (
        True,
        "Die Zeilen wechseln sich ab: Englisch (Original) / Deutsch (Übersetzung) – 2 von 2 Zeilenpaaren eindeutig.",
    )


def test_detect_bilingual_ignores_empty_lines_and_textless_sections() -> None:
    ok, _ = detect_bilingual([S("V1", ["Du bist mein Gott", "You are my God", "", "und ich liebe dich", "and I love you"]),
                              S("Instrumental 1", [])])
    assert ok


def test_detect_bilingual_unclear_pairs_count_in_total() -> None:
    ok, reason = detect_bilingual([S("V1", ["Du bist mein Gott", "You are my God", "Halleluja", "Hosanna",
                                            "und ich liebe dich", "and I love you"])])
    assert ok
    assert reason.endswith("2 von 3 Zeilenpaaren eindeutig.")


@pytest.mark.parametrize(
    "sections",
    [
        pytest.param([], id="no-sections"),
        pytest.param([S("V1", [])], id="only-empty"),
        pytest.param([S("V1", ["Du bist mein Gott", "You are my God"])], id="single-pair"),
        pytest.param([S("V1", ["Du bist mein Gott", "und ich liebe dich", "Herr du bist da", "ich will dich loben"]),
                      S("C1", ["Oh Lord you are good", "and your love is forever", "we worship you",
                               "holy is your name"])], id="german-verse-english-chorus"),
        pytest.param([S("V1", ["Du bist mein Gott", "You are my God", "und ich", "and I"]), S("V2", ["nur eine"])],
                     id="odd-line-count-section"),
        pytest.param([S("V1", ["Du bist mein Gott", "You are my God", "Halleluja", "Hosanna"])],
                     id="too-few-known-pairs"),
        pytest.param([S("V1", ["Du bist mein Gott", "You are my God", "You are my God", "Du bist mein Gott"])],
                     id="mixed-directions"),
        pytest.param([S("V1", ["Halleluja", "Hosanna", "Amen", "Maranatha"])], id="no-known-words"),
        pytest.param([S("V1", ["Gott ist gut", "Herr erbarme dich", "Jesus lebt", "und liebt mich"])],
                     id="all-german-even-lines"),
    ],
)
def test_detect_bilingual_false_positives(sections: list[Section]) -> None:
    assert detect_bilingual(sections) == (False, "")


def test_detect_bilingual_threshold_80_percent() -> None:
    de_en = ["Du bist mein Gott", "You are my God"]
    en_de = ["You are my God", "Du bist mein Gott"]
    four_to_one = [S("V1", de_en * 4 + en_de)]  # 4/5 = 80 % -> still bilingual
    three_to_one = [S("V1", de_en * 3 + en_de)]  # 3/4 = 75 % -> not
    assert detect_bilingual(four_to_one)[0]
    assert detect_bilingual(three_to_one) == (False, "")


@pytest.mark.parametrize(
    ("line", "lang"),
    [("Grüße", "de"), ("Du bist mein Gott", "de"), ("You are my God", "en"), ("I'm here", "en"),
     ("it's you", "en"), ("", ""), ("123", ""), ("Halleluja", ""), ("in", "")],
)
def test_line_language(line: str, lang: str) -> None:
    assert line_language(line) == lang
