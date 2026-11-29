"""Title slide formatting: data model (T13) and its use in the .pro export and preview (T14)."""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest

from songbridge.propresenter import export
from songbridge.propresenter.export import (
    TITLE_NAME,
    ExportStyle,
    TextStyle,
    TitleStyle,
    build_rtf,
    effective_title_style,
)
from songbridge.songs.sng import Section, Song

# isort: split
import presentation_pb2  # noqa: E402  (on sys.path via songbridge.propresenter.proto)

ALL_NULL = {"font": None, "color": None, "bold": None, "italic": None, "uppercase": None}


def test_title_style_defaults_are_none() -> None:
    assert TitleStyle() == TitleStyle(None, None, None, None, None)
    assert ExportStyle().title == TitleStyle()


def test_to_dict_contains_title_with_nulls() -> None:
    data = ExportStyle().to_dict()
    assert data["title"] == ALL_NULL
    keys = list(data)
    assert keys.index("title") == keys.index("title_size") + 1  # title_size stays flat, title follows it


def test_old_file_without_title_loads_with_none(data_dir: Path) -> None:
    old = ExportStyle().to_dict()
    del old["title"]
    old["title_size"] = 150
    (data_dir / "export_settings.json").write_text(json.dumps(old), encoding="utf-8")
    style = export.load_style()
    assert style.title == TitleStyle()
    assert style.title_size == 150


def test_from_dict_valid_values() -> None:
    style = ExportStyle.from_dict({"title": {"font": "Georgia", "color": "#AABBCC", "bold": False,
                                             "italic": True, "uppercase": True}})
    assert style.title == TitleStyle(font="Georgia", color="#aabbcc", bold=False, italic=True, uppercase=True)


def test_from_dict_partial_title_keeps_rest_none() -> None:
    style = ExportStyle.from_dict({"title": {"bold": True}})
    assert style.title == TitleStyle(bold=True)


@pytest.mark.parametrize("value", [None, "fett", 1, [], {"bold": "yes"}])
def test_from_dict_non_dict_or_garbage_title(value: object) -> None:
    assert ExportStyle.from_dict({"title": value}).title == TitleStyle()


@pytest.mark.parametrize("field,value", [
    ("font", "Comic Sans"), ("font", 12), ("font", ""),
    ("color", "red"), ("color", "#12345"), ("color", "#gggggg"), ("color", 0xFFFFFF),
    ("bold", "true"), ("bold", 1), ("bold", 0),
    ("italic", "false"), ("italic", None),
    ("uppercase", 1.0), ("uppercase", []),
])
def test_from_dict_invalid_values_become_none(field: str, value: object) -> None:
    style = ExportStyle.from_dict({"title": {field: value, "bold": True} if field != "bold" else {field: value}})
    assert getattr(style.title, field) is None


def test_from_dict_ignores_unknown_title_keys() -> None:
    style = ExportStyle.from_dict({"title": {"glow": True, "size": 200}})
    assert style.title == TitleStyle()
    assert "glow" not in style.to_dict()["title"]


def test_round_trip_through_file(data_dir: Path) -> None:
    style = ExportStyle(title=TitleStyle(font="Arial", color="#123abc", bold=True, italic=False))
    export.save_style(style)
    saved = json.loads((data_dir / "export_settings.json").read_text(encoding="utf-8"))
    assert saved["title"] == {"font": "Arial", "color": "#123abc", "bold": True, "italic": False,
                              "uppercase": None}
    assert export.load_style() == style


def test_effective_title_style_inherits_main_with_title_size() -> None:
    style = ExportStyle(main=TextStyle(font="Verdana", size=80, bold=False, italic=True, color="#ff0000",
                                       uppercase=True), title_size=140)
    assert effective_title_style(style) == TextStyle(font="Verdana", size=140, bold=False, italic=True,
                                                     color="#ff0000", uppercase=True)


def test_effective_title_style_default_matches_previous_behaviour() -> None:
    """With all title fields None the result equals what build_rtf used so far: replace(main, size=title_size)."""
    style = ExportStyle()
    assert effective_title_style(style) == TextStyle(size=130)


