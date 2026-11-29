"""Characterization tests (T08): loading and saving of all settings files.

Covers export_settings.json, playlist_settings.json, app_settings.json, pp_aliases.json and the
credentials.json fallback: missing, empty, invalid JSON, list instead of object, wrong types, unknown
fields, out-of-range values, round trip save -> load and the exact file content (indent, key order,
ensure_ascii). The tests document today's behaviour; T11/T12 must keep them green.
"""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

import keyring.errors
import pytest
from conftest import MemoryKeyring
from flask.testing import FlaskClient

from songbridge import app as app_module
from songbridge import credentials
from songbridge.propresenter import export, playlist
from songbridge.propresenter import sync as pp_sync
from songbridge.propresenter.export import DEFAULT_HOTKEYS, ExportStyle, TextStyle
from songbridge.propresenter.playlist import PlaylistSettings

posix_only = pytest.mark.skipif(sys.platform.startswith("win"), reason="POSIX file permissions")

# Content that is not a usable JSON object, written byte for byte into the settings file.
BROKEN_CONTENT = {
    "empty": "",
    "whitespace": "  \n",
    "invalid_json": "{not json",
    "truncated": '{"lines_per_slide": 3',
    "list": "[1, 2, 3]",
    "string": '"text"',
    "number": "42",
    "null": "null",
}


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


# ================================================================ export_settings.json

# Exact content of export_settings.json for the default style (indent 2, dataclass field order,
# no trailing newline).
DEFAULT_EXPORT_FILE = """{
  "slide_break": "lines",
  "smart_breaks": true,
  "lines_per_slide": 4,
  "pairs_per_slide": 2,
  "main": {
    "font": "Helvetica",
    "size": 85,
    "bold": true,
    "italic": false,
    "color": "#ffffff",
    "uppercase": false
  },
  "translation": {
    "font": "Arial",
    "size": 70,
    "bold": false,
    "italic": true,
    "color": "#ffffff",
    "uppercase": false
  },
  "pair_spacing": 10,
  "align": "center",
  "valign": "bottom",
  "margin_top": 0,
  "margin_bottom": 190,
  "margin_left": 0,
  "margin_right": 0,
  "background": "#000000",
  "box_fill": true,
  "box_color": "#000000",
  "box_opacity": 1.0,
  "shadow": false,
  "shadow_color": "#000000",
  "shadow_blur": 3,
  "shadow_distance": 6,
  "shadow_opacity": 0.9,
  "outline": false,
  "outline_width": 3,
  "outline_color": "#000000",
  "letter_spacing": 0,
  "line_spacing": 1.0,
  "shrink_to_fit": false,
  "blank_first": true,
  "title_slide": true,
  "title_size": 130,
  "title": {
    "font": null,
    "color": null,
    "bold": null,
    "italic": null,
    "uppercase": null
  },
  "title_meta": true,
  "meta_size": 40,
  "title_center": true,
  "hotkeys_enabled": true,
  "hotkeys": {
    "Verse 1": "A",
    "Verse 2": "S",
    "Verse 3": "D",
    "Verse 4": "F",
    "Verse 5": "G",
    "Verse 6": "H",
    "Chorus": "C",
    "Bridge": "B",
    "Pre-Chorus": "P",
    "Interlude": "I",
    "Tag": "T",
    "Outro": "O",
    "Intro": "N",
    "Misc": "B"
  }
}"""


def test_export_missing_file_gives_defaults(data_dir: Path) -> None:
    assert not (data_dir / "export_settings.json").exists()
    assert export.load_style() == ExportStyle()


@pytest.mark.parametrize("content", BROKEN_CONTENT.values(), ids=BROKEN_CONTENT.keys())
def test_export_unusable_file_gives_defaults(data_dir: Path, content: str) -> None:
    (data_dir / "export_settings.json").write_text(content, encoding="utf-8")
    assert export.load_style() == ExportStyle()


def test_export_from_dict_non_dict_gives_defaults() -> None:
    assert ExportStyle.from_dict(None) == ExportStyle()
    assert ExportStyle.from_dict([1, 2]) == ExportStyle()  # type: ignore[arg-type]
    assert ExportStyle.from_dict({}) == ExportStyle()


def test_export_default_file_content_exact(data_dir: Path) -> None:
    export.save_style(ExportStyle())
    path = data_dir / "export_settings.json"
    assert path.read_text(encoding="utf-8") == DEFAULT_EXPORT_FILE
    assert list(json.loads(DEFAULT_EXPORT_FILE)) == list(ExportStyle().to_dict())
    assert not (data_dir / "export_settings.json.part").exists()  # temporary file is renamed


