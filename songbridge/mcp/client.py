"""HTTP client of the MCP server for the local SongBridge API (docs/architecture.md 7.3, AK-2.6).

The MCP server (`SongBridge --mcp`) is a separate process without Flask; every tool talks to the running
SongBridge over `http://127.0.0.1:<port>`. This module finds that instance and turns every failure into
a German text Claude can pass on – never a Python traceback.

URL discovery, first match wins:

1. `SONGBRIDGE_URL` (tests, unusual setups) – used as is, no fallback.
2. `DATA_DIR/runtime.json` `{port, pid, version, apiVersion, started}` written by the running SongBridge.
   It may be stale (crash, killed process): a dead `pid` or a refused connection falls through.
3. `http://127.0.0.1:5005` (the default port).

Each candidate must identify itself via `GET /api/config` (`app == "SongBridge"`, known `apiVersion`).
Every request carries `X-SongBridge-Client: mcp/<version>` (the server marks changes as “by Claude”) and
never an `Origin` header (the API guard lets clients without Origin through). Proxies from the
environment are ignored – the API is loopback only. Timeouts are short so Claude never hangs.

Failures raise `SongBridgeError` (a `ToolError`, so a tool handler can simply let it propagate):

| kind | when | text |
|---|---|---|
| `not_running` | connection refused, nothing found | MSG_NOT_RUNNING |
| `starting` | fresh `runtime.json` but no answer yet, or an update is installing | MSG_STARTING |
| `timeout` | SongBridge accepted the connection but did not answer in time | MSG_TIMEOUT |
| `restart_claude` | `apiVersion` newer than this client knows | MSG_RESTART_CLAUDE |
| `update_songbridge` | SongBridge too old for this client | MSG_UPDATE_SONGBRIDGE |
| `wrong_app` | another program answers on the port | MSG_WRONG_APP |
| `api` / `not_found` / `conflict` | HTTP 4xx / 404 / 409 | the API's own `error` text (+ details) |
| `server` | HTTP 5xx | the API's `error` text or MSG_SERVER_ERROR |
| `bad_response` | answer is not the expected JSON | MSG_BAD_RESPONSE |
"""

from __future__ import annotations

import html
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from http.client import HTTPException, HTTPResponse
from pathlib import Path
from typing import Any

from songbridge import paths
from songbridge.mcp.protocol import ToolError

JsonDict = dict[str, Any]

ENV_URL = "SONGBRIDGE_URL"
RUNTIME_NAME = "runtime.json"
DEFAULT_URL = "http://127.0.0.1:5005"
CLIENT_HEADER = "X-SongBridge-Client"
APP_NAME = "SongBridge"
# API versions this client understands (GET /api/config → apiVersion, songbridge/app.py API_VERSION).
SUPPORTED_API_VERSIONS: tuple[int, ...] = (1,)

REQUEST_TIMEOUT = 10.0   # seconds per request (architecture.md 7.3)
CONNECT_TIMEOUT = 3.0    # identity check while looking for SongBridge
STARTING_WINDOW = 90.0   # runtime.json younger than this, but no answer → “startet gerade”
IDENTITY_TTL = 30.0      # re-check identity/apiVersion after this many seconds

MSG_NOT_RUNNING = "SongBridge ist nicht gestartet. Bitte SongBridge öffnen und es dann erneut versuchen."
MSG_STARTING = ("SongBridge startet gerade (oder installiert ein Update). Bitte in einer Minute erneut "
                "versuchen.")
MSG_TIMEOUT = ("SongBridge hat nicht rechtzeitig geantwortet. Bitte kurz warten und es erneut versuchen – "
               "möglicherweise wurde die Aktion trotzdem ausgeführt.")
MSG_RESTART_CLAUDE = "SongBridge wurde aktualisiert – bitte Claude neu starten."
MSG_UPDATE_SONGBRIDGE = ("Diese SongBridge-Version ist zu alt für Claude. Bitte SongBridge aktualisieren "
                         "(Einstellungen → Updates) und es dann erneut versuchen.")
MSG_WRONG_APP = ("Unter {url} antwortet ein anderes Programm, nicht SongBridge. Bitte SongBridge öffnen und es "
                 "dann erneut versuchen.")
