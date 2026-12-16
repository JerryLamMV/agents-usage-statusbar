import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timezone
from pathlib import Path

from codex_usage.repository import UsageRepository
from codex_usage.service import UsageService
from tests.fixtures import BASE_MS, item_completed, session_event, event, task_complete, task_started, turn_context, usage_record, write_rollout


def ms_for(value: str) -> int:
    return round(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() * 1000)


def snapshot(ms: int, input_tokens: int, output_tokens: int) -> dict:
    return event("event_msg", {"type": "token_count", "info": {"total_token_usage": {
        "input_tokens": input_tokens, "cached_input_tokens": 0, "cache_write_input_tokens": 0,
        "output_tokens": output_tokens, "reasoning_output_tokens": 0,
        "total_tokens": input_tokens + output_tokens,
    }}}, ms)


class FixtureDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls.fromtimestamp(BASE_MS / 1000, tz)


@patch("codex_usage.service.datetime", FixtureDateTime)
class ServiceTests(unittest.TestCase):
    def make_service(self, tmp: str, rows_by_path: dict[str, list[dict]], timezone: str = "Asia/Shanghai") -> UsageService:
        home = Path(tmp) / "home"
        for name, rows in rows_by_path.items():
            write_rollout(home / name, rows)
        return UsageService(UsageRepository(home, cache_dir=Path(tmp) / "cache", timezone=timezone))

    def test_daily_uses_local_dates_and_fills_missing_days(self):
        early = ms_for("2026-12-15T14:30:00Z")
        late = ms_for("2026-12-15T16:30:00Z")
        with tempfile.TemporaryDirectory() as tmp:
            service = self.make_service(tmp, {"sessions/rollout-test.jsonl": [
                session_event(),
                usage_record("turn-1", "resp-1", 10, early),
                usage_record("turn-2", "resp-2", 20, late),
            ]})
            result = service.get_daily_usage(days=2)
        self.assertEqual([row["date"] for row in result["days"]], ["2026-12-15", "2026-12-16"])
        self.assertEqual(result["days"][0]["usage"]["total_tokens"], 110)
        self.assertEqual(result["days"][1]["usage"]["total_tokens"], 120)
        self.assertEqual(result["totals"]["total_tokens"], 230)
        self.assertFalse(result["partial"])

    def test_modern_records_replace_legacy_deltas_and_keep_unassigned_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            service = self.make_service(tmp, {"sessions/rollout-test.jsonl": [
                session_event(), snapshot(BASE_MS - 1000, 1000, 0), usage_record("turn-1", "resp-1", 10, BASE_MS), snapshot(BASE_MS, 1900, 100),
            ]})
            session = service.get_session_usage("thread-1")
            daily = service.get_daily_usage(days=1)
        self.assertEqual(session["recorded_totals"]["total_tokens"], 110)
        self.assertEqual(session["totals"]["total_tokens"], 2000)
        self.assertEqual(session["unassigned_tokens"], 1890)
        self.assertEqual(daily["totals"]["total_tokens"], 110)
        self.assertTrue(session["partial"])
        self.assertTrue(daily["partial"])

    def test_session_metrics_use_latest_completed_turn_and_latest_measured_request(self):
        t0 = BASE_MS
        rows = [
            session_event(), task_started("turn-1", t0), turn_context("turn-1"),
            item_completed("turn-1", "Reasoning", t0 + 2000, t0 + 5000),
            item_completed("turn-1", "AgentMessage", t0 + 5000, t0 + 6000),
            usage_record("turn-1", "resp-1", 600, t0 + 6010),
            item_completed("turn-1", "CommandExecution", t0 + 6100, t0 + 9000),
            item_completed("turn-1", "Reasoning", t0 + 11000, t0 + 14000),
            usage_record("turn-1", "resp-2", 600, t0 + 14000),
            task_complete("turn-1", t0 + 15000, 15000, 1900),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            service = self.make_service(tmp, {"sessions/rollout-test.jsonl": rows})
            result = service.get_session_usage("thread-1")
        self.assertEqual(result["metrics"]["ttft_ms"], 1900)
        self.assertEqual(result["metrics"]["ttft_source"], "turn_official")
        self.assertAlmostEqual(result["metrics"]["tokens_per_second"], 200)
        self.assertEqual(result["metrics"]["speed_requests"], 2)
        self.assertEqual(result["metrics"]["speed_coverage"], 1)
        self.assertEqual(result["turns"][0]["official_ttft_ms"], 1900)
        self.assertEqual(result["turns"][0]["request_count"], 2)
        self.assertEqual(result["selection"]["mode"], "explicit")

    def test_including_children_accounts_for_each_threads_history_once(self):
        child = session_event("child")
        child["payload"]["parent_thread_id"] = "thread-1"
        with tempfile.TemporaryDirectory() as tmp:
            service = self.make_service(tmp, {
                "sessions/rollout-parent.jsonl": [session_event(), usage_record("turn", "resp", 10, BASE_MS)],
                "archived_sessions/rollout-child.jsonl": [child, snapshot(BASE_MS, 50, 5)],
            })
            combined = service.get_session_usage("thread-1", include_children=True)
            self.assertEqual(combined["totals"]["total_tokens"], 165)
            self.assertEqual(combined["totals"]["output_tokens"], 15)
            self.assertEqual(combined["unassigned_tokens"], 55)
            self.assertEqual(service.get_session_usage("thread-1")["totals"]["total_tokens"], 110)
            self.assertEqual(service.get_daily_usage(1)["totals"]["total_tokens"], 110)

    def test_completed_turns_without_start_events_keep_distinct_official_ttft(self):
        rows = [session_event(), usage_record("t1", "r1", 10, BASE_MS),
                task_complete("t1", BASE_MS + 1, 2500, 1100),
                usage_record("t2", "r2", 15, BASE_MS + 3000),
                task_complete("t2", BASE_MS + 3001, 2000, 900)]
        with tempfile.TemporaryDirectory() as tmp:
            service = self.make_service(tmp, {"sessions/rollout-test.jsonl": rows})
            result = service.get_session_usage("thread-1")
        self.assertEqual(result["metrics"]["ttft_ms"], 900)
        self.assertEqual([turn["ttft_ms"] for turn in result["turns"]], [900, 1100])

    def test_empty_home_and_invalid_days(self):
        with tempfile.TemporaryDirectory() as tmp:
            service = self.make_service(tmp, {})
            result = service.get_daily_usage(days=3)
            self.assertEqual([row["usage"]["total_tokens"] for row in result["days"]], [0, 0, 0])
            self.assertEqual(result["file_count"], 0)
            self.assertFalse(result["partial"])
            with self.assertRaises(ValueError):
                service.get_daily_usage(days=0)
            with self.assertRaises(ValueError):
                service.get_daily_usage(days=366)
            with self.assertRaises(ValueError):
                service.get_session_usage("missing-thread")


if __name__ == "__main__":
    unittest.main()