def test_export_save_uses_explicit_path_and_ensure_ascii(tmp_path: Path) -> None:
    style = ExportStyle(hotkeys={"Strophe Ü": "A"})
    target = tmp_path / "anders.json"
    export.save_style(style, target)
    text = target.read_text(encoding="utf-8")
    assert '"Strophe Ü": "A"' in text  # ensure_ascii=False: no \u escapes
    assert "\\u" not in text
    assert export.load_style(target).hotkeys == {"Strophe Ü": "A"}


def test_export_save_overwrites_existing_file(data_dir: Path) -> None:
    path = data_dir / "export_settings.json"
    path.write_text('{"old": true, "lines_per_slide": 9}', encoding="utf-8")
    export.save_style(ExportStyle())
    assert path.read_text(encoding="utf-8") == DEFAULT_EXPORT_FILE


def test_export_round_trip_non_default_values(data_dir: Path) -> None:
    style = ExportStyle(
        slide_break="paragraph", smart_breaks=False, lines_per_slide=6, pairs_per_slide=3,
        main=TextStyle(font="Georgia", size=90.0, bold=False, italic=True, color="#123abc", uppercase=True),
        translation=TextStyle(font="Verdana", size=60.0, bold=True, italic=False, color="#00ff00"),
        pair_spacing=20, align="left", valign="top", margin_top=10, margin_bottom=100, margin_left=30,
        margin_right=40, background="#ff0000", box_fill=False, box_color="#00ff00", box_opacity=0.5,
        shadow=True, shadow_color="#111111", shadow_blur=10, shadow_distance=12, shadow_opacity=0.3,
        outline=True, outline_width=4, outline_color="#222222", letter_spacing=-2, line_spacing=1.5,
        shrink_to_fit=True, blank_first=False, title_slide=False, title_size=150, title_meta=False,
        meta_size=30, title_center=False, hotkeys_enabled=False, hotkeys={"Verse 1": "Q", "Chorus": ""},
    )
    export.save_style(style)
    loaded = export.load_style()
    assert loaded == style
    assert loaded.to_dict() == style.to_dict()


def test_export_load_save_is_stable(data_dir: Path) -> None:
    """Current behaviour: the first save after loading a partial file may still change the file (TextStyle
    sizes become floats once their object is in the file); from then on load -> save is byte-stable."""
    path = data_dir / "export_settings.json"
    path.write_text(json.dumps({"lines_per_slide": 5, "main": {"size": 90}}), encoding="utf-8")
    export.save_style(export.load_style())
    first = path.read_text(encoding="utf-8")
    assert '"size": 90.0' in first  # "main" was in the file -> float
    assert '"size": 70,' in first  # "translation" was not -> int default
    export.save_style(export.load_style())
    second = path.read_text(encoding="utf-8")
    assert '"size": 70.0,' in second
    export.save_style(export.load_style())
    assert path.read_text(encoding="utf-8") == second


def test_export_text_size_is_rounded_to_int() -> None:
    """Current behaviour: TextStyle.size has the int default 85, so 90.5 is rounded (to even) before float()."""
    style = ExportStyle.from_dict({"main": {"size": 90.5}, "translation": {"size": 61.6}})
    assert style.main.size == 90.0
    assert style.translation.size == 62.0


def test_export_unknown_fields_are_dropped(data_dir: Path) -> None:
    path = data_dir / "export_settings.json"
    path.write_text(json.dumps({"lines_per_slide": 3, "zukunft": 1, "main": {"glow": True}}), encoding="utf-8")
    style = export.load_style()
    assert style.lines_per_slide == 3
    export.save_style(style)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert "zukunft" not in saved
    assert "glow" not in saved["main"]
    assert list(saved) == list(ExportStyle().to_dict())


def test_export_partial_file_keeps_other_defaults() -> None:
    style = ExportStyle.from_dict({"align": "right"})
    assert style.align == "right"
    expected = ExportStyle().to_dict()
    expected["align"] = "right"
    assert style.to_dict() == expected


