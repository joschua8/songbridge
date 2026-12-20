"""Werkzeuge: eigenständige Hilfsfunktionen (Folien -> Bilder/Präsentation, YouTube-Download).

Routen (alle unter /api/tools):
  GET  /info                      Verfügbarkeit von yt-dlp, ffmpeg, LibreOffice; Download-Ordner
  POST /slides                    PDF/PowerPoint/Keynote -> Bilder (ZIP) oder ProPresenter-Präsentation (.pro)
  POST /youtube                   Video-/Audio-Download starten (yt-dlp) -> {"jobId"}
  GET  /youtube/<id>              Stand des Downloads
  GET  /youtube/<id>/file         fertige Datei herunterladen
  POST /youtube/<id>/reveal       Ordner im Finder/Explorer öffnen

Folien als .pro: ProPresenter verweist auf Medien in einer .pro über absolute Pfade. Deshalb werden die Bilder
dauerhaft unter DATA_DIR/medien/<Name>/Media/Assets/ gespeichert und die Präsentation (media_presentation) zeigt
darauf; zurückgegeben wird nur die .pro-Datei (Import in ProPresenter: Datei > Importieren). Der Ordner muss
auf dem Rechner bleiben, auf dem ProPresenter läuft.

Hinweis zum YouTube-Download: Nutzer sind selbst dafür verantwortlich, die Nutzungsbedingungen von YouTube und das
Urheberrecht zu beachten (nur eigene oder lizenzierte Inhalte herunterladen).
yt-dlp wird erst beim ersten Gebrauch importiert, damit SongBridge auch ohne das Paket startet.
"""

from __future__ import annotations

import io
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid
import zipfile
from pathlib import Path
from urllib.parse import quote

from flask import Blueprint, jsonify, request, send_file

from songbridge import i18n
from songbridge.paths import DATA_DIR
from songbridge.propresenter import playlist

bp = Blueprint("tools", __name__, url_prefix="/api/tools")

MAX_UPLOAD = 200 * 1024 * 1024
SLIDE_SUFFIXES = {".pdf", ".pptx", ".ppt", ".key"}
JOB_LIMIT = 20


def _error(code: str, status: int = 400, **params):
    return jsonify({"error": i18n.payload(code, **params)}), status


def download_dir() -> Path:
    return DATA_DIR / "Downloads"


