"""Sicherungsdatei vergleichen und anwenden (T19, docs/architecture.md 6.3/6.4, AK-1.4, AK-1.5, AK-1.6, AK-1.8)."""

from __future__ import annotations

import json
import os
import stat
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from songbridge import app_settings, config_bundle, settings_store
from songbridge.config_bundle import (
    FORMAT_VERSION,
    KEEP_BACKUPS,
    KIND,
    ApplyError,
    BundleError,
    CheckedBundle,
    apply,
    build_bundle,
    current_rev,
    diff,
    dumps_bundle,
    list_backups,
    load_backup,
    load_bundle,
    parse_bundle,
    path_warnings,
    read_state,
    validate_bundle,
)
from songbridge.propresenter import export, playlist
from songbridge.propresenter.export import ExportStyle
from songbridge.propresenter.playlist import PlaylistSettings

NOW = datetime(2026, 11, 29, 10, 32, 5)
ALL = list(config_bundle.SECTION_ORDER)
TOKEN = "GEHEIM-TOKEN-123"


def _check(bundle: dict[str, Any]) -> CheckedBundle:
    return validate_bundle(parse_bundle(json.dumps(bundle).encode("utf-8")))


def _minimal(**sections: Any) -> dict[str, Any]:
    return {"kind": KIND, "format_version": FORMAT_VERSION, "sections": sections}


def _files() -> list[Path]:
    return [export.SETTINGS_PATH, playlist.SETTINGS_PATH, app_settings.APP_SETTINGS_PATH, app_settings.ALIASES_PATH]


def _contents() -> dict[str, bytes | None]:
    return {p.name: (p.read_bytes() if p.exists() else None) for p in _files()}


def _apply(bundle: dict[str, Any] | CheckedBundle, sections: list[str] | None = None, **kw: Any) -> Any:
    checked = bundle if isinstance(bundle, CheckedBundle) else _check(bundle)
    kw.setdefault("app_version", "test")
    kw.setdefault("reason", "vor-import")
    return apply(checked, ALL if sections is None else sections, **kw)


@pytest.fixture
def saved_settings(data_dir: Path) -> None:
    """Eigene Einstellungen in allen Dateien, inkl. Login-Token."""
    style = ExportStyle()
    style.lines_per_slide = 3
    style.main.font = "Arial"
    export.save_style(style)
    playlist.save_settings(PlaylistSettings(show_root="/Users/alt/ProPresenter", silence_dir="/Users/alt/Stille",
                                            include_items=True, pp_api="localhost:1025"))
    app_settings.save_app_settings(ct_url="https://gemeinde.church.tools", ct_user="technik", ct_token=TOKEN,
                                   auto_update=False)
    app_settings.save_aliases({"Way Maker (1)": "Way Maker"})


@pytest.fixture
def other_bundle(saved_settings: None) -> dict[str, Any]:
    """Sicherung eines anderen Rechners: in jedem Bereich etwas anders."""
    bundle = build_bundle(read_state(), "2026.11.29.57", NOW)
    s = bundle["sections"]
    s["format"]["title"]["bold"] = True
    s["format"]["lines_per_slide"] = 5
    s["playlist"]["include_items"] = False
    s["paths"]["silence_dir"] = "/Users/neu/Stille"
    s["churchtools"]["ct_user"] = "beamer"
    s["updates"]["auto_update"] = True
    s["aliases"] = {"Way Maker (1)": "Way Maker", "10000 Reasons (2)": "10000 Reasons"}
    return bundle


# ------------------------------------------------------------------------------ diff


def test_diff_own_export_is_same_everywhere(saved_settings: None) -> None:
    state = read_state()
    result = diff(state, load_bundle(dumps_bundle(build_bundle(state, "dev", NOW))))
    assert [d.section for d in result] == ALL
    assert {d.status for d in result} == {"same"}
    assert all(d.changes == [] for d in result)