@pytest.mark.parametrize(
    ("field", "value", "expected"),
    [
        # numbers as strings are converted, garbage falls back to the default
        ("lines_per_slide", "7", 7),
        ("lines_per_slide", "abc", 4),
        ("lines_per_slide", None, 4),
        ("lines_per_slide", [3], 4),
        ("lines_per_slide", 3.6, 4),  # int fields are rounded
        ("box_opacity", "0.25", 0.25),
        ("box_opacity", "x", 1.0),
        ("line_spacing", 2, 2.0),
        # bools: any value goes through bool()
        ("shadow", 1, True),
        ("shadow", 0, False),
        ("shadow", "", False),
        ("box_fill", None, False),
        # strings
        ("align", 5, "center"),
        ("align", "justify", "center"),
        ("valign", "middle", "middle"),
        ("valign", "unten", "bottom"),
        ("slide_break", "paragraph", "paragraph"),
        ("slide_break", "words", "lines"),
        # colours: '#rrggbb' only, lower-cased; otherwise the default
        ("background", "#ABCDEF", "#abcdef"),
        ("background", "red", "#000000"),
        ("background", "#abc", "#000000"),
        ("box_color", 123, "#000000"),
        ("shadow_color", "#FFFFFF", "#ffffff"),
        ("outline_color", "nope", "#000000"),
    ],
)
def test_export_wrong_types(field: str, value: object, expected: object) -> None:
    result = getattr(ExportStyle.from_dict({field: value}), field)
    assert result == expected
    assert type(result) is type(expected)


@pytest.mark.parametrize(
    ("field", "value", "expected"),
    [
        ("lines_per_slide", 0, 1),
        ("lines_per_slide", 50, 12),
        ("pairs_per_slide", -3, 1),
        ("pairs_per_slide", 7, 6),
        ("pair_spacing", -1, 0),
        ("pair_spacing", 500, 200),
        ("title_size", 1, 8),
        ("title_size", 1000, 300),
        ("meta_size", 0, 8),
        ("meta_size", 301, 300),
        ("box_opacity", -0.5, 0.0),
        ("box_opacity", 2, 1.0),
        ("shadow_blur", -1, 0),
        ("shadow_blur", 99, 50),
        ("shadow_distance", -1, 0),
        ("shadow_distance", 101, 100),
        ("shadow_opacity", 5, 1.0),
        ("outline_width", 25, 20),
        ("letter_spacing", -20, -10),
        ("letter_spacing", 60, 50),
        ("line_spacing", 0.1, 0.5),
        ("line_spacing", 9, 3.0),
        ("margin_top", -5, 0),
        ("margin_top", 5000, 1030),
        ("margin_left", 5000, 1870),
    ],
)
def test_export_out_of_range_values_are_clamped(field: str, value: object, expected: object) -> None:
    result = getattr(ExportStyle.from_dict({field: value}), field)
    assert result == expected
    assert type(result) is type(expected)


def test_export_margins_keep_box_at_least_50px() -> None:
    style = ExportStyle.from_dict({"margin_top": 1000, "margin_bottom": 500, "margin_left": 1800, "margin_right": 500})
    assert (style.margin_top, style.margin_bottom) == (1000, 30)
    assert (style.margin_left, style.margin_right) == (1800, 70)


def test_export_float_fields_with_int_default_are_rounded() -> None:
    """Current behaviour: fields annotated float but with an int default (title_size, pair_spacing,
    shadow_blur, shadow_distance, outline_width, letter_spacing, meta_size) are rounded to int."""
    style = ExportStyle.from_dict(
        {"title_size": 130.4, "pair_spacing": 12.6, "shadow_blur": 2.5, "outline_width": 1.4, "letter_spacing": -1.6}
    )
    assert (style.title_size, style.pair_spacing, style.shadow_blur) == (130, 13, 2)
    assert (style.outline_width, style.letter_spacing) == (1, -2)
    assert all(type(v) is int for v in (style.title_size, style.pair_spacing, style.outline_width))


def test_export_outline_width_minimum_is_half_point() -> None:
    """Fixed in T19: the int value is clamped to 1 (the schema minimum), never rounded down to 0."""
    for value in (0, 0.4, 0.5, -3):
        width = ExportStyle.from_dict({"outline_width": value}).outline_width
        assert width == 1 and type(width) is int


@pytest.mark.xfail(strict=True, reason='bug: bool("false") is True - string booleans are not parsed')
def test_export_string_false_is_false() -> None:
    assert ExportStyle.from_dict({"shadow": "false"}).shadow is False


def test_export_text_style_values() -> None:
    style = ExportStyle.from_dict({
        "main": {"font": "Comic Sans", "size": 1000, "bold": 0, "color": "#ABCDEF", "uppercase": 1},
        "translation": {"font": "Futura", "size": "2", "italic": False, "color": "blue"},
    })
    assert style.main == TextStyle(font="Helvetica", size=300.0, bold=False, italic=False, color="#abcdef", uppercase=True)
    assert style.translation == TextStyle(font="Futura", size=8.0, bold=False, italic=False, color="#ffffff")
    assert isinstance(style.main.size, float)


@pytest.mark.parametrize("value", [None, "Arial", [1], 5])
def test_export_text_style_not_an_object_keeps_defaults(value: object) -> None:
    style = ExportStyle.from_dict({"main": value, "translation": value})
    assert style.main == TextStyle(size=85.0)
    assert style.translation == ExportStyle().translation


