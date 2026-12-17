from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .parser import analyze_file
from .timeutil import resolve_timezone
from .usage import USAGE_FIELDS, normalize_usage


# Bump whenever analyze_file() changes the persisted analysis schema or timing semantics.
CACHE_VERSION = 2


def _cache_path(cache_dir: Path, path: Path) -> Path:
    digest = hashlib.sha256(str(path.resolve()).encode("utf-8")).hexdigest()[:32]
    return cache_dir / f"{digest}.json"


def _default_cache_dir() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
    return base / "codex-usage-panel" / "cache"


def _legacy_deltas(analysis: dict[str, Any], warnings: set[str]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for checkpoint in analysis["checkpoints"]:
        grouped.setdefault(checkpoint["thread_id"], []).append(checkpoint)
    output = []
    for thread_id, checkpoints in grouped.items():
        checkpoints.sort(key=lambda row: row["timestamp_ms"])
        previous = None
        for current in checkpoints:
            if previous is None:
                previous = current
                continue
            before = previous["usage"]
            after = current["usage"]
            deltas = {field: after[field] - before[field] for field in USAGE_FIELDS if field != "total_tokens"}
            if any(value < 0 for value in deltas.values()) or after["total_tokens"] < before["total_tokens"]:
                warnings.add("legacy_cumulative_reset")
                previous = current
                continue
            if after["total_tokens"] == before["total_tokens"]:
                previous = current
                continue
            usage = normalize_usage(deltas)
            if usage:
                output.append({
                    "key": "legacy:" + hashlib.sha256(json.dumps([thread_id, current["timestamp_ms"], before, after], sort_keys=True).encode("utf-8")).hexdigest(),
                    "thread_id": thread_id,
                    "turn_id": None,
                    "model": None,
                    "timestamp": current["timestamp"],
                    "timestamp_ms": current["timestamp_ms"],
                    "usage": usage,
                    "ttft_ms": None,
                    "generation_ms": None,
                    "speed_tps": None,
                })
            previous = current
    return output


def _merge_response(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    merged = dict(old)
    for field in ("model", "timestamp", "ttft_ms", "generation_ms", "speed_tps", "turn_id"):
        if merged.get(field) is None and new.get(field) is not None:
            merged[field] = new[field]
    return merged


class UsageRepository:
    def __init__(self, codex_home: Path | str | None = None, cache_dir: Path | str | None = None, timezone: str | None = None):
        if codex_home is None:
            codex_home = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex")))
        self.codex_home = Path(codex_home)
        self.cache_dir = Path(cache_dir) if cache_dir is not None else _default_cache_dir()
        self.timezone_name = timezone or os.environ.get("CODEX_USAGE_TIMEZONE") or "local"
        self.tz = resolve_timezone(self.timezone_name)

    def _discover(self) -> list[Path]:
        paths: list[Path] = []
        for folder in (self.codex_home / "sessions", self.codex_home / "archived_sessions"):
            if not folder.is_dir():
                continue
            paths.extend(path for path in folder.rglob("rollout-*.jsonl") if path.is_file())
        return sorted(paths, key=lambda path: str(path))

    def session_revision(self, thread_id: str) -> str | None:
        """Check file metadata before reading the cache. Never expose paths in a poll response."""
        digest = hashlib.sha256(thread_id.encode("utf-8"))
        try:
            for path in self._discover():
                stat = path.stat()
                digest.update(f"\0{path}\0{stat.st_size}:{stat.st_mtime_ns}".encode("utf-8"))
        except OSError:
            return None
        return digest.hexdigest()

    def _read_cache(self, path: Path, size: int, mtime_ns: int) -> dict[str, Any] | None:
        cache_path = _cache_path(self.cache_dir, path)
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if cached.get("cache_version") != CACHE_VERSION:
                return None
            analysis = cached["analysis"]
            if analysis["size"] != size or analysis["mtime_ns"] != mtime_ns:
                return None
            if analysis["path"] != str(path):
                return None
            return analysis
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
            return None

    def _write_cache(self, analysis: dict[str, Any], warnings: set[str]) -> None:
        cache_path = _cache_path(self.cache_dir, Path(analysis["path"]))
        temporary: str | None = None
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=self.cache_dir, delete=False, suffix=".tmp") as handle:
                temporary = handle.name
                json.dump({"cache_version": CACHE_VERSION, "analysis": analysis}, handle, ensure_ascii=False, separators=(",", ":"))
            os.replace(temporary, cache_path)
        except OSError:
            warnings.add("cache_write_failed")
            if temporary:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass

    def refresh(self) -> dict[str, Any]:
        index: dict[str, Any] = {
            "codex_home": str(self.codex_home),
            "timezone": str(self.tz),
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "files": [],
            "requests": {},
            "legacy_requests": {},
            "checkpoints": [],
            "turn_meta": [],
            "session_meta": {},
            "parents": {},
            "conflicts": [],
            "warnings": set(),
            "file_errors": [],
            "file_count": 0,
        }
        turns: dict[tuple[str, str], dict[str, Any]] = {}
        for path in self._discover():
            try:
                stat = path.stat()
                analysis = self._read_cache(path, stat.st_size, stat.st_mtime_ns)
                if analysis is None:
                    analysis = analyze_file(path)
                    self._write_cache(analysis, index["warnings"])
                index["file_count"] += 1
                index["files"].append(analysis)
                if analysis["malformed_lines"]:
                    index["warnings"].add("malformed_lines")
                for code in analysis["warnings"]:
                    index["warnings"].add(code)
                for thread_id, meta in analysis["session_meta"].items():
                    merged = index["session_meta"].setdefault(thread_id, dict(meta))
                    for key, value in meta.items():
                        if merged.get(key) is None and value is not None:
                            merged[key] = value
                    if meta.get("parent_id"):
                        index["parents"][thread_id] = meta["parent_id"]
                for turn in analysis["turn_meta"].values():
                    key = (turn.get("thread_id"), turn["turn_id"])
                    existing = turns.get(key)
                    if existing is None:
                        turns[key] = dict(turn)
                    else:
                        for key, value in turn.items():
                            if existing.get(key) is None and value is not None:
                                existing[key] = value
                for request in analysis["requests"]:
                    key = request["thread_id"] + ":" + request["response_id"]
                    if any(row["key"] == key for row in index["conflicts"]):
                        continue
                    old = index["requests"].get(key)
                    if old is None:
                        index["requests"][key] = dict(request)
                    elif old["usage"] != request["usage"]:
                        del index["requests"][key]
                        index["conflicts"].append({"key": key, "response_id": request["response_id"], "thread_id": request["thread_id"]})
                    else:
                        index["requests"][key] = _merge_response(old, request)
                for legacy in _legacy_deltas(analysis, index["warnings"]):
                    index["legacy_requests"].setdefault(legacy["key"], legacy)
                index["checkpoints"].extend(analysis["checkpoints"])
            except OSError as exc:
                index["warnings"].add("file_read_failed")
                index["file_errors"].append({"path": str(path), "error_type": type(exc).__name__})
        index["turn_meta"] = list(turns.values())
        for row in index["legacy_requests"].values():
            if row["usage"]["total_tokens"] == 0:
                index["warnings"].add("legacy_zero_delta")
        index["warnings"] = sorted(index["warnings"])
        index["partial"] = bool(index["warnings"] or index["conflicts"] or index["file_errors"])
        return index

    def open_thread_index(self) -> sqlite3.Connection | None:
        candidates: list[tuple[int, Path]] = []
        if self.codex_home.is_dir():
            for path in self.codex_home.glob("state_*.sqlite"):
                match = re.fullmatch(r"state_(\d+)\.sqlite", path.name)
                if match:
                    candidates.append((int(match.group(1)), path))
        if not candidates:
            return None
        database = max(candidates, key=lambda item: item[0])[1]
        return sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)

    def get_thread_index(self) -> dict[str, dict[str, Any]]:
        output: dict[str, dict[str, Any]] = {}
        try:
            connection = self.open_thread_index()
            if connection is None:
                return {}
            try:
                columns = {row[1] for row in connection.execute("pragma table_info(threads)")}
                required = {"id", "rollout_path", "title", "cwd", "model", "updated_at_ms", "archived"}
                if not required.issubset(columns):
                    return {}
                for thread_id, rollout_path, title, cwd, model, updated_at_ms, archived in connection.execute(
                    "select id, rollout_path, title, cwd, model, updated_at_ms, archived from threads"
                ):
                    output[str(thread_id)] = {
                        "thread_id": str(thread_id),
                        "rollout_path": rollout_path,
                        "title": title,
                        "cwd": cwd,
                        "model": model,
                        "updated_at_ms": updated_at_ms,
                        "archived": bool(archived),
                    }
                edge_columns = {row[1] for row in connection.execute("pragma table_info(thread_spawn_edges)")}
                if {"parent_thread_id", "child_thread_id"}.issubset(edge_columns):
                    for parent, child in connection.execute("select parent_thread_id, child_thread_id from thread_spawn_edges"):
                        if str(child) not in output:
                            output[str(child)] = {"thread_id": str(child), "rollout_path": None, "title": None, "cwd": None, "model": None, "updated_at_ms": None, "archived": False}
                        output[str(child)]["parent_id"] = str(parent)
            finally:
                connection.close()
        except sqlite3.Error:
            return {}
        return output
