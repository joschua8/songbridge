"""MCP protocol core (T27): JSON-RPC 2.0 over newline-delimited stdio, driven via in-memory streams."""

from __future__ import annotations

import io
import json
import logging
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

from songbridge.mcp.protocol import (
    INTERNAL_ERROR,
    INVALID_PARAMS,
    INVALID_REQUEST,
    METHOD_NOT_FOUND,
    PARSE_ERROR,
    SUPPORTED_PROTOCOL_VERSIONS,
    McpServer,
    Tool,
    ToolError,
    ToolRegistry,
    ToolResult,
    validate_arguments,
)

REPO_ROOT = Path(__file__).resolve().parent.parent

ECHO_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "text": {"type": "string", "minLength": 1},
        "times": {"type": "integer", "minimum": 1, "maximum": 3},
    },
    "required": ["text"],
    "additionalProperties": False,
}


def make_registry() -> ToolRegistry:
    registry = ToolRegistry()

    @registry.tool("echo", "Gibt den Text zurück.", ECHO_SCHEMA)
    def echo(args: dict[str, Any]) -> str:
        return " ".join([args["text"]] * args.get("times", 1))

    @registry.tool("fails", "Scheitert erwartbar.")
    def fails(args: dict[str, Any]) -> str:
        raise ToolError("SongBridge ist nicht gestartet.")

    @registry.tool("crashes", "Stürzt ab.")
    def crashes(args: dict[str, Any]) -> str:
        raise RuntimeError("secret internal detail")

    @registry.tool("structured", "Liefert ToolResult.")
    def structured(args: dict[str, Any]) -> ToolResult:
        return ToolResult("ok", structured={"n": 1})

    @registry.tool("wrong_type", "Liefert keinen Text.")
    def wrong_type(args: dict[str, Any]) -> str:
        return 42  # type: ignore[return-value]

    return registry


@pytest.fixture
def server() -> McpServer:
    return McpServer(make_registry(), version="9.9.9")


def req(method: str, params: Any = None, request_id: Any = 1) -> dict[str, Any]:
    message: dict[str, Any] = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        message["params"] = params
    return message


def run_lines(server: McpServer, *lines: str) -> list[Any]:
    stdin = io.StringIO("".join(line + "\n" for line in lines))
    stdout = io.StringIO()
    server.serve(stdin, stdout)
    out = stdout.getvalue()
    assert out == "" or out.endswith("\n")
    return [json.loads(line) for line in out.splitlines()]


def call(server: McpServer, name: str, arguments: Any = None) -> dict[str, Any]:
    params: dict[str, Any] = {"name": name}
    if arguments is not None:
        params["arguments"] = arguments
    response = server.handle(req("tools/call", params))
    assert isinstance(response, dict)
    assert "result" in response, response
    result: dict[str, Any] = response["result"]
    return result


# ------------------------------------------------------------------------- lifecycle / session


INIT_PARAMS = {
    "protocolVersion": "2025-06-18",
    "capabilities": {},
    "clientInfo": {"name": "claude-ai", "version": "0.1.0"},
}


def test_recorded_session(server: McpServer) -> None:
    lines = [
        json.dumps(req("initialize", INIT_PARAMS, 0)),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        json.dumps(req("tools/list", {}, 1)),
        json.dumps(req("tools/call", {"name": "echo", "arguments": {"text": "Hallo Grüße", "times": 2}}, 2)),
        json.dumps(req("ping", None, 3)),
    ]
    responses = run_lines(server, *lines)
    assert [r["id"] for r in responses] == [0, 1, 2, 3]
    assert responses[0] == {
        "jsonrpc": "2.0",
        "id": 0,
        "result": {
            "protocolVersion": "2025-06-18",
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "songbridge", "version": "9.9.9"},
        },
    }
    assert server.initialized
    assert server.client_info["name"] == "claude-ai"
    tools = responses[1]["result"]["tools"]
    assert [t["name"] for t in tools] == ["echo", "fails", "crashes", "structured", "wrong_type"]
    assert tools[0] == {"name": "echo", "description": "Gibt den Text zurück.", "inputSchema": ECHO_SCHEMA}
    assert tools[1]["inputSchema"] == {"type": "object", "properties": {}}
    assert responses[2]["result"] == {"content": [{"type": "text", "text": "Hallo Grüße Hallo Grüße"}],
                                      "isError": False}
    assert responses[3] == {"jsonrpc": "2.0", "id": 3, "result": {}}


def test_output_is_utf8_one_line_per_message(server: McpServer) -> None:
    stdout = io.StringIO()
    server.serve(io.StringIO(json.dumps(req("tools/call", {"name": "echo", "arguments": {"text": "a\nö"}})) + "\n"),
                 stdout)
    text = stdout.getvalue()
    assert text.count("\n") == 1  # embedded newline is escaped
    assert "ö" in text  # not ö


