"""Atomic writing and tolerant reading of JSON settings files.

A settings file is never left half-written: the content goes into a temporary file next to the
target, is flushed to disk and then moved over the target with ``os.replace``. If anything fails,
the old file stays untouched and the temporary file is removed.

Windows: SongBridge's web server is threaded, so an autosave from the UI and a change made through
Claude (MCP) can touch the same file at the same time. Writers of one target are therefore serialized
inside the process, and a ``PermissionError`` from ``os.replace`` (another thread or program has the
target open for a moment) is retried briefly; readers retry a ``PermissionError`` briefly as well.
"""

from __future__ import annotations

import itertools
import json
import os
import stat
import threading
import time
from pathlib import Path
from typing import Any

_counter = itertools.count()
_counter_lock = threading.Lock()

# Pauses (seconds) between attempts when a PermissionError gets in the way: about 1 s in total for
# writers, about 0.2 s for readers. Tests may replace them.
REPLACE_RETRY_DELAYS: tuple[float, ...] = (0.005, 0.01, 0.02, 0.05, 0.1, 0.15, 0.2, 0.2, 0.25)
READ_RETRY_DELAYS: tuple[float, ...] = (0.005, 0.01, 0.02, 0.05, 0.1)

_path_locks: dict[str, threading.Lock] = {}
_path_locks_lock = threading.Lock()


def _lock_for(path: Path) -> threading.Lock:
    """One lock per target file (resolved, case-insensitive where the platform is)."""
    try:
        key = str(path.resolve())
    except (OSError, RuntimeError):
        key = os.path.abspath(path)
    key = os.path.normcase(key)
    with _path_locks_lock:
        lock = _path_locks.get(key)
        if lock is None:
            lock = _path_locks[key] = threading.Lock()
        return lock


def _replace(src: Path, dst: Path) -> None:
    """``os.replace`` that retries a ``PermissionError`` for a short while, then re-raises it."""
    for delay in REPLACE_RETRY_DELAYS:
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            time.sleep(delay)
    os.replace(src, dst)


def replace(src: Path, dst: Path) -> None:
    """Public ``os.replace`` for other writers (config import): per-target lock plus PermissionError retry."""
    dst = Path(dst)
    with _lock_for(dst):
        _replace(Path(src), dst)


def _temp_path(path: Path) -> Path:
    """Unique temporary name next to ``path`` (distinct per process, thread and call)."""
    with _counter_lock:
        n = next(_counter)
    return path.with_name(f"{path.name}.tmp-{os.getpid()}-{threading.get_ident()}-{n}")


def _chmod(fd: int, tmp: Path, mode: int) -> None:
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(fd, mode)
        else:  # Windows: only the read-only flag is supported
            os.chmod(tmp, mode)
    except OSError:
        pass


def atomic_write_json(
    path: Path,
    data: Any,
    *,
    mode: int | None = None,
    indent: int | None = 2,
    sort_keys: bool = False,
) -> None:
    """Write ``data`` as JSON to ``path`` atomically.

    The text is the same as ``path.write_text(json.dumps(data, indent=indent, ensure_ascii=False,
    sort_keys=sort_keys), encoding="utf-8")`` would produce (UTF-8, no trailing newline, platform
    line endings). ``mode`` (e.g. ``0o600``) is applied to the temporary file before any content is
    written, so the content is never visible with wider permissions. Without ``mode`` the
    permissions of an existing target are kept; a new file gets the usual default (``0o666`` minus
    umask).
    """
    text = json.dumps(data, indent=indent, ensure_ascii=False, sort_keys=sort_keys)
    path = Path(path)
    with _lock_for(path):
        _write(path, text, mode)


def _write(path: Path, text: str, mode: int | None) -> None:
    keep_mode: int | None = mode
    if keep_mode is None:
        try:
            keep_mode = stat.S_IMODE(path.stat().st_mode)
        except OSError:
            keep_mode = None
    tmp = _temp_path(path)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600 if mode is not None else 0o666)
    try:
        if keep_mode is not None:
            _chmod(fd, tmp, keep_mode)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fd = -1  # now owned by fh
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        _replace(tmp, path)
    except BaseException:
        if fd != -1:
            os.close(fd)
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def read_json_dict(path: Path) -> dict[str, Any] | None:
    """Content of a JSON file if it is an object; ``None`` if missing, unreadable, invalid or no object."""
    path = Path(path)
    delays = iter(READ_RETRY_DELAYS)
    while True:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            break
        except PermissionError:
            # Windows: the file is being replaced or held open by another writer for a moment.
            # (A folder also gives PermissionError there; no point in waiting for that.)
            delay = next(delays, None)
            if delay is None or path.is_dir():
                return None
            time.sleep(delay)
        except (OSError, ValueError):
            return None
    return data if isinstance(data, dict) else None
