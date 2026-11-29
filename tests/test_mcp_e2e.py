"""End to end: `python -m songbridge --mcp` as Claude starts it, against a real SongBridge (T30, AK-2.1/2.3/2.6).

SongBridge (the Flask app) runs in a thread via werkzeug, working in the test's data folder; the MCP server
is a separate process speaking line-delimited JSON-RPC over stdin/stdout. It finds SongBridge through
`SONGBRIDGE_URL` and logs to its own `SONGBRIDGE_DATA` folder.

The optional conformance test drives the same process with the official `mcp` SDK client (dev dependency
only, decision E3); it is skipped when the SDK is not installed.
"""

from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import sys
import threading
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO, Any

import pytest
from werkzeug.serving import make_server

from songbridge import app as app_module
from songbridge.mcp import client as mc
from songbridge.mcp import server as ms
from songbridge.propresenter.export import TITLE_NAME

# isort: split
import presentation_pb2  # noqa: E402  (on sys.path via songbridge.propresenter.proto)

pytestmark = pytest.mark.slow

REPO_ROOT = Path(__file__).resolve().parent.parent
SONG_ID = "einsprachig.sng"
SONG_TITLE = "Morgenlicht über dem Feld"
TIMEOUT = 60.0
INIT_PARAMS = {"protocolVersion": "2025-06-18", "capabilities": {},
               "clientInfo": {"name": "pytest", "version": "1"}}
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


# ------------------------------------------------------------------------------------ helpers


