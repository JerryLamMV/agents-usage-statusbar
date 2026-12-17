from pathlib import Path
import os

from codex_usage.mcp_server import McpServer, serve_stdio
from codex_usage.repository import UsageRepository
from codex_usage.service import UsageService

home = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex")))
cache = os.environ.get("CODEX_USAGE_CACHE_DIR")
html_dir = Path(os.environ.get("CODEX_USAGE_HTML_DIR", str(Path(__file__).resolve().parent.parent / "ui" / "dist")))
service = UsageService(UsageRepository(home, cache_dir=Path(cache) if cache else None))
serve_stdio(McpServer(service, html_dir))
