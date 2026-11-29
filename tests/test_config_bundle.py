"""Sicherungsdatei bauen, lesen, prüfen (T18, docs/architecture.md 6, AK-1.2, AK-1.3, AK-1.6, AK-1.7)."""

from __future__ import annotations

import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from songbridge import app_settings, config_bundle
from songbridge.config_bundle import (
    FORMAT_VERSION,
    KIND,
    MAX_BYTES,
    BundleError,
    CheckedBundle,
    State,
    build_bundle,
    default_sections,
    dumps_bundle,
    load_bundle,
    parse_bundle,
    read_state,
    validate_bundle,
)
from songbridge.propresenter import export, playlist
from songbridge.propresenter.export import ExportStyle
from songbridge.propresenter.playlist import PlaylistSettings

NOW = datetime(2026, 11, 29, 10, 32, tzinfo=timezone(timedelta(hours=1)))
SECTIONS = ["format", "playlist", "paths", "churchtools", "updates", "aliases"]


def _fixture(fixtures_dir: Path, name: str) -> bytes:
    return (fixtures_dir / "settings" / name).read_bytes()


def _check(bundle: dict[str, Any]) -> CheckedBundle:
    return validate_bundle(parse_bundle(json.dumps(bundle).encode("utf-8")))


def _minimal(**sections: Any) -> dict[str, Any]:
    return {"kind": KIND, "format_version": FORMAT_VERSION, "sections": sections}


@pytest.fixture
def saved_settings(data_dir: Path) -> None:
    """Eigene Einstellungen in allen Dateien, inkl. Login-Token."""
    style = ExportStyle()
    style.lines_per_slide = 3
    style.main.font = "Arial"
    style.title.bold = True
    export.save_style(style)
    pl = PlaylistSettings(show_root="/Users/alt/ProPresenter", silence_dir="/Users/alt/Stille", pp_api="localhost:1025",
                          include_items=True,
                          macro_rules=[{"match": "Predigt", "uuid": "abc-1", "name": "Licht", "mode": "header"}])
    playlist.save_settings(pl)
    app_settings.save_app_settings(ct_url="https://gemeinde.church.tools", ct_user="technik",
                                   ct_token="GEHEIM-TOKEN-123", auto_update=False)
    app_settings.save_aliases({"Way Maker (1)": "Way Maker"})


# ------------------------------------------------------------------------------ read_state / build_bundle


def test_read_state_reads_all_files_without_token(saved_settings: None) -> None:
    state = read_state()
    assert state.format["lines_per_slide"] == 3
    assert state.format["title"]["bold"] is True
    assert state.playlist["show_root"] == "/Users/alt/ProPresenter"
    assert state.general == {"ct_url": "https://gemeinde.church.tools", "ct_user": "technik", "auto_update": False}
    assert state.aliases == {"Way Maker (1)": "Way Maker"}
    assert "GEHEIM" not in json.dumps(state.values())


def test_read_state_defaults_on_empty_data_dir() -> None:
    state = read_state()
    assert state.format == ExportStyle().to_dict()
    assert state.playlist == PlaylistSettings().to_dict()
    assert state.aliases == {}


def test_build_bundle_metadata_and_sections(saved_settings: None) -> None:
    bundle = build_bundle(read_state(), "2026.11.29.57", NOW)
    assert bundle["kind"] == KIND
    assert bundle["format_version"] == FORMAT_VERSION
    assert bundle["app_version"] == "2026.11.29.57"
    assert bundle["created"] == "2026-11-29T10:32:00+01:00"
    s = bundle["sections"]
    assert list(s) == SECTIONS
    assert s["format"]["main"]["font"] == "Arial"
    assert s["format"]["title"]["bold"] is True
    assert s["playlist"]["include_items"] is True
    assert s["playlist"]["macro_rules"][0]["match"] == "Predigt"
    assert s["paths"] == {"show_root": "/Users/alt/ProPresenter", "song_library": "", "macros_file": "",
                          "silence_dir": "/Users/alt/Stille", "pp_api": "localhost:1025"}
    assert not set(config_bundle.PATH_KEYS) & set(s["playlist"])  # Pfade nur im eigenen Bereich (E7)
    assert s["churchtools"] == {"ct_url": "https://gemeinde.church.tools", "ct_user": "technik"}
    assert s["updates"] == {"auto_update": False}
    assert s["aliases"] == {"Way Maker (1)": "Way Maker"}  # E7: pp_aliases gehören dazu


