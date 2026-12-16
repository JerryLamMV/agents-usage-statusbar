from __future__ import annotations

from collections.abc import Mapping
from typing import MutableMapping


USAGE_FIELDS = (
    "input_tokens",
    "cached_input_tokens",
    "cache_write_input_tokens",
    "output_tokens",
    "reasoning_output_tokens",
    "total_tokens",
)


def empty_usage() -> dict[str, int]:
    return {field: 0 for field in USAGE_FIELDS}


def _count(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def normalize_usage(raw: Mapping[str, object] | None) -> dict[str, int] | None:
    if not isinstance(raw, Mapping):
        return None
    usage = empty_usage()
    for field in USAGE_FIELDS:
        value = raw.get(field, 0 if field != "total_tokens" else None)
        if field == "total_tokens" and value is None:
            continue
        count = _count(value)
        if count is None:
            return None
        usage[field] = count
    if usage["cached_input_tokens"] > usage["input_tokens"]:
        return None
    if usage["reasoning_output_tokens"] > usage["output_tokens"]:
        return None
    calculated_total = usage["input_tokens"] + usage["output_tokens"]
    if raw.get("total_tokens") is not None and usage["total_tokens"] != calculated_total:
        return None
    usage["total_tokens"] = calculated_total
    return usage


def add_usage(target: MutableMapping[str, int], source: Mapping[str, int]) -> MutableMapping[str, int]:
    for field in USAGE_FIELDS:
        target[field] = target.get(field, 0) + source.get(field, 0)
    return target
