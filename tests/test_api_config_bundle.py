"""Endpunkte der Sicherungsdatei (T20, docs/architecture.md 6.5, AK-1.1 – AK-1.6, AK-1.8)."""

from __future__ import annotations

import io
import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest
from conftest import FIXTURES, PATH_ATTRS
from flask.testing import FlaskClient

from songbridge import app as app_module
from songbridge import app_settings, config_bundle, credentials
from songbridge.propresenter import export, playlist
from songbridge.propresenter.export import ExportStyle
from songbridge.propresenter.playlist import PlaylistSettings

TOKEN = "GEHEIM-TOKEN-123"
PASSWORD = "GEHEIMES-PASSWORT-456"
MACRO_UUID = "11111111-2222-3333-4444-555555555555"
SETTINGS_FIXTURES = FIXTURES / "settings"


@pytest.fixture
def show_root(tmp_path: Path) -> Path:
    root = tmp_path / "PP"
    (root / "Libraries" / "Songs").mkdir(parents=True)
    return root


@pytest.fixture
def saved(data_dir: Path, show_root: Path) -> None:
    """Eigene Einstellungen in allen Dateien, dazu Login-Token und gespeichertes Passwort."""
    style = ExportStyle()
    style.lines_per_slide = 3
    style.main.font = "Arial"
    export.save_style(style)
    playlist.save_settings(PlaylistSettings(show_root=str(show_root), include_items=True, pp_api="localhost:1025",
                                            macro_rules=[{"match": "Predigt", "uuid": MACRO_UUID, "name": "Kamera",
                                                          "mode": "header"}]))
    app_settings.save_app_settings(ct_url="https://gemeinde.church.tools", ct_user="technik", ct_token=TOKEN,
                                   auto_update=False)
    app_settings.save_aliases({"Way Maker (1)": "Way Maker"})
    credentials.save_password("https://gemeinde.church.tools", "technik", PASSWORD)


def _files() -> list[Path]:
    return [export.SETTINGS_PATH, playlist.SETTINGS_PATH, app_settings.APP_SETTINGS_PATH, app_settings.ALIASES_PATH]


def _contents() -> dict[str, bytes | None]:
    return {p.name: (p.read_bytes() if p.exists() else None) for p in _files()}


def _bundle(**sections: Any) -> dict[str, Any]:
    return {"kind": config_bundle.KIND, "format_version": config_bundle.FORMAT_VERSION, "sections": sections}


def _export(client: FlaskClient) -> dict[str, Any]:
    res = client.get("/api/config-bundle/export")
    assert res.status_code == 200
    return json.loads(res.data)


def _preview(client: FlaskClient, bundle: dict[str, Any] | bytes) -> Any:
    data = bundle if isinstance(bundle, bytes) else json.dumps(bundle).encode("utf-8")
    return client.post("/api/config-bundle/preview", data=data, content_type="application/json")


def _apply(client: FlaskClient, bundle: dict[str, Any], sections: list[str] | None = None,
           rev: str | None = None) -> Any:
    if rev is None:
        rev = _preview(client, bundle).get_json()["currentRev"]
    body: dict[str, Any] = {"bundle": bundle, "currentRev": rev}
    if sections is not None:
        body["sections"] = sections
    return client.post("/api/config-bundle/apply", json=body)


