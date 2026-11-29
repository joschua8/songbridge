"""Test isolation for SongBridge (docs/architecture.md 3.2).

SongBridge reads its paths from environment variables *at import time*. This module therefore sets
all of them to a session temp folder before any `songbridge` module is imported (pytest imports
conftest.py before collecting the test modules). The autouse fixture `data_dir` additionally points
every module-level path constant (PATH_ATTRS) to the test's own `tmp_path`, and the autouse fixture
`memory_keyring` replaces the system keychain with an in-memory backend.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

# ----------------------------------------------------------------- before any songbridge import

SESSION_DIR = Path(tempfile.mkdtemp(prefix="songbridge-tests-")).resolve()
REAL_HOME = Path.home()  # captured before any test redirects HOME

_ENV = {
    "SONGBRIDGE_DATA": SESSION_DIR,
    "SONGS_DIR": SESSION_DIR / "songs",
    "EXPORT_SETTINGS": SESSION_DIR / "export_settings.json",
    "PLAYLIST_SETTINGS": SESSION_DIR / "playlist_settings.json",
    "APP_SETTINGS": SESSION_DIR / "app_settings.json",
    "PP_BACKUP_DIR": SESSION_DIR / "backup",
    "SONGBRIDGE_CREDENTIALS": SESSION_DIR / "credentials.json",
    "PP_SHOW_ROOT": SESSION_DIR / "ProPresenter",
}
for _key, _value in _ENV.items():
    os.environ[_key] = str(_value)
os.environ["SONGBRIDGE_NO_UPDATE"] = "1"
# Older data-folder variables take effect only without SONGBRIDGE_DATA, but must not leak in either.
os.environ.pop("LIEDBRUECKE_DATA", None)
os.environ.pop("LIEDERVERWALTUNG_DATA", None)

import keyring  # noqa: E402
import keyring.backend  # noqa: E402
import keyring.core  # noqa: E402
import keyring.errors  # noqa: E402
from flask.testing import FlaskClient  # noqa: E402

from songbridge import app as app_module  # noqa: E402
from songbridge import app_settings, credentials, paths  # noqa: E402
from songbridge.propresenter import export, playlist  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"

# (module, attribute, path relative to the test's data folder). Every module-level path constant
# that SongBridge computes at import time belongs here.
PATH_ATTRS: list[tuple[object, str, str]] = [
    (paths, "DATA_DIR", ""),
    (export, "BASE_DIR", ""),
    (export, "SETTINGS_PATH", "export_settings.json"),
    (playlist, "SETTINGS_PATH", "playlist_settings.json"),
    (app_module, "SONGS_DIR", "songs"),
    (app_module, "APP_SETTINGS_PATH", "app_settings.json"),  # re-exported name; app_settings reads its own
    (app_module, "BACKUP_DIR", "backup"),
    (app_module, "ORIGINALS_DIR", "backup/originale"),
    (app_module, "REPLACED_DIR", "backup/ersetzt"),
    (app_module, "ALIASES_PATH", "pp_aliases.json"),  # re-exported name; app_settings reads its own
    (app_settings, "APP_SETTINGS_PATH", "app_settings.json"),
    (app_settings, "ALIASES_PATH", "pp_aliases.json"),
    (credentials, "FILE_PATH", "credentials.json"),
]


# ------------------------------------------------------------------------------- keychain


class MemoryKeyring(keyring.backend.KeyringBackend):
    """Keychain replacement that only lives in memory (priority > 0, so credentials uses it)."""

    priority = 1

    def __init__(self) -> None:
        super().__init__()
        self.passwords: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.passwords.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.passwords[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if self.passwords.pop((service, username), None) is None:
            raise keyring.errors.PasswordDeleteError(username)


@pytest.fixture(autouse=True)
def memory_keyring(monkeypatch: pytest.MonkeyPatch) -> MemoryKeyring:
    """Every test uses an empty in-memory keychain, never the real one."""
    backend = MemoryKeyring()
    monkeypatch.setattr(keyring.core, "_keyring_backend", backend)
    return backend


# ------------------------------------------------------------------------------- data folder


@pytest.fixture(autouse=True)
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Empty data folder of this test; all SongBridge paths (PATH_ATTRS) point into it."""
    root = (tmp_path / "data").resolve()
    root.mkdir()
    for module, attr, rel in PATH_ATTRS:
        monkeypatch.setattr(module, attr, root / rel if rel else root)
    (root / "songs").mkdir()
    # Values read at call time (Path.home(), detect_show_root) must not reach the real home either.
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("APPDATA", raising=False)
    monkeypatch.setenv("PP_SHOW_ROOT", str(tmp_path / "ProPresenter"))
    return root


@pytest.fixture
def client(data_dir: Path) -> Iterator[FlaskClient]:
    """Flask test client of the SongBridge app, working in `data_dir`."""
    app_module.app.config["TESTING"] = True
    with app_module.app.test_client() as test_client:
        yield test_client


# ------------------------------------------------------------------------------- fixture files


@pytest.fixture
def fixtures_dir() -> Path:
    """tests/fixtures (read-only: copy files before changing them)."""
    return FIXTURES


@pytest.fixture
def songs_dir(data_dir: Path) -> Path:
    """The test's songs folder, filled with copies of all tests/fixtures/sng/*.sng."""
    target = data_dir / "songs"
    for src in sorted((FIXTURES / "sng").glob("*.sng")):
        shutil.copyfile(src, target / src.name)
    return target


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    shutil.rmtree(SESSION_DIR, ignore_errors=True)