def test_build_bundle_never_contains_token_or_password(saved_settings: None, memory_keyring: Any) -> None:
    memory_keyring.set_password("SongBridge", "technik", "PASSWORT-XYZ")
    raw = dumps_bundle(build_bundle(read_state(), "dev", NOW)).decode("utf-8")
    for forbidden in ("GEHEIM-TOKEN-123", "PASSWORT-XYZ", "ct_token", "password", "token"):
        assert forbidden not in raw


def test_build_bundle_is_an_allowlist() -> None:
    fmt = ExportStyle().to_dict()
    fmt["secret"] = "x"
    fmt["main"]["extra"] = "y"
    pl = PlaylistSettings().to_dict()
    pl["ct_token"] = "z"
    state = State(format=fmt, playlist=pl,
                  general={"ct_url": "", "ct_user": "", "auto_update": True, "ct_token": "TOK", "password": "PW"})
    raw = dumps_bundle(build_bundle(state, "dev", NOW)).decode("utf-8")
    for forbidden in ("secret", "extra", "ct_token", "TOK", "PW"):
        assert forbidden not in raw


def test_build_bundle_naive_time_gets_offset() -> None:
    created = build_bundle(read_state(), "dev", datetime(2026, 1, 2, 3, 4, 5))["created"]
    assert datetime.fromisoformat(created).utcoffset() is not None


def test_bundle_filename_and_dump() -> None:
    assert config_bundle.bundle_filename(NOW) == "SongBridge-Einstellungen-2026-11-29.json"
    raw = dumps_bundle({"a": "Größer"})
    assert raw == '{\n  "a": "Größer"\n}\n'.encode()


def test_roundtrip_own_export_is_valid_and_equal(saved_settings: None) -> None:
    bundle = build_bundle(read_state(), "dev", NOW)
    checked = load_bundle(dumps_bundle(bundle))
    assert checked.ok and checked.ignored == [] and checked.credentials == [] and checked.missing == []
    assert checked.notices() == []
    assert checked.sections == bundle["sections"]


def test_roundtrip_defaults_equal_default_sections() -> None:
    checked = load_bundle(dumps_bundle(build_bundle(read_state(), "dev", NOW)))
    assert checked.sections == default_sections()


# ------------------------------------------------------------------------------ Fixtures


def test_fixture_valid_v1(fixtures_dir: Path) -> None:
    checked = load_bundle(_fixture(fixtures_dir, "bundle_v1.json"))
    assert checked.parsed.format_version == 1 and not checked.parsed.older and not checked.parsed.newer
    assert checked.parsed.app_version == "2026.11.29.57"
    assert checked.notices() == []
    assert checked.sections["format"]["title"] == {"font": None, "color": "#ff0000", "bold": True,
                                                   "italic": None, "uppercase": None}
    assert checked.sections["paths"]["song_library"] == "/Users/alt/Documents/ProPresenter/Libraries/Songs"
    assert checked.sections["churchtools"]["ct_user"] == "technik"
    assert checked.sections["aliases"]["Größer (alt)"] == "Größer"


def test_fixture_missing_fields_get_defaults(fixtures_dir: Path) -> None:
    checked = load_bundle(_fixture(fixtures_dir, "bundle_missing_fields.json"))
    defaults = default_sections()
    fmt = checked.sections["format"]
    assert fmt["lines_per_slide"] == 2
    assert fmt["main"] == {**defaults["format"]["main"], "size": 100}
    assert fmt["title"] == {**defaults["format"]["title"], "italic": True}
    assert fmt["translation"] == defaults["format"]["translation"]
    assert fmt["hotkeys"] == defaults["format"]["hotkeys"]
    assert checked.sections["churchtools"] == {"ct_url": "https://gemeinde.church.tools", "ct_user": ""}
    assert set(checked.sections) == {"format", "churchtools"}
    assert checked.missing == ["playlist", "paths", "updates", "aliases"]


