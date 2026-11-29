#!/usr/bin/env python3
"""Lokale Weboberfläche für die Liederdatenbank.

Start:  .venv/bin/python -m songbridge   ->  http://127.0.0.1:5005

  * Lieder: alle .sng-Lieder im Ordner songs/ durchsuchen, SongSelect-Dateien (.usr/.txt) hochladen,
    Lieder als Freitext erfassen und alle Lieder als Freitext bearbeiten (sng.parse_freetext)
  * ChurchTools: Ablaufpläne ansehen und als ProPresenter-Playlist (.proPlaylist) exportieren;
    Lieder-Import mit Abgleich (nur neue/geänderte Lieder werden geladen, churchtools.py)
  * ProPresenter: Abgleich Liederdatenbank <-> Lieder-Bibliothek (propresenter/sync.py), Export als .pro
  * Einstellungen: ChurchTools-Anmeldung, Ordner der ProPresenter-Lieder-Bibliothek
"""

from __future__ import annotations

import argparse
import atexit
import csv
import io
import json
import os
import random
import shutil
import sys
import tempfile
import threading
import time
import webbrowser
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlsplit

import requests
from flask import Flask, abort, jsonify, request, send_file, send_from_directory

from songbridge import change_log, config_bundle, credentials, paths, settings_schema, settings_store, updater
from songbridge import churchtools as dl
from songbridge.app_settings import (  # noqa: F401  (APP_SETTINGS_PATH/ALIASES_PATH: kept as app.* names)
    ALIASES_PATH,
    APP_SETTINGS_PATH,
    load_aliases,
    load_app_settings,
    save_aliases,
    save_app_settings,
)
from songbridge.fileio import atomic_write_json
from songbridge.propresenter import export as pro_export
from songbridge.propresenter import playlist
from songbridge.propresenter import sync as pp_sync
from songbridge.songs import songselect
from songbridge.songs.sng import (
    EDITED_KEY,
    Section,
    Song,
    bilingual_hints,
    build_sng,
    detect_bilingual,
    freetext_hints,
    is_edited_file,
    is_manual_file,
    norm_title,
    parse_freetext,
    parse_sng,
    read_sng,
    song_to_freetext,
)

BASE_DIR = paths.RES_DIR
SONGS_DIR = Path(os.environ.get("SONGS_DIR", paths.DATA_DIR / "songs")).resolve()
REPORT_NAME = "fehlende_sng.csv"
BACKUP_DIR = Path(os.environ.get("PP_BACKUP_DIR", paths.DATA_DIR / "backup"))
# Originalfassung bearbeiteter ChurchTools-Lieder (für „Original wiederherstellen“), gleicher relativer Pfad wie in songs/.
ORIGINALS_DIR = paths.DATA_DIR / "backup" / "originale"
REPLACED_DIR = paths.DATA_DIR / "backup" / "ersetzt"   # beim Hochladen/Erfassen ersetzte Lieder
API_VERSION = 1  # Version der lokalen API (der MCP-Server gleicht sie ab, architecture.md 7.3)

app = Flask(__name__, static_folder=None)
# Port, auf dem SongBridge läuft (main() setzt ihn). None = beliebiger Port (Tests, eingebettete Nutzung).
app.config.setdefault("SONGBRIDGE_PORT", None)


# ------------------------------------------------------------ Schutz der lokalen API (architecture.md 4.4)

LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "[::1]")
SAFE_METHODS = ("GET", "HEAD")


def _is_local_netloc(netloc: str) -> bool:
    """„127.0.0.1:5005“, „localhost:5005“ oder „[::1]:5005“ (mit dem Port der App)?"""
    netloc = netloc.strip().lower()
    if netloc.startswith("["):  # IPv6: „[::1]:5005“
        host, _, rest = netloc.partition("]")
        host += "]"
        if rest and not rest.startswith(":"):
            return False
        port = rest[1:]
    else:
        host, _, port = netloc.partition(":")
    if host not in LOOPBACK_HOSTS:
        return False
    expected = app.config.get("SONGBRIDGE_PORT")
    if expected is None:
        return port == "" or port.isdigit()
    return port == str(expected)


def _is_local_origin(origin: str) -> bool:
    try:
        parts = urlsplit(origin.strip())
    except ValueError:
        return False
    return parts.scheme == "http" and _is_local_netloc(parts.netloc)


@app.before_request
def _guard_local_api():
    """Stoppt DNS-Rebinding (fremder Host) und CSRF (fremder Origin bei schreibenden Anfragen).

    CLI- und MCP-Clients senden keinen Origin und kommen durch; die Weboberfläche sendet ihren
    eigenen Origin.
    """
    if not _is_local_netloc(request.headers.get("Host", "")):
        return error("Zugriff verweigert: SongBridge ist nur über 127.0.0.1 oder localhost erreichbar.", 403)
    if request.method in SAFE_METHODS:
        return None
    # Ohne Origin (ältere Browser bei Formular-POSTs) zählt der Referer.
    origin = request.headers.get("Origin") or request.headers.get("Referer")
    if origin and not _is_local_origin(origin):
        return error("Zugriff verweigert: Anfrage von einer fremden Webseite.", 403)
    return None


# Zuletzt gesehene Anfrage des MCP-Servers (Header „X-SongBridge-Client: mcp/<version>“), nur im Speicher.
# Nach einem Neustart gilt der Zeitpunkt des letzten Protokolleintrags von Claude (architecture.md 7.5).
_mcp_seen: dict[str, str | None] = {"lastSeen": None}
CLIENT_HEADER = "X-SongBridge-Client"


def _client_source() -> str:
    """„mcp“, wenn die Anfrage vom MCP-Server kommt (Header ``X-SongBridge-Client: mcp/…``), sonst „ui“."""
    value = (request.headers.get(CLIENT_HEADER) or "").strip().lower()
    return "mcp" if value.split("/", 1)[0].strip() == "mcp" else "ui"


@app.before_request
def _remember_mcp_client():
    """Merkt sich den Zeitpunkt der letzten MCP-Anfrage (läuft nach der Host-/Origin-Prüfung)."""
    if _client_source() == "mcp":
        _mcp_seen["lastSeen"] = change_log.now_iso()


# ----------------------------------------------------------------------- Hilfen


def song_path(song_id: str) -> Path:
    """Löst eine Lied-ID (relativer Pfad) sicher innerhalb von SONGS_DIR auf."""
    path = (SONGS_DIR / song_id).resolve()
    if not path.is_relative_to(SONGS_DIR) or path.suffix.lower() != ".sng":
        abort(400, "Ungültige Lied-ID")
    return path


def song_json(path: Path, song: Song, with_text: bool = True, index: dict | None = None) -> dict:
    data = {
        "id": path.relative_to(SONGS_DIR).as_posix(),
        "title": song.title or path.stem,
        "exportName": pro_export.export_name(path, SONGS_DIR, song, index),
        "author": song.author,
        "ccli": song.ccli,
        "copyright": song.copyright,
        "manual": song.manual,
        "edited": EDITED_KEY in song.headers,
        "hasOriginal": (ORIGINALS_DIR / path.relative_to(SONGS_DIR)).exists(),
        "langCount": song.lang_count,
        "folder": path.parent.relative_to(SONGS_DIR).as_posix() if path.parent != SONGS_DIR else "",
        "modified": path.stat().st_mtime,
    }
    if with_text:
        data["sections"] = [{"label": s.label, "lines": s.lines} for s in song.ordered_sections()]
    return data


def load_missing() -> list[dict]:
    report = SONGS_DIR / REPORT_NAME
    if not report.exists():
        return []
    with open(report, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh, delimiter=";"))


def error(message: str, status: int = 400):
    return jsonify({"error": message}), status


# ------------------------------------------------------------------------ Lieder


@app.get("/api/songs")
def list_songs():
    songs, broken = [], []
    index = dl.load_index(SONGS_DIR)
    if SONGS_DIR.exists():
        for path in sorted(SONGS_DIR.rglob("*.sng"), key=lambda p: p.name.casefold()):
            try:
                songs.append(song_json(path, read_sng(path), index=index))
            except Exception as exc:  # defekte Datei soll die Liste nicht blockieren
                broken.append({"id": path.relative_to(SONGS_DIR).as_posix(), "error": str(exc)})

    have = {norm_title(s["title"]) for s in songs}
    missing = []
    for row in load_missing():
        title = row.get("titel", "")
        missing.append(
            {
                "ctId": row.get("id", ""),
                "title": title,
                "category": row.get("kategorie", ""),
                "author": row.get("autor", ""),
                "link": row.get("link", ""),
                "covered": norm_title(title) in have,
            }
        )
    return jsonify({"songs": songs, "missing": missing, "broken": broken, "dir": str(SONGS_DIR)})


@app.get("/api/songs/<path:song_id>")
def get_song(song_id: str):
    path = song_path(song_id)
    if not path.exists():
        return error("Lied nicht gefunden", 404)
    song = read_sng(path)
    return jsonify({**song_json(path, song), "freetext": song_to_freetext(song)})


def _write_song(song: Song, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".sng.part")
    tmp.write_text(build_sng(song), encoding="utf-8")
    tmp.replace(target)


CONFLICT_MODES = ("ask", "overwrite", "copy")