def _safe_name(name: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", name).strip(" .")
    return name or "Folien"


# ------------------------------------------------------------------ Verfügbarkeit

def find_ffmpeg() -> str | None:
    for cand in (shutil.which("ffmpeg"), "/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg",
                 r"C:\ffmpeg\bin\ffmpeg.exe", r"C:\Program Files\ffmpeg\bin\ffmpeg.exe"):
        if cand and Path(cand).exists():
            return cand
    return None


def _ytdlp():
    """yt-dlp-Modul oder None (nicht installiert / nicht ladbar)."""
    try:
        import yt_dlp
        return yt_dlp
    except Exception:  # noqa: BLE001 – fehlendes Paket oder kaputte Installation
        return None


@bp.get("/info")
def info():
    yt = _ytdlp()
    version = None
    if yt is not None:
        try:
            version = yt.version.__version__
        except Exception:  # noqa: BLE001
            version = None
    return jsonify({"ytdlp": yt is not None, "ytdlpVersion": version,
                    "ffmpeg": find_ffmpeg() is not None, "soffice": playlist.find_soffice() is not None,
                    "downloadDir": str(download_dir())})


# ------------------------------------------------------------------ Folien -> Bilder

@bp.post("/slides")
def slides():
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return _error("tools.needFile")
    suffix = Path(upload.filename).suffix.lower()
    if suffix not in SLIDE_SUFFIXES:
        return _error("tools.badType")
    output = (request.form.get("output") or "zip").lower()
    if output not in ("zip", "pro"):
        return _error("tools.badOutput")
    try:
        width = max(640, min(3840, int(request.form.get("width") or 1920)))
    except ValueError:
        return _error("tools.badWidth")
    if (request.content_length or 0) > MAX_UPLOAD + 1024 * 1024:
        return _error("tools.tooLarge")

    stem = _safe_name(Path(upload.filename).stem)
    with tempfile.TemporaryDirectory(prefix="songbridge-folien-") as tmp:
        tmp_dir = Path(tmp)
        src = tmp_dir / f"{stem}{suffix}"
        upload.save(src)
        if src.stat().st_size > MAX_UPLOAD:
            return _error("tools.tooLarge")
        out_dir = tmp_dir / "bilder"
        try:
            if suffix == ".pdf":
                images = playlist.pdf_to_images(src, out_dir, stem, width)
            else:
                images = playlist.slides_to_images(src, out_dir)
                if width != 1920:
                    # Umweg über das PDF, das slides_to_images ablegt, ist nicht garantiert -> Bilder neu skalieren
                    images = _rescale(images, width)
        except RuntimeError as exc:
            return _error("tools.convertFailed", 500, error=exc)
        except Exception as exc:  # noqa: BLE001 – defekte Dateien lösen verschiedenste Fehler aus
            return _error("tools.readFailed", 400, error=exc)

        if output == "zip":
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:
                for img in images:
                    zf.write(img, img.name)
            buf.seek(0)
            return send_file(buf, mimetype="application/zip", as_attachment=True,
                             download_name=f"{stem} – Bilder.zip")

        # ProPresenter-Präsentation: Bilder dauerhaft ablegen, .pro verweist per absolutem Pfad darauf
        try:
            root = DATA_DIR / "medien" / stem
            assets = root / "Media" / "Assets"
            if root.exists():
                shutil.rmtree(root)
            assets.mkdir(parents=True)
            media = []
            for img in images:
                shutil.copyfile(img, assets / img.name)
                media.append((assets / img.name, img.name))
            pres = playlist.media_presentation(stem, media, root)
            data = pres.SerializeToString()
        except Exception as exc:  # noqa: BLE001
            return _error("tools.proFailed", 500, error=exc)
        resp = send_file(io.BytesIO(data), mimetype="application/octet-stream", as_attachment=True,
                         download_name=f"{stem}.pro")
        # HTTP-Header sind latin-1: Hinweis prozentkodiert (UTF-8), die Oberfläche zeigt ihn mit decodeURIComponent
        hint = f"Die Bilder liegen dauerhaft in {root} – diesen Ordner nicht löschen."
        resp.headers["X-Hint"] = quote(hint, safe=" /:\\")
        return resp


def _rescale(images: list[Path], width: int) -> list[Path]:
    import pymupdf
    for img in images:
        pix = pymupdf.Pixmap(str(img))
        if pix.width == width:
            continue
        zoom = width / pix.width
        small = pymupdf.Pixmap(pix, int(pix.width * zoom), int(pix.height * zoom), None)
        small.save(img, jpg_quality=90)
    return images


# ------------------------------------------------------------------ YouTube / Video-Download

_jobs: dict[str, dict] = {}
_jobs_lock = threading.Lock()


def _friendly_error(exc: Exception) -> str:
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(exc)).replace("ERROR: ", "").strip()
    low = text.lower()
    if any(k in low for k in ("unable to download", "urlopen error", "name or service", "getaddrinfo", "timed out",
                              "connection", "proxy", "tunnel", "network is unreachable")):
        return i18n.t("yt.noConnection")
    if "unsupported url" in low:
        return i18n.t("yt.unsupported")
    if "private video" in low or "sign in" in low:
        return i18n.t("yt.private")
    if "video unavailable" in low or "not available" in low:
        return i18n.t("yt.unavailable")
    if "ffmpeg" in low:
        return i18n.t("yt.needFfmpeg")
    return i18n.t("yt.failed", error=text[:300])


def _format_for(mode: str, quality: str, has_ffmpeg: bool) -> str:
    if mode == "audio":
        return "ba[ext=m4a]/ba"
    h = quality if quality in ("1080", "720") else None
    cond = f"[height<={h}]" if h else ""
    if has_ffmpeg:
        return f"bv*{cond}[ext=mp4]+ba[ext=m4a]/b{cond}[ext=mp4]/b{cond}"
    return f"b[ext=mp4]{cond}/b[ext=mp4]/b"


