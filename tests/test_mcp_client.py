"""MCP HTTP client: URL discovery, identity check and German error texts (T28, AK-2.6).

The client runs against a real SongBridge (werkzeug server in a thread on a free port), against tiny
stand-in apps (wrong identity, old/new API version, recorded headers) and against closed ports.
"""

from __future__ import annotations

import json
import os
import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from flask import Flask, jsonify, request
from werkzeug.serving import make_server

from songbridge import app as app_module
from songbridge import change_log, config_bundle, updater
from songbridge.mcp import ToolError
from songbridge.mcp import client as mc
from songbridge.propresenter import export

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


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def closed_url() -> str:
    return f"http://127.0.0.1:{free_port()}"


def write_runtime(data_dir: Path, port: int, pid: int | None, started: datetime | None = None) -> None:
    started = started or datetime.now().astimezone() - timedelta(hours=1)
    (data_dir / "runtime.json").write_text(json.dumps({
        "port": port, "pid": pid, "version": "dev", "apiVersion": 1, "started": started.isoformat(),
    }), encoding="utf-8")


def dead_pid() -> int:
    pid = 4_000_000
    while mc.pid_alive(pid):
        pid += 1
    return pid


def port_of(url: str) -> int:
    return int(url.rsplit(":", 1)[1])


@pytest.fixture(autouse=True)
def isolated(monkeypatch: pytest.MonkeyPatch) -> None:
    """No SONGBRIDGE_URL from outside; the default port 5005 is a closed port in every test."""
    monkeypatch.delenv(mc.ENV_URL, raising=False)
    monkeypatch.setattr(mc, "DEFAULT_URL", closed_url())


@pytest.fixture
def songbridge_url(data_dir: Path) -> Iterator[str]:
    """The real SongBridge app on a free port, working in the test's data folder."""
    with serve(app_module.app) as url:
        yield url


def fake_app(config: dict[str, Any] | None, seen: list[dict[str, str]] | None = None) -> Flask:
    fake = Flask("fake")

    @fake.get("/api/config")
    def cfg() -> Any:
        if seen is not None:
            seen.append(dict(request.headers))
        return jsonify(config) if config is not None else ("<html>hallo</html>", 200)

    @fake.get("/api/update")
    def upd() -> Any:
        return jsonify({"installing": False})

    @fake.route("/api/echo", methods=["GET", "POST", "PATCH"])
    def echo() -> Any:
        if seen is not None:
            seen.append(dict(request.headers))
        return jsonify({"ok": True})

    @fake.get("/api/boom")
    def boom() -> Any:
        return jsonify({"error": "Kaputt."}), 500

    @fake.get("/api/boom-html")
    def boom_html() -> Any:
        return "<html>Internal</html>", 502

    @fake.get("/api/list")
    def as_list() -> Any:
        return jsonify([1, 2])

    return fake


GOOD_CONFIG = {"app": "SongBridge", "apiVersion": 1, "version": "dev", "songsDir": "/x", "defaultUrl": "u"}


# ---------------------------------------------------------------------------------- discovery


def test_not_running_text_on_closed_port() -> None:
    client = mc.SongBridgeClient(closed_url())
    with pytest.raises(mc.SongBridgeError) as info:
        client.settings_schema()
    assert info.value.kind == "not_running"
    assert str(info.value) == ("SongBridge ist nicht gestartet. Bitte SongBridge öffnen und es dann erneut "
                               "versuchen.")
    assert isinstance(info.value, ToolError)  # tool handlers can let it propagate


def test_not_running_without_any_runtime_file(data_dir: Path) -> None:
    with pytest.raises(mc.SongBridgeError) as info:
        mc.SongBridgeClient().discover()
    assert info.value.kind == "not_running"


