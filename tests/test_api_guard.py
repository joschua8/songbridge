"""Host-/Origin-Prüfung der lokalen API (T17, architecture.md 4.4, Entscheidung E6)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from flask.testing import FlaskClient

from songbridge import app as app_module

PORT = 5005


@pytest.fixture
def port(monkeypatch: pytest.MonkeyPatch) -> Iterator[int]:
    """Wie nach main(): die App kennt ihren Port."""
    monkeypatch.setitem(app_module.app.config, "SONGBRIDGE_PORT", PORT)
    yield PORT


def _get(client: FlaskClient, host: str, **headers: str):
    return client.get("/api/export/settings", headers={"Host": host, **headers})


def _put(client: FlaskClient, host: str = f"127.0.0.1:{PORT}", **headers: str):
    body = client.get("/api/export/settings", headers={"Host": host}).get_json()["style"]
    return client.put("/api/export/settings", json=body, headers={"Host": host, **headers})


# ------------------------------------------------------------------------------- Host


@pytest.mark.parametrize("host", [f"127.0.0.1:{PORT}", f"localhost:{PORT}", f"[::1]:{PORT}",
                                  f"LOCALHOST:{PORT}"])
def test_local_host_ok(client: FlaskClient, port: int, host: str) -> None:
    assert _get(client, host).status_code == 200


@pytest.mark.parametrize("host", ["evil.example:5005", "evil.example", "127.0.0.1.evil.example:5005",
                                  "192.168.0.5:5005", "127.0.0.1:5006", "localhost", "127.0.0.1",
                                  "[::1]", "[::1]x", "", "localhost:5005@evil.example"])
def test_foreign_host_rejected(client: FlaskClient, port: int, host: str) -> None:
    resp = _get(client, host)
    assert resp.status_code == 403
    assert "127.0.0.1" in resp.get_json()["error"]


def test_foreign_host_rejected_for_page_and_writes(client: FlaskClient, port: int) -> None:
    assert client.get("/", headers={"Host": "evil.example:5005"}).status_code == 403
    resp = client.post("/api/ct/logout", headers={"Host": "evil.example:5005"})
    assert resp.status_code == 403


def test_without_configured_port_any_loopback_port_ok(client: FlaskClient) -> None:
    """Flask-Testclient (Host „localhost“) und eingebettete Nutzung ohne main()."""
    assert app_module.app.config["SONGBRIDGE_PORT"] is None
    for host in ("localhost", "127.0.0.1", "[::1]", "localhost:1234", "127.0.0.1:80"):
        assert _get(client, host).status_code == 200, host
    assert client.get("/api/export/settings").status_code == 200  # Standard-Host des Testclients
    assert _get(client, "evil.example").status_code == 403
    assert _get(client, "localhost:abc").status_code == 403


# ----------------------------------------------------------------------------- Origin


@pytest.mark.parametrize("origin", [f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}",
                                    f"http://[::1]:{PORT}"])
def test_own_origin_ok(client: FlaskClient, port: int, origin: str) -> None:
    assert _put(client, Origin=origin).status_code == 200


def test_without_origin_ok(client: FlaskClient, port: int) -> None:
    """CLI- und MCP-Clients senden keinen Origin."""
    assert _put(client).status_code == 200


@pytest.mark.parametrize("origin", ["http://evil.example", "https://evil.example:5005", "null",
                                    f"https://127.0.0.1:{PORT}", "http://127.0.0.1:5006",
                                    "http://127.0.0.1", f"http://127.0.0.1.evil.example:{PORT}"])
def test_foreign_origin_rejected(client: FlaskClient, port: int, origin: str) -> None:
    resp = _put(client, Origin=origin)
    assert resp.status_code == 403
    assert "fremden Webseite" in resp.get_json()["error"]


@pytest.mark.parametrize("method", ["post", "put", "delete", "patch"])
def test_foreign_origin_rejected_for_all_writes(client: FlaskClient, port: int, method: str) -> None:
    resp = getattr(client, method)("/api/ct/logout",
                                   headers={"Host": f"127.0.0.1:{PORT}", "Origin": "http://evil.example"})
    assert resp.status_code == 403


def test_csrf_form_post_rejected(client: FlaskClient, port: int) -> None:
    """Ein Formular einer fremden Seite erreicht z. B. das Abmelden bei ChurchTools nicht."""
    resp = client.post("/api/ct/logout", data={"x": "1"},
                       headers={"Host": f"127.0.0.1:{PORT}", "Origin": "http://evil.example"})
    assert resp.status_code == 403


def test_foreign_referer_rejected_without_origin(client: FlaskClient, port: int) -> None:
    assert _put(client, Referer="http://evil.example/page").status_code == 403
    assert _put(client, Referer=f"http://localhost:{PORT}/").status_code == 200


def test_get_with_foreign_origin_ok(client: FlaskClient, port: int) -> None:
    """Lesende Anfragen prüfen nur den Host; der Browser gibt die Antwort ohne CORS nicht frei."""
    assert _get(client, f"127.0.0.1:{PORT}", Origin="http://evil.example").status_code == 200
    resp = client.head("/api/export/settings",
                       headers={"Host": f"127.0.0.1:{PORT}", "Origin": "http://evil.example"})
    assert resp.status_code == 200


def test_main_sets_port(monkeypatch: pytest.MonkeyPatch) -> None:
    """main() übernimmt --port für die Prüfung."""
    calls: dict[str, object] = {}
    monkeypatch.setitem(app_module.app.config, "SONGBRIDGE_PORT", None)
    monkeypatch.setattr(app_module.sys, "argv", ["songbridge", "--no-browser", "--port", "5123"])
    monkeypatch.setattr(app_module, "_update_on_start", lambda args: None)
    monkeypatch.setattr(app_module, "_port_in_use", lambda port: False)
    monkeypatch.setattr(app_module.updater, "can_update", lambda: (False, ""))
    monkeypatch.setattr(app_module.app, "run", lambda **kw: calls.update(kw))
    app_module.main()
    assert calls["port"] == 5123
    assert app_module.app.config["SONGBRIDGE_PORT"] == 5123
