"""Minimal Model Context Protocol server core: JSON-RPC 2.0 over stdio (docs/architecture.md 7.1).

Transport: one JSON message per line on stdin/stdout, UTF-8. Only the server side of what SongBridge
needs is implemented: `initialize` (version negotiation), `notifications/initialized`, `ping`,
`tools/list`, `tools/call`. Unknown notifications and responses from the client are ignored.

- Protocol errors are JSON-RPC errors (-32700, -32600, -32601, -32602, -32603).
- Tool failures are *results* with `isError: true` and a German text Claude can pass on; a handler
  raises `ToolError` for an expected failure. Any other exception becomes a generic text, the
  traceback goes to the log (stderr), never into the answer.
- stdout belongs to the protocol alone: `serve_stdio()` points `sys.stdout` at stderr while serving.

`McpServer.handle(message)` is pure (parsed JSON in, response out), which keeps it easy to test.
"""

from __future__ import annotations

import io
import json
import logging
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, TextIO

log = logging.getLogger("songbridge.mcp")

# Newest first. The client's version is mirrored when supported, otherwise the newest is offered.
SUPPORTED_PROTOCOL_VERSIONS: tuple[str, ...] = ("2025-06-18", "2025-03-26", "2024-11-05")
LATEST_PROTOCOL_VERSION = SUPPORTED_PROTOCOL_VERSIONS[0]

JSONRPC_VERSION = "2.0"
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

INTERNAL_TOOL_ERROR_TEXT = (
    "Interner Fehler in SongBridge beim Ausführen von „{name}“. Details stehen im Protokoll des MCP-Servers."
)

JsonDict = dict[str, Any]
RequestId = str | int


# --------------------------------------------------------------------------------------- tools


class ToolError(Exception):
    """Expected tool failure; its message (German, for the user) becomes an `isError` result."""


@dataclass(frozen=True)
class ToolResult:
    """What a tool handler may return instead of a plain string."""

    text: str
    is_error: bool = False
    structured: JsonDict | None = None

    def to_json(self) -> JsonDict:
        result: JsonDict = {"content": [{"type": "text", "text": self.text}], "isError": self.is_error}
        if self.structured is not None:
            result["structuredContent"] = self.structured
        return result


ToolHandler = Callable[[JsonDict], "str | ToolResult"]


@dataclass(frozen=True)
class Tool:
    """One MCP tool: name, description, JSON Schema for the arguments, handler(arguments)."""

    name: str
    description: str
    input_schema: JsonDict
    handler: ToolHandler
    title: str | None = None
    annotations: JsonDict | None = None

    def to_json(self) -> JsonDict:
        data: JsonDict = {"name": self.name, "description": self.description, "inputSchema": self.input_schema}
        if self.title is not None:
            data["title"] = self.title
        if self.annotations is not None:
            data["annotations"] = self.annotations
        return data


@dataclass
class ToolRegistry:
    """Ordered set of tools, keyed by name (`tools/list` keeps the registration order)."""

    _tools: dict[str, Tool] = field(default_factory=dict)

    def register(self, tool: Tool) -> Tool:
        if not tool.name or not isinstance(tool.name, str):
            raise ValueError("tool name must be a non-empty string")
        if tool.name in self._tools:
            raise ValueError(f"tool {tool.name!r} is already registered")
        if not isinstance(tool.input_schema, dict) or tool.input_schema.get("type") != "object":
            raise ValueError(f"inputSchema of {tool.name!r} must be a JSON Schema with type 'object'")
        self._tools[tool.name] = tool
        return tool

    def tool(
        self,
        name: str,
        description: str,
        input_schema: JsonDict | None = None,
        *,
        title: str | None = None,
        annotations: JsonDict | None = None,
    ) -> Callable[[ToolHandler], ToolHandler]:
        """Decorator form of `register`; the schema defaults to an object without properties."""

        def decorate(handler: ToolHandler) -> ToolHandler:
            schema = input_schema if input_schema is not None else {"type": "object", "properties": {}}
            self.register(Tool(name, description, schema, handler, title=title, annotations=annotations))
            return handler

        return decorate

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def __len__(self) -> int:
        return len(self._tools)

    def __contains__(self, name: object) -> bool:
        return name in self._tools

    def tools(self) -> list[Tool]:
        return list(self._tools.values())


# ---------------------------------------------------------------------- argument validation

_JSON_TYPES: Mapping[str, Callable[[Any], bool]] = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "boolean": lambda v: isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, int | float) and not isinstance(v, bool),
    "null": lambda v: v is None,
}


