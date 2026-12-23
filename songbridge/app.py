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
import csv
import io
import tempfile
import json
import os
import random
import shutil
import sys
import threading
import time
import zipfile
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote

import requests
from flask import Flask, jsonify, request, send_file
from werkzeug.exceptions import HTTPException

from songbridge import churchtools as dl
from songbridge import credentials, fonts, i18n, paths, tools
from songbridge.propresenter import export as pro_export
from songbridge.propresenter import playlist
from songbridge.propresenter import sync as pp_sync
from songbridge.songs import songselect
from songbridge.songs.sng import (
    EDITED_KEY,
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

SONGS_DIR = Path(os.environ.get("SONGS_DIR", paths.DATA_DIR / "songs")).resolve()
REPORT_NAME = "fehlende_sng.csv"
try:
    from songbridge.version import __version__ as VERSION  # beim Build geschrieben
except ImportError:  # Quellcode ohne Build
    VERSION = "dev"
APP_SETTINGS_PATH = Path(os.environ.get("APP_SETTINGS", paths.DATA_DIR / "app_settings.json"))
BACKUP_DIR = Path(os.environ.get("PP_BACKUP_DIR", paths.DATA_DIR / "backup"))
# Originalfassung bearbeiteter ChurchTools-Lieder (für „Original wiederherstellen“), gleicher relativer Pfad wie in songs/.
ORIGINALS_DIR = paths.DATA_DIR / "backup" / "originale"
REPLACED_DIR = paths.DATA_DIR / "backup" / "ersetzt"
ALIASES_PATH = paths.DATA_DIR / "pp_aliases.json"  # gelöschte Duplikate -> behaltene Präsentation (für den Abgleich)


def load_aliases() -> dict[str, str]:
    try:
        data = json.loads(ALIASES_PATH.read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}   # beim Hochladen/Erfassen ersetzte Lieder

app = Flask(__name__, static_folder=None)
app.register_blueprint(tools.bp)  # Werkzeuge: PDF/PowerPoint -> Bilder, Video-Download


# ----------------------------------------------------------------------- Hilfen


def song_path(song_id: str) -> Path:
    """Löst eine Lied-ID (relativer Pfad) sicher innerhalb von SONGS_DIR auf."""
    path = (SONGS_DIR / song_id).resolve()
    if not path.is_relative_to(SONGS_DIR) or path.suffix.lower() != ".sng":
        raise ApiFailure("song.badId", 400)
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


class ApiFailure(i18n.Message):
    """Abbruch mitten in einer Anfrage; wird als Fehlerantwort mit Schlüssel ausgeliefert."""

    def __init__(self, code: str, status: int = 400, **params):
        super().__init__(code, **params)
        self.status = status


@app.errorhandler(ApiFailure)
def _api_failure(exc: ApiFailure):
    return error(exc.code, exc.status, **exc.params)


@app.errorhandler(HTTPException)
def _http_failure(exc: HTTPException):
    return error("common.http", exc.code or 500, http=exc.code, name=exc.name)


def error(code: str, status: int = 400, **params):
    """Fehlerantwort: Schlüssel aus songbridge/i18n, Text in der eingestellten Sprache."""
    return jsonify({"error": i18n.payload(code, **params)}), status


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
        return error("song.notFound", 404)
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
        return error("upload.noFile")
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
    return jsonify({"sections": [{"label": l, "lines": by_label[l].lines} for l in song.order if l in by_label],
                    "warnings": warnings, "langCount": song.lang_count,
                    "detected": {"bilingual": detected, "reason": reason}})


@app.post("/api/songs/freetext")
def freetext_create():
    song, warnings = _freetext_song(request.get_json(silent=True) or {})
    if not song.title:
        return error("song.needTitle")
    if not any(s.lines for s in song.sections):
        return error("song.needText")
    if song.ccli and not song.ccli.isdigit():
        return error("song.ccliDigits")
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
        return error("song.notFound", 404)
    old = read_sng(path)
    data = request.get_json(silent=True) or {}
    song, warnings = _freetext_song(data)
    if not song.title:
        return error("song.needTitle")
    if not any(s.lines for s in song.sections):
        return error("song.needText")
    if song.ccli and not song.ccli.isdigit():
        return error("song.ccliDigits")
    song.headers, song.editor = dict(old.headers), old.editor
    if "bilingual" not in data or (data.get("bilingual") and old.lang_count > 2):
        song.lang_count = old.lang_count  # ohne Häkchen-Angabe bzw. bei 3+ Sprachen: wie bisher
    song.headers.pop("LangCount", None)  # kommt aus song.lang_count
    target = path
    if old.manual:
        target = path.parent / f"{dl.safe_filename(song.title)}.sng"
        if target != path and target.exists() and target.name.casefold() != path.name.casefold():
            return error("song.exists", 409, name=target.stem)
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
        return error("song.noOriginal", 404)
    shutil.copy2(backup, path)
    backup.unlink()
    return jsonify({"id": song_id})


@app.delete("/api/songs/<path:song_id>")
def delete_song(song_id: str):
    path = song_path(song_id)
    if not path.exists():
        return error("song.notFound", 404)
    if not is_manual_file(path):
        return error("song.onlyOwn", 403)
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


@app.get("/api/export/settings")
def get_export_settings():
    return jsonify({
        "style": pro_export.load_style().to_dict(),
        "defaults": pro_export.ExportStyle().to_dict(),
        "fonts": pro_export.font_choices(),
    })


@app.put("/api/export/settings")
def put_export_settings():
    style = pro_export.ExportStyle.from_dict(request.get_json(silent=True))
    pro_export.save_style(style)
    return jsonify({"style": style.to_dict()})


@app.post("/api/export/preview")
def export_preview():
    data = request.get_json(silent=True) or {}
    path = song_path(str(data.get("id", "")))
    if not path.exists():
        return error("song.notFound", 404)
    style = _style()
    song = read_sng(path)
    return jsonify({**pro_export.preview(song, style), "style": style.to_dict(),
                    "exportName": pro_export.export_name(path, SONGS_DIR, song, dl.load_index(SONGS_DIR))})


@app.get("/api/export/<fmt>/<path:song_id>")
def export_song(fmt: str, song_id: str):
    """Einzelnes Lied als .pro (Download) oder als .json-Zwischenformat (Ansicht)."""
    path = song_path(song_id)
    if not path.exists():
        return error("song.notFound", 404)
    stem, text, data = _export(path, pro_export.load_style(), dl.load_index(SONGS_DIR))
    if fmt == "pro":
        return send_file(io.BytesIO(data), mimetype="application/octet-stream",
                         as_attachment=True, download_name=f"{stem}.pro")
    if fmt == "json":
        return app.response_class(text, mimetype="text/plain; charset=utf-8")
    return error("song.badFormat")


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


THEMES = ("system", "dark", "light")


def load_app_settings() -> dict:
    """ChurchTools-Adresse, Benutzername, (nur wenn gewünscht) Login-Token, Sprache, Darstellung, Auto-Update."""
    data = {"ct_url": dl.DEFAULT_URL, "ct_user": "", "ct_token": "", "auto_update": True, "language": "",
            "theme": "dark"}
    try:
        saved = json.loads(APP_SETTINGS_PATH.read_text(encoding="utf-8"))
        if isinstance(saved, dict):
            data.update({k: str(saved[k]).strip() for k in data if isinstance(saved.get(k), str)})
            if isinstance(saved.get("auto_update"), bool):
                data["auto_update"] = saved["auto_update"]
    except (OSError, ValueError):
        pass
    if data["language"] not in ("", *i18n.LANGUAGES):
        data["language"] = ""
    if data["theme"] not in THEMES:
        data["theme"] = "dark"
    return data


def save_app_settings(**changes) -> dict:
    changes = {k: v if isinstance(v, bool) else (v or "").strip() for k, v in changes.items()}
    data = {**load_app_settings(), **changes}
    APP_SETTINGS_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        APP_SETTINGS_PATH.chmod(0o600)  # enthält ggf. den Login-Token
    except OSError:
        pass
    return data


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
            key = "ct.autoFailedToken" if kind == "token" else "ct.autoFailedPassword"
            hint = i18n.t("ct.autoTotpHint") if getattr(exc, "code", "") == "ct.totpRequired" else ""
            self.auto_error = i18n.t(key, error=exc) + hint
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
        raise dl.ChurchToolsError("ct.needCredentials")
    client = dl.ChurchToolsClient(url)  # leere Adresse -> ChurchToolsError mit Hinweis
    if token:
        name = client.login_with_token(token)
    else:
        totp = (data.get("totp") or "").strip()
        name = client.login_with_password(user, password, get_totp=lambda: totp)
    return client, name


def _ct_error(exc: Exception, url: str = ""):
    if isinstance(exc, requests.ConnectionError):
        return error("ct.unreachable", 502, url=url)
    if isinstance(exc, requests.Timeout):
        return error("ct.timeout", 504)
    code = getattr(exc, "code", "")
    if code == "ct.notLoggedIn":
        ct.clear()
        return jsonify({"error": i18n.payload("ct.expired"), "needsLogin": True}), 401
    if isinstance(exc, i18n.Message):
        return jsonify({"error": i18n.payload(exc.code, **exc.params), "needsTotp": code == "ct.totpRequired"}), 400
    return error("common.raw", message=str(exc))


def _need_client():
    client = ct.get()
    if client is None:
        return None, (jsonify({"error": i18n.payload("ct.needLogin"), "needsLogin": True}), 401)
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
                    "songsDir": str(SONGS_DIR), "defaultUrl": dl.DEFAULT_URL, "ct": ct.status(),
                    "language": cfg["language"], "theme": cfg["theme"], "autoUpdate": cfg["auto_update"],
                    "version": VERSION})


