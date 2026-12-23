"""Start als Hintergrunddienst der Desktop-App (Electron).

Die App startet `songbridge-backend --desktop --port 0 --token <zufällig> --watch-stdin`:

  * Der Server hört nur auf 127.0.0.1, auf einem freien Port. Sobald er bereit ist, schreibt er genau eine
    Zeile `SONGBRIDGE_READY {"port": 51234}` auf stdout – daran erkennt die App den Port.
  * Jede Anfrage braucht den Zugangsschlüssel als Header `X-SongBridge-Token`. CORS gibt es nur für die
    Oberfläche der App (Herkunft app://songbridge). So kann keine Webseite im Browser die Schnittstelle nutzen.
  * `--watch-stdin`: Die App hält stdin offen. Endet es (App beendet oder abgestürzt), beendet sich auch der
    Dienst – es bleiben keine verwaisten Prozesse zurück.
  * Updates macht die App selbst.
  * Nur für die Entwicklung: `SONGBRIDGE_DEV_ORIGIN=http://localhost:5173` erlaubt zusätzlich diese Herkunft
    (Oberfläche im Browser, `npm run web`). Der Zugangsschlüssel bleibt Pflicht.
"""

from __future__ import annotations

import hmac
import json
import logging
import logging.handlers
import os
import sys
import threading

from flask import Flask, Response, g, jsonify, request
from werkzeug.serving import make_server

from songbridge import paths

APP_ORIGIN = "app://songbridge"
DEV_ORIGIN_ENV = "SONGBRIDGE_DEV_ORIGIN"
TOKEN_HEADER = "X-SongBridge-Token"
READY_PREFIX = "SONGBRIDGE_READY "
BUSY_PATH = "/api/desktop/busy"
# Header, die die Oberfläche lesen darf (Dateiname, Export- und Playlist-Ergebnisse)
EXPOSED_HEADERS = ("Content-Disposition", "X-Export-Failed", "X-Playlist-Notes", "X-Playlist-Items", "X-Report",
                   "X-Font-Replacements", "X-Missing-Fonts")

log = logging.getLogger("songbridge")


def setup_logging() -> None:
    folder = paths.DATA_DIR / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(folder / "backend.log", maxBytes=1_000_000, backupCount=5,
                                                   encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)


def _allowed_origins() -> set[str]:
    dev = os.environ.get(DEV_ORIGIN_ENV, "").strip()
    return {APP_ORIGIN, dev} if dev else {APP_ORIGIN}


def _cors(resp: Response) -> Response:
    origin = request.headers.get("Origin")
    if origin in _allowed_origins():
        resp.headers["Access-Control-Allow-Origin"] = origin
        resp.headers["Access-Control-Allow-Headers"] = f"Content-Type, {TOKEN_HEADER}"
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
        resp.headers["Access-Control-Expose-Headers"] = ", ".join(EXPOSED_HEADERS)
        resp.headers["Vary"] = "Origin"
    return resp


def protect(app: Flask, token: str) -> None:
    """Zugangsschlüssel und CORS für alle Anfragen an `app` einrichten, dazu `/api/desktop/busy`.

    busy: Laufen gerade Anfragen (Playlist bauen, Import …)? Dann wartet „Update installieren und neu starten“.
    """
    active = {"n": 0}
    lock = threading.Lock()

    def same(value: str | None) -> bool:
        return bool(value) and hmac.compare_digest(value.encode(), token.encode())

    @app.before_request
    def _check_token():
        if request.method == "OPTIONS" and request.headers.get("Origin") in _allowed_origins():
            return _cors(Response(status=204))
        if same(request.headers.get(TOKEN_HEADER)):
            if request.path != BUSY_PATH:
                with lock:
                    active["n"] += 1
                g.counted = True
            return None
        return Response("Forbidden", status=403)

    @app.teardown_request
    def _done(_exc):
        if g.pop("counted", False):
            with lock:
                active["n"] -= 1

    @app.get(BUSY_PATH)
    def _busy():
        with lock:
            return jsonify({"busy": active["n"] > 0, "active": active["n"]})

    app.after_request(_cors)


def _watch_stdin() -> None:
    try:
        while sys.stdin.read(4096):
            pass
    except (OSError, ValueError):
        pass
    log.info("App beendet (stdin geschlossen) – Dienst wird beendet.")
    os._exit(0)


def run(app: Flask, port: int, token: str, watch_stdin: bool, version: str = "dev") -> None:
    setup_logging()
    protect(app, token)
    server = make_server("127.0.0.1", port, app, threaded=True)
    log.info("SongBridge-Dienst %s auf Port %s, Daten: %s", version, server.port, paths.DATA_DIR)
    if watch_stdin:
        threading.Thread(target=_watch_stdin, daemon=True).start()
    sys.stdout.write(READY_PREFIX + json.dumps({"port": server.port, "version": version}) + "\n")
    sys.stdout.flush()
    server.serve_forever()