def test_effective_title_style_overrides_set_fields_only() -> None:
    style = ExportStyle(title=TitleStyle(font="Georgia", bold=False, color="#00ff00"))
    eff = effective_title_style(style)
    assert eff == TextStyle(font="Georgia", size=130, bold=False, italic=False, color="#00ff00", uppercase=False)
    assert style.main == TextStyle()  # main is not modified


def test_effective_title_style_false_overrides_true() -> None:
    style = ExportStyle(main=TextStyle(bold=True, uppercase=True), title=TitleStyle(bold=False, uppercase=False))
    eff = effective_title_style(style)
    assert eff.bold is False
    assert eff.uppercase is False


# ---------------------------------------------------------------------------------------- export (T14)

SONG = Song(title="Testlied", author="Anna Autorin", copyright="2020 Verlag", ccli="1234567",
            sections=[Section("Verse 1", ["Zeile eins", "Zeile zwei"]), Section("Chorus", ["Refrain hier"])])


def _export(style: ExportStyle) -> Any:
    data = export.song_to_pro(SONG, style, key="t", name="Testlied")[1]
    pres = presentation_pb2.Presentation()
    pres.ParseFromString(data)
    return pres


def _slides(pres: Any, group_name: str) -> list[Any]:
    cues = {c.uuid.string: c for c in pres.cues}
    group = next(g for g in pres.cue_groups if g.group.name == group_name)
    return [cues[cid.string].actions[0].slide.presentation.base_slide for cid in group.cue_identifiers]


def _rtf(slide: Any) -> str:
    return bytes(slide.elements[0].element.text.rtf_data).decode("latin-1")


def _title_rtf(pres: Any) -> str:
    return _rtf(_slides(pres, TITLE_NAME)[0])


def _lyric_rtfs(pres: Any) -> list[str]:
    return [_rtf(s) for g in pres.cue_groups if g.group.name not in ("Blank", TITLE_NAME)
            for s in _slides(pres, g.group.name)]


def _para(rtf: str, text: str) -> str:
    """Start sequence of the paragraph whose text is `text` (the control words right before the text)."""
    m = re.search(r"\\partightenfactor0\n\n([^\n]*)\n" + re.escape(text) + r"(?:\n|\})", rtf)
    assert m, f"paragraph {text!r} not found in {rtf!r}"
    return m.group(1)


def _fonttbl(rtf: str) -> dict[str, str]:
    tbl = re.search(r"\{\\fonttbl(.*?)\n\}", rtf, re.S)
    assert tbl
    return {m.group(1): m.group(2) for m in re.finditer(r"\\(f\d)\\f\w+\\fcharset0 ([^;]+);", tbl.group(1))}


def _colortbl(rtf: str) -> list[str]:
    tbl = re.search(r"\{\\colortbl;(.*?)\}", rtf)
    assert tbl
    return ["#{:02x}{:02x}{:02x}".format(*(int(x) for x in c))
            for c in re.findall(r"\\red(\d+)\\green(\d+)\\blue(\d+);", tbl.group(1))]


def _title(**kw: Any) -> ExportStyle:
    return ExportStyle(title=TitleStyle(**kw))


def test_all_none_title_is_byte_identical_to_default() -> None:
    plain = export.song_to_pro(SONG, ExportStyle(), key="t", name="Testlied")
    explicit = export.song_to_pro(SONG, _title(font=None, color=None, bold=None, italic=None, uppercase=None),
                                  key="t", name="Testlied")
    assert plain == explicit


@pytest.mark.parametrize("kw", [{"bold": True}, {"font": "Helvetica"}, {"color": "#ffffff"}, {"italic": False},
                                {"uppercase": False}])
def test_title_equal_to_main_is_byte_identical(kw: dict) -> None:
    """Title fields that only repeat the song text formatting add no font or colour entry."""
    assert export.song_to_pro(SONG, _title(**kw), key="t")[1] == export.song_to_pro(SONG, ExportStyle(), key="t")[1]


