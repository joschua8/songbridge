"""Hintergrunddienst der Desktop-App: Zugangsschlüssel, CORS, Bereit-Zeile."""

from __future__ import annotations

import json
import subprocess
import sys
import urllib.error
import urllib.request

import pytest
from flask import Flask

from songbridge import desktop

TOKEN = "t" * 32


@pytest.fixture
def client():
    app = Flask(__name__)

    @app.get("/")
    def index():
        return "ui"

    @app.get("/api/config")
    def config():
        return {"ok": True}

    desktop.protect(app, TOKEN)
    return app.test_client()


def test_without_token_forbidden(client):
    assert client.get("/api/config").status_code == 403
    assert client.get("/api/config", headers={desktop.TOKEN_HEADER: "falsch"}).status_code == 403


def test_header_token(client):
    resp = client.get("/api/config", headers={desktop.TOKEN_HEADER: TOKEN, "Origin": desktop.APP_ORIGIN})
    assert resp.status_code == 200
    assert resp.headers["Access-Control-Allow-Origin"] == desktop.APP_ORIGIN


def test_foreign_origin_gets_no_cors(client):
    resp = client.get("/api/config", headers={desktop.TOKEN_HEADER: TOKEN, "Origin": "https://evil.example"})
    assert "Access-Control-Allow-Origin" not in resp.headers


def test_preflight_from_app(client):
    resp = client.options("/api/config", headers={"Origin": desktop.APP_ORIGIN})
    assert resp.status_code == 204
    assert desktop.TOKEN_HEADER in resp.headers["Access-Control-Allow-Headers"]


def test_dev_origin_only_with_env(client, monkeypatch):
    dev = "http://localhost:5173"
    assert client.options("/api/config", headers={"Origin": dev}).status_code == 403
    monkeypatch.setenv(desktop.DEV_ORIGIN_ENV, dev)
    assert client.options("/api/config", headers={"Origin": dev}).status_code == 204
    resp = client.get("/api/config", headers={desktop.TOKEN_HEADER: TOKEN, "Origin": dev})
    assert resp.headers["Access-Control-Allow-Origin"] == dev
    assert client.get("/api/config", headers={"Origin": dev}).status_code == 403


def test_no_cookie_or_query_login(client):
    assert client.get(f"/?token={TOKEN}").status_code == 403
    client.set_cookie("songbridge_token", TOKEN)
    assert client.get("/api/config").status_code == 403


def test_exposes_result_headers(client):
    resp = client.get("/api/config", headers={desktop.TOKEN_HEADER: TOKEN, "Origin": desktop.APP_ORIGIN})
    exposed = resp.headers["Access-Control-Expose-Headers"]
    for h in ("Content-Disposition", "X-Export-Failed", "X-Playlist-Notes", "X-Playlist-Items", "X-Report",
              "X-Missing-Fonts"):
        assert h in exposed


def test_busy_counts_running_requests(client):
    h = {desktop.TOKEN_HEADER: TOKEN}
    assert client.get(desktop.BUSY_PATH, headers=h).get_json() == {"busy": False, "active": 0}
    client.get("/api/config", headers=h)  # abgeschlossene Anfrage zählt nicht mehr
    assert client.get(desktop.BUSY_PATH, headers=h).get_json()["busy"] is False
    assert client.get(desktop.BUSY_PATH).status_code == 403


def test_server_announces_port_and_stops_with_stdin(tmp_path):
    env = {"SONGBRIDGE_DATA": str(tmp_path), "PATH": ""}
    proc = subprocess.Popen([sys.executable, "-m", "songbridge", "--desktop", "--port", "0", "--token", TOKEN,
                             "--watch-stdin"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
    try:
        line = proc.stdout.readline()
        assert line.startswith(desktop.READY_PREFIX), line
        port = json.loads(line[len(desktop.READY_PREFIX):])["port"]
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/config", headers={desktop.TOKEN_HEADER: TOKEN})
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert json.load(resp)["version"]
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/config", timeout=5)
        assert (tmp_path / "logs" / "backend.log").exists()
        proc.stdin.close()
        assert proc.wait(timeout=10) == 0
    finally:
        proc.kill()
