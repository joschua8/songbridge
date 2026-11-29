"""Tests for songbridge.fileio (T11): atomic JSON writes and tolerant JSON reads."""

from __future__ import annotations

import json
import os
import stat
import sys
import threading
from pathlib import Path
from typing import Any

import pytest

from songbridge import fileio
from songbridge.fileio import atomic_write_json, read_json_dict

posix_only = pytest.mark.skipif(sys.platform.startswith("win"), reason="POSIX file permissions")


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """Empty folder of its own (conftest puts other folders into tmp_path)."""
    d = tmp_path / "files"
    d.mkdir()
    return d


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def _leftovers(folder: Path, name: str) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.name != name)


def test_content_matches_write_text(folder: Path) -> None:
    data = {"b": 1, "a": [1, {"x": None}], "t": "Größe – „Lied“ ✝"}
    for kwargs in ({}, {"indent": 1, "sort_keys": True}, {"indent": None}):
        target, ref = folder / "out.json", folder / "ref.json"
        atomic_write_json(target, data, **kwargs)
        ref.write_text(
            json.dumps(data, indent=kwargs.get("indent", 2), ensure_ascii=False, sort_keys=bool(kwargs.get("sort_keys"))),
            encoding="utf-8",
        )
        assert target.read_bytes() == ref.read_bytes()


def test_unicode_round_trip(folder: Path) -> None:
    target = folder / "ü ñ 歌.json"
    data = {"titel": "Herr, wir bitten: Komm und segne uns – 🙏", "ß": "Straße"}
    atomic_write_json(target, data)
    assert "Straße".encode() in target.read_bytes()  # ensure_ascii=False
    assert read_json_dict(target) == data


def test_replaces_existing_file_and_leaves_no_temp(folder: Path) -> None:
    target = folder / "s.json"
    target.write_text('{"old": true}', encoding="utf-8")
    atomic_write_json(target, {"new": True})
    assert json.loads(target.read_text(encoding="utf-8")) == {"new": True}
    assert _leftovers(folder, "s.json") == []


