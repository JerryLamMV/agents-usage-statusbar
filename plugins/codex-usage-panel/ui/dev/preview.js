import { renderDaily, renderSession } from "../src/view.js";

const usage = (input, cached, output, reasoning) => ({ input_tokens: input, cached_input_tokens: cached, cache_write_input_tokens: 0, output_tokens: output, reasoning_output_tokens: reasoning, total_tokens: input + output });
const session = {
  thread_id: "preview", title: "示例会话 · 独立 Codex 插件", model: "gpt-6.3-astra", selection: { mode: "recent" }, generated_at: "2026-12-16T08:30:00Z", timezone: "Asia/Shanghai",
  totals: usage(128460, 110240, 12680, 8420), requests: 86, cache_hit_percent: 85.8, partial: false, warnings: [], unassigned_tokens: 0,
  metrics: { ttft_ms: 1890, ttft_source: "turn_official", median_ttft_ms: 3260, tokens_per_second: 87.42, median_tokens_per_second: 79.1, speed_requests: 81, speed_coverage: 0.9419 },
  latest_measured_request: { timestamp: "2026-12-16T08:29:42Z", model: "gpt-6.3-astra", usage: usage(15420, 13800, 1260, 820), generation_ms: 14410, speed_tps: 87.43 },
  turns: [
    { started_at: "2026-12-16T08:29:28Z", model: "gpt-6.3-astra", usage: usage(15420, 13800, 1260, 820), ttft_ms: 1890, ttft_source: "turn_official", speed_tps: 87.43, request_count: 1 },
    { started_at: "2026-12-16T08:12:05Z", model: "gpt-6.3-astra", usage: usage(48220, 41000, 4820, 3900), ttft_ms: 2860, ttft_source: "turn_official", speed_tps: 82.11, request_count: 4 },
    { started_at: "2026-12-16T07:48:11Z", model: "gpt-6.3-astra", usage: usage(32400, 28600, 2420, 1640), ttft_ms: 4210, ttft_source: "turn_official", speed_tps: 76.2, request_count: 3 }
  ]
};
const days = Array.from({ length: 14 }, (_, index) => {
  const input = [184200, 248000, 92000, 0, 312400, 428000, 194000, 256000, 142000, 384000, 226000, 318000, 174000, 128460][index];
  const output = [8200, 12400, 4600, 0, 16200, 21400, 9800, 12600, 7200, 19800, 11600, 14800, 8400, 12680][index];
  return { date: `2026-12-${String(index + 3).padStart(2, "0")}`, usage: usage(input, Math.round(input * 0.84), output, Math.round(output * 0.62)), requests: Math.round(input / 9000), ttft_ms: 2800 + index * 42, tokens_per_second: 72 + index * 1.2, speed_requests: Math.round(input / 9500), cache_hit_percent: 84 };
});
const daily = { days, totals: usage(3182460, 2673000, 172400, 108000), today: days[13], requests: 384, ttft_ms: 3210, tokens_per_second: 79.8, speed_requests: 352, cache_hit_percent: 84, history_unassigned_tokens: 0, partial: false, warnings: [], generated_at: "2026-12-16T08:30:00Z", timezone: "Asia/Shanghai" };
const view = new URLSearchParams(location.search).get("view") || "session";
document.documentElement.dataset.theme = new URLSearchParams(location.search).get("theme") || "light";
if (view === "daily") renderDaily(daily, { days: 14 });
else renderSession(session, { sessions: [{ ...session, usage: session.totals }] });
