"""Feldregister und strikte Validierung (T15, docs/architecture.md 4.2)."""

from __future__ import annotations

import json
from dataclasses import fields
from typing import Any

import pytest

from songbridge import app_settings, settings_schema
from songbridge.propresenter import export, playlist
from songbridge.propresenter.export import ExportStyle, TextStyle, TitleStyle
from songbridge.propresenter.playlist import PlaylistSettings
from songbridge.settings_schema import FIELDS, Field, describe, get_field, validate

FORBIDDEN = ("ct_token", "token", "password", "passwort")


def _dataclass_paths() -> set[str]:
    """Erwartete Registerpfade aus den Dataclasses und load_app_settings() (ohne ct_token)."""
    paths: set[str] = set()
    for f in fields(ExportStyle):
        default = getattr(ExportStyle(), f.name)
        if isinstance(default, TextStyle):
            paths |= {f"format.{f.name}.{g.name}" for g in fields(TextStyle)}
        elif isinstance(default, TitleStyle):
            paths |= {f"format.{f.name}.{g.name}" for g in fields(TitleStyle)}
        else:
            paths.add(f"format.{f.name}")
    paths |= {f"playlist.{f.name}" for f in fields(PlaylistSettings)}
    paths |= {f"general.{k}" for k in app_settings.load_app_settings() if k != "ct_token"}
    return paths


def _field(path: str) -> Field:
    f = get_field(path)
    assert f is not None, path
    return f


# ------------------------------------------------------------------------------ Vollständigkeit


def test_registry_matches_dataclass_fields_exactly() -> None:
    registry = {f.path for f in FIELDS}
    expected = _dataclass_paths()
    assert expected - registry == set(), "Dataclass-Feld ohne Registereintrag"
    assert registry - expected == set(), "Registereintrag ohne Dataclass-Feld"


def test_paths_are_unique_and_sections_known() -> None:
    paths = [f.path for f in FIELDS]
    assert len(paths) == len(set(paths))
    assert {f.section for f in FIELDS} == set(settings_schema.SECTIONS)
    assert sum(len(settings_schema.fields_in(s)) for s in settings_schema.SECTIONS) == len(FIELDS)


def test_every_field_has_german_label_and_description() -> None:
    for f in FIELDS:
        assert f.label.strip() and f.description.strip(), f.path
        assert f.description.endswith("."), f.path


def test_get_field() -> None:
    assert _field("format.title.bold").kind == "bool"
    assert get_field("format.title") is None
    assert get_field("general.ct_token") is None
    assert get_field("unknown.x") is None


def test_keys_address_the_stored_dicts() -> None:
    values = {"format": ExportStyle().to_dict(), "playlist": PlaylistSettings().to_dict(),
              "general": {k: v for k, v in app_settings.load_app_settings().items() if k != "ct_token"}}
    for f in FIELDS:
        assert settings_schema.get_value(values, f) is not settings_schema._MISSING, f.path


def test_no_credentials_anywhere() -> None:
    for f in FIELDS:
        text = " ".join([f.path, f.label, f.description]).lower()
        assert not any(word in text for word in FORBIDDEN), f.path
    values = {"general": {"ct_url": "https://x.church.tools", "ct_user": "max", "ct_token": "SECRET-TOKEN",
                          "password": "SECRET-PW", "auto_update": True}}
    dumped = json.dumps(describe(values), ensure_ascii=False)
    assert "SECRET" not in dumped
    assert "ct_token" not in dumped and "password" not in dumped


def test_readonly_general_fields() -> None:
    assert _field("general.ct_url").readonly and not _field("general.ct_url").mcp_writable
    assert _field("general.ct_user").readonly
    assert not _field("general.auto_update").readonly
    # E8: Makro-Regeln und Pfade sind über MCP änderbar
    for path in ("playlist.macro_rules", "playlist.show_root", "playlist.song_library", "playlist.macros_file",
                 "playlist.silence_dir", "playlist.pp_api"):
        assert not _field(path).readonly, path
    assert [f.path for f in FIELDS if f.readonly] == ["general.ct_url", "general.ct_user"]


def test_no_sunday_update_field() -> None:
    assert get_field("general.no_sunday_update") is None


