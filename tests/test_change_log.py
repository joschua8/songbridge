"""Tests for field changes, the change log and undo (T25, architecture.md 7.5, AK-2.4)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from songbridge import app_settings, change_log, settings_store
from songbridge.settings_store import (
    ChangeNotFoundError,
    FieldChangeError,
    StaleRevisionError,
    UndoConflictError,
)


def _log_lines(data_dir: Path) -> list[dict[str, Any]]:
    path = data_dir / change_log.LOG_NAME
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _value(path: str) -> Any:
    section, *keys = path.split(".")
    node: Any = settings_store.read_section(section)
    for key in keys:
        node = node[key]
    return node


def _snapshot(data_dir: Path) -> dict[str, str | None]:
    names = ("export_settings.json", "playlist_settings.json", "app_settings.json", change_log.LOG_NAME)
    return {n: (data_dir / n).read_text(encoding="utf-8") if (data_dir / n).exists() else None for n in names}


# ------------------------------------------------------------------------------ change_log


def test_read_missing_file_is_empty(data_dir: Path) -> None:
    result = change_log.read()
    assert result.entries == [] and result.corrupt is False


def test_append_and_read(data_dir: Path) -> None:
    change_log.append({"id": "c-1", "changes": [], "undo_of": None})
    change_log.append({"id": "c-2", "changes": [{"path": "format.shadow", "before": False, "after": True}]})
    result = change_log.read()
    assert [e["id"] for e in result.entries] == ["c-1", "c-2"]
    assert not result.corrupt
    assert (data_dir / change_log.LOG_NAME).read_text(encoding="utf-8").count("\n") == 2


def test_broken_lines_are_skipped(data_dir: Path) -> None:
    path = data_dir / change_log.LOG_NAME
    path.write_bytes(b'{"id": "c-1", "changes": []}\n{kaputt\n\xff\xfe\n[1, 2]\n{"id": "c-2", "changes": []}\n'
                     b'{"id": "c-3", "chan')  # last line cut off (crash while writing)
    result = change_log.read()
    assert [e["id"] for e in result.entries] == ["c-1", "c-2"]
    assert result.corrupt is True
    # a new entry still starts on its own line and is readable
    change_log.append({"id": "c-4", "changes": []})
    assert [e["id"] for e in change_log.read().entries] == ["c-1", "c-2", "c-4"]


def test_rotation_at_1mb(data_dir: Path) -> None:
    path = data_dir / change_log.LOG_NAME
    big = {"id": "c-old", "changes": [], "summary": "x" * 2000}
    line = json.dumps(big) + "\n"
    path.write_text(line * (change_log.MAX_BYTES // len(line) + 1), encoding="utf-8")
    assert path.stat().st_size >= change_log.MAX_BYTES
    change_log.append({"id": "c-new", "changes": []})
    rotated = data_dir / change_log.ROTATED_NAME
    assert rotated.exists() and rotated.stat().st_size >= change_log.MAX_BYTES
    assert [json.loads(x)["id"] for x in path.read_text(encoding="utf-8").splitlines()] == ["c-new"]
    entries = change_log.read().entries
    assert entries[-1]["id"] == "c-new" and entries[0]["id"] == "c-old"  # both files are read, oldest first


def test_new_id_format() -> None:
    cid = change_log.new_id()
    assert cid.startswith("c-") and len(cid) == len("c-20261129-104101-3f2a")
    assert all(c in "0123456789abcdef" for c in cid[-4:])


def test_undone_by_chain() -> None:
    entries = [{"id": "a"}, {"id": "b", "undo_of": "a"}]
    assert change_log.undone_by(entries) == {"a": "b"}
    entries.append({"id": "c", "undo_of": "b"})  # undo of the undo: a is in effect again
    assert change_log.undone_by(entries) == {"b": "c"}
    entries.append({"id": "d", "undo_of": "c"})
    assert change_log.undone_by(entries) == {"a": "b", "c": "d"}


# ------------------------------------------------------------------------------ apply_field_changes


def test_apply_single_field(data_dir: Path) -> None:
    entry = settings_store.apply_field_changes([{"path": "format.title.bold", "value": True}], "mcp")
    assert _value("format.title.bold") is True
    assert entry["changes"] == [{"path": "format.title.bold", "before": None, "after": True}]
    assert entry["source"] == "mcp" and entry["undo_of"] is None
    assert entry["summary"] == "Titelfolie: Fett wie Liedtext → an"
    assert _log_lines(data_dir) == [entry]


def test_several_fields_are_one_entry(data_dir: Path) -> None:
    entry = settings_store.apply_field_changes(
        [{"path": "format.title.bold", "value": True},
         {"path": "format.title.color", "value": "#ffff00"},
         {"path": "playlist.include_items", "value": True},
         {"path": "general.auto_update", "value": False}],
        "mcp", summary="Titel fett und gelb")
    lines = _log_lines(data_dir)
    assert len(lines) == 1 and lines[0]["id"] == entry["id"]
    assert entry["summary"] == "Titel fett und gelb"
    assert [c["path"] for c in entry["changes"]] == ["format.title.bold", "format.title.color",
                                                      "playlist.include_items", "general.auto_update"]
    assert _value("format.title.color") == "#ffff00"
    assert _value("playlist.include_items") is True
    assert _value("general.auto_update") is False


@pytest.mark.parametrize("changes", [
    [{"path": "format.title.bold", "value": True}, {"path": "format.title_size", "value": 900}],
    [{"path": "format.title.bold", "value": True}, {"path": "format.titel_blinkend", "value": True}],
    [{"path": "format.title.bold", "value": True}, {"path": "format.title.bold", "value": False}],
    [{"path": "format.title.bold", "value": True}, {"path": "format.main.color", "value": "himmelblau"}],
    [{"path": "format.title.bold", "value": True}, {"path": "format.margin_top", "value": 600},
     {"path": "format.margin_bottom", "value": 600}],
    [{"path": "format.title.bold", "value": True}, {"path": "playlist.silence_dir", "value": "/gibt/es/nicht"}],
    [{"path": "format.title.bold", "value": True}, {"path": "general.ct_url", "value": "https://evil.example"}],
    [{"path": "format.title.bold", "value": True}, {"path": "general.ct_token", "value": "x"}],
    [{"path": "format.title.bold", "value": True}, "kein Objekt"],
    [],
])
def test_invalid_change_saves_nothing(data_dir: Path, changes: list[Any]) -> None:
    before = _snapshot(data_dir)
    with pytest.raises(FieldChangeError) as info:
        settings_store.apply_field_changes(changes, "mcp")
    assert info.value.errors
    assert "Nichts gespeichert" in str(info.value)
    assert _snapshot(data_dir) == before
    assert _value("format.title.bold") is None


def test_all_errors_are_reported(data_dir: Path) -> None:
    with pytest.raises(FieldChangeError) as info:
        settings_store.apply_field_changes([{"path": "format.title_size", "value": 900},
                                            {"path": "format.main.color", "value": "blau"}], "mcp")
    assert [e.path for e in info.value.errors] == ["format.title_size", "format.main.color"]
    assert "zwischen 8 und 300" in str(info.value)


def test_margins_checked_against_stored_values(data_dir: Path) -> None:
    settings_store.apply_field_changes({"format.margin_top": 800}, "mcp")
    with pytest.raises(FieldChangeError, match="höchstens 1030"):
        settings_store.apply_field_changes({"format.margin_bottom": 300}, "mcp")
    assert _value("format.margin_bottom") == 190


def test_readonly_only_for_mcp(data_dir: Path) -> None:
    with pytest.raises(FieldChangeError, match="nur lesbar"):
        settings_store.apply_field_changes({"general.ct_user": "eve"}, "mcp")
    entry = settings_store.apply_field_changes({"general.ct_user": "max"}, "ui")
    assert _value("general.ct_user") == "max"
    assert entry["changes"] == [{"path": "general.ct_user", "before": "", "after": "max"}]


def test_path_fields_checked_like_put_endpoint(data_dir: Path, tmp_path: Path) -> None:
    show = tmp_path / "PP"
    show.mkdir()
    with pytest.raises(FieldChangeError, match="keinen Unterordner „Libraries“"):
        settings_store.apply_field_changes({"playlist.show_root": str(show)}, "mcp")
    (show / "Libraries").mkdir()
    settings_store.apply_field_changes({"playlist.show_root": str(show), "playlist.silence_dir": str(show)}, "mcp")
    assert _value("playlist.show_root") == str(show)
    with pytest.raises(FieldChangeError, match="Makrodatei"):
        settings_store.apply_field_changes({"playlist.macros_file": str(tmp_path / "fehlt")}, "mcp")
    # empty = detect automatically, always fine
    settings_store.apply_field_changes({"playlist.show_root": ""}, "mcp")
    assert _value("playlist.show_root") == ""


def test_path_problem_messages_match_endpoint(client: Any, tmp_path: Path) -> None:
    missing = str(tmp_path / "fehlt")
    for key in ("show_root", "song_library", "silence_dir", "macros_file"):
        response = client.put("/api/playlist/settings", json={key: missing})
        assert response.status_code == 400
        assert response.get_json()["error"] == settings_store.path_problem(key, missing)


def test_base_rev(data_dir: Path) -> None:
    rev = settings_store.combined_rev()
    settings_store.apply_field_changes({"format.shadow": True}, "mcp", base_rev=rev)
    with pytest.raises(StaleRevisionError):
        settings_store.apply_field_changes({"format.outline": True}, "mcp", base_rev=rev)
    assert _value("format.outline") is False
    assert len(_log_lines(data_dir)) == 1


def test_log_failure_restores_settings(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(entry: object) -> None:
        raise OSError("Datenträger voll")

    monkeypatch.setattr(change_log, "append", broken)
    with pytest.raises(OSError):
        settings_store.apply_field_changes({"format.title.bold": True, "playlist.fuzzy": False}, "mcp")
    assert _value("format.title.bold") is None
    assert _value("playlist.fuzzy") is True


def test_log_never_contains_secrets(data_dir: Path) -> None:
    app_settings.save_app_settings(ct_url="https://x.church.tools", ct_user="max", ct_token="GEHEIMTOKEN")
    settings_store.apply_field_changes({"general.auto_update": False, "format.shadow": True}, "mcp")
    with pytest.raises(FieldChangeError):
        settings_store.apply_field_changes({"general.ct_token": "NEUESGEHEIMNIS"}, "mcp")
    with pytest.raises(FieldChangeError):
        settings_store.apply_field_changes({"general.password": "PASSWORT123"}, "ui")
    entry = settings_store.apply_field_changes({"general.ct_user": "moritz"}, "ui")
    settings_store.undo(entry["id"], source="ui")
    text = (data_dir / change_log.LOG_NAME).read_text(encoding="utf-8")
    for secret in ("GEHEIMTOKEN", "NEUESGEHEIMNIS", "PASSWORT123", "ct_token", "password"):
        assert secret not in text
    assert app_settings.load_app_settings()["ct_token"] == "GEHEIMTOKEN"


# ------------------------------------------------------------------------------ undo


def test_undo_restores_before(data_dir: Path) -> None:
    entry = settings_store.apply_field_changes({"format.title.bold": True, "format.title_size": 96}, "mcp")
    undo = settings_store.undo(entry["id"])
    assert _value("format.title.bold") is None
    assert _value("format.title_size") == 130
    assert undo["undo_of"] == entry["id"]
    assert undo["summary"].startswith("Rückgängig: ")
    assert undo["changes"] == [{"path": "format.title.bold", "before": True, "after": None},
                               {"path": "format.title_size", "before": 96, "after": 130}]
    assert change_log.undone_by(change_log.read().entries) == {entry["id"]: undo["id"]}


def test_undo_of_undo(data_dir: Path) -> None:
    entry = settings_store.apply_field_changes({"format.title.bold": True}, "mcp")
    undo = settings_store.undo(entry["id"])
    redo = settings_store.undo(undo["id"])
    assert _value("format.title.bold") is True
    assert redo["undo_of"] == undo["id"]
    assert change_log.undone_by(change_log.read().entries) == {undo["id"]: redo["id"]}
    assert len(_log_lines(data_dir)) == 3


def test_undo_conflict(data_dir: Path) -> None:
    entry = settings_store.apply_field_changes({"format.title.bold": True, "format.shadow": True}, "mcp")
    settings_store.write_section("format", {**settings_store.read_section("format"), "shadow": False})  # e.g. UI
    before = _snapshot(data_dir)
    with pytest.raises(UndoConflictError) as info:
        settings_store.undo(entry["id"])
    assert info.value.paths == ["format.shadow"]
    assert "Seitdem erneut geändert" in str(info.value)
    assert _snapshot(data_dir) == before
    undo = settings_store.undo(entry["id"], force=True)
    assert _value("format.title.bold") is None and _value("format.shadow") is False
    assert undo["changes"][1] == {"path": "format.shadow", "before": False, "after": False}


def test_undo_twice_is_conflict(data_dir: Path) -> None:
    entry = settings_store.apply_field_changes({"format.title.bold": True}, "mcp")
    settings_store.undo(entry["id"])
    with pytest.raises(UndoConflictError):
        settings_store.undo(entry["id"])


def test_undo_numbers_equal_after_reload(data_dir: Path) -> None:
    """85 and 85.0 are the same value (the tolerant loader may turn ints into floats)."""
    entry = settings_store.apply_field_changes({"format.pair_spacing": 20}, "mcp")
    settings_store.undo(entry["id"])
    assert _value("format.pair_spacing") == 10


def test_undo_unknown_id(data_dir: Path) -> None:
    with pytest.raises(ChangeNotFoundError):
        settings_store.undo("c-gibt-es-nicht")


def test_undo_works_despite_broken_log_lines(data_dir: Path) -> None:
    entry = settings_store.apply_field_changes({"format.outline": True}, "mcp")
    with (data_dir / change_log.LOG_NAME).open("a", encoding="utf-8") as fh:
        fh.write("{kaputt\n")
    settings_store.undo(entry["id"])
    assert _value("format.outline") is False
    assert change_log.read().corrupt is True


def test_undo_rejects_invalid_logged_values(data_dir: Path) -> None:
    change_log.append({"id": "c-hand", "changes": [{"path": "format.title_size", "before": 9000, "after": 130}]})
    with pytest.raises(FieldChangeError):
        settings_store.undo("c-hand")
    assert _value("format.title_size") == 130
