"""Meldungen des Dienstes: beide Sprachen vollständig, Fehler mit Schlüssel und übersetztem Text."""

from __future__ import annotations

import re
import string
from pathlib import Path

import pytest

from songbridge import i18n
from songbridge.churchtools import ChurchToolsError

ROOT = Path(__file__).resolve().parents[1] / "songbridge"


def _fields(text: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(text) if f}


@pytest.fixture(autouse=True)
def _german():
    yield
    i18n.set_language("de")


def test_same_keys_and_placeholders():
    de, en = i18n.CATALOG["de"], i18n.CATALOG["en"]
    assert set(de) == set(en)
    for key in de:
        assert _fields(de[key]) == _fields(en[key]), key


def test_no_exclamation_marks():
    for lang in i18n.LANGUAGES:
        for key, text in i18n.CATALOG[lang].items():
            assert "!" not in text, (lang, key)


def test_every_used_key_exists():
    pattern = re.compile(r'(?:error|_error|i18n\.t|i18n\.payload|ChurchToolsError|Message)\(\s*"([a-zA-Z]+\.[\w.]+)"')
    used = set()
    for path in ROOT.rglob("*.py"):
        used |= set(pattern.findall(path.read_text(encoding="utf-8")))
    assert len(used) > 60
    assert sorted(used - set(i18n.CATALOG["de"])) == []


def test_language_switch_and_fallback():
    assert i18n.t("song.notFound") == "Lied nicht gefunden."
    assert i18n.set_language("en") == "en"
    assert i18n.t("song.notFound") == "Song not found."
    assert i18n.t("song.exists", name="Amazing Grace") == "There is already a song “Amazing Grace”. Please change the title."
    assert i18n.set_language("fr") == "de"
    assert i18n.t("does.not.exist") == "does.not.exist"


def test_churchtools_error_is_translated_late():
    exc = ChurchToolsError("ct.notLoggedIn", what="Lieder")
    assert exc.code == "ct.notLoggedIn"
    assert "nicht (mehr) bei ChurchTools angemeldet" in str(exc)
    i18n.set_language("en")
    assert "not signed in to ChurchTools" in str(exc)
    assert i18n.payload(exc.code, **exc.params)["params"] == {"what": "Lieder"}


def test_api_settings_and_error_language(tmp_path, monkeypatch):
    from songbridge import app as appmod

    monkeypatch.setattr(appmod, "APP_SETTINGS_PATH", tmp_path / "app_settings.json")
    client = appmod.app.test_client()
    data = client.get("/api/settings").get_json()
    assert (data["language"], data["theme"], data["autoUpdate"]) == ("", "dark", True)
    data = client.put("/api/settings", json={"language": "en", "theme": "light", "autoUpdate": False}).get_json()
    assert (data["language"], data["theme"], data["autoUpdate"]) == ("en", "light", False)
    assert client.put("/api/settings", json={"theme": "pink", "language": "xx"}).get_json()["theme"] == "light"
    err = client.get("/api/songs/does-not-exist.sng").get_json()["error"]
    assert err == {"code": "song.notFound", "params": {}, "message": "Song not found."}
    client.put("/api/settings", json={"language": "de"})
    assert client.get("/api/songs/does-not-exist.sng").get_json()["error"]["message"] == "Lied nicht gefunden."
    assert client.get("/api/songs/../x.txt").get_json()["error"]["code"] in ("song.badId", "common.http")
    assert client.get("/api/nope").get_json()["error"]["code"] == "common.http"