@pytest.mark.parametrize("version", SUPPORTED_PROTOCOL_VERSIONS)
def test_initialize_mirrors_supported_version(server: McpServer, version: str) -> None:
    response = server.handle(req("initialize", {**INIT_PARAMS, "protocolVersion": version}))
    assert isinstance(response, dict)
    assert response["result"]["protocolVersion"] == version
    assert server.protocol_version == version


@pytest.mark.parametrize("version", ["2099-01-01", "2024-01-01", ""])
def test_initialize_unknown_version_offers_latest(server: McpServer, version: str) -> None:
    response = server.handle(req("initialize", {**INIT_PARAMS, "protocolVersion": version}))
    assert isinstance(response, dict)
    assert response["result"]["protocolVersion"] == SUPPORTED_PROTOCOL_VERSIONS[0] == "2025-06-18"


def test_initialize_without_version_is_invalid_params(server: McpServer) -> None:
    response = server.handle(req("initialize", {"capabilities": {}}))
    assert isinstance(response, dict)
    assert response["error"]["code"] == INVALID_PARAMS


def test_initialize_instructions() -> None:
    server = McpServer(ToolRegistry(), instructions="Sei nett.")
    response = server.handle(req("initialize", INIT_PARAMS))
    assert isinstance(response, dict)
    assert response["result"]["instructions"] == "Sei nett."


def test_requests_before_initialize_are_answered(server: McpServer) -> None:
    # Lenient: ping and tools/* work without a handshake (simplifies manual smoke tests).
    assert server.handle(req("ping")) == {"jsonrpc": "2.0", "id": 1, "result": {}}
    response = server.handle(req("tools/list"))
    assert isinstance(response, dict)
    assert len(response["result"]["tools"]) == 5


# -------------------------------------------------------------------------- JSON-RPC errors


def test_malformed_json_is_parse_error_and_server_keeps_going(server: McpServer) -> None:
    responses = run_lines(server, '{"jsonrpc": "2.0", "id": 1, "method": "ping"', "nonsense", json.dumps(req("ping", None, 7)))
    assert responses[0] == {"jsonrpc": "2.0", "id": None, "error": {"code": PARSE_ERROR, "message": "Parse error"}}
    assert responses[1]["error"]["code"] == PARSE_ERROR
    assert responses[2] == {"jsonrpc": "2.0", "id": 7, "result": {}}


def test_blank_lines_are_ignored(server: McpServer) -> None:
    assert run_lines(server, "", "   ", json.dumps(req("ping"))) == [{"jsonrpc": "2.0", "id": 1, "result": {}}]


def test_unknown_method(server: McpServer) -> None:
    response = server.handle(req("resources/list", {}, "abc"))
    assert response == {"jsonrpc": "2.0", "id": "abc",
                        "error": {"code": METHOD_NOT_FOUND, "message": "Method not found: resources/list"}}


@pytest.mark.parametrize(
    "message, expected_id",
    [
        ("just a string", None),
        (42, None),
        ({"id": 1, "method": "ping"}, 1),  # jsonrpc missing
        ({"jsonrpc": "1.0", "id": 1, "method": "ping"}, 1),
        ({"jsonrpc": "2.0", "id": 1, "method": 5}, 1),
        ({"jsonrpc": "2.0", "id": 1}, 1),  # no method, no result
        ({"jsonrpc": "2.0", "id": True, "method": "ping"}, None),
        ({"jsonrpc": "2.0", "id": 1.5, "method": "ping"}, None),
        ({"jsonrpc": "2.0", "id": None, "method": "ping"}, None),
        ({"jsonrpc": "2.0", "id": {"x": 1}, "method": "ping"}, None),
    ],
)
def test_invalid_request(server: McpServer, message: Any, expected_id: Any) -> None:
    response = server.handle(message)
    assert isinstance(response, dict)
    assert response["id"] == expected_id
    assert response["error"]["code"] == INVALID_REQUEST


def test_params_must_be_an_object(server: McpServer) -> None:
    response = server.handle(req("ping", [1, 2]))
    assert isinstance(response, dict)
    assert response["error"]["code"] == INVALID_PARAMS


def test_null_params_are_treated_as_empty(server: McpServer) -> None:
    message = req("ping")
    message["params"] = None
    assert server.handle(message) == {"jsonrpc": "2.0", "id": 1, "result": {}}


