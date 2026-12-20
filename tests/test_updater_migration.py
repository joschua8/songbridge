"""Umstieg auf die Desktop-App: Releases mit Installer werden nicht selbst eingespielt, sondern verlinkt."""

from __future__ import annotations

import sys

import pytest

from songbridge import updater


class _Resp:
    status_code = 200

    def __init__(self, data):
        self._data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self._data


def _release(*names):
    return {"tag_name": "v2027.103.5", "html_url": "https://example/rel", "body": "",
            "assets": [{"name": n, "browser_download_url": f"https://example/{n}", "size": 1} for n in names]}


@pytest.fixture
def up(monkeypatch):
    monkeypatch.setattr(updater, "VERSION", "2026.12.20.42")
    return updater.Updater()


@pytest.mark.parametrize("platform, legacy, installer", [
    ("win32", "SongBridge-Windows.zip", "SongBridge-Setup-2027.103.5.exe"),
    ("darwin", "SongBridge-macOS-AppleSilicon.zip", "SongBridge-2027.103.5-mac-arm64.dmg"),
])
def test_installer_release_becomes_migration_hint(monkeypatch, up, platform, legacy, installer):
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(updater, "_apple_silicon", lambda: True)
    monkeypatch.setattr(updater.requests, "get", lambda *a, **k: _Resp(_release(legacy, installer, "latest.yml")))
    latest = up.check()
    assert latest["migrate"] is True
    assert latest["url"].endswith(installer)
    with pytest.raises(updater.UpdateError):
        monkeypatch.setattr(updater, "can_update", lambda: (True, ""))
        up.install(latest)


def test_legacy_release_still_updates_normally(monkeypatch, up):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(updater.requests, "get", lambda *a, **k: _Resp(_release("SongBridge-Windows.zip")))
    latest = up.check()
    assert latest and not latest.get("migrate")
    assert latest["url"].endswith("SongBridge-Windows.zip")


def test_new_version_scheme_counts_as_newer():
    assert updater.version_tuple("2027.103.5") > updater.version_tuple("2026.12.20.42")
    assert updater.version_tuple("2026.1227.51") > updater.version_tuple("2026.12.20.42")
