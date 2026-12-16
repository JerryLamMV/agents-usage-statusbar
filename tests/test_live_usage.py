import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from tests import SERVER
from tests.fixtures import (BASE_MS, event, item_completed, session_event, task_complete,
                            task_started, usage_record, write_rollout)
from live_usage import LiveUsage, TokenTotals


KEY = "00000000-0000-4000-8000-000000000001"
OTHER = "00000000-0000-4000-8000-000000000002"
TITLE = "私密标题 · ≈69.35 tok/s · TTFT 1.11s"
DIGEST = hashlib.sha256(TITLE.encode()).hexdigest()


def usage(response, tokens, end):
    row = usage_record("current", response, tokens, end)
    row["payload"].update(thread_id=KEY, session_id=KEY)
    return row


class LiveUsageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        env = patch.dict(os.environ, CODEX_HOME=str(self.home), LOCALAPPDATA=str(self.home),
                         CODEX_USAGE_TIMEZONE="Asia/Shanghai")
        env.start()
        self.addCleanup(env.stop)
        self.path = self.home / "sessions" / f"rollout-day-{KEY}.jsonl"
        write_rollout(self.path, [session_event(KEY), task_started("current", BASE_MS)])
        self.db = sqlite3.connect(self.home / "state_12.sqlite")
        self.addCleanup(self.db.close)
        self.db.execute("create table threads(id text, name text, title text, rollout_path text)")
        self.db.execute("insert into threads values(?,?,?,?)", (KEY, TITLE, "PRIVATE", str(self.path)))
        self.db.commit()
        self.reader = LiveUsage()

    def append(self, *rows):
        with self.path.open("a", encoding="utf-8") as out:
            for row in rows:
                out.write(json.dumps(row) + "\n")

    def test_stream(self):
        self.assertEqual(self.reader.poll(DIGEST), f"active\t{BASE_MS}\t-\t-\t-\t-\t-")
        message = item_completed("current", "AgentMessage", BASE_MS + 2000, BASE_MS + 3000,
                                 content=[{"type": "text", "text": "PRIVATE😀"}])
        message["payload"]["content_token_count"] = 3
        self.append(item_completed("current", "UserMessage", BASE_MS, BASE_MS + 500), message)
        self.assertEqual(self.reader.poll(DIGEST), f"active\t{BASE_MS}\t1500\testimate\t-\t3.0\t-")
        self.append(usage("a", 50, BASE_MS + 3000))
        self.assertEqual(self.reader.poll(DIGEST), f"active\t{BASE_MS}\t1500\testimate\t50.0\t3.0\t-")
        self.append(item_completed("current", "Reasoning", BASE_MS + 4000, BASE_MS + 5000),
                    usage("b", 90, BASE_MS + 5000), usage("b", 90, BASE_MS + 5000))
        active = f"active\t{BASE_MS}\t1500\testimate\t90.0\t3.0\t-"
        self.assertEqual(self.reader.poll(DIGEST), active)
        with patch("live_usage.json.loads", side_effect=AssertionError):
            self.assertEqual(self.reader.poll(DIGEST), active)
        tail = json.dumps(task_complete("current", BASE_MS + 5100, 5100, 1987))
        with self.path.open("a", encoding="utf-8") as out:
            out.write(tail[:20])
        self.assertEqual(self.reader.poll(DIGEST), active)
        with self.path.open("a", encoding="utf-8") as out:
            out.write(tail[20:] + "\n")
        self.assertEqual(self.reader.poll(DIGEST), f"done\t{BASE_MS}\t1987\tofficial\t70.0\t3.0\t5100")
        self.append(task_started("next", BASE_MS + 6000))
        self.assertEqual(self.reader.poll(DIGEST), f"active\t{BASE_MS+6000}\t-\t-\t-\t3.0\t-")
        self.append(event("event_msg", {"type": "turn_aborted", "turn_id": "next"}))
        self.assertEqual(self.reader.poll(DIGEST), "-")

    def test_indexed_segment_uses_original_session_and_checks_ownership(self):
        segment = self.path.with_name(f"rollout-day-{KEY}_{OTHER}.jsonl")
        write_rollout(segment, [session_event(KEY), task_started("new", BASE_MS + 5000)])
        self.db.execute("update threads set rollout_path=? where id=?", (str(segment), KEY))
        self.db.commit()
        self.assertTrue(self.reader.poll(DIGEST).startswith(f"active\t{BASE_MS + 5000}\t"))
        self.assertEqual(self.reader.current_key, KEY)
        write_rollout(segment, [session_event(OTHER), task_started("wrong", BASE_MS)])
        self.assertEqual(self.reader.poll(DIGEST), "-")
        self.assertIsNone(self.reader.current_key)

    def test_invalid_ownership_and_stale_file(self):
        self.assertEqual(self.reader.poll(hashlib.sha256(b"PRIVATE").hexdigest()), "-")
        self.db.execute("insert into threads values(?,?,?,?)", (OTHER, "", TITLE, str(self.path)))
        self.db.commit()
        self.assertEqual(self.reader.poll(DIGEST), "-")
        self.db.execute("delete from threads where id=?", (OTHER,))
        self.db.commit()
        os.utime(self.path, (time.time(), BASE_MS / 1000 - 3700))
        with patch("live_usage.time.time", return_value=BASE_MS / 1000 + 1):
            self.assertTrue(self.reader.poll(DIGEST).startswith("active\t"))
        with patch("live_usage.time.time", return_value=BASE_MS / 1000 + 3700):
            self.assertEqual(self.reader.poll(DIGEST), "-")
        write_rollout(self.path, [session_event(OTHER), task_started("wrong", BASE_MS)])
        self.assertEqual(self.reader.poll(DIGEST), "-")

    def test_switch_chat_during_generation(self):
        self.append(item_completed("current", "Reasoning", BASE_MS + 500, BASE_MS + 1500),
                    usage("a", 90, BASE_MS + 1500))
        first = self.reader.poll(DIGEST)
        self.assertEqual(first, f"active\t{BASE_MS}\t500\testimate\t90.0\t-\t-")
        other = self.path.with_name(f"rollout-day-{OTHER}.jsonl")
        write_rollout(other, [session_event(OTHER), task_started("b", BASE_MS + 2000)])
        self.db.execute("insert into threads values(?,?,?,?)", (OTHER, "B", "", str(other)))
        self.db.commit()
        second = self.reader.poll(hashlib.sha256(b"B").hexdigest())
        self.assertEqual(second, f"active\t{BASE_MS+2000}\t-\t-\t-\t-\t-")
        self.assertEqual(self.reader.poll(DIGEST), first)

    def test_totals_share_deduplication_across_sessions_archives_and_midnight(self):
        from datetime import datetime

        totals = TokenTotals()
        midnight = int(datetime(2026, 12, 17, tzinfo=totals.service.repository.tz).timestamp() * 1000)
        record = usage("a", 50, midnight - 1000)
        record["payload"]["thread_token_usage"] = {"input_tokens": 900, "output_tokens": 100}
        self.append(record, record)
        other = usage("a", 20, midnight - 2000)
        other["payload"].update(thread_id=OTHER, session_id=OTHER)
        write_rollout(self.home / "archived_sessions" / "rollout-other.jsonl", [session_event(OTHER), other])
        with patch("live_usage.time.time", return_value=midnight / 1000 - 1):
            totals.refresh()
            self.assertEqual(totals.fields(KEY), "1000\t270")
            self.assertEqual(totals.fields(OTHER), "120\t270")
            self.assertEqual(totals.fields(None), "-\t270")
            with patch.object(totals.service, "overlay_totals", side_effect=AssertionError):
                totals.refresh()
        with patch("live_usage.time.time", return_value=midnight / 1000):
            self.assertEqual(totals.fields(KEY), "1000\t-")
            totals.refresh()
            self.assertEqual(totals.fields(KEY), "1000\t0")
            self.append(usage("b", 70, midnight))
            totals.refresh()
            self.assertEqual(totals.fields(KEY), "320\t170")

    def test_isolated_stdio(self):
        (self.home / "state_9.sqlite").write_bytes(b"unreadable")
        result = subprocess.run([sys.executable, "-I", "-B", "-u", str(SERVER / "live_usage.py")],
                                input=f"\ufeff{DIGEST}\nbad\n{DIGEST}\n", capture_output=True, encoding="utf-8",
                                cwd=self.home, check=True, timeout=10)
        self.assertEqual(result.stderr, "")
        active = f"active\t{BASE_MS}\t-\t-\t-\t-\t-\t-\t-\n"
        self.assertEqual(result.stdout, active + "-\n" + active)

    @unittest.skipUnless(os.name == "nt", "Windows desktop overlay")
    def test_final_timer_survives_repoll_and_resets_on_new_turn(self):
        self.append(task_complete("current", BASE_MS + 70000, 65900))
        script = r"""
            $ErrorActionPreference = 'Stop'
            [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
            . .\overlay.ps1
            $live = [LiveUsage]::new($env:TEST_PYTHON, (Resolve-Path ..\server\live_usage.py).Path)
            try {
                $live.Read($env:TEST_TITLE, $null).Activity
                Start-Sleep -Milliseconds 1100
                $live.Read($env:TEST_TITLE, $null).Activity
                Add-Content -LiteralPath $env:TEST_LOG -Value $env:TEST_NEXT
                $live.Read($env:TEST_TITLE, $null).Activity
            } finally { $live.Dispose() }
        """
        output = subprocess.check_output(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            env=dict(os.environ, TEST_PYTHON=sys.executable, TEST_TITLE=TITLE, TEST_LOG=str(self.path),
                     TEST_NEXT=json.dumps(task_started("next", int(time.time() * 1000)))),
            cwd=SERVER.parent / "overlay", encoding="utf-8", timeout=15,
        )
        first, again, active = output.splitlines()
        self.assertEqual(first, "本轮 1:05")
        self.assertEqual(again, first)
        self.assertRegex(active, r"^等待 0:\d\d$")

    def test_final_timer_falls_back_to_log_timestamps(self):
        done = task_complete("current", BASE_MS + 62000, 62000)
        del done["payload"]["duration_ms"]
        self.append(done)
        self.assertEqual(self.reader.poll(DIGEST), f"done\t{BASE_MS}\t-\t-\t-\t-\t62000")

    @unittest.skipUnless(os.name == "nt", "Windows desktop overlay")
    def test_overlay_uses_live_request_before_title_changes(self):
        now = int(time.time() * 1000)
        write_rollout(self.path, [session_event(KEY), task_started("current", now - 3000),
                                  item_completed("current", "Reasoning", now - 1000, now),
                                  usage("a", 81, now)])
        write_rollout(self.home / "archived_sessions" / "rollout-archive.jsonl",
                      [session_event(), usage_record("other", "b", 999999719, now)])
        script = r"""
            $ErrorActionPreference = 'Stop'
            [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
            . .\overlay.ps1
            $live = [LiveUsage]::new($env:TEST_PYTHON, (Resolve-Path ..\server\live_usage.py).Path)
            try {
                $strip = $live.Read($env:TEST_TITLE, $null)
                $strip.Rate, $strip.Delay, $strip.RateGrade, ($strip.Activity.Length -gt 0) -join '|'
                for ($i = 0; $i -lt 50 -and $strip.SessionTokens -eq '--'; $i++) {
                    Start-Sleep -Milliseconds 50
                    $strip = $live.Read($env:TEST_TITLE, $null)
                }
                $strip.SessionTokens, $strip.TodayTokens -join '|'
                $other = $live.Read("unknown", $null)
                $other.SessionTokens, $other.TodayTokens -join '|'
            } finally { $live.Dispose() }
        """
        output = subprocess.check_output(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            env=dict(os.environ, TEST_PYTHON=sys.executable, TEST_TITLE=TITLE),
            cwd=SERVER.parent / "overlay", encoding="utf-8", timeout=15,
        )
        self.assertEqual(output.splitlines(), ["≈81.00 t/s|≈2.00s|Fast|True", "<0.01M|1.00B", "--|1.00B"])
