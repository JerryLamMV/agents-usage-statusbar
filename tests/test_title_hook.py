import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from tests import SERVER
from tests.fixtures import (BASE_MS, item_completed, session_event, task_complete,
                            task_started, usage_record, write_rollout)
from title_hook import completed_suffix, enabled_path, refresh, session_key
from codex_usage.title import update_title
from codex_usage.parser import analyze_file


CHAT = "00000000-0000-4000-8000-000000000001"
OTHER = "00000000-0000-4000-8000-000000000002"


def turn(key=CHAT, name="last", start=BASE_MS, ttft=750):
    first = usage_record(name, name + "-1", 100, start + 3000)
    second = usage_record(name, name + "-2", 300, start + 5000)
    for row in (first, second):
        row["payload"].update(thread_id=key, session_id=key)
    return [
        task_started(name, start),
        item_completed(name, "Reasoning", start + 2000, start + 3000, text="PRIVATE"),
        first,
        item_completed(name, "AgentMessage", start + 4000, start + 5000),
        second,
        task_complete(name, start + 6000, 6000, ttft),
    ]


class TitleHookTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        env = patch.dict(os.environ, LOCALAPPDATA=tmp.name, CODEX_HOME=tmp.name,
                         PLUGIN_ROOT=str(SERVER.parent))
        env.start()
        self.addCleanup(env.stop)
        self.path = self.home / "sessions" / "2026" / f"rollout-day-{CHAT}.jsonl"
        self.event = dict(hook_event_name="Stop", session_id=CHAT,
                          turn_id="last", transcript_path=str(self.path), last_assistant_message="PRIVATE")
        write_rollout(self.path, [session_event(CHAT), *turn()])

    def enable(self, key=CHAT):
        marker = enabled_path(key)
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch()

    def test_off_by_default_with_per_chat_opt_in(self):
        with patch("codex_usage.title.update_title", return_value=True) as update:
            with patch("title_hook.transcript") as lookup:
                self.assertFalse(refresh(self.event))
                self.enable(OTHER)
                self.assertFalse(refresh(self.event))
                lookup.assert_not_called()
                update.assert_not_called()
            self.enable()
            self.assertTrue(refresh(self.event))
            self.assertEqual(update.call_args.args[:3], (CHAT, self.path.resolve(), " · ≈200.00 tok/s · TTFT 750ms"))
            self.assertTrue(refresh(dict(self.event, transcript_path=None)))
            enabled_path(CHAT).unlink()
            self.assertFalse(refresh(self.event))
            self.assertTrue(enabled_path(OTHER).is_file())
            self.assertEqual(update.call_count, 2)

    def test_boundaries_before_reading_any_log(self):
        self.enable()
        self.enable(OTHER)
        with patch("codex_usage.parser.analyze_file") as parse:
            for change in [dict(session_id=OTHER), dict(agent_id="child"),
                           dict(hook_event_name="UserPromptSubmit"), dict(turn_id=None),
                           dict(transcript_path=str(self.home / self.path.name)),
                           dict(transcript_path=str(self.path).replace(CHAT, OTHER))]:
                self.assertFalse(refresh(dict(self.event, **change)))
            enabled_path(CHAT).with_suffix(".disabled").touch()
            self.assertFalse(refresh(self.event))
            parse.assert_not_called()
        for key in ["../unsafe", CHAT.replace("-", ""), None]:
            with self.assertRaises(ValueError):
                session_key(key)

    @patch("codex_usage.title.update_title", return_value=True)
    def test_only_the_triggering_turn_when_latest(self, update):
        self.enable()
        rows = [session_event(CHAT), *turn(), *turn(name="current", start=BASE_MS + 10000, ttft=999)]
        write_rollout(self.path, rows, trailing='{"timestamp":')
        self.assertFalse(refresh(self.event))
        update.assert_not_called()
        self.assertTrue(refresh(dict(self.event, turn_id="current")))
        self.assertEqual(update.call_args.args[2], " · ≈200.00 tok/s · TTFT 999ms")
        write_rollout(self.path, rows[:-1])
        with patch("title_hook.time.monotonic", side_effect=[0, 1, 7]), patch("title_hook.time.sleep"):
            self.assertFalse(refresh(dict(self.event, turn_id="current")))
        self.assertEqual(update.call_count, 1)

    @patch("codex_usage.title.update_title", return_value=True)
    def test_wait_for_flush_and_recheck_when_writing(self, update):
        self.enable()
        rows = [session_event(CHAT), *turn()]
        write_rollout(self.path, rows[:-1])
        with patch("title_hook.time.sleep", side_effect=lambda _: write_rollout(self.path, rows)):
            self.assertTrue(refresh(self.event))
        still_current = update.call_args.args[3]
        self.assertTrue(still_current())
        write_rollout(self.path, [*rows, *turn(name="next", start=BASE_MS + 10000)])
        self.assertFalse(still_current())
        self.assertTrue(refresh(dict(self.event, turn_id="next")))
        enabled_path(CHAT).unlink()
        self.assertFalse(update.call_args.args[3]())

    def test_estimates_duplicates_and_foreign_turn(self):
        write_rollout(self.path, [session_event(CHAT), *turn(ttft=None)])
        info = analyze_file(self.path)
        info["requests"].append(info["requests"][0].copy())
        self.assertEqual(completed_suffix(info, CHAT, "last"), " · ≈200.00 tok/s · TTFT ≈2.00s")
        info["requests"][-1]["usage"] = {}
        self.assertIsNone(completed_suffix(info, CHAT, "last"))
        write_rollout(self.path, [session_event(OTHER), *turn(OTHER)])
        self.enable()
        with patch("codex_usage.title.update_title") as update:
            self.assertFalse(refresh(self.event))
            update.assert_not_called()

    def test_missing_samples(self):
        info = analyze_file(self.path)
        for row in info["requests"]:
            row["speed_tps"] = None
        self.assertEqual(completed_suffix(info, CHAT, "last"), " · -- tok/s · TTFT 750ms")

        info["turn_meta"]["last"]["official_ttft_ms"] = None
        info["requests"][0]["ttft_ms"] = None
        self.assertEqual(completed_suffix(info, CHAT, "last"), " · -- tok/s · TTFT --")

    def title_requests(self, allowed=True, **overrides):
        thread = dict(id=CHAT, path=str(self.path), name="原名", preview="PRIVATE")
        thread.update(overrides)
        process = MagicMock()
        process.__enter__.return_value = process
        replies = [{"id": 1, "result": {}}, {"method": "unrelated"},
                   {"id": 2, "result": {"thread": thread}}, {"id": 3, "result": {}}]
        process.stdout = iter(map(json.dumps, replies))
        with patch("codex_usage.title._codex", return_value="codex"), \
                patch("subprocess.Popen", return_value=process) as spawn:
            changed = update_title(CHAT, self.path, " · ≈200.00 tok/s · TTFT 750ms", lambda: allowed)
        self.assertEqual(spawn.call_args.args[0], ["codex", "app-server", "--stdio"])
        requests = [json.loads(call.args[0]) for call in process.stdin.write.call_args_list]
        self.assertNotIn("PRIVATE", str(requests))
        self.assertEqual([r["method"] for r in requests[:3]], ["initialize", "initialized", "thread/read"])
        self.assertEqual(requests[2]["params"], {"threadId": CHAT, "includeTurns": False})
        self.assertEqual(changed, len(requests) == 4)
        return requests[3:]

    def test_preserve_user_title_and_replace_only_final_suffix(self):
        for base, old in [("改过的标题", ""), ("指标 · -- tok/s · TTFT -- 示例", " · -- tok/s · TTFT --"),
                          ("中文 🧪", " · ≈22.3 tok/s · TTFT ≈1.23s"), ("原名", " · ≈9 tok/s · TTFT 310ms")]:
            writes = self.title_requests(name=base + old)
            self.assertEqual(writes, [{"id": 3, "method": "thread/name/set", "params": {
                "threadId": CHAT, "name": base + " · ≈200.00 tok/s · TTFT 750ms"}}])

    def test_dont_rename_wrong_or_unchanged_thread(self):
        for change in [dict(id=OTHER), dict(path=None), dict(path=str(self.home)), dict(parentThreadId=OTHER),
                       dict(ephemeral=True), dict(name=" "), dict(name=None), dict(allowed=False),
                       dict(name="原名 · ≈200.00 tok/s · TTFT 750ms")]:
            self.assertEqual(self.title_requests(**change), [])

    def test_manifest_command_and_switch(self):
        root = SERVER.parent
        manifest = json.loads((root / "plugin.json").read_text("utf-8-sig"))
        hooks = root / manifest["extensions"]["com.openai"]["hooks"]
        events = json.loads(hooks.read_text("utf-8-sig"))["hooks"]
        self.assertEqual(list(events), ["Stop"])
        command = events["Stop"][0]["hooks"][0]
        self.assertTrue(command["async"])
        cmd = command["commandWindows" if os.name == "nt" else "command"]

        def switch(action):
            return subprocess.check_output([sys.executable, "-B", str(SERVER / "title_hook.py"),
                                            action, CHAT], text=True).strip()

        def invoke(data):
            result = subprocess.run(cmd, shell=True, input=data, capture_output=True, text=True,
                                    env=dict(os.environ, CODEX_APP_RUNTIME_CLI_PATH=sys.executable),
                                    check=True, timeout=command["timeout"], cwd=self.home)
            self.assertEqual(result.stderr, "")
            return result.stdout

        self.assertEqual(switch("status"), "disabled")
        self.assertFalse(enabled_path(CHAT).parent.exists())
        self.assertEqual(json.loads(invoke("{invalid")), {})
        data = json.dumps(self.event)
        self.assertEqual(json.loads(invoke(data)), {})
        legacy = enabled_path(CHAT).with_suffix(".disabled")
        legacy.parent.mkdir(parents=True)
        legacy.touch()
        self.assertEqual(switch("status"), "disabled")
        self.assertEqual(switch("enable"), "enabled")
        self.assertFalse(legacy.exists())
        self.assertEqual(switch("status"), "enabled")
        output = invoke(data)
        self.assertEqual(json.loads(output), {})
        self.assertNotIn("PRIVATE", output)
        self.assertEqual(switch("disable"), "disabled")
        self.assertFalse(enabled_path(CHAT).exists())
        self.assertEqual(switch("status"), "disabled")
