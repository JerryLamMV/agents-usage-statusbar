import json
import tempfile
import unittest
from pathlib import Path

from codex_usage.parser import analyze_file
from tests.fixtures import BASE_MS, item_completed, session_event, task_complete, task_started, turn_context, usage_record, write_rollout


class ParserTests(unittest.TestCase):
    def test_request_timing_uses_generation_items_and_tool_boundary(self):
        t0 = BASE_MS
        rows = [
            session_event(),
            task_started("turn-1", t0),
            turn_context("turn-1"),
            item_completed("turn-1", "Reasoning", t0 + 2000, t0 + 5000),
            item_completed("turn-1", "AgentMessage", t0 + 5000, t0 + 6000),
            usage_record("turn-1", "resp-1", 600, t0 + 6010),
            item_completed("turn-1", "CommandExecution", t0 + 6100, t0 + 9000, command="PRIVATE COMMAND"),
            item_completed("turn-1", "Reasoning", t0 + 11000, t0 + 14000),
            usage_record("turn-1", "resp-2", 600, t0 + 14000),
            task_complete("turn-1", t0 + 15000, 15000, 1900),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = write_rollout(Path(tmp) / "rollout.jsonl", rows)
            result = analyze_file(path)
        self.assertEqual(len(result["requests"]), 2)
        first, second = result["requests"]
        self.assertEqual(first["ttft_ms"], 2000)
        self.assertEqual(first["generation_ms"], 4010)
        self.assertAlmostEqual(first["speed_tps"], 600 * 1000 / 4010)
        self.assertEqual(second["ttft_ms"], 2000)
        self.assertEqual(second["generation_ms"], 3000)
        self.assertAlmostEqual(second["speed_tps"], 200)
        self.assertEqual(result["turn_meta"]["turn-1"]["official_ttft_ms"], 1900)
        self.assertEqual(result["turn_meta"]["turn-1"]["duration_ms"], 15000)
        serialized = json.dumps(result)
        self.assertNotIn("PRIVATE COMMAND", serialized)
        self.assertNotIn("PRIVATE USER MESSAGE", serialized)

    def test_short_or_missing_generation_interval_has_no_speed(self):
        t0 = BASE_MS
        rows = [
            session_event(),
            task_started("turn-short", t0),
            item_completed("turn-short", "Reasoning", t0 + 100, t0 + 150),
            usage_record("turn-short", "resp-short", 100, t0 + 150),
            task_started("turn-missing", t0 + 1000),
            usage_record("turn-missing", "resp-missing", 100, t0 + 2000),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = write_rollout(Path(tmp) / "rollout.jsonl", rows)
            result = analyze_file(path)
        short = next(row for row in result["requests"] if row["response_id"] == "resp-short")
        missing = next(row for row in result["requests"] if row["response_id"] == "resp-missing")
        self.assertEqual(short["generation_ms"], 50)
        self.assertIsNone(short["speed_tps"])
        self.assertIsNone(missing["ttft_ms"])
        self.assertIsNone(missing["generation_ms"])
        self.assertIsNone(missing["speed_tps"])

    def test_incomplete_tail_is_counted_without_losing_valid_rows(self):
        t0 = BASE_MS
        with tempfile.TemporaryDirectory() as tmp:
            path = write_rollout(Path(tmp) / "rollout.jsonl", [session_event(), task_started("turn-1", t0), usage_record("turn-1", "resp-1", 10, t0 + 500)], trailing='{"timestamp":')
            result = analyze_file(path)
        self.assertEqual(result["malformed_lines"], 1)
        self.assertEqual(len(result["requests"]), 1)
        self.assertEqual(result["session_meta"]["thread-1"]["cwd"], "D:/work/project")


if __name__ == "__main__":
    unittest.main()