def test_env_url_wins(songbridge_url: str, data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_runtime(data_dir, free_port(), os.getpid())
    monkeypatch.setenv(mc.ENV_URL, songbridge_url + "/")
    assert mc.SongBridgeClient().discover() == songbridge_url


def test_env_url_has_no_fallback(songbridge_url: str, data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_runtime(data_dir, port_of(songbridge_url), os.getpid())
    monkeypatch.setenv(mc.ENV_URL, closed_url())
    with pytest.raises(mc.SongBridgeError) as info:
        mc.SongBridgeClient().discover()
    assert info.value.kind == "not_running"


def test_runtime_file_gives_the_port(songbridge_url: str, data_dir: Path) -> None:
    write_runtime(data_dir, port_of(songbridge_url), os.getpid())
    client = mc.SongBridgeClient()
    assert client.discover() == songbridge_url
    assert client.server_info["app"] == "SongBridge"


def test_runtime_file_without_pid_is_tried(songbridge_url: str, data_dir: Path) -> None:
    write_runtime(data_dir, port_of(songbridge_url), None)
    assert mc.SongBridgeClient().discover() == songbridge_url


def test_stale_runtime_file_dead_pid_falls_through_to_default(songbridge_url: str, data_dir: Path,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    other = fake_app({"app": "Other"})
    with serve(other) as other_url:  # the stale port is now used by another program
        write_runtime(data_dir, port_of(other_url), dead_pid())
        monkeypatch.setattr(mc, "DEFAULT_URL", songbridge_url)
        assert mc.SongBridgeClient().discover() == songbridge_url


def test_stale_runtime_file_refused_falls_through_to_default(songbridge_url: str, data_dir: Path,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    write_runtime(data_dir, free_port(), os.getpid())  # process alive (pid reused), port closed
    monkeypatch.setattr(mc, "DEFAULT_URL", songbridge_url)
    assert mc.SongBridgeClient().discover() == songbridge_url


def test_stale_runtime_file_and_nothing_running(data_dir: Path) -> None:
    write_runtime(data_dir, free_port(), dead_pid(), started=datetime.now().astimezone())
    with pytest.raises(mc.SongBridgeError) as info:
        mc.SongBridgeClient().discover()
    assert info.value.kind == "not_running"


def test_fresh_runtime_file_without_answer_means_starting(data_dir: Path) -> None:
    write_runtime(data_dir, free_port(), os.getpid(), started=datetime.now().astimezone() - timedelta(seconds=5))
    with pytest.raises(mc.SongBridgeError) as info:
        mc.SongBridgeClient().discover()
    assert info.value.kind == "starting"
    assert str(info.value) == ("SongBridge startet gerade (oder installiert ein Update). Bitte in einer Minute "
                               "erneut versuchen.")


def test_old_runtime_file_without_answer_means_not_running(data_dir: Path) -> None:
    write_runtime(data_dir, free_port(), os.getpid(), started=datetime.now().astimezone() - timedelta(minutes=5))
    with pytest.raises(mc.SongBridgeError) as info:
        mc.SongBridgeClient().discover()
    assert info.value.kind == "not_running"


def test_update_installing_means_starting(songbridge_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(updater.updater, "installing", True)
    with pytest.raises(mc.SongBridgeError) as info:
        mc.SongBridgeClient(songbridge_url).discover()
    assert info.value.kind == "starting"


@pytest.mark.parametrize("raw", ["", "{kaputt", "[]", '{"port": "5005"}', '{"port": 0}', '{"port": true}'])
def test_unreadable_runtime_file_is_ignored(data_dir: Path, raw: str) -> None:
    (data_dir / "runtime.json").write_text(raw, encoding="utf-8")
    assert mc.read_runtime(data_dir) is None


def test_read_runtime_fields(data_dir: Path) -> None:
    app_module.write_runtime_file(5077)
    info = mc.read_runtime(data_dir)
    assert info is not None
    assert (info.port, info.pid, info.api_version) == (5077, os.getpid(), app_module.API_VERSION)
    assert info.url == "http://127.0.0.1:5077"
    assert info.started is not None and info.started.tzinfo is not None


def test_pid_alive() -> None:
    assert mc.pid_alive(os.getpid())
    assert not mc.pid_alive(0)
    assert not mc.pid_alive(dead_pid())


# ---------------------------------------------------------------------------------- identity


@pytest.mark.parametrize(("config", "kind"), [
    ({"app": "Jellyfin", "apiVersion": 1}, "wrong_app"),
    ({"something": "else"}, "wrong_app"),
    (None, "wrong_app"),  # HTML instead of JSON
    ({"defaultUrl": "u", "songsDir": "/x", "version": "2026.01.01.1"}, "update_songbridge"),  # before apiVersion
    ({"app": "SongBridge"}, "update_songbridge"),
    ({"app": "SongBridge", "apiVersion": 0}, "update_songbridge"),
    ({"app": "SongBridge", "apiVersion": 99}, "restart_claude"),
])
def test_identity_check(config: dict[str, Any] | None, kind: str) -> None:
    with serve(fake_app(config)) as url:
        with pytest.raises(mc.SongBridgeError) as info:
            mc.SongBridgeClient(url).discover()
    assert info.value.kind == kind
    if kind == "restart_claude":
        assert str(info.value) == "SongBridge wurde aktualisiert – bitte Claude neu starten."
    if kind == "wrong_app":
        assert url in str(info.value) and "nicht SongBridge" in str(info.value)


def test_wrong_app_on_default_port(monkeypatch: pytest.MonkeyPatch) -> None:
    with serve(fake_app({"app": "Other"})) as url:
        monkeypatch.setattr(mc, "DEFAULT_URL", url)
        with pytest.raises(mc.SongBridgeError) as info:
            mc.SongBridgeClient().discover()
    assert info.value.kind == "wrong_app"


def test_identity_is_rechecked_after_ttl(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[dict[str, str]] = []
    now = [1000.0]
    with serve(fake_app(GOOD_CONFIG, seen)) as url:
        client = mc.SongBridgeClient(url, clock=lambda: now[0])
        client.get_json("/api/echo")
        client.get_json("/api/echo")
        assert len(seen) == 3  # one identity check, two requests
        now[0] += mc.IDENTITY_TTL + 1
        client.get_json("/api/echo")
        assert len(seen) == 5


# ---------------------------------------------------------------------------------- headers


def test_client_header_and_no_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[dict[str, str]] = []
    # Proxies from the environment must be ignored (loopback only).
    monkeypatch.setenv("HTTP_PROXY", closed_url())
    monkeypatch.setenv("http_proxy", closed_url())
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    with serve(fake_app(GOOD_CONFIG, seen)) as url:
        client = mc.SongBridgeClient(url)
        client.send_json("PATCH", "/api/echo", {"a": 1})
        client.send_json("POST", "/api/echo")
    assert len(seen) == 3
    for headers in seen:
        assert headers["X-Songbridge-Client"] == f"mcp/{mc.CLIENT_VERSION}"
        assert "Origin" not in headers and "Referer" not in headers
        assert headers["Host"] == url.removeprefix("http://")


def test_writes_are_marked_as_mcp(songbridge_url: str) -> None:
    client = mc.SongBridgeClient(songbridge_url)
    result = client.update_fields([{"path": "format.title.bold", "value": True}], summary="Titel fett")
    assert result["change"]["source"] == "mcp"
    assert result["change"]["changes"] == [{"path": "format.title.bold", "before": None, "after": True}]
    assert export.load_style().title.bold is True
    assert client.mcp_info()["changeCount"] == 1
    assert client.mcp_info()["lastSeen"]


# --------------------------------------------------------------------------- API error texts


def test_invalid_value_passes_german_text_and_errors(songbridge_url: str) -> None:
    client = mc.SongBridgeClient(songbridge_url)
    with pytest.raises(mc.SongBridgeError) as info:
        client.update_fields([{"path": "format.title_size", "value": 900},
                              {"path": "format.title.blink", "value": True}])
    exc = info.value
    assert (exc.kind, exc.status) == ("api", 400)
    assert "Nichts gespeichert." in str(exc)
    assert [e["path"] for e in exc.errors] == ["format.title_size", "format.title.blink"]
    assert all(e["message"] in str(exc) for e in exc.errors)
    assert "\n- " not in str(exc)  # field errors are already part of the text, not repeated
    assert change_log.read().entries == []


def test_stale_base_rev_is_conflict(songbridge_url: str) -> None:
    client = mc.SongBridgeClient(songbridge_url)
    with pytest.raises(mc.SongBridgeError) as info:
        client.update_fields([{"path": "format.title.bold", "value": True}], base_rev="veraltet")
    assert info.value.conflict and info.value.status == 409
    assert "inzwischen geändert" in str(info.value)
    assert info.value.data["rev"]


def test_list_and_undo_changes(songbridge_url: str) -> None:
    client = mc.SongBridgeClient(songbridge_url)
    change = client.update_fields([{"path": "format.title.bold", "value": True}])["change"]
    listed = client.list_changes(limit=5, source="mcp")
    assert [c["id"] for c in listed["changes"]] == [change["id"]]
    assert listed["corrupt"] is False
    undo = client.undo_change(change["id"])["change"]
    assert undo["undo_of"] == change["id"]
    assert client.list_changes()["changes"][1]["undone"] is True
    assert export.load_style().title.bold is None


def test_undo_conflict_and_force(songbridge_url: str) -> None:
    client = mc.SongBridgeClient(songbridge_url)
    change = client.update_fields([{"path": "format.title.bold", "value": True}])["change"]
    client.update_fields([{"path": "format.title.bold", "value": False}])
    with pytest.raises(mc.SongBridgeError) as info:
        client.undo_change(change["id"])
    assert info.value.conflict
    assert info.value.data["paths"] == ["format.title.bold"]
    assert "Seitdem erneut geändert" in str(info.value)
    client.undo_change(change["id"], force=True)
    assert export.load_style().title.bold is None


def test_undo_unknown_change_is_not_found(songbridge_url: str) -> None:
    with pytest.raises(mc.SongBridgeError) as info:
        mc.SongBridgeClient(songbridge_url).undo_change("c-gibt-es-nicht")
    assert (info.value.kind, info.value.status) == ("not_found", 404)
    assert "c-gibt-es-nicht" in str(info.value)


def test_settings_schema(songbridge_url: str) -> None:
    client = mc.SongBridgeClient(songbridge_url)
    schema = client.settings_schema("format")
    assert schema["passwordSaved"] is False
    assert schema["fields"] and all(f["path"].startswith("format.") for f in schema["fields"])
    with pytest.raises(mc.SongBridgeError) as info:
        client.settings_schema("geheim")
    assert info.value.kind == "api" and "geheim" in str(info.value)


def test_songs_and_preview(songbridge_url: str, songs_dir: Path) -> None:
    client = mc.SongBridgeClient(songbridge_url)
    songs = client.list_songs()["songs"]
    assert songs
    first = songs[0]
    song = client.get_song(first["id"])
    assert song["title"] == first["title"] and "sections" in song
    preview = client.export_preview(first["id"])
    assert "groups" in preview and "titleStyle" in preview
    assert client.export_settings()["style"]
    with pytest.raises(mc.SongBridgeError) as info:
        client.get_song("Gibt es nicht.sng")
    assert info.value.kind == "not_found" and str(info.value) == "Lied nicht gefunden"


def test_html_error_page_text_is_used(songbridge_url: str) -> None:
    with pytest.raises(mc.SongBridgeError) as info:
        mc.SongBridgeClient(songbridge_url).get_song("../ausserhalb.txt")  # abort(400, …) → HTML page
    assert (info.value.kind, str(info.value)) == ("api", "Ungültige Lied-ID")


def test_unknown_endpoint_means_old_songbridge(songbridge_url: str) -> None:
    with pytest.raises(mc.SongBridgeError) as info:
        mc.SongBridgeClient(songbridge_url).get_json("/api/gibt-es-nicht")
    assert info.value.kind == "not_found"
    assert str(info.value) == mc.MSG_NOT_SUPPORTED


def test_server_errors_and_bad_answers() -> None:
    with serve(fake_app(GOOD_CONFIG)) as url:
        client = mc.SongBridgeClient(url)
        with pytest.raises(mc.SongBridgeError) as info:
            client.get_json("/api/boom")
        assert (info.value.kind, info.value.status, str(info.value)) == ("server", 500, "Kaputt.")
        with pytest.raises(mc.SongBridgeError) as info:
            client.get_json("/api/boom-html")
        assert info.value.kind == "server" and "HTTP 502" in str(info.value)
        with pytest.raises(mc.SongBridgeError) as info:
            client.get_json("/api/list")
        assert info.value.kind == "bad_response"


# ------------------------------------------------------------------------------ config bundle


def test_bundle_export_preview_apply(songbridge_url: str) -> None:
    client = mc.SongBridgeClient(songbridge_url)
    exported = client.export_bundle()
    assert exported.filename.endswith(".json")
    assert exported.summary["filename"] == exported.filename
    bundle = json.loads(exported.content)
    bundle["sections"]["format"]["lines_per_slide"] = 4
    content = json.dumps(bundle).encode("utf-8")
    preview = client.preview_bundle(content)
    assert preview["currentRev"] and preview["sections"]
    result = client.apply_bundle(content, preview["currentRev"], sections=["format"])
    assert result["backup"]
    assert export.load_style().lines_per_slide == 4
    assert client.list_backups()["total"] == 1
    name = client.list_backups()["backups"][0]["name"]
    assert client.preview_backup(name)["backup"] == name


def test_bundle_apply_stale_is_conflict(songbridge_url: str) -> None:
    client = mc.SongBridgeClient(songbridge_url)
    content = client.export_bundle().content
    rev = client.preview_bundle(content)["currentRev"]
    client.update_fields([{"path": "format.title.bold", "value": True}])  # changed since the preview
    with pytest.raises(mc.SongBridgeError) as info:
        client.apply_bundle(content, rev)
    assert info.value.conflict
    assert "seit der Vorschau" in str(info.value)
    assert info.value.data["currentRev"] == config_bundle.current_rev()


def test_bundle_preview_rejects_foreign_file_with_details(songbridge_url: str) -> None:
    client = mc.SongBridgeClient(songbridge_url)
    bundle = json.loads(client.export_bundle().content)
    bundle["sections"]["format"]["lines_per_slide"] = 9000
    with pytest.raises(mc.SongBridgeError) as info:
        client.preview_bundle(json.dumps(bundle).encode("utf-8"))
    exc = info.value
    assert exc.kind == "api" and exc.data["code"] == "invalid"
    assert exc.errors and all(f"- {d}" in str(exc) for d in exc.errors if d not in exc.data["error"])
    with pytest.raises(mc.SongBridgeError) as info:
        client.preview_bundle(b"{kaputt")
    assert info.value.kind == "api" and info.value.data["code"] in ("unreadable", "foreign")


# -------------------------------------------------------------------- restarts and timeouts


def test_restart_on_other_port_is_found_again(data_dir: Path) -> None:
    client = mc.SongBridgeClient()
    with serve(app_module.app) as first:
        write_runtime(data_dir, port_of(first), os.getpid())
        assert client.config()["app"] == "SongBridge"
    with serve(app_module.app) as second:  # SongBridge restarted on another port
        write_runtime(data_dir, port_of(second), os.getpid())
        assert client.config()["app"] == "SongBridge"
        assert client.base_url() == second
    (data_dir / "runtime.json").unlink()
    with pytest.raises(mc.SongBridgeError) as info:  # stopped
        client.config()
    assert info.value.kind == "not_running"


def test_timeout_when_songbridge_does_not_answer() -> None:
    with socket.socket() as sock:  # accepts connections (backlog) but never answers
        sock.bind(("127.0.0.1", 0))
        sock.listen(4)
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        client = mc.SongBridgeClient(url, timeout=0.3, connect_timeout=0.3)
        with pytest.raises(mc.SongBridgeError) as info:
            client.config()
    assert info.value.kind == "timeout"
    assert "nicht rechtzeitig" in str(info.value)


def test_request_timeout_after_successful_identity() -> None:
    gate = threading.Event()
    slow = fake_app(GOOD_CONFIG)

    @slow.get("/api/slow")
    def slow_view() -> Any:
        gate.wait(5)
        return jsonify({})

    with serve(slow) as url:
        client = mc.SongBridgeClient(url, timeout=0.3)
        try:
            with pytest.raises(mc.SongBridgeError) as info:
                client.get_json("/api/slow")
        finally:
            gate.set()
    assert info.value.kind == "timeout"
