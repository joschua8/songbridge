"""`songbridge.mcp.server.run()` in-process: stdout protection, log file, start failures (T30)."""

from __future__ import annotations

import io
import json
import logging
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from songbridge.mcp import client as mc
from songbridge.mcp import server as ms
from songbridge.mcp.protocol import McpServer
from songbridge.mcp.tools import SERVER_INSTRUCTIONS

INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}


@pytest.fixture(autouse=True)
def _close_log() -> Iterator[None]:
    yield
    ms.close_logging()


def _pipes(monkeypatch: pytest.MonkeyPatch, *messages: dict) -> io.TextIOWrapper:
    stdin = io.TextIOWrapper(io.BytesIO("".join(json.dumps(m) + "\n" for m in messages).encode()), encoding="utf-8")
    stdout = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", stdin)
    monkeypatch.setattr(sys, "stdout", stdout)
    return stdout


def _written(stdout: io.TextIOWrapper) -> str:
    stdout.flush()
    raw = stdout.buffer
    assert isinstance(raw, io.BytesIO)
    return raw.getvalue().decode("utf-8")


def test_build_server_has_name_version_instructions_and_tools() -> None:
    server = ms.build_server(mc.SongBridgeClient("http://127.0.0.1:9"))
    assert isinstance(server, McpServer)
    assert (server.name, server.version, server.instructions) == ("songbridge", mc.CLIENT_VERSION, SERVER_INSTRUCTIONS)
    assert "songbridge_update_settings" in server.registry


def test_run_serves_until_eof_and_logs_to_data_dir(monkeypatch: pytest.MonkeyPatch, data_dir: Path,
                                                   capsys: pytest.CaptureFixture[str]) -> None:
    real_build = ms.build_server

    def noisy_build() -> McpServer:
        print("Störfeuer beim Start")  # must not reach the protocol stream
        return real_build(mc.SongBridgeClient("http://127.0.0.1:9", data_dir=data_dir))

    monkeypatch.setattr(ms, "build_server", noisy_build)
    stdout = _pipes(monkeypatch, INIT, {"jsonrpc": "2.0", "id": 2, "method": "ping"})
    assert ms.run() == 0
    lines = _written(stdout).splitlines()
    assert [json.loads(line)["id"] for line in lines] == [1, 2]
    assert json.loads(lines[0])["result"]["protocolVersion"] == "2024-11-05"
    assert "Störfeuer beim Start" in capsys.readouterr().err
    log = (data_dir / ms.LOG_NAME).read_text(encoding="utf-8")
    assert "startet" in log and "initialize: Client t" in log and "beendet" in log


def test_start_failure_returns_1_without_output(monkeypatch: pytest.MonkeyPatch, data_dir: Path) -> None:
    def broken() -> McpServer:
        raise RuntimeError("kaputt")

    monkeypatch.setattr(ms, "build_server", broken)
    stdout = _pipes(monkeypatch, INIT)
    assert ms.run() == 1
    assert _written(stdout) == ""
    assert "konnte nicht starten" in (data_dir / ms.LOG_NAME).read_text(encoding="utf-8")


def test_keyboard_interrupt_ends_quietly(monkeypatch: pytest.MonkeyPatch) -> None:
    def interrupted(server: McpServer) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(ms, "serve_stdio", interrupted)
    assert ms.run() == 0


def test_log_is_rotated_above_limit(data_dir: Path) -> None:
    log = data_dir / ms.LOG_NAME
    log.write_bytes(b"x" * (ms.LOG_MAX_BYTES + 1))
    assert ms.setup_logging(data_dir) == log
    assert (data_dir / (ms.LOG_NAME + ".1")).stat().st_size == ms.LOG_MAX_BYTES + 1
    assert log.stat().st_size == 0


def test_unusable_data_folder_logs_to_stderr_only(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("kein Ordner")
    assert ms.setup_logging(blocker / "sub") is None


def test_setup_twice_keeps_one_file_handler(data_dir: Path) -> None:
    ms.setup_logging(data_dir)
    ms.setup_logging(data_dir)
    ours = [h for h in logging.getLogger("songbridge").handlers if getattr(h, "_songbridge_mcp", False)]
    assert len(ours) == 2  # one stderr, one file
    ms.close_logging()
    assert not [h for h in logging.getLogger("songbridge").handlers if getattr(h, "_songbridge_mcp", False)]