def test_export_hotkeys() -> None:
    style = ExportStyle.from_dict({"hotkeys": {"  Verse   1 ": " a", "Chorus": "", "Bridge": "AB", "": "X", "Tag": "#", "Intro": 7}})
    assert style.hotkeys == {"Verse 1": "A", "Chorus": "", "Intro": "7"}


@pytest.mark.parametrize("value", [None, ["A"], "A"])
def test_export_hotkeys_not_an_object_gives_defaults(value: object) -> None:
    assert ExportStyle.from_dict({"hotkeys": value}).hotkeys == DEFAULT_HOTKEYS


def test_export_empty_hotkeys_object_stays_empty() -> None:
    assert ExportStyle.from_dict({"hotkeys": {}}).hotkeys == {}


# ================================================================ playlist_settings.json


def _playlist_file_expected(embed: bool) -> str:
    return (
        "{\n"
        '  "show_root": "",\n'
        '  "song_library": "",\n'
        '  "library_order": [],\n'
        '  "header_color": "#ff0000",\n'
        '  "item_color": "#ff00f0",\n'
        '  "include_items": false,\n'
        '  "include_before": true,\n'
        '  "missing_as_header": true,\n'
        '  "fuzzy": true,\n'
        '  "add_lords_prayer": true,\n'
        '  "add_silence": true,\n'
        '  "convert_pdfs": false,\n'
        '  "macros_enabled": true,\n'
        '  "macros_file": "",\n'
        '  "pp_api": "",\n'
        '  "macro_rules": [],\n'
        '  "silence_dir": "",\n'
        f'  "embed_songs": {"true" if embed else "false"}\n'
        "}"
    )


def test_playlist_default_embed_songs_depends_on_platform() -> None:
    assert PlaylistSettings().embed_songs is sys.platform.startswith("win")


def test_playlist_missing_file_gives_defaults(data_dir: Path) -> None:
    assert not (data_dir / "playlist_settings.json").exists()
    assert playlist.load_settings() == PlaylistSettings()


@pytest.mark.parametrize("content", BROKEN_CONTENT.values(), ids=BROKEN_CONTENT.keys())
def test_playlist_unusable_file_gives_defaults(data_dir: Path, content: str) -> None:
    (data_dir / "playlist_settings.json").write_text(content, encoding="utf-8")
    assert playlist.load_settings() == PlaylistSettings()


@pytest.mark.parametrize("embed", [False, True])
def test_playlist_default_file_content_exact(data_dir: Path, embed: bool) -> None:
    playlist.save_settings(PlaylistSettings(embed_songs=embed))
    assert (data_dir / "playlist_settings.json").read_text(encoding="utf-8") == _playlist_file_expected(embed)


def test_playlist_file_content_nested_and_ensure_ascii(data_dir: Path) -> None:
    s = PlaylistSettings(
        library_order=["Lieder", "Größe"], embed_songs=False,
        macro_rules=[{"match": "Gebet", "uuid": "U-1", "name": "Licht", "mode": "header"}],
    )
    playlist.save_settings(s)
    text = (data_dir / "playlist_settings.json").read_text(encoding="utf-8")
    assert '  "library_order": [\n    "Lieder",\n    "Größe"\n  ],\n' in text
    assert (
        '  "macro_rules": [\n    {\n      "match": "Gebet",\n      "uuid": "U-1",\n'
        '      "name": "Licht",\n      "mode": "header"\n    }\n  ],\n'
    ) in text
    assert "\\u" not in text


def test_playlist_save_explicit_path(tmp_path: Path) -> None:
    target = tmp_path / "pl.json"
    playlist.save_settings(PlaylistSettings(pp_api="localhost:1025"), target)
    assert playlist.load_settings(target).pp_api == "localhost:1025"


def test_playlist_round_trip(data_dir: Path) -> None:
    s = PlaylistSettings(
        show_root="/Users/x/ProPresenter", song_library="/Users/x/ProPresenter/Libraries/Lieder",
        library_order=["Lieder", "Songs"], header_color="#00ff00", item_color="#0000ff",
        include_items=True, include_before=False, missing_as_header=False, fuzzy=False,
        add_lords_prayer=False, add_silence=False, convert_pdfs=True, macros_enabled=False,
        macros_file="/tmp/macros", pp_api="localhost:1025",
        macro_rules=[{"match": "Stille", "uuid": "AAA", "name": "Dunkel", "mode": "slide-after"}],
        silence_dir="/Users/x/Stille", embed_songs=not PlaylistSettings().embed_songs,
    )
    playlist.save_settings(s)
    assert playlist.load_settings() == s