def _new_song_target(title: str, mode: str) -> tuple[Path | None, str]:
    """Zieldatei für ein neues Lied. -> (Pfad, Hinweis) oder (None, "") bei Namenskonflikt und mode=ask.

    overwrite: vorhandenes Lied wird ersetzt (vorher nach backup/ersetzt/<Zeitstempel>/ gesichert);
    copy: „Titel (2).sng“ usw.
    """
    target = SONGS_DIR / f"{dl.safe_filename(title)}.sng"
    if not target.exists():
        return target, ""
    if mode == "overwrite":
        stamp, n = time.strftime("%Y-%m-%d_%H%M%S"), 1
        backup = REPLACED_DIR / stamp / target.relative_to(SONGS_DIR)
        while backup.exists():  # mehrfach ersetzt in derselben Sekunde
            n += 1
            backup = REPLACED_DIR / f"{stamp}_{n}" / target.relative_to(SONGS_DIR)
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target, backup)
        return target, f"Vorhandenes Lied „{target.stem}“ ersetzt (Sicherung in {backup.parent})."
    if mode == "copy":
        n = 2
        while (candidate := target.with_name(f"{target.stem} ({n}).sng")).exists():
            n += 1
        return candidate, f"Als Kopie „{candidate.stem}“ gespeichert."
    return None, ""


def _conflict(title: str) -> dict:
    existing = SONGS_DIR / f"{dl.safe_filename(title)}.sng"
    return {"conflict": True, "existingId": existing.relative_to(SONGS_DIR).as_posix(),
            "error": f"Es gibt bereits ein Lied „{existing.stem}“."}


@app.post("/api/songs/upload")
def upload_songs():
    """SongSelect-Dateien (.usr/.txt) oder .sng hochladen -> songs/<Titel>.sng.

    Ergebnis je Datei: {file, ok, id?, title?, error?, conflict?, warnings}. Gibt es das Lied schon, entscheidet
    das Formularfeld `mode`: ask (Standard, nichts schreiben, conflict melden) | overwrite | copy.
    """
    mode = request.form.get("mode", "ask")
    mode = mode if mode in CONFLICT_MODES else "ask"
    results = []
    for f in request.files.getlist("files"):
        name = Path(f.filename or "").name
        res = {"file": name, "ok": False, "warnings": []}
        results.append(res)
        try:
            song, raw, warnings = songselect.parse_upload(name, f.read())
        except (songselect.SongSelectError, ValueError) as exc:
            res["error"] = str(exc)
            continue
        title = song.title if song else parse_sng(raw).title
        target, note = _new_song_target(title, mode)
        if target is None:
            res.update(_conflict(title))
            continue
        if note:
            warnings = [note, *warnings]
        if song:
            _write_song(song, target)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(raw, encoding="utf-8")
        res.update(ok=True, id=target.relative_to(SONGS_DIR).as_posix(), title=title, warnings=warnings)
    if not results:
        return error("Keine Datei ausgewählt.")
    return jsonify({"results": results})


def _freetext_song(data: dict) -> tuple[Song, list[str]]:
    """Formular „Freitext“ -> (Lied, Hinweise). Abschnitte/Reihenfolge wie sng.parse_freetext.

    data.bilingual: Zeilen wechseln sich ab (Original / Übersetzung) -> #LangCount=2.
    """
    sections, order, warnings = parse_freetext(str(data.get("text") or ""))
    bilingual = bool(data.get("bilingual"))
    song = Song(
        title=" ".join(str(data.get("title") or "").split()),
        author=" ".join(str(data.get("author") or "").split()),
        ccli=str(data.get("ccli") or "").strip(),
        copyright=" ".join(str(data.get("copyright") or "").split()),
        sections=sections,
        order=order,
        lang_count=2 if bilingual else 1,
    )
    return song, warnings + freetext_hints(sections) + (bilingual_hints(sections) if bilingual else [])


@app.post("/api/songs/freetext/preview")
def freetext_preview():
    """Erkannte Abschnitte in Reihenfolge (mit Wiederholungen) + Hinweise, für die Live-Vorschau."""
    song, warnings = _freetext_song(request.get_json(silent=True) or {})
    by_label = {s.label: s for s in song.sections}
    detected, reason = detect_bilingual(song.sections)
    return jsonify({"sections": [{"label": lbl, "lines": by_label[lbl].lines} for lbl in song.order if lbl in by_label],
                    "warnings": warnings, "langCount": song.lang_count,
                    "detected": {"bilingual": detected, "reason": reason}})


@app.post("/api/songs/freetext")
def freetext_create():
    song, warnings = _freetext_song(request.get_json(silent=True) or {})
    if not song.title:
        return error("Bitte einen Titel angeben.")
    if not any(s.lines for s in song.sections):
        return error("Bitte den Liedtext eingeben.")
    if song.ccli and not song.ccli.isdigit():
        return error("Die CCLI-Liednummer besteht nur aus Ziffern.")
    data = request.get_json(silent=True) or {}
    target, note = _new_song_target(song.title, data.get("mode") if data.get("mode") in CONFLICT_MODES else "ask")
    if target is None:
        return jsonify(_conflict(song.title)), 409
    _write_song(song, target)
    return jsonify({"id": target.relative_to(SONGS_DIR).as_posix(), "title": song.title,
                    "warnings": ([note] if note else []) + warnings}), 201


@app.put("/api/songs/<path:song_id>")
def update_song(song_id: str):
    """Lied als Freitext bearbeiten – egal ob aus ChurchTools, SongSelect oder Freitext.

    Kopfzeilen (Editor, LangCount, #BackgroundImage …) bleiben. ChurchTools-Lieder behalten ihren Dateinamen
    (Zuordnung im Import-Index), bekommen #SongBridgeEdited und das Original wird einmalig gesichert;
    eigene Lieder werden bei geändertem Titel umbenannt.
    """
    path = song_path(song_id)
    if not path.exists():
        return error("Lied nicht gefunden", 404)
    old = read_sng(path)
    data = request.get_json(silent=True) or {}
    song, warnings = _freetext_song(data)
    if not song.title:
        return error("Bitte einen Titel angeben.")
    if not any(s.lines for s in song.sections):
        return error("Bitte den Liedtext eingeben.")
    if song.ccli and not song.ccli.isdigit():
        return error("Die CCLI-Liednummer besteht nur aus Ziffern.")
    song.headers, song.editor = dict(old.headers), old.editor
    if "bilingual" not in data or (data.get("bilingual") and old.lang_count > 2):
        song.lang_count = old.lang_count  # ohne Häkchen-Angabe bzw. bei 3+ Sprachen: wie bisher
    song.headers.pop("LangCount", None)  # kommt aus song.lang_count
    target = path
    if old.manual:
        target = path.parent / f"{dl.safe_filename(song.title)}.sng"
        if target != path and target.exists() and target.name.casefold() != path.name.casefold():
            return error(f"Es gibt bereits ein Lied „{target.stem}“. Bitte den Titel anpassen.", 409)
    else:
        backup = ORIGINALS_DIR / path.relative_to(SONGS_DIR)
        if not backup.exists() and not is_edited_file(path):
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup)
        song.headers[EDITED_KEY] = date.today().isoformat()
    _write_song(song, target)
    if target != path and path.exists() and target.name.casefold() != path.name.casefold():
        path.unlink()
    return jsonify({"id": target.relative_to(SONGS_DIR).as_posix(), "title": song.title, "warnings": warnings})


@app.post("/api/songs/<path:song_id>/restore")
def restore_song(song_id: str):
    """Bearbeitetes ChurchTools-Lied auf die gesicherte Originalfassung zurücksetzen."""
    path = song_path(song_id)
    backup = ORIGINALS_DIR / path.relative_to(SONGS_DIR)
    if not backup.exists():
        return error("Keine gesicherte Originalfassung vorhanden.", 404)
    shutil.copy2(backup, path)
    backup.unlink()
    return jsonify({"id": song_id})


@app.delete("/api/songs/<path:song_id>")
def delete_song(song_id: str):
    path = song_path(song_id)
    if not path.exists():
        return error("Lied nicht gefunden", 404)
    if not is_manual_file(path):
        return error("Nur eigene Lieder (Freitext oder hochgeladen) können gelöscht werden.", 403)
    path.unlink()
    return jsonify({"ok": True})


# ------------------------------------------------------------------------ Export


def _export(path: Path, style, index: dict, taken: set[str] | None = None) -> tuple[str, str, bytes]:
    """-> (Dateiname ohne Endung, Zwischenformat, .pro). Name wie in ChurchTools, siehe pro_export.export_name."""
    song = read_sng(path)
    name = pro_export.export_name(path, SONGS_DIR, song, index)
    stem = pro_export.file_stem(name)
    if taken is not None:
        stem = pro_export.unique_stem(stem, taken)
    key = path.relative_to(SONGS_DIR).as_posix()  # stabile UUIDs je Datei
    text, data = pro_export.song_to_pro(song, style, key=key, name=name)
    return stem, text, data


def _style() -> pro_export.ExportStyle:
    """Formatierung aus dem Request (Vorschau mit ungespeicherten Änderungen), sonst die gespeicherte."""
    body = request.get_json(silent=True) if request.is_json else None
    if isinstance(body, dict) and isinstance(body.get("style"), dict):
        return pro_export.ExportStyle.from_dict(body["style"])
    return pro_export.load_style()


