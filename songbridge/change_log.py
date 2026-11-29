"""Protokoll der Feldänderungen (``DATA_DIR/mcp_log.jsonl``, architecture.md 7.5, AK-2.4).

Eine Zeile = ein JSON-Objekt (eine Änderung, ggf. mehrere Felder)::

    {"id": "c-20261129-104101-3f2a", "ts": "2026-11-29T10:41:01+01:00", "source": "mcp",
     "summary": "Titelfolie: Fett: wie Liedtext → an",
     "changes": [{"path": "format.title.bold", "before": null, "after": true}], "undo_of": null}

* ``append`` hängt eine Zeile an und ruft ``fsync`` auf. Ist die Datei 1 MB oder größer, wird sie vorher
  nach ``mcp_log.1.jsonl`` verschoben (eine ältere ``mcp_log.1.jsonl`` wird dabei ersetzt).
* ``read`` ist tolerant: eine fehlende Datei ist leer, kaputte Zeilen werden übersprungen und als
  ``corrupt=True`` gemeldet. Gelesen werden die rotierte und die aktuelle Datei (älteste zuerst).
* „Rückgängig gemacht“ wird beim Lesen aus ``undo_of`` abgeleitet (``undone_by``), nie in alte Zeilen
  geschrieben.

Das Protokoll enthält nur Felder aus dem Register (``settings_schema``) – nie ``ct_token`` oder Passwörter.
"""

from __future__ import annotations

import json
import os
import secrets
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from songbridge import paths

LOG_NAME = "mcp_log.jsonl"
ROTATED_NAME = "mcp_log.1.jsonl"
MAX_BYTES = 1024 * 1024  # ab 1 MB rotieren

_LOCK = threading.Lock()


def log_path() -> Path:
    """Aktuelle Protokolldatei (zur Laufzeit aus ``paths.DATA_DIR``, damit Tests den Ordner umlenken können)."""
    return paths.DATA_DIR / LOG_NAME


def rotated_path() -> Path:
    return paths.DATA_DIR / ROTATED_NAME


def new_id(now: datetime | None = None) -> str:
    """Änderungs-Nummer ``c-YYYYMMDD-HHMMSS-xxxx`` (Zeit + 4 zufällige Hex-Zeichen)."""
    now = now or datetime.now().astimezone()
    return f"c-{now:%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"


def now_iso() -> str:
    """Lokale Zeit mit Zeitzone, sekundengenau (``2026-11-29T10:41:01+01:00``)."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass
class LogRead:
    entries: list[dict[str, Any]] = field(default_factory=list)  # älteste zuerst
    corrupt: bool = False  # mindestens eine Zeile war nicht lesbar


def _rotate_if_needed(path: Path) -> None:
    try:
        size = path.stat().st_size
    except OSError:
        return
    if size >= MAX_BYTES:
        os.replace(path, rotated_path())


def append(entry: Mapping[str, Any]) -> None:
    """Eintrag als eine Zeile anhängen (mit ``fsync``); rotiert vorher ab 1 MB."""
    line = json.dumps(dict(entry), ensure_ascii=False, separators=(",", ":")) + "\n"
    path = log_path()
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        _rotate_if_needed(path)
        # Endet die Datei nicht mit einem Zeilenumbruch (abgebrochenes Schreiben), beginnt der neue Eintrag
        # trotzdem in einer eigenen Zeile – sonst wäre auch er unlesbar.
        prefix = ""
        try:
            with path.open("rb") as fh:
                fh.seek(0, os.SEEK_END)
                if fh.tell() > 0:
                    fh.seek(-1, os.SEEK_END)
                    if fh.read(1) != b"\n":
                        prefix = "\n"
        except OSError:
            pass
        with path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(prefix + line)
            fh.flush()
            os.fsync(fh.fileno())


def _valid_entry(data: Any) -> bool:
    return (isinstance(data, dict) and isinstance(data.get("id"), str) and bool(data["id"])
            and isinstance(data.get("changes"), list))


def _read_file(path: Path, result: LogRead) -> None:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return
    except OSError:
        result.corrupt = True
        return
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            data = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            result.corrupt = True
            continue
        if _valid_entry(data):
            result.entries.append(data)
        else:
            result.corrupt = True


def read() -> LogRead:
    """Alle lesbaren Einträge (rotierte Datei, dann aktuelle; älteste zuerst)."""
    result = LogRead()
    with _LOCK:
        _read_file(rotated_path(), result)
        _read_file(log_path(), result)
    return result


def find(change_id: str, entries: Sequence[Mapping[str, Any]] | None = None) -> dict[str, Any] | None:
    """Eintrag mit dieser Nummer (der letzte, falls doppelt) oder ``None``."""
    found: dict[str, Any] | None = None
    for entry in entries if entries is not None else read().entries:
        if entry.get("id") == change_id:
            found = dict(entry)
    return found


def undone_by(entries: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """``{id: id des Rückgängig-Eintrags}`` für alle Einträge, die zurzeit rückgängig gemacht sind.

    Ein Eintrag gilt als rückgängig gemacht, wenn ein späterer Eintrag ``undo_of`` auf ihn zeigt und
    dieser Rückgängig-Eintrag nicht selbst wieder rückgängig gemacht wurde (Undo eines Undo).
    """
    last_undo: dict[str, str] = {}
    for entry in entries:
        target = entry.get("undo_of")
        if isinstance(target, str) and target:
            last_undo[target] = str(entry.get("id"))

    def active(change_id: str) -> bool:
        # Ungerade Länge der Kette „wird rückgängig gemacht von …“ = zurzeit rückgängig gemacht.
        undone, seen = False, {change_id}
        undo_id = last_undo.get(change_id)
        while undo_id is not None and undo_id not in seen:
            undone = not undone
            seen.add(undo_id)
            undo_id = last_undo.get(undo_id)
        return undone

    return {cid: uid for cid, uid in last_undo.items() if active(cid)}