def test_bold_title_on_non_bold_main() -> None:
    base = _export(ExportStyle(main=TextStyle(bold=False)))
    pres = _export(ExportStyle(main=TextStyle(bold=False), title=TitleStyle(bold=True)))
    rtf = _title_rtf(pres)
    assert _para(rtf, "Testlied") == "\\f4\\b\\fs260 \\cf1 \\expnd0\\expndtw0\\kerning0"
    assert _fonttbl(rtf)["f4"] == "Helvetica-Bold"
    assert _fonttbl(rtf)["f0"] == "Helvetica"
    # song text slides unchanged and not bold
    lyrics = _lyric_rtfs(pres)
    assert lyrics == _lyric_rtfs(base)
    assert all("\\b" not in _para(r, "Zeile eins") for r in lyrics if "Zeile eins" in r)
    # meta lines keep their formatting (regular, \f3, meta size, song text colour)
    assert _para(rtf, "Anna Autorin") == _para(_title_rtf(base), "Anna Autorin")
    assert _para(rtf, "Anna Autorin").startswith("\\f3\\fs80 \\cf1 ")


def test_bold_false_title_with_bold_main() -> None:
    """\\f0 is the bold face of the song text: a non-bold title needs its own regular font entry."""
    pres = _export(_title(bold=False))
    rtf = _title_rtf(pres)
    start = _para(rtf, "Testlied")
    assert start.startswith("\\f4\\fs260 ")
    assert "\\b" not in start
    assert _fonttbl(rtf)["f4"] == "Helvetica"
    assert _fonttbl(rtf)["f0"] == "Helvetica-Bold"
    lyrics = _lyric_rtfs(pres)
    assert lyrics == _lyric_rtfs(_export(ExportStyle()))
    assert all(_para(r, "Zeile eins").startswith("\\f0\\b") for r in lyrics if "Zeile eins" in r)


def test_title_font() -> None:
    pres = _export(_title(font="Georgia"))
    rtf = _title_rtf(pres)
    assert _para(rtf, "Testlied").startswith("\\f4\\b\\fs260 ")
    assert "\\f4\\froman\\fcharset0 Georgia-Bold;" in rtf
    assert _fonttbl(rtf)["f0"] == "Helvetica-Bold"
    lyrics = _lyric_rtfs(pres)
    assert lyrics == _lyric_rtfs(_export(ExportStyle()))
    assert "Georgia" not in "".join(lyrics)


def test_title_colour() -> None:
    pres = _export(_title(color="#ff8800"))
    rtf = _title_rtf(pres)
    assert _colortbl(rtf) == ["#ffffff", "#ff8800"]
    assert "{\\*\\expandedcolortbl;;;}" in rtf
    assert "\\cf2 " in _para(rtf, "Testlied")
    assert "\\cf1 " in _para(rtf, "Anna Autorin")  # meta keeps the song text colour
    assert "f4" not in _fonttbl(rtf)
    lyrics = _lyric_rtfs(pres)
    assert lyrics == _lyric_rtfs(_export(ExportStyle()))
    assert all("\\red255\\green136" not in r for r in lyrics)


def test_title_colour_reuses_existing_entry() -> None:
    """A title colour that already is in the colour table (here: the translation colour) is not added twice."""
    style = ExportStyle(translation=TextStyle(font="Arial", size=70, bold=False, italic=True, color="#00ff00"),
                        title=TitleStyle(color="#00ff00"))
    rtf = _title_rtf(_export(style))
    assert _colortbl(rtf) == ["#ffffff", "#00ff00"]
    assert "\\cf2 " in _para(rtf, "Testlied")


def test_title_colour_with_outline() -> None:
    style = ExportStyle(outline=True, outline_color="#000000", title=TitleStyle(color="#ff0000"))
    rtf = _title_rtf(_export(style))
    assert _colortbl(rtf) == ["#ffffff", "#000000", "#ff0000"]
    start = _para(rtf, "Testlied")
    assert "\\cf3 " in start
    assert "\\strokec2 " in start  # the outline keeps its own colour entry


def test_title_italic() -> None:
    pres = _export(_title(italic=True))
    rtf = _title_rtf(pres)
    assert _para(rtf, "Testlied").startswith("\\f4\\b\\i\\fs260 ")
    assert _fonttbl(rtf)["f4"] == "Helvetica-BoldOblique"
    assert "\\f1\\b0\\i0\\fs24" in rtf  # reset after the title paragraph
    assert _lyric_rtfs(pres) == _lyric_rtfs(_export(ExportStyle()))