@contextmanager
def serve(wsgi_app: Any) -> Iterator[tuple[str, Any]]:
    server = make_server("127.0.0.1", 0, wsgi_app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    stopped = False

    def stop() -> None:
        nonlocal stopped
        if not stopped:
            stopped = True
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    try:
        yield f"http://127.0.0.1:{server.server_port}", stop
    finally:
        stop()


def mcp_env(url: str, mcp_data: Path) -> dict[str, str]:
    env = dict(os.environ)
    env[mc.ENV_URL] = url
    env["SONGBRIDGE_DATA"] = str(mcp_data)
    env["PYTHONIOENCODING"] = "latin-1"  # the server must write UTF-8 on stdout regardless
    env.pop("PYTHONUTF8", None)
    return env


class McpProcess:
    """`python -m songbridge --mcp` with a line reader thread, so a hanging server fails instead of blocking."""

    def __init__(self, env: dict[str, str]) -> None:
        self.proc = subprocess.Popen([sys.executable, "-m", "songbridge", "--mcp"], cwd=REPO_ROOT, env=env,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.lines: queue.Queue[bytes] = queue.Queue()
        self.stdout_raw: list[bytes] = []
        self.stderr_raw: list[bytes] = []
        self._next = 0
        self._stdout_reader = threading.Thread(target=self._read, args=(self.proc.stdout,), daemon=True)
        self._stdout_reader.start()
        # stderr is drained in a thread as well: a full pipe would block the server, and communicate()
        # cannot be used after closing stdin (Python 3.12 flushes the closed stdin -> ValueError).
        self._stderr_reader = threading.Thread(target=self._drain, args=(self.proc.stderr,), daemon=True)
        self._stderr_reader.start()

    def _read(self, stream: IO[bytes] | None) -> None:
        assert stream is not None
        for line in stream:
            self.stdout_raw.append(line)
            self.lines.put(line)

    def _drain(self, stream: IO[bytes] | None) -> None:
        assert stream is not None
        self.stderr_raw.append(stream.read())  # until the server exits

    def send(self, message: dict[str, Any]) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n")
        self.proc.stdin.flush()

    def request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._next += 1
        message: dict[str, Any] = {"jsonrpc": "2.0", "id": self._next, "method": method}
        if params is not None:
            message["params"] = params
        self.send(message)
        try:
            line = self.lines.get(timeout=TIMEOUT)
        except queue.Empty:
            pytest.fail(f"no answer to {method}; stderr: {self.stderr_now()}")
        response = json.loads(line.decode("utf-8"))
        assert response["id"] == self._next, response
        assert isinstance(response, dict)
        return response

    def call(self, name: str, **arguments: Any) -> dict[str, Any]:
        result = self.request("tools/call", {"name": name, "arguments": arguments})["result"]
        assert isinstance(result, dict)
        return result

    def stderr_now(self) -> str:
        if self.proc.poll() is None:
            return "(still running)"
        self._stderr_reader.join(timeout=TIMEOUT)
        return b"".join(self.stderr_raw).decode("utf-8", "replace")

    def close(self) -> tuple[int, str]:
        assert self.proc.stdin is not None
        self.proc.stdin.close()
        try:
            code = self.proc.wait(timeout=TIMEOUT)
        finally:
            if self.proc.poll() is None:
                self.proc.kill()
                self.proc.wait(timeout=TIMEOUT)
        for reader in (self._stdout_reader, self._stderr_reader):
            reader.join(timeout=TIMEOUT)
            assert not reader.is_alive(), "output of the MCP server not closed"
        for stream in (self.proc.stdout, self.proc.stderr):
            if stream is not None:
                stream.close()
        return code, b"".join(self.stderr_raw).decode("utf-8", "replace")


def exported_title_rtf(url: str, song_id: str) -> str:
    """GET /api/export/pro/<id> (what a user downloads) → RTF of the title slide."""
    with OPENER.open(f"{url}/api/export/pro/{song_id}", timeout=TIMEOUT) as resp:
        data = resp.read()
    pres = presentation_pb2.Presentation()
    pres.ParseFromString(data)
    cues = {c.uuid.string: c for c in pres.cues}
    group = next(g for g in pres.cue_groups if g.group.name == TITLE_NAME)
    slide = cues[group.cue_identifiers[0].string].actions[0].slide.presentation.base_slide
    return bytes(slide.elements[0].element.text.rtf_data).decode("latin-1")


def title_paragraph(rtf: str) -> str:
    """Control words right before the song title in the title slide RTF (RTF escapes non-ASCII)."""
    first_word = SONG_TITLE.split()[0]
    m = re.search(r"\\partightenfactor0\n\n([^\n]*)\n" + re.escape(first_word), rtf)
    assert m, rtf
    return m.group(1)


def is_bold(paragraph: str) -> bool:
    return re.search(r"\\b(?![a-z])", paragraph) is not None


@pytest.fixture
def songbridge(data_dir: Path, songs_dir: Path) -> Iterator[tuple[str, Any]]:
    with serve(app_module.app) as running:
        yield running


@pytest.fixture
def mcp_data(tmp_path: Path) -> Path:
    folder = tmp_path / "mcp-data"
    folder.mkdir()
    return folder


# -------------------------------------------------------------------------------------- tests


def test_titelfolie_fett_via_mcp_process_then_songbridge_stopped(songbridge: tuple[str, Any],
                                                                  mcp_data: Path) -> None:
    url, stop = songbridge
    mcp = McpProcess(mcp_env(url, mcp_data))
    try:
        init = mcp.request("initialize", INIT_PARAMS)["result"]
        assert init["protocolVersion"] == "2025-06-18"
        assert init["serverInfo"] == {"name": "songbridge", "version": mc.CLIENT_VERSION}
        assert "songbridge_get_settings" in init["instructions"]
        mcp.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

        names = [t["name"] for t in mcp.request("tools/list")["result"]["tools"]]
        assert "songbridge_update_settings" in names and len(names) == 10

        # Song text bold is the default, so a bold title only shows once the song text is not bold.
        result = mcp.call("songbridge_update_settings", changes=[{"path": "format.main.bold", "value": False}])
        assert result["isError"] is False, result
        assert not is_bold(title_paragraph(exported_title_rtf(url, SONG_ID)))

        result = mcp.call("songbridge_update_settings", changes=[{"path": "format.title.bold", "value": True}],
                          summary="Titelfolie fett")
        assert result["isError"] is False, result
        assert "→ an (true)" in result["content"][0]["text"]
        rtf = exported_title_rtf(url, SONG_ID)
        assert is_bold(title_paragraph(rtf))
        assert "Helvetica-Bold" in rtf

        # The change is recorded as made by Claude (header X-SongBridge-Client: mcp/<version>).
        with OPENER.open(f"{url}/api/changes", timeout=TIMEOUT) as resp:
            changes = json.load(resp)["changes"]
        assert changes[0]["source"] == "mcp" and changes[0]["summary"] == "Titelfolie fett"

        # SongBridge quits: the tool answers with a German message, the MCP process lives on.
        stop()
        result = mcp.call("songbridge_get_settings")
        assert result["isError"] is True
        assert result["content"][0]["text"] == mc.MSG_NOT_RUNNING
        assert mcp.proc.poll() is None
        assert mcp.request("ping")["result"] == {}
    finally:
        code, stderr = mcp.close()

    assert code == 0, stderr
    # stdout carried nothing but protocol lines (UTF-8, "\n" only)
    for raw in mcp.stdout_raw:
        assert raw.endswith(b"\n") and not raw.endswith(b"\r\n")
        json.loads(raw.decode("utf-8"))
    assert "Traceback" not in stderr
    log = (mcp_data / ms.LOG_NAME).read_text(encoding="utf-8")
    assert "MCP-Server" in log and "startet" in log and "beendet" in log
    assert "Traceback" not in log


SWITCH_PROBE = """
import atexit, sys
WATCH = ("flask", "werkzeug", "songbridge.app", "songbridge.updater", "webbrowser")
atexit.register(lambda: sys.stderr.write("MODULES=" + repr(sorted(m for m in WATCH if m in sys.modules)) + "\\n"))
sys.argv = ["SongBridge", "--mcp"]
import runpy
{run}
"""


@pytest.mark.parametrize("run", [
    "runpy.run_module('songbridge', run_name='__main__', alter_sys=True)",
    "runpy.run_path('packaging/main.py', run_name='__main__')",
], ids=["python -m songbridge", "packaging/main.py"])
def test_mcp_switch_skips_web_app_browser_and_updater(run: str, mcp_data: Path, data_dir: Path) -> None:
    env = mcp_env("http://127.0.0.1:9", mcp_data)
    env["PYTHONPATH"] = str(REPO_ROOT)
    stdin = (json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": INIT_PARAMS}) + "\n").encode()
    proc = subprocess.run([sys.executable, "-c", SWITCH_PROBE.format(run=run)], input=stdin, capture_output=True,
                          cwd=REPO_ROOT, env=env, timeout=TIMEOUT)
    stderr = proc.stderr.decode("utf-8", "replace")
    assert proc.returncode == 0, stderr
    assert "MODULES=[]" in stderr
    lines = proc.stdout.decode("utf-8").splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["result"]["serverInfo"]["name"] == "songbridge"
    assert (mcp_data / ms.LOG_NAME).is_file()
    assert not (mcp_data / "runtime.json").exists()  # no web app started


def test_conformance_with_official_mcp_sdk_client(songbridge: tuple[str, Any], mcp_data: Path) -> None:
    """The official SDK client (E3, dev only) can initialize, list and call our tools."""
    stdio = pytest.importorskip("mcp.client.stdio")
    session_mod = pytest.importorskip("mcp.client.session")
    anyio = pytest.importorskip("anyio")
    url, _ = songbridge
    params = stdio.StdioServerParameters(command=sys.executable, args=["-m", "songbridge", "--mcp"],
                                         env=mcp_env(url, mcp_data), cwd=str(REPO_ROOT))

    async def scenario() -> tuple[Any, Any, Any]:
        with open(os.devnull, "w") as errlog:
            async with stdio.stdio_client(params, errlog=errlog) as streams:
                read, write = streams[0], streams[1]
                async with session_mod.ClientSession(read, write) as session:
                    with anyio.fail_after(TIMEOUT):
                        init = await session.initialize()
                        tools = await session.list_tools()
                        called = await session.call_tool("songbridge_update_settings",
                                                         {"changes": [{"path": "format.title.bold", "value": True}]})
                    return init, tools, called

    init, tools, called = anyio.run(scenario)
    version = getattr(init, "protocol_version", None) or getattr(init, "protocolVersion", None)
    assert version in ("2025-06-18", "2025-03-26", "2024-11-05")
    server_info: Any = getattr(init, "server_info", None) or getattr(init, "serverInfo", None)
    assert server_info is not None and server_info.name == "songbridge"
    assert "songbridge_update_settings" in [t.name for t in tools.tools]
    is_error = getattr(called, "is_error", None)
    if is_error is None:
        is_error = getattr(called, "isError", None)
    assert is_error is False, called
    with OPENER.open(f"{url}/api/export/settings", timeout=TIMEOUT) as resp:
        assert json.load(resp)["style"]["title"]["bold"] is True