@app.put("/api/settings")
def put_settings():
    data = request.get_json(silent=True) or {}
    changes = {}
    if isinstance(data.get("ctUrl"), str):
        changes["ct_url"] = data["ctUrl"]
    if isinstance(data.get("ctUser"), str):
        changes["ct_user"] = data["ctUser"]
    if data.get("language") in ("", *i18n.LANGUAGES):
        changes["language"] = data["language"]
    if data.get("theme") in THEMES:
        changes["theme"] = data["theme"]
    if isinstance(data.get("autoUpdate"), bool):
        changes["auto_update"] = data["autoUpdate"]
    if data.get("forgetToken"):
        _forget_login()
    saved = save_app_settings(**changes)
    i18n.set_language(saved["language"])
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
        return error("plan.noAgenda", 404)
    notes = []
    try:
        files = client.event_files(event_id)
    except (dl.ChurchToolsError, requests.RequestException) as exc:
        files = []
        notes.append(i18n.t("plan.filesUnavailable", error=exc))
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
            notes.append(i18n.t("plan.servicesUnavailable", error=exc))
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
    })


def _macros_info(settings) -> dict:
    source, macros, err = playlist.find_macros(settings)
    return {"macrosFile": source, "macros": macros, "macrosError": err}


@app.put("/api/playlist/settings")
def put_playlist_settings():
    settings = playlist.PlaylistSettings.from_dict(request.get_json(silent=True))
    if settings.show_root and not (Path(settings.show_root).expanduser() / "Libraries").is_dir():
        return error("pp.noLibraries", dir=settings.show_root)
    if settings.macros_file:
        try:
            playlist.load_macros(Path(settings.macros_file).expanduser())
        except ValueError as exc:
            return error("pp.macroFile", file=settings.macros_file, error=exc)
    if settings.song_library and not Path(settings.song_library).expanduser().is_dir():
        return error("pp.noFolder", dir=settings.song_library)
    if settings.silence_dir and not Path(settings.silence_dir).expanduser().is_dir():
        return error("pp.noFolder", dir=settings.silence_dir)
    playlist.save_settings(settings)
    return playlist_library()