def _run_job(job_id: str, url: str, mode: str, quality: str) -> None:
    job = _jobs[job_id]
    yt = _ytdlp()
    if yt is None:
        job.update(status="error", error="yt-dlp ist nicht installiert (pip install yt-dlp).")
        return
    ffmpeg = find_ffmpeg()
    out = download_dir()
    try:
        out.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        job.update(status="error", error=f"Der Download-Ordner kann nicht angelegt werden: {exc}")
        return

    def hook(d: dict) -> None:
        info_ = d.get("info_dict") or {}
        if info_.get("title"):
            job["title"] = info_["title"]
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if total:
                job["progress"] = min(99, round(d.get("downloaded_bytes", 0) * 100 / total))
            speed, eta = d.get("speed"), d.get("eta")
            job["speed"] = round(speed) if speed else None
            job["eta"] = int(eta) if eta is not None else None
        elif d.get("status") == "finished":
            job["progress"] = 99
            if d.get("filename"):
                job["path"] = d["filename"]

    class _Quiet:
        def debug(self, msg): pass
        def info(self, msg): pass
        def warning(self, msg): pass
        def error(self, msg): pass

    opts = {
        "format": _format_for(mode, quality, ffmpeg is not None),
        "outtmpl": str(out / "%(title).120B [%(id)s].%(ext)s"),
        "restrictfilenames": False,
        "windowsfilenames": True,
        "noplaylist": True,
        "progress_hooks": [hook],
        "logger": _Quiet(),
        "noprogress": True,
        "socket_timeout": 30,
        "retries": 3,
    }
    if ffmpeg:
        opts["ffmpeg_location"] = ffmpeg
        if mode == "video":
            opts["merge_output_format"] = "mp4"
    job["status"] = "running"
    try:
        with yt.YoutubeDL(opts) as ydl:
            result = ydl.extract_info(url, download=True)
            if result and result.get("entries"):
                result = next(iter(result["entries"]), None)
            if not result:
                raise RuntimeError("Es wurde kein Video gefunden.")
            job["title"] = result.get("title") or job["title"]
            final = None
            for item in result.get("requested_downloads") or []:
                final = item.get("filepath") or final
            final = final or result.get("filepath") or ydl.prepare_filename(result)
        path = Path(final)
        if not path.exists():
            # Endung nach dem Zusammenfügen kann abweichen
            alts = sorted(path.parent.glob(glob_escape(path.stem) + ".*"))
            path = alts[0] if alts else path
        if not path.exists():
            raise RuntimeError("Die heruntergeladene Datei wurde nicht gefunden.")
        job.update(status="done", progress=100, path=str(path), filename=path.name, speed=None, eta=0)
    except Exception as exc:  # noqa: BLE001 – yt-dlp wirft viele Fehlerarten
        job.update(status="error", error=_friendly_error(exc), speed=None, eta=None)


def glob_escape(text: str) -> str:
    return re.sub(r"([\[\]*?])", r"[\1]", text)


def _public(job: dict) -> dict:
    return {k: job.get(k) for k in ("id", "status", "progress", "title", "filename", "path", "error", "speed", "eta")}


@bp.post("/youtube")
def youtube_start():
    body = request.get_json(silent=True) or {}
    url = str(body.get("url") or "").strip()
    if not re.match(r"^https?://\S+$", url, re.IGNORECASE):
        return _error("yt.badUrl")
    mode = body.get("mode") or "video"
    quality = str(body.get("quality") or "best")
    if mode not in ("video", "audio"):
        return _error("yt.badMode")
    if quality not in ("best", "1080", "720"):
        return _error("yt.badQuality")
    if _ytdlp() is None:
        return _error("yt.missing", 500)
    with _jobs_lock:
        if any(j["status"] in ("queued", "running") for j in _jobs.values()):
            return _error("yt.busy", 409)
        job_id = uuid.uuid4().hex[:12]
        _jobs[job_id] = {"id": job_id, "status": "queued", "progress": 0, "title": None, "filename": None,
                         "path": None, "error": None, "speed": None, "eta": None}
        for old in [k for k in _jobs if k != job_id][:max(0, len(_jobs) - JOB_LIMIT)]:
            _jobs.pop(old, None)
    threading.Thread(target=_run_job, args=(job_id, url, mode, quality), daemon=True).start()
    return jsonify({"jobId": job_id})


def _job_or_404(job_id: str):
    job = _jobs.get(job_id)
    return (job, None) if job else (None, _error("yt.notFound", 404))


@bp.get("/youtube/<job_id>")
def youtube_status(job_id: str):
    job, err = _job_or_404(job_id)
    return err or jsonify(_public(job))


@bp.get("/youtube/<job_id>/file")
def youtube_file(job_id: str):
    job, err = _job_or_404(job_id)
    if err:
        return err
    if job["status"] != "done" or not job.get("path") or not Path(job["path"]).is_file():
        return _error("yt.notReady", 404)
    return send_file(job["path"], as_attachment=True, download_name=Path(job["path"]).name)


@bp.post("/youtube/<job_id>/reveal")
def youtube_reveal(job_id: str):
    job, err = _job_or_404(job_id)
    if err:
        return err
    path = Path(job["path"]) if job.get("path") else None
    if path is None or not path.exists():
        return _error("yt.gone", 404)
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(path)])
        elif sys.platform.startswith("win"):
            subprocess.Popen(["explorer", f"/select,{path}"])
    except OSError as exc:
        return _error("tools.revealFailed", 500, error=exc)
    return jsonify({"ok": True})
