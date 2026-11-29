"""Endpunkte für Claude: Feldänderungen, Protokoll, Rückgängig, MCP-Info und runtime.json (T26).

architecture.md 7.3/7.5, ux-flows 3.1/3.5, AK-2.1, AK-2.4, AK-2.7.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from flask.testing import FlaskClient

from songbridge import app as app_module
from songbridge import change_log, paths, settings_store

MCP = {"X-SongBridge-Client": "mcp/1.2.3"}


@pytest.fixture(autouse=True)
def fresh_last_seen(monkeypatch: pytest.MonkeyPatch) -> None:
    """``lastSeen`` lebt im Speicher des Prozesses – jeder Test beginnt ohne."""
    monkeypatch.setitem(app_module._mcp_seen, "lastSeen", None)


def _patch(client: FlaskClient, changes: Any, headers: dict[str, str] | None = None, **extra: Any):
    return client.patch("/api/settings/fields", json={"changes": changes, **extra}, headers=headers or {})


def _bold(client: FlaskClient, value: Any = True, headers: dict[str, str] | None = None):
    return _patch(client, [{"path": "format.title.bold", "value": value}], headers=MCP if headers is None else headers)


def _snapshot(data_dir: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(data_dir.glob("*.json*"))}


# ------------------------------------------------------------------------- PATCH /api/settings/fields


def test_patch_fields_changes_title_bold_and_logs_it(client: FlaskClient, data_dir: Path) -> None:
    response = _bold(client)
    assert response.status_code == 200
    data = response.get_json()
    change = data["change"]
    assert change["id"].startswith("c-")
    assert change["source"] == "mcp"
    assert change["changes"] == [{"path": "format.title.bold", "before": None, "after": True}]
    assert change["undo_of"] is None
    assert data["revs"] == settings_store.revs()
    assert data["rev"] == settings_store.combined_rev()
    # Gespeichert: die UI sieht es nach dem Neuladen (AK-2.7)
    assert client.get("/api/export/settings").get_json()["style"]["title"]["bold"] is True
    assert change_log.read().entries[-1]["id"] == change["id"]


def test_patch_fields_without_mcp_header_is_ui(client: FlaskClient) -> None:
    assert _bold(client, headers={}).get_json()["change"]["source"] == "ui"
    other = {"X-SongBridge-Client": "browser"}
    assert _bold(client, False, headers=other).get_json()["change"]["source"] == "ui"


def test_patch_fields_several_fields_are_one_change(client: FlaskClient) -> None:
    response = _patch(client, [{"path": "format.title.bold", "value": True},
                               {"path": "format.title.italic", "value": True}], MCP, summary="Titel fett und kursiv")
    assert response.status_code == 200
    change = response.get_json()["change"]
    assert change["summary"] == "Titel fett und kursiv"
    assert [c["path"] for c in change["changes"]] == ["format.title.bold", "format.title.italic"]
    assert len(change_log.read().entries) == 1


def test_patch_fields_invalid_value_is_400_and_nothing_saved(client: FlaskClient, data_dir: Path) -> None:
    before = _snapshot(data_dir)
    response = _patch(client, [{"path": "format.title.bold", "value": True},
                               {"path": "format.main.size", "value": 9999},
                               {"path": "format.nope", "value": 1}], MCP)
    assert response.status_code == 400
    data = response.get_json()
    assert "Nichts gespeichert" in data["error"]
    assert {e["path"] for e in data["errors"]} == {"format.main.size", "format.nope"}
    assert _snapshot(data_dir) == before
    assert change_log.read().entries == []


def test_patch_fields_readonly_for_mcp(client: FlaskClient) -> None:
    response = _patch(client, [{"path": "general.ct_url", "value": "https://x.church.tools"}], MCP)
    assert response.status_code == 400
    assert response.get_json()["errors"][0]["path"] == "general.ct_url"


@pytest.mark.parametrize("body", [None, [], {"changes": []}, {"changes": "format.title.bold"},
                                  {"changes": {"format.title.bold": True}},
                                  {"changes": [{"path": "format.title.bold", "value": True}], "summary": 5}])
def test_patch_fields_bad_body_is_400(client: FlaskClient, body: Any) -> None:
    response = client.patch("/api/settings/fields", json=body, headers=MCP)
    assert response.status_code == 400
    assert response.get_json()["error"]
    assert change_log.read().entries == []


def test_patch_fields_at_most_20(client: FlaskClient) -> None:
    changes = [{"path": "format.title.bold", "value": True}] * 21
    response = _patch(client, changes, MCP)
    assert response.status_code == 400
    assert "20" in response.get_json()["error"]


def test_patch_fields_stale_base_rev_is_409(client: FlaskClient, data_dir: Path) -> None:
    rev = client.get("/api/settings/schema").get_json()["rev"]
    client.put("/api/export/settings", json={"title_size": 150})  # jemand anderes ändert
    before = _snapshot(data_dir)
    response = _patch(client, [{"path": "format.title.bold", "value": True}], MCP, baseRev=rev)
    assert response.status_code == 409
    data = response.get_json()
    assert data["rev"] == settings_store.combined_rev() != rev
    assert data["revs"] == settings_store.revs()
    assert _snapshot(data_dir) == before
    # Mit aktueller Revision klappt es
    ok = _patch(client, [{"path": "format.title.bold", "value": True}], MCP, baseRev=data["rev"])
    assert ok.status_code == 200


def test_patch_fields_path_check_like_playlist_settings(client: FlaskClient, tmp_path: Path) -> None:
    missing = str(tmp_path / "gibtesnicht")
    response = _patch(client, [{"path": "playlist.song_library", "value": missing}], MCP)
    assert response.status_code == 400
    assert "Den Ordner" in response.get_json()["error"]


def test_patch_fields_never_exposes_token(client: FlaskClient, data_dir: Path) -> None:
    app_module.save_app_settings(ct_token="geheim-123", ct_user="anna", ct_url="https://x.church.tools")
    response = _patch(client, [{"path": "general.auto_update", "value": False}], MCP)
    assert response.status_code == 200
    assert "geheim-123" not in response.get_data(as_text=True)
    assert "geheim-123" not in client.get("/api/changes").get_data(as_text=True)
    assert "geheim-123" not in (data_dir / change_log.LOG_NAME).read_text(encoding="utf-8")
    assert app_module.load_app_settings()["ct_token"] == "geheim-123"


# ------------------------------------------------------------------------------- GET /api/changes


def test_changes_empty(client: FlaskClient) -> None:
    data = client.get("/api/changes").get_json()
    assert data == {"changes": [], "corrupt": False, "total": 0}


def test_changes_newest_first_with_undone_flag(client: FlaskClient) -> None:
    first = _bold(client).get_json()["change"]["id"]
    second = _patch(client, [{"path": "format.title.italic", "value": True}], MCP).get_json()["change"]["id"]
    undo = client.post(f"/api/changes/{first}/undo", headers=MCP).get_json()["change"]["id"]
    rows = client.get("/api/changes").get_json()["changes"]
    assert [r["id"] for r in rows] == [undo, second, first]
    by_id = {r["id"]: r for r in rows}
    assert by_id[first]["undone"] is True and by_id[first]["undoneBy"] == undo
    assert by_id[second]["undone"] is False and by_id[second]["undoneBy"] is None
    assert by_id[undo]["undo_of"] == first and by_id[undo]["undone"] is False


def test_changes_limit_and_source(client: FlaskClient) -> None:
    for value in (True, False, True):
        _bold(client, value)
    _bold(client, False, headers={})
    data = client.get("/api/changes?limit=2").get_json()
    assert len(data["changes"]) == 2 and data["total"] == 4
    assert data["changes"][0]["source"] == "ui"
    mcp_rows = client.get("/api/changes?source=mcp").get_json()["changes"]
    assert len(mcp_rows) == 3 and all(r["source"] == "mcp" for r in mcp_rows)
    assert len(client.get("/api/changes?limit=0").get_json()["changes"]) == 1  # mindestens 1
    assert client.get("/api/changes?limit=abc").status_code == 400


def test_changes_since(client: FlaskClient, data_dir: Path) -> None:
    old = {"id": "c-old", "ts": "2026-11-29T09:00:00+01:00", "source": "mcp", "summary": "alt",
           "changes": [{"path": "format.title.bold", "before": None, "after": True}], "undo_of": None}
    new = {**old, "id": "c-new", "ts": "2026-11-29T11:00:00+01:00", "summary": "neu"}
    change_log.append(old)
    change_log.append(new)
    rows = client.get("/api/changes", query_string={"since": "2026-11-29T10:00:00+01:00"}).get_json()["changes"]
    assert [r["id"] for r in rows] == ["c-new"]
    rows = client.get("/api/changes", query_string={"since": "2026-11-29T07:59:59Z"}).get_json()["changes"]
    assert [r["id"] for r in rows] == ["c-new", "c-old"]
    # „since“ ist exklusiv: 08:00Z = 09:00+01:00 → c-old nicht mehr dabei
    rows = client.get("/api/changes", query_string={"since": "2026-11-29T08:00:00Z"}).get_json()["changes"]
    assert [r["id"] for r in rows] == ["c-new"]
    assert client.get("/api/changes?since=gestern").status_code == 400


def test_changes_reports_corrupt_lines(client: FlaskClient, data_dir: Path) -> None:
    _bold(client)
    with (data_dir / change_log.LOG_NAME).open("a", encoding="utf-8") as fh:
        fh.write("{kaputt\n")
    data = client.get("/api/changes").get_json()
    assert data["corrupt"] is True
    assert len(data["changes"]) == 1


# ------------------------------------------------------------------- POST /api/changes/<id>/undo


def test_undo_restores_before_values(client: FlaskClient) -> None:
    change_id = _bold(client).get_json()["change"]["id"]
    response = client.post(f"/api/changes/{change_id}/undo", headers=MCP)
    assert response.status_code == 200
    data = response.get_json()
    assert data["change"]["undo_of"] == change_id
    assert data["change"]["source"] == "mcp"
    assert data["change"]["changes"] == [{"path": "format.title.bold", "before": True, "after": None}]
    assert data["rev"] == settings_store.combined_rev()
    assert client.get("/api/export/settings").get_json()["style"]["title"]["bold"] is None


def test_undo_from_ui_is_logged_as_ui(client: FlaskClient) -> None:
    change_id = _bold(client).get_json()["change"]["id"]
    assert client.post(f"/api/changes/{change_id}/undo").get_json()["change"]["source"] == "ui"


def test_undo_conflict_is_409_then_force(client: FlaskClient) -> None:
    change_id = _bold(client).get_json()["change"]["id"]
    _bold(client, False, headers={})  # seitdem erneut geändert
    response = client.post(f"/api/changes/{change_id}/undo", json={}, headers=MCP)
    assert response.status_code == 409
    data = response.get_json()
    assert data["paths"] == ["format.title.bold"]
    assert data["error"]
    assert client.get("/api/export/settings").get_json()["style"]["title"]["bold"] is False
    forced = client.post(f"/api/changes/{change_id}/undo", json={"force": True}, headers=MCP)
    assert forced.status_code == 200
    assert client.get("/api/export/settings").get_json()["style"]["title"]["bold"] is None


def test_undo_force_must_be_true(client: FlaskClient) -> None:
    change_id = _bold(client).get_json()["change"]["id"]
    _bold(client, False)
    assert client.post(f"/api/changes/{change_id}/undo", json={"force": "yes"}).status_code == 409


def test_undo_unknown_is_404(client: FlaskClient) -> None:
    response = client.post("/api/changes/c-gibtsnicht/undo", headers=MCP)
    assert response.status_code == 404
    assert "c-gibtsnicht" in response.get_json()["error"]


def test_undo_of_undo(client: FlaskClient) -> None:
    change_id = _bold(client).get_json()["change"]["id"]
    undo_id = client.post(f"/api/changes/{change_id}/undo").get_json()["change"]["id"]
    assert client.post(f"/api/changes/{undo_id}/undo").status_code == 200
    assert client.get("/api/export/settings").get_json()["style"]["title"]["bold"] is True
    rows = {r["id"]: r for r in client.get("/api/changes").get_json()["changes"]}
    assert rows[change_id]["undone"] is False
    assert rows[undo_id]["undone"] is True


# ------------------------------------------------------------- 409 der PUT-Endpunkte: changedBy


def test_stale_export_put_names_mcp_as_changer(client: FlaskClient) -> None:
    old_rev = client.get("/api/export/settings").get_json()["rev"]
    _bold(client)
    response = client.put("/api/export/settings", json={"title_size": 99, "baseRev": old_rev})
    assert response.status_code == 409
    assert response.get_json()["changedBy"] == "mcp"


def test_stale_export_put_changed_by_ui_is_empty(client: FlaskClient) -> None:
    old_rev = client.get("/api/export/settings").get_json()["rev"]
    _bold(client, headers={})
    response = client.put("/api/export/settings", json={"title_size": 99, "baseRev": old_rev})
    assert response.status_code == 409
    assert response.get_json()["changedBy"] == ""


def test_stale_playlist_put_changed_by_only_for_own_section(client: FlaskClient) -> None:
    old_rev = client.get("/api/playlist/library").get_json()["rev"]
    _bold(client)  # Claude ändert die Formatierung, nicht die Playlist
    client.put("/api/playlist/settings", json={"fuzzy": False})
    response = client.put("/api/playlist/settings", json={"fuzzy": True, "baseRev": old_rev})
    assert response.status_code == 409
    assert response.get_json()["changedBy"] == ""
    rev = client.get("/api/playlist/library").get_json()["rev"]
    assert _patch(client, [{"path": "playlist.fuzzy", "value": True}], MCP).status_code == 200
    response = client.put("/api/playlist/settings", json={"fuzzy": False, "baseRev": rev})
    assert response.status_code == 409
    assert response.get_json()["changedBy"] == "mcp"


# --------------------------------------------------------------------------------- GET /api/mcp/info


def test_mcp_info_from_source(client: FlaskClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "FROZEN", False)
    data = client.get("/api/mcp/info").get_json()
    assert data["command"] == app_module.sys.executable
    assert data["args"] == ["-m", "songbridge", "--mcp"]
    assert data["frozen"] is False
    root = str(Path(app_module.__file__).resolve().parent.parent)
    assert data["env"]["PYTHONPATH"] == root
    snippet = json.loads(data["snippetDesktop"])
    assert snippet == {"mcpServers": {"songbridge": {"command": data["command"], "args": data["args"],
                                                      "env": data["env"]}}}
    assert data["snippetCode"].startswith("claude mcp add songbridge ")
    assert data["snippetCode"].endswith(" -m songbridge --mcp")
    assert " -- " in data["snippetCode"]
    assert data["lastSeen"] is None
    assert data["status"] == "never"
    assert data["changeCount"] == 0


def test_mcp_info_frozen(client: FlaskClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    exe = "/Applications/SongBridge.app/Contents/MacOS/SongBridge"
    monkeypatch.setattr(paths, "FROZEN", True)
    monkeypatch.setattr(app_module.sys, "executable", exe)
    for key in ("SONGBRIDGE_DATA", "LIEDBRUECKE_DATA", "LIEDERVERWALTUNG_DATA"):
        monkeypatch.delenv(key, raising=False)
    data = client.get("/api/mcp/info").get_json()
    assert data["command"] == exe
    assert data["args"] == ["--mcp"]
    assert data["env"] == {}
    assert json.loads(data["snippetDesktop"]) == {"mcpServers": {"songbridge": {"command": exe, "args": ["--mcp"]}}}
    assert data["snippetCode"] == f"claude mcp add songbridge -- {exe} --mcp"


def test_mcp_info_quotes_path_with_spaces(client: FlaskClient, monkeypatch: pytest.MonkeyPatch) -> None:
    exe = "/Users/Anna Muster/SongBridge"
    monkeypatch.setattr(paths, "FROZEN", True)
    monkeypatch.setattr(app_module.sys, "executable", exe)
    monkeypatch.delenv("SONGBRIDGE_DATA", raising=False)
    data = client.get("/api/mcp/info").get_json()
    assert data["snippetCode"] == f'claude mcp add songbridge -- "{exe}" --mcp'


def test_mcp_info_passes_custom_data_dir(client: FlaskClient, monkeypatch: pytest.MonkeyPatch,
                                         data_dir: Path) -> None:
    monkeypatch.setattr(paths, "FROZEN", True)
    monkeypatch.setenv("SONGBRIDGE_DATA", str(data_dir))
    data = client.get("/api/mcp/info").get_json()
    assert data["env"] == {"SONGBRIDGE_DATA": str(data_dir)}
    assert "-e " in data["snippetCode"]


def test_mcp_info_last_seen_from_header(client: FlaskClient) -> None:
    client.get("/api/settings/schema", headers=MCP)
    data = client.get("/api/mcp/info").get_json()
    assert data["lastSeen"]
    assert data["status"] == "ready"
    assert data["changeCount"] == 0


def test_mcp_info_last_seen_not_set_by_ui_or_rejected_requests(client: FlaskClient,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    client.get("/api/settings/schema")
    monkeypatch.setitem(app_module.app.config, "SONGBRIDGE_PORT", 5005)
    assert client.get("/api/settings/schema", headers={**MCP, "Host": "evil.example:5005"}).status_code == 403
    data = client.get("/api/mcp/info", headers={"Host": "127.0.0.1:5005"}).get_json()
    assert data["lastSeen"] is None


def test_mcp_info_last_seen_after_restart_from_log(client: FlaskClient) -> None:
    change_log.append({"id": "c-1", "ts": "2026-11-29T10:41:01+01:00", "source": "mcp", "summary": "x",
                       "changes": [{"path": "format.title.bold", "before": None, "after": True}], "undo_of": None})
    change_log.append({"id": "c-2", "ts": "2026-11-29T11:00:00+01:00", "source": "ui", "summary": "y",
                       "changes": [{"path": "format.title.bold", "before": True, "after": False}], "undo_of": None})
    data = client.get("/api/mcp/info").get_json()
    assert data["lastSeen"] == "2026-11-29T10:41:01+01:00"
    assert data["changeCount"] == 1
    assert data["status"] == "ready"


# ------------------------------------------------------------------------------------ runtime.json


def test_write_runtime_file(data_dir: Path) -> None:
    target = app_module.write_runtime_file(5123)
    assert target == data_dir / "runtime.json"
    data = json.loads(target.read_text(encoding="utf-8"))
    assert data["port"] == 5123
    assert data["pid"] == os.getpid()
    assert data["version"] == str(app_module.updater.VERSION)
    assert data["apiVersion"] == app_module.API_VERSION
    assert data["started"]
    assert set(data) == {"port", "pid", "version", "apiVersion", "started"}
    assert not list(data_dir.glob("runtime.json.tmp*"))


def test_remove_runtime_file(data_dir: Path) -> None:
    app_module.write_runtime_file(5005)
    app_module.remove_runtime_file()
    assert not (data_dir / "runtime.json").exists()
    app_module.remove_runtime_file()  # fehlt schon: kein Fehler


def test_remove_runtime_file_keeps_file_of_other_process(data_dir: Path) -> None:
    target = data_dir / "runtime.json"
    target.write_text(json.dumps({"port": 5005, "pid": os.getpid() + 1}), encoding="utf-8")
    app_module.remove_runtime_file()
    assert target.exists()
    target.write_text("{kaputt", encoding="utf-8")
    app_module.remove_runtime_file()
    assert target.exists()


def test_main_writes_runtime_file_and_registers_cleanup(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """main() schreibt die Port-Datei vor dem Start des Servers und räumt sie per atexit auf."""
    seen: dict[str, Any] = {}
    monkeypatch.setattr(app_module.sys, "argv", ["songbridge", "--port", "5077", "--no-browser"])
    monkeypatch.setattr(app_module, "_update_on_start", lambda args: None)
    monkeypatch.setattr(app_module, "_port_in_use", lambda port: False)
    monkeypatch.setattr(app_module.updater, "can_update", lambda: (False, ""))
    monkeypatch.setattr(app_module.atexit, "register", lambda fn: seen.setdefault("atexit", fn))

    def fake_run(**kwargs: Any) -> None:
        seen["runtime"] = json.loads((data_dir / "runtime.json").read_text(encoding="utf-8"))
        seen["run"] = kwargs

    monkeypatch.setattr(app_module.app, "run", fake_run)
    # main() verstellt Flask-Banner und werkzeug-Log; nach dem Test wiederherstellen.
    import logging

    import flask.cli
    monkeypatch.setattr(flask.cli, "show_server_banner", flask.cli.show_server_banner)
    werkzeug_log = logging.getLogger("werkzeug")
    monkeypatch.setattr(werkzeug_log, "level", werkzeug_log.level)
    monkeypatch.setitem(app_module.app.config, "SONGBRIDGE_PORT", None)
    app_module.main()
    assert seen["runtime"]["port"] == 5077
    assert seen["run"]["port"] == 5077 and seen["run"]["host"] == "127.0.0.1"
    assert seen["atexit"] is app_module.remove_runtime_file
    seen["atexit"]()
    assert not (data_dir / "runtime.json").exists()


def test_main_starts_even_if_runtime_file_fails(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Review M4: runtime.json ist nur Komfort – ein OSError darf den Start nicht verhindern."""
    seen: dict[str, Any] = {}
    monkeypatch.setattr(app_module.sys, "argv", ["songbridge", "--port", "5078", "--no-browser"])
    monkeypatch.setattr(app_module, "_update_on_start", lambda args: None)
    monkeypatch.setattr(app_module, "_port_in_use", lambda port: False)
    monkeypatch.setattr(app_module.updater, "can_update", lambda: (False, ""))
    monkeypatch.setattr(app_module.atexit, "register", lambda fn: None)

    def broken(port: int) -> Path:
        raise PermissionError("gesperrt")

    monkeypatch.setattr(app_module, "write_runtime_file", broken)
    monkeypatch.setattr(app_module.app, "run", lambda **kw: seen.setdefault("run", kw))
    import logging

    import flask.cli
    monkeypatch.setattr(flask.cli, "show_server_banner", flask.cli.show_server_banner)
    werkzeug_log = logging.getLogger("werkzeug")
    monkeypatch.setattr(werkzeug_log, "level", werkzeug_log.level)
    monkeypatch.setitem(app_module.app.config, "SONGBRIDGE_PORT", None)
    app_module.main()
    assert seen["run"]["port"] == 5078
