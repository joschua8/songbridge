"""Review H1: Aufräumen alter Programmdateien blockiert den Start nicht."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from songbridge import paths, updater


@pytest.fixture
def fake_exe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    exe = tmp_path / "SongBridge.exe"
    exe.write_bytes(b"x")
    monkeypatch.setattr(paths, "FROZEN", True)
    monkeypatch.setattr(updater.sys, "executable", str(exe))
    return exe


def test_cleanup_removes_all_leftovers(fake_exe: Path) -> None:
    for suffix in (".old", ".new", ".old-1700000000"):
        fake_exe.with_name(fake_exe.name + suffix).write_bytes(b"alt")
    updater.cleanup_old()
    assert sorted(p.name for p in fake_exe.parent.glob("SongBridge*")) == ["SongBridge.exe"]


def test_cleanup_without_wait_does_not_sleep_on_locked_file(fake_exe: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_exe.with_name(fake_exe.name + ".old").write_bytes(b"alt")

    def locked(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError(13, "gesperrt")

    monkeypatch.setattr(Path, "unlink", locked)
    start = time.monotonic()
    updater.cleanup_old()
    assert time.monotonic() - start < 0.5