def _base_rev(body) -> str | None:
    """Optionale Revision, auf der eine Änderung beruht: ``baseRev`` im Body, sonst Header ``If-Match``."""
    if isinstance(body, dict) and isinstance(body.get("baseRev"), str) and body["baseRev"].strip():
        return body["baseRev"].strip()
    header = (request.headers.get("If-Match") or "").strip()
    if header.startswith("W/"):
        header = header[2:]
    header = header.strip().strip('"').strip()
    return header if header and header != "*" else None


def _changed_by(section: str) -> str:
    """„mcp“, wenn der letzte Protokolleintrag, der diesen Bereich betrifft, von Claude kam, sonst „“."""
    prefix = section + "."
    for entry in reversed(change_log.read().entries):
        changes = entry.get("changes") or []
        if any(isinstance(c, dict) and str(c.get("path", "")).startswith(prefix) for c in changes):
            return "mcp" if entry.get("source") == "mcp" else ""
    return ""


def _stale(exc: settings_store.StaleRevisionError, message: str, key: str, current: dict, section: str):
    """409: der Stand im Browser ist veraltet – nichts gespeichert; aktueller Stand und Revision zurück."""
    return jsonify({"error": message, "rev": exc.current_rev, key: current, "changedBy": _changed_by(section)}), 409


@app.get("/api/export/settings")
def get_export_settings():
    return jsonify({
        "style": pro_export.load_style().to_dict(),
        "defaults": pro_export.ExportStyle().to_dict(),
        "fonts": pro_export.font_choices(),
        "rev": settings_store.rev("format"),
    })


@app.put("/api/export/settings")
def put_export_settings():
    body = request.get_json(silent=True)
    style = pro_export.ExportStyle.from_dict(body)
    try:
        rev = settings_store.write_section("format", style, base_rev=_base_rev(body))
    except settings_store.StaleRevisionError as exc:
        return _stale(exc, "Die Formatierung wurde inzwischen geändert (z. B. von Claude). "
                           "Bitte neu laden – deine Änderung wurde nicht gespeichert.",
                      "style", settings_store.read_section("format"), "format")
    return jsonify({"style": style.to_dict(), "rev": rev})


SAMPLE_TITLE_MAX = 200


def _sample_song(title: str) -> Song:
    """Beispiellied für die Vorschau ohne Lied (Titelfolie mit Beispieltitel, z. B. für Claude/MCP)."""
    return Song(title=title, author="Beispiel-Autor", copyright="Beispiel-Copyright",
                sections=[Section("Verse 1", ["Erste Zeile des Liedtexts", "Zweite Zeile des Liedtexts"])])


@app.post("/api/export/preview")
def export_preview():
    """Vorschau eines Liedes (``{id}``) – ohne ``id``, aber mit ``title``: Beispiellied mit diesem Titel."""
    data = request.get_json(silent=True) or {}
    title = data.get("title") if isinstance(data, dict) else None
    if isinstance(data, dict) and not data.get("id") and isinstance(title, str) and title.strip():
        style = _style()
        song = _sample_song(" ".join(title.split())[:SAMPLE_TITLE_MAX])
        return jsonify({**pro_export.preview(song, style), "style": style.to_dict(),
                        "exportName": song.title, "sample": True})
    path = song_path(str(data.get("id", "")))
    if not path.exists():
        return error("Lied nicht gefunden", 404)
    style = _style()
    song = read_sng(path)
    return jsonify({**pro_export.preview(song, style), "style": style.to_dict(),
                    "exportName": pro_export.export_name(path, SONGS_DIR, song, dl.load_index(SONGS_DIR))})


@app.get("/api/export/<fmt>/<path:song_id>")
def export_song(fmt: str, song_id: str):
    """Einzelnes Lied als .pro (Download) oder als .json-Zwischenformat (Ansicht)."""
    path = song_path(song_id)
    if not path.exists():
        return error("Lied nicht gefunden", 404)
    stem, text, data = _export(path, pro_export.load_style(), dl.load_index(SONGS_DIR))
    if fmt == "pro":
        return send_file(io.BytesIO(data), mimetype="application/octet-stream",
                         as_attachment=True, download_name=f"{stem}.pro")
    if fmt == "json":
        return app.response_class(text, mimetype="text/plain; charset=utf-8")
    return error("Format muss pro oder json sein")


@app.post("/api/export")
def export_zip():
    """Mehrere Lieder (ids) oder alle (ids fehlt) als ZIP mit .pro-Dateien, optional plus .json.

    Formatierung: body.style, sonst export_settings.json.
    """
    data = request.json or {}
    if data.get("ids"):
        paths = [song_path(i) for i in data["ids"]]
    else:
        paths = sorted(SONGS_DIR.rglob("*.sng"), key=lambda p: p.name.casefold())
    include_json = bool(data.get("includeJson"))
    style = _style()

    index = dl.load_index(SONGS_DIR)
    taken: set[str] = set()
    buf = io.BytesIO()
    failed = []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in paths:
            if not path.exists():
                continue
            try:
                stem, text, pro = _export(path, style, index, taken)
            except Exception as exc:  # ein defektes Lied soll den Export nicht abbrechen
                failed.append(f"{path.name}: {exc}")
                continue
            zf.writestr(f"{stem}.pro", pro)
            if include_json:
                zf.writestr(f"json/{stem}.json", text)
        if failed:
            zf.writestr("FEHLER.txt", "\n".join(failed))
    buf.seek(0)
    name = "ProPresenter-Lieder.zip" if not data.get("ids") else f"ProPresenter-Lieder ({len(paths)}).zip"
    resp = send_file(buf, mimetype="application/zip", as_attachment=True, download_name=name)
    resp.headers["X-Export-Failed"] = str(len(failed))
    return resp


# ------------------------------------------------------------------ Einstellungen


# load_app_settings / save_app_settings: songbridge/app_settings.py


# --------------------------------------------------------- ChurchTools-Anmeldung


class CTSession:
    """Angemeldeter ChurchTools-Client im Speicher dieses (nur lokal erreichbaren) Servers.

    Ist in den Einstellungen ein Login-Token hinterlegt oder das Passwort gespeichert (Schlüsselbund,
    credentials.py), meldet sich der Server damit bei Bedarf selbst an – auch nach einem Neustart.
    """

    def __init__(self):
        self.lock = threading.Lock()
        self.client: dl.ChurchToolsClient | None = None
        self.user = ""
        self.auto_error = ""
        self._auto_tried = ""

    def set(self, client: dl.ChurchToolsClient, user: str) -> None:
        with self.lock:
            self.client, self.user, self.auto_error = client, user, ""

    @staticmethod
    def _saved_login(cfg: dict) -> tuple[str, str]:
        """-> (Art, Geheimnis): gespeicherter Token hat Vorrang vor dem gespeicherten Passwort."""
        if cfg["ct_token"]:
            return "token", cfg["ct_token"]
        password = credentials.load_password(cfg["ct_url"], cfg["ct_user"])
        return ("password", password) if password else ("", "")

    def _attempt_key(self, cfg: dict) -> str:
        kind, secret = self._saved_login(cfg)
        return f"{kind}:{secret}:{cfg['ct_user']}@{cfg['ct_url']}" if kind else ""

    def clear(self, manual: bool = False) -> None:
        """manual: vom Benutzer abgemeldet -> nicht gleich wieder automatisch anmelden."""
        key = self._attempt_key(load_app_settings()) if manual else ""
        with self.lock:
            self.client, self.user = None, ""
            self._auto_tried = key

    def get(self) -> dl.ChurchToolsClient | None:
        """Aktueller Client; meldet sich mit gespeichertem Token/Passwort an, falls nötig (einmal je Zugangsdaten)."""
        with self.lock:
            if self.client is not None:
                return self.client
        cfg = load_app_settings()
        kind, secret = self._saved_login(cfg)
        key = self._attempt_key(cfg)
        if not kind or not cfg["ct_url"] or self._auto_tried == key:
            return None
        self._auto_tried = key
        try:
            client = dl.ChurchToolsClient(cfg["ct_url"])
            if kind == "token":
                name = client.login_with_token(secret)
            else:
                # Beim automatischen Anmelden kann niemand einen Zwei-Faktor-Code eingeben -> bei aktivierter 2FA schlägt das fehl (Hinweis unten).
                name = client.login_with_password(cfg["ct_user"], secret, get_totp=lambda: "")
            self.set(client, name)
            return client
        except (dl.ChurchToolsError, requests.RequestException) as exc:
            what = "Token" if kind == "token" else "Passwort"
            hint = (" – bei Zwei-Faktor-Anmeldung bitte einen Login-Token speichern."
                    if "Zwei-Faktor" in str(exc) else "")
            self.auto_error = f"Anmeldung mit gespeichertem {what} fehlgeschlagen: {exc}{hint}"
            return None

    def status(self) -> dict:
        self.get()
        with self.lock:
            return {"loggedIn": self.client is not None, "user": self.user,
                    "url": self.client.base_url if self.client else "", "autoError": self.auto_error}


ct = CTSession()


