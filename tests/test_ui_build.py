import shutil
import subprocess
import unittest
from pathlib import Path


UI = Path(__file__).resolve().parents[1] / "plugins" / "agents-usage-statusbar" / "ui"
NPM = shutil.which("npm.cmd") or shutil.which("npm")


class UiBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run([NPM, "ci"], cwd=UI, check=True, capture_output=True, text=True, timeout=180)
        subprocess.run([NPM, "run", "build"], cwd=UI, check=True, capture_output=True, text=True, timeout=180)

    def test_session_monitor(self):
        subprocess.run(["node", "--test", str(UI.parents[2] / "tests" / "monitor.test.mjs")], check=True, timeout=30)

    def test_bundle_contains_views_and_tool_calls(self):
        script = (UI / "dist" / "app.js").read_text(encoding="utf-8")
        for expected in ["list_sessions", "get_session_usage", "get_daily_usage", "session", "daily", "tools/call", "daily-metrics"]:
            self.assertIn(expected, script)
        self.assertIn("--", script)
        self.assertIn("loading", (UI / "dist" / "styles.css").read_text(encoding="utf-8"))

    def test_native_panels_keep_ttft_and_token_speed_as_primary_metrics(self):
        source = (UI / "src" / "view.js").read_text(encoding="utf-8")
        session = source[source.index("export function renderSession"):source.index("function chart")]
        daily = source[source.index("export function renderDaily"):]
        self.assertIn('metric("TTFT"', session)
        self.assertIn('metric("tok/s"', session)
        self.assertIn('metric("TTFT 中位数"', daily)
        self.assertIn('metric("tok/s 中位数"', daily)
        self.assertIn("daily-metrics", daily)
        css = (UI / "src" / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".daily-metrics", css)

    def test_bundle_has_no_runtime_cdn_or_external_stylesheet(self):
        for name in ("app.js", "styles.css"):
            text = (UI / "dist" / name).read_text(encoding="utf-8")
            self.assertNotIn("cdn.jsdelivr.net", text)
            self.assertNotIn("unpkg.com", text)


if __name__ == "__main__":
    unittest.main()