def test_replace_failure_keeps_old_file(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = folder / "s.json"
    target.write_text('{"old": true}', encoding="utf-8")

    def boom(src: Any, dst: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(fileio.os, "replace", boom)
    with pytest.raises(OSError, match="disk full"):
        atomic_write_json(target, {"new": True})
    assert target.read_text(encoding="utf-8") == '{"old": true}'
    assert _leftovers(folder, "s.json") == []


def test_replace_failure_without_old_file(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(src: Any, dst: Any) -> None:
        raise OSError("nope")

    monkeypatch.setattr(fileio.os, "replace", boom)
    with pytest.raises(OSError):
        atomic_write_json(folder / "new.json", {"a": 1})
    assert list(folder.iterdir()) == []


def test_unserializable_data_writes_nothing(folder: Path) -> None:
    target = folder / "s.json"
    target.write_text("{}", encoding="utf-8")
    with pytest.raises(TypeError):
        atomic_write_json(target, {"x": object()})
    assert target.read_text(encoding="utf-8") == "{}"
    assert _leftovers(folder, "s.json") == []


def test_missing_folder_raises(folder: Path) -> None:
    with pytest.raises(OSError):
        atomic_write_json(folder / "missing" / "s.json", {})


@posix_only
def test_mode_applied_before_content_is_written(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = folder / "app.json"
    target.write_text("{}", encoding="utf-8")
    target.chmod(0o644)
    seen: list[tuple[int, int]] = []
    real_fsync = os.fsync

    def spy_fsync(fd: int) -> None:
        # At fsync time the content is in the temp file; it must already be private.
        temps = [p for p in folder.iterdir() if p.name != "app.json"]
        assert len(temps) == 1
        seen.append((_mode(temps[0]), temps[0].stat().st_size))
        real_fsync(fd)

    monkeypatch.setattr(fileio.os, "fsync", spy_fsync)
    atomic_write_json(target, {"ct_token": "secret"}, mode=0o600)
    assert seen and seen[0][0] == 0o600 and seen[0][1] > 0
    assert _mode(target) == 0o600


@posix_only
def test_mode_kept_without_explicit_mode(folder: Path) -> None:
    target = folder / "s.json"
    target.write_text("{}", encoding="utf-8")
    target.chmod(0o640)
    atomic_write_json(target, {"a": 1})
    assert _mode(target) == 0o640


@posix_only
def test_new_file_uses_default_mode(folder: Path) -> None:
    ref = folder / "ref.json"
    ref.write_text("{}", encoding="utf-8")
    atomic_write_json(folder / "s.json", {})
    assert _mode(folder / "s.json") == _mode(ref)


def test_temp_names_do_not_collide(folder: Path) -> None:
    target = folder / "s.json"
    names = {fileio._temp_path(target) for _ in range(100)}
    assert len(names) == 100
    assert all(p.parent == folder and p.name.startswith(f"s.json.tmp-{os.getpid()}-") for p in names)


def test_concurrent_writes(folder: Path) -> None:
    target = folder / "s.json"
    errors: list[BaseException] = []

    def work(i: int) -> None:
        try:
            for j in range(20):
                atomic_write_json(target, {"writer": i, "n": j, "pad": "x" * 2000})
        except BaseException as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    data = read_json_dict(target)
    assert data is not None and data["n"] == 19
    assert _leftovers(folder, "s.json") == []


@pytest.mark.parametrize(
    "content", ["", "  \n", "{not json", "[1, 2]", '"text"', "42", "null"]
)
def test_read_json_dict_rejects_non_objects(folder: Path, content: str) -> None:
    path = folder / "x.json"
    path.write_text(content, encoding="utf-8")
    assert read_json_dict(path) is None


def test_read_json_dict_missing_and_bad_encoding(folder: Path) -> None:
    assert read_json_dict(folder / "missing.json") is None
    bad = folder / "bad.json"
    bad.write_bytes(b'{"a": "\xff"}')
    assert read_json_dict(bad) is None
    assert read_json_dict(folder) is None  # a folder


def test_read_json_dict_object(folder: Path) -> None:
    path = folder / "x.json"
    path.write_text('{"a": {"b": [1]}}', encoding="utf-8")
    assert read_json_dict(path) == {"a": {"b": [1]}}


# ----------------------------------------------------- Windows: PermissionError during replace/read


@pytest.fixture
def no_wait(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Record the retry pauses instead of sleeping."""
    slept: list[float] = []
    monkeypatch.setattr(fileio.time, "sleep", slept.append)
    return slept


def _flaky_replace(monkeypatch: pytest.MonkeyPatch, failures: int | None) -> list[int]:
    """os.replace raises PermissionError for the first ``failures`` calls (``None``: always)."""
    calls = [0]
    real = os.replace

    def flaky(src: Any, dst: Any) -> None:
        calls[0] += 1
        if failures is None or calls[0] <= failures:
            raise PermissionError(13, "Access is denied")
        real(src, dst)

    monkeypatch.setattr(fileio.os, "replace", flaky)
    return calls


@pytest.mark.parametrize("failures", [1, 3, len(fileio.REPLACE_RETRY_DELAYS)])
def test_replace_retried_on_permission_error(folder: Path, monkeypatch: pytest.MonkeyPatch,
                                             no_wait: list[float], failures: int) -> None:
    target, ref = folder / "s.json", folder / "ref.json"
    target.write_text('{"old": true}', encoding="utf-8")
    data = {"new": True, "t": "Größe ✝"}
    calls = _flaky_replace(monkeypatch, failures)
    atomic_write_json(target, data)
    assert calls[0] == failures + 1
    assert len(no_wait) == failures
    ref.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    assert target.read_bytes() == ref.read_bytes()
    assert _leftovers(folder, "s.json") == ["ref.json"]


def test_persistent_permission_error_raises_and_keeps_old_file(folder: Path, monkeypatch: pytest.MonkeyPatch,
                                                               no_wait: list[float]) -> None:
    target = folder / "s.json"
    target.write_text('{"old": true}', encoding="utf-8")
    calls = _flaky_replace(monkeypatch, None)
    with pytest.raises(PermissionError):
        atomic_write_json(target, {"new": True})
    assert calls[0] == len(fileio.REPLACE_RETRY_DELAYS) + 1
    assert sum(no_wait) <= 1.5
    assert target.read_text(encoding="utf-8") == '{"old": true}'
    assert _leftovers(folder, "s.json") == []


def test_other_replace_errors_not_retried(folder: Path, monkeypatch: pytest.MonkeyPatch,
                                          no_wait: list[float]) -> None:
    calls = [0]

    def boom(src: Any, dst: Any) -> None:
        calls[0] += 1
        raise OSError("disk full")

    monkeypatch.setattr(fileio.os, "replace", boom)
    with pytest.raises(OSError, match="disk full"):
        atomic_write_json(folder / "s.json", {"a": 1})
    assert calls[0] == 1 and no_wait == []


def test_writers_of_one_file_are_serialized(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two threads never replace the same target at once (Windows refuses that with PermissionError)."""
    target = folder / "s.json"
    alias = folder / "." / "s.json"  # same file, other spelling: same lock
    active = [0]
    overlaps: list[int] = []
    real = os.replace

    def watched(src: Any, dst: Any) -> None:
        active[0] += 1
        if active[0] > 1:
            overlaps.append(active[0])
        fileio.time.sleep(0.001)
        real(src, dst)
        active[0] -= 1

    def work(i: int) -> None:
        for n in range(10):
            atomic_write_json(target if i % 2 else alias, {"i": i, "n": n})

    monkeypatch.setattr(fileio.os, "replace", watched)
    threads = [threading.Thread(target=work, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert overlaps == []
    assert read_json_dict(target) is not None
    assert _leftovers(folder, "s.json") == []


def test_read_json_dict_retries_permission_error(folder: Path, monkeypatch: pytest.MonkeyPatch,
                                                 no_wait: list[float]) -> None:
    path = folder / "x.json"
    path.write_text('{"a": 1}', encoding="utf-8")
    calls = [0]
    real = Path.read_text

    def flaky(self: Path, *args: Any, **kwargs: Any) -> str:
        calls[0] += 1
        if calls[0] <= 2:
            raise PermissionError(13, "Access is denied")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", flaky)
    assert read_json_dict(path) == {"a": 1}
    assert calls[0] == 3 and len(no_wait) == 2


def test_read_json_dict_gives_up_on_persistent_permission_error(folder: Path, monkeypatch: pytest.MonkeyPatch,
                                                                no_wait: list[float]) -> None:
    path = folder / "x.json"
    path.write_text('{"a": 1}', encoding="utf-8")

    def denied(self: Path, *args: Any, **kwargs: Any) -> str:
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(Path, "read_text", denied)
    assert read_json_dict(path) is None
    assert len(no_wait) == len(fileio.READ_RETRY_DELAYS)
    assert sum(no_wait) < 0.5