def test_fixture_newer_version_is_read_with_notice(fixtures_dir: Path) -> None:
    checked = load_bundle(_fixture(fixtures_dir, "bundle_newer.json"))
    assert checked.parsed.newer
    assert sorted(checked.ignored) == ["checksum", "format.title.shadow", "format.transition", "lyrics_db"]
    assert checked.notices() == [
        "Die Sicherung stammt aus einer neueren SongBridge (2.0). Erst aktualisieren empfohlen.",
        "4 unbekannte Einträge werden ignoriert.",
    ]
    assert "transition" not in checked.sections["format"]
    assert "lyrics_db" not in checked.sections


def test_fixture_foreign_json(fixtures_dir: Path) -> None:
    with pytest.raises(BundleError) as exc:
        parse_bundle(_fixture(fixtures_dir, "bundle_foreign.json"))
    assert exc.value.code == "foreign"
    assert "keine SongBridge-Sicherung (Kennung fehlt)" in exc.value.message


def test_fixture_broken_json(fixtures_dir: Path) -> None:
    with pytest.raises(BundleError) as exc:
        parse_bundle(_fixture(fixtures_dir, "bundle_broken.json"))
    assert exc.value.code == "unreadable"
    assert exc.value.message.startswith("Die Datei lässt sich nicht lesen.")


def test_fixture_with_token_drops_credentials(fixtures_dir: Path) -> None:
    checked = load_bundle(_fixture(fixtures_dir, "bundle_with_token.json"))
    assert sorted(checked.credentials) == ["churchtools.ct_token", "churchtools.password", "ct_token",
                                           "format.main.Password", "updates.token"]
    assert "Anmeldedaten in der Datei wurden ignoriert." in checked.notices()
    assert "SECRET" not in json.dumps(checked.sections)
    assert checked.ignored == []


# ------------------------------------------------------------------------------ parse_bundle


@pytest.mark.parametrize("raw", [b"", b"\xff\xfe\x00", b"{", b"[1, 2", "{\"kind\": \"ä\"".encode("latin-1"),
                                 b"[" * 100_000])
def test_parse_unreadable(raw: bytes) -> None:
    with pytest.raises(BundleError) as exc:
        parse_bundle(raw)
    assert exc.value.code == "unreadable"


@pytest.mark.parametrize("data", [[1, 2], "text", 3, None, {"kind": "andere-app"}, {"sections": {}},
                                  {"Kind": KIND, "format_version": 1, "sections": {}}])
def test_parse_foreign(data: Any) -> None:
    with pytest.raises(BundleError) as exc:
        parse_bundle(json.dumps(data).encode())
    assert exc.value.code == "foreign"


def test_parse_too_large() -> None:
    raw = json.dumps(_minimal(format={"x": "a" * MAX_BYTES})).encode()
    with pytest.raises(BundleError) as exc:
        parse_bundle(raw)
    assert (exc.value.code, exc.value.message) == ("too_large", "Das ist keine Einstellungsdatei.")


def test_parse_accepts_utf8_bom() -> None:
    raw = b"\xef\xbb\xbf" + json.dumps(_minimal()).encode()
    assert parse_bundle(raw).sections == {}


@pytest.mark.parametrize("version", [None, "1", 1.0, True, -1])
def test_parse_bad_format_version(version: Any) -> None:
    data: dict[str, Any] = {"kind": KIND, "sections": {}}
    if version is not None:
        data["format_version"] = version
    with pytest.raises(BundleError) as exc:
        parse_bundle(json.dumps(data).encode())
    assert exc.value.code == "invalid"
    assert "Formatversion" in exc.value.message and "Es wurde nichts geändert." in exc.value.message


@pytest.mark.parametrize("sections", [None, [], "x"])
def test_parse_bad_sections(sections: Any) -> None:
    data: dict[str, Any] = {"kind": KIND, "format_version": 1}
    if sections is not None:
        data["sections"] = sections
    with pytest.raises(BundleError) as exc:
        parse_bundle(json.dumps(data).encode())
    assert exc.value.code == "invalid"