def _login(data: dict) -> tuple[dl.ChurchToolsClient, str]:
    """Anmeldung aus Formulardaten (url, user, password, totp | token)."""
    url = (data.get("url") or "").strip()
    token = (data.get("token") or "").strip()
    user = (data.get("user") or "").strip()
    password = data.get("password") or ""
    if not token and not (user and password):
        raise dl.ChurchToolsError("Bitte Benutzername und Passwort oder einen Login-Token angeben.")
    client = dl.ChurchToolsClient(url)  # leere Adresse -> ChurchToolsError mit Hinweis
    if token:
        name = client.login_with_token(token)
    else:
        totp = (data.get("totp") or "").strip()
        name = client.login_with_password(user, password, get_totp=lambda: totp)
    return client, name


def _ct_error(exc: Exception, url: str = ""):
    if isinstance(exc, requests.ConnectionError):
        return error(f"ChurchTools {url} nicht erreichbar – Adresse und Internetverbindung prüfen.", 502)
    if isinstance(exc, requests.Timeout):
        return error("ChurchTools antwortet nicht (Zeitüberschreitung).", 504)
    msg = str(exc)
    if "angemeldet" in msg:
        ct.clear()
        return jsonify({"error": "Die ChurchTools-Anmeldung ist abgelaufen. Bitte unter Einstellungen neu anmelden.",
                        "needsLogin": True}), 401
    return jsonify({"error": msg, "needsTotp": "Zwei-Faktor" in msg}), 400


def _need_client():
    client = ct.get()
    if client is None:
        return None, (jsonify({"error": "Bitte zuerst unter Einstellungen bei ChurchTools anmelden.",
                               "needsLogin": True}), 401)
    return client, None


@app.get("/api/ct/status")
def ct_status():
    return jsonify(ct.status())


@app.post("/api/ct/login")
def ct_login():
    data = request.get_json(silent=True) or {}
    try:
        client, name = _login(data)
    except (dl.ChurchToolsError, requests.RequestException) as exc:
        return _ct_error(exc, data.get("url") or "")
    ct.set(client, name)
    token = (data.get("token") or "").strip()
    user = (data.get("user") or "").strip()
    old = load_app_settings()
    save_app_settings(ct_url=client.base_url, ct_user=user or old["ct_user"],
                      **({"ct_token": token} if token and data.get("remember") else {}))
    if not token:
        if old["ct_user"] and (old["ct_user"], old["ct_url"]) != (user, client.base_url):
            credentials.delete_password(old["ct_url"], old["ct_user"])  # anderer Benutzer/Adresse
        if data.get("rememberPassword"):
            credentials.save_password(client.base_url, user, data.get("password") or "")
        else:
            credentials.delete_password(client.base_url, user)
    return jsonify(ct.status())


@app.post("/api/ct/logout")
def ct_logout():
    ct.clear(manual=True)
    if (request.get_json(silent=True) or {}).get("forget"):
        _forget_login()
    return jsonify(ct.status())


def _forget_login() -> None:
    """Gespeicherten Token und gespeichertes Passwort löschen."""
    cfg = load_app_settings()
    credentials.delete_password(cfg["ct_url"], cfg["ct_user"])
    save_app_settings(ct_token="")


@app.get("/api/settings")
def get_settings():
    cfg = load_app_settings()
    return jsonify({"ctUrl": cfg["ct_url"], "ctUser": cfg["ct_user"], "ctTokenSaved": bool(cfg["ct_token"]),
                    "ctPasswordSaved": bool(credentials.load_password(cfg["ct_url"], cfg["ct_user"])),
                    "songsDir": str(SONGS_DIR), "defaultUrl": dl.DEFAULT_URL, "ct": ct.status()})


@app.put("/api/settings")
def put_settings():
    data = request.get_json(silent=True) or {}
    changes = {}
    if isinstance(data.get("ctUrl"), str):
        changes["ct_url"] = data["ctUrl"]
    if isinstance(data.get("ctUser"), str):
        changes["ct_user"] = data["ctUser"]
    if data.get("forgetToken"):
        _forget_login()
    save_app_settings(**changes)
    return get_settings()


# ------------------------------------------------------------------- Ablaufpläne


@app.get("/api/ct/events")
def ct_events():
    """Termine im Zeitraum (Standard: 7 Tage zurück bis 8 Wochen voraus)."""
    client, err = _need_client()
    if err:
        return err
    today = date.today()
    date_from = request.args.get("from") or (today - timedelta(days=7)).isoformat()
    date_to = request.args.get("to") or (today + timedelta(weeks=8)).isoformat()
    try:
        events = client.events(date_from, date_to)
    except (dl.ChurchToolsError, requests.RequestException) as exc:
        return _ct_error(exc, client.base_url)
    rows = sorted((playlist.event_json(e) for e in events), key=lambda e: e["start"] or "")
    return jsonify({"events": rows, "from": date_from, "to": date_to})


def _library():
    settings = playlist.load_settings()
    root = settings.root()
    docs = playlist.scan_library(root)
    return settings, root, docs


@app.get("/api/ct/events/<int:event_id>/plan")
def ct_plan(event_id: int):
    """Ablaufplan + Zuordnung der Lieder zu Präsentationen in der lokalen ProPresenter-Bibliothek."""
    client, err = _need_client()
    if err:
        return err
    try:
        agenda = client.agenda(event_id)
    except (dl.ChurchToolsError, requests.RequestException) as exc:
        return _ct_error(exc, client.base_url)
    if agenda is None:
        return error("Für diesen Termin gibt es keinen Ablaufplan.", 404)
    notes = []
    try:
        files = client.event_files(event_id)
    except (dl.ChurchToolsError, requests.RequestException) as exc:
        files = []
        notes.append(f"Dateien am Termin nicht abrufbar: {exc}")
    for f in files:
        # Der Titel am Termin ist nur ein Anzeigename – Dateityp über den echten Dateinamen bestimmen.
        try:
            f["name"] = client.file_meta(f["id"], f["name"])[1] or f["name"]
        except (dl.ChurchToolsError, requests.RequestException):
            pass
    settings, root, docs = _library()
    matcher = playlist.Matcher(docs, settings.library_order)
    # Name/Beginn kommen aus der Terminliste der Oberfläche (spart eine zweite Abfrage).
    ev = {"name": request.args.get("name") or agenda.get("name") or "", "startDate": request.args.get("start") or ""}
    # Notizen der Dienstgruppe „Technik“ (landen in den Notizen der eingepackten Lieder)
    if any(it.get("serviceGroupNotes") for it in agenda.get("items") or []):
        try:
            groups = client.service_groups()
        except (dl.ChurchToolsError, requests.RequestException) as exc:
            groups = {}
            notes.append(f"Dienstgruppen nicht abrufbar, Technik-Notizen fehlen: {exc}")
        for it in agenda.get("items") or []:
            it["_tech_note"] = playlist.tech_notes(it, groups)
    items = playlist.plan_items(agenda, matcher, settings.fuzzy)
    return jsonify({
        "agenda": {"id": agenda.get("id"), "name": agenda.get("name") or "", "isFinal": bool(agenda.get("isFinal"))},
        "items": playlist.add_auto_rows(items, matcher, root, settings, files),
        "playlistName": playlist.default_playlist_name(ev, agenda),
        "libraryFound": bool(docs),
        "notes": notes,
    })


@app.get("/api/playlist/library")
def playlist_library():
    settings, root, docs = _library()
    song_dir = settings.song_dir(docs)
    libs_dir = root / "Libraries" if root else None
    return jsonify({
        "root": str(root) if root else "",
        "detected": playlist.detect_show_root(),
        "libraries": playlist.ordered_libraries(docs, settings.library_order),
        "libraryDirs": [{"name": playlist.nfc(d.name), "path": str(d)}
                        for d in sorted(libs_dir.iterdir(), key=lambda p: p.name.casefold())
                        if d.is_dir()] if libs_dir and libs_dir.is_dir() else [],
        "songDir": str(song_dir) if song_dir else "",
        "songDirOk": bool(song_dir and song_dir.is_dir()),
        "songDirCount": len(pp_sync.pp_files(song_dir)),
        "docs": [d.to_json() for d in docs],
        "settings": settings.to_dict(),
        "silenceCount": len(playlist.silence_images(settings)),
        **_macros_info(settings),
        "rev": settings_store.rev("playlist"),
    })


def _macros_info(settings) -> dict:
    source, macros, err = playlist.find_macros(settings)
    return {"macrosFile": source, "macros": macros, "macrosError": err}


@app.put("/api/playlist/settings")
def put_playlist_settings():
    body = request.get_json(silent=True)
    settings = playlist.PlaylistSettings.from_dict(body)
    for key in ("show_root", "macros_file", "song_library", "silence_dir"):
        problem = settings_store.path_problem(key, getattr(settings, key))
        if problem:
            return error(problem)
    try:
        settings_store.write_section("playlist", settings, base_rev=_base_rev(body))
    except settings_store.StaleRevisionError as exc:
        return _stale(exc, "Die Playlist-Einstellungen wurden inzwischen geändert (z. B. von Claude). "
                           "Bitte neu laden – deine Änderung wurde nicht gespeichert.",
                      "settings", settings_store.read_section("playlist"), "playlist")
    return playlist_library()


