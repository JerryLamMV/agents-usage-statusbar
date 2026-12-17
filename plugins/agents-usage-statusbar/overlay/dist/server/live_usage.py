"""Read visible chat metrics without passing chat titles over stdio."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import sys
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from codex_usage.parser import _milliseconds, _parent_id, _timestamp_ms, request_timing, timing_item
from codex_usage.repository import UsageRepository
from codex_usage.service import UsageService
from codex_usage.timeutil import local_day, median
from codex_usage.usage import normalize_usage
from title_hook import session_key, transcript


def resolve_chat(digest: str) -> tuple[str, Path] | None:
    if not re.fullmatch("[0-9a-f]{64}", digest):
        return None
    db = UsageRepository(timezone="local").open_thread_index()
    if db is None:
        return None
    match = None
    with closing(db):
        columns = {row[1] for row in db.execute("pragma table_info(threads)")}
        name = "coalesce(nullif(name, ''), title)" if "name" in columns else "title"
        for key, raw, title in db.execute(f"select id, rollout_path, {name} from threads"):
            if not title or hashlib.sha256(title.encode("utf-8")).hexdigest() != digest:
                continue
            if match or not raw:
                return None
            # A new rollout segment appends a UUID but still belongs to the original thread.
            file_key = session_key(key)
            prefix, _, segment = Path(raw).stem.rpartition("_")
            if prefix.endswith("-" + key):
                try:
                    file_key += "_" + session_key(segment)
                except ValueError:
                    return None
            path = transcript(file_key, raw)
            if not path:
                return None
            match = key, path
    return match


class TokenTotals:
    def __init__(self):
        self.service = UsageService(UsageRepository())
        self.snapshot = (None, None, {}, None)

    def refresh(self) -> None:
        repo = self.service.repository
        day = local_day(int(time.time() * 1000), repo.tz)
        revision = repo.session_revision("")
        if revision and (day, revision) == self.snapshot[:2]:
            return
        # Publish both counts together. Never block the streaming reader on history.
        sessions, total = self.service.overlay_totals(day)
        self.snapshot = (day, revision, sessions, total)

    def fields(self, key: str | None) -> str:
        day, _, sessions, total = self.snapshot
        if day != local_day(int(time.time() * 1000), self.service.repository.tz):
            total = None
        return "\t".join("-" if n is None else str(n) for n in (sessions.get(key), total))


class Turn:
    def __init__(self, turn_id: str, start: int):
        self.turn_id = turn_id
        self.start = self.boundary = self.last_event = start
        self.done = False
        self.duration_ms = None
        self.official = self.estimate = None
        self.items = []
        self.responses = {}
        self.speeds = []

    def record(self, payload: dict, timestamp: int) -> None:
        response = payload.get("response_id")
        usage = normalize_usage(payload.get("usage"))
        if not response or not usage:
            return
        if response in self.responses:
            if self.responses[response] != usage:
                self.turn_id = None
            return
        delay, _, speed = request_timing(self.items, self.boundary, timestamp, usage["output_tokens"])
        if not self.responses:
            self.estimate = delay
        self.responses[response] = usage
        if speed is not None:
            self.speeds.append(speed)
        self.boundary = timestamp
        self.items.clear()

    def line(self, calibration: deque) -> str:
        delay = self.official if self.official is not None else self.estimate
        source = "official" if self.official is not None else "estimate"
        speed = median(self.speeds) if self.done else next(reversed(self.speeds), None)
        ratio = None
        if calibration:
            ratio = sum(chars for chars, _ in calibration) / sum(tokens for _, tokens in calibration)
        fields = ("done" if self.done else "active", self.start, delay,
                  source if delay is not None else None, speed, ratio, self.duration_ms)
        return "\t".join("-" if value is None else str(value) for value in fields)


class LiveUsage:
    def __init__(self):
        self.file_id = None
        self.current_key = None
        self.mtime = None
        self.offset = 0
        self.owner = None
        self.turn = None
        self.calibration = deque(maxlen=8)

    def consume(self, row: dict, key: str) -> None:
        payload = row.get("payload")
        if not isinstance(payload, dict):
            return
        kind = row.get("type")
        if kind == "session_meta":
            self.owner = payload.get("id") or payload.get("session_id")
            if self.owner != key or _parent_id(payload):
                self.owner = None
            self.turn = None
            self.calibration.clear()
            return
        if self.owner != key or kind not in {"event_msg", "token_usage_record"}:
            return
        if (payload.get("thread_id") or payload.get("session_id") or key) != key:
            return
        event = payload.get("type")
        turn_id = payload.get("turn_id")
        timestamp = _timestamp_ms(row.get("timestamp"))
        if event == "task_started":
            self.turn = Turn(turn_id, timestamp) if turn_id and timestamp is not None else None
            return
        turn = self.turn
        if not turn or not turn.turn_id or turn.done or (turn_id and turn_id != turn.turn_id):
            return
        if event in {"turn_aborted", "task_aborted"}:
            self.turn = None
            return
        if turn_id != turn.turn_id or timestamp is None:
            return
        turn.last_event = timestamp
        if event == "task_complete":
            turn.done = True
            duration = _milliseconds(payload.get("duration_ms"))
            if duration is None or not math.isfinite(duration):
                duration = _milliseconds(timestamp - turn.start)
            if duration is not None:
                turn.duration_ms = int(duration)
            turn.official = _milliseconds(payload.get("time_to_first_token_ms"))
            if turn.official is not None and not math.isfinite(turn.official):
                turn.official = None
        elif kind == "token_usage_record":
            turn.record(payload, timestamp)
        elif event == "item_completed" and isinstance(payload.get("item"), dict):
            item = payload["item"]
            turn.items.append(timing_item(payload, len(turn.items)))
            if not turn.responses:
                turn.estimate, _, _ = request_timing(turn.items, turn.start, timestamp, 0)
            tokens = payload.get("content_token_count")
            if item.get("type") == "AgentMessage" and type(tokens) is int and tokens > 0:
                # Match the UTF-16 units reported by Windows UI Automation.
                chars = sum(len(part["text"].encode("utf-16-le")) // 2 for part in item.get("content", [])
                            if isinstance(part, dict) and isinstance(part.get("text"), str))
                if chars:
                    self.calibration.append((chars, tokens))

    def poll(self, digest: str) -> str:
        self.current_key = None
        match = resolve_chat(digest)
        if not match:
            return "-"
        key, path = match
        with path.open("rb") as handle:
            stat = os.fstat(handle.fileno())
            # An in-place rewrite can keep the file ID and grow past the old offset.
            header = hashlib.sha256(handle.read(256)).digest()
            file_id = (path, stat.st_dev, stat.st_ino, header)
            if (self.file_id != file_id or stat.st_size < self.offset or
                    (stat.st_size == self.offset and stat.st_mtime_ns != self.mtime)):
                self.offset = 0
                self.turn = self.owner = None
                self.calibration.clear()
                self.file_id = file_id
            self.mtime = stat.st_mtime_ns
            handle.seek(self.offset)
            for line in handle:
                if not line.endswith(b"\n"):
                    break
                self.offset += len(line)
                try:
                    row = json.loads(line)
                except (ValueError, UnicodeError):
                    continue
                if isinstance(row, dict):
                    self.consume(row, key)
        if self.owner == key:
            self.current_key = key
        if not self.turn or not self.turn.turn_id:
            return "-"
        # Windows can keep an old mtime until the writer closes its rollout handle.
        last_write = max(stat.st_mtime, self.turn.last_event / 1000)
        if not self.turn.done and time.time() - last_write > 3600:
            return "-"
        return self.turn.line(self.calibration)


def serve(worker: ThreadPoolExecutor) -> None:
    reader = LiveUsage()
    totals = TokenTotals()
    pending = None
    next_check = 0
    for request in sys.stdin.buffer:
        try:
            # Windows PowerShell can prefix the first redirected line with a BOM.
            digest = request.decode("utf-8-sig").rstrip("\r\n")
            if not re.fullmatch("[0-9a-f]{64}", digest):
                print("-", flush=True)
                continue
            if pending is not None and pending.done():
                if pending.exception():
                    totals = TokenTotals()
                pending = None
            if pending is None and time.monotonic() >= next_check:
                pending = worker.submit(totals.refresh)
                next_check = time.monotonic() + 2
            try:
                answer = reader.poll(digest)
            except (sqlite3.Error, OSError, ValueError):
                answer = "-"
            answer += "\t" + totals.fields(reader.current_key)
        except Exception:
            reader = LiveUsage()
            answer = "-"
        print(answer, flush=True)


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=1) as worker:
        serve(worker)