def test_parse_older_version_runs_migrations(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []

    def v0_to_v1(data: dict[str, Any]) -> dict[str, Any]:
        calls.append(data["format_version"])
        data = copy.deepcopy(data)
        data["sections"] = {"format": {"lines_per_slide": data["sections"]["format"]["zeilen"]}}
        data["format_version"] = 1
        return data

    monkeypatch.setitem(config_bundle.MIGRATIONS, 0, v0_to_v1)
    raw = json.dumps({"kind": KIND, "format_version": 0, "sections": {"format": {"zeilen": 5}}}).encode()
    parsed = parse_bundle(raw)
    assert calls == [0]
    assert parsed.format_version == 0 and parsed.older
    assert parsed.notices() == ["Ältere Sicherung (Formatversion 0) – fehlende Werte bekommen Standardwerte."]
    checked = validate_bundle(parsed)
    assert checked.ok and checked.sections["format"]["lines_per_slide"] == 5


def test_parse_older_version_without_migration_is_read() -> None:
    raw = json.dumps({"kind": KIND, "format_version": 0, "sections": {"updates": {"auto_update": False}}}).encode()
    checked = load_bundle(raw)
    assert checked.parsed.older and checked.sections == {"updates": {"auto_update": False}}


def test_migrations_table_is_empty_today() -> None:
    assert config_bundle.MIGRATIONS == {}


def test_newer_version_without_app_version_names_format_version() -> None:
    parsed = parse_bundle(json.dumps({"kind": KIND, "format_version": 7, "sections": {}}).encode())
    assert parsed.notices() == ["Die Sicherung stammt aus einer neueren SongBridge (Formatversion 7). "
                                "Erst aktualisieren empfohlen."]


# ------------------------------------------------------------------------------ validate_bundle


def test_invalid_values_reject_whole_bundle() -> None:
    checked = _check(_minimal(format={"title_size": 9000, "main": {"color": "blau"}, "lines_per_slide": 3},
                              updates={"auto_update": True}))
    assert not checked.ok
    assert checked.sections == {}
    assert [e.path for e in checked.errors] == ["format.title_size", "format.main.color"]
    err = checked.error()
    assert err.code == "invalid"
    assert err.message.startswith("Die Datei enthält ungültige Werte: Formatierung → „Titelfolie: Titelgröße“")
    assert "zwischen 8 und 300 pt liegen, erhalten: 9000" in err.message
    assert err.message.endswith("Es wurde nichts geändert.")
    assert len(err.details) == 2 and err.more == 0
    with pytest.raises(BundleError):
        load_bundle(json.dumps(_minimal(format={"title_size": 9000})).encode())


def test_error_lists_at_most_five() -> None:
    fmt = {"lines_per_slide": 99, "pairs_per_slide": 99, "align": "x", "valign": "x", "background": "x",
           "box_color": "x", "shadow": "ja", "outline": 1}
    err = _check(_minimal(format=fmt)).error()
    assert len(err.details) == 5 and err.more == 3
    assert "… und 3 weitere." in err.message
    assert err.to_dict() == {"code": "invalid", "error": err.message, "details": err.details, "more": 3}


def test_validation_is_strict_no_coercion() -> None:
    for bad in ({"lines_per_slide": "4"}, {"lines_per_slide": 4.5}, {"smart_breaks": 1}, {"main": {"font": "Comic"}},
                {"title": {"bold": "true"}}, {"hotkeys": {"Chorus": "c"}}):
        assert not _check(_minimal(format=bad)).ok, bad
    assert _check(_minimal(format={"title": {"bold": None}})).ok


def test_margins_checked_together() -> None:
    checked = _check(_minimal(format={"margin_top": 600, "margin_bottom": 600}))
    assert [e.path for e in checked.errors] == ["format.margin_bottom"]
    assert checked.errors[0].message.startswith("Formatierung → ")


def test_margins_check_uses_defaults_for_missing() -> None:
    assert not _check(_minimal(format={"margin_top": 900})).ok  # Standard margin_bottom = 190
    assert _check(_minimal(format={"margin_top": 800})).ok


def test_group_must_be_object() -> None:
    checked = _check(_minimal(format={"main": "groß"}))
    assert [e.path for e in checked.errors] == ["format.main"]


def test_section_must_be_object() -> None:
    checked = _check(_minimal(playlist=[1]))
    assert [e.path for e in checked.errors] == ["playlist"]
    assert checked.errors[0].message.startswith("Playlist → ")


def test_paths_in_playlist_section_are_ignored() -> None:
    checked = _check(_minimal(playlist={"show_root": "/x", "fuzzy": False}))
    assert checked.ok and checked.ignored == ["playlist.show_root"]
    assert "show_root" not in checked.sections["playlist"]
    assert checked.sections["playlist"]["fuzzy"] is False


def test_paths_and_churchtools_validated_strictly() -> None:
    assert not _check(_minimal(paths={"show_root": 3})).ok
    assert not _check(_minimal(paths={"silence_dir": "a\nb"})).ok
    assert not _check(_minimal(churchtools={"ct_user": ["x"]})).ok
    assert not _check(_minimal(updates={"auto_update": "ja"})).ok
    checked = _check(_minimal(paths={"song_library": "/nicht/da"}, churchtools={"ct_user": "neu"}))
    assert checked.ok
    assert checked.sections["paths"]["song_library"] == "/nicht/da"  # keine Existenzprüfung (AK-1.8)
    assert checked.sections["churchtools"] == {"ct_url": "", "ct_user": "neu"}


def test_macro_rules_validated() -> None:
    assert not _check(_minimal(playlist={"macro_rules": [{"match": "", "uuid": "u"}]})).ok
    assert not _check(_minimal(playlist={"macro_rules": [{"match": "a", "uuid": "u", "mode": "laut"}]})).ok
    assert _check(_minimal(playlist={"macro_rules": [{"match": "a", "uuid": "u"}]})).ok


def test_aliases_validated() -> None:
    assert _check(_minimal(aliases={"A (1)": "A"})).sections["aliases"] == {"A (1)": "A"}
    for bad in ({"A": 1}, {"A": ""}, {" ": "B"}, {"A\n": "B"}, {"A": None}):
        assert not _check(_minimal(aliases=bad)).ok, bad
    too_many = {f"L{i}": "X" for i in range(config_bundle.MAX_ALIASES + 1)}
    assert [e.path for e in _check(_minimal(aliases=too_many)).errors] == ["aliases"]


def test_credentials_in_aliases_and_as_section_dropped() -> None:
    checked = _check(_minimal(aliases={"token": "x", "A (1)": "A"}, password={"x": 1}))
    assert checked.ok
    assert sorted(checked.credentials) == ["aliases.token", "password"]
    assert checked.sections["aliases"] == {"A (1)": "A"}
    assert "password" not in checked.sections


def test_unknown_notice_singular() -> None:
    checked = _check(_minimal(updates={"auto_update": True, "channel": "beta"}))
    assert checked.ok and checked.notices() == ["1 unbekannter Eintrag wird ignoriert."]


def test_validated_sections_are_independent_copies() -> None:
    bundle = _minimal(format={"hotkeys": {"Chorus": "C"}})
    parsed = parse_bundle(json.dumps(bundle).encode())
    checked = validate_bundle(parsed)
    checked.sections["format"]["hotkeys"]["Chorus"] = "X"
    assert parsed.sections["format"]["hotkeys"]["Chorus"] == "C"
    assert default_sections()["format"]["hotkeys"] == ExportStyle().hotkeys


def test_validated_sections_load_unchanged_through_tolerant_loaders(fixtures_dir: Path) -> None:
    """Strikt geprüfte Werte werden von den Ladefunktionen nicht mehr verändert (T19 schreibt sie so)."""
    checked = load_bundle(_fixture(fixtures_dir, "bundle_v1.json"))
    fmt = checked.sections["format"]
    assert ExportStyle.from_dict(copy.deepcopy(fmt)).to_dict() == fmt
    pl = {**checked.sections["playlist"], **checked.sections["paths"]}
    assert PlaylistSettings.from_dict(copy.deepcopy(pl)).to_dict() == pl
