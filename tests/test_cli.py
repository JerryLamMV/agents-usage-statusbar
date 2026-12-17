import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.fixtures import BASE_MS, session_event, usage_record, write_rollout


CLI = Path(__file__).resolve().parents[1] / "plugins" / "agents-usage-statusbar" / "server" / "usage_cli.py"


class CliTests(unittest.TestCase):
    def command(self, home: Path, cache: Path, *args: str, env_extra: dict | None = None) -> subprocess.CompletedProcess:
        env = dict(os.environ)
        env.pop("CODEX_HOME", None)
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            [sys.executable, "-B", str(CLI), "--codex-home", str(home), "--cache-dir", str(cache), *args],
            text=True, capture_output=True, env=env, timeout=20,
        )

    def test_three_subcommands_emit_json_without_changing_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            cache = Path(tmp) / "cache"
            rollout = write_rollout(home / "sessions" / "rollout-test.jsonl", [session_event(), usage_record("turn-1", "resp-1", 10, BASE_MS)])
            before = hashlib.sha256(rollout.read_bytes()).hexdigest()
            sessions = self.command(home, cache, "sessions")
            self.assertEqual(sessions.returncode, 0, sessions.stderr)
            self.assertEqual(json.loads(sessions.stdout)["sessions"][0]["thread_id"], "thread-1")
            session = self.command(home, cache, "session", "--thread-id", "thread-1", "--timezone", "Asia/Shanghai")
            self.assertEqual(session.returncode, 0, session.stderr)
            self.assertEqual(json.loads(session.stdout)["totals"]["total_tokens"], 110)
            daily = self.command(home, cache, "daily", "--days", "2", "--timezone", "Asia/Shanghai", "--pretty")
            self.assertEqual(daily.returncode, 0, daily.stderr)
            self.assertEqual(len(json.loads(daily.stdout)["days"]), 2)
            self.assertEqual(hashlib.sha256(rollout.read_bytes()).hexdigest(), before)
            self.assertTrue(list(cache.glob("*.json")))

    def test_invalid_inputs_fail_without_stdout(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            cache = Path(tmp) / "cache"
            invalid_days = self.command(home, cache, "daily", "--days", "0", "--timezone", "Asia/Shanghai")
            self.assertNotEqual(invalid_days.returncode, 0)
            self.assertEqual(invalid_days.stdout, "")
            self.assertIn("days", invalid_days.stderr)
            unknown = self.command(home, cache, "session", "--thread-id", "missing", "--timezone", "Asia/Shanghai")
            self.assertNotEqual(unknown.returncode, 0)
            self.assertEqual(unknown.stdout, "")

    def test_timezone_can_come_from_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            write_rollout(home / "sessions" / "rollout-test.jsonl", [session_event()])
            result = self.command(home, Path(tmp) / "cache", "daily", "--days", "1", env_extra={"CODEX_USAGE_TIMEZONE": "Asia/Shanghai"})
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["timezone"], "Asia/Shanghai")


if __name__ == "__main__":
    unittest.main()