def test_playlist_unknown_fields_are_dropped(data_dir: Path) -> None:
    path = data_dir / "playlist_settings.json"
    path.write_text(json.dumps({"include_normal": True, "fuzzy": False, "x": [1]}), encoding="utf-8")
    s = playlist.load_settings()
    assert s.fuzzy is False
    assert s.include_items is False  # the old name "include_normal" is ignored on purpose
    playlist.save_settings(s)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert list(saved) == list(PlaylistSettings().to_dict())


@pytest.mark.parametrize(
    ("field", "value", "expected"),
    [
        ("fuzzy", 0, False),
        ("fuzzy", "", False),
        ("include_items", 1, True),
        ("include_items", [1], True),
        ("show_root", 5, ""),
        ("show_root", None, ""),
        ("show_root", '  "C:\\Pro Presenter"  ', "C:\\Pro Presenter"),
        ("song_library", "'/x/Songs'", "/x/Songs"),
        ("silence_dir", ' "/x" ', "/x"),
        ("macros_file", '"/m.db"', "/m.db"),
        ("pp_api", ' "localhost:1025" ', "localhost:1025"),
        ("header_color", "#ABCDEF", "#abcdef"),
        ("header_color", "red", "#ff0000"),
        ("header_color", 5, "#ff0000"),
        ("item_color", " #aaaaaa", "#ff00f0"),  # no stripping for colours
        ("library_order", "Songs", []),
        ("library_order", ["A", 1, None, "B"], ["A", "B"]),
        ("library_order", {"A": 1}, []),
        ("macro_rules", "x", []),
        ("macro_rules", {"match": "a", "uuid": "b"}, []),
    ],
)
def test_playlist_wrong_types(field: str, value: object, expected: object) -> None:
    assert getattr(PlaylistSettings.from_dict({field: value}), field) == expected


@pytest.mark.xfail(strict=True, reason='bug: bool("false") is True - string booleans are not parsed')
def test_playlist_string_false_is_false() -> None:
    assert PlaylistSettings.from_dict({"fuzzy": "false"}).fuzzy is False


def test_playlist_macro_rules_are_normalized() -> None:
    rules = PlaylistSettings.from_dict({"macro_rules": [
        {"match": "  Gebet   und Segen ", "uuid": " U1 ", "name": "", "mode": "slide-before"},
        {"match": "Lied", "uuid": "U2", "name": "Licht  an", "mode": "sideways", "extra": 1},
        {"match": "", "uuid": "U3"},
        {"match": "ohne uuid"},
        "kein Objekt",
        {"match": 5, "uuid": 6, "mode": None},
    ]}).macro_rules
    assert rules == [
        {"match": "Gebet und Segen", "uuid": "U1", "name": "Gebet und Segen", "mode": "slide-before"},
        {"match": "Lied", "uuid": "U2", "name": "Licht an", "mode": "header"},
        {"match": "5", "uuid": "6", "name": "5", "mode": "header"},
    ]


# ================================================================ app_settings.json

APP_DEFAULTS = {"ct_url": "", "ct_user": "", "ct_token": "", "auto_update": True}


def test_app_missing_file_gives_defaults(data_dir: Path) -> None:
    assert not (data_dir / "app_settings.json").exists()
    assert app_module.load_app_settings() == APP_DEFAULTS


@pytest.mark.parametrize("content", BROKEN_CONTENT.values(), ids=BROKEN_CONTENT.keys())
def test_app_unusable_file_gives_defaults(data_dir: Path, content: str) -> None:
    (data_dir / "app_settings.json").write_text(content, encoding="utf-8")
    assert app_module.load_app_settings() == APP_DEFAULTS


def test_app_values_are_stripped_and_unknown_fields_ignored(data_dir: Path) -> None:
    (data_dir / "app_settings.json").write_text(json.dumps({
        "ct_url": "  https://gemeinde.church.tools/ ", "ct_user": " Ana ", "ct_token": "\ttok\n",
        "auto_update": False, "zukunft": "x",
    }), encoding="utf-8")
    assert app_module.load_app_settings() == {
        "ct_url": "https://gemeinde.church.tools/", "ct_user": "Ana", "ct_token": "tok", "auto_update": False,
    }


def test_app_wrong_types_fall_back_to_defaults(data_dir: Path) -> None:
    (data_dir / "app_settings.json").write_text(json.dumps({
        "ct_url": 5, "ct_user": None, "ct_token": ["t"], "auto_update": 0,
    }), encoding="utf-8")
    assert app_module.load_app_settings() == APP_DEFAULTS