MSG_SERVER_ERROR = "SongBridge hat einen internen Fehler gemeldet (HTTP {status}). Bitte erneut versuchen."
MSG_BAD_RESPONSE = "SongBridge hat eine unerwartete Antwort geschickt. Bitte SongBridge neu starten."
MSG_NOT_SUPPORTED = ("Diese Funktion kennt die laufende SongBridge nicht – bitte SongBridge aktualisieren "
                     "und Claude neu starten.")
MSG_MORE_DETAILS = "… und {n} weitere."


def _client_version() -> str:
    try:
        from songbridge.version import __version__  # type: ignore[import-not-found,unused-ignore]  # build
    except ImportError:
        return "dev"
    return str(__version__)


CLIENT_VERSION = _client_version()


class SongBridgeError(ToolError):
    """A request to SongBridge failed; ``str(exc)`` is the German text for the user (see module doc).

    ``status``: HTTP status (0 without an answer). ``errors``: the API's ``errors`` list (field errors)
    or ``details`` (bundle errors). ``data``: the whole JSON answer, e.g. ``paths`` of an undo conflict
    or ``currentRev`` of a stale import.
    """

    def __init__(self, kind: str, message: str, *, status: int = 0, errors: Sequence[Any] = (),
                 data: Mapping[str, Any] | None = None) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.status = status
        self.errors = list(errors)
        self.data: JsonDict = dict(data or {})

    @property
    def conflict(self) -> bool:
        return self.kind == "conflict"


@dataclass(frozen=True)
class RuntimeInfo:
    """Content of ``runtime.json`` (only what the client needs)."""

    port: int
    pid: int | None
    started: datetime | None
    api_version: int | None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def age(self, now: float) -> float | None:
        return None if self.started is None else now - self.started.timestamp()


@dataclass(frozen=True)
class Response:
    status: int
    headers: Mapping[str, str]
    body: bytes

    def json(self) -> Any:
        return json.loads(self.body.decode("utf-8"))


@dataclass(frozen=True)
class BundleExport:
    """``GET /api/config-bundle/export``: the file and the summary header."""

    filename: str
    content: bytes
    summary: JsonDict = field(default_factory=dict)


# ------------------------------------------------------------------------------ discovery helpers