def test_title_uppercase() -> None:
    pres = _export(_title(uppercase=True))
    rtf = _title_rtf(pres)
    assert "\nTESTLIED\n" in rtf
    assert "\nAnna Autorin\n" in rtf  # meta lines are not upper-cased
    assert "f4" not in _fonttbl(rtf)  # same font, no extra entry
    assert _lyric_rtfs(pres) == _lyric_rtfs(_export(ExportStyle()))


def test_uppercase_false_title_with_uppercase_main() -> None:
    pres = _export(ExportStyle(main=TextStyle(uppercase=True), title=TitleStyle(uppercase=False)))
    assert "\nTestlied\n" in _title_rtf(pres)
    assert any("ZEILE EINS" in r for r in _lyric_rtfs(pres))


def test_title_slide_without_meta() -> None:
    rtf = _title_rtf(_export(ExportStyle(title_meta=False, title=TitleStyle(font="Arial", bold=False))))
    tbl = _fonttbl(rtf)
    assert "f3" not in tbl
    assert tbl["f4"] == "ArialMT"
    assert _para(rtf, "Testlied").startswith("\\f4\\fs260 ")


def test_build_rtf_lyrics_only_ignores_title_style() -> None:
    style = _title(font="Georgia", color="#123456", bold=False, italic=True, uppercase=True)
    paras = [("main", "Zeile eins"), ("trans", "Line one")]
    assert build_rtf(paras, style) == build_rtf(paras, ExportStyle())


def test_title_text_element_font_attributes() -> None:
    """ProPresenter: the text element's base font (outside the RTF) follows the title font; lyrics keep main."""
    pres = _export(_title(font="Georgia", bold=False))
    title_font = _slides(pres, TITLE_NAME)[0].elements[0].element.text.attributes.font
    assert (title_font.name, title_font.family) == ("Georgia", "Georgia")
    lyric_font = _slides(pres, "Verse 1")[0].elements[0].element.text.attributes.font
    assert (lyric_font.name, lyric_font.family) == ("Helvetica", "Helvetica")
    assert title_font.size == lyric_font.size  # base size unchanged (the sizes live in the RTF)


def test_combined_title_style() -> None:
    pres = _export(_title(font="Times New Roman", color="#abcdef", bold=True, italic=True, uppercase=True))
    base = _export(ExportStyle())
    assert [g.group.name for g in pres.cue_groups] == [g.group.name for g in base.cue_groups]
    rtf = _title_rtf(pres)
    assert _fonttbl(rtf)["f4"] == "TimesNewRomanPS-BoldItalicMT"
    assert _para(rtf, "TESTLIED") == "\\f4\\b\\i\\fs260 \\cf2 \\expnd0\\expndtw0\\kerning0"
    assert _lyric_rtfs(pres) == _lyric_rtfs(base)


# ---------------------------------------------------------------------------------------- preview (T14)


def test_preview_contains_effective_title_style() -> None:
    style = ExportStyle(main=TextStyle(font="Verdana", bold=False), title_size=150, title=TitleStyle(bold=True))
    data = export.preview(SONG, style)
    assert data["titleStyle"] == {"font": "Verdana", "size": 150, "bold": True, "italic": False,
                                  "color": "#ffffff", "uppercase": False}
    assert data["titleStyle"] == asdict(effective_title_style(style))


def test_preview_title_style_default() -> None:
    assert export.preview(SONG, ExportStyle())["titleStyle"] == asdict(TextStyle(size=130))


def test_api_preview_returns_title_style(client: Any, data_dir: Path) -> None:
    (data_dir / "songs" / "lied.sng").write_text("#Title=Lied\n---\nZeile\n", encoding="utf-8")
    export.save_style(_title(bold=False))
    resp = client.post("/api/export/preview", json={"id": "lied.sng"})
    assert resp.status_code == 200
    assert resp.get_json()["titleStyle"]["bold"] is False
    unsaved = client.post("/api/export/preview", json={"id": "lied.sng", "style": {"title": {"italic": True}}})
    assert unsaved.get_json()["titleStyle"]["italic"] is True