def test_diff_field_details(other_bundle: dict[str, Any]) -> None:
    result = {d.section: d for d in diff(read_state(), _check(other_bundle))}
    assert {name: d.status for name, d in result.items()} == dict.fromkeys(ALL, "changed")
    fmt = {c.path: c for c in result["format"].changes}
    assert set(fmt) == {"format.title.bold", "format.lines_per_slide"}
    assert (fmt["format.title.bold"].label, fmt["format.title.bold"].old, fmt["format.title.bold"].new) == (
        "Titelfolie: Fett", None, True)
    assert (fmt["format.lines_per_slide"].old, fmt["format.lines_per_slide"].new) == (3, 5)
    assert [(c.path, c.old, c.new) for c in result["playlist"].changes] == [("playlist.include_items", True, False)]
    assert [(c.path, c.label, c.old, c.new) for c in result["paths"].changes] == [
        ("playlist.silence_dir", "Ordner mit Stille-Bildern", "/Users/alt/Stille", "/Users/neu/Stille")]
    assert [(c.path, c.old, c.new) for c in result["churchtools"].changes] == [("general.ct_user", "technik", "beamer")]
    assert [(c.path, c.old, c.new) for c in result["updates"].changes] == [("general.auto_update", False, True)]
    assert [(c.path, c.label, c.old, c.new) for c in result["aliases"].changes] == [
        ("aliases.10000 Reasons (2)", "Zuordnung „10000 Reasons (2)“", None, "10000 Reasons")]
    as_dict = result["format"].to_dict()
    assert as_dict["label"] == "Formatierung" and as_dict["status"] == "changed"
    assert {"path", "label", "old", "new"} == set(as_dict["changes"][0])
    json.dumps([d.to_dict() for d in result.values()])  # JSON-fähig für die Vorschau


def test_diff_sections_not_in_file_are_missing(saved_settings: None) -> None:
    result = {d.section: d for d in diff(read_state(), _check(_minimal(updates={"auto_update": False})))}
    assert result["updates"].status == "same"
    assert {name for name, d in result.items() if d.status == "missing"} == set(ALL) - {"updates"}


def test_diff_shows_defaults_for_missing_fields(saved_settings: None) -> None:
    """Fehlende Felder bekommen Standardwerte (AK-1.7) – das zeigt die Vorschau als Änderung."""
    result = {d.section: d for d in diff(read_state(), _check(_minimal(format={"lines_per_slide": 3})))}
    changes = {c.path: (c.old, c.new) for c in result["format"].changes}
    assert changes == {"format.main.font": ("Arial", "Helvetica")}


def test_diff_compares_normalized_values(saved_settings: None) -> None:
    """85 und 85.0 sind gleich; ein Pfad mit Leerzeichen am Rand wird wie beim Speichern bereinigt."""
    bundle = build_bundle(read_state(), "dev", NOW)
    bundle["sections"]["format"]["main"]["size"] = 85
    bundle["sections"]["paths"]["silence_dir"] = "  /Users/alt/Stille  "
    result = {d.section: d.status for d in diff(read_state(), _check(bundle))}
    assert result["format"] == "same" and result["paths"] == "same"


# ------------------------------------------------------------------------------ apply


def test_apply_writes_all_sections_and_keeps_token(other_bundle: dict[str, Any], memory_keyring: Any) -> None:
    memory_keyring.set_password("SongBridge", "technik", "PASSWORT-XYZ")
    passwords = dict(memory_keyring.passwords)
    result = _apply(other_bundle)
    assert result.sections == ALL
    assert result.files == ["export_settings.json", "playlist_settings.json", "app_settings.json", "pp_aliases.json"]
    assert result.ct_changed is True
    state = read_state()
    assert state.format["title"]["bold"] is True and state.format["lines_per_slide"] == 5
    assert state.playlist["include_items"] is False
    assert state.playlist["silence_dir"] == "/Users/neu/Stille"
    assert state.playlist["show_root"] == "/Users/alt/ProPresenter"
    assert state.general == {"ct_url": "https://gemeinde.church.tools", "ct_user": "beamer", "auto_update": True}
    assert state.aliases == {"Way Maker (1)": "Way Maker", "10000 Reasons (2)": "10000 Reasons"}
    assert app_settings.load_app_settings()["ct_token"] == TOKEN
    assert memory_keyring.passwords == passwords
    assert diff(read_state(), _check(other_bundle))[0].status == "same"


