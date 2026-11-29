"""songbridge.app_settings: the moved functions and their compatibility names in songbridge.app."""

from __future__ import annotations

from pathlib import Path

import pytest

from songbridge import app as app_module
from songbridge import app_settings


def test_app_keeps_the_names() -> None:
    for name in ("load_app_settings", "save_app_settings", "load_aliases", "save_aliases"):
        assert getattr(app_module, name) is getattr(app_settings, name)


def test_paths_point_into_data_dir(data_dir: Path) -> None:
    assert app_settings.APP_SETTINGS_PATH == data_dir / "app_settings.json"
    assert app_settings.ALIASES_PATH == data_dir / "pp_aliases.json"


def test_paths_are_read_at_call_time(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.setattr(app_settings, "APP_SETTINGS_PATH", other / "s.json")
    monkeypatch.setattr(app_settings, "ALIASES_PATH", other / "a.json")
    app_settings.save_app_settings(ct_user="x")
    app_settings.save_aliases({"b": "B.pro", "a": "Ä.pro"})
    assert (other / "s.json").exists()
    assert app_settings.load_app_settings()["ct_user"] == "x"
    assert (other / "a.json").read_text(encoding="utf-8") == '{\n "a": "Ä.pro",\n "b": "B.pro"\n}'
    assert app_settings.load_aliases() == {"a": "Ä.pro", "b": "B.pro"}


def test_save_aliases_round_trip(data_dir: Path) -> None:
    app_settings.save_aliases({"zion": "Zion.pro"})
    assert app_settings.load_aliases() == {"zion": "Zion.pro"}
    assert (data_dir / "pp_aliases.json").exists()