def _media_files(row: dict, settings: playlist.PlaylistSettings, tmp: Path, font_log: list | None = None) -> list[Path]:
    """Dateien einer Medien-Zeile: Stille-Bilder aus dem Ordner bzw. Datei vom Termin (aus ChurchTools geladen).

    PowerPoint/Keynote wird in eine Folge von JPEGs umgewandelt (playlist.slides_to_images);
    bei .pptx vorher mit ersetzten Schriften (Ersetzungen -> font_log). .pro wird unverändert geladen.
    """
    font_log = [] if font_log is None else font_log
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
        raise RuntimeError(i18n.t("ct.notLoggedInShort"))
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
        if row.get("pptMode") == "pptx" and target.suffix.lower() in playlist.PPTX_EXT:
            # „Als PowerPoint“: für ProPresenter aufbereiten (Hintergrund je Folie als ein Bild, Text bleibt
            # bearbeitbar, Schriften ersetzt und eingepasst). playlist_entries macht daraus einen Platzhalter,
            # die <Name>_propresenter.pptx kommt ins ZIP und wird in ProPresenter als Präsentation importiert.
            return [_prepare_pptx(target, font_log)]
        if target.suffix.lower() == ".pptx" and fonts.load_settings()["auto_replace"]:
            # Fehlende Schriften vor dem Umwandeln ersetzen, damit LibreOffice/PowerPoint die Ersatzschrift rendert
            fixed = target.with_name(target.stem + ".fonts.pptx")
            try:
                changes = fonts.fix_pptx(target, fixed)
            except (OSError, zipfile.BadZipFile):
                changes = []
            if changes:
                font_log.append((target.stem, changes))
                fixed.replace(target)
            else:
                fixed.unlink(missing_ok=True)
        return playlist.slides_to_images(target, target.parent / "Folien")
    return [target]


