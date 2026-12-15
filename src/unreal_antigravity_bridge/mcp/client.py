"""Sequential Streamable HTTP / SSE JSON-RPC 2.0 client for Unreal Engine MCP."""

from __future__ import annotations

import http.client
import ipaddress
import json
import ntpath
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import suppress
from typing import Any, BinaryIO

from unreal_antigravity_bridge.errors import (
    IdentityVerificationError,
    MCPError,
    SecurityViolationError,
)


def validate_endpoint(url: str) -> str:
    """Validate that *url* is a plain loopback HTTP MCP URL without credentials or query strings."""
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "http" or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Only plain loopback HTTP MCP URLs without credentials/query/fragment are allowed")
    host = parsed.hostname
    local = False
    if host == "localhost":
        local = True
    elif host:
        try:
            local = ipaddress.ip_address(host).is_loopback
        except ValueError:
            local = False
    if not local or not parsed.path or (parsed.port is not None and not 1 <= parsed.port <= 65535):
        raise ValueError("MCP endpoint must be on loopback with an explicit path")
    return url


def unpack(message: Any, request_id: int) -> Any:
    """Validate and unwrap a JSON-RPC 2.0 response payload."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or message.get("id") != request_id:
        raise MCPError("Invalid JSON-RPC response or mismatched response id")
    if "error" in message:
        raise MCPError("JSON-RPC error: " + json.dumps(message["error"]))
    if "result" not in message:
        raise MCPError("JSON-RPC response has no result")
    return message["result"]


def read_response(stream: BinaryIO, content_type: str, request_id: int) -> Any:
    """Read an ``application/json`` or ``text/event-stream`` MCP response."""
    try:
        if "application/json" in content_type:
            return unpack(json.load(stream), request_id)
        if "text/event-stream" in content_type:
            data: list[str] = []
            for raw_line in stream:
                line = raw_line.decode("utf-8").rstrip("\r\n")
                if line.startswith("data:"):
                    data.append(line[5:].lstrip(" "))
                elif not line and data:
                    message = json.loads("\n".join(data))
                    data = []
                    if message.get("id") == request_id:
                        return unpack(message, request_id)
            raise MCPError("SSE stream ended without the requested response")
    except (ValueError, UnicodeError) as exc:
        raise MCPError(f"Malformed MCP response: {exc}") from exc
    raise MCPError(f"Unsupported MCP content type: {content_type}")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse HTTP redirects to prevent SSRF or off-loopback redirection."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: Any, headers: Any, newurl: str) -> None:
        raise SecurityViolationError("MCP HTTP redirect refused: " + str(code))


class Client:
    """Loopback-only sequential Streamable HTTP and SSE MCP client."""

    SUPPORTED_PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")

    def __init__(
        self,
        endpoint: str = "http://127.0.0.1:8000/mcp",
        timeout: float = 30.0,
        max_transport_retries: int = 1,
    ) -> None:
        if timeout <= 0:
            raise ValueError("MCP client timeout must be positive")
        if max_transport_retries < 1:
            raise ValueError("max_transport_retries must be >= 1")
        self.endpoint = validate_endpoint(endpoint)
        self.timeout = float(timeout)
        self.max_transport_retries = int(max_transport_retries)
        self.session: str | None = None
        self.protocol: str | None = None
        self.sequence = 0
        self.transcript: list[dict[str, Any]] = []
        self._default_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        self.opener = self._default_opener
        parsed = urllib.parse.urlsplit(self.endpoint)
        self._host = parsed.hostname or "127.0.0.1"
        self._port = parsed.port or 80
        self._path = parsed.path or "/mcp"
        self._conn: http.client.HTTPConnection | None = None

    def close(self) -> None:
        """Close the persistent loopback HTTP connection, if open."""
        conn = getattr(self, "_conn", None)
        if conn is not None:
            with suppress(OSError):
                conn.close()
            self._conn = None

    def __del__(self) -> None:
        self.close()

    def _post_keepalive(
        self,
        body: bytes,
        headers: dict[str, str],
        method: str,
        payload: dict[str, Any],
        entry: dict[str, Any],
        notification: bool,
    ) -> Any:
        # Try existing keep-alive socket at most once if peer already closed an idle connection.
        reused = self._conn is not None
        for sock_attempt in range(2 if reused else 1):
            if self._conn is None:
                self._conn = http.client.HTTPConnection(self._host, self._port, timeout=self.timeout)
            try:
                self._conn.request("POST", self._path, body=body, headers=headers)
                response = self._conn.getresponse()
            except (http.client.HTTPException, OSError) as exc:
                self.close()
                if sock_attempt == 0 and reused and not notification:
                    reused = False
                    continue
                raise MCPError(f"{method}: {exc}") from exc

            if 300 <= response.status < 400:
                response.read()
                self.close()
                raise SecurityViolationError("MCP HTTP redirect refused: " + str(response.status))
            if response.status >= 400:
                reason = response.reason
                response.read()
                if response.will_close:
                    self.close()
                raise MCPError(f"{method}: HTTP {response.status} {reason}")

            session = response.getheader("Mcp-Session-Id")
            if method == "initialize" and session:
                self.session = session
            if notification:
                response.read()
                entry["http_status"] = response.status
                if response.will_close:
                    self.close()
                return None
            result = read_response(response, response.getheader("Content-Type", ""), payload["id"])
            if response.will_close:
                self.close()
            entry["result"] = result
            return result
        raise MCPError(f"{method}: closed keep-alive connection")

    def request(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        notification: bool = False,
        *,
        retry_transient: bool = False,
    ) -> Any:
        """Send a JSON-RPC 2.0 request or notification with explicit timeout and optional bounded retry."""
        self.sequence += 1
        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        if not notification:
            payload["id"] = self.sequence
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "Connection": "keep-alive",
        }
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        if self.protocol:
            headers["MCP-Protocol-Version"] = self.protocol

        entry: dict[str, Any] = {"request": payload}
        self.transcript.append(entry)
        body = json.dumps(payload).encode("utf-8")

        attempts = self.max_transport_retries if retry_transient else 1
        last_exc: Exception | None = None
        use_keepalive = self.opener is self._default_opener
        for attempt in range(1, attempts + 1):
            try:
                if use_keepalive:
                    return self._post_keepalive(body, headers, method, payload, entry, notification)
                req = urllib.request.Request(self.endpoint, data=body, headers=headers, method="POST")
                with self.opener.open(req, timeout=self.timeout) as response:
                    session = response.headers.get("Mcp-Session-Id")
                    if method == "initialize" and session:
                        self.session = session
                    if notification:
                        entry["http_status"] = response.status
                        return None
                    result = read_response(response, response.headers.get("Content-Type", ""), payload["id"])
                    entry["result"] = result
                    return result
            except (urllib.error.URLError, TimeoutError, OSError, MCPError) as exc:
                last_exc = exc
                if isinstance(exc, SecurityViolationError) or attempt >= attempts:
                    entry["error"] = str(exc)
                    if isinstance(exc, MCPError):
                        raise
                    raise MCPError(f"{method}: {exc}") from exc
                time.sleep(0.1)

        raise MCPError(f"{method}: {last_exc}")

    def initialize(self) -> dict[str, Any]:
        """Negotiate MCP session and send ``notifications/initialized``."""
        result = self.request(
            "initialize",
            {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "unreal-antigravity-bridge", "version": "0.1.0"},
            },
        )
        if not isinstance(result, dict) or not isinstance(result.get("serverInfo"), dict):
            raise MCPError("Invalid initialize result: missing serverInfo")
        self.protocol = result.get("protocolVersion")
        if self.protocol not in self.SUPPORTED_PROTOCOLS:
            raise MCPError(f"Unsupported negotiated protocol: {self.protocol}")
        self.request("notifications/initialized", notification=True)
        return result

    def tools(self) -> list[dict[str, Any]]:
        """Paginate through ``tools/list`` with cycle protection."""
        tools: list[dict[str, Any]] = []
        seen: set[str] = set()
        params: dict[str, Any] = {}
        while True:
            result = self.request("tools/list", params, retry_transient=True)
            if not isinstance(result, dict) or not isinstance(result.get("tools"), list):
                raise MCPError("Invalid tools/list result")
            tools.extend(result["tools"])
            cursor = result.get("nextCursor")
            if not cursor:
                return tools
            if cursor in seen:
                raise MCPError("Repeated tools/list pagination cursor")
            seen.add(cursor)
            params = {"cursor": cursor}

    def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Invoke an MCP tool and raise :class:`MCPError` if ``isError`` is set."""
        result = self.request("tools/call", {"name": name, "arguments": arguments})
        if not isinstance(result, dict) or result.get("isError"):
            raise MCPError(f"Tool {name} failed: {json.dumps(result)}")
        return result


def content(result: dict[str, Any]) -> Any:
    """Extract structured or JSON-decoded text content from an MCP ``tools/call`` result."""
    if "structuredContent" in result:
        return result["structuredContent"]
    texts = [x["text"] for x in result.get("content", []) if x.get("type") == "text"]
    if len(texts) == 1:
        try:
            return json.loads(texts[0])
        except ValueError:
            return texts[0]
    return texts


def verify_project(actual: str | None, expected: str | object) -> None:
    """Verify two Windows ``.uproject`` paths match case-insensitively."""
    if not actual or ntpath.normcase(ntpath.abspath(actual)) != ntpath.normcase(
        ntpath.abspath(str(expected))
    ):
        raise IdentityVerificationError(f"Project identity mismatch: expected {expected!s}, got {actual!s}")
