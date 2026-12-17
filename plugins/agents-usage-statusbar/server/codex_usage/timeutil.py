from __future__ import annotations

from datetime import datetime
from statistics import median as _median
from typing import Iterable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def resolve_timezone(name: str | None = None):
    if not name or name == "local":
        return datetime.now().astimezone().tzinfo
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unknown timezone: {name}") from exc


def local_day(timestamp_ms: int, tz) -> str:
    value = datetime.fromtimestamp(timestamp_ms / 1000, tz=tz)
    return f"{value.year:04d}-{value.month:02d}-{value.day:02d}"


def median(values: Iterable[float | int | None]) -> float | None:
    clean = [float(value) for value in values if value is not None]
    return _median(clean) if clean else None
