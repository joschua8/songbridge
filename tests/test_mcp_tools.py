"""SongBridge MCP tools (T29, architecture.md 7.4, AK-2.2, AK-2.4, AK-2.5).

The tools run through `McpServer.handle` (argument validation, error results) against the real SongBridge
app served by werkzeug in a thread – the same setup as tests/test_mcp_client.py.
"""

from __future__ import annotations

import json
import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from werkzeug.serving import make_server

from songbridge import app as app_module
from songbridge import app_settings, credentials
from songbridge.mcp import McpServer
from songbridge.mcp import client as mc
from songbridge.mcp import tools as mt

EXPECTED_TOOLS = [
    "songbridge_get_settings",
    "songbridge_update_settings",
    "songbridge_list_changes",
    "songbridge_undo_change",
    "songbridge_search_songs",
    "songbridge_get_song",
    "songbridge_preview_song",
    "songbridge_export_config",
    "songbridge_import_config_preview",
    "songbridge_import_config_apply",
]

# ------------------------------------------------------------------------------------ helpers


@contextmanager
def serve(wsgi_app: Any) -> Iterator[str]:
    server = make_server("127.0.0.1", 0, wsgi_app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def closed_url() -> str:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{sock.getsockname()[1]}"


class Caller:
    """Calls tools the way Claude does: JSON-RPC `tools/call` through the MCP server; records all output."""

    def __init__(self, client: mc.SongBridgeClient) -> None:
        self.server = McpServer(mt.build_registry(client))
        self.outputs: list[str] = []
        self._next = 0

    def rpc(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self._next += 1
        response = self.server.handle({"jsonrpc": "2.0", "id": self._next, "method": method, "params": params})
        assert isinstance(response, dict)
        self.outputs.append(json.dumps(response, ensure_ascii=False))
        return response

    def raw(self, name: str, **arguments: Any) -> dict[str, Any]:
        result = self.rpc("tools/call", {"name": name, "arguments": arguments})["result"]
        assert isinstance(result, dict)
        return result

    def call(self, name: str, **arguments: Any) -> tuple[str, dict[str, Any]]:
        result = self.raw(name, **arguments)
        assert result["isError"] is False, result["content"][0]["text"]
        return result["content"][0]["text"], result.get("structuredContent") or {}

    def error(self, name: str, **arguments: Any) -> str:
        result = self.raw(name, **arguments)
        assert result["isError"] is True, result
        return str(result["content"][0]["text"])


@pytest.fixture(autouse=True)
def isolated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(mc.ENV_URL, raising=False)
    monkeypatch.setattr(mc, "DEFAULT_URL", closed_url())


@pytest.fixture
def songbridge_url(data_dir: Path) -> Iterator[str]:
    with serve(app_module.app) as url:
        yield url


@pytest.fixture
def client(songbridge_url: str, data_dir: Path) -> mc.SongBridgeClient:
    return mc.SongBridgeClient(songbridge_url, data_dir=data_dir)


@pytest.fixture
def caller(client: mc.SongBridgeClient) -> Caller:
    return Caller(client)


def export_style(client: mc.SongBridgeClient) -> dict[str, Any]:
    style = client.export_settings()["style"]
    assert isinstance(style, dict)
    return style


# ------------------------------------------------------------------------------- the registry


def test_exactly_the_ten_tools_with_prefix() -> None:
    registry = mt.build_registry(mc.SongBridgeClient(closed_url()))
    names = [t.name for t in registry.tools()]
    assert names == EXPECTED_TOOLS
    for tool in registry.tools():
        assert tool.input_schema["type"] == "object"
        assert len(tool.description) > 80, tool.name


def test_no_tool_deletes_or_writes_the_library() -> None:
    registry = mt.build_registry(mc.SongBridgeClient(closed_url()))
    for tool in registry.tools():
        lowered = tool.name.lower()
        for word in ("delete", "remove", "write_library", "loesch", "lösch", "live", "trigger"):
            assert word not in lowered, tool.name


def test_descriptions_explain_paths_null_undo_and_confirmation() -> None:
    registry = mt.build_registry(mc.SongBridgeClient(closed_url()))
    desc = {t.name: t.description for t in registry.tools()}
    assert "format.title.bold" in desc["songbridge_update_settings"]
    assert "wie Liedtext" in desc["songbridge_update_settings"]
    assert "rückgängig" in desc["songbridge_update_settings"]
    assert "protokolliert" in desc["songbridge_update_settings"]
    assert "format.title.bold" in desc["songbridge_get_settings"]
    assert "ausdrücklich" in desc["songbridge_import_config_apply"]
    assert "songbridge_import_config_preview" in desc["songbridge_import_config_apply"]
    assert "NICHTS" in desc["songbridge_import_config_preview"]


def test_not_running_is_a_readable_error_for_every_tool() -> None:
    caller = Caller(mc.SongBridgeClient(closed_url()))
    args: dict[str, dict[str, Any]] = {
        "songbridge_update_settings": {"changes": [{"path": "format.title.bold", "value": True}]},
        "songbridge_search_songs": {"query": "x"},
        "songbridge_get_song": {"song_id": "x.sng"},
        "songbridge_import_config_preview": {"file_path": "/gibt/es/nicht.json"},
        "songbridge_import_config_apply": {"file_path": "/gibt/es/nicht.json", "current_rev": "r"},
    }
    for name in EXPECTED_TOOLS:
        text = caller.error(name, **args.get(name, {}))
        if name.startswith("songbridge_import"):
            assert "gibt es nicht" in text
        else:
            assert text == mc.MSG_NOT_RUNNING, name


# ---------------------------------------------------------------- Titelfolie fett (Flow E)


def test_titelfolie_fett_update_preview_and_undo(caller: Caller, client: mc.SongBridgeClient) -> None:
    assert export_style(client)["title"]["bold"] is None
    text, data = caller.call("songbridge_get_settings", section="format")
    assert "format.title.bold = wie Liedtext (an (true))" in text
    assert all(f["path"].startswith("format.") for f in data["fields"])

    # Liedtext ist standardmäßig fett – erst nicht fett stellen, damit „Titel fett“ etwas ändert.
    caller.call("songbridge_update_settings", changes=[{"path": "format.main.bold", "value": False}])
    text, data = caller.call("songbridge_update_settings", changes=[{"path": "format.title.bold", "value": True}],
                             summary="Titelfolie fett")
    change_id = data["change"]["id"]
    assert change_id in text
    assert "Titelfolie: Fett (format.title.bold): wie Liedtext (aus (false)) → an (true)" in text
    assert export_style(client)["title"]["bold"] is True

    text, data = caller.call("songbridge_preview_song")
    assert data["sample"] is True and data["titleStyle"]["bold"] is True
    assert data["mainStyle"]["bold"] is False
    assert "Titelfolie: " in text and "Beispieltitel" in text
    title_line = next(line for line in text.splitlines() if line.startswith("Titelfolie:"))
    assert "fett" in title_line and "nicht fett" not in title_line

    text, data = caller.call("songbridge_undo_change")
    assert change_id in text
    assert "an (true) → wie Liedtext" in text
    assert export_style(client)["title"]["bold"] is None
    assert data["change"]["undo_of"] == change_id

    text, _ = caller.call("songbridge_list_changes")
    assert "rückgängig gemacht" in text and "Claude" in text


def test_undo_without_id_skips_undone_and_undo_entries(caller: Caller, client: mc.SongBridgeClient) -> None:
    _, first = caller.call("songbridge_update_settings", changes=[{"path": "format.title_size", "value": 100}])
    _, second = caller.call("songbridge_update_settings", changes=[{"path": "format.title.italic", "value": True}])
    _, undo1 = caller.call("songbridge_undo_change")
    assert undo1["change"]["undo_of"] == second["change"]["id"]
    _, undo2 = caller.call("songbridge_undo_change")  # not the undo entry, not the undone one
    assert undo2["change"]["undo_of"] == first["change"]["id"]
    assert export_style(client)["title_size"] == 130
    assert caller.error("songbridge_undo_change") == mt.MSG_NOTHING_TO_UNDO


def test_several_fields_are_one_change(caller: Caller) -> None:
    text, data = caller.call("songbridge_update_settings", changes=[
        {"path": "format.title.italic", "value": True}, {"path": "format.title.color", "value": "#ffff00"}])
    assert len(data["change"]["changes"]) == 2
    assert "„#ffff00“" in text and text.count(data["change"]["id"]) >= 1


def test_invalid_value_saves_nothing(caller: Caller, client: mc.SongBridgeClient) -> None:
    text = caller.error("songbridge_update_settings", changes=[{"path": "format.title_size", "value": 900}])
    assert "300" in text and "Nichts gespeichert" in text
    assert export_style(client)["title_size"] == 130
    text = caller.error("songbridge_update_settings", changes=[{"path": "format.title.blinkend", "value": True}])
    assert "Unbekanntes Feld" in text
    text = caller.error("songbridge_update_settings", changes=[{"path": "general.ct_url", "value": "https://x"}])
    assert "nur lesbar" in text
    assert "mindestens 1" in caller.error("songbridge_update_settings", changes=[])
    assert client.list_changes()["changes"] == []


def test_undo_conflict_needs_force(caller: Caller, client: mc.SongBridgeClient) -> None:
    _, data = caller.call("songbridge_update_settings", changes=[{"path": "format.title.bold", "value": True}])
    client.update_fields([{"path": "format.title.bold", "value": False}])
    text = caller.error("songbridge_undo_change", change_id=data["change"]["id"])
    assert "Seitdem erneut geändert" in text
    caller.call("songbridge_undo_change", change_id=data["change"]["id"], force=True)
    assert export_style(client)["title"]["bold"] is None
    assert "c-gibt-es-nicht" in caller.error("songbridge_undo_change", change_id="c-gibt-es-nicht")


def test_list_changes_empty(caller: Caller) -> None:
    text, data = caller.call("songbridge_list_changes", limit=5)
    assert text == mt.MSG_NO_CHANGES and data["changes"] == []
    assert "höchstens 50" in caller.error("songbridge_list_changes", limit=51)


# ------------------------------------------------------------------------------------ secrets


def test_secrets_never_in_any_tool_output(caller: Caller, data_dir: Path, songs_dir: Path) -> None:
    password, token = "GeheimesPasswort-123", "TokenGeheim-xyz-789"
    app_settings.save_app_settings(ct_url="https://gemeinde.church.tools", ct_user="anna", ct_token=token)
    credentials.save_password("https://gemeinde.church.tools", "anna", password)
    home = data_dir.parent / "home"
    (home / "Downloads").mkdir()

    text, data = caller.call("songbridge_get_settings")
    assert "Passwort gespeichert: ja" in text and "Login-Token gespeichert: ja" in text
    assert data["passwordSaved"] is True and data["tokenSaved"] is True
    caller.call("songbridge_get_settings", section="general")
    caller.call("songbridge_update_settings", changes=[{"path": "general.auto_update", "value": False}])
    caller.call("songbridge_list_changes")
    caller.call("songbridge_undo_change")
    caller.call("songbridge_search_songs", query="Licht")
    caller.call("songbridge_get_song", song_id="einsprachig.sng")
    caller.call("songbridge_preview_song", song_id="einsprachig.sng")
    _, exported = caller.call("songbridge_export_config")
    exported_path = Path(exported["path"])
    assert password not in exported_path.read_text(encoding="utf-8")
    assert token not in exported_path.read_text(encoding="utf-8")
    _, preview = caller.call("songbridge_import_config_preview", file_path=str(exported_path))
    caller.call("songbridge_import_config_apply", file_path=str(exported_path), current_rev=preview["currentRev"])
    caller.rpc("tools/list", {})
    everything = "\n".join(caller.outputs)
    assert password not in everything and token not in everything
    assert "ct_token" not in everything


# ------------------------------------------------------------------------------------- songs


def test_search_songs_matches_and_suggests(caller: Caller, songs_dir: Path) -> None:
    text, data = caller.call("songbridge_search_songs", query="LICHT")
    titles = {s["title"] for s in data["songs"]}
    assert titles == {"Morgenlicht über dem Feld", "Brücke aus Licht"}
    assert "song_id: einsprachig.sng" in text
    _, data = caller.call("songbridge_search_songs", query="jürgen")  # author, casefold
    assert [s["title"] for s in data["songs"]] == ["Größer als die Nacht"]
    _, data = caller.call("songbridge_search_songs", query="licht", limit=1)
    assert len(data["songs"]) == 1 and data["total"] == 2

    text, data = caller.call("songbridge_search_songs", query="Brüke aus Lcht")
    assert data["songs"] == []
    assert [s["title"] for s in data["suggestions"]] == ["Brücke aus Licht"]
    assert text.startswith("Kein Lied zu „Brüke aus Lcht“. Ähnlich: Brücke aus Licht.")

    text, data = caller.call("songbridge_search_songs", query="qqqqqqqq")
    assert data["suggestions"] == [] and "nichts Ähnliches" in text


def test_search_empty_library(caller: Caller) -> None:
    text, _ = caller.call("songbridge_search_songs", query="Way Maker")
    assert text == mt.MSG_EMPTY_LIBRARY


def test_get_song_and_preview(caller: Caller, songs_dir: Path) -> None:
    text, data = caller.call("songbridge_get_song", song_id="einsprachig.sng")
    assert data["title"] == "Morgenlicht über dem Feld"
    assert "Autor: Testautor A" in text and "[" in text
    assert caller.error("songbridge_get_song", song_id="gibt-es-nicht.sng") == "Lied nicht gefunden"

    text, data = caller.call("songbridge_preview_song", song_id="einsprachig.sng")
    assert data["sample"] is False and data["titleSlide"] is True
    assert "Titel: Morgenlicht über dem Feld" in text
    assert "Liedtext: Helvetica, 85 pt, fett" in text
    assert len(data["groups"]) > 1
    _, only = caller.call("songbridge_preview_song", song_id="einsprachig.sng", only_title_slide=True)
    assert [g["title"] for g in only["groups"]] == [True]


def test_preview_with_sample_title_and_disabled_title_slide(caller: Caller) -> None:
    text, data = caller.call("songbridge_preview_song", title="Way Maker", only_title_slide=True)
    assert data["title"] == "Way Maker" and data["sample"] is True
    assert "Titel: Way Maker" in text
    caller.call("songbridge_update_settings", changes=[{"path": "format.title_slide", "value": False}])
    text, data = caller.call("songbridge_preview_song")
    assert data["titleSlide"] is False and "keine" in text


def test_preview_api_sample_title_keeps_old_behaviour(client: mc.SongBridgeClient) -> None:
    with pytest.raises(mc.SongBridgeError) as info:
        client.send_json("POST", "/api/export/preview", {})
    assert info.value.status == 400  # unchanged: no id → invalid song id
    data = client.send_json("POST", "/api/export/preview", {"title": "  Way   Maker "})
    assert data["title"] == "Way Maker" and data["sample"] is True and data["titleStyle"]


# --------------------------------------------------------------------------- export / import


def test_export_goes_to_downloads(caller: Caller, data_dir: Path) -> None:
    downloads = data_dir.parent / "home" / "Downloads"
    downloads.mkdir()
    text, data = caller.call("songbridge_export_config")
    path = Path(data["path"])
    assert path.parent == downloads and path.is_file()
    assert str(path) in text
    assert json.loads(path.read_text(encoding="utf-8"))["kind"]
    _, again = caller.call("songbridge_export_config")
    assert Path(again["path"]) != path and Path(again["path"]).parent == downloads
    assert not list(downloads.glob("*.part"))


def test_export_without_downloads_goes_to_data_dir(caller: Caller, data_dir: Path) -> None:
    _, data = caller.call("songbridge_export_config")
    path = Path(data["path"])
    assert path.parent == data_dir / "exports" and path.is_file()


def test_import_is_two_steps(caller: Caller, client: mc.SongBridgeClient, data_dir: Path) -> None:
    _, exported = caller.call("songbridge_export_config")
    path = Path(exported["path"])
    bundle = json.loads(path.read_text(encoding="utf-8"))
    bundle["sections"]["format"]["title_size"] = 99
    bundle["sections"]["format"]["title"]["bold"] = True
    path.write_text(json.dumps(bundle), encoding="utf-8")

    text, preview = caller.call("songbridge_import_config_preview", file_path=str(path))
    assert "NOCH NICHTS" in text and preview["currentRev"] in text
    assert "130 → 99" in text
    assert export_style(client)["title_size"] == 130  # preview writes nothing

    text = caller.error("songbridge_import_config_apply", file_path=str(path))  # current_rev required
    assert "current_rev" in text
    assert "erneut prüfen" in caller.error("songbridge_import_config_apply", file_path=str(path),
                                           current_rev="veraltet")
    assert export_style(client)["title_size"] == 130

    text, result = caller.call("songbridge_import_config_apply", file_path=str(path), sections=["format"],
                               current_rev=preview["currentRev"])
    assert result["sections"] == ["format"] and result["backup"]
    assert "gesichert" in text
    style = export_style(client)
    assert style["title_size"] == 99 and style["title"]["bold"] is True


def test_import_file_checks(caller: Caller, data_dir: Path) -> None:
    assert "gibt es nicht" in caller.error("songbridge_import_config_preview", file_path=str(data_dir / "x.json"))
    other = data_dir / "notiz.txt"
    other.write_text("{}", encoding="utf-8")
    assert ".json" in caller.error("songbridge_import_config_preview", file_path=str(other))
    assert "keine Datei" in caller.error("songbridge_import_config_preview", file_path=str(data_dir))
    big = data_dir / "gross.json"
    big.write_bytes(b" " * (5 * 1024 * 1024 + 1))
    assert "5 MB" in caller.error("songbridge_import_config_preview", file_path=str(big))
    foreign = data_dir / "fremd.json"
    foreign.write_text('{"hallo": 1}', encoding="utf-8")
    assert caller.error("songbridge_import_config_preview", file_path=str(foreign))  # API's text
    home_file = data_dir.parent / "home" / "s.json"
    home_file.write_text('{"hallo": 1}', encoding="utf-8")
    caller.error("songbridge_import_config_preview", file_path="~/s.json")  # found (foreign), not “missing”
    assert "gibt es nicht" not in caller.error("songbridge_import_config_preview", file_path="~/s.json")