@app.get("/api/settings/schema")
def settings_schema_endpoint():
    """Alle einstellbaren Felder mit Beschreibung, Grenzen und aktuellem Wert (für Claude/MCP).

    Enthält nie Login-Token oder Passwort – nur, ob eines gespeichert ist. ``?section=format|playlist|general``
    beschränkt die Felder auf einen Bereich.
    """
    section = request.args.get("section") or ""
    if section and section not in settings_schema.SECTIONS:
        return error(f"Unbekannter Bereich „{section}“ (erlaubt: {', '.join(settings_schema.SECTIONS)}).")
    fields = settings_schema.describe(settings_store.read_all())
    if section:
        fields = [f for f in fields if f["path"].startswith(section + ".")]
    cfg = load_app_settings()
    return jsonify({
        "apiVersion": API_VERSION,
        "section": section,
        "fields": fields,
        "revs": settings_store.revs(),
        "rev": settings_store.combined_rev(),
        "passwordSaved": bool(credentials.load_password(cfg["ct_url"], cfg["ct_user"])),
        "tokenSaved": bool(cfg["ct_token"]),
    })


# ------------------------------------------- Feldänderungen, Protokoll, Rückgängig, MCP (architecture.md 7.5)

MAX_FIELD_CHANGES = 20
CHANGES_DEFAULT_LIMIT = 20
CHANGES_MAX_LIMIT = 200
MSG_FIELDS_STALE = ("Die Einstellungen wurden inzwischen geändert. Bitte neu laden und die Änderung erneut "
                    "versuchen – es wurde nichts gespeichert.")


def _field_errors(exc: settings_store.FieldChangeError):
    return jsonify({"error": str(exc), "errors": [e.to_dict() for e in exc.errors]}), 400


def _change_result(entry: dict) -> dict:
    return {"change": entry, "revs": settings_store.revs(), "rev": settings_store.combined_rev()}


@app.patch("/api/settings/fields")
def patch_settings_fields():
    """Einzelne Felder ändern – als **eine** protokollierte Änderung (AK-2.4).

    Body: ``{changes: [{path, value}, …] (1–20), summary?, baseRev?}``. Quelle ist „mcp“, wenn der Header
    ``X-SongBridge-Client`` vom MCP-Server kommt, sonst „ui“. Ein ungültiger Wert → 400 mit allen Fehlern,
    nichts gespeichert; veraltete ``baseRev`` (``rev`` aus ``GET /api/settings/schema``) → 409.
    """
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return error("Erwartet wird ein JSON-Objekt mit „changes“: [{path, value}, …].")
    changes = body.get("changes")
    if not isinstance(changes, list) or not changes:
        return error("„changes“ muss eine Liste mit mindestens einer Änderung {path, value} sein.")
    if len(changes) > MAX_FIELD_CHANGES:
        return error(f"Höchstens {MAX_FIELD_CHANGES} Felder auf einmal ändern (angegeben: {len(changes)}).")
    summary = body.get("summary")
    if summary is not None and not isinstance(summary, str):
        return error("„summary“ muss ein Text sein.")
    try:
        entry = settings_store.apply_field_changes(changes, _client_source(), summary, _base_rev(body))
    except settings_store.FieldChangeError as exc:
        return _field_errors(exc)
    except settings_store.StaleRevisionError as exc:
        return jsonify({"error": MSG_FIELDS_STALE, "rev": exc.current_rev, "revs": settings_store.revs()}), 409
    return jsonify(_change_result(entry))


def _parse_time(value: str) -> datetime:
    """ISO-Zeit (auch mit „Z“); ohne Zeitzone gilt die lokale. Wirft ValueError."""
    dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.astimezone()


@app.get("/api/changes")
def list_changes():
    """Letzte Änderungen aus dem Protokoll, neueste zuerst, mit „rückgängig gemacht“ (AK-2.7).

    ``?limit=`` (Standard 20, 1–200), ``?since=<ISO-Zeit>`` (nur spätere Einträge),
    ``?source=mcp|ui`` (nur Einträge dieser Quelle).
    """
    raw_limit = request.args.get("limit", "").strip()
    try:
        limit = int(raw_limit) if raw_limit else CHANGES_DEFAULT_LIMIT
    except ValueError:
        return error("„limit“ muss eine ganze Zahl sein.")
    limit = max(1, min(limit, CHANGES_MAX_LIMIT))
    since: datetime | None = None
    if request.args.get("since", "").strip():
        try:
            since = _parse_time(request.args["since"])
        except ValueError:
            return error("„since“ muss eine Zeitangabe wie 2026-11-29T10:41:01+01:00 sein.")
    source = request.args.get("source", "").strip()
    log = change_log.read()
    undone = change_log.undone_by(log.entries)
    rows: list[dict] = []
    for entry in reversed(log.entries):
        if source and entry.get("source") != source:
            continue
        if since is not None:
            try:
                if _parse_time(str(entry.get("ts", ""))) <= since:
                    continue
            except ValueError:
                continue
        rows.append({**entry, "undone": entry["id"] in undone, "undoneBy": undone.get(entry["id"])})
        if len(rows) >= limit:
            break
    return jsonify({"changes": rows, "corrupt": log.corrupt, "total": len(log.entries)})


@app.post("/api/changes/<change_id>/undo")
def undo_change(change_id: str):
    """Änderung rückgängig machen (schreibt die ``before``-Werte zurück, neuer Protokolleintrag).

    Body (optional): ``{force: true}``. Wurde ein Feld seitdem erneut geändert → 409 mit ``paths``
    (nochmal mit ``force: true``); unbekannte Nummer → 404.
    """
    body = request.get_json(silent=True)
    force = isinstance(body, dict) and body.get("force") is True
    try:
        entry = settings_store.undo(change_id, force=force, source=_client_source())
    except settings_store.ChangeNotFoundError as exc:
        return error(str(exc), 404)
    except settings_store.UndoConflictError as exc:
        return jsonify({"error": str(exc), "paths": exc.paths, "conflict": True}), 409
    except settings_store.FieldChangeError as exc:
        return _field_errors(exc)
    return jsonify(_change_result(entry))


_SAFE_ARG_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-./:=+,@%\\")


def _shell_arg(arg: str) -> str:
    """Argument für das Terminal – in Anführungszeichen, wenn nötig (z. B. Leerzeichen im Pfad)."""
    if arg and all(c in _SAFE_ARG_CHARS for c in arg):
        return arg
    if os.name == "nt":
        return '"' + arg.replace('"', '\\"') + '"'
    return '"' + "".join("\\" + c if c in '"$`\\' else c for c in arg) + '"'


def _mcp_command() -> tuple[str, list[str], dict[str, str]]:
    """Programmaufruf des MCP-Servers auf diesem Rechner: (Befehl, Argumente, Umgebung)."""
    env: dict[str, str] = {}
    if any(os.environ.get(k) for k in ("SONGBRIDGE_DATA", "LIEDBRUECKE_DATA", "LIEDERVERWALTUNG_DATA")):
        env["SONGBRIDGE_DATA"] = str(paths.DATA_DIR)  # gleicher Datenordner → gleiche runtime.json
    if paths.FROZEN:
        return sys.executable, ["--mcp"], env
    # Aus dem Quellcode: Claude startet den Prozess in irgendeinem Ordner, deshalb PYTHONPATH.
    env["PYTHONPATH"] = str(Path(__file__).resolve().parent.parent)
    return sys.executable, ["-m", "songbridge", "--mcp"], env


def _last_mcp_change(entries: list[dict]) -> str | None:
    for entry in reversed(entries):
        if entry.get("source") == "mcp" and isinstance(entry.get("ts"), str):
            return str(entry["ts"])
    return None


@app.get("/api/mcp/info")
def mcp_info():
    """Einrichtung in Claude: echter Programmpfad, fertige Einträge und Status (ux-flows 3.1, AK-2.1).

    ``lastSeen``: letzte Anfrage des MCP-Servers seit dem Start, sonst Zeit der letzten Änderung durch Claude.
    """
    command, args, env = _mcp_command()
    server: dict = {"command": command, "args": args}
    if env:
        server["env"] = env
    env_opts = "".join(f" -e {_shell_arg(f'{k}={v}')}" for k, v in env.items())
    entries = change_log.read().entries
    last_seen = _mcp_seen["lastSeen"] or _last_mcp_change(entries)
    return jsonify({
        "command": command,
        "args": args,
        "env": env,
        "frozen": paths.FROZEN,
        "snippetDesktop": json.dumps({"mcpServers": {"songbridge": server}}, indent=2, ensure_ascii=False),
        "snippetCode": f"claude mcp add songbridge{env_opts} -- " + " ".join(_shell_arg(a) for a in [command, *args]),
        "lastSeen": last_seen,
        "changeCount": sum(1 for e in entries if e.get("source") == "mcp"),
        "status": "ready" if last_seen else "never",
    })


# ------------------------------------------------- Sicherung & Wiederherstellung (architecture.md 6.5)

BUNDLE_BACKUPS_SHOWN = 10  # so viele Sicherungen listet GET /api/config-bundle/backups (ux-flows 2.4)
# Spielraum für die Multipart-Hülle um die eigentliche Datei (Grenze, Kopfzeilen)
_MULTIPART_OVERHEAD = 64 * 1024
MSG_BUNDLE_STALE = ("Die Einstellungen wurden seit der Vorschau geändert. Bitte die Datei erneut prüfen – "
                    "es wurde nichts geändert.")
