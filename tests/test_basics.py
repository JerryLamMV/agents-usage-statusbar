import unittest
from datetime import datetime, timezone

from codex_usage.timeutil import local_day, median, resolve_timezone
from codex_usage.usage import add_usage, empty_usage, normalize_usage


class UsageTests(unittest.TestCase):
    def test_total_does_not_add_cached_or_reasoning_again(self):
        usage = normalize_usage({
            "input_tokens": 120,
            "cached_input_tokens": 100,
            "output_tokens": 40,
            "reasoning_output_tokens": 30,
        })
        self.assertEqual(usage["total_tokens"], 160)
        self.assertEqual(usage["cached_input_tokens"], 100)
        self.assertEqual(usage["reasoning_output_tokens"], 30)

    def test_invalid_usage_is_rejected(self):
        bad_values = [
            {"input_tokens": -1, "output_tokens": 0},
            {"input_tokens": 1.5, "output_tokens": 0},
            {"input_tokens": 1, "output_tokens": 2, "cached_input_tokens": 2},
            {"input_tokens": 1, "output_tokens": 2, "reasoning_output_tokens": 3},
            {"input_tokens": 1, "output_tokens": 2, "total_tokens": 4},
        ]
        for raw in bad_values:
            with self.subTest(raw=raw):
                self.assertIsNone(normalize_usage(raw))

    def test_add_usage_returns_a_new_totals_object(self):
        first = normalize_usage({"input_tokens": 10, "output_tokens": 5})
        second = normalize_usage({"input_tokens": 7, "output_tokens": 2, "reasoning_output_tokens": 2})
        total = add_usage(empty_usage(), first)
        add_usage(total, second)
        self.assertEqual(total["total_tokens"], 24)
        self.assertEqual(total["reasoning_output_tokens"], 2)
        self.assertEqual(first["total_tokens"], 15)


class TimeTests(unittest.TestCase):
    def test_utc_timestamp_uses_requested_local_day(self):
        tz = resolve_timezone("Asia/Shanghai")
        value = datetime(2026, 12, 15, 16, 30, tzinfo=timezone.utc)
        self.assertEqual(local_day(int(value.timestamp() * 1000), tz), "2026-12-16")

    def test_median_ignores_empty_and_sorts_even_samples(self):
        self.assertIsNone(median([]))
        self.assertEqual(median([4, 1, 3, 2]), 2.5)
        self.assertEqual(median([9, 1, 4]), 4)


if __name__ == "__main__":
    unittest.main()