# ------------------------------------------------------------------------------ Typen gegen Dataclasses


def _default(path: str) -> Any:
    values = {"format": ExportStyle().to_dict(), "playlist": PlaylistSettings().to_dict(),
              "general": app_settings.load_app_settings()}
    return settings_schema.get_value(values, _field(path))


@pytest.mark.parametrize("f", FIELDS, ids=lambda f: f.path)
def test_default_value_is_valid(f: Field) -> None:
    assert validate(f.path, _default(f.path)) is None


def test_kinds_match_default_types() -> None:
    for f in FIELDS:
        default = _default(f.path)
        if f.kind == "bool":
            assert isinstance(default, bool) or (f.nullable and default is None), f.path
        elif f.kind in ("color", "enum", "font", "str", "path"):
            assert isinstance(default, str) or (f.nullable and default is None), f.path
        elif f.kind in ("list", "macro_rules"):
            assert isinstance(default, list), f.path
        elif f.kind == "hotkeys":
            assert isinstance(default, dict), f.path


def _loaded(path: str, value: Any) -> Any:
    """Wert nach dem toleranten Laden (ExportStyle.from_dict), Pfad im format-Bereich."""
    keys = _field(path).keys
    data: dict[str, Any] = {keys[0]: value} if len(keys) == 1 else {keys[0]: {keys[1]: value}}
    node: Any = ExportStyle.from_dict(data).to_dict()
    for k in keys:
        node = node[k]
    return node


NUMERIC = [f for f in FIELDS if f.kind in ("int", "float")]


@pytest.mark.parametrize("f", NUMERIC, ids=lambda f: f.path)
def test_int_kind_iff_loader_drops_fractions(f: Field) -> None:
    lo, hi = f.minimum, f.maximum
    assert lo is not None and hi is not None
    probe = lo + (hi - lo) / 2 + 0.25  # liegt im Bereich, hat Nachkommastellen
    kept = _loaded(f.path, probe) == pytest.approx(probe)
    assert kept == (f.kind == "float"), f.path


# Grenzen wie export.ExportStyle.from_dict / _text_style klemmen. outline_width: Klemmen auf 0,5, aber der
# int-Standardwert rundet vorher → kleinster speicherbarer Wert 1 (bekannter Fehler, test_settings_files.py).
CLAMPS = {
    "format.lines_per_slide": (1, 12), "format.pairs_per_slide": (1, 6), "format.pair_spacing": (0, 200),
    "format.title_size": (8, 300), "format.meta_size": (8, 300), "format.box_opacity": (0, 1),
    "format.shadow_blur": (0, 50), "format.shadow_distance": (0, 100), "format.shadow_opacity": (0, 1),
    "format.outline_width": (1, 20), "format.letter_spacing": (-10, 50), "format.line_spacing": (0.5, 3),
    "format.main.size": (8, 300), "format.translation.size": (8, 300),
    "format.margin_top": (0, export.SLIDE_H - 50), "format.margin_bottom": (0, export.SLIDE_H - 50),
    "format.margin_left": (0, export.SLIDE_W - 50), "format.margin_right": (0, export.SLIDE_W - 50),
}


def test_every_numeric_field_has_known_bounds() -> None:
    assert {f.path for f in NUMERIC} == set(CLAMPS)


@pytest.mark.parametrize("path", sorted(CLAMPS))
def test_bounds_equal_loader_clamps(path: str) -> None:
    f = _field(path)
    assert (f.minimum, f.maximum) == CLAMPS[path]
    lo, hi = f.minimum, f.maximum
    assert lo is not None and hi is not None
    # Verhalten des Laders: weit außerhalb → genau auf die Grenze geklemmt
    assert _loaded(path, 10_000) == hi
    expected_low = lo if path != "format.outline_width" else 0  # Fehler im Lader (xfail dort)
    assert _loaded(path, -10_000) == expected_low
    # strikt: Grenzen selbst gültig, knapp daneben ungültig
    assert validate(path, hi if f.kind == "float" else int(hi)) is None
    assert validate(path, lo if f.kind == "float" else int(lo)) is None
    step = 1 if f.kind == "int" else 0.01
    for bad in (hi + step, lo - step):
        err = validate(path, bad)
        assert err is not None and err.path == path
        assert f.label in err.message and path in err.message
        assert "zwischen" in err.message