def validate_arguments(schema: Mapping[str, Any], value: Any, where: str = "") -> list[str]:
    """Check `value` against the subset of JSON Schema the tools use; returns German error texts.

    Supported: type (also a list), enum, const, required, properties, additionalProperties (bool),
    items, minItems/maxItems, minLength/maxLength, minimum/maximum. Anything else is not checked –
    handlers still validate what matters to them.
    """
    label = where or "Argumente"
    errors: list[str] = []
    expected = schema.get("type")
    if expected is not None:
        types = [expected] if isinstance(expected, str) else list(expected)
        if not any(_JSON_TYPES.get(t, lambda _v: True)(value) for t in types):
            return [f"{label}: erwartet {' oder '.join(types)}"]
    if "enum" in schema and value not in schema["enum"]:
        allowed = ", ".join(json.dumps(v, ensure_ascii=False) for v in schema["enum"])
        errors.append(f"{label}: erlaubt sind {allowed}")
    if "const" in schema and value != schema["const"]:
        errors.append(f"{label}: muss {json.dumps(schema['const'], ensure_ascii=False)} sein")
    if isinstance(value, dict):
        props: Mapping[str, Any] = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{_join(where, key)}: fehlt")
        for key, item in value.items():
            if key in props:
                errors.extend(validate_arguments(props[key], item, _join(where, key)))
            elif schema.get("additionalProperties") is False:
                errors.append(f"{_join(where, key)}: unbekannt")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{label}: mindestens {schema['minItems']} Einträge")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{label}: höchstens {schema['maxItems']} Einträge")
        if isinstance(schema.get("items"), dict):
            for index, item in enumerate(value):
                errors.extend(validate_arguments(schema["items"], item, f"{label}[{index}]"))
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{label}: mindestens {schema['minLength']} Zeichen")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{label}: höchstens {schema['maxLength']} Zeichen")
    if _JSON_TYPES["number"](value):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{label}: mindestens {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{label}: höchstens {schema['maximum']}")
    return errors


def _join(where: str, key: str) -> str:
    return f"{where}.{key}" if where else key


# ------------------------------------------------------------------------------------ server


class _ProtocolError(Exception):
    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


def _error(request_id: RequestId | None, code: int, message: str, data: Any = None) -> JsonDict:
    err: JsonDict = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": JSONRPC_VERSION, "id": request_id, "error": err}


def _valid_id(value: Any) -> bool:
    return isinstance(value, str | int) and not isinstance(value, bool)


class McpServer:
    """Dispatches parsed JSON-RPC messages to the MCP methods and the tool registry."""

    def __init__(
        self,
        registry: ToolRegistry,
        *,
        name: str = "songbridge",
        version: str = "dev",
        instructions: str | None = None,
    ) -> None:
        self.registry = registry
        self.name = name
        self.version = version
        self.instructions = instructions
        self.protocol_version: str | None = None  # negotiated by `initialize`
        self.client_info: JsonDict = {}
        self.initialized = False  # set by `notifications/initialized`
        self._methods: dict[str, Callable[[JsonDict], JsonDict]] = {
            "initialize": self._initialize,
            "ping": lambda _params: {},
            "tools/list": self._tools_list,
            "tools/call": self._tools_call,
        }

    # ------------------------------------------------------------------------ entry points

    def handle_line(self, line: str) -> str | None:
        """One line from the client → one line for stdout (without newline), or None."""
        if not line.strip():
            return None
        try:
            message = json.loads(line)
        except (ValueError, RecursionError) as exc:
            log.warning("Ungültiges JSON vom Client: %s", exc)
            return self._dump(_error(None, PARSE_ERROR, "Parse error"))
        response = self.handle(message)
        return None if response is None else self._dump(response)

    def handle(self, message: Any) -> JsonDict | list[JsonDict] | None:
        """A parsed message (object or batch) → response(s), or None for notifications."""
        if isinstance(message, list):
            if not message:
                return _error(None, INVALID_REQUEST, "Invalid Request: empty batch")
            responses = [r for r in (self._handle_one(m) for m in message) if r is not None]
            return responses or None
        return self._handle_one(message)

    # ------------------------------------------------------------------------- dispatching

    def _handle_one(self, message: Any) -> JsonDict | None:
        if not isinstance(message, dict):
            return _error(None, INVALID_REQUEST, "Invalid Request: expected an object")
        has_id = "id" in message
        request_id = message.get("id")
        if "method" not in message and ("result" in message or "error" in message):
            return None  # a response to a request of ours – we send none, so ignore it
        if message.get("jsonrpc") != JSONRPC_VERSION:
            return _error(request_id if _valid_id(request_id) else None, INVALID_REQUEST,
                          "Invalid Request: jsonrpc must be \"2.0\"")
        method = message.get("method")
        if not isinstance(method, str):
            return _error(request_id if _valid_id(request_id) else None, INVALID_REQUEST,
                          "Invalid Request: method must be a string")
        if has_id and not _valid_id(request_id):
            return _error(None, INVALID_REQUEST, "Invalid Request: id must be a string or an integer")
        params = message.get("params", {})
        if not has_id:
            self._notification(method, params)
            return None
        assert request_id is not None  # narrowed by _valid_id above
        if params is None:
            params = {}
        if not isinstance(params, dict):
            return _error(request_id, INVALID_PARAMS, "Invalid params: expected an object")
        handler = self._methods.get(method)
        if handler is None:
            return _error(request_id, METHOD_NOT_FOUND, f"Method not found: {method}")
        try:
            result = handler(params)
        except _ProtocolError as exc:
            return _error(request_id, exc.code, exc.message, exc.data)
        except Exception:
            log.exception("Interner Fehler bei %s", method)
            return _error(request_id, INTERNAL_ERROR, "Internal error")
        return {"jsonrpc": JSONRPC_VERSION, "id": request_id, "result": result}

    def _notification(self, method: str, params: Any) -> None:
        if method == "notifications/initialized":
            self.initialized = True
        elif method == "notifications/cancelled":
            pass  # requests are handled synchronously; nothing left to cancel
        else:
            log.debug("Unbekannte Benachrichtigung ignoriert: %s", method)

    # ----------------------------------------------------------------------------- methods

    def _initialize(self, params: JsonDict) -> JsonDict:
        requested = params.get("protocolVersion")
        if not isinstance(requested, str):
            raise _ProtocolError(INVALID_PARAMS, "Invalid params: protocolVersion must be a string")
        self.protocol_version = requested if requested in SUPPORTED_PROTOCOL_VERSIONS else LATEST_PROTOCOL_VERSION
        info = params.get("clientInfo")
        self.client_info = info if isinstance(info, dict) else {}
        log.info("initialize: Client %s, Protokoll %s → %s", self.client_info.get("name", "?"), requested,
                 self.protocol_version)
        result: JsonDict = {
            "protocolVersion": self.protocol_version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": self.name, "version": self.version},
        }
        if self.instructions:
            result["instructions"] = self.instructions
        return result

    def _tools_list(self, params: JsonDict) -> JsonDict:
        # No pagination: the list is short. A cursor from the client is accepted and ignored.
        return {"tools": [t.to_json() for t in self.registry.tools()]}

    def _tools_call(self, params: JsonDict) -> JsonDict:
        name = params.get("name")
        if not isinstance(name, str):
            raise _ProtocolError(INVALID_PARAMS, "Invalid params: name must be a string")
        tool = self.registry.get(name)
        if tool is None:
            raise _ProtocolError(INVALID_PARAMS, f"Unknown tool: {name}")
        arguments = params.get("arguments")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            raise _ProtocolError(INVALID_PARAMS, "Invalid params: arguments must be an object")
        errors = validate_arguments(tool.input_schema, arguments)
        if errors:
            return ToolResult("Ungültige Eingabe für „" + name + "“: " + "; ".join(errors), is_error=True).to_json()
        try:
            outcome = tool.handler(arguments)
        except ToolError as exc:
            return ToolResult(str(exc) or f"„{name}“ ist fehlgeschlagen.", is_error=True).to_json()
        except Exception:
            log.exception("Werkzeug %s ist abgestürzt", name)
            return ToolResult(INTERNAL_TOOL_ERROR_TEXT.format(name=name), is_error=True).to_json()
        if isinstance(outcome, ToolResult):
            return outcome.to_json()
        if isinstance(outcome, str):
            return ToolResult(outcome).to_json()
        log.error("Werkzeug %s lieferte %s statt Text", name, type(outcome).__name__)
        return ToolResult(INTERNAL_TOOL_ERROR_TEXT.format(name=name), is_error=True).to_json()

    # -------------------------------------------------------------------------------- misc

    @staticmethod
    def _dump(response: JsonDict | list[JsonDict]) -> str:
        # ensure_ascii=False keeps umlauts readable; the line itself is UTF-8 on the wire.
        return json.dumps(response, ensure_ascii=False, separators=(",", ":"))

    # ------------------------------------------------------------------------------ serving

    def serve(self, stdin: TextIO, stdout: TextIO) -> None:
        """Read newline-delimited messages until EOF; write each response as one line and flush."""
        while True:
            line = stdin.readline()
            if not line:
                return
            try:
                out = self.handle_line(line)
            except Exception:  # last line of defence: the loop must not die on one message
                log.exception("Nachricht konnte nicht verarbeitet werden")
                out = self._dump(_error(None, INTERNAL_ERROR, "Internal error"))
            if out is not None:
                stdout.write(out + "\n")
                stdout.flush()


def serve_stdio(server: McpServer) -> None:
    """Serve on the process' stdin/stdout (UTF-8, `\\n`); any other print() goes to stderr meanwhile."""
    real_stdin, real_stdout = sys.stdin, sys.stdout
    wrappers: list[io.TextIOWrapper] = []
    stdin: TextIO = real_stdin
    stdout: TextIO = real_stdout
    if hasattr(real_stdin, "buffer"):
        stdin = io.TextIOWrapper(real_stdin.buffer, encoding="utf-8", errors="replace")
        wrappers.append(stdin)
    if hasattr(real_stdout, "buffer"):
        real_stdout.flush()  # nothing written earlier may end up between protocol lines
        stdout = io.TextIOWrapper(real_stdout.buffer, encoding="utf-8", newline="\n", write_through=True)
        wrappers.append(stdout)
    sys.stdout = sys.stderr
    try:
        server.serve(stdin, stdout)
    finally:
        sys.stdout = real_stdout
        for wrapper in wrappers:
            wrapper.detach()  # leave the process' own streams open
