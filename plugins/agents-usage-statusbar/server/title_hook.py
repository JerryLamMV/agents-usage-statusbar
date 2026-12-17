"""Refresh a chat's saved title after a turn only when explicitly enabled."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from uuid import UUID


def session_key(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Expected a string")
    key = str(UUID(value))
    if key != value:
        raise ValueError("Expected a canonical Codex thread UUID")
    return key


def enabled_path(key: str) -> Path:
    root = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
    return root / "codex-usage-panel" / "title" / (session_key(key) + ".enabled")


def is_enabled(marker: Path) -> bool:
    # An older opt-out must win if both markers exist.
    return marker.is_file() and not marker.with_suffix(".disabled").is_file()


def completed_suffix(info: dict, key: str, turn_id: str) -> str | None:
    from codex_usage.timeutil import median

    completed = [t for t in info["turn_meta"].values()
                 if t["thread_id"] == key and t["completed_at_ms"] is not None]
    if not completed:
        return None
    turn = max(completed, key=lambda t: t["completed_at_ms"])
    if turn["turn_id"] != turn_id:
        return None
    requests = {}
    for row in info["requests"]:
        if row["thread_id"] != key or row["turn_id"] != turn["turn_id"]:
            continue
        previous = requests.setdefault(row["response_id"], row)
        if previous["usage"] != row["usage"]:
            return None
    rows = list(requests.values())
    speed = median(r["speed_tps"] for r in rows)
    delay = turn["official_ttft_ms"]
    estimated = delay is None
    if estimated and rows:
        delay = rows[0]["ttft_ms"]
    rate = "--" if speed is None else f"≈{speed:.2f}"
    ttft = "--" if delay is None else ("≈" if estimated else "") + (
        f"{delay:.0f}ms" if delay < 1000 else f"{delay / 1000:.2f}s")
    return f" · {rate} tok/s · TTFT {ttft}"


def transcript(key: str, raw: str | None) -> Path | None:
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    root = (home / "sessions").resolve()
    if raw:
        # Windows hosts may use verbatim local drive paths for transcripts.
        if os.name == "nt" and raw.startswith("\\\\?\\") and raw[5:7] == ":\\":
            raw = raw[4:]
        path = Path(raw).resolve()
    else:
        matches = list(root.rglob(f"rollout-*-{key}.jsonl"))
        if len(matches) != 1:
            return None
        path = matches[0].resolve()
    if not path.is_relative_to(root) or not path.match(f"rollout-*-{key}.jsonl"):
        return None

    return path


def refresh(event: dict) -> bool:
    if event.get("hook_event_name") != "Stop" or event.get("agent_id"):
        return False
    key = session_key(event["session_id"])
    turn_id = event.get("turn_id")
    marker = enabled_path(key)
    if not isinstance(turn_id, str) or not turn_id or not is_enabled(marker):
        return False
    path = transcript(key, event.get("transcript_path"))
    if path is None:
        return False

    from codex_usage.parser import analyze_file
    from codex_usage.title import update_title

    # Async Stop can run before task_complete is flushed. Never borrow the
    # preceding turn's samples or overwrite a later turn with a delayed hook.
    deadline = time.monotonic() + 5
    last = None
    while time.monotonic() < deadline and is_enabled(marker):
        stat = path.stat()
        stamp = (stat.st_size, stat.st_mtime_ns)
        if stamp != last:
            last = stamp
            info = analyze_file(path)
            if info["session_meta"].get(key, {}).get("parent_id"):
                return False
            turn = info["turn_meta"].get(turn_id)
            if turn and turn["completed_at_ms"] is not None:
                suffix = completed_suffix(info, key, turn_id)
                if not suffix:
                    return False

                def still_current() -> bool:
                    if not is_enabled(marker):
                        return False
                    current = path.stat()
                    return (current.st_size, current.st_mtime_ns) == stamp or (
                        completed_suffix(analyze_file(path), key, turn_id) == suffix)

                return update_title(key, path, suffix, still_current)
        time.sleep(0.15)
    return False


def main() -> None:
    if len(sys.argv) > 1:
        parser = argparse.ArgumentParser()
        parser.add_argument("action", choices=["enable", "disable", "status"])
        parser.add_argument("thread_id", type=session_key)
        args = parser.parse_args()
        path = enabled_path(args.thread_id)
        if args.action == "enable":
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
            path.with_suffix(".disabled").unlink(missing_ok=True)
        elif args.action == "disable":
            path.unlink(missing_ok=True)
        print("enabled" if is_enabled(path) else "disabled")
        return
    try:
        refresh(json.loads(sys.stdin.buffer.read()))
    except (ValueError, AttributeError, KeyError, TypeError, OSError, OverflowError, RuntimeError):
        # No event content or RPC errors should reach the conversation.
        pass
    print("{}")


if __name__ == "__main__":
    main()