def test_apply_writes_files_like_the_save_functions(other_bundle: dict[str, Any], tmp_path: Path) -> None:
    _apply(other_bundle)
    written = _contents()
    # dieselben Werte noch einmal über die bestehenden save_*-Funktionen schreiben → byte-gleich
    state = read_state()
    export.save_style(ExportStyle.from_dict(state.format))
    playlist.save_settings(PlaylistSettings.from_dict(state.playlist))
    app_settings.save_app_settings(**state.general)
    app_settings.save_aliases(state.aliases)
    assert _contents() == written
    if sys.platform != "win32":
        assert stat.S_IMODE(app_settings.APP_SETTINGS_PATH.stat().st_mode) == 0o600


def test_apply_only_chosen_sections(other_bundle: dict[str, Any]) -> None:
    before = _contents()
    result = _apply(other_bundle, ["updates"])
    assert result.sections == ["updates"] and result.files == ["app_settings.json"]
    after = _contents()
    assert {name for name in before if before[name] != after[name]} == {"app_settings.json"}
    general = read_state().general
    assert general["auto_update"] is True and general["ct_user"] == "technik"
    assert result.ct_changed is False
    assert app_settings.load_app_settings()["ct_token"] == TOKEN


def test_apply_paths_only_keeps_playlist_options(other_bundle: dict[str, Any]) -> None:
    _apply(other_bundle, ["paths"])
    pl = read_state().playlist
    assert pl["silence_dir"] == "/Users/neu/Stille"
    assert pl["include_items"] is True  # Playlist-Bereich nicht gewählt


def test_apply_playlist_only_keeps_paths(other_bundle: dict[str, Any]) -> None:
    _apply(other_bundle, ["playlist"])
    pl = read_state().playlist
    assert pl["include_items"] is False
    assert pl["silence_dir"] == "/Users/alt/Stille"
    assert pl["pp_api"] == "localhost:1025"


def test_apply_playlist_and_paths_write_one_file(other_bundle: dict[str, Any]) -> None:
    result = _apply(other_bundle, ["playlist", "paths"])
    assert result.files == ["playlist_settings.json"]
    pl = read_state().playlist
    assert pl["include_items"] is False and pl["silence_dir"] == "/Users/neu/Stille"


def test_apply_skips_sections_missing_in_file(saved_settings: None) -> None:
    before = _contents()
    result = _apply(_minimal(updates={"auto_update": True}))
    assert result.sections == ["updates"]
    after = _contents()
    assert [n for n in before if before[n] != after[n]] == ["app_settings.json"]


def test_apply_on_empty_data_dir_creates_files(other_bundle: dict[str, Any], data_dir: Path) -> None:
    checked = _check(other_bundle)
    for p in _files():
        p.unlink()
    _apply(checked)
    assert all(p.exists() for p in _files())
    assert read_state().general["ct_user"] == "beamer"
    assert app_settings.load_app_settings()["ct_token"] == ""


def test_apply_writes_backup_of_previous_state(other_bundle: dict[str, Any], data_dir: Path) -> None:
    previous = read_state()
    result = _apply(other_bundle, now=NOW)
    assert result.backup == "2026-11-29_103205_vor-import.json"
    path = data_dir / "backup" / "einstellungen" / result.backup
    raw = path.read_bytes()
    assert TOKEN.encode() not in raw
    backup = load_bundle(raw)
    assert backup.parsed.app_version == "test"
    assert backup.sections == build_bundle(previous, "test", NOW)["sections"]
    assert load_backup(result.backup).sections == backup.sections
    # Wiederherstellen = Import derselben Datei
    _apply(backup, reason="vor-wiederherstellung")
    assert read_state() == previous


def test_apply_invalid_bundle_writes_nothing(saved_settings: None, data_dir: Path) -> None:
    before = _contents()
    checked = _check(_minimal(format={"lines_per_slide": 99}, updates={"auto_update": False}))
    with pytest.raises(BundleError) as exc:
        apply(checked, ALL, "vor-import", app_version="test")
    assert exc.value.code == "invalid"
    assert _contents() == before
    assert not (data_dir / "backup").exists()


@pytest.mark.parametrize(("sections", "reason"), [(["format", "nope"], "vor-import"), ([], "vor-import"),
                                                  (["format"], "einfach-so")])
