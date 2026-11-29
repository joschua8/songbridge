"""Tests for songbridge.settings_store (T16, architecture.md 4.3)."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from songbridge import app_settings, settings_store
from songbridge.propresenter import export, playlist
from songbridge.settings_store import StaleRevisionError


def _write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


# ------------------------------------------------------------------------------ read_section


def test_read_section_defaults(data_dir: Path) -> None:
    assert settings_store.read_section("format") == export.ExportStyle().to_dict()
    assert settings_store.read_section("playlist") == playlist.PlaylistSettings().to_dict()
    assert settings_store.read_section("general") == {"ct_url": "", "ct_user": "", "auto_update": True}
    assert sorted(p.name for p in data_dir.iterdir()) == ["songs"], "reading must not write"


def test_read_section_general_never_contains_token(data_dir: Path) -> None:
    _write_json(data_dir / "app_settings.json", {"ct_url": "https://x.church.tools", "ct_user": "max",
                                                "ct_token": "SECRET", "auto_update": False})
    general = settings_store.read_section("general")
    assert general == {"ct_url": "https://x.church.tools", "ct_user": "max", "auto_update": False}
    assert "SECRET" not in json.dumps(settings_store.read_all())


def test_read_all_shape() -> None:
    data = settings_store.read_all()
    assert list(data) == ["format", "playlist", "general"]


def test_unknown_section() -> None:
    with pytest.raises(ValueError, match="Unbekannter Bereich"):
        settings_store.read_section("geheim")
    with pytest.raises(ValueError):
        settings_store.rev("geheim")
    with pytest.raises(ValueError):
        settings_store.write_section("geheim", {})


# ------------------------------------------------------------------------------ rev


def test_rev_format_and_stability(data_dir: Path) -> None:
    rev = settings_store.rev("format")
    assert len(rev) == settings_store.REV_LENGTH and all(c in "0123456789abcdef" for c in rev)
    assert settings_store.rev("format") == rev
    # Missing file reads as defaults: same rev as an explicitly stored default style.
    export.save_style(export.ExportStyle())
    assert settings_store.rev("format") == rev


def test_rev_changes_with_content_not_with_time_or_formatting(data_dir: Path) -> None:
    path = data_dir / "export_settings.json"
    _write_json(path, {"lines_per_slide": 2})
    rev = settings_store.rev("format")
    path.write_text(json.dumps({"lines_per_slide": 2}), encoding="utf-8")  # other formatting, same content
    assert settings_store.rev("format") == rev
    _write_json(path, {"lines_per_slide": 3})
    assert settings_store.rev("format") != rev
    _write_json(path, {"lines_per_slide": 2})
    assert settings_store.rev("format") == rev


def test_rev_general_ignores_token(data_dir: Path) -> None:
    rev = settings_store.rev("general")
    app_settings.save_app_settings(ct_token="abc")
    assert settings_store.rev("general") == rev
    app_settings.save_app_settings(auto_update=False)
    assert settings_store.rev("general") != rev


@pytest.mark.slow
def test_rev_is_stable_across_processes(data_dir: Path) -> None:
    _write_json(data_dir / "playlist_settings.json", {"fuzzy": False, "library_order": ["Ä", "B"]})
    _write_json(data_dir / "export_settings.json", {"title": {"bold": False}, "main": {"font": "Arial"}})
    code = ("from songbridge import settings_store; "
            "print(settings_store.rev('format'), settings_store.rev('playlist'), settings_store.combined_rev())")
    env = {"SONGBRIDGE_DATA": str(data_dir), "EXPORT_SETTINGS": str(data_dir / "export_settings.json"),
           "PLAYLIST_SETTINGS": str(data_dir / "playlist_settings.json"),
           "APP_SETTINGS": str(data_dir / "app_settings.json"), "SONGBRIDGE_NO_UPDATE": "1",
           "HOME": str(data_dir.parent / "home"), "PYTHONHASHSEED": "12345"}
    root = Path(__file__).resolve().parent.parent
    out = subprocess.run([sys.executable, "-c", code], cwd=root, env=env, capture_output=True, text=True,
                         check=True, timeout=60).stdout.split()
    assert out == [settings_store.rev("format"), settings_store.rev("playlist"), settings_store.combined_rev()]


def test_combined_rev_changes_with_any_section(data_dir: Path) -> None:
    combined = settings_store.combined_rev()
    assert len(combined) == settings_store.REV_LENGTH
    assert settings_store.revs() == {s: settings_store.rev(s) for s in ("format", "playlist", "general")}
    seen = {combined}
    settings_store.write_section("format", {"lines_per_slide": 2})
    seen.add(settings_store.combined_rev())
    settings_store.write_section("playlist", {"fuzzy": False})
    seen.add(settings_store.combined_rev())
    settings_store.write_section("general", {"auto_update": False})
    seen.add(settings_store.combined_rev())
    assert len(seen) == 4


# ------------------------------------------------------------------------------ write_section


def test_write_section_format_same_file_as_save_style(data_dir: Path, tmp_path: Path) -> None:
    body = {"main": {"bold": False}, "title_size": 150, "unknown": 1, "title": {"italic": True}}
    new_rev = settings_store.write_section("format", body)
    assert new_rev == settings_store.rev("format")
    expected = tmp_path / "expected.json"
    export.save_style(export.ExportStyle.from_dict(body), expected)
    assert (data_dir / "export_settings.json").read_bytes() == expected.read_bytes()


def test_write_section_accepts_dataclass(data_dir: Path) -> None:
    style = export.ExportStyle.from_dict({"lines_per_slide": 5})
    settings_store.write_section("format", style)
    assert export.load_style() == style
    settings = playlist.PlaylistSettings.from_dict({"include_items": False})
    settings_store.write_section("playlist", settings)
    assert playlist.load_settings() == settings
    stored = (data_dir / "playlist_settings.json").read_text(encoding="utf-8")
    assert stored == json.dumps(settings.to_dict(), indent=2, ensure_ascii=False)


@pytest.mark.parametrize("values", [None, [1, 2], "x"])
def test_write_section_non_mapping_stores_defaults_like_today(data_dir: Path, values: object) -> None:
    settings_store.write_section("format", {"lines_per_slide": 2})
    settings_store.write_section("format", values)  # type: ignore[arg-type]
    assert export.load_style() == export.ExportStyle()


def test_write_section_general_keeps_token(data_dir: Path) -> None:
    _write_json(data_dir / "app_settings.json", {"ct_url": "https://a.church.tools", "ct_user": "max",
                                                "ct_token": "TOKEN", "auto_update": True})
    settings_store.write_section("general", {"auto_update": False, "ct_token": "EVIL", "other": 1})
    stored = json.loads((data_dir / "app_settings.json").read_text(encoding="utf-8"))
    assert stored == {"ct_url": "https://a.church.tools", "ct_user": "max", "ct_token": "TOKEN",
                      "auto_update": False}
    settings_store.write_section("general", {"ct_user": " moritz "})
    assert settings_store.read_section("general")["ct_user"] == "moritz"


@pytest.mark.parametrize("values", [{"auto_update": "ja"}, {"ct_url": 5}, [("auto_update", True)]])
def test_write_section_general_rejects_wrong_types(data_dir: Path, values: object) -> None:
    with pytest.raises(ValueError):
        settings_store.write_section("general", values)  # type: ignore[arg-type]
    assert not (data_dir / "app_settings.json").exists()


@pytest.mark.parametrize("section, values", [("format", {"title_size": 99}), ("playlist", {"fuzzy": False}),
                                             ("general", {"auto_update": False})])
def test_write_section_base_rev(data_dir: Path, section: str, values: dict[str, object]) -> None:
    rev = settings_store.rev(section)
    new_rev = settings_store.write_section(section, values, base_rev=rev)
    assert new_rev != rev
    files = {p.name: p.read_bytes() for p in data_dir.iterdir() if p.is_file()}
    with pytest.raises(StaleRevisionError) as info:
        settings_store.write_section(section, {}, base_rev=rev)
    assert info.value.current_rev == new_rev
    assert info.value.section == section
    assert {p.name: p.read_bytes() for p in data_dir.iterdir() if p.is_file()} == files, "nothing written"
    assert settings_store.write_section(section, values, base_rev=new_rev) == new_rev


def test_write_section_base_rev_is_atomic_under_threads(data_dir: Path) -> None:
    """Many writers with the same base_rev: exactly one wins, all others get StaleRevisionError."""
    base = settings_store.rev("format")
    results: list[str] = []
    lock = threading.Lock()

    def writer(n: int) -> None:
        try:
            settings_store.write_section("format", {"lines_per_slide": 1 + n % 12, "title_size": 100 + n},
                                         base_rev=base)
            outcome = "ok"
        except StaleRevisionError:
            outcome = "stale"
        with lock:
            results.append(outcome)

    threads = [threading.Thread(target=writer, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["ok"] + ["stale"] * 7