MSG_BACKUP_MISSING = "Diese Sicherung gibt es nicht (mehr)."


def _bundle_error(exc: config_bundle.BundleError):
    return jsonify(exc.to_dict()), 400


def _bundle_upload() -> bytes:
    """Rohdaten der hochgeladenen Datei: Multipart-Feld ``file`` (erste Datei) oder der Body selbst (JSON)."""
    limit = config_bundle.MAX_BYTES
    length = request.content_length
    if length is not None and length > limit + _MULTIPART_OVERHEAD:
        raise config_bundle.BundleError("too_large", config_bundle.MSG_TOO_LARGE)
    if request.mimetype == "multipart/form-data":
        upload = request.files.get("file") or next(iter(request.files.values()), None)
        if upload is None:
            raise config_bundle.BundleError("unreadable", config_bundle.MSG_UNREADABLE)
        return upload.stream.read(limit + 1)
    return request.stream.read(limit + 1) if length is None else request.get_data(cache=False)


def _bundle_preview(incoming: config_bundle.CheckedBundle) -> dict:
    """Vorschau: was sich je Bereich ändern würde – schreibt nichts."""
    current = config_bundle.read_state()
    parsed = incoming.parsed
    warnings = []
    if "paths" in incoming.sections:  # Hinweise zu den Pfaden aus der Datei (AK-1.8)
        state = config_bundle.State(format={}, playlist=dict(incoming.sections["paths"]), general={})
        warnings = [w.to_dict() for w in config_bundle.path_warnings(state)]
    return {
        "meta": {"kind": config_bundle.KIND, "formatVersion": parsed.format_version,
                 "currentFormatVersion": config_bundle.FORMAT_VERSION, "appVersion": parsed.app_version,
                 "created": parsed.created, "older": parsed.older, "newer": parsed.newer},
        "sections": [d.to_dict() for d in config_bundle.diff(current, incoming)],
        "notices": incoming.notices(),
        "warnings": warnings,  # Name aus architecture.md 6.5; gleich pathWarnings
        "pathWarnings": warnings,
        "ignored": incoming.ignored,
        "credentials": incoming.credentials,
        "missing": incoming.missing,
        "currentRev": config_bundle.current_rev(current),
    }


@app.get("/api/config-bundle/export")
def config_bundle_export():
    """Alle Einstellungen als eine Datei – nie mit Login-Token oder Passwort (AK-1.1 – AK-1.3)."""
    state = config_bundle.read_state()
    bundle = config_bundle.build_bundle(state, str(updater.VERSION))
    name = config_bundle.bundle_filename()
    summary = {
        "filename": name,
        "sections": list(bundle["sections"]),
        "macroRules": len(state.playlist.get("macro_rules") or []),
        "aliases": len(state.aliases),
        "ctUrl": bool(state.general.get("ct_url")),
        "ctUser": bool(state.general.get("ct_user")),
    }
    response = send_file(io.BytesIO(config_bundle.dumps_bundle(bundle)), mimetype="application/json",
                         as_attachment=True, download_name=name, max_age=0)
    response.headers["X-Bundle-Summary"] = json.dumps(summary, ensure_ascii=True, separators=(",", ":"))
    response.headers["Cache-Control"] = "no-store"
    return response


@app.post("/api/config-bundle/preview")
def config_bundle_preview():
    """Datei prüfen und mit dem aktuellen Stand vergleichen; schreibt nie etwas.

    Body: Multipart-Feld ``file`` oder die Datei selbst (``application/json``). Fremde, kaputte, zu große
    oder ungültige Datei → 400 mit ``{code, error, details, more}``.
    """
    try:
        incoming = config_bundle.load_bundle(_bundle_upload())
    except config_bundle.BundleError as exc:
        return _bundle_error(exc)
    return jsonify(_bundle_preview(incoming))


@app.get("/api/config-bundle/backups")
def config_bundle_backups():
    backups = config_bundle.list_backups()
    return jsonify({"backups": [b.to_dict() for b in backups[:BUNDLE_BACKUPS_SHOWN]], "total": len(backups)})


@app.post("/api/config-bundle/backups/<name>/preview")
def config_bundle_backup_preview(name: str):
    """Wiederherstellen, Schritt 1: Vorschau der Sicherung (W6). Schritt 2: apply mit ``{backup: name}``."""
    try:
        incoming = config_bundle.load_backup(name)
    except FileNotFoundError:
        return error(MSG_BACKUP_MISSING, 404)
    except config_bundle.BundleError as exc:
        return _bundle_error(exc)
    return jsonify({**_bundle_preview(incoming), "backup": name, "reason": "vor-wiederherstellung"})


def _apply_source(body: dict) -> tuple[config_bundle.CheckedBundle, str]:
    """-> (geprüfte Datei, Grund der Sicherung). Wirft BundleError, FileNotFoundError oder ValueError."""
    if isinstance(body.get("backup"), str):
        return config_bundle.load_backup(body["backup"]), "vor-wiederherstellung"
    if "bundle" not in body:
        raise ValueError("Erwartet wird „bundle“ (die Datei) oder „backup“ (Name einer Sicherung).")
    raw = body["bundle"]
    data = raw.encode("utf-8") if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False).encode("utf-8")
    return config_bundle.load_bundle(data), "vor-import"


MSG_MCP_NO_CHURCHTOOLS = ("Den ChurchTools-Zugang (Adresse, Benutzer) kann Claude nicht ändern – bitte die Datei in "
                          "SongBridge selbst importieren (Einstellungen → Sicherung).")


@app.post("/api/config-bundle/apply")
def config_bundle_apply():
    """Gewählte Bereiche übernehmen – alles oder nichts, mit Sicherung vorher (AK-1.4 – AK-1.6).

    Body: ``{bundle: <Datei als Objekt oder Text>, sections?: [...], currentRev}`` oder zum Wiederherstellen
    ``{backup: <Name>, sections?, currentRev}``. Ohne ``sections`` werden alle Bereiche der Datei übernommen.
    """
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return error("Erwartet wird ein JSON-Objekt mit „bundle“ (oder „backup“), „sections“ und „currentRev“.")
    rev = body.get("currentRev")
    if not isinstance(rev, str) or not rev.strip():
        return error("„currentRev“ aus der Vorschau fehlt – bitte die Datei zuerst prüfen.")
    sections = body.get("sections")
    if sections is not None and (not isinstance(sections, list) or not all(isinstance(s, str) for s in sections)):
        return error("„sections“ muss eine Liste von Bereichsnamen sein.")
    from_mcp = _client_source() == "mcp"
    if from_mcp and sections is not None and "churchtools" in sections:
        # E8: ChurchTools-Adresse/-Benutzer über Claude nur lesbar (Review M3).
        return error(MSG_MCP_NO_CHURCHTOOLS, 403)
    try:
        incoming, reason = _apply_source(body)
        if sections is None:
            sections = [s for s in incoming.sections if not (from_mcp and s == "churchtools")]
        result = config_bundle.apply(incoming, sections, reason,
                                     app_version=str(updater.VERSION), base_rev=rev.strip())
    except FileNotFoundError:
        return error(MSG_BACKUP_MISSING, 404)
    except config_bundle.BundleError as exc:
        return _bundle_error(exc)
    except settings_store.StaleRevisionError:
        return jsonify({"error": MSG_BUNDLE_STALE, "currentRev": config_bundle.current_rev()}), 409
    except config_bundle.ApplyError as exc:
        return jsonify(exc.to_dict()), 500
    except ValueError as exc:
        return error(str(exc))
    if result.ct_changed:
        ct.clear()  # Login gehört zum alten Konto bzw. zur alten Adresse; gespeicherter Token bleibt unberührt
    return jsonify({**result.to_dict(), "reason": reason, "currentRev": config_bundle.current_rev()})


def _media_files(row: dict, settings: playlist.PlaylistSettings, tmp: Path) -> list[Path]:
    """Dateien einer Medien-Zeile: Stille-Bilder aus dem Ordner bzw. Datei vom Termin (aus ChurchTools geladen).

    PowerPoint/Keynote wird in eine Folge von JPEGs umgewandelt (playlist.slides_to_images).
    """
    media = row.get("media") or {}
    if media.get("source") == "silence":
        files = playlist.silence_images(settings)
        if not files:
            raise RuntimeError("keine Stille-Bilder (Ordner unter Einstellungen festlegen)")
        return [random.choice(files)]  # ein Bild, jedes Mal ein anderes
    if media.get("source") != "ct":
        raise RuntimeError("unbekannte Quelle")
    client = ct.get()
    if client is None:
        raise RuntimeError("nicht bei ChurchTools angemeldet")
    try:
        url, filename = client.file_meta(str(media.get("fileId")), str(media.get("name") or ""))
    except (dl.ChurchToolsError, requests.RequestException) as exc:
        raise RuntimeError(f"Datei nicht abrufbar ({exc})") from exc
    # Typ erst am echten Dateinamen prüfen, dann laden – .docx & Co. werden gar nicht heruntergeladen;
    # PDFs nur, wenn sie im Ablaufplan angehakt sind (dann Seiten -> Folienbilder).
    name = Path(filename or str(media.get("name") or "Datei")).name
    kind = playlist.media_kind(name) or ("slides" if Path(name).suffix.lower() == ".pdf" else "")
    if not kind:
        raise RuntimeError(f"{Path(name).suffix or 'Dateityp'} wird nicht übernommen")
    target = tmp / str(media.get("fileId")) / name
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        client.download(url, target)
    except (dl.ChurchToolsError, requests.RequestException) as exc:
        raise RuntimeError(f"Download fehlgeschlagen ({exc})") from exc
    if kind == "slides":
        return playlist.slides_to_images(target, target.parent / "Folien")
    return [target]


