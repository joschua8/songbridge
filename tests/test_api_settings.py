"""Characterization tests of the existing settings endpoints (T09, AK-0.4).

The expectations record today's responses (status codes, JSON keys, error texts). No network: the
ChurchTools client is replaced by `FakeChurchToolsClient`, the GitHub update check by a stub, and any
other HTTP request fails the test.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import requests
from conftest import MemoryKeyring
from flask.testing import FlaskClient

from songbridge import app as app_module
from songbridge import churchtools, credentials, updater
from songbridge.propresenter import export, playlist

GOOD_TOKEN = "good-token"
CT_URL = "https://gemeinde.church.tools"


class FakeChurchToolsClient:
    """Stands in for churchtools.ChurchToolsClient: no HTTP, fixed answers."""

    logins: list[tuple[str, str]] = []

    def __init__(self, base_url: str) -> None:
        self.base_url = churchtools.normalize_url(base_url)

    def login_with_token(self, token: str) -> str:
        FakeChurchToolsClient.logins.append(("token", token))
        if token != GOOD_TOKEN:
            raise churchtools.ChurchToolsError("Token ungültig")
        return "Max Mustermann"

    def login_with_password(self, username: str, password: str, get_totp: Any = None) -> str:
        FakeChurchToolsClient.logins.append(("password", username))
        if password != "geheim":
            raise churchtools.ChurchToolsError("Benutzername oder Passwort falsch")
        return "Max Mustermann"


def _no_network(*args: Any, **kwargs: Any) -> Any:
    raise AssertionError(f"unexpected network access: {args} {kwargs}")


@pytest.fixture(autouse=True)
def isolated_state(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fresh ChurchTools session and updater per test; ChurchTools and GitHub never reached."""
    FakeChurchToolsClient.logins = []
    monkeypatch.setattr(churchtools, "ChurchToolsClient", FakeChurchToolsClient)
    monkeypatch.setattr(app_module, "ct", app_module.CTSession())
    monkeypatch.setattr(updater, "updater", updater.Updater())
    monkeypatch.setattr(updater.requests, "get", _no_network)
    monkeypatch.setattr(requests.sessions.Session, "request", _no_network)


def _write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _snapshot(path: Path) -> bytes | None:
    return path.read_bytes() if path.exists() else None


# ------------------------------------------------------------------ /api/export/settings

EXPORT_KEYS = {
    "align", "background", "blank_first", "box_color", "box_fill", "box_opacity", "hotkeys", "hotkeys_enabled",
    "letter_spacing", "line_spacing", "lines_per_slide", "main", "margin_bottom", "margin_left", "margin_right",
    "margin_top", "meta_size", "outline", "outline_color", "outline_width", "pair_spacing", "pairs_per_slide",
    "shadow", "shadow_blur", "shadow_color", "shadow_distance", "shadow_opacity", "shrink_to_fit", "slide_break",
    "smart_breaks", "title", "title_center", "title_meta", "title_size", "title_slide", "translation", "valign",
}
TEXT_STYLE_DEFAULT = {"bold": True, "color": "#ffffff", "font": "Helvetica", "italic": False, "size": 85,
                      "uppercase": False}


def test_get_export_settings_defaults(client: FlaskClient, data_dir: Path) -> None:
    response = client.get("/api/export/settings")
    assert response.status_code == 200
    data = response.get_json()
    assert set(data) == {"style", "defaults", "fonts"}
    assert set(data["style"]) == EXPORT_KEYS
    assert data["style"] == data["defaults"] == export.ExportStyle().to_dict()
    assert data["style"]["main"] == TEXT_STYLE_DEFAULT
    assert data["style"]["translation"] == {"bold": False, "color": "#ffffff", "font": "Arial", "italic": True,
                                            "size": 70, "uppercase": False}
    assert data["style"]["lines_per_slide"] == 4
    assert data["style"]["title_size"] == 130
    assert [f["name"] for f in data["fonts"]] == [
        "Helvetica", "Helvetica Neue", "Arial", "Avenir Next", "Verdana", "Gill Sans", "Futura", "Georgia",
        "Times New Roman",
    ]
    assert data["fonts"][2] == {"name": "Arial", "css": "Arial", "windows": True}
    assert not (data_dir / "export_settings.json").exists(), "GET must not write"