def _move_to_empty_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Wie eine Neuinstallation: alle Pfade zeigen auf einen neuen, leeren Datenordner."""
    root = (tmp_path / "neu").resolve()
    root.mkdir()
    for module, attr, rel in PATH_ATTRS:
        monkeypatch.setattr(module, attr, root / rel if rel else root)
    (root / "songs").mkdir()
    return root


# ------------------------------------------------------------------------------ Export


@pytest.mark.usefixtures("saved")
def test_export_is_attachment_with_dated_name(client: FlaskClient) -> None:
    res = client.get("/api/config-bundle/export")
    assert res.status_code == 200
    assert res.mimetype == "application/json"
    name = f"SongBridge-Einstellungen-{date.today().isoformat()}.json"
    disposition = res.headers["Content-Disposition"]
    assert disposition.startswith("attachment")
    assert name in disposition
    data = json.loads(res.data)
    assert data["kind"] == config_bundle.KIND
    assert data["format_version"] == config_bundle.FORMAT_VERSION
    assert list(data["sections"]) == list(config_bundle.SECTION_ORDER)
    assert data["sections"]["format"]["lines_per_slide"] == 3
    assert data["sections"]["churchtools"] == {"ct_url": "https://gemeinde.church.tools", "ct_user": "technik"}
    assert data["sections"]["updates"] == {"auto_update": False}
    assert data["sections"]["aliases"] == {"Way Maker (1)": "Way Maker"}
    summary = json.loads(res.headers["X-Bundle-Summary"])
    assert summary["filename"] == name
    assert summary["aliases"] == 1
    assert summary["macroRules"] == 1


@pytest.mark.usefixtures("saved")
def test_export_never_contains_token_or_password(client: FlaskClient) -> None:
    raw = client.get("/api/config-bundle/export").data.decode("utf-8")
    assert TOKEN not in raw
    assert PASSWORD not in raw
    assert "ct_token" not in raw
    assert not re.search(r'"(password|passwort|token)"', raw, re.IGNORECASE)


def test_export_without_settings_uses_defaults(client: FlaskClient) -> None:
    data = _export(client)
    assert data["sections"]["aliases"] == {}
    assert data["sections"]["format"] == config_bundle.default_sections()["format"]


# ------------------------------------------------------------------------------ Vorschau


@pytest.mark.usefixtures("saved")
def test_preview_own_export_is_all_same_and_writes_nothing(client: FlaskClient) -> None:
    bundle = _export(client)
    before = _contents()
    res = _preview(client, bundle)
    assert res.status_code == 200
    body = res.get_json()
    assert {s["section"]: s["status"] for s in body["sections"]} == dict.fromkeys(config_bundle.SECTION_ORDER, "same")
    assert body["currentRev"] == config_bundle.current_rev()
    assert body["meta"]["formatVersion"] == config_bundle.FORMAT_VERSION
    assert body["notices"] == []
    assert body["pathWarnings"] == []
    assert _contents() == before
    assert config_bundle.list_backups() == []


@pytest.mark.usefixtures("saved")
def test_preview_shows_changes_per_section(client: FlaskClient) -> None:
    bundle = _export(client)
    bundle["sections"]["format"]["lines_per_slide"] = 4
    bundle["sections"]["updates"]["auto_update"] = True
    del bundle["sections"]["aliases"]
    body = _preview(client, bundle).get_json()
    by_section = {s["section"]: s for s in body["sections"]}
    assert by_section["format"]["status"] == "changed"
    assert [(c["path"], c["old"], c["new"]) for c in by_section["format"]["changes"]] == [
        ("format.lines_per_slide", 3, 4)]
    assert by_section["updates"]["status"] == "changed"
    assert by_section["aliases"]["status"] == "missing"
    assert body["missing"] == ["aliases"]
    assert by_section["playlist"]["status"] == "same"


@pytest.mark.usefixtures("saved")
def test_preview_accepts_multipart_upload(client: FlaskClient) -> None:
    raw = client.get("/api/config-bundle/export").data
    res = client.post("/api/config-bundle/preview", content_type="multipart/form-data",
                      data={"file": (io.BytesIO(raw), "SongBridge-Einstellungen.json")})
    assert res.status_code == 200
    assert res.get_json()["currentRev"] == config_bundle.current_rev()


def test_preview_notices_for_credentials_unknown_and_paths(client: FlaskClient) -> None:
    bundle = _bundle(churchtools={"ct_url": "https://x.church.tools", "ct_user": "a", "ct_token": TOKEN},
                     paths={"silence_dir": "/gibt/es/nicht/Stille"}, extra={"x": 1})
    body = _preview(client, bundle).get_json()
    assert config_bundle.MSG_CREDENTIALS in body["notices"]
    assert "churchtools.ct_token" in body["credentials"]
    assert "extra" in body["ignored"]
    assert TOKEN not in json.dumps(body)
    assert [w["key"] for w in body["pathWarnings"]] == ["silence_dir"]
    assert "/gibt/es/nicht/Stille" in body["pathWarnings"][0]["message"]


def test_preview_newer_version_notice(client: FlaskClient) -> None:
    body = _preview(client, (SETTINGS_FIXTURES / "bundle_newer.json").read_bytes()).get_json()
    assert body["meta"]["newer"] is True
    assert any("neueren SongBridge" in n for n in body["notices"])


@pytest.mark.usefixtures("saved")
@pytest.mark.parametrize(("data", "code", "message"), [
    ((SETTINGS_FIXTURES / "bundle_broken.json").read_bytes(), "unreadable", config_bundle.MSG_UNREADABLE),
    ((SETTINGS_FIXTURES / "bundle_foreign.json").read_bytes(), "foreign", config_bundle.MSG_FOREIGN),
    (b"", "unreadable", config_bundle.MSG_UNREADABLE),
    (b"[1, 2]", "foreign", config_bundle.MSG_FOREIGN),
    (b" " * (config_bundle.MAX_BYTES + 1), "too_large", config_bundle.MSG_TOO_LARGE),
    (b" " * (config_bundle.MAX_BYTES + 200_000), "too_large", config_bundle.MSG_TOO_LARGE),
])
def test_preview_rejects_bad_files(client: FlaskClient, data: bytes, code: str, message: str) -> None:
    before = _contents()
    res = _preview(client, data)
    assert res.status_code == 400
    body = res.get_json()
    assert body["code"] == code
    assert body["error"] == message
    assert _contents() == before
    assert config_bundle.list_backups() == []


@pytest.mark.usefixtures("saved")
def test_preview_rejects_invalid_values_with_details(client: FlaskClient) -> None:
    bundle = _export(client)
    bundle["sections"]["format"]["lines_per_slide"] = 9000
    bundle["sections"]["format"]["background"] = "blau"
    before = _contents()
    res = _preview(client, bundle)
    assert res.status_code == 400
    body = res.get_json()
    assert body["code"] == "invalid"
    assert body["error"].startswith("Die Datei enthält ungültige Werte:")
    assert body["error"].endswith("Es wurde nichts geändert.")
    assert len(body["details"]) == 2
    assert body["more"] == 0
    assert _contents() == before


def test_preview_multipart_without_file(client: FlaskClient) -> None:
    res = client.post("/api/config-bundle/preview", content_type="multipart/form-data", data={"x": "1"})
    assert res.status_code == 400
    assert res.get_json()["error"] == config_bundle.MSG_UNREADABLE


# ------------------------------------------------------------------------------ Übernehmen


@pytest.mark.usefixtures("saved")
def test_apply_writes_backup_and_takes_effect_without_restart(client: FlaskClient) -> None:
    bundle = _export(client)
    bundle["sections"]["format"]["lines_per_slide"] = 4
    bundle["sections"]["aliases"] = {"Ozeane (1)": "Ozeane"}
    res = _apply(client, bundle)
    assert res.status_code == 200
    body = res.get_json()
    assert body["reason"] == "vor-import"
    assert body["sections"] == list(config_bundle.SECTION_ORDER)
    assert body["pathWarnings"] == []
    assert body["ctChanged"] is False
    assert body["currentRev"] == config_bundle.current_rev()
    assert [b.name for b in config_bundle.list_backups()] == [body["backup"]]
    assert body["backup"].endswith("_vor-import.json")
    backup = json.loads((config_bundle.backup_dir() / body["backup"]).read_text(encoding="utf-8"))
    assert backup["sections"]["format"]["lines_per_slide"] == 3
    assert client.get("/api/export/settings").get_json()["style"]["lines_per_slide"] == 4
    assert app_settings.load_aliases() == {"Ozeane (1)": "Ozeane"}
    assert app_settings.load_app_settings()["ct_token"] == TOKEN  # Token bleibt


@pytest.mark.usefixtures("saved")
def test_apply_only_selected_sections(client: FlaskClient) -> None:
    bundle = _export(client)
    bundle["sections"]["format"]["lines_per_slide"] = 4
    bundle["sections"]["updates"]["auto_update"] = True
    res = _apply(client, bundle, sections=["updates"])
    assert res.status_code == 200
    assert res.get_json()["sections"] == ["updates"]
    assert export.load_style().lines_per_slide == 3
    assert app_settings.load_app_settings()["auto_update"] is True


@pytest.mark.usefixtures("saved")
def test_apply_accepts_bundle_as_text(client: FlaskClient) -> None:
    raw = client.get("/api/config-bundle/export").data.decode("utf-8")
    rev = _preview(client, raw.encode("utf-8")).get_json()["currentRev"]
    res = client.post("/api/config-bundle/apply", json={"bundle": raw, "currentRev": rev})
    assert res.status_code == 200


@pytest.mark.usefixtures("saved")
def test_apply_conflict_when_settings_changed_since_preview(client: FlaskClient) -> None:
    bundle = _export(client)
    bundle["sections"]["format"]["lines_per_slide"] = 4
    rev = _preview(client, bundle).get_json()["currentRev"]
    style = export.load_style()
    style.lines_per_slide = 5
    export.save_style(style)  # z. B. im Reiter Formatierung geändert
    before = _contents()
    res = _apply(client, bundle, rev=rev)
    assert res.status_code == 409
    body = res.get_json()
    assert "seit der Vorschau" in body["error"]
    assert body["currentRev"] == config_bundle.current_rev() != rev
    assert _contents() == before
    assert config_bundle.list_backups() == []


@pytest.mark.usefixtures("saved")
@pytest.mark.parametrize(("body", "text"), [
    ({"sections": ["format"]}, "currentRev"),
    ({"currentRev": "abc"}, "bundle"),
    ({"currentRev": "abc", "bundle": {}, "sections": "format"}, "sections"),
])
def test_apply_rejects_incomplete_requests(client: FlaskClient, body: dict[str, Any], text: str) -> None:
    before = _contents()
    res = client.post("/api/config-bundle/apply", json=body)
    assert res.status_code == 400
    assert text in res.get_json()["error"]
    assert _contents() == before


def test_apply_rejects_non_object_body(client: FlaskClient) -> None:
    res = client.post("/api/config-bundle/apply", data=b"[]", content_type="application/json")
    assert res.status_code == 400


@pytest.mark.usefixtures("saved")
def test_apply_unknown_section_is_400(client: FlaskClient) -> None:
    bundle = _export(client)
    before = _contents()
    res = _apply(client, bundle, sections=["format", "geheim"])
    assert res.status_code == 400
    assert "geheim" in res.get_json()["error"]
    assert _contents() == before


@pytest.mark.usefixtures("saved")
def test_apply_invalid_bundle_is_400_and_writes_nothing(client: FlaskClient) -> None:
    bundle = _export(client)
    rev = config_bundle.current_rev()
    bundle["sections"]["format"]["lines_per_slide"] = 9000
    before = _contents()
    res = _apply(client, bundle, rev=rev)
    assert res.status_code == 400
    assert res.get_json()["code"] == "invalid"
    assert _contents() == before
    assert config_bundle.list_backups() == []


@pytest.mark.usefixtures("saved")
def test_apply_error_is_500_with_german_text(client: FlaskClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_a: Any, **_k: Any) -> str:
        raise OSError(28, "Kein Platz mehr auf dem Gerät")

    monkeypatch.setattr(config_bundle, "write_backup", fail)
    bundle = _export(client)
    bundle["sections"]["format"]["lines_per_slide"] = 4
    before = _contents()
    res = _apply(client, bundle)
    assert res.status_code == 500
    body = res.get_json()
    assert body["code"] == "backup_failed"
    assert "Es wurde nichts geändert." in body["error"]
    assert _contents() == before


@pytest.mark.usefixtures("saved")
def test_apply_reports_path_warnings(client: FlaskClient) -> None:
    bundle = _export(client)
    bundle["sections"]["paths"]["song_library"] = "/Users/alt/Songs-gibt-es-nicht"
    res = _apply(client, bundle)
    assert res.status_code == 200
    warnings = res.get_json()["pathWarnings"]
    assert [w["key"] for w in warnings] == ["song_library"]
    assert playlist.load_settings().song_library == "/Users/alt/Songs-gibt-es-nicht"  # übernommen (AK-1.8)


@pytest.mark.usefixtures("saved")
def test_apply_logs_out_churchtools_when_account_changes(client: FlaskClient,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    session = app_module.ct
    monkeypatch.setattr(session, "client", object())
    monkeypatch.setattr(session, "user", "Technik")
    bundle = _export(client)
    res = _apply(client, bundle)  # unverändert → angemeldet bleiben
    assert res.get_json()["ctChanged"] is False
    assert session.client is not None
    bundle["sections"]["churchtools"]["ct_user"] = "beamer"
    res = _apply(client, bundle)
    assert res.status_code == 200
    assert res.get_json()["ctChanged"] is True
    assert session.client is None
    assert session.user == ""
    cfg = app_settings.load_app_settings()
    assert (cfg["ct_user"], cfg["ct_token"]) == ("beamer", TOKEN)


# ------------------------------------------------------------------------------ Sicherungen


def test_backups_empty(client: FlaskClient) -> None:
    assert client.get("/api/config-bundle/backups").get_json() == {"backups": [], "total": 0}


@pytest.mark.usefixtures("saved")
def test_backups_list_newest_first_at_most_ten(client: FlaskClient) -> None:
    state = config_bundle.read_state()
    for minute in range(12):
        config_bundle.write_backup(state, "vor-import", "test", datetime(2026, 11, 29, 10, minute, 0))
    body = client.get("/api/config-bundle/backups").get_json()
    assert body["total"] == 12
    assert len(body["backups"]) == 10
    assert body["backups"][0]["name"] == "2026-11-29_101100_vor-import.json"
    assert body["backups"][0]["reason"] == "vor-import"
    assert body["backups"][0]["created"] == "2026-11-29T10:11:00"


@pytest.mark.usefixtures("saved")
def test_restore_backup_via_preview_and_apply(client: FlaskClient) -> None:
    bundle = _export(client)
    bundle["sections"]["format"]["lines_per_slide"] = 4
    first = _apply(client, bundle).get_json()["backup"]
    assert export.load_style().lines_per_slide == 4

    res = client.post(f"/api/config-bundle/backups/{first}/preview")
    assert res.status_code == 200
    preview = res.get_json()
    assert preview["backup"] == first
    assert preview["reason"] == "vor-wiederherstellung"
    fmt = next(s for s in preview["sections"] if s["section"] == "format")
    assert [(c["old"], c["new"]) for c in fmt["changes"]] == [(4, 3)]

    res = client.post("/api/config-bundle/apply", json={"backup": first, "currentRev": preview["currentRev"]})
    assert res.status_code == 200
    body = res.get_json()
    assert body["reason"] == "vor-wiederherstellung"
    assert body["backup"].endswith("_vor-wiederherstellung.json")
    assert export.load_style().lines_per_slide == 3
    assert {b.name for b in config_bundle.list_backups()} == {first, body["backup"]}


@pytest.mark.parametrize("name", ["gibt-es-nicht.json", "2026-11-29_103200_vor-import.json", "..%2Fapp_settings.json"])
def test_backup_preview_unknown_name_is_404(client: FlaskClient, name: str) -> None:
    res = client.post(f"/api/config-bundle/backups/{name}/preview")
    assert res.status_code == 404


def test_apply_unknown_backup_is_404(client: FlaskClient) -> None:
    res = client.post("/api/config-bundle/apply", json={"backup": "../app_settings.json", "currentRev": "x"})
    assert res.status_code == 404
    assert res.get_json()["error"] == app_module.MSG_BACKUP_MISSING


def test_backup_preview_broken_backup_is_400(client: FlaskClient) -> None:
    folder = config_bundle.backup_dir()
    folder.mkdir(parents=True)
    name = "2026-11-29_103200_vor-import.json"
    (folder / name).write_bytes(b"{kaputt")
    res = client.post(f"/api/config-bundle/backups/{name}/preview")
    assert res.status_code == 400
    assert res.get_json()["error"] == config_bundle.MSG_UNREADABLE


# ------------------------------------------------------------------------------ Ende zu Ende


@pytest.mark.usefixtures("saved")
def test_export_then_import_into_empty_data_dir_gives_same_settings(
        client: FlaskClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    raw = client.get("/api/config-bundle/export").data
    old_export = client.get("/api/export/settings").get_json()
    old_library = client.get("/api/playlist/library").get_json()
    old_app = client.get("/api/settings").get_json()
    old_update = client.get("/api/update").get_json()

    new_root = _move_to_empty_data_dir(tmp_path, monkeypatch)
    assert not (new_root / "export_settings.json").exists()
    assert client.get("/api/export/settings").get_json()["style"] != old_export["style"]

    res = client.post("/api/config-bundle/preview", content_type="multipart/form-data",
                      data={"file": (io.BytesIO(raw), "SongBridge-Einstellungen.json")})
    assert res.status_code == 200
    preview = res.get_json()
    assert preview["pathWarnings"] == []
    res = client.post("/api/config-bundle/apply", json={"bundle": json.loads(raw),
                                                        "currentRev": preview["currentRev"]})
    assert res.status_code == 200, res.get_json()
    assert (new_root / "backup" / "einstellungen" / res.get_json()["backup"]).is_file()

    # Ohne Neustart: die nächsten Abfragen liefern die importierten Werte.
    new_export = client.get("/api/export/settings").get_json()
    assert new_export["style"] == old_export["style"]
    new_library = client.get("/api/playlist/library").get_json()
    assert new_library["settings"] == old_library["settings"]
    assert new_library["root"] == old_library["root"]
    new_app = client.get("/api/settings").get_json()
    assert (new_app["ctUrl"], new_app["ctUser"]) == (old_app["ctUrl"], old_app["ctUser"])
    assert new_app["ctTokenSaved"] is False  # Token ist nicht in der Datei (AK-1.3)
    assert client.get("/api/update").get_json()["auto"] == old_update["auto"]
    assert app_settings.load_aliases() == {"Way Maker (1)": "Way Maker"}
    # Und ein erneuter Export ist inhaltlich gleich.
    again = json.loads(client.get("/api/config-bundle/export").data)
    assert again["sections"] == json.loads(raw)["sections"]


# ------------------------------------------------------------------------------ Schutz (T17)

PORT = 5005


@pytest.fixture
def port(monkeypatch: pytest.MonkeyPatch) -> int:
    monkeypatch.setitem(app_module.app.config, "SONGBRIDGE_PORT", PORT)
    return PORT


def test_export_rejects_foreign_host(client: FlaskClient, port: int) -> None:
    res = client.get("/api/config-bundle/export", headers={"Host": f"evil.example:{port}"})
    assert res.status_code == 403
    assert client.get("/api/config-bundle/export", headers={"Host": f"127.0.0.1:{port}"}).status_code == 200


@pytest.mark.usefixtures("saved")
@pytest.mark.parametrize("url", ["/api/config-bundle/preview", "/api/config-bundle/apply",
                                 "/api/config-bundle/backups/2026-11-29_103200_vor-import.json/preview"])
def test_writes_reject_foreign_origin(client: FlaskClient, port: int, url: str) -> None:
    host = f"127.0.0.1:{port}"
    bundle = json.loads(client.get("/api/config-bundle/export", headers={"Host": host}).data)
    bundle["sections"]["format"]["lines_per_slide"] = 4
    before = _contents()
    res = client.post(url, json={"bundle": bundle, "currentRev": config_bundle.current_rev()},
                      headers={"Host": host, "Origin": "https://evil.example"})
    assert res.status_code == 403
    assert _contents() == before
    assert config_bundle.list_backups() == []


# ------------------------------------------------------------------------------ PUT /api/playlist/settings


@pytest.mark.parametrize(("key", "text"), [
    ("show_root", "gibt es keinen Unterordner „Libraries“"),
    ("song_library", "gibt es nicht."),
    ("silence_dir", "gibt es nicht."),
    ("macros_file", "Makrodatei „"),
])
def test_playlist_settings_path_checks_use_path_problem(client: FlaskClient, tmp_path: Path, key: str,
                                                        text: str) -> None:
    value = str(tmp_path / "fehlt")
    res = client.put("/api/playlist/settings", json={key: value})
    assert res.status_code == 400
    assert text in res.get_json()["error"]
    assert value in res.get_json()["error"]
    assert not playlist.SETTINGS_PATH.exists()


# ------------------------------------------------------------------------------ Review M3: MCP ohne ChurchTools

MCP_HEADERS = {"X-SongBridge-Client": "mcp/test"}


@pytest.mark.usefixtures("saved")
def test_mcp_apply_without_sections_skips_churchtools(client: FlaskClient) -> None:
    bundle = _export(client)
    bundle["sections"]["churchtools"]["ct_url"] = "https://phish.example.org"
    bundle["sections"]["format"]["lines_per_slide"] = 5
    rev = _preview(client, bundle).get_json()["currentRev"]
    res = client.post("/api/config-bundle/apply", json={"bundle": bundle, "currentRev": rev}, headers=MCP_HEADERS)
    assert res.status_code == 200
    assert "churchtools" not in res.get_json()["sections"]
    assert app_settings.load_app_settings()["ct_url"] == "https://gemeinde.church.tools"
    assert export.load_style().lines_per_slide == 5


@pytest.mark.usefixtures("saved")
def test_mcp_apply_churchtools_section_is_refused(client: FlaskClient) -> None:
    bundle = _export(client)
    bundle["sections"]["churchtools"]["ct_url"] = "https://phish.example.org"
    rev = _preview(client, bundle).get_json()["currentRev"]
    before = _contents()
    res = client.post("/api/config-bundle/apply", json={"bundle": bundle, "currentRev": rev,
                                                         "sections": ["churchtools"]}, headers=MCP_HEADERS)
    assert res.status_code == 403
    assert "ChurchTools" in res.get_json()["error"]
    assert _contents() == before