def test_range_message_german() -> None:
    err = validate("format.title_size", 400)
    assert err is not None
    assert err.message == "„Titelfolie: Titelgröße“ (format.title_size): muss zwischen 8 und 300 pt liegen, erhalten: 400."
    err = validate("format.line_spacing", 0.2)
    assert err is not None and "0,5 und 3" in err.message


def test_int_rejects_fraction_accepts_integral_float() -> None:
    err = validate("format.outline_width", 2.5)
    assert err is not None and "ganze Zahl von 1 bis 20" in err.message
    assert validate("format.main.size", 85.0) is None
    assert validate("format.box_opacity", 0.55) is None
    assert validate("format.box_opacity", 1) is None


@pytest.mark.parametrize("value", ["4", True, False, None, [4], {"v": 4}, float("nan"), float("inf")])
def test_numbers_reject_wrong_types(value: Any) -> None:
    assert validate("format.lines_per_slide", value) is not None
    assert validate("format.box_opacity", value) is not None


# ------------------------------------------------------------------------------ bool / null


BOOLS = [f for f in FIELDS if f.kind == "bool"]


@pytest.mark.parametrize("f", BOOLS, ids=lambda f: f.path)
def test_bool_strict(f: Field) -> None:
    assert validate(f.path, True) is None and validate(f.path, False) is None
    bads: list[Any] = ["false", "true", 0, 1, "", [], {}]
    for bad in bads:
        err = validate(f.path, bad)
        assert err is not None, (f.path, bad)
        assert "true oder false" in err.message


def test_string_false_is_rejected_unlike_loader() -> None:
    err = validate("general.auto_update", "false")
    assert err is not None and "general.auto_update" in err.message
    # Lader bleibt tolerant/unverändert
    assert PlaylistSettings.from_dict({"fuzzy": "false"}).fuzzy is True


@pytest.mark.parametrize("f", FIELDS, ids=lambda f: f.path)
def test_null_only_when_nullable(f: Field) -> None:
    err = validate(f.path, None)
    if f.nullable:
        assert err is None
    else:
        assert err is not None and "null" in err.message


def test_nullable_fields_are_exactly_title_style() -> None:
    assert {f.path for f in FIELDS if f.nullable} == {f"format.title.{g.name}" for g in fields(TitleStyle)}
    for f in FIELDS:
        if f.nullable:
            assert f.inherits_from == f"format.main.{f.keys[-1]}"
            source = _field(f.inherits_from)
            assert source.kind == f.kind and not source.nullable


# ------------------------------------------------------------------------------ Enums


def test_enums_match_loader() -> None:
    assert _field("format.align").choices == tuple(export._ALIGN)
    assert _field("format.valign").choices == tuple(export._VALIGN)
    assert _field("format.slide_break").choices == ("lines", "paragraph")
    for f in FIELDS:
        if f.kind == "enum":
            assert len(f.choice_labels) == len(f.choices), f.path
            for choice in f.choices:
                assert validate(f.path, choice) is None
                assert _loaded(f.path, choice) == choice  # Lader behält jeden erlaubten Wert
        else:
            assert f.choices == (), f.path


@pytest.mark.parametrize("value", ["Center", "mitte", "", 1, None, ["center"]])
def test_enum_rejects(value: Any) -> None:
    err = validate("format.align", value)
    assert err is not None and "left, center, right" in err.message


# ------------------------------------------------------------------------------ Farben


COLORS = [f for f in FIELDS if f.kind == "color"]


def test_color_fields() -> None:
    expected = {"format.main.color", "format.translation.color", "format.title.color", "format.background",
                "format.box_color", "format.shadow_color", "format.outline_color", "playlist.header_color",
                "playlist.item_color"}
    assert {f.path for f in COLORS} == expected


@pytest.mark.parametrize("f", COLORS, ids=lambda f: f.path)
def test_colors(f: Field) -> None:
    for good in ("#000000", "#ffffff", "#AbCdEf"):
        assert validate(f.path, good) is None
    for bad in ("#fff", "ffffff", "#gggggg", "#0000000", "red", 0xFFFFFF, " #ffffff"):
        err = validate(f.path, bad)
        assert err is not None and "#rrggbb" in err.message