def _prepare_pptx(src: Path, font_log: list) -> Path:
    """PowerPoint aus dem Ablaufplan wie im Werkzeug für ProPresenter aufbereiten -> <Name>_propresenter.pptx."""
    from songbridge import pptx_prep
    opts = pptx_prep.Options.load()
    if not opts.font_map:
        opts.font_map = fonts.load_settings()["overrides"]
    dst = pptx_prep.output_path(src, opts)
    try:
        rep = pptx_prep.prepare(src, dst, opts, log=lambda m: None)
    except (OSError, zipfile.BadZipFile, KeyError, ValueError) as exc:
        raise RuntimeError(f"PowerPoint konnte nicht aufbereitet werden ({exc})") from exc
    changes = [{"from": m["name"], "to": m["replacement"], "slides": len(m["slides"])} for m in rep.missing]
    if changes:
        font_log.append((src.stem, changes))
    return dst


@app.post("/api/playlist")
def make_playlist():
    """Zeilen aus der Oberfläche -> .proPlaylist (Download). body: {name, items: [{type, title, include, rel}]}"""
    data = request.get_json(silent=True) or {}
    name = " ".join((data.get("name") or "").split()) or "Ablaufplan"
    rows = data.get("items") or []
    if not isinstance(rows, list) or not rows:
        return error("plan.empty")
    settings, root, docs = _library()
    if isinstance(data.get("settings"), dict):
        # Ordner nur aus den gespeicherten Einstellungen, nicht aus dem Request
        settings = playlist.PlaylistSettings.from_dict({**settings.to_dict(), **data["settings"],
                                                        "silence_dir": settings.silence_dir})
    fix_fonts = fonts.load_settings()["auto_replace"]
    font_log: list = []   # [(Datei, [{from, to, reason, count}])]
    with tempfile.TemporaryDirectory(prefix="ablaufplan-") as tmp:
        entries, notes = playlist.playlist_entries(rows, settings, {d.rel: d for d in docs},
                                                   lambda row: _media_files(row, settings, Path(tmp), font_log))
        if not entries:
            return error("plan.noneSelected")
        bundle: dict = {}
        doc = playlist.build_playlist(name, entries, root, bundle, settings.embed_songs, fix_fonts, font_log)
        body = playlist.to_proplaylist(doc, bundle)
        filename = f"{dl.safe_filename(name)}.proPlaylist"
        pptx = [e["pptx"] for e in entries if e.get("pptx")]
        if pptx:
            # PowerPoints „als PowerPoint“: ZIP mit Playlist + aufbereiteten .pptx (ProPresenter importiert sie)
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(filename, body)
                taken: set[str] = set()
                for f in pptx:
                    arc, n = f.name, 2
                    while arc.casefold() in taken:
                        arc, n = f"{f.stem} ({n}){f.suffix}", n + 1
                    taken.add(arc.casefold())
                    zf.write(f, f"PowerPoint/{arc}")
            body, filename = buf.getvalue(), f"{dl.safe_filename(name)}.zip"
            notes.append(i18n.t("plan.pptxNote", count=len(pptx)))
    for doc_name, changes in font_log:
        for c in changes:
            if "slides" in c:
                notes.append(i18n.t("plan.fontMissing", source=c["from"], target=c["to"], count=c["slides"], doc=doc_name))
            else:
                notes.append(i18n.t("plan.fontReplaced", source=c["from"], target=c["to"], count=c["count"], doc=doc_name))
    resp = send_file(io.BytesIO(body), mimetype="application/octet-stream", as_attachment=True,
                     download_name=filename)
    resp.headers["X-Playlist-Items"] = str(len(entries))
    resp.headers["X-Playlist-Notes"] = quote(json.dumps(notes, ensure_ascii=False))
    return resp


