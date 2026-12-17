import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from tests.fixtures import session_event, usage_record, write_rollout


ENTRY = Path(__file__).resolve().parents[1] / "plugins" / "agents-usage-statusbar" / "server" / "mcp_entry.py"


class RpcProcess:
    def __init__(self, home: Path, cache: Path, html: Path):
        env = dict(os.environ)
        env.pop("CODEX_THREAD_ID", None)
        env.pop("OPENAI_THREAD_ID", None)
        env.update({"CODEX_HOME": str(home), "CODEX_USAGE_CACHE_DIR": str(cache), "CODEX_USAGE_TIMEZONE": "Asia/Shanghai", "CODEX_USAGE_HTML_DIR": str(html), "PYTHONUTF8": "1"})
        self.process = subprocess.Popen([sys.executable, "-B", str(ENTRY)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", env=env, bufsize=1)

    def send(self, message: dict) -> dict | None:
        self.process.stdin.write(json.dumps(message, separators=(",", ":")) + "\n")
        self.process.stdin.flush()
        if "id" not in message:
            return None
        line = self.process.stdout.readline()
        if not line:
            raise AssertionError("MCP server closed stdout")
        return json.loads(line)

    def close(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=5)
        self.process.stdout.close()
        self.process.stderr.close()


class McpServerTests(unittest.TestCase):
    def make_home(self, tmp: Path) -> Path:
        home = tmp / "home"
        now_ms = time.time_ns() // 1_000_000
        write_rollout(home / "sessions" / "rollout-test.jsonl", [session_event(ms=now_ms), usage_record("turn-1", "resp-1", 10, now_ms)])
        html = tmp / "html"
        html.mkdir()
        (html / "app.js").write_text("console.log('</script>')", encoding="utf-8")
        (html / "styles.css").write_text("body{color:inherit}", encoding="utf-8")
        return home

    def test_initialize_tools_resources_and_data_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = self.make_home(root)
            rpc = RpcProcess(home, root / "cache", root / "html")
            try:
                initialized = rpc.send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}})
                self.assertEqual(initialized["result"]["protocolVersion"], "2025-06-18")
                rpc.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
                self.assertEqual(rpc.send({"jsonrpc": "2.0", "id": 2, "method": "ping"})["result"], {})
                tools = rpc.send({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})["result"]["tools"]
                by_name = {tool["name"]: tool for tool in tools}
                self.assertEqual(set(by_name), {"list_sessions", "get_session_usage", "get_daily_usage", "open_session_panel", "open_daily_overview"})
                self.assertEqual(by_name["open_session_panel"]["_meta"]["openai/ui"]["entrypoints"], [{"type": "thread"}])
                self.assertEqual(by_name["open_daily_overview"]["_meta"]["openai/ui"]["entrypoints"], [{"type": "global"}])
                for name, title in (("open_session_panel", "会话用量"), ("open_daily_overview", "每日总览")):
                    tool = by_name[name]
                    self.assertIn(title, tool.get("title", ""))
                    self.assertIn("model", tool["_meta"]["ui"].get("visibility", ["model", "app"]))
                    self.assertTrue(tool["annotations"]["readOnlyHint"])
                self.assertEqual(by_name["open_session_panel"]["_meta"]["ui"]["resourceUri"], "ui://codex-usage/session.html")
                resources = rpc.send({"jsonrpc": "2.0", "id": 4, "method": "resources/list"})["result"]["resources"]
                self.assertEqual(len(resources), 2)
                resource_response = rpc.send({"jsonrpc": "2.0", "id": 5, "method": "resources/read", "params": {"uri": "ui://codex-usage/session.html"}})
                self.assertIn("result", resource_response, resource_response)
                resource = resource_response["result"]["contents"][0]
                self.assertEqual(resource["mimeType"], "text/html;profile=mcp-app")
                self.assertIn('data-view="session"', resource["text"])
                self.assertIn("console.log('<\\/script>')", resource["text"])
                self.assertNotIn("console.log('</script>')", resource["text"])
                daily = rpc.send({"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "get_daily_usage", "arguments": {"days": 2}}})["result"]
                self.assertEqual(daily["structuredContent"]["totals"]["total_tokens"], 110)
                self.assertTrue(daily["content"][0]["text"])
                session = rpc.send({"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "get_session_usage", "arguments": {"thread_id": "thread-1"}}})["result"]
                self.assertEqual(session["structuredContent"]["selection"]["mode"], "explicit")
                panel = rpc.send({"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "open_daily_overview", "arguments": {}}})["result"]
                self.assertEqual(panel["structuredContent"]["view"], "daily")
            finally:
                rpc.close()

    def test_panel_tracks_host_and_never_substitutes_a_recent_chat(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = self.make_home(root)
            rpc = RpcProcess(home, root / "cache", root / "html")
            try:
                def get(host_id, **arguments):
                    message = {"jsonrpc": "2.0", "id": 11, "method": "tools/call",
                               "params": {"name": "get_session_usage", "_meta": {"threadId": host_id},
                                          "arguments": arguments}}
                    return rpc.send(message)["result"]["structuredContent"]

                initial = get("thread-1")
                self.assertEqual(initial["selection"]["mode"], "host")
                self.assertEqual(get("thread-1", if_revision=initial["revision"]),
                                 {"unchanged": True, "thread_id": "thread-1"})
                waiting = get("thread-2", if_revision=initial["revision"])
                self.assertEqual(waiting["selection"]["mode"], "waiting")
                self.assertEqual(waiting["requests"], 0)
                self.assertIsNone(waiting["metrics"]["tokens_per_second"])
                pinned = get("thread-2", thread_id="thread-1")
                self.assertEqual(pinned["requests"], 1)
                self.assertEqual(pinned["selection"]["mode"], "explicit")
                with (home / "sessions" / "rollout-test.jsonl").open("a", encoding="utf-8") as f:
                    print(json.dumps(usage_record("turn-2", "resp-2", 42, time.time_ns() // 1_000_000)), file=f)
                changed = get("thread-1", if_revision=initial["revision"])
                self.assertEqual(changed["requests"], 2)
                self.assertNotEqual(initial["revision"], changed["revision"])
            finally:
                rpc.close()

    def test_desktop_discovers_static_resources_without_template_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rpc = RpcProcess(self.make_home(root), root / "cache", root / "html")
            try:
                result = rpc.send({"jsonrpc": "2.0", "id": 1, "method": "resources/templates/list"})
                self.assertEqual(result.get("result"), {"resourceTemplates": []})
            finally:
                rpc.close()

    def test_empty_history_returns_zero_requests_in_session_tool(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rpc = RpcProcess(root / "empty", root / "cache", root / "html")
            try:
                response = rpc.send({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                     "params": {"name": "get_session_usage", "arguments": {}}})
                self.assertIn("result", response)
                data = response["result"]["structuredContent"]
                self.assertEqual(data["requests"], 0)
                self.assertEqual(data["selection"]["mode"], "empty")
            finally:
                rpc.close()

    def test_invalid_tool_input_and_unknown_method_are_structured(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = self.make_home(root)
            rpc = RpcProcess(home, root / "cache", root / "html")
            try:
                rpc.send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}})
                invalid = rpc.send({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "get_daily_usage", "arguments": {"days": 0}}})["result"]
                self.assertTrue(invalid["isError"])
                unknown = rpc.send({"jsonrpc": "2.0", "id": 3, "method": "not/a/method"})
                self.assertEqual(unknown["error"]["code"], -32601)
                missing_tool = rpc.send({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "missing", "arguments": {}}})
                self.assertEqual(missing_tool["error"]["code"], -32602)
            finally:
                rpc.close()


if __name__ == "__main__":
    unittest.main()
