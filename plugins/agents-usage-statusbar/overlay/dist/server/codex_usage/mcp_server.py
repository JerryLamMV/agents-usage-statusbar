from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .service import UsageService


SESSION_URI = "ui://codex-usage/session.html"
DAILY_URI = "ui://codex-usage/daily.html"
MIME_TYPE = "text/html;profile=mcp-app"
SUPPORTED_PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")


def _result(value: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": None, "result": value}


def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _tool_result(data: dict[str, Any], summary: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": summary}], "structuredContent": data, "isError": False}


def _tool_error(message: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": f"error: {message}"}], "isError": True}


class McpServer:
    def __init__(self, service: UsageService, html_dir: Path | str):
        self.service = service
        self.html_dir = Path(html_dir)

    def _tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "list_sessions",
                "description": "List recent local Codex sessions with structured usage totals. Does not read message bodies.",
                "inputSchema": {"type": "object", "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 200}, "include_children": {"type": "boolean"}}, "additionalProperties": False},
            },
            {
                "name": "get_session_usage",
                "description": "Return cumulative session tokens, latest TTFT, estimated generation speed and per-turn details.",
                "inputSchema": {"type": "object", "properties": {"thread_id": {"type": "string"}, "include_children": {"type": "boolean"}, "if_revision": {"type": "string", "description": "Optional panel refresh token from the last session response."}}, "additionalProperties": False},
            },
            {
                "name": "get_daily_usage",
                "description": "Return local-date Codex token totals for the requested number of days.",
                "inputSchema": {"type": "object", "properties": {"days": {"type": "integer", "minimum": 1, "maximum": 365}}, "additionalProperties": False},
            },
            {
                "name": "open_session_panel",
                "title": "Codex 会话用量",
                "annotations": {"title": "Codex 会话用量", "readOnlyHint": True, "openWorldHint": False},
                "description": "Open the session usage panel beside a conversation.",
                "inputSchema": {"type": "object", "properties": {"thread_id": {"type": "string"}}, "additionalProperties": False},
                "_meta": {
                    "ui": {"resourceUri": SESSION_URI, "visibility": ["model", "app"]},
                    "openai/ui": {"entrypoints": [{"type": "thread"}]},
                },
            },
            {
                "name": "open_daily_overview",
                "title": "Codex 每日总览",
                "annotations": {"title": "Codex 每日总览", "readOnlyHint": True, "openWorldHint": False},
                "description": "Open the daily Codex usage overview.",
                "inputSchema": {"type": "object", "properties": {"days": {"type": "integer", "minimum": 1, "maximum": 365}}, "additionalProperties": False},
                "_meta": {
                    "ui": {"resourceUri": DAILY_URI, "visibility": ["model", "app"]},
                    "openai/ui": {"entrypoints": [{"type": "global"}]},
                },
            },
        ]

    def _resources(self) -> list[dict[str, Any]]:
        return [
            {"uri": SESSION_URI, "name": "codex_usage_session", "title": "Codex 会话用量", "mimeType": MIME_TYPE},
            {"uri": DAILY_URI, "name": "codex_usage_daily", "title": "Codex 每日总览", "mimeType": MIME_TYPE},
        ]

    def _html(self, view: str) -> str:
        script = (self.html_dir / "app.js").read_text(encoding="utf-8")
        styles = (self.html_dir / "styles.css").read_text(encoding="utf-8")
        script = re.sub(r"</script", lambda _: "<\\/script", script, flags=re.IGNORECASE)
        styles = re.sub(r"</style", lambda _: "<\\/style", styles, flags=re.IGNORECASE)
        title = "Codex 会话用量" if view == "session" else "Codex 每日总览"
        return (
            '<!doctype html><html lang="zh-CN" data-view="' + view + '">'
            '<head><meta charset="utf-8"><meta name="color-scheme" content="light dark">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>' + title + '</title><style>' + styles + '</style></head>'
            '<body><main id="app" aria-live="polite"><div class="loading">正在读取本地用量…</div></main>'
            '<script type="module">' + script + '</script></body></html>'
        )

    def _call_tool(self, name: str, arguments: Any, meta: Any = None) -> dict[str, Any]:
        if not isinstance(arguments, dict):
            return _tool_error("arguments must be an object")
        try:
            if name == "list_sessions":
                data = self.service.list_sessions(arguments.get("limit", 30), arguments.get("include_children", False))
                return _tool_result(data, f"共 {data['total']} 个可选会话。")
            if name in {"get_session_usage", "open_session_panel"}:
                host_id = meta.get("threadId") if isinstance(meta, dict) else None
                explicit = arguments.get("thread_id")
                use_host = not explicit and isinstance(host_id, str) and bool(host_id.strip())
                thread_id = host_id if use_host else explicit
                children = arguments.get("include_children", False)
                revision = None
                if thread_id is not None and not isinstance(thread_id, str):
                    raise ValueError("thread_id must be a string")
                if name == "get_session_usage" and thread_id and not children:
                    # Sample before reading usage so writes during parsing invalidate the next poll.
                    revision = self.service.repository.session_revision(thread_id)
                    if revision and arguments.get("if_revision") == revision:
                        return _tool_result({"thread_id": thread_id, "unchanged": True}, "会话用量未变化。")
                data = self.service.get_session_usage(thread_id, children, host_thread=use_host)
                if name == "open_session_panel":
                    data["view"] = "session"
                if revision and "file_read_failed" not in data["warnings"] and data["selection"]["mode"] != "waiting":
                    data["revision"] = revision
                return _tool_result(data, f"会话累计 {data['totals']['total_tokens']:,} Token，{data['requests']:,} 个已归属请求。")
            if name == "get_daily_usage":
                data = self.service.get_daily_usage(arguments.get("days", 14))
                return _tool_result(data, f"所选区间累计 {data['totals']['total_tokens']:,} Token，{data['requests']:,} 个请求。")
            if name == "open_daily_overview":
                data = self.service.get_daily_usage(arguments.get("days", 14))
                data["view"] = "daily"
                return _tool_result(data, f"每日总览已就绪，区间累计 {data['totals']['total_tokens']:,} Token。")
        except (ValueError, OSError) as exc:
            return _tool_error(str(exc))
        return _error(None, -32602, f"Unknown tool: {name}")

    def handle_message(self, message: Any) -> dict[str, Any] | None:
        if not isinstance(message, dict) or not isinstance(message.get("method"), str):
            return _error(None, -32600, "Invalid Request")
        request_id = message.get("id")
        method = message["method"]
        if method.startswith("notifications/"):
            return None
        params = message.get("params") if isinstance(message.get("params"), dict) else {}
        try:
            if method == "initialize":
                requested = params.get("protocolVersion")
                protocol = requested if requested in SUPPORTED_PROTOCOLS else SUPPORTED_PROTOCOLS[0]
                response = _result({
                    "protocolVersion": protocol,
                    "capabilities": {"tools": {"listChanged": False}, "resources": {"subscribe": False, "listChanged": False}},
                    "serverInfo": {"name": "agents-usage-statusbar", "version": __version__},
                })
            elif method == "ping":
                response = _result({})
            elif method == "tools/list":
                response = _result({"tools": self._tools()})
            elif method == "resources/list":
                response = _result({"resources": self._resources()})
            elif method == "tools/call":
                result = self._call_tool(params.get("name"), params.get("arguments", {}), params.get("_meta"))
                if "error" in result:
                    return _error(request_id, result["error"]["code"], result["error"]["message"])
                response = _result(result)
            elif method == "resources/templates/list":
                response = _result({"resourceTemplates": []})
            elif method == "resources/read":
                uri = params.get("uri")
                if uri not in {SESSION_URI, DAILY_URI}:
                    return _error(request_id, -32602, f"Unknown resource: {uri}")
                view = "session" if uri == SESSION_URI else "daily"
                response = _result({"contents": [{"uri": uri, "mimeType": MIME_TYPE, "text": self._html(view), "_meta": {"ui": {"prefersBorder": True}}}]})
            else:
                return _error(request_id, -32601, f"Method not found: {method}")
        except (ValueError, OSError) as exc:
            return _error(request_id, -32600, str(exc))
        except Exception as exc:
            return _error(request_id, -32603, f"Internal error: {type(exc).__name__}")
        response["id"] = request_id
        return response


def serve_stdio(server: McpServer) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            response = _error(None, -32700, "Parse error")
        else:
            response = server.handle_message(message)
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n")
            sys.stdout.flush()
