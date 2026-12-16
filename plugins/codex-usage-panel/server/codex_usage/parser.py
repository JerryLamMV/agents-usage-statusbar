from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .usage import normalize_usage


GENERATION_TYPES = {"Reasoning", "AgentMessage"}
MIN_GENERATION_MS = 100


def _timestamp_ms(value: object) -> int | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return round(parsed.timestamp() * 1000)


def _milliseconds(value: object) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if value >= 0 else None


def _label(value: object) -> str | None:
    return value.strip()[:128] if isinstance(value, str) and value.strip() else None


def _parent_id(payload: dict[str, Any]) -> str | None:
    source = payload.get("source")
    if isinstance(source, dict):
        subagent = source.get("subagent")
        if isinstance(subagent, dict):
            spawn = subagent.get("thread_spawn")
            if isinstance(spawn, dict):
                parent = _label(spawn.get("parent_thread_id"))
                if parent:
                    return parent
    return _label(payload.get("parent_thread_id"))


def _new_turn(thread_id: str | None) -> dict[str, Any]:
    return {"thread_id": thread_id, "start_ms": None, "start": None, "items": [], "requests": []}


def analyze_file(path: Path) -> dict[str, Any]:
    path = Path(path)
    stat = path.stat()
    result: dict[str, Any] = {
        "path": str(path),
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "session_meta": {},
        "requests": [],
        "legacy_requests": [],
        "checkpoints": [],
        "turn_meta": {},
        "warnings": [],
        "malformed_lines": 0,
    }
    turns: dict[str, dict[str, Any]] = {}
    models_by_turn: dict[str, set[str]] = {}
    owner: str | None = None
    current_model: str | None = None
    order = 0

    def warn(code: str) -> None:
        if code not in result["warnings"]:
            result["warnings"].append(code)

    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if not line.strip():
                continue
            order += 1
            try:
                row = json.loads(line)
            except (json.JSONDecodeError, UnicodeError):
                result["malformed_lines"] += 1
                continue
            if not isinstance(row, dict) or not isinstance(row.get("payload"), dict):
                continue
            payload = row["payload"]
            row_ms = _timestamp_ms(row.get("timestamp"))
            row_timestamp = row.get("timestamp") if isinstance(row.get("timestamp"), str) else None
            kind = row.get("type")
            event_type = payload.get("type")

            if kind == "session_meta":
                thread_id = _label(payload.get("id")) or _label(payload.get("session_id"))
                if not thread_id:
                    warn("missing_thread_id")
                    continue
                owner = thread_id
                current_model = _label(payload.get("model")) or current_model
                if thread_id not in result["session_meta"]:
                    result["session_meta"][thread_id] = {
                        "thread_id": thread_id,
                        "cwd": _label(payload.get("cwd")),
                        "model_provider": _label(payload.get("model_provider")),
                        "originator": _label(payload.get("originator")),
                        "parent_id": _parent_id(payload),
                        "started_at": row_timestamp,
                        "started_at_ms": row_ms,
                    }
                continue

            if kind == "turn_context":
                current_model = _label(payload.get("model")) or current_model
                turn_id = _label(payload.get("turn_id"))
                model = _label(payload.get("model"))
                if turn_id and model:
                    models_by_turn.setdefault(turn_id, set()).add(model)
                continue

            if kind == "token_usage_record":
                usage = normalize_usage(payload.get("usage"))
                response_id = _label(payload.get("response_id"))
                thread_id = _label(payload.get("thread_id")) or _label(payload.get("session_id")) or owner
                if row_ms is None:
                    warn("invalid_timestamp")
                    continue
                if not usage or not response_id or not thread_id:
                    warn("invalid_usage_record")
                    continue
                turn_id = _label(payload.get("turn_id"))
                turn = turns.setdefault(turn_id or f"unassigned-{order}", _new_turn(thread_id))
                turn["requests"].append({
                    "order": order,
                    "thread_id": thread_id,
                    "response_id": response_id,
                    "turn_id": turn_id,
                    "model": _label(payload.get("model")) or _label(payload.get("model_name")) or current_model,
                    "timestamp": row_timestamp,
                    "timestamp_ms": row_ms,
                    "usage": usage,
                    "ttft_ms": None,
                    "generation_ms": None,
                    "speed_tps": None,
                })
                cumulative = normalize_usage(payload.get("thread_token_usage"))
                if cumulative:
                    result["checkpoints"].append({
                        "thread_id": thread_id,
                        "timestamp": row_timestamp,
                        "timestamp_ms": row_ms,
                        "order": order,
                        "usage": cumulative,
                    })
                continue

            if kind != "event_msg":
                continue

            if event_type == "thread_settings_applied":
                thread_id = _label(payload.get("thread_id"))
                if thread_id:
                    owner = thread_id
                settings = payload.get("thread_settings")
                if isinstance(settings, dict):
                    current_model = _label(settings.get("model")) or current_model
                continue

            if event_type == "token_count":
                info = payload.get("info")
                if isinstance(info, dict):
                    cumulative = normalize_usage(info.get("total_token_usage"))
                    if cumulative and owner and row_ms is not None:
                        result["checkpoints"].append({
                            "thread_id": owner,
                            "timestamp": row_timestamp,
                            "timestamp_ms": row_ms,
                            "order": order,
                            "usage": cumulative,
                        })
                continue

            if event_type in {"task_started", "task_complete"}:
                turn_id = _label(payload.get("turn_id"))
                if not turn_id:
                    continue
                turn = turns.setdefault(turn_id, _new_turn(owner))
                if event_type == "task_started":
                    if turn["start_ms"] is None:
                        turn["start_ms"] = row_ms
                        turn["start"] = row_timestamp
                else:
                    turn["completed_ms"] = row_ms
                    turn["completed_at"] = row_timestamp
                    turn["duration_ms"] = _milliseconds(payload.get("duration_ms"))
                    turn["official_ttft_ms"] = _milliseconds(payload.get("time_to_first_token_ms"))
                continue

            if event_type == "item_completed":
                turn_id = _label(payload.get("turn_id"))
                item = payload.get("item")
                if not turn_id or not isinstance(item, dict):
                    continue
                turn = turns.setdefault(turn_id, _new_turn(owner))
                start_ms = _milliseconds(item.get("started_at_ms"))
                completed_ms = _milliseconds(item.get("completed_at_ms"))
                if start_ms is None:
                    start_ms = _milliseconds(payload.get("started_at_ms"))
                if completed_ms is None:
                    completed_ms = _milliseconds(payload.get("completed_at_ms"))
                turn["items"].append({
                    "order": order,
                    "type": _label(item.get("type")),
                    "start_ms": start_ms,
                    "completed_ms": completed_ms,
                })

    for turn_id, turn in turns.items():
        if not turn["requests"]:
            continue
        requests = sorted(turn["requests"], key=lambda row: row["order"])
        items = sorted(turn["items"], key=lambda row: row["order"])
        for index, request in enumerate(requests):
            previous_order = requests[index - 1]["order"] if index else -1
            candidates = [
                item for item in items
                if previous_order < item["order"] < request["order"]
                and item["type"] in GENERATION_TYPES
                and item["start_ms"] is not None
                and item["start_ms"] <= request["timestamp_ms"]
            ]
            if not candidates:
                continue
            first = min(candidates, key=lambda item: (item["start_ms"], item["order"]))
            boundary = turn["start_ms"] if index == 0 else requests[index - 1]["timestamp_ms"]
            if boundary is None:
                continue
            for item in items:
                if not (previous_order < item["order"] < first["order"]):
                    continue
                if item["type"] in GENERATION_TYPES or item["completed_ms"] is None:
                    continue
                boundary = max(boundary, item["completed_ms"])
            if first["start_ms"] < boundary:
                continue
            request["ttft_ms"] = first["start_ms"] - boundary
            generation_ms = request["timestamp_ms"] - first["start_ms"]
            request["generation_ms"] = generation_ms
            if generation_ms >= MIN_GENERATION_MS and request["usage"]["output_tokens"] > 0:
                request["speed_tps"] = request["usage"]["output_tokens"] * 1000 / generation_ms
        result["requests"].extend(requests)
        if turn.get("start_ms") is not None or turn.get("completed_ms") is not None:
            result["turn_meta"][turn_id] = {
                "turn_id": turn_id,
                "thread_id": turn.get("thread_id"),
                "started_at": turn.get("start"),
                "started_at_ms": turn.get("start_ms"),
                "completed_at": turn.get("completed_at"),
                "completed_at_ms": turn.get("completed_ms"),
                "duration_ms": turn.get("duration_ms"),
                "official_ttft_ms": turn.get("official_ttft_ms"),
            }

    result["requests"].sort(key=lambda row: (row["timestamp_ms"], row["order"]))
    return result