def test_get_export_settings_reads_stored_file(client: FlaskClient, data_dir: Path) -> None:
    _write_json(data_dir / "export_settings.json", {"lines_per_slide": 2, "main": {"bold": False}})
    data = client.get("/api/export/settings").get_json()
    assert data["style"]["lines_per_slide"] == 2
    assert data["style"]["main"] == {**TEXT_STYLE_DEFAULT, "bold": False}
    assert data["defaults"]["lines_per_slide"] == 4


def test_put_export_settings_saves_and_returns_style(client: FlaskClient, data_dir: Path) -> None:
    body = {"main": {"bold": False, "font": "Arial"}, "title_size": 150, "lines_per_slide": 3, "unknown": 1}
    response = client.put("/api/export/settings", json=body)
    assert response.status_code == 200
    data = response.get_json()
    assert set(data) == {"style"}
    style = data["style"]
    assert style["main"] == {**TEXT_STYLE_DEFAULT, "bold": False, "font": "Arial"}
    assert style["title_size"] == 150
    assert style["lines_per_slide"] == 3
    assert "unknown" not in style
    stored = (data_dir / "export_settings.json").read_text(encoding="utf-8")
    # File: dataclass field order (not the sorted order of the JSON response), indent 2.
    expected = export.ExportStyle.from_dict(body).to_dict()
    assert expected == style
    assert stored == json.dumps(expected, indent=2, ensure_ascii=False)
    assert stored.startswith('{\n  "slide_break": "lines",\n  "smart_breaks": true,\n')
    assert not (data_dir / "export_settings.json.part").exists()
    assert client.get("/api/export/settings").get_json()["style"] == style


def test_put_export_settings_clamps_and_replaces_invalid_values(client: FlaskClient) -> None:
    body = {"lines_per_slide": 99, "pairs_per_slide": 0, "title_size": 1, "box_opacity": 5, "align": "justify",
            "valign": "nowhere", "slide_break": "words", "background": "red", "main": {"font": "Comic Sans",
            "size": 1000, "color": "blue"}, "hotkeys": {"Chorus": "c", "Verse 1": "Strg+1", " Bridge  ": ""},
            "line_spacing": "abc"}
    style = client.put("/api/export/settings", json=body).get_json()["style"]
    assert style["lines_per_slide"] == 12
    assert style["pairs_per_slide"] == 1
    assert style["title_size"] == 8
    assert style["box_opacity"] == 1.0
    assert style["align"] == "center"
    assert style["valign"] == "bottom"
    assert style["slide_break"] == "lines"
    assert style["background"] == "#000000"
    assert style["main"] == {**TEXT_STYLE_DEFAULT, "size": 300.0}
    # Hotkeys replace the whole table: invalid keys are dropped, names are whitespace-normalized.
    assert style["hotkeys"] == {"Chorus": "C", "Bridge": ""}
    assert style["line_spacing"] == 1.0


@pytest.mark.parametrize("raw", ["kein json", "[1, 2]", "null"])
@pytest.mark.xfail(strict=True, reason="Bug: PUT /api/export/settings with a non-object body saves the "
                   "default style and overwrites the stored settings (app.py put_export_settings)")
def test_put_export_settings_invalid_body_keeps_stored_file(client: FlaskClient, data_dir: Path, raw: str) -> None:
    client.put("/api/export/settings", json={"lines_per_slide": 2})
    before = _snapshot(data_dir / "export_settings.json")
    client.put("/api/export/settings", data=raw, content_type="application/json")
    assert _snapshot(data_dir / "export_settings.json") == before


@pytest.mark.parametrize("raw", ["kein json", "[1, 2]", "null"])
def test_put_export_settings_invalid_body_today_resets_to_defaults(client: FlaskClient, data_dir: Path,
                                                                   raw: str) -> None:
    """Today's behaviour (see the xfail test above): 200 and the default style is stored."""
    client.put("/api/export/settings", json={"lines_per_slide": 2})
    response = client.put("/api/export/settings", data=raw, content_type="application/json")
    assert response.status_code == 200
    assert response.get_json()["style"] == export.ExportStyle().to_dict()
    stored = json.loads((data_dir / "export_settings.json").read_text(encoding="utf-8"))
    assert stored == export.ExportStyle().to_dict()


