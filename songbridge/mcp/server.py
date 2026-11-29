"""Start of the MCP server: `SongBridge --mcp` / `python -m songbridge --mcp` (docs/architecture.md 7.1, 7.2).

Claude Desktop / Claude Code start this process and speak JSON-RPC over its stdin/stdout. `run()` builds
the HTTP client for the running SongBridge and the tool registry and serves until stdin closes.

Rules for this mode:

- stdout belongs to the protocol alone. Everything else (log, warnings, stray `print()`) goes to stderr
  and `DATA_DIR/mcp_server.log`; `sys.stdout` points at stderr until `serve_stdio()` takes over.
- Neither Flask nor `songbridge.app` is imported: no port is bound, no browser opened, no self-update run.
- The log is opened in append mode; above `LOG_MAX_BYTES` it is moved to `mcp_server.log.1` at start.
  Several MCP processes may run at the same time (Claude keeps one per window), so a failed rotation or
  an unwritable data folder is ignored – the server then logs to stderr only.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from songbridge import paths
from songbridge.mcp.client import CLIENT_VERSION, SongBridgeClient
from songbridge.mcp.protocol import McpServer, serve_stdio
from songbridge.mcp.tools import SERVER_INSTRUCTIONS, build_registry

SERVER_NAME = "songbridge"
LOG_NAME = "mcp_server.log"
LOG_MAX_BYTES = 1024 * 1024
LOG_FORMAT = "%(asctime)s %(process)d %(levelname)s %(name)s: %(message)s"

log = logging.getLogger("songbridge.mcp")


def _rotate(path: Path) -> None:
    try:
        if path.stat().st_size > LOG_MAX_BYTES:
            os.replace(path, path.with_name(path.name + ".1"))
    except OSError:
        pass  # missing file, or another MCP process holds it open (Windows)


def setup_logging(data_dir: Path | None = None) -> Path | None:
    """Log of the `songbridge.mcp` loggers to stderr and `DATA_DIR/mcp_server.log`. → log file or None."""
    folder = paths.DATA_DIR if data_dir is None else data_dir
    logger = logging.getLogger("songbridge")
    close_logging()
    logger.setLevel(logging.INFO)
    formatter = logging.Formatter(LOG_FORMAT)
    stderr = logging.StreamHandler(sys.stderr)
    stderr.setLevel(logging.WARNING)
    stderr.setFormatter(formatter)
    stderr._songbridge_mcp = True  # type: ignore[attr-defined]
    logger.addHandler(stderr)
    path = folder / LOG_NAME
    try:
        folder.mkdir(parents=True, exist_ok=True)
        _rotate(path)
        file_handler = logging.FileHandler(path, encoding="utf-8", delay=False)
    except OSError as exc:
        logger.warning("MCP-Protokolldatei %s nicht nutzbar (%s) – Protokoll nur auf stderr", path, exc)
        return None
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(formatter)
    file_handler._songbridge_mcp = True  # type: ignore[attr-defined]
    logger.addHandler(file_handler)
    return path


def close_logging() -> None:
    """Remove and close the handlers `setup_logging()` added (only those)."""
    logger = logging.getLogger("songbridge")
    for handler in list(logger.handlers):
        if getattr(handler, "_songbridge_mcp", False):
            logger.removeHandler(handler)
            handler.close()


def build_server(client: SongBridgeClient | None = None) -> McpServer:
    """The MCP server with all SongBridge tools, bound to ``client`` (default: auto-discovery)."""
    registry = build_registry(client if client is not None else SongBridgeClient())
    return McpServer(registry, name=SERVER_NAME, version=CLIENT_VERSION, instructions=SERVER_INSTRUCTIONS)


def run() -> int:
    """Serve MCP on stdin/stdout until EOF. → exit code (0; 1 only when starting failed)."""
    real_stdout = sys.stdout
    sys.stdout = sys.stderr  # nothing printed while starting may reach the protocol stream
    try:
        try:
            log_path = setup_logging()
            log.info("MCP-Server %s startet (pid %d, Datenordner %s, Protokoll %s)", CLIENT_VERSION, os.getpid(),
                     paths.DATA_DIR, log_path)
            server = build_server()
        except Exception:
            log.exception("MCP-Server konnte nicht starten")
            close_logging()
            return 1
    finally:
        sys.stdout = real_stdout
    try:
        serve_stdio(server)
    except KeyboardInterrupt:
        log.info("MCP-Server abgebrochen (Strg+C)")
    except (BrokenPipeError, ConnectionResetError):
        log.info("MCP-Client hat die Verbindung geschlossen")
    else:
        log.info("MCP-Server beendet (Eingabe geschlossen)")
    finally:
        close_logging()
    return 0
