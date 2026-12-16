from __future__ import annotations

import json
from pathlib import Path


BASE_MS = 1_797_400_000_000


def iso(ms: int) -> str:
    from datetime import datetime, timezone
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def event(kind: str, payload: dict, ms: int = BASE_MS) -> dict:
    return {"timestamp": iso(ms), "type": kind, "payload": payload}


def session_event(thread_id: str = "thread-1", ms: int = BASE_MS) -> dict:
    return event("session_meta", {
        "id": thread_id,
        "session_id": thread_id,
        "cwd": "D:/work/project",
        "model_provider": "openai",
        "originator": "Codex Desktop",
        "first_user_message": "PRIVATE USER MESSAGE",
    }, ms)


def turn_context(turn_id: str, model: str = "model-a", ms: int = BASE_MS) -> dict:
    return event("turn_context", {"turn_id": turn_id, "root_turn_id": turn_id, "model": model, "effort": "high"}, ms)


def task_started(turn_id: str, ms: int, started_at: int | None = None) -> dict:
    return event("event_msg", {"type": "task_started", "turn_id": turn_id, "started_at": started_at or ms // 1000, "model_context_window": 200000}, ms)


def item_completed(turn_id: str, kind: str, start_ms: int, end_ms: int, ms: int | None = None, **extra) -> dict:
    return event("event_msg", {
        "type": "item_completed",
        "turn_id": turn_id,
        "started_at_ms": start_ms,
        "completed_at_ms": end_ms,
        "item": {"type": kind, **extra},
    }, ms if ms is not None else end_ms)


def usage_record(turn_id: str, response_id: str, output_tokens: int, ms: int, input_tokens: int = 100) -> dict:
    return event("token_usage_record", {
        "thread_id": "thread-1",
        "session_id": "thread-1",
        "turn_id": turn_id,
        "root_turn_id": turn_id,
        "response_id": response_id,
        "model": "model-a",
        "usage": {"input_tokens": input_tokens, "cached_input_tokens": min(80, input_tokens), "cache_write_input_tokens": 0, "output_tokens": output_tokens, "reasoning_output_tokens": min(20, output_tokens), "total_tokens": input_tokens + output_tokens},
        "turn_token_usage": {"input_tokens": 100, "output_tokens": output_tokens, "total_tokens": 100 + output_tokens},
        "thread_token_usage": {"input_tokens": 100, "output_tokens": output_tokens, "total_tokens": 100 + output_tokens},
    }, ms)


def task_complete(turn_id: str, ms: int, duration_ms: int, ttft_ms: int | None = None) -> dict:
    return event("event_msg", {"type": "task_complete", "turn_id": turn_id, "duration_ms": duration_ms, "time_to_first_token_ms": ttft_ms, "completed_at": ms // 1000}, ms)


def write_rollout(path: Path, rows: list[dict], trailing: str | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows)
    if trailing is not None:
        text += trailing
    path.write_text(text, encoding="utf-8")
    return path