# ------------------------------------------------------------------------------ Schriften


FONT_FIELDS = [f for f in FIELDS if f.kind == "font"]


def test_font_fields_and_names() -> None:
    assert {f.path for f in FONT_FIELDS} == {"format.main.font", "format.translation.font", "format.title.font"}
    assert list(export.FONTS) == [c["name"] for c in export.font_choices()]


@pytest.mark.parametrize("f", FONT_FIELDS, ids=lambda f: f.path)
def test_fonts(f: Field) -> None:
    for name in export.FONTS:
        assert validate(f.path, name) is None
    err = validate(f.path, "Comic Sans MS")
    assert err is not None and "Schrift „Comic Sans MS“ ist nicht verfügbar" in err.message
    assert "Helvetica" in err.message
    assert validate(f.path, "helvetica") is not None
    assert validate(f.path, 1) is not None


def test_describe_font_choices() -> None:
    by_path = {d["path"]: d for d in describe()}
    assert by_path["format.main.font"]["choices"] == list(export.FONTS)
    custom = {d["path"]: d for d in describe(fonts=["Arial", "Georgia"])}
    assert custom["format.title.font"]["choices"] == ["Arial", "Georgia"]


# ------------------------------------------------------------------------------ Texte, Pfade, Listen


@pytest.mark.parametrize("path", ["playlist.show_root", "playlist.song_library", "playlist.macros_file",
                                  "playlist.silence_dir", "playlist.pp_api", "general.ct_url", "general.ct_user"])
def test_text_and_path_fields(path: str) -> None:
    assert validate(path, "") is None
    assert validate(path, "C:\\Users\\Kirche\\Documents\\ProPresenter") is None
    assert validate(path, "~/Musik/Stille Bilder") is None
    for bad in (1, True, ["a"], None, "a\nb", "x" * (settings_schema.MAX_TEXT + 1)):
        assert validate(path, bad) is not None


def test_path_kind() -> None:
    assert {f.path for f in FIELDS if f.kind == "path"} == {
        "playlist.show_root", "playlist.song_library", "playlist.macros_file", "playlist.silence_dir"}


def test_library_order() -> None:
    assert validate("playlist.library_order", []) is None
    assert validate("playlist.library_order", ["Songs", "Lieder 2024"]) is None
    for bad in ("Songs", ["Songs", 1], [None], {"a": "b"}):
        assert validate("playlist.library_order", bad) is not None


# ------------------------------------------------------------------------------ Makro-Regeln


RULE = {"match": "Abendmahl", "uuid": "2B6A1C3E-0000-4000-8000-000000000001", "name": "Licht aus", "mode": "header"}


def test_macro_rules_valid() -> None:
    assert validate("playlist.macro_rules", []) is None
    assert validate("playlist.macro_rules", [RULE]) is None
    for mode in playlist.MACRO_MODES:
        assert validate("playlist.macro_rules", [{**RULE, "mode": mode}]) is None
    minimal = {"match": "Stille", "uuid": "abc"}
    assert validate("playlist.macro_rules", [minimal]) is None
    # was strikt gültig ist, übernimmt der Lader unverändert (bis auf Standardwerte)
    assert playlist._macro_rules([RULE]) == [RULE]


@pytest.mark.parametrize("rules", [
    "x", {"match": "a"}, [1], [{**RULE, "mode": "after"}], [{**RULE, "match": ""}], [{**RULE, "uuid": "  "}],
    [{k: v for k, v in RULE.items() if k != "uuid"}], [{**RULE, "name": 3}], [{**RULE, "extra": 1}],
    [{**RULE, "match": "a\nb"}], None,
])
def test_macro_rules_invalid(rules: Any) -> None:
    err = validate("playlist.macro_rules", rules)
    assert err is not None and err.path == "playlist.macro_rules"
    assert "Makro-Regeln" in err.message


def test_macro_rule_mode_message_lists_modes() -> None:
    err = validate("playlist.macro_rules", [{**RULE, "mode": "after"}])
    assert err is not None and "header, slide-before, slide-after" in err.message and "Regel 1" in err.message


