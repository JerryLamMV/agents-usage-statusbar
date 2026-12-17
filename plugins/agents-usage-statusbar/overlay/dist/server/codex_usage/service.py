from __future__ import annotations

import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from .repository import UsageRepository
from .timeutil import local_day, median
from .usage import add_usage, empty_usage


def _iso(timestamp_ms: int | None) -> str | None:
    if timestamp_ms is None:
        return None
    return datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc).isoformat()


def _cache_hit_percent(usage: dict[str, int]) -> float | None:
    if not usage.get("input_tokens"):
        return None
    return round(usage["cached_input_tokens"] * 100 / usage["input_tokens"], 1)


def _round(value: float | None) -> float | None:
    return round(value, 2) if value is not None else None


class UsageService:
    def __init__(self, repository: UsageRepository):
        self.repository = repository

    def _prepare(self) -> tuple[dict[str, Any], dict[str, Any], dict[str, dict[str, list[dict[str, Any]]]]]:
        index = self.repository.refresh()
        threads = self.repository.get_thread_index()
        groups: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: {"modern": [], "legacy": [], "checkpoints": [], "session": []})
        for thread_id, meta in index["session_meta"].items():
            groups[thread_id]["session"].append(meta)
        for request in index["requests"].values():
            groups[request["thread_id"]]["modern"].append(request)
        for request in index["legacy_requests"].values():
            groups[request["thread_id"]]["legacy"].append(request)
        for checkpoint in index["checkpoints"]:
            groups[checkpoint["thread_id"]]["checkpoints"].append(checkpoint)
        for thread_id in threads:
            groups[thread_id]
        return index, threads, groups

    def _parents(self, index: dict[str, Any], threads: dict[str, Any]) -> dict[str, str]:
        parents = dict(index["parents"])
        for thread_id, meta in threads.items():
            if meta.get("parent_id"):
                parents[thread_id] = meta["parent_id"]
        return parents

    def _records(self, groups: dict[str, dict[str, list[dict[str, Any]]]], thread_ids: Iterable[str], dates: set[str] | None = None) -> list[dict[str, Any]]:
        output = []
        for thread_id in thread_ids:
            group = groups[thread_id]
            source = group["modern"] or group["legacy"]
            for record in source:
                if dates is not None and local_day(record["timestamp_ms"], self.repository.tz) not in dates:
                    continue
                output.append(record)
        output.sort(key=lambda row: (row["timestamp_ms"], row.get("response_id") or row["key"]))
        return output

    def _accounting(self, index: dict[str, Any], groups: dict[str, dict[str, list[dict[str, Any]]]], thread_ids: Iterable[str], dates: set[str] | None = None, include_checkpoint: bool = True) -> dict[str, Any]:
        ids = set(thread_ids)
        records = self._records(groups, ids, dates)
        recorded = empty_usage()
        by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for record in records:
            add_usage(recorded, record["usage"])
            day = local_day(record["timestamp_ms"], self.repository.tz)
            by_day[day].append(record)
        totals, unassigned_tokens = self._session_totals(groups, ids) if include_checkpoint else (dict(recorded), 0)
        return {
            "recorded_totals": recorded,
            "totals": totals,
            "unassigned_tokens": unassigned_tokens,
            "requests": len(records),
            "records": records,
            "by_day": dict(by_day),
            "partial": bool(unassigned_tokens or index["partial"]),
        }

    def _session_totals(self, groups: dict[str, dict[str, list[dict[str, Any]]]], thread_ids: Iterable[str]) -> tuple[dict[str, int], int]:
        totals = empty_usage()
        unassigned = 0
        for thread_id in thread_ids:
            group = groups[thread_id]
            records = group["modern"] or group["legacy"]
            recorded = empty_usage()
            for record in records:
                add_usage(recorded, record["usage"])
            if group["checkpoints"]:
                latest = max(group["checkpoints"], key=lambda row: (row["timestamp_ms"], row.get("order", 0)))
                if latest["usage"]["total_tokens"] > recorded["total_tokens"]:
                    unassigned += latest["usage"]["total_tokens"] - recorded["total_tokens"]
                    recorded = latest["usage"]
            add_usage(totals, recorded)
        return totals, unassigned

    def overlay_totals(self, day: str) -> tuple[dict[str, int], int | None]:
        """Compute both counters from the same deduplicated set of rollouts."""
        index, _, groups = self._prepare()
        sessions = {}
        for key, group in groups.items():
            if group["modern"] or group["legacy"] or group["checkpoints"]:
                usage, _ = self._session_totals(groups, [key])
                sessions[key] = usage["total_tokens"]
        if not sessions or index["file_errors"]:
            return sessions, None
        today = self._records(groups, groups, {day})
        return sessions, sum(row["usage"]["total_tokens"] for row in today)

    def list_sessions(self, limit: int = 30, include_children: bool = False) -> dict[str, Any]:
        if not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        index, threads, groups = self._prepare()
        parents = self._parents(index, threads)
        candidates = []
        for thread_id, group in groups.items():
            if not include_children and parents.get(thread_id):
                continue
            if not any(group[key] for key in ("modern", "legacy", "checkpoints", "session")) and thread_id not in threads:
                continue
            meta = threads.get(thread_id, {})
            times = [meta.get("updated_at_ms")]
            times.extend(row["timestamp_ms"] for row in group["modern"] + group["legacy"] + group["checkpoints"])
            times.extend(row.get("started_at_ms") for row in group["session"])
            updated = max((value for value in times if isinstance(value, int)), default=0)
            candidates.append((updated, thread_id))
        candidates.sort(reverse=True)
        selected = [thread_id for _, thread_id in candidates[:limit]]
        sessions = []
        for thread_id in selected:
            group = groups[thread_id]
            meta = threads.get(thread_id, {})
            accounting = self._accounting(index, groups, [thread_id])
            records = accounting["records"]
            model = meta.get("model")
            if not model and records:
                model = records[-1].get("model")
            sessions.append({
                "thread_id": thread_id,
                "title": meta.get("title") or f"会话 {thread_id[:8]}",
                "cwd": meta.get("cwd") or (group["session"][0].get("cwd") if group["session"] else None),
                "model": model,
                "archived": meta.get("archived", False),
                "updated_at": _iso(meta.get("updated_at_ms") or max((row["timestamp_ms"] for row in group["modern"] + group["legacy"] + group["checkpoints"]), default=0)) if group["modern"] or group["legacy"] or group["checkpoints"] else _iso(meta.get("updated_at_ms")),
                "updated_at_ms": meta.get("updated_at_ms") or max((row["timestamp_ms"] for row in group["modern"] + group["legacy"] + group["checkpoints"]), default=0),
                "usage": accounting["totals"],
                "requests": accounting["requests"],
                "partial": accounting["partial"],
            })
        return {"sessions": sessions, "total": len(candidates), "partial": index["partial"], "warnings": index["warnings"], "file_count": index["file_count"], "generated_at": index["generated_at"]}

    def get_session_usage(self, thread_id: str | None = None, include_children: bool = False, *, host_thread: bool = False) -> dict[str, Any]:
        index, threads, groups = self._prepare()
        parents = self._parents(index, threads)
        mode = "explicit"
        if not thread_id:
            thread_id = os.environ.get("CODEX_THREAD_ID") or os.environ.get("OPENAI_THREAD_ID")
            mode = "environment"
        if not thread_id:
            recent = self.list_sessions(limit=1)["sessions"]
            if not recent:
                return {"thread_id": None, "selection": {"mode": "empty", "thread_id": None}, "totals": empty_usage(), "recorded_totals": empty_usage(), "requests": 0, "turns": [], "metrics": {}, "partial": index["partial"], "warnings": index["warnings"], "file_count": index["file_count"]}
            thread_id = recent[0]["thread_id"]
            mode = "recent"
        if host_thread:
            # A new chat may not have written its first rollout yet. Never substitute another chat.
            mode = "host" if thread_id in groups else "waiting"
            if thread_id not in groups:
                groups[thread_id]  # Initialize an empty group using the same factory as recorded chats.
        elif thread_id not in groups:
            raise ValueError(f"Unknown thread_id: {thread_id}")
        included = {thread_id}
        if include_children:
            changed = True
            while changed:
                changed = False
                for child, parent in parents.items():
                    if parent in included and child not in included:
                        included.add(child)
                        changed = True
        accounting = self._accounting(index, groups, included)
        records = accounting["records"]
        meta = threads.get(thread_id, {})
        session_meta = groups[thread_id]["session"][0] if groups[thread_id]["session"] else {}
        turn_meta = {(row.get("thread_id"), row.get("turn_id")): row for row in index["turn_meta"]}
        grouped_turns: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for record in records:
            turn_id = record.get("turn_id") or "request:" + (record.get("response_id") or record["key"])
            grouped_turns[(record["thread_id"], turn_id)].append(record)
        turns = []
        for (owner, turn_id), rows in grouped_turns.items():
            rows.sort(key=lambda row: row["timestamp_ms"])
            info = turn_meta.get((owner, turn_id), {})
            usage = empty_usage()
            for row in rows:
                add_usage(usage, row["usage"])
            official = info.get("official_ttft_ms")
            fallback = rows[0].get("ttft_ms")
            started = info.get("started_at_ms") or rows[0]["timestamp_ms"]
            completed = info.get("completed_at_ms")
            duration = info.get("duration_ms")
            if duration is None and completed is not None:
                duration = completed - started
            speeds = [row["speed_tps"] for row in rows if row["speed_tps"] is not None]
            turns.append({
                "thread_id": owner,
                "turn_id": turn_id,
                "model": rows[-1].get("model"),
                "started_at": _iso(started),
                "started_at_ms": started,
                "completed_at": _iso(completed),
                "completed_at_ms": completed,
                "duration_ms": duration,
                "official_ttft_ms": official,
                "ttft_ms": official if official is not None else fallback,
                "ttft_source": "turn_official" if official is not None else "request_estimate" if fallback is not None else None,
                "usage": usage,
                "request_count": len(rows),
                "speed_tps": _round(median(speeds)),
                "speed_requests": len(speeds),
            })
        turns.sort(key=lambda row: row["started_at_ms"], reverse=True)
        completed_turns = [row for row in turns if row["completed_at_ms"] is not None]
        latest_turn = max(completed_turns, key=lambda row: row["completed_at_ms"]) if completed_turns else None
        measured = [row for row in records if row["speed_tps"] is not None]
        latest_measured = measured[-1] if measured else None
        ttft_values = [row["ttft_ms"] for row in turns if row["ttft_ms"] is not None]
        speeds = [row["speed_tps"] for row in measured]
        public_records = [{key: value for key, value in row.items() if key not in {"order", "key"}} for row in records]
        latest_request = public_records[-1] if public_records else None
        latest_measured_public = next((row for row in reversed(public_records) if row["speed_tps"] is not None), None)
        metrics = {
            "ttft_ms": latest_turn["ttft_ms"] if latest_turn else (turns[0]["ttft_ms"] if turns else None),
            "ttft_source": latest_turn["ttft_source"] if latest_turn else (turns[0]["ttft_source"] if turns else None),
            "median_ttft_ms": _round(median(ttft_values)),
            "tokens_per_second": _round(latest_measured["speed_tps"]) if latest_measured else None,
            "median_tokens_per_second": _round(median(speeds)),
            "speed_requests": len(measured),
            "speed_coverage": round(len(measured) / len(records), 4) if records else 0,
            "estimated": True,
        }
        return {
            "thread_id": thread_id,
            "title": meta.get("title") or f"会话 {thread_id[:8]}",
            "cwd": meta.get("cwd") or session_meta.get("cwd"),
            "model": meta.get("model"),
            "archived": meta.get("archived", False),
            "updated_at": _iso(meta.get("updated_at_ms") or (records[-1]["timestamp_ms"] if records else None)),
            "selection": {"mode": mode, "thread_id": thread_id, "include_children": include_children, "included_thread_ids": sorted(included)},
            "totals": accounting["totals"],
            "recorded_totals": accounting["recorded_totals"],
            "unassigned_tokens": accounting["unassigned_tokens"],
            "requests": accounting["requests"],
            "latest_request": latest_request,
            "latest_measured_request": latest_measured_public,
            "turns": turns,
            "metrics": metrics,
            "cache_hit_percent": _cache_hit_percent(accounting["totals"]),
            "partial": accounting["partial"],
            "warnings": index["warnings"],
            "file_count": index["file_count"],
            "generated_at": index["generated_at"],
            "timezone": index["timezone"],
        }

    def get_daily_usage(self, days: int = 14) -> dict[str, Any]:
        if not 1 <= days <= 365:
            raise ValueError("days must be between 1 and 365")
        index, threads, groups = self._prepare()
        now = datetime.now(self.repository.tz)
        today = local_day(round(now.timestamp() * 1000), self.repository.tz)
        start = now - timedelta(days=days - 1)
        start_date = local_day(round(start.timestamp() * 1000), self.repository.tz)
        dates = {start_date, today}
        current = datetime.fromisoformat(start_date)
        while current.isoformat()[:10] < today:
            current += timedelta(days=1)
            dates.add(current.isoformat()[:10])
        accounting = self._accounting(index, groups, groups.keys(), dates, include_checkpoint=False)
        calendar = []
        all_ttft = []
        all_speeds = []
        speed_requests = 0
        current = datetime.fromisoformat(start_date)
        for _ in range(days):
            date = current.isoformat()[:10]
            rows = accounting["by_day"].get(date, [])
            usage = empty_usage()
            for row in rows:
                add_usage(usage, row["usage"])
            ttft_values = [row["ttft_ms"] for row in rows if row["ttft_ms"] is not None]
            speeds = [row["speed_tps"] for row in rows if row["speed_tps"] is not None]
            all_ttft.extend(ttft_values)
            all_speeds.extend(speeds)
            speed_requests += len(speeds)
            calendar.append({"date": date, "usage": usage, "requests": len(rows), "ttft_ms": _round(median(ttft_values)), "tokens_per_second": _round(median(speeds)), "speed_requests": len(speeds), "cache_hit_percent": _cache_hit_percent(usage)})
            current += timedelta(days=1)
        _, unassigned = self._session_totals(groups, groups.keys())
        warnings = list(index["warnings"])
        if unassigned:
            warnings.append("unassigned_history")
        return {
            "days": calendar,
            "totals": accounting["totals"],
            "today": next((row for row in calendar if row["date"] == today), None),
            "requests": accounting["requests"],
            "ttft_ms": _round(median(all_ttft)),
            "tokens_per_second": _round(median(all_speeds)),
            "speed_requests": speed_requests,
            "cache_hit_percent": _cache_hit_percent(accounting["totals"]),
            "history_unassigned_tokens": unassigned,
            "partial": bool(unassigned or index["partial"]),
            "warnings": sorted(set(warnings)),
            "file_count": index["file_count"],
            "generated_at": index["generated_at"],
            "timezone": index["timezone"],
            "estimated": True,
        }
