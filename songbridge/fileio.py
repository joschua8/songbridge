"""Atomic writing and tolerant reading of JSON settings files.

A settings file is never left half-written: the content goes into a temporary file next to the
target, is flushed to disk and then moved over the target with ``os.replace``. If anything fails,
the old file stays untouched and the temporary file is removed.
"""

from __future__ import annotations

import itertools
import json
import os
import stat
import threading
from pathlib import Path
from typing import Any

_counter = itertools.count()
_counter_lock = threading.Lock()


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
        os.replace(tmp, path)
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
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None
