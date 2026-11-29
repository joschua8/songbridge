"""Smoke test of the test infrastructure (T04): the app answers, and nothing leaves tmp_path."""

from __future__ import annotations

from pathlib import Path

from conftest import PATH_ATTRS, REAL_HOME, SESSION_DIR, MemoryKeyring
from flask.testing import FlaskClient

from songbridge import credentials, updater

REPO_DIR = Path(__file__).resolve().parent.parent
# Where SongBridge would store data without the test isolation (paths.DATA_DIR from source / packaged).
WATCHED = [
    REPO_DIR,
    REPO_DIR / "songs",
    REPO_DIR / "backup",
    *(REAL_HOME / name for name in ("SongBridge", "Liedbruecke", "Liederverwaltung")),
]


def _snapshot() -> dict[Path, tuple[int, int]]:
    """mtime/size of every file directly in WATCHED and everywhere below SESSION_DIR."""
    files: list[Path] = []
    for folder in WATCHED:
        if folder.is_dir():
            files.extend(p for p in folder.iterdir() if p.is_file())
    files.extend(p for p in SESSION_DIR.rglob("*"))
    return {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in files if p.exists()}


def test_get_config(client: FlaskClient, data_dir: Path) -> None:
    response = client.get("/api/config")
    assert response.status_code == 200
    data = response.get_json()
    assert data["songsDir"] == str(data_dir / "songs")
    assert data["version"] == updater.VERSION


def test_all_paths_point_into_tmp_path(data_dir: Path, tmp_path: Path) -> None:
    for module, attr, _rel in PATH_ATTRS:
        value = getattr(module, attr)
        assert Path(value).is_relative_to(tmp_path), f"{getattr(module, '__name__', module)}.{attr} = {value}"
    assert Path.home().is_relative_to(tmp_path)


def test_nothing_written_outside_tmp_path(client: FlaskClient, data_dir: Path, songs_dir: Path, tmp_path: Path,
                                         memory_keyring: MemoryKeyring) -> None:
    before = _snapshot()
    for url in ("/api/config", "/api/settings", "/api/export/settings", "/api/songs", "/api/update"):
        assert client.get(url).status_code == 200, url
    listing = client.get("/api/songs").get_json()
    assert len(listing["songs"]) == len(list(songs_dir.glob("*.sng"))) == 6
    assert listing["broken"] == []
    # Writes: app settings file and a saved ChurchTools password (must land in the in-memory keychain).
    response = client.put("/api/settings", json={"ctUrl": "https://example.invalid", "ctUser": "test"})
    assert response.status_code == 200
    assert (data_dir / "app_settings.json").is_file()
    assert credentials.save_password("https://example.invalid", "test", "geheim") == "keyring"
    assert memory_keyring.passwords == {(credentials.SERVICE, "test@https://example.invalid"): "geheim"}
    assert client.get("/api/settings").get_json()["ctPasswordSaved"] is True
    assert not (data_dir / "credentials.json").exists()
    assert _snapshot() == before
    assert not any(SESSION_DIR.iterdir()), "session data folder must stay empty"