def read_runtime(data_dir: Path) -> RuntimeInfo | None:
    """``runtime.json`` of ``data_dir``, or None when missing/unreadable/implausible."""
    try:
        raw = json.loads((data_dir / RUNTIME_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    port = raw.get("port")
    if not isinstance(port, int) or isinstance(port, bool) or not 0 < port < 65536:
        return None
    pid = raw.get("pid")
    started: datetime | None = None
    if isinstance(raw.get("started"), str):
        try:
            started = datetime.fromisoformat(raw["started"].replace("Z", "+00:00"))
            if started.tzinfo is None:
                started = started.astimezone()
        except ValueError:
            started = None
    api = raw.get("apiVersion")
    return RuntimeInfo(
        port=port,
        pid=pid if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0 else None,
        started=started,
        api_version=api if isinstance(api, int) and not isinstance(api, bool) else None,
    )


def pid_alive(pid: int) -> bool:
    """Does a process with this id exist? (Never sends a signal on Windows: os.kill(pid, 0) is Ctrl+C there.)"""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # exists, belongs to someone else
        return True
    except OSError:
        return False
    return True


def _html_text(body: bytes) -> str:
    """Message of a Flask/werkzeug HTML error page (``abort(400, "…")``), else ""."""
    text = body.decode("utf-8", "replace")
    match = re.search(r"<p>(.*?)</p>", text, re.S)
    return html.unescape(re.sub(r"<[^>]+>", "", match.group(1))).strip() if match else ""


def _is_refused(exc: BaseException) -> bool:
    """Connection refused: the request never reached a server (safe to send again)."""
    reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
    return isinstance(reason, ConnectionRefusedError)


def _is_timeout(exc: BaseException) -> bool:
    reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
    return isinstance(reason, TimeoutError | socket.timeout)


# ----------------------------------------------------------------------------------- the client


class SongBridgeClient:
    """Talks to the running SongBridge. One instance lives as long as the MCP server.

    The found URL is remembered; when it stops answering (SongBridge restarted on another port, update)
    the client looks again once before giving up.
    """

    def __init__(self, url: str | None = None, *, data_dir: Path | None = None,
                 timeout: float = REQUEST_TIMEOUT, connect_timeout: float = CONNECT_TIMEOUT,
                 env: Mapping[str, str] | None = None, clock: Callable[[], float] = time.time) -> None:
        self._fixed_url = url.rstrip("/") if url else None
        self._data_dir = data_dir
        self.timeout = timeout
        self.connect_timeout = connect_timeout
        self._env = env
        self._clock = clock
        self._url: str | None = None
        self._checked_at = 0.0
        self.server_info: JsonDict = {}
        # No proxies: SongBridge is on loopback; an HTTP(S)_PROXY from the environment must not reroute it.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    # -------------------------------------------------------------------------------- discovery

    @property
    def data_dir(self) -> Path:
        return self._data_dir if self._data_dir is not None else paths.DATA_DIR

    def _environ(self) -> Mapping[str, str]:
        return self._env if self._env is not None else os.environ

    def headers(self) -> dict[str, str]:
        return {CLIENT_HEADER: f"mcp/{CLIENT_VERSION}", "Accept": "application/json"}

    def _send(self, method: str, url: str, body: bytes | None, content_type: str | None,
              timeout: float) -> Response:
        """One HTTP request; HTTP errors become a Response, network errors propagate (URLError/OSError)."""
        headers = self.headers()
        if content_type:
            headers["Content-Type"] = content_type
        req = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            resp: HTTPResponse = self._opener.open(req, timeout=timeout)
        except urllib.error.HTTPError as exc:
            with exc:
                data = exc.read()
            return Response(exc.code, dict(exc.headers.items()) if exc.headers else {}, data)
        with resp:
            return Response(resp.status, dict(resp.headers.items()), resp.read())

    def _identify(self, url: str) -> str:
        """Check ``url`` is a compatible SongBridge. -> "ok" | "refused" | "timeout" | "wrong_app".

        Raises SongBridgeError for a SongBridge with an incompatible API version or while it installs an
        update.
        """
        try:
            resp = self._send("GET", url + "/api/config", None, None, self.connect_timeout)
        except (urllib.error.URLError, OSError, HTTPException, ValueError) as exc:
            return "timeout" if _is_timeout(exc) else "refused"
        try:
            info = resp.json() if resp.status == 200 else None
        except ValueError:
            info = None
        if not isinstance(info, dict):
            return "wrong_app"
        if info.get("app") != APP_NAME:
            # Older SongBridge versions answer without “app”/“apiVersion”, but with these fields.
            if "songsDir" in info and "defaultUrl" in info:
                raise SongBridgeError("update_songbridge", MSG_UPDATE_SONGBRIDGE)
            return "wrong_app"
        api = info.get("apiVersion")
        if not isinstance(api, int) or isinstance(api, bool) or api < min(SUPPORTED_API_VERSIONS):
            raise SongBridgeError("update_songbridge", MSG_UPDATE_SONGBRIDGE)
        if api not in SUPPORTED_API_VERSIONS:
            raise SongBridgeError("restart_claude", MSG_RESTART_CLAUDE)
        if self._installing(url):
            raise SongBridgeError("starting", MSG_STARTING)
        self.server_info = info
        return "ok"

    def _installing(self, url: str) -> bool:
        try:
            resp = self._send("GET", url + "/api/update", None, None, self.connect_timeout)
            data = resp.json() if resp.status == 200 else None
        except (urllib.error.URLError, OSError, HTTPException, ValueError):
            return False
        return isinstance(data, dict) and data.get("installing") is True

    def _runtime_candidate(self) -> tuple[str | None, bool]:
        """-> (URL from runtime.json or None, “just started” = alive and younger than STARTING_WINDOW)."""
        info = read_runtime(self.data_dir)
        if info is None:
            return None, False
        if info.pid is not None and not pid_alive(info.pid):
            return None, False  # stale: the process is gone
        age = info.age(self._clock())
        fresh = info.pid is not None and age is not None and -5.0 <= age < STARTING_WINDOW
        return info.url, fresh

    def discover(self) -> str:
        """Find a compatible SongBridge and return its base URL (raises SongBridgeError)."""
        env_url = (self._environ().get(ENV_URL) or "").strip().rstrip("/")
        fixed = self._fixed_url or env_url or None
        starting = False
        if fixed:
            candidates = [fixed]
        else:
            runtime_url, starting = self._runtime_candidate()
            candidates = [u for u in (runtime_url, DEFAULT_URL) if u]
            candidates = list(dict.fromkeys(candidates))
        outcomes: list[tuple[str, str]] = []
        for url in candidates:
            outcome = self._identify(url)
            if outcome == "ok":
                self._url, self._checked_at = url, self._clock()
                return url
            outcomes.append((url, outcome))
        self._url = None
        if starting:
            raise SongBridgeError("starting", MSG_STARTING)
        if any(o == "timeout" for _, o in outcomes):
            raise SongBridgeError("timeout", MSG_TIMEOUT)
        wrong = next((u for u, o in outcomes if o == "wrong_app"), None)
        if wrong is not None:
            raise SongBridgeError("wrong_app", MSG_WRONG_APP.format(url=wrong))
        raise SongBridgeError("not_running", MSG_NOT_RUNNING)

    def base_url(self) -> str:
        if self._url is None or self._clock() - self._checked_at > IDENTITY_TTL:
            return self.discover()
        return self._url

    # ---------------------------------------------------------------------------------- requests

    def request(self, method: str, path: str, *, params: Mapping[str, Any] | None = None,
                json_body: Any = None, raw_body: bytes | None = None,
                content_type: str | None = None) -> Response:
        """Send a request to the API; a 2xx answer comes back, everything else raises SongBridgeError."""
        if params:
            query = {k: str(v).lower() if isinstance(v, bool) else str(v) for k, v in params.items() if v is not None}
            if query:
                path += "?" + urllib.parse.urlencode(query)
        body = raw_body
        if json_body is not None:
            body = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            content_type = "application/json"
        for attempt in (1, 2):
            url = self.base_url()
            try:
                resp = self._send(method, url + path, body, content_type, self.timeout)
            except (urllib.error.URLError, OSError, HTTPException, ValueError) as exc:
                self._url = None
                if _is_timeout(exc):
                    raise SongBridgeError("timeout", MSG_TIMEOUT) from None
                if attempt == 1 and _is_refused(exc):
                    continue  # SongBridge restarted (maybe on another port): look again once
                raise SongBridgeError("not_running", MSG_NOT_RUNNING) from None
            if 200 <= resp.status < 300:
                return resp
            raise self._http_error(resp)
        raise SongBridgeError("not_running", MSG_NOT_RUNNING)  # pragma: no cover - loop always returns/raises

    def _http_error(self, resp: Response) -> SongBridgeError:
        try:
            data = resp.json()
        except ValueError:
            data = None
        payload: JsonDict = data if isinstance(data, dict) else {}
        message = payload.get("error") if isinstance(payload.get("error"), str) else ""
        errors: list[Any] = []
        if isinstance(payload.get("errors"), list):
            errors = list(payload["errors"])
        elif isinstance(payload.get("details"), list):
            errors = list(payload["details"])
        if not message:
            message = _html_text(resp.body)
        status = resp.status
        if status >= 500:
            kind = "server"
            message = message or MSG_SERVER_ERROR.format(status=status)
        elif status == 409:
            kind = "conflict"
        elif status in (404, 405):
            kind = "not_found"
            if not payload:  # no JSON: unknown route/method → older SongBridge without this function
                message = MSG_NOT_SUPPORTED
        else:
            kind = "api"
        if not message:
            message = f"SongBridge hat die Anfrage abgelehnt (HTTP {status})."
        # Field errors are already part of “error”; bundle details are not – add those that are missing.
        extra = [m for m in (_error_text(e) for e in errors) if m and m not in message]
        if extra:
            message = message + "\n" + "\n".join(f"- {m}" for m in extra)
        more = payload.get("more")
        if isinstance(more, int) and not isinstance(more, bool) and more > 0:
            message += "\n" + MSG_MORE_DETAILS.format(n=more)
        return SongBridgeError(kind, message, status=status, errors=errors, data=payload)

    def get_json(self, path: str, params: Mapping[str, Any] | None = None) -> JsonDict:
        return _expect_dict(self.request("GET", path, params=params))

    def send_json(self, method: str, path: str, body: Any = None) -> JsonDict:
        return _expect_dict(self.request(method, path, json_body={} if body is None else body))

    # -------------------------------------------------------------------------- API (for T29 tools)

    def config(self) -> JsonDict:
        return self.get_json("/api/config")

    def update_status(self) -> JsonDict:
        return self.get_json("/api/update")

    def settings_schema(self, section: str | None = None) -> JsonDict:
        """``GET /api/settings/schema`` → fields, revs, rev, passwordSaved, tokenSaved."""
        return self.get_json("/api/settings/schema", {"section": section} if section else None)

    def update_fields(self, changes: Sequence[Mapping[str, Any]], summary: str | None = None,
                      base_rev: str | None = None) -> JsonDict:
        """``PATCH /api/settings/fields`` → {change, revs, rev}; invalid values → kind "api" with ``errors``."""
        body: JsonDict = {"changes": [dict(c) for c in changes]}
        if summary is not None:
            body["summary"] = summary
        if base_rev is not None:
            body["baseRev"] = base_rev
        return self.send_json("PATCH", "/api/settings/fields", body)

    def list_changes(self, limit: int | None = None, since: str | None = None,
                     source: str | None = None) -> JsonDict:
        """``GET /api/changes`` → {changes (newest first, undone, undoneBy), corrupt, total}."""
        return self.get_json("/api/changes", {"limit": limit, "since": since, "source": source})

    def undo_change(self, change_id: str, force: bool = False) -> JsonDict:
        """``POST /api/changes/<id>/undo``; changed again since → kind "conflict" with ``data["paths"]``."""
        return self.send_json("POST", f"/api/changes/{_quote(change_id)}/undo", {"force": True} if force else {})

    def list_songs(self) -> JsonDict:
        """``GET /api/songs`` → {songs, missing, broken, dir} (search happens in the tool)."""
        return self.get_json("/api/songs")

    def get_song(self, song_id: str) -> JsonDict:
        return self.get_json(f"/api/songs/{_quote(song_id, safe='/')}")

    def export_preview(self, song_id: str) -> JsonDict:
        """``POST /api/export/preview`` → slides, titleStyle, style, exportName."""
        return self.send_json("POST", "/api/export/preview", {"id": song_id})

    def export_settings(self) -> JsonDict:
        return self.get_json("/api/export/settings")

    def export_bundle(self) -> BundleExport:
        """``GET /api/config-bundle/export`` – the settings file (never with token or password)."""
        resp = self.request("GET", "/api/config-bundle/export")
        headers = {k.lower(): v for k, v in resp.headers.items()}
        summary: JsonDict = {}
        try:
            parsed = json.loads(headers.get("x-bundle-summary", "") or "{}")
            if isinstance(parsed, dict):
                summary = parsed
        except ValueError:
            pass
        filename = summary.get("filename") if isinstance(summary.get("filename"), str) else ""
        if not filename:
            match = re.search(r'filename="?([^";]+)"?', headers.get("content-disposition", ""))
            filename = match.group(1) if match else "songbridge-einstellungen.json"
        return BundleExport(filename=str(filename), content=resp.body, summary=summary)

    def preview_bundle(self, content: bytes) -> JsonDict:
        """``POST /api/config-bundle/preview`` with the file itself; writes nothing."""
        return _expect_dict(self.request("POST", "/api/config-bundle/preview", raw_body=content,
                                         content_type="application/json"))

    def apply_bundle(self, content: bytes | str, current_rev: str, sections: Sequence[str] | None = None) -> JsonDict:
        """``POST /api/config-bundle/apply``; changed since the preview → kind "conflict"."""
        text = content.decode("utf-8") if isinstance(content, bytes) else content
        body: JsonDict = {"bundle": text, "currentRev": current_rev}
        if sections is not None:
            body["sections"] = list(sections)
        return self.send_json("POST", "/api/config-bundle/apply", body)

    def list_backups(self) -> JsonDict:
        return self.get_json("/api/config-bundle/backups")

    def preview_backup(self, name: str) -> JsonDict:
        return self.send_json("POST", f"/api/config-bundle/backups/{_quote(name)}/preview")

    def mcp_info(self) -> JsonDict:
        return self.get_json("/api/mcp/info")


def _quote(value: str, safe: str = "") -> str:
    return urllib.parse.quote(value, safe=safe)


def _error_text(item: Any) -> str:
    if isinstance(item, str):
        return item
    if isinstance(item, dict) and isinstance(item.get("message"), str):
        return str(item["message"])
    return ""


def _expect_dict(resp: Response) -> JsonDict:
    try:
        data = resp.json()
    except ValueError:
        raise SongBridgeError("bad_response", MSG_BAD_RESPONSE, status=resp.status) from None
    if not isinstance(data, dict):
        raise SongBridgeError("bad_response", MSG_BAD_RESPONSE, status=resp.status)
    return data