@pytest.mark.xfail(strict=True, reason="bug: a string auto_update is copied by the str loop, so auto_update becomes a str")
def test_app_auto_update_string_is_ignored(data_dir: Path) -> None:
    (data_dir / "app_settings.json").write_text('{"auto_update": "no"}', encoding="utf-8")
    assert app_module.load_app_settings()["auto_update"] is True


def test_app_auto_update_string_current_behaviour(data_dir: Path) -> None:
    """Documents the bug above: the string is taken over (stripped)."""
    (data_dir / "app_settings.json").write_text('{"auto_update": " no "}', encoding="utf-8")
    assert app_module.load_app_settings()["auto_update"] == "no"


def test_app_save_file_content_exact(data_dir: Path) -> None:
    result = app_module.save_app_settings(ct_url=" https://x.church.tools ", ct_user="Jörg", ct_token=None)
    expected = {"ct_url": "https://x.church.tools", "ct_user": "Jörg", "ct_token": "", "auto_update": True}
    assert result == expected
    text = (data_dir / "app_settings.json").read_text(encoding="utf-8")
    assert text == (
        "{\n"
        '  "ct_url": "https://x.church.tools",\n'
        '  "ct_user": "Jörg",\n'
        '  "ct_token": "",\n'
        '  "auto_update": true\n'
        "}"
    )


def test_app_save_merges_with_existing_and_drops_unknown(data_dir: Path) -> None:
    path = data_dir / "app_settings.json"
    path.write_text(json.dumps({"ct_url": "https://a", "ct_user": "u", "ct_token": "t", "old": 1}), encoding="utf-8")
    app_module.save_app_settings(auto_update=False)
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "ct_url": "https://a", "ct_user": "u", "ct_token": "t", "auto_update": False,
    }


def test_app_save_extra_keys_are_written_after_known_keys(data_dir: Path) -> None:
    """Current behaviour: save_app_settings writes any keyword, but load_app_settings drops it again."""
    app_module.save_app_settings(extra=" x ")
    path = data_dir / "app_settings.json"
    assert list(json.loads(path.read_text(encoding="utf-8"))) == ["ct_url", "ct_user", "ct_token", "auto_update", "extra"]
    assert "extra" not in app_module.load_app_settings()


def test_app_round_trip(data_dir: Path) -> None:
    saved = app_module.save_app_settings(ct_url="https://g.church.tools", ct_user="ana", ct_token="T0K", auto_update=False)
    assert app_module.load_app_settings() == saved


@posix_only
def test_app_settings_file_is_private(data_dir: Path) -> None:
    app_module.save_app_settings(ct_token="secret")
    assert _mode(data_dir / "app_settings.json") == 0o600


@posix_only
def test_app_settings_existing_file_gets_private(data_dir: Path) -> None:
    path = data_dir / "app_settings.json"
    path.write_text("{}", encoding="utf-8")
    path.chmod(0o644)
    app_module.save_app_settings(ct_user="x")
    assert _mode(path) == 0o600


# ================================================================ pp_aliases.json


def test_aliases_missing_file(data_dir: Path) -> None:
    assert not (data_dir / "pp_aliases.json").exists()
    assert app_module.load_aliases() == {}


@pytest.mark.parametrize("content", BROKEN_CONTENT.values(), ids=BROKEN_CONTENT.keys())
def test_aliases_unusable_file(data_dir: Path, content: str) -> None:
    (data_dir / "pp_aliases.json").write_text(content, encoding="utf-8")
    assert app_module.load_aliases() == {}


def test_aliases_values_are_converted_to_str(data_dir: Path) -> None:
    (data_dir / "pp_aliases.json").write_text('{"a": "A.pro", "b": 1, "c": null, "d": ["x"]}', encoding="utf-8")
    assert app_module.load_aliases() == {"a": "A.pro", "b": "1", "c": "None", "d": "['x']"}


def _library_with_duplicates(data_dir: Path) -> Path:
    songs = data_dir / "ProPresenter" / "Libraries" / "Songs"
    songs.mkdir(parents=True)
    for name in ("Größe Gottes.pro", "Größe Gottes (2).pro", "Zion.pro", "Zion Kopie.pro"):
        (songs / name).write_bytes(b"")
    playlist.save_settings(PlaylistSettings(song_library=str(songs), embed_songs=False))
    return songs