def test_unknown_notifications_and_client_responses_are_ignored(server: McpServer) -> None:
    lines = [
        json.dumps({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 1}}),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/whatever"}),
        json.dumps({"jsonrpc": "2.0", "method": "tools/list"}),  # a request without id is a notification
        json.dumps({"jsonrpc": "2.0", "id": 99, "result": {}}),  # a response to us
        json.dumps({"jsonrpc": "2.0", "id": 98, "error": {"code": 1, "message": "x"}}),
    ]
    assert run_lines(server, *lines) == []
    assert not server.initialized


def test_batch(server: McpServer) -> None:
    batch = [
        req("ping", None, 1),
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        req("nope", None, 2),
        "garbage",
    ]
    (response,) = run_lines(server, json.dumps(batch))
    assert isinstance(response, list)
    assert response[0] == {"jsonrpc": "2.0", "id": 1, "result": {}}
    assert response[1]["error"]["code"] == METHOD_NOT_FOUND
    assert response[2]["error"]["code"] == INVALID_REQUEST
    assert server.initialized


def test_batch_of_notifications_only_gives_no_output(server: McpServer) -> None:
    assert run_lines(server, json.dumps([{"jsonrpc": "2.0", "method": "notifications/initialized"}])) == []


def test_empty_batch_is_invalid(server: McpServer) -> None:
    (response,) = run_lines(server, "[]")
    assert response["error"]["code"] == INVALID_REQUEST


