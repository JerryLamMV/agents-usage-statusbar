from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "agents-usage-statusbar"


def validate_layout() -> None:
    for path in (ROOT / ".agents" / "plugins" / "marketplace.json", PLUGIN / "plugin.json", PLUGIN / "mcp.json"):
        json.loads(path.read_text(encoding="utf-8-sig"))
    marketplace = json.loads((ROOT / ".agents" / "plugins" / "marketplace.json").read_text(encoding="utf-8-sig"))
    entry = marketplace["plugins"][0]
    if entry.get("policy", {}).get("authentication") not in ("ON_INSTALL", "ON_USE"):
        raise SystemExit("marketplace authentication must be ON_INSTALL or ON_USE")
    source = (ROOT / entry["source"]["path"]).resolve()
    if source != PLUGIN.resolve():
        raise SystemExit(f"marketplace plugin path mismatch: {source}")
    manifest = json.loads((PLUGIN / "plugin.json").read_text(encoding="utf-8-sig"))
    if manifest["name"] != entry["name"]:
        raise SystemExit("plugin name does not match marketplace entry")
    mcp = json.loads((PLUGIN / "mcp.json").read_text(encoding="utf-8-sig"))
    if "${PLUGIN_ROOT}/server/mcp_entry.py" not in mcp["mcpServers"]["codex_usage"]["args"]:
        raise SystemExit("MCP entry does not use PLUGIN_ROOT")
    for name in ("app.js", "styles.css"):
        path = PLUGIN / "ui" / "dist" / name
        if not path.is_file():
            raise SystemExit(f"missing UI build output: {name}")
        if "cdn.jsdelivr.net" in path.read_text(encoding="utf-8") or "unpkg.com" in path.read_text(encoding="utf-8"):
            raise SystemExit("UI build contains an external CDN")


def main() -> int:
    parser = argparse.ArgumentParser(prog="check")
    parser.add_argument("--quick", action="store_true", help="Run all tests and layout checks")
    parser.add_argument("--skip-ui-build", action="store_true", help="Skip only the npm build test, not recommended")
    args = parser.parse_args()
    if not args.quick:
        parser.error("use --quick")
    validate_layout()
    if args.skip_ui_build:
        command = [sys.executable, "-B", "-m", "unittest", "-v", "tests.test_basics", "tests.test_parser", "tests.test_repository", "tests.test_service", "tests.test_cli", "tests.test_mcp_server"]
    else:
        command = [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-t", ".", "-v"]
    result = subprocess.run(command, cwd=ROOT)
    if result.returncode:
        return result.returncode
    validate_layout()
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