def test_aliases_writer_file_content_exact(client: FlaskClient, data_dir: Path) -> None:
    songs = _library_with_duplicates(data_dir)
    (data_dir / "pp_aliases.json").write_text('{"zzz": "Alt.pro", "aaa": "Erst.pro"}', encoding="utf-8")
    resp = client.post("/api/pp/duplicates/delete", json={
        "paths": [str(songs / "Größe Gottes (2).pro")],
        "aliases": [{"deleted": str(songs / "Größe Gottes (2).pro"), "kept": str(songs / "Größe Gottes.pro")}],
    })
    assert resp.status_code == 200
    assert resp.get_json()["moved"] == ["Größe Gottes (2).pro"]
    assert pp_sync.alias_key("Größe Gottes (2)") == "grösse gottes 2"
    assert pp_sync.alias_key("Größe Gottes") == "grösse gottes"
    # indent=1, sort_keys=True, ensure_ascii=False, merged with the existing aliases, no trailing newline
    assert (data_dir / "pp_aliases.json").read_text(encoding="utf-8") == (
        "{\n"
        ' "aaa": "Erst.pro",\n'
        ' "grösse gottes": "Größe Gottes.pro",\n'
        ' "grösse gottes 2": "Größe Gottes.pro",\n'
        ' "zzz": "Alt.pro"\n'
        "}"
    )
    assert app_module.load_aliases()["grösse gottes 2"] == "Größe Gottes.pro"


def test_aliases_writer_without_aliases_creates_no_file(client: FlaskClient, data_dir: Path) -> None:
    songs = _library_with_duplicates(data_dir)
    resp = client.post("/api/pp/duplicates/delete", json={"paths": [str(songs / "Zion Kopie.pro")]})
    assert resp.status_code == 200
    assert not (data_dir / "pp_aliases.json").exists()


def test_aliases_writer_rewrites_existing_file_sorted(client: FlaskClient, data_dir: Path) -> None:
    """Current behaviour: with existing aliases the file is rewritten (sorted, indent 1) even without new pairs."""
    songs = _library_with_duplicates(data_dir)
    path = data_dir / "pp_aliases.json"
    path.write_text('{"b": "B.pro", "a": 1}', encoding="utf-8")
    resp = client.post("/api/pp/duplicates/delete", json={"paths": [str(songs / "Zion Kopie.pro")]})
    assert resp.status_code == 200
    assert path.read_text(encoding="utf-8") == '{\n "a": "1",\n "b": "B.pro"\n}'


def test_aliases_writer_ignores_pairs_for_files_not_moved(client: FlaskClient, data_dir: Path) -> None:
    songs = _library_with_duplicates(data_dir)
    resp = client.post("/api/pp/duplicates/delete", json={
        "paths": [str(songs / "Zion Kopie.pro")],
        "aliases": [
            {"deleted": str(songs / "Größe Gottes (2).pro"), "kept": str(songs / "Größe Gottes.pro")},  # not moved
            {"deleted": str(songs / "Zion Kopie.pro"), "kept": str(songs / "Fehlt.pro")},  # kept file missing
        ],
    })
    assert resp.status_code == 200
    assert not (data_dir / "pp_aliases.json").exists()


# ================================================================ credentials.json (fallback)

URL, USER = "https://g.church.tools/", " ana "
ACCOUNT = "ana@https://g.church.tools"


@pytest.fixture
def no_keyring(monkeypatch: pytest.MonkeyPatch) -> None:
    """No usable system keychain: credentials falls back to credentials.json."""
    monkeypatch.setattr(credentials, "_keyring_usable", lambda: False)


def test_credentials_account_key() -> None:
    assert credentials._account(URL, USER) == ACCOUNT


@pytest.mark.usefixtures("no_keyring")
def test_credentials_missing_file(data_dir: Path) -> None:
    assert not (data_dir / "credentials.json").exists()
    assert credentials.load_password(URL, USER) == ""


@pytest.mark.usefixtures("no_keyring")
@pytest.mark.parametrize("content", BROKEN_CONTENT.values(), ids=BROKEN_CONTENT.keys())
def test_credentials_unusable_file(data_dir: Path, content: str) -> None:
    (data_dir / "credentials.json").write_text(content, encoding="utf-8")
    assert credentials.load_password(URL, USER) == ""
    assert credentials._read_file() == {}


@pytest.mark.usefixtures("no_keyring")
@pytest.mark.parametrize("value", [123, None, ["pw"], {"pw": 1}, True])
def test_credentials_non_string_password(data_dir: Path, value: object) -> None:
    (data_dir / "credentials.json").write_text(json.dumps({ACCOUNT: value}), encoding="utf-8")
    assert credentials.load_password(URL, USER) == ""


@pytest.mark.usefixtures("no_keyring")
def test_credentials_empty_url_or_user() -> None:
    assert credentials.load_password("", "ana") == ""
    assert credentials.load_password(URL, "") == ""