# ------------------------------------------------------------------ /api/playlist/library + settings

LIBRARY_KEYS = {
    "root", "detected", "libraries", "libraryDirs", "songDir", "songDirOk", "songDirCount", "docs", "settings",
    "silenceCount", "macrosFile", "macros", "macrosError",
}
PLAYLIST_SETTING_KEYS = {
    "add_lords_prayer", "add_silence", "convert_pdfs", "embed_songs", "fuzzy", "header_color", "include_before",
    "include_items", "item_color", "library_order", "macro_rules", "macros_enabled", "macros_file",
    "missing_as_header", "pp_api", "show_root", "silence_dir", "song_library",
}
NO_MACROS = "Keine ProPresenter-Makros gefunden – bitte Netzwerk-Adresse oder Pfad eintragen."


def _pp_root(tmp_path: Path) -> Path:
    """ProPresenter folder with two libraries: Songs (2 .pro) and Gottesdienst (1 .pro)."""
    root = tmp_path / "PPWork"
    for rel in ("Libraries/Songs/Amazing Grace.pro", "Libraries/Songs/Zehntausend Gründe.pro",
                "Libraries/Gottesdienst/Vaterunser.pro"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(b"")
    (root / "Libraries/Songs/notiz.txt").write_text("x", encoding="utf-8")
    return root


def test_get_playlist_library_without_propresenter(client: FlaskClient, data_dir: Path, tmp_path: Path) -> None:
    response = client.get("/api/playlist/library")
    assert response.status_code == 200
    data = response.get_json()
    assert set(data) == LIBRARY_KEYS
    detected = str(tmp_path / "ProPresenter")  # PP_SHOW_ROOT from conftest (folder does not exist)
    assert data["detected"] == data["root"] == detected
    assert data["libraries"] == data["libraryDirs"] == data["docs"] == data["macros"] == []
    assert (data["songDir"], data["songDirOk"], data["songDirCount"]) == ("", False, 0)
    assert data["silenceCount"] == 0
    assert (data["macrosFile"], data["macrosError"]) == ("", NO_MACROS)
    assert set(data["settings"]) == PLAYLIST_SETTING_KEYS
    assert data["settings"] == playlist.PlaylistSettings().to_dict()
    assert data["settings"]["header_color"] == "#ff0000"
    assert data["settings"]["item_color"] == "#ff00f0"
    assert not (data_dir / "playlist_settings.json").exists(), "GET must not write"


def test_put_playlist_settings_with_show_root(client: FlaskClient, data_dir: Path, tmp_path: Path) -> None:
    root = _pp_root(tmp_path)
    silence = tmp_path / "Stille"
    silence.mkdir()
    for name in ("b.jpg", "a.PNG", ".versteckt.jpg", "text.txt"):
        (silence / name).write_bytes(b"")
    body = {"show_root": f'  "{root}"  ', "silence_dir": str(silence), "library_order": ["Gottesdienst", 3],
            "header_color": "#ABCDEF", "item_color": "rot", "fuzzy": 0, "unknown": True}
    response = client.put("/api/playlist/settings", json=body)
    assert response.status_code == 200
    data = response.get_json()
    assert set(data) == LIBRARY_KEYS
    assert data["root"] == str(root)
    assert data["libraries"] == ["Gottesdienst", "Songs"]
    assert data["libraryDirs"] == [{"name": "Gottesdienst", "path": str(root / "Libraries/Gottesdienst")},
                                   {"name": "Songs", "path": str(root / "Libraries/Songs")}]
    assert data["docs"] == [
        {"library": "Gottesdienst", "name": "Vaterunser", "rel": "Libraries/Gottesdienst/Vaterunser.pro"},
        {"library": "Songs", "name": "Amazing Grace", "rel": "Libraries/Songs/Amazing Grace.pro"},
        {"library": "Songs", "name": "Zehntausend Gründe", "rel": "Libraries/Songs/Zehntausend Gründe.pro"},
    ]
    # The preferred library (library_order) is the song library.
    assert (data["songDir"], data["songDirOk"], data["songDirCount"]) == (str(root / "Libraries/Gottesdienst"),
                                                                          True, 1)
    assert data["silenceCount"] == 2
    settings = data["settings"]
    assert settings["show_root"] == str(root)  # quotes and blanks removed
    assert settings["library_order"] == ["Gottesdienst"]
    assert settings["header_color"] == "#abcdef"
    assert settings["item_color"] == "#ff00f0"
    assert settings["fuzzy"] is False
    assert "unknown" not in settings
    stored = (data_dir / "playlist_settings.json").read_text(encoding="utf-8")
    assert stored == json.dumps(playlist.PlaylistSettings.from_dict(settings).to_dict(), indent=2,
                                ensure_ascii=False)
    assert stored.startswith(f'{{\n  "show_root": {json.dumps(str(root))},\n  "song_library": "",\n')
    assert client.get("/api/playlist/library").get_json()["settings"] == settings


def test_put_playlist_settings_song_library_derives_root(client: FlaskClient, tmp_path: Path) -> None:
    root = _pp_root(tmp_path)
    data = client.put("/api/playlist/settings", json={"song_library": str(root / "Libraries/Songs")}).get_json()
    assert data["root"] == str(root)
    assert (data["songDir"], data["songDirOk"], data["songDirCount"]) == (str(root / "Libraries/Songs"), True, 2)
    assert data["libraries"] == ["Songs", "Gottesdienst"]  # "Songs" first by default


def _missing_folder_cases(tmp_path: Path) -> list[tuple[dict[str, str], str]]:
    missing = tmp_path / "fehlt"
    no_libs = tmp_path / "ohne_libraries"
    no_libs.mkdir()
    garbage = tmp_path / "Macros"
    garbage.write_bytes(b"\xff\xfe kein protobuf")
    return [
        ({"show_root": str(no_libs)}, f"Im Ordner „{no_libs}“ gibt es keinen Unterordner „Libraries“."),
        ({"show_root": str(missing)}, f"Im Ordner „{missing}“ gibt es keinen Unterordner „Libraries“."),
        ({"song_library": str(missing)}, f"Den Ordner „{missing}“ gibt es nicht."),
        ({"silence_dir": str(missing)}, f"Den Ordner „{missing}“ gibt es nicht."),
        ({"macros_file": str(garbage)}, f"Makrodatei „{garbage}“: keine ProPresenter-Makrodatei"),
    ]


@pytest.mark.parametrize("case", range(5))
def test_put_playlist_settings_rejects_missing_folders(client: FlaskClient, data_dir: Path, tmp_path: Path,
                                                       case: int) -> None:
    body, message = _missing_folder_cases(tmp_path)[case]
    client.put("/api/playlist/settings", json={"fuzzy": False})
    before = _snapshot(data_dir / "playlist_settings.json")
    assert before is not None
    response = client.put("/api/playlist/settings", json=body)
    assert response.status_code == 400
    assert response.get_json() == {"error": message}
    assert _snapshot(data_dir / "playlist_settings.json") == before, "stored file must stay unchanged"


def test_put_playlist_settings_missing_macros_file_message(client: FlaskClient, data_dir: Path,
                                                           tmp_path: Path) -> None:
    missing = tmp_path / "fehlt" / "Macros"
    response = client.put("/api/playlist/settings", json={"macros_file": str(missing)})
    assert response.status_code == 400
    assert response.get_json()["error"].startswith(f"Makrodatei „{missing}“: Datei nicht lesbar: ")
    assert not (data_dir / "playlist_settings.json").exists()


def test_put_playlist_settings_checks_show_root_first(client: FlaskClient, tmp_path: Path) -> None:
    missing = str(tmp_path / "fehlt")
    body = {"show_root": missing, "song_library": missing, "silence_dir": missing}
    error = client.put("/api/playlist/settings", json=body).get_json()["error"]
    assert error == f"Im Ordner „{missing}“ gibt es keinen Unterordner „Libraries“."


@pytest.mark.parametrize("raw", ["kein json", "[1, 2]"])
def test_put_playlist_settings_invalid_body_saves_defaults(client: FlaskClient, data_dir: Path, raw: str) -> None:
    """Today's behaviour: a non-object body is accepted (200) and stores the default settings."""
    client.put("/api/playlist/settings", json={"fuzzy": False})
    response = client.put("/api/playlist/settings", data=raw, content_type="application/json")
    assert response.status_code == 200
    stored = json.loads((data_dir / "playlist_settings.json").read_text(encoding="utf-8"))
    assert stored == playlist.PlaylistSettings().to_dict()


# ------------------------------------------------------------------ /api/settings

SETTINGS_KEYS = {"ctUrl", "ctUser", "ctTokenSaved", "ctPasswordSaved", "songsDir", "defaultUrl", "ct"}
LOGGED_OUT = {"loggedIn": False, "user": "", "url": "", "autoError": ""}


def test_get_settings_defaults(client: FlaskClient, data_dir: Path) -> None:
    response = client.get("/api/settings")
    assert response.status_code == 200
    assert response.get_json() == {"ctUrl": "", "ctUser": "", "ctTokenSaved": False, "ctPasswordSaved": False,
                                   "songsDir": str(data_dir / "songs"), "defaultUrl": "", "ct": LOGGED_OUT}
    assert not (data_dir / "app_settings.json").exists(), "GET must not write"
    assert FakeChurchToolsClient.logins == []


def test_put_settings_saves_url_and_user(client: FlaskClient, data_dir: Path) -> None:
    response = client.put("/api/settings", json={"ctUrl": f"  {CT_URL} ", "ctUser": " max ", "other": "x"})
    assert response.status_code == 200
    data = response.get_json()
    assert set(data) == SETTINGS_KEYS
    assert (data["ctUrl"], data["ctUser"]) == (CT_URL, "max")
    assert data["ct"] == LOGGED_OUT
    assert (data_dir / "app_settings.json").read_text(encoding="utf-8") == (
        '{\n  "ct_url": "https://gemeinde.church.tools",\n  "ct_user": "max",\n  "ct_token": "",\n'
        '  "auto_update": true\n}'
    )


def test_put_settings_ignores_non_string_values(client: FlaskClient, data_dir: Path) -> None:
    client.put("/api/settings", json={"ctUrl": CT_URL, "ctUser": "max"})
    data = client.put("/api/settings", json={"ctUrl": 5, "ctUser": None}).get_json()
    assert (data["ctUrl"], data["ctUser"]) == (CT_URL, "max")


@pytest.mark.parametrize("raw", ["kein json", "null"])
def test_put_settings_invalid_body_keeps_values(client: FlaskClient, data_dir: Path, raw: str) -> None:
    client.put("/api/settings", json={"ctUrl": CT_URL, "ctUser": "max"})
    before = _snapshot(data_dir / "app_settings.json")
    response = client.put("/api/settings", data=raw, content_type="application/json")
    assert response.status_code == 200
    assert (response.get_json()["ctUrl"], response.get_json()["ctUser"]) == (CT_URL, "max")
    assert _snapshot(data_dir / "app_settings.json") == before


def test_get_settings_logs_in_with_saved_token(client: FlaskClient, data_dir: Path) -> None:
    _write_json(data_dir / "app_settings.json", {"ct_url": CT_URL, "ct_user": "max", "ct_token": GOOD_TOKEN})
    data = client.get("/api/settings").get_json()
    assert data["ctTokenSaved"] is True
    assert data["ct"] == {"loggedIn": True, "user": "Max Mustermann", "url": CT_URL, "autoError": ""}
    assert FakeChurchToolsClient.logins == [("token", GOOD_TOKEN)]


def test_get_settings_reports_failed_auto_login_once(client: FlaskClient, data_dir: Path) -> None:
    _write_json(data_dir / "app_settings.json", {"ct_url": CT_URL, "ct_user": "max", "ct_token": "alt"})
    expected = {**LOGGED_OUT, "autoError": "Anmeldung mit gespeichertem Token fehlgeschlagen: Token ungültig"}
    assert client.get("/api/settings").get_json()["ct"] == expected
    assert client.get("/api/settings").get_json()["ct"] == expected
    assert FakeChurchToolsClient.logins == [("token", "alt")], "same credentials are tried only once"


def test_get_settings_password_saved(client: FlaskClient, data_dir: Path, memory_keyring: MemoryKeyring) -> None:
    _write_json(data_dir / "app_settings.json", {"ct_url": CT_URL, "ct_user": "max"})
    credentials.save_password(CT_URL, "max", "geheim")
    data = client.get("/api/settings").get_json()
    assert (data["ctPasswordSaved"], data["ctTokenSaved"]) == (True, False)
    assert data["ct"]["loggedIn"] is True
    assert FakeChurchToolsClient.logins == [("password", "max")]


def test_put_settings_forget_token(client: FlaskClient, data_dir: Path, memory_keyring: MemoryKeyring) -> None:
    _write_json(data_dir / "app_settings.json",
                {"ct_url": CT_URL, "ct_user": "max", "ct_token": "alt", "auto_update": False})
    credentials.save_password(CT_URL, "max", "geheim")
    response = client.put("/api/settings", json={"forgetToken": True})
    assert response.status_code == 200
    data = response.get_json()
    assert (data["ctTokenSaved"], data["ctPasswordSaved"]) == (False, False)
    assert (data["ctUrl"], data["ctUser"]) == (CT_URL, "max")
    assert memory_keyring.passwords == {}
    stored = json.loads((data_dir / "app_settings.json").read_text(encoding="utf-8"))
    assert stored == {"ct_url": CT_URL, "ct_user": "max", "ct_token": "", "auto_update": False}


def test_put_settings_forget_token_false_keeps_token(client: FlaskClient, data_dir: Path) -> None:
    _write_json(data_dir / "app_settings.json", {"ct_url": CT_URL, "ct_user": "max", "ct_token": "alt"})
    data = client.put("/api/settings", json={"forgetToken": False}).get_json()
    assert data["ctTokenSaved"] is True


@pytest.mark.parametrize("url", ["/api/settings", "/api/update/settings"])
def test_put_list_body_raises(client: FlaskClient, data_dir: Path, url: str) -> None:
    """Today's behaviour: a JSON list body is not caught -> AttributeError (HTTP 500 outside TESTING).
    The stored file stays unchanged."""
    _write_json(data_dir / "app_settings.json", {"ct_url": CT_URL, "auto_update": True})
    before = _snapshot(data_dir / "app_settings.json")
    with pytest.raises(AttributeError, match="'list' object has no attribute 'get'"):
        client.put(url, data="[1, 2]", content_type="application/json")
    assert _snapshot(data_dir / "app_settings.json") == before


# ------------------------------------------------------------------ /api/config

def test_get_config(client: FlaskClient, data_dir: Path) -> None:
    response = client.get("/api/config")
    assert response.status_code == 200
    assert response.get_json() == {"defaultUrl": "", "songsDir": str(data_dir / "songs"),
                                   "version": updater.VERSION}


# ------------------------------------------------------------------ /api/update

UPDATE_KEYS = {"version", "enabled", "reason", "available", "newest", "checkedAt", "error", "installing",
               "installed", "canRestart", "auto"}


def test_get_update_from_source(client: FlaskClient, data_dir: Path) -> None:
    response = client.get("/api/update")
    assert response.status_code == 200
    data = response.get_json()
    assert set(data) == UPDATE_KEYS
    assert data == {
        "version": updater.VERSION, "enabled": False, "reason": "Aus dem Quellcode gestartet – Updates über git.",
        "available": None, "newest": "", "checkedAt": 0.0, "error": "", "installing": False, "installed": "",
        "canRestart": updater.CAN_RESTART, "auto": True,
    }
    assert not (data_dir / "app_settings.json").exists(), "GET must not write"


class _FakeResponse:
    status_code = 200

    def __init__(self, data: dict[str, Any]) -> None:
        self.data = data

    def raise_for_status(self) -> None:
        pass

    def json(self) -> dict[str, Any]:
        return self.data


def test_get_update_after_mocked_check(client: FlaskClient, monkeypatch: pytest.MonkeyPatch) -> None:
    release = {"tag_name": "v9.1.0", "body": " Neu ", "html_url": "https://example.invalid/rel",
               "assets": [{"name": "SongBridge-Test.zip", "browser_download_url": "https://example.invalid/z",
                           "size": 123}]}
    monkeypatch.setattr(updater, "asset_name", lambda: "SongBridge-Test.zip")
    monkeypatch.setattr(updater, "VERSION", "1.0.0")
    monkeypatch.setattr(updater.requests, "get", lambda *a, **k: _FakeResponse(release))
    updater.updater.check()
    data = client.get("/api/update").get_json()
    assert data["available"] == {"version": "9.1.0", "url": "https://example.invalid/z", "size": 123,
                                 "notes": "Neu", "page": "https://example.invalid/rel"}
    assert data["newest"] == "9.1.0"
    assert data["error"] == ""
    assert data["checkedAt"] > 0


def test_get_update_reports_failed_check(client: FlaskClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def offline(*args: Any, **kwargs: Any) -> Any:
        raise requests.ConnectionError("offline")

    monkeypatch.setattr(updater.requests, "get", offline)
    updater.updater.check()
    data = client.get("/api/update").get_json()
    assert data["error"] == "Update-Prüfung fehlgeschlagen: offline"
    assert data["available"] is None


def test_get_update_auto_from_app_settings(client: FlaskClient, data_dir: Path) -> None:
    _write_json(data_dir / "app_settings.json", {"auto_update": False})
    assert client.get("/api/update").get_json()["auto"] is False
    # A string is taken over unchanged (load_app_settings copies every str value), so "false" stays "false".
    _write_json(data_dir / "app_settings.json", {"auto_update": "false"})
    assert client.get("/api/update").get_json()["auto"] == "false"
    _write_json(data_dir / "app_settings.json", {"auto_update": 0})  # neither bool nor str -> default
    assert client.get("/api/update").get_json()["auto"] is True


@pytest.mark.parametrize(("body", "auto"), [({"auto": False}, False), ({"auto": True}, True),
                                            ({"auto": 0}, False), ({"auto": "nein"}, True), ({}, False)])
def test_put_update_settings(client: FlaskClient, data_dir: Path, body: dict[str, Any], auto: bool) -> None:
    _write_json(data_dir / "app_settings.json", {"ct_url": CT_URL, "ct_user": "max", "ct_token": "t"})
    response = client.put("/api/update/settings", json=body)
    assert response.status_code == 200
    data = response.get_json()
    assert set(data) == UPDATE_KEYS
    assert data["auto"] is auto
    stored = json.loads((data_dir / "app_settings.json").read_text(encoding="utf-8"))
    assert stored == {"ct_url": CT_URL, "ct_user": "max", "ct_token": "t", "auto_update": auto}


@pytest.mark.parametrize("raw", ["kein json", "[1, 2]", "null"])
@pytest.mark.xfail(strict=True, reason="Bug: PUT /api/update/settings with a non-object body switches "
                   "auto-update off instead of rejecting the request (app.py put_update_settings)")
def test_put_update_settings_invalid_body_keeps_auto(client: FlaskClient, data_dir: Path, raw: str) -> None:
    _write_json(data_dir / "app_settings.json", {"auto_update": True})
    before = _snapshot(data_dir / "app_settings.json")
    client.put("/api/update/settings", data=raw, content_type="application/json")
    assert _snapshot(data_dir / "app_settings.json") == before


@pytest.mark.parametrize("raw", ["kein json", "null"])
def test_put_update_settings_invalid_body_today_disables_auto(client: FlaskClient, data_dir: Path,
                                                              raw: str) -> None:
    """Today's behaviour (see the xfail test above)."""
    _write_json(data_dir / "app_settings.json", {"ct_url": CT_URL, "auto_update": True})
    response = client.put("/api/update/settings", data=raw, content_type="application/json")
    assert response.status_code == 200
    assert response.get_json()["auto"] is False
    stored = json.loads((data_dir / "app_settings.json").read_text(encoding="utf-8"))
    assert stored == {"ct_url": CT_URL, "ct_user": "", "ct_token": "", "auto_update": False}