@app.post("/api/playlist")
def make_playlist():
    """Zeilen aus der Oberfläche -> .proPlaylist (Download). body: {name, items: [{type, title, include, rel}]}"""
    data = request.get_json(silent=True) or {}
    name = " ".join((data.get("name") or "").split()) or "Ablaufplan"
    rows = data.get("items") or []
    if not isinstance(rows, list) or not rows:
        return error("Der Ablaufplan ist leer.")
    settings, root, docs = _library()
    if isinstance(data.get("settings"), dict):
        # Ordner nur aus den gespeicherten Einstellungen, nicht aus dem Request
        settings = playlist.PlaylistSettings.from_dict({**settings.to_dict(), **data["settings"],
                                                        "silence_dir": settings.silence_dir})
    with tempfile.TemporaryDirectory(prefix="ablaufplan-") as tmp:
        entries, notes = playlist.playlist_entries(rows, settings, {d.rel: d for d in docs},
                                                   lambda row: _media_files(row, settings, Path(tmp)))
        if not entries:
            return error("Keine Einträge ausgewählt.")
        bundle: dict = {}
        doc = playlist.build_playlist(name, entries, root, bundle, settings.embed_songs)
        body = playlist.to_proplaylist(doc, bundle)
    resp = send_file(io.BytesIO(body), mimetype="application/octet-stream", as_attachment=True,
                     download_name=f"{dl.safe_filename(name)}.proPlaylist")
    resp.headers["X-Playlist-Items"] = str(len(entries))
    resp.headers["X-Playlist-Notes"] = quote(json.dumps(notes, ensure_ascii=False))
    return resp


# ------------------------------------------------------------------------ Import


class ImportJob:
    def __init__(self):
        self.lock = threading.Lock()
        self.running = False
        self.log: list[str] = []
        self.summary: dict | None = None
        self.started: float | None = None
        self.plan: dl.SyncPlan | None = None   # letzter Abgleich (Grundlage für den Download)
        self.plan_time: float | None = None

    def write(self, line: str) -> None:
        with self.lock:
            self.log.append(line.rstrip("\n"))

    def snapshot(self, since: int) -> dict:
        with self.lock:
            return {
                "running": self.running,
                "log": self.log[since:],
                "next": len(self.log),
                "summary": self.summary,
                "started": self.started,
            }


job = ImportJob()


@app.post("/api/import/diff")
def import_diff():
    """Fragt nur die Liederliste ab und vergleicht sie mit dem lokalen Stand (lädt nichts herunter)."""
    client, err = _need_client()
    if err:
        return err
    data = request.get_json(silent=True) or {}
    with job.lock:
        if job.running:
            return error("Ein Import läuft gerade.", 409)
    try:
        songs = list(client.iter_songs())
    except (dl.ChurchToolsError, requests.RequestException) as exc:
        return _ct_error(exc, client.base_url)
    plan = dl.plan_sync(songs, SONGS_DIR, bool(data.get("byCategory")), client.base_url)
    with job.lock:
        job.plan, job.plan_time = plan, time.time()
    return jsonify({**plan.to_json(), "checked": job.plan_time})


def _run_import(client: dl.ChurchToolsClient, plan: dl.SyncPlan, only: set[str] | None,
                force: bool, delete: set[str]) -> None:
    summary: dict = {"ok": False}
    try:
        job.write(f"Angemeldet als {ct.user} bei {client.base_url}")
        result = dl.sync(client, SONGS_DIR, plan, only=only, force=force, delete=delete, log=job.write)
        report = dl.write_report(SONGS_DIR, result)
        dl.write_index(SONGS_DIR, result)
        summary = {
            "ok": not result.failed,
            "downloaded": len(result.downloaded),
            "skipped": result.skipped,
            "deleted": len(result.deleted),
            "missing": len(result.missing),
            "failed": [{"title": t, "error": e} for t, e in result.failed],
            "report": report.name,
        }
        job.write("")
        job.write(f"Fertig: {len(result.downloaded)} heruntergeladen, {result.skipped} unverändert, "
                  f"{len(result.missing)} ohne .sng, {len(result.failed)} Fehler"
                  + (f", {len(result.deleted)} gelöscht." if result.deleted else "."))
    except requests.ConnectionError:
        msg = f"ChurchTools unter {client.base_url} nicht erreichbar – Adresse und Internetverbindung prüfen."
        job.write(f"Abbruch: {msg}")
        summary = {"ok": False, "error": msg}
    except requests.Timeout:
        msg = "ChurchTools antwortet nicht (Zeitüberschreitung). Bitte später erneut versuchen."
        job.write(f"Abbruch: {msg}")
        summary = {"ok": False, "error": msg}
    except (dl.ChurchToolsError, requests.RequestException) as exc:
        job.write(f"Abbruch: {exc}")
        summary = {"ok": False, "error": str(exc)}
    except Exception as exc:
        job.write(f"Unerwarteter Fehler: {exc!r}")
        summary = {"ok": False, "error": repr(exc)}
    finally:
        with job.lock:
            job.summary = summary
            job.running = False
            job.plan = None  # Stand hat sich geändert -> vor dem nächsten Import neu abgleichen


@app.post("/api/import")
def start_import():
    """Lädt aus dem letzten Abgleich: body.only (Pfade), sonst neue+geänderte; force = alle; delete = Pfade."""
    client, err = _need_client()
    if err:
        return err
    data = request.get_json(silent=True) or {}
    with job.lock:
        if job.running:
            return error("Ein Import läuft bereits.", 409)
        plan = job.plan
        if plan is None:
            return error("Bitte zuerst den Abgleich mit ChurchTools durchführen.", 409)
        only = {str(x) for x in data["only"]} if isinstance(data.get("only"), list) else None
        delete = {str(x) for x in data.get("delete") or []}
        job.running, job.log, job.summary, job.started = True, [], None, time.time()
    threading.Thread(target=_run_import, args=(client, plan, only, bool(data.get("force")), delete),
                     daemon=True).start()
    return jsonify({"ok": True}), 202


@app.get("/api/import")
def import_status():
    return jsonify(job.snapshot(request.args.get("since", 0, type=int)))


# ------------------------------------------------------------- ProPresenter-Abgleich


def _pp_dir() -> Path | None:
    settings, _, docs = _library()
    return settings.song_dir(docs)


@app.get("/api/pp/diff")
def pp_diff():
    pp_dir = _pp_dir()
    if not pp_dir or not pp_dir.is_dir():
        return jsonify({"error": "Keine ProPresenter-Lieder-Bibliothek gefunden – bitte unter Einstellungen den Ordner angeben.",
                        "needsSettings": True}), 400
    rows = pp_sync.diff(SONGS_DIR, pp_dir, dl.load_index(SONGS_DIR), pro_export.load_style(), load_aliases())
    counts: dict[str, int] = {}
    for r in rows:
        counts[r.status] = counts.get(r.status, 0) + 1
    return jsonify({"dir": str(pp_dir), "rows": [r.to_json() for r in rows], "counts": counts})


def _dupe_dirs(all_libraries: bool) -> list[tuple[str, Path]]:
    """Ordner für die Duplikat-Suche: die Lieder-Bibliothek, mit all_libraries alle Bibliotheken."""
    settings, root, docs = _library()
    song_dir = settings.song_dir(docs)
    dirs: list[tuple[str, Path]] = []
    if song_dir and song_dir.is_dir():
        dirs.append((playlist.nfc(song_dir.name), song_dir))
    libs = root / "Libraries" if root else None
    if all_libraries and libs and libs.is_dir():
        for d in sorted(libs.iterdir(), key=lambda p: p.name.casefold()):
            if d.is_dir() and not any(d.resolve() == x.resolve() for _, x in dirs):
                dirs.append((playlist.nfc(d.name), d))
    return dirs


@app.get("/api/pp/duplicates")
def pp_duplicates():
    """Doppelte Präsentationen (gleicher Name ohne „(2)“/„Kopie“ oder gleicher Liedtext) inkl. Textvergleich."""
    dirs = _dupe_dirs(request.args.get("all") == "1")
    if not dirs:
        return jsonify({"error": "Keine ProPresenter-Lieder-Bibliothek gefunden – bitte unter Einstellungen den Ordner angeben.",
                        "needsSettings": True}), 400
    groups = pp_sync.find_duplicates(dirs, preferred=dirs[0][0])
    return jsonify({"dirs": [{"library": n, "path": str(d)} for n, d in dirs], "groups": groups})