def test_apply_rejects_bad_arguments(other_bundle: dict[str, Any], data_dir: Path, sections: list[str],
                                     reason: str) -> None:
    before = _contents()
    with pytest.raises(ValueError):
        apply(_check(other_bundle), sections, reason, app_version="test")
    assert _contents() == before
    assert list_backups() == []


def test_apply_stale_revision_writes_nothing(other_bundle: dict[str, Any]) -> None:
    rev = current_rev()
    app_settings.save_aliases({"x": "y"})  # in der Zwischenzeit geändert
    before = _contents()
    with pytest.raises(settings_store.StaleRevisionError):
        _apply(other_bundle, base_rev=rev)
    assert _contents() == before
    assert list_backups() == []
    assert _apply(other_bundle, base_rev=current_rev()).sections == ALL


def test_current_rev_changes_with_every_section(saved_settings: None) -> None:
    revs = {current_rev()}
    app_settings.save_aliases({"a": "b"})
    revs.add(current_rev())
    app_settings.save_app_settings(auto_update=True)
    revs.add(current_rev())
    style = export.load_style()
    style.outline = True
    export.save_style(style)
    revs.add(current_rev())
    assert len(revs) == 4
    assert current_rev() == current_rev(read_state())


def test_apply_rolls_back_when_second_replace_fails(other_bundle: dict[str, Any], data_dir: Path,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    before = _contents()
    targets = {str(p) for p in _files()}
    real_replace = os.replace
    calls: list[str] = []

    def failing_replace(src: Any, dst: Any) -> None:
        if str(dst) in targets and ".import-" in str(src):
            calls.append(Path(dst).name)
            if len(calls) == 2:
                raise OSError(28, "No space left on device")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", failing_replace)
    with pytest.raises(ApplyError) as exc:
        _apply(other_bundle)
    assert calls == ["export_settings.json", "playlist_settings.json"]
    assert exc.value.code == "write_failed"
    assert "Es gilt weiter der vorherige Stand." in exc.value.message
    assert "No space left on device" in exc.value.message
    monkeypatch.setattr(os, "replace", real_replace)
    assert _contents() == before  # auch die schon ersetzte export_settings.json ist zurück
    assert app_settings.load_app_settings()["ct_token"] == TOKEN
    leftovers = [p.name for p in data_dir.iterdir() if ".import-" in p.name or ".restore-" in p.name]
    assert leftovers == []
    assert len(list_backups()) == 1  # die Sicherung bleibt


def test_apply_rollback_removes_files_that_did_not_exist(other_bundle: dict[str, Any], data_dir: Path,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    checked = _check(other_bundle)
    for p in _files():
        p.unlink()
    real_replace = os.replace
    count = 0

    def failing_replace(src: Any, dst: Any) -> None:
        nonlocal count
        if ".import-" in str(src) and Path(dst).parent == data_dir:
            count += 1
            if count == 3:
                raise OSError(5, "Input/output error")  # PermissionError würde wiederholt (Review M2)
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", failing_replace)
    with pytest.raises(ApplyError):
        _apply(checked)
    assert not any(p.exists() for p in _files())


def test_apply_rolls_back_when_writing_a_temp_file_fails(other_bundle: dict[str, Any],
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    before = _contents()
    real = config_bundle._write_temp
    count = 0

    def failing(path: Path, text: str, mode: int | None) -> Path:
        nonlocal count
        if path.parent.name != "einstellungen":
            count += 1
            if count == 4:
                raise OSError(5, "Input/output error")
        return real(path, text, mode)

    monkeypatch.setattr(config_bundle, "_write_temp", failing)
    with pytest.raises(ApplyError):
        _apply(other_bundle)
    assert _contents() == before


def test_apply_backup_failure_writes_nothing(other_bundle: dict[str, Any], data_dir: Path) -> None:
    before = _contents()
    (data_dir / "backup").write_text("kein Ordner", encoding="utf-8")  # Sicherungsordner kann nicht entstehen
    with pytest.raises(ApplyError) as exc:
        _apply(other_bundle)
    assert exc.value.code == "backup_failed"
    assert "Es wurde nichts geändert." in exc.value.message
    assert _contents() == before


# ------------------------------------------------------------------------------ path_warnings


def test_path_warnings_for_paths_missing_here(saved_settings: None, tmp_path: Path) -> None:
    stille = tmp_path / "Stille"
    stille.mkdir()
    show = tmp_path / "Show"
    (show / "Libraries").mkdir(parents=True)
    macros = tmp_path / "Macros"
    macros.write_text("x", encoding="utf-8")
    bundle = build_bundle(read_state(), "dev", NOW)
    bundle["sections"]["paths"] = {"show_root": str(show), "song_library": str(stille),
                                   "macros_file": str(macros), "silence_dir": str(stille), "pp_api": "localhost:1"}
    assert _apply(bundle).path_warnings == []

    bundle["sections"]["paths"] = {"show_root": str(tmp_path), "song_library": "/gibt/es/nicht/Songs",
                                   "macros_file": "/gibt/es/nicht/Macros", "silence_dir": "", "pp_api": "nirgends:1"}
    result = _apply(bundle)
    warnings = {w.key: w for w in result.path_warnings}
    assert set(warnings) == {"show_root", "song_library", "macros_file"}
    assert warnings["song_library"].message == (
        "„Lieder-Bibliothek“: Den Ordner „/gibt/es/nicht/Songs“ gibt es auf diesem Rechner nicht.")
    assert "Libraries" in warnings["show_root"].message
    assert warnings["macros_file"].to_dict()["path"] == "playlist.macros_file"
    # trotzdem übernommen (AK-1.8, E4)
    assert read_state().playlist["song_library"] == "/gibt/es/nicht/Songs"
    assert [w.key for w in path_warnings()] == ["show_root", "song_library", "macros_file"]
    assert result.to_dict()["pathWarnings"][0]["key"] == "show_root"


def test_path_warnings_empty_for_automatic_paths() -> None:
    assert path_warnings() == []


# ------------------------------------------------------------------------------ list_backups


def test_list_backups_newest_first_and_retention(saved_settings: None, data_dir: Path) -> None:
    assert list_backups() == []
    start = datetime(2026, 1, 1, 9, 0, 0)
    for i in range(KEEP_BACKUPS + 5):
        config_bundle.write_backup(read_state(), "vor-import", "dev", start + timedelta(days=i))
    config_bundle.write_backup(read_state(), "vor-wiederherstellung", "dev", start + timedelta(days=40))
    second = config_bundle.write_backup(read_state(), "vor-import", "dev", start + timedelta(days=40))
    assert second == "2026-02-10_090000_vor-import.json"  # anderer Grund, gleiche Sekunde: eigener Name
    third = config_bundle.write_backup(read_state(), "vor-import", "dev", start + timedelta(days=40))
    assert third == "2026-02-10_090000_vor-import_2.json"
    (data_dir / "backup" / "einstellungen" / "notiz.txt").write_text("x", encoding="utf-8")  # wird ignoriert
    backups = list_backups()
    assert len(backups) == KEEP_BACKUPS
    assert backups[0].name == third
    assert backups[0].created == "2026-02-10T09:00:00" and backups[0].reason == "vor-import"
    assert [b.created for b in backups] == sorted((b.created for b in backups), reverse=True)
    assert backups[-1].created == "2026-01-09T09:00:00"  # die ältesten 8 sind weg
    assert backups[0].size > 0 and set(backups[0].to_dict()) == {"name", "created", "reason", "size"}
    files = sorted(p.name for p in (data_dir / "backup" / "einstellungen").iterdir())
    assert len(files) == KEEP_BACKUPS + 1  # + notiz.txt


@pytest.mark.parametrize("name", ["../export_settings.json", "notiz.txt", "2026-01-01_090000_vor-import.json/..",
                                  "/etc/passwd", ""])
def test_load_backup_rejects_other_names(name: str) -> None:
    with pytest.raises(FileNotFoundError):
        load_backup(name)


def test_load_backup_missing_file() -> None:
    with pytest.raises(FileNotFoundError):
        load_backup("2026-01-01_090000_vor-import.json")


# ------------------------------------------------------------------------------ Rundreise (eigene Datei ist importierbar)


EDGE_CASES: dict[str, str] = {
    "minimum": json.dumps({
        "lines_per_slide": 1, "pairs_per_slide": 1, "pair_spacing": 0, "title_size": 8, "meta_size": 8,
        "box_opacity": 0, "shadow_blur": 0, "shadow_distance": 0, "shadow_opacity": 0, "outline_width": 0.5,
        "letter_spacing": -10, "line_spacing": 0.5, "margin_top": 0, "margin_bottom": 0,
        "main": {"size": 8}, "translation": {"size": 8}, "hotkeys": {},
    }),
    "below_minimum": json.dumps({
        "lines_per_slide": 0, "outline_width": 0, "line_spacing": 0, "title_size": -5, "letter_spacing": -99,
        "box_opacity": -1, "main": {"size": 0.1},
    }),
    "maximum": json.dumps({
        "lines_per_slide": 12, "pairs_per_slide": 6, "pair_spacing": 200, "title_size": 300, "meta_size": 300,
        "box_opacity": 1, "shadow_blur": 50, "shadow_distance": 100, "shadow_opacity": 1, "outline_width": 20,
        "letter_spacing": 50, "line_spacing": 3, "margin_top": 1030, "margin_bottom": 1030,
        "margin_left": 1500, "margin_right": 1500, "main": {"size": 300}, "translation": {"size": 9999},
    }),
    "decimals": json.dumps({
        "outline_width": 0.4, "title_size": 130.5, "pair_spacing": 12.6, "shadow_blur": 2.5, "letter_spacing": -1.6,
        "box_opacity": 0.333, "shadow_opacity": 0.05, "line_spacing": 1.25, "margin_bottom": 190.7,
        "main": {"size": 84.5}, "translation": {"size": "70.4"}, "meta_size": 39.999,
    }),
    "nulls": json.dumps({
        "lines_per_slide": None, "outline_width": None, "box_opacity": None, "main": None, "title": None,
        "hotkeys": None, "align": None, "background": None, "title_size": None,
    }),
    "title_nulls": json.dumps({"title": {"font": None, "color": None, "bold": None, "italic": None, "uppercase": None}}),
    "non_finite": ('{"line_spacing": NaN, "box_opacity": NaN, "shadow_opacity": Infinity, "outline_width": Infinity,'
                   ' "lines_per_slide": -Infinity, "main": {"size": Infinity}, "title_size": NaN}'),
    "wrong_types": json.dumps({
        "outline_width": "abc", "box_opacity": "0.5", "smart_breaks": "false", "main": {"color": "red", "font": 5},
        "title": {"bold": "yes", "font": "Comic Sans", "color": "#ABCDEF"}, "hotkeys": {"  Verse  1 ": " a", "x": "##"},
    }),
}

PLAYLIST_EDGE_CASES: dict[str, str] = {
    "messy": json.dumps({
        "show_root": '  "/Users/x/ProPresenter"  ', "library_order": ["A", 5, "B"], "header_color": "#ABCDEF",
        "item_color": "pink", "include_items": 1, "macro_rules": [
            {"match": "  Gebet   und Segen ", "uuid": " U1 ", "name": "", "mode": "slide-before"},
            {"match": "Lied", "uuid": "U2", "mode": "sideways", "extra": 1}, "kein Objekt", {"match": 5, "uuid": 6},
        ], "pp_api": None, "embed_songs": "no",
    }),
    "nulls": json.dumps({"show_root": None, "library_order": None, "macro_rules": None, "fuzzy": None}),
}

APP_EDGE_CASES: dict[str, str] = {
    "string_auto_update": json.dumps({"ct_url": " https://x.church.tools ", "ct_user": " Jörg ", "ct_token": "t",
                                      "auto_update": "no"}),
    "nulls": json.dumps({"ct_url": None, "ct_user": None, "auto_update": None}),
}


def _roundtrip(data_dir: Path) -> None:
    """Laden → Sicherung bauen → lesen → prüfen ist gültig; Anwenden auf leerem Ordner → gleicher Stand."""
    state = read_state()
    raw = dumps_bundle(build_bundle(state, "dev", NOW))
    checked = validate_bundle(parse_bundle(raw))
    assert checked.ok, [e.message for e in checked.errors]
    assert checked.ignored == [] and checked.credentials == []
    assert {d.status for d in diff(state, checked)} == {"same"}
    for p in _files():
        p.unlink(missing_ok=True)
    apply(checked, ALL, "vor-import", app_version="dev")
    again = read_state()
    assert again == state
    assert current_rev(again) == current_rev(state)


def test_roundtrip_defaults(data_dir: Path) -> None:
    _roundtrip(data_dir)


def test_roundtrip_own_settings(saved_settings: None, data_dir: Path) -> None:
    _roundtrip(data_dir)


@pytest.mark.parametrize("case", sorted(EDGE_CASES))
def test_roundtrip_export_settings_edge_cases(case: str, data_dir: Path) -> None:
    export.SETTINGS_PATH.write_text(EDGE_CASES[case], encoding="utf-8")
    _roundtrip(data_dir)


@pytest.mark.parametrize("case", sorted(PLAYLIST_EDGE_CASES))
def test_roundtrip_playlist_settings_edge_cases(case: str, data_dir: Path) -> None:
    playlist.SETTINGS_PATH.write_text(PLAYLIST_EDGE_CASES[case], encoding="utf-8")
    _roundtrip(data_dir)


@pytest.mark.parametrize("case", sorted(APP_EDGE_CASES))
def test_roundtrip_app_settings_edge_cases(case: str, data_dir: Path) -> None:
    app_settings.APP_SETTINGS_PATH.write_text(APP_EDGE_CASES[case], encoding="utf-8")
    _roundtrip(data_dir)


def test_roundtrip_bundle_fixture(fixtures_dir: Path, data_dir: Path) -> None:
    """Die Beispiel-Sicherung aus den Fixtures: anwenden, exportieren, wieder anwenden – stabil."""
    checked = load_bundle((fixtures_dir / "settings" / "bundle_v1.json").read_bytes())
    apply(checked, ALL, "vor-import", app_version="dev")
    _roundtrip(data_dir)


def test_outline_width_half_point_stays_importable(data_dir: Path) -> None:
    """0,5 wird wie bisher (master) zu 0 – und 0 liegt im Register, die eigene Sicherung bleibt importierbar."""
    export.SETTINGS_PATH.write_text('{"outline_width": 0.5}', encoding="utf-8")
    assert export.load_style().outline_width == 0
    assert validate_bundle(parse_bundle(dumps_bundle(build_bundle(read_state(), "dev", NOW)))).ok


def test_non_finite_numbers_fall_back_to_defaults(data_dir: Path) -> None:
    """NaN übersteht das Klemmen nicht mehr, Infinity in Ganzzahlfeldern lässt den Lader nicht mehr abstürzen."""
    export.SETTINGS_PATH.write_text(EDGE_CASES["non_finite"], encoding="utf-8")
    style = export.load_style()
    assert style.line_spacing == 1.0 and style.box_opacity == 1.0 and style.title_size == 130
    assert style.shadow_opacity == 1.0  # Infinity bei Kommazahl → geklemmt wie bisher
    assert style.outline_width == 3 and style.lines_per_slide == 4 and style.main.size == 85


def test_roundtrip_leaves_no_temp_files(data_dir: Path) -> None:
    _roundtrip(data_dir)
    names = [p.name for p in data_dir.iterdir()]
    assert not [n for n in names if ".import-" in n or ".restore-" in n or ".tmp-" in n]


def test_apply_retries_transient_permission_error(other_bundle: dict[str, Any], data_dir: Path,
                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    """Review M2: Windows hält die Zieldatei kurz offen – das Ersetzen wird wiederholt statt zurückgerollt."""
    real_replace = os.replace
    failed: list[str] = []

    def flaky_replace(src: Any, dst: Any) -> None:
        if ".import-" in str(src) and Path(dst).parent == data_dir and not failed:
            failed.append(Path(dst).name)
            raise PermissionError(13, "Permission denied")
        real_replace(src, dst)

    before = _contents()
    monkeypatch.setattr(os, "replace", flaky_replace)
    _apply(other_bundle)
    assert failed == ["export_settings.json"]
    assert _contents() != before  # übernommen, nicht zurückgerollt
