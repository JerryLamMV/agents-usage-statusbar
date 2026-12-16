import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from codex_usage.repository import UsageRepository
from tests.fixtures import BASE_MS, event, item_completed, session_event, task_complete, task_started, turn_context, usage_record, write_rollout


def snapshot(ms: int, input_tokens: int, output_tokens: int) -> dict:
    return event("event_msg", {"type": "token_count", "info": {"total_token_usage": {
        "input_tokens": input_tokens,
        "cached_input_tokens": 0,
        "output_tokens": output_tokens,
        "reasoning_output_tokens": 0,
        "total_tokens": input_tokens + output_tokens,
    }}}, ms)


class RepositoryTests(unittest.TestCase):
    def test_legacy_snapshots_use_positive_deltas_after_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            cache = Path(tmp) / "cache"
            rows = [session_event(), snapshot(BASE_MS, 100, 20), snapshot(BASE_MS + 1000, 160, 40), snapshot(BASE_MS + 2000, 160, 30), snapshot(BASE_MS + 3000, 180, 50)]
            write_rollout(home / "sessions" / "2026" / "12" / "16" / "rollout-a.jsonl", rows)
            write_rollout(home / "archived_sessions" / "rollout-archived.jsonl", [session_event("thread-2"), snapshot(BASE_MS, 0, 0), snapshot(BASE_MS + 1000, 10, 5)])
            index = UsageRepository(home, cache_dir=cache).refresh()
            self.assertEqual(index["file_count"], 2)
            self.assertEqual(len(index["legacy_requests"]), 3)
            total = sum(row["usage"]["total_tokens"] for row in index["legacy_requests"].values())
            self.assertEqual(total, 120 + 15)
            self.assertIn("legacy_cumulative_reset", index["warnings"])
            cached_text = "\n".join(path.read_text(encoding="utf-8") for path in cache.glob("*.json"))
            self.assertNotIn("PRIVATE USER MESSAGE", cached_text)

    def test_duplicate_response_conflicts_are_excluded_and_identical_copies_merge(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            first = usage_record("turn-1", "resp-same", 100, BASE_MS + 1000, input_tokens=50)
            same = json.loads(json.dumps(first))
            conflict = usage_record("turn-1", "resp-same", 200, BASE_MS + 1000, input_tokens=50)
            write_rollout(home / "sessions" / "rollout-1.jsonl", [session_event(), first])
            write_rollout(home / "archived_sessions" / "rollout-2.jsonl", [session_event(), same, conflict])
            index = UsageRepository(home, cache_dir=Path(tmp) / "cache").refresh()
            self.assertEqual(index["requests"], {})
            self.assertEqual(index["conflicts"][0]["response_id"], "resp-same")
            self.assertTrue(index["partial"])

    def test_cache_refreshes_changed_file_and_recovers_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            cache = Path(tmp) / "cache"
            path = home / "sessions" / "rollout-test.jsonl"
            write_rollout(path, [session_event(), usage_record("turn-1", "resp-1", 10, BASE_MS + 100)])
            repository = UsageRepository(home, cache_dir=cache)
            first = repository.refresh()
            self.assertEqual(len(first["requests"]), 1)
            cache_files = list(cache.glob("*.json"))
            self.assertEqual(len(cache_files), 1)
            cache_files[0].write_text("not json", encoding="utf-8")
            second = repository.refresh()
            self.assertEqual(len(second["requests"]), 1)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(usage_record("turn-1", "resp-2", 20, BASE_MS + 200), separators=(",", ":")) + "\n")
            third = repository.refresh()
            self.assertEqual(len(third["requests"]), 2)

    def test_cache_version_mismatch_invalidates_stale_timing_fields(self):
        t0 = BASE_MS
        rows = [
            session_event(),
            task_started("turn-1", t0),
            turn_context("turn-1"),
            item_completed("turn-1", "Reasoning", t0 + 2000, t0 + 5000),
            item_completed("turn-1", "AgentMessage", t0 + 5000, t0 + 6000),
            usage_record("turn-1", "resp-1", 600, t0 + 6010),
            task_complete("turn-1", t0 + 15000, 15000, 1900),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            cache = Path(tmp) / "cache"
            write_rollout(home / "sessions" / "rollout-test.jsonl", rows)
            repository = UsageRepository(home, cache_dir=cache)
            first = repository.refresh()
            self.assertIsNotNone(next(iter(first["requests"].values()))["speed_tps"])
            cache_file = next(cache.glob("*.json"))
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            cached["cache_version"] = 1
            for request in cached["analysis"]["requests"]:
                request["ttft_ms"] = None
                request["generation_ms"] = None
                request["speed_tps"] = None
            cache_file.write_text(json.dumps(cached, ensure_ascii=False), encoding="utf-8")
            second = repository.refresh()
            rebuilt = next(iter(second["requests"].values()))
            self.assertIsNotNone(rebuilt["ttft_ms"])
            self.assertIsNotNone(rebuilt["speed_tps"])
            rewritten = json.loads(cache_file.read_text(encoding="utf-8"))
            self.assertGreater(rewritten["cache_version"], 1)

    def test_readonly_thread_index_returns_only_allowlisted_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            home.mkdir(parents=True)
            rollout = home / "sessions" / "rollout-test.jsonl"
            write_rollout(rollout, [session_event()])
            db = home / "state_7.sqlite"
            con = sqlite3.connect(db)
            con.execute("create table threads (id text, rollout_path text, title text, cwd text, model text, updated_at_ms integer, archived integer, first_user_message text)")
            con.execute("create table thread_spawn_edges (parent_thread_id text, child_thread_id text, status text)")
            con.execute("insert into threads values (?, ?, ?, ?, ?, ?, ?, ?)", ("thread-1", str(rollout), "PRIVATE TITLE", "D:/work/project", "model-a", 123, 0, "PRIVATE FIRST MESSAGE"))
            con.execute("insert into thread_spawn_edges values (?, ?, ?)", ("thread-1", "child-1", "completed"))
            con.commit()
            con.close()
            repository = UsageRepository(home, cache_dir=Path(tmp) / "cache")
            index = repository.get_thread_index()
            self.assertEqual(index["thread-1"]["title"], "PRIVATE TITLE")
            self.assertEqual(index["child-1"]["parent_id"], "thread-1")
            serialized = json.dumps(index)
            self.assertNotIn("PRIVATE FIRST MESSAGE", serialized)
            con = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)
            try:
                with self.assertRaises(sqlite3.OperationalError):
                    con.execute("insert into threads values ('x','x','x','x','x',1,0,'x')")
            finally:
                con.close()


if __name__ == "__main__":
    unittest.main()