@app.post("/api/pp/duplicates/delete")
def pp_duplicates_delete():
    """Ausgewählte Präsentationen nach backup/geloescht/ verschieben. body: {paths: [...], all: bool}"""
    data = request.get_json(silent=True) or {}
    allowed = [d.resolve() for _, d in _dupe_dirs(True)]
    paths = []
    for raw in data.get("paths") or []:
        p = Path(str(raw)).resolve()
        if p.suffix.lower() != ".pro" or not p.is_file() or p.parent not in allowed:
            return error(f"Datei nicht erlaubt oder nicht gefunden: {raw}")
        paths.append(p)
    if not paths:
        return error("Keine Dateien ausgewählt.")
    moved, failed, folder = pp_sync.delete_to_backup(paths, BACKUP_DIR)
    # Merken, welche Datei statt der gelöschten behalten wurde – sonst meldet der Abgleich das Lied als fehlend.
    aliases = load_aliases()
    for pair in data.get("aliases") or []:
        deleted, kept = Path(str(pair.get("deleted") or "")), Path(str(pair.get("kept") or ""))
        if deleted.name and kept.name and playlist.nfc(deleted.name) in moved and kept.is_file():
            aliases[pp_sync.alias_key(deleted.stem)] = playlist.nfc(kept.name)
            aliases[pp_sync.alias_key(pp_sync.base_title(deleted.stem))] = playlist.nfc(kept.name)
    if aliases:
        save_aliases(aliases)
    return jsonify({"moved": moved, "failed": failed, "backup": str(folder) if folder else ""})


@app.post("/api/pp/write")
def pp_write():
    """Ausgewählte Lieder als .pro direkt in die Lieder-Bibliothek schreiben.

    body: {ids: [...], overwrite: bool}. Fehlende Lieder werden neu angelegt; abweichende nur mit
    overwrite (die alte Datei wird vorher nach backup/ gesichert).
    """
    data = request.get_json(silent=True) or {}
    ids = {str(i) for i in data.get("ids") or []}
    if not ids:
        return error("Keine Lieder ausgewählt.")
    pp_dir = _pp_dir()
    if not pp_dir or not pp_dir.is_dir():
        return error("Keine ProPresenter-Lieder-Bibliothek gefunden – bitte unter Einstellungen den Ordner angeben.")
    index = dl.load_index(SONGS_DIR)
    rows = {r.db.id: r for r in pp_sync.diff(SONGS_DIR, pp_dir, index, pro_export.load_style(), load_aliases()) if r.db and r.db.id in ids}
    targets, chosen, skipped = {}, [], []
    for sid, r in rows.items():
        if r.status == "db_only":
            target = pp_dir / f"{r.db.stem}.pro"
            if target.exists():
                skipped.append(f"{r.title}: {target.name} existiert bereits")
                continue
        elif r.status == "different" and data.get("overwrite"):
            target = r.pp
        else:
            continue
        targets[sid] = target
        chosen.append(r.db)
    if not chosen:
        return error("Nichts zu schreiben – die Auswahl ist schon aktuell." if not skipped else "; ".join(skipped))
    written, failed, backup = pp_sync.write_to_library(chosen, pp_dir, pro_export.load_style(), index,
                                                       SONGS_DIR, targets, BACKUP_DIR)
    return jsonify({"written": written, "failed": failed + skipped, "dir": str(pp_dir),
                    "backup": str(backup) if backup else ""})


@app.get("/api/config")
def config():
    return jsonify({"defaultUrl": dl.DEFAULT_URL, "songsDir": str(SONGS_DIR), "version": updater.VERSION,
                    "app": "SongBridge", "apiVersion": API_VERSION})


# ------------------------------------------------------------------------ Updates


def update_status() -> dict:
    return {**updater.updater.status(), "auto": load_app_settings()["auto_update"]}


@app.get("/api/update")
def get_update():
    return jsonify(update_status())


@app.post("/api/update/check")
def check_update():
    if updater.can_update()[0]:
        updater.updater.check()
    return jsonify(update_status())


@app.put("/api/update/settings")
def put_update_settings():
    save_app_settings(auto_update=bool((request.get_json(silent=True) or {}).get("auto")))
    return jsonify(update_status())


@app.post("/api/update/install")
def install_update():
    """Neue Fassung laden, Programmdatei ersetzen und neu starten (die Seite lädt sich danach neu)."""
    up = updater.updater
    latest = up.status()["available"]
    if not latest:
        return error("Kein Update verfügbar.")
    with up.lock:
        if up.installing:
            return error("Update läuft bereits.", 409)
        up.installing = True
    try:
        up.install(latest)
    except updater.UpdateError as exc:
        with up.lock:
            up.installing = False
        return error(str(exc))
    if not updater.CAN_RESTART:  # macOS: beenden, der Benutzer öffnet die neue Version selbst
        print(f"Version {latest['version']} installiert. Programm wird beendet.\n{updater.REOPEN_HINT}")
        threading.Timer(1.0, os._exit, args=(0,)).start()
        return jsonify({"ok": True, "version": latest["version"], "restart": False})
    port = request.host.rsplit(":", 1)[-1]
    # Antwort erst ausliefern, dann neu starten
    threading.Timer(1.0, updater.restart, args=(["--port", port, "--no-browser", "--after-update"],)).start()
    return jsonify({"ok": True, "version": latest["version"], "restart": True})


def _update_loop(first_delay: float) -> None:
    """Prüft regelmäßig auf Updates; installiert wird im Betrieb nur auf Knopfdruck (Banner in der Oberfläche)."""
    time.sleep(first_delay)
    while True:
        updater.updater.check()
        time.sleep(updater.CHECK_INTERVAL)


def _update_on_start(args) -> None:
    """Beim Start (noch bevor der Server läuft, also ohne laufende Arbeit zu stören) automatisch aktualisieren."""
    updater.cleanup_old(wait=bool(args.after_update))
    if args.after_update or not updater.can_update()[0] or not load_app_settings()["auto_update"]:
        return
    print(f"Version {updater.VERSION} – suche nach Updates …")
    latest = updater.updater.check(timeout=5)
    if not latest:
        return
    try:
        updater.updater.install(latest)
    except updater.UpdateError as exc:
        print(f"Update nicht möglich: {exc}")
        return
    if not updater.CAN_RESTART:
        print(updater.REOPEN_HINT)
        os._exit(0)
    print("Starte neu …")
    updater.restart(sys.argv[1:] + ["--after-update"])


# ------------------------------------------------------------------------ Seite


@app.get("/")
def index():
    return send_from_directory(BASE_DIR / "web", "index.html")


def _port_in_use(port: int) -> bool:
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


RUNTIME_NAME = "runtime.json"


def runtime_path() -> Path:
    return paths.DATA_DIR / RUNTIME_NAME


def write_runtime_file(port: int) -> Path:
    """``DATA_DIR/runtime.json`` atomar schreiben: Port, Prozess, Version, API-Version, Startzeit."""
    target = runtime_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(target, {
        "port": int(port),
        "pid": os.getpid(),
        "version": str(updater.VERSION),
        "apiVersion": API_VERSION,
        "started": change_log.now_iso(),
    })
    return target


def remove_runtime_file() -> None:
    """``runtime.json`` löschen – nur, wenn sie von diesem Prozess stammt (nicht die einer neueren Fassung)."""
    target = runtime_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if isinstance(data, dict) and data.get("pid") == os.getpid():
        try:
            target.unlink()
        except OSError:
            pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Lokale Weboberfläche für die Liederdatenbank")
    parser.add_argument("--port", type=int, default=5005)
    parser.add_argument("--no-browser", action="store_true", help="Browser nicht automatisch öffnen")
    parser.add_argument("--after-update", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    url = f"http://127.0.0.1:{args.port}"
    app.config["SONGBRIDGE_PORT"] = args.port  # Host-/Origin-Prüfung (architecture.md 4.4)
    paths.ensure_data_dir()
    _update_on_start(args)
    if args.after_update:  # alte Fassung gibt den Port gerade erst frei
        for _ in range(60):
            if not _port_in_use(args.port):
                break
            time.sleep(0.5)
    if _port_in_use(args.port):  # läuft schon (z. B. zweiter Doppelklick) -> nur Browser öffnen
        print(f"SongBridge läuft bereits auf {url}")
        if not args.no_browser:
            webbrowser.open(url)
        return
    print(f"SongBridge {updater.VERSION} läuft auf {url}  (Beenden: dieses Fenster schließen oder Strg+C)")
    if updater.can_update()[0]:
        threading.Thread(target=_update_loop, args=(5 if args.after_update else 60,), daemon=True).start()
    print(f"Datenordner: {paths.DATA_DIR}")
    print(f"Liederordner: {SONGS_DIR}")
    if not args.no_browser:
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()
    # Ohne Flask-Startbanner/Anfrageprotokoll: das Fenster zeigt nur, was für Benutzer wichtig ist.
    import logging

    import flask.cli
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    flask.cli.show_server_banner = lambda *a, **k: None
    # Port-Datei für den MCP-Server (architecture.md 7.3); bei normalem Ende wieder weg.
    # Nur Komfort für Claude (der Client fällt auf Port 5005 zurück) – darf den Start nie verhindern.
    try:
        write_runtime_file(args.port)
    except OSError as exc:
        print(f"Hinweis: runtime.json konnte nicht geschrieben werden: {exc}")
    atexit.register(remove_runtime_file)
    # Nur lokal erreichbar – Zugangsdaten gehen über diesen Server.
    app.run(host="127.0.0.1", port=args.port, debug=False, threaded=True)


if __name__ == "__main__":
    main()
