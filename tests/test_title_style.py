"""Data model for the title slide formatting (T13): TitleStyle, ExportStyle.title, effective_title_style()."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from songbridge.propresenter import export
from songbridge.propresenter.export import ExportStyle, TextStyle, TitleStyle, effective_title_style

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


def test_title_style_does_not_change_export_yet() -> None:
    """T13 only adds the data model; the export output ignores title.* until T14."""
    from songbridge.songs.sng import Section, Song

    song = Song(title="Testlied", author="A", sections=[Section("Verse 1", ["Zeile eins", "Zeile zwei"])])
    plain = export.song_to_pro(song, ExportStyle(), key="t", name="Testlied")[1]
    styled = export.song_to_pro(song, ExportStyle(title=TitleStyle(bold=False, font="Georgia")), key="t",
                                name="Testlied")[1]
    assert plain == styled