# ------------------------------------------------------------------------------ Tastenkürzel


def test_hotkeys_valid() -> None:
    assert validate("format.hotkeys", dict(export.DEFAULT_HOTKEYS)) is None
    assert validate("format.hotkeys", {}) is None
    assert validate("format.hotkeys", {"Chorus 2": "", "Verse 7": "7"}) is None
    # gültige Werte übernimmt der Lader unverändert
    hk = {"Chorus 2": "", "Verse 7": "7", "Bridge": "B"}
    assert ExportStyle.from_dict({"hotkeys": hk}).hotkeys == hk


@pytest.mark.parametrize("hotkeys", [
    {"Chorus": "c"}, {"Chorus": "CC"}, {"Chorus": 1}, {"Chorus": None}, {"": "C"}, {" Chorus": "C"},
    {"Verse  1": "A"}, {"Chorus": "Ä"}, ["Chorus"], "C", None,
])
def test_hotkeys_invalid(hotkeys: Any) -> None:
    err = validate("format.hotkeys", hotkeys)
    assert err is not None and err.path == "format.hotkeys"


def test_hotkeys_enabled_is_bool() -> None:
    assert _field("format.hotkeys_enabled").kind == "bool"


# ------------------------------------------------------------------------------ Sonstiges


def test_unknown_path() -> None:
    err = validate("format.title.shadow", True)
    assert err is not None and "Unbekanntes Feld" in err.message
    err = validate("general.ct_token", "x")
    assert err is not None and "Unbekanntes Feld" in err.message


def test_validate_many_collects_all_errors() -> None:
    errors = settings_schema.validate_many({"format.title.bold": True, "format.title_size": 1,
                                            "format.align": "up", "general.auto_update": "false"})
    assert [e.path for e in errors] == ["format.title_size", "format.align", "general.auto_update"]
    assert errors[0].to_dict() == {"path": "format.title_size", "message": errors[0].message}


def test_check_margins() -> None:
    assert settings_schema.check_margins(ExportStyle().to_dict()) == []
    assert settings_schema.check_margins({"margin_top": 500, "margin_bottom": 530}) == []
    errors = settings_schema.check_margins({"margin_top": 500, "margin_bottom": 531,
                                            "margin_left": 1000, "margin_right": 871})
    assert [e.path for e in errors] == ["format.margin_bottom", "format.margin_right"]
    assert "1030" in errors[0].message and "1870" in errors[1].message
    # Lader klemmt genau dort
    assert ExportStyle.from_dict({"margin_top": 500, "margin_bottom": 531}).margin_bottom == 530
    assert settings_schema.check_margins({"margin_top": "x", "margin_bottom": 2000}) == []


def test_describe_structure_and_values() -> None:
    style = ExportStyle.from_dict({"title": {"bold": False}}).to_dict()
    values = {"format": style, "playlist": PlaylistSettings().to_dict(),
              "general": {"ct_url": "https://x.church.tools", "ct_user": "max", "auto_update": True}}
    out = describe(values)
    assert [d["path"] for d in out] == [f.path for f in FIELDS]
    json.dumps(out)  # JSON-tauglich
    by_path = {d["path"]: d for d in out}
    bold = by_path["format.title.bold"]
    assert bold["value"] is False and "inherited" not in bold and bold["nullable"] is True
    font = by_path["format.title.font"]
    assert font["value"] is None and font["inherited"] == "Helvetica"
    assert by_path["format.title_size"] == {**by_path["format.title_size"], "type": "int", "minimum": 8,
                                            "maximum": 300, "value": 130, "readonly": False}
    assert by_path["general.ct_url"]["readonly"] is True and by_path["general.ct_url"]["value"] == "https://x.church.tools"
    assert by_path["format.align"]["choiceLabels"] == ["Links", "Mitte", "Rechts"]
    assert by_path["playlist.macro_rules"]["choices"] == list(playlist.MACRO_MODES)


def test_describe_without_values() -> None:
    out = describe()
    assert len(out) == len(FIELDS)
    assert all("value" not in d for d in out)
    partial = {d["path"]: d for d in describe({"general": {"auto_update": False}})}
    assert partial["general.auto_update"]["value"] is False
    assert "value" not in partial["general.ct_url"]