def test_internal_error_in_method_becomes_32603(server: McpServer, monkeypatch: pytest.MonkeyPatch,
                                                caplog: pytest.LogCaptureFixture) -> None:
    def boom(params: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError("kaputt")

    monkeypatch.setitem(server._methods, "tools/list", boom)
    with caplog.at_level(logging.ERROR, logger="songbridge.mcp"):
        responses = run_lines(server, json.dumps(req("tools/list")), json.dumps(req("ping", None, 2)))
    assert responses[0] == {"jsonrpc": "2.0", "id": 1, "error": {"code": INTERNAL_ERROR, "message": "Internal error"}}
    assert responses[1]["result"] == {}
    assert "kaputt" in caplog.text


def test_serve_loop_survives_unexpected_exception(server: McpServer, monkeypatch: pytest.MonkeyPatch) -> None:
    original = server.handle
    calls = {"n": 0}

    def flaky(message: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("unerwartet")
        return original(message)

    monkeypatch.setattr(server, "handle", flaky)
    responses = run_lines(server, json.dumps(req("ping", None, 1)), json.dumps(req("ping", None, 2)))
    assert responses[0]["error"]["code"] == INTERNAL_ERROR
    assert responses[1] == {"jsonrpc": "2.0", "id": 2, "result": {}}


# ------------------------------------------------------------------------------- tools/call


def test_call_unknown_tool_is_invalid_params(server: McpServer) -> None:
    response = server.handle(req("tools/call", {"name": "missing"}))
    assert isinstance(response, dict)
    assert response["error"] == {"code": INVALID_PARAMS, "message": "Unknown tool: missing"}


@pytest.mark.parametrize("params", [{}, {"name": 3}, {"name": "echo", "arguments": [1]}, {"name": "echo", "arguments": "x"}])
def test_call_bad_params(server: McpServer, params: dict[str, Any]) -> None:
    response = server.handle(req("tools/call", params))
    assert isinstance(response, dict)
    assert response["error"]["code"] == INVALID_PARAMS


def test_call_without_arguments(server: McpServer) -> None:
    result = call(server, "structured")
    assert result == {"content": [{"type": "text", "text": "ok"}], "isError": False, "structuredContent": {"n": 1}}


def test_tool_error_becomes_is_error_result(server: McpServer) -> None:
    result = call(server, "fails", {})
    assert result == {"content": [{"type": "text", "text": "SongBridge ist nicht gestartet."}], "isError": True}


def test_crashing_handler_hides_traceback(server: McpServer, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.ERROR, logger="songbridge.mcp"):
        result = call(server, "crashes", {})
    assert result["isError"] is True
    text = result["content"][0]["text"]
    assert "crashes" in text and "Interner Fehler" in text
    assert "secret internal detail" not in text and "Traceback" not in text
    assert "secret internal detail" in caplog.text  # but logged (to stderr)


def test_handler_returning_non_text_is_error(server: McpServer) -> None:
    assert call(server, "wrong_type", {})["isError"] is True


@pytest.mark.parametrize(
    "arguments, fragment",
    [
        ({}, "text: fehlt"),
        ({"text": 5}, "text: erwartet string"),
        ({"text": ""}, "text: mindestens 1 Zeichen"),
        ({"text": "a", "times": 4}, "times: höchstens 3"),
        ({"text": "a", "times": True}, "times: erwartet integer"),
        ({"text": "a", "extra": 1}, "extra: unbekannt"),
    ],
)
def test_invalid_arguments_are_tool_errors(server: McpServer, arguments: dict[str, Any], fragment: str) -> None:
    result = call(server, "echo", arguments)
    assert result["isError"] is True
    text = result["content"][0]["text"]
    assert text.startswith("Ungültige Eingabe für „echo“")
    assert fragment in text


# --------------------------------------------------------------------- registry / validation


def test_registry_rejects_duplicates_and_bad_schemas() -> None:
    registry = ToolRegistry()
    registry.register(Tool("a", "A", {"type": "object"}, lambda args: "a"))
    assert "a" in registry and len(registry) == 1
    assert registry.get("a") is not None and registry.get("b") is None
    with pytest.raises(ValueError):
        registry.register(Tool("a", "again", {"type": "object"}, lambda args: "a"))
    with pytest.raises(ValueError):
        registry.register(Tool("", "empty", {"type": "object"}, lambda args: ""))
    with pytest.raises(ValueError):
        registry.register(Tool("b", "array schema", {"type": "array"}, lambda args: ""))


def test_tool_title_and_annotations_are_listed() -> None:
    registry = ToolRegistry()
    registry.register(Tool("t", "T", {"type": "object"}, lambda args: "", title="Titel",
                           annotations={"readOnlyHint": True}))
    response = McpServer(registry).handle(req("tools/list"))
    assert isinstance(response, dict)
    assert response["result"]["tools"] == [{"name": "t", "description": "T", "inputSchema": {"type": "object"},
                                            "title": "Titel", "annotations": {"readOnlyHint": True}}]


def test_validate_arguments_nested() -> None:
    schema = {
        "type": "object",
        "properties": {
            "changes": {
                "type": "array",
                "minItems": 1,
                "maxItems": 2,
                "items": {"type": "object", "properties": {"path": {"type": "string"}, "value": {}},
                          "required": ["path", "value"]},
            },
            "section": {"type": "string", "enum": ["format", "playlist"]},
            "n": {"type": ["integer", "null"], "minimum": 0},
        },
    }
    assert validate_arguments(schema, {"changes": [{"path": "a", "value": None}], "section": "format", "n": None}) == []
    errors = validate_arguments(schema, {"changes": [{"path": 1}], "section": "x", "n": -1})
    assert "changes[0].path: erwartet string" in errors
    assert "changes[0].value: fehlt" in errors
    assert 'section: erlaubt sind "format", "playlist"' in errors
    assert "n: mindestens 0" in errors
    assert validate_arguments(schema, {"changes": []}) == ["changes: mindestens 1 Einträge"]
    assert validate_arguments(schema, {"changes": [{"path": "a", "value": 1}] * 3}) == ["changes: höchstens 2 Einträge"]


# ------------------------------------------------------------------------------ real stdio


@pytest.mark.slow
def test_serve_stdio_keeps_stdout_clean() -> None:
    """A real process: a handler's print() must land on stderr, stdout carries only protocol lines."""
    script = textwrap.dedent(
        """
        from songbridge.mcp.protocol import McpServer, ToolRegistry, serve_stdio
        registry = ToolRegistry()

        @registry.tool("noisy", "druckt")
        def noisy(args):
            print("Störfeuer auf stdout")
            return "Grüße"

        print("vor dem Start")  # before serve_stdio: the entry point must not do this, but it goes to stdout
        serve_stdio(McpServer(registry))
        print("nach dem Ende")
        """
    )
    messages = [req("initialize", INIT_PARAMS, 1), req("tools/call", {"name": "noisy"}, 2)]
    stdin = "".join(json.dumps(m) + "\r\n" for m in messages).encode("utf-8")
    proc = subprocess.run([sys.executable, "-c", script], input=stdin, capture_output=True, cwd=REPO_ROOT,
                          timeout=60, check=True)
    lines = proc.stdout.decode("utf-8").split("\n")
    assert lines[0] == "vor dem Start" and lines[-2] == "nach dem Ende"
    protocol_lines = [json.loads(line) for line in lines[1:-2]]
    assert [m["id"] for m in protocol_lines] == [1, 2]
    assert protocol_lines[1]["result"]["content"][0]["text"] == "Grüße"
    assert "Störfeuer auf stdout" in proc.stderr.decode("utf-8", "replace")
    assert b"\r\n" not in proc.stdout


@pytest.mark.slow
def test_protocol_does_not_import_flask() -> None:
    # architecture 7.2: in --mcp mode neither Flask nor the app is imported.
    code = "import sys, songbridge.mcp.protocol; print(sorted(m for m in ('flask', 'songbridge.app') if m in sys.modules))"
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, cwd=REPO_ROOT, timeout=60, check=True)
    assert proc.stdout.strip() == b"[]"