# ------------------------------------------------------------------------ Schriften


def _fonts_json() -> dict:
    fams = fonts.installed_families()
    return {"installedCount": len(fams), "installed": fams, "settings": fonts.load_settings()}


@app.get("/api/fonts")
def fonts_info():
    """Installierte Schriften + Einstellungen (automatisch ersetzen, eigene Zuordnungen)."""
    return jsonify(_fonts_json())


@app.put("/api/fonts/settings")
def fonts_settings():
    """body: {auto_replace?: bool, overrides?: {fehlende Schrift: Ersatz}}"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error("common.badRequest")
    cur = fonts.load_settings()
    if "auto_replace" in data:
        if not isinstance(data["auto_replace"], bool):
            return error("fonts.badAuto")
        cur["auto_replace"] = data["auto_replace"]
    if "overrides" in data:
        if not isinstance(data["overrides"], dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in data["overrides"].items()):
            return error("fonts.badOverrides")
        cur["overrides"] = data["overrides"]
    fonts.save_settings(cur)
    return jsonify(_fonts_json())


@app.post("/api/fonts/scan")
def fonts_scan():
    """Verwendete Schriften in den Präsentationen der ProPresenter-Bibliothek (fehlende zuerst)."""
    _, root, docs = _library()
    return jsonify({"fonts": fonts.scan_library(root) if root else [], "files": len(docs)})


@app.post("/api/fonts/fix")
def fonts_fix():
    """Fehlende Schriften in den Bibliotheksdateien ersetzen (Originale vorher nach BACKUP_DIR/schriften/<Zeit>/).
    body: {fonts: [Name, …] | null} – nur diese fehlenden Schriften (null = alle)."""
    data = request.get_json(silent=True) or {}
    names = data.get("fonts")
    if names is not None and (not isinstance(names, list) or not all(isinstance(n, str) for n in names)):
        return error("fonts.badList")
    _, root, _docs = _library()
    if not root:
        return error("pp.noShowFolder")
    root_real = root.resolve()
    mapping = fonts.load_settings()["overrides"]
    wanted = {fonts.norm_family(n) for n in names} if names is not None else None
    stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
    backup = BACKUP_DIR / "schriften" / stamp
    changed, summary = 0, {}
    for path in fonts.library_files_with(root, names):
        try:
            real = path.resolve()
            real.relative_to(root_real)   # nie außerhalb des Arbeitsordners schreiben
            raw = path.read_bytes()
        except (OSError, ValueError):
            continue
        new, changes = fonts.fix_pro_bytes(raw, mapping, wanted)
        if not changes:
            continue
        dest = backup / real.relative_to(root_real)
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(real, dest)
            real.write_bytes(new)
        except OSError as exc:
            return error("fonts.writeFailed", 500, name=path.name, error=exc)
        changed += 1
        for c in changes:
            agg = summary.setdefault(c["from"], {**c, "count": 0})
            agg["count"] += c["count"]
    return jsonify({"changed": changed, "replacements": list(summary.values()),
                    "backup": str(backup) if changed else ""})


@app.post("/api/fonts/install")
def fonts_install():
    """In einer .pptx eingebettete, auf diesem Computer fehlende Schriften installieren (nur auf Klick des Benutzers).
    Formular: file, fonts (JSON-Liste der Familien). -> {installed: [Name, …]}"""
    from songbridge.pptx_prep.embedded import EmbeddedFonts
    from songbridge.pptx_prep.ooxml import Package
    f = request.files.get("file")
    if f is None or not f.filename:
        return error("upload.none")
    try:
        names = json.loads(request.form.get("fonts") or "")
    except ValueError:
        names = None
    if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names):
        return error("fonts.badList")
    with tempfile.TemporaryDirectory(prefix="schriften-") as tmp:
        src = Path(tmp) / "in.pptx"
        f.save(src)
        try:
            embedded = EmbeddedFonts(Package.load(src))
        except (zipfile.BadZipFile, KeyError):
            return error("pptx.broken")
    done = []
    for name in names:
        if fonts.is_installed(name):
            continue
        files = embedded.installable(name)
        try:
            for data in files:
                fonts.install(data)
        except OSError as exc:
            return error("fonts.installFailed", 500, name=name, error=exc)
        if files:
            done.append(name)
    if not done:
        return error("fonts.notInstallable")
    return jsonify({"installed": done})


@app.post("/api/fonts/convert")
def fonts_convert():
    """Einzelne .pro/.pptx hochladen -> Datei mit ersetzten Schriften (Download, gleicher Name).
    Header X-Font-Replacements: URL-codierte JSON-Liste [{from, to, reason, count}]."""
    f = request.files.get("file")
    if f is None or not f.filename:
        return error("upload.none")
    name = Path(f.filename).name
    ext = Path(name).suffix.lower()
    if ext not in (".pro", ".pptx"):
        return error("fonts.onlyProPptx")
    mapping = fonts.load_settings()["overrides"]
    if ext == ".pro":
        body, changes = fonts.fix_pro_bytes(f.read(), mapping)
    else:
        with tempfile.TemporaryDirectory(prefix="schriften-") as tmp:
            src, dst = Path(tmp) / "in.pptx", Path(tmp) / "out.pptx"
            f.save(src)
            try:
                changes = fonts.fix_pptx(src, dst, mapping)
            except (OSError, zipfile.BadZipFile):
                return error("pptx.broken")
            body = dst.read_bytes()
    resp = send_file(io.BytesIO(body), mimetype="application/octet-stream", as_attachment=True, download_name=name)
    resp.headers["X-Font-Replacements"] = quote(json.dumps(changes, ensure_ascii=False))
    return resp


@app.post("/api/pptx/propresenter")
def pptx_for_propresenter():
    """PowerPoint für den ProPresenter-Import vorbereiten (Hintergrund je Folie als ein Bild, Text bleibt
    bearbeitbar, fehlende Schriften ersetzt und eingepasst). Download: <Name>_propresenter.pptx.
    Header X-Report: URL-codierter Bericht (Text, Deutsch); X-Missing-Fonts: URL-codiertes JSON
    [{name, replacement, slides, installable}] der sichtbar ersetzten Schriften."""
    from songbridge import pptx_prep
    f = request.files.get("file")
    if f is None or not f.filename:
        return error("upload.none")
    name = Path(f.filename).name
    if Path(name).suffix.lower() != ".pptx":
        return error("pptx.onlyPptx")
    opts = pptx_prep.Options.load()
    if not opts.font_map:
        opts.font_map = fonts.load_settings()["overrides"]
    with tempfile.TemporaryDirectory(prefix="propresenter-") as tmp:
        src = Path(tmp) / name
        f.save(src)
        dst = pptx_prep.output_path(src, opts)
        try:
            rep = pptx_prep.prepare(src, dst, opts, log=lambda m: None)
        except (zipfile.BadZipFile, KeyError) as exc:
            return error("pptx.brokenDetail", error=exc)
        except Exception as exc:  # noqa: BLE001 – verständliche Meldung statt 500
            return error("pptx.failed", 500, error=exc)
        body = dst.read_bytes()
    resp = send_file(io.BytesIO(body), mimetype="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                     as_attachment=True, download_name=dst.name)
    resp.headers["X-Report"] = quote(rep.text())
    resp.headers["X-Missing-Fonts"] = quote(json.dumps(
        [{k: m[k] for k in ("name", "replacement", "slides", "installable")} for m in rep.missing], ensure_ascii=False))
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
            return error("import.running", 409)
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
    summary = {"ok": False}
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
            return error("import.running", 409)
        plan = job.plan
        if plan is None:
            return error("import.checkFirst", 409)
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
    """Doppelte Präsentationen (gleicher Liedtext) und gleiche Namen mit anderem Text, jeweils mit Textvergleich."""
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
            return error("dupes.badFile", file=raw)
        paths.append(p)
    if not paths:
        return error("dupes.noneSelected")
    moved, failed, folder = pp_sync.delete_to_backup(paths, BACKUP_DIR)
    # Merken, welche Datei statt der gelöschten behalten wurde – sonst meldet der Abgleich das Lied als fehlend.
    aliases = load_aliases()
    for pair in data.get("aliases") or []:
        deleted, kept = Path(str(pair.get("deleted") or "")), Path(str(pair.get("kept") or ""))
        if deleted.name and kept.name and playlist.nfc(deleted.name) in moved and kept.is_file():
            aliases[pp_sync.alias_key(deleted.stem)] = playlist.nfc(kept.name)
            aliases[pp_sync.alias_key(pp_sync.base_title(deleted.stem))] = playlist.nfc(kept.name)
    if aliases:
        ALIASES_PATH.write_text(json.dumps(aliases, indent=1, ensure_ascii=False, sort_keys=True), encoding="utf-8")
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
        return error("sync.noneSelected")
    pp_dir = _pp_dir()
    if not pp_dir or not pp_dir.is_dir():
        return error("sync.noLibrary")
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
        return error("sync.nothing") if not skipped else error("common.raw", message="; ".join(skipped))
    written, failed, backup = pp_sync.write_to_library(chosen, pp_dir, pro_export.load_style(), index,
                                                       SONGS_DIR, targets, BACKUP_DIR)
    return jsonify({"written": written, "failed": failed + skipped, "dir": str(pp_dir),
                    "backup": str(backup) if backup else ""})


@app.get("/api/config")
def config():
    return jsonify({"defaultUrl": dl.DEFAULT_URL, "songsDir": str(SONGS_DIR), "version": VERSION})


def main() -> None:
    """Startet den Dienst für die Desktop-App. Die App übergibt Port, Zugangsschlüssel und --watch-stdin."""
    parser = argparse.ArgumentParser(description="SongBridge-Dienst (wird von der SongBridge-App gestartet)")
    parser.add_argument("--desktop", action="store_true", help="Als Hintergrunddienst der Desktop-App starten")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--token", default="", help="Zugangsschlüssel (mindestens 16 Zeichen)")
    parser.add_argument("--watch-stdin", action="store_true", help="Beenden, sobald stdin endet")
    args = parser.parse_args()
    if len(args.token) < 16:
        parser.error("Bitte die SongBridge-App starten (der Dienst braucht --token mit mindestens 16 Zeichen).")
    paths.ensure_data_dir()
    i18n.set_language(load_app_settings()["language"])
    from songbridge import desktop
    desktop.run(app, args.port, args.token, args.watch_stdin, VERSION)


if __name__ == "__main__":
    main()