@pytest.mark.usefixtures("no_keyring")
def test_credentials_file_content_exact_and_round_trip(data_dir: Path) -> None:
    path = data_dir / "credentials.json"
    path.write_text('{"z@other": "keep", "b@x": "B"}', encoding="utf-8")
    assert credentials.save_password(URL, USER, "Pässwort") == "file"
    # indent=2, ensure_ascii=False, insertion order (unknown entries kept, new account appended)
    assert path.read_text(encoding="utf-8") == (
        "{\n"
        '  "z@other": "keep",\n'
        '  "b@x": "B",\n'
        '  "ana@https://g.church.tools": "Pässwort"\n'
        "}"
    )
    assert credentials.load_password(URL, USER) == "Pässwort"
    assert credentials.load_password("https://g.church.tools", "ana") == "Pässwort"
    assert not path.with_suffix(".tmp").exists()


@pytest.mark.usefixtures("no_keyring")
def test_credentials_save_over_unusable_file(data_dir: Path) -> None:
    path = data_dir / "credentials.json"
    path.write_text("[1, 2]", encoding="utf-8")
    credentials.save_password(URL, USER, "pw")
    assert json.loads(path.read_text(encoding="utf-8")) == {ACCOUNT: "pw"}


@posix_only
@pytest.mark.usefixtures("no_keyring")
def test_credentials_file_is_private(data_dir: Path) -> None:
    credentials.save_password(URL, USER, "pw")
    assert _mode(data_dir / "credentials.json") == 0o600


@posix_only
@pytest.mark.usefixtures("no_keyring")
def test_credentials_existing_public_file_is_replaced_private(data_dir: Path) -> None:
    path = data_dir / "credentials.json"
    path.write_text('{"x@y": "z"}', encoding="utf-8")
    path.chmod(0o644)
    credentials.save_password(URL, USER, "pw")
    assert _mode(path) == 0o600


@pytest.mark.usefixtures("no_keyring")
def test_credentials_delete_last_entry_removes_file(data_dir: Path) -> None:
    path = data_dir / "credentials.json"
    credentials.save_password(URL, USER, "pw")
    credentials.save_password("https://other", "bob", "pw2")
    credentials.delete_password(URL, USER)
    assert json.loads(path.read_text(encoding="utf-8")) == {"bob@https://other": "pw2"}
    credentials.delete_password("https://other", "bob")
    assert not path.exists()
    credentials.delete_password("https://other", "bob")  # no error when already gone


def test_credentials_keyring_preferred_and_file_copy_dropped(data_dir: Path, memory_keyring: MemoryKeyring) -> None:
    path = data_dir / "credentials.json"
    path.write_text(json.dumps({ACCOUNT: "alt", "x@y": "z"}), encoding="utf-8")
    assert credentials.save_password(URL, USER, "neu") == "keyring"
    assert memory_keyring.passwords == {("SongBridge", ACCOUNT): "neu"}
    assert json.loads(path.read_text(encoding="utf-8")) == {"x@y": "z"}
    assert credentials.load_password(URL, USER) == "neu"


def test_credentials_keyring_without_entry_reads_file(data_dir: Path) -> None:
    (data_dir / "credentials.json").write_text(json.dumps({ACCOUNT: "aus Datei"}), encoding="utf-8")
    assert credentials.load_password(URL, USER) == "aus Datei"


def test_credentials_keyring_error_falls_back_to_file(
    data_dir: Path, memory_keyring: MemoryKeyring, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_args: object) -> None:
        raise keyring.errors.KeyringError("locked")

    monkeypatch.setattr(memory_keyring, "set_password", broken)
    assert credentials.save_password(URL, USER, "pw") == "file"
    assert json.loads((data_dir / "credentials.json").read_text(encoding="utf-8")) == {ACCOUNT: "pw"}


def test_credentials_keyring_priority_zero_uses_file(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import keyring.core

    class NullKeyring(MemoryKeyring):
        priority = 0

    monkeypatch.setattr(keyring.core, "_keyring_backend", NullKeyring())
    assert credentials._keyring_usable() is False
    assert credentials.save_password(URL, USER, "pw") == "file"
    assert (data_dir / "credentials.json").exists()


def test_settings_files_stay_in_data_dir(data_dir: Path) -> None:
    """Sanity check of the isolation these tests rely on."""
    assert export.SETTINGS_PATH == data_dir / "export_settings.json"
    assert playlist.SETTINGS_PATH == data_dir / "playlist_settings.json"
    assert app_module.APP_SETTINGS_PATH == data_dir / "app_settings.json"
    assert app_module.ALIASES_PATH == data_dir / "pp_aliases.json"
    assert credentials.FILE_PATH == data_dir / "credentials.json"
    assert os.path.commonpath([data_dir, credentials.FILE_PATH]) == str(data_dir)
