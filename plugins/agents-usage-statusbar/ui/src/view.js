const number = new Intl.NumberFormat("zh-CN");
const compact = new Intl.NumberFormat("zh-CN", { notation: "compact", maximumFractionDigits: 2 });

function h(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function tokens(value) {
  if (value === null || value === undefined) return "--";
  return compact.format(value);
}

function exact(value) {
  return value === null || value === undefined ? "--" : number.format(value);
}

function decimal(value, digits = 2) {
  return value === null || value === undefined ? "--" : Number(value).toFixed(digits);
}

function ms(value) {
  if (value === null || value === undefined) return "--";
  return value < 1000 ? `${Math.round(value)} ms` : `${(value / 1000).toFixed(2)} s`;
}

function percent(value) {
  return value === null || value === undefined ? "--" : `${Number(value).toFixed(1)}%`;
}

function time(value) {
  if (!value) return "--";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "--";
  return date.toLocaleString("zh-CN", { hour12: false, month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function titled(node, value) {
  if (typeof value === "number") node.title = exact(value);
  return node;
}

function iconButton(label, action, symbol = "↻") {
  const button = h("button", "button", `${symbol} ${label}`);
  button.type = "button";
  button.addEventListener("click", action);
  return button;
}

function header(title, subtitle, controls) {
  const node = h("header", "header");
  const copy = h("div", "header-copy");
  copy.append(h("h1", "", title), h("p", "muted", subtitle));
  node.append(copy);
  const actions = h("div", "actions");
  controls.forEach((control) => actions.append(control));
  node.append(actions);
  return node;
}

function metric(label, value, detail, foot) {
  const node = h("section", "metric card");
  node.append(h("span", "metric-label", label), titled(h("strong", "metric-value", value), value));
  node.append(h("span", "metric-detail", detail));
  if (foot) node.append(h("span", "metric-foot", foot));
  return node;
}

function select(options, value, change, label) {
  const node = h("select", "select");
  node.setAttribute("aria-label", label);
  options.forEach(([optionValue, text]) => {
    const option = h("option", "", text);
    option.value = String(optionValue);
    node.append(option);
  });
  node.value = String(value);
  node.addEventListener("change", () => change(node.value));
  return node;
}

function warningText(warnings) {
  const labels = {
    malformed_lines: "部分日志行损坏或尚未写完",
    cache_write_failed: "结构化缓存写入失败，本次已回退到日志解析",
    invalid_usage_record: "存在无法解析的用量记录",
    unassigned_history: "部分累计历史无法归属到具体日期",
    file_read_failed: "部分日志读取失败",
    legacy_cumulative_reset: "旧格式累计值发生过回退，仅采用可验证增量",
  };
  return [...new Set(warnings || [])].map((warning) => labels[warning] || warning).join(" · ");
}

function partialBanner(data) {
  if (!data.partial) return null;
  const node = h("div", "banner warning", "部分数据不可完整归属。");
  const detail = warningText(data.warnings);
  if (detail) node.append(h("small", "", detail));
  return node;
}

function usageBreakdown(usage) {
  const node = h("section", "card");
  node.append(h("h2", "", "Token 构成"));
  const grid = h("div", "usage-grid");
  const rows = [
    ["输入", usage.input_tokens, "包含缓存输入"],
    ["缓存输入", usage.cached_input_tokens, "输入 Token 的子集"],
    ["输出", usage.output_tokens, "包含推理输出"],
    ["推理输出", usage.reasoning_output_tokens, "输出 Token 的子集"],
  ];
  rows.forEach(([label, value, note]) => {
    const row = h("div", "usage-row");
    row.append(h("span", "", label), titled(h("strong", "", exact(value)), value), h("small", "muted", note));
    grid.append(row);
  });
  node.append(grid, h("p", "note", "总量按输入加输出计算，缓存和推理不重复叠加。"));
  return node;
}

function emptyState(text) {
  return h("div", "empty", text);
}

export function renderLoading(view) {
  const main = document.getElementById("app");
  main.replaceChildren(h("div", "loading", view === "daily" ? "正在汇总每日用量…" : "正在读取会话用量…"));
}

export function renderError(error) {
  const main = document.getElementById("app");
  main.replaceChildren(h("div", "banner error", "无法读取本地用量"), h("pre", "error-detail", error?.message || String(error)));
}

export function renderSession(data, options = {}) {
  const main = document.getElementById("app");
  const fragment = document.createDocumentFragment();
  const sessions = [...(options.sessions || [])];
  if (data.thread_id && !sessions.some((item) => item.thread_id === data.thread_id)) {
    sessions.unshift({ thread_id: data.thread_id, title: data.title, usage: data.totals });
  }
  const choices = sessions.map((item) => {
    const usage = item.thread_id === data.thread_id ? data.totals : item.usage;
    return [item.thread_id, `${item.title || "未命名会话"} · ${tokens(usage?.total_tokens)} Token`];
  });
  choices.unshift(["", "跟随当前聊天"]);
  const selector = select(choices, options.selected ?? data.thread_id ?? "", (value) => options.onSelect?.(value), "选择会话");
  const refresh = iconButton("刷新", () => options.onRefresh?.());
  const modeLabels = { explicit: "已固定", host: "当前聊天", waiting: "等待首条记录", environment: "环境指定会话", recent: "最近会话，已固定", empty: "无会话" };
  fragment.append(header("会话用量", `${data.title || "无会话"}  ·  ${data.model || "模型未记录"}  ·  ${modeLabels[data.selection?.mode] || "会话"}`, [selector, refresh]));
  const status = h("div", "sync-status", "自动刷新 · 前台 3 秒 · 后台 15 秒 · v0.1.6");
  status.title = "显示最近一次可估算的请求速度。≈ 表示估算，-- 表示暂无可靠样本。";
  fragment.append(status);
  const partial = partialBanner(data);
  if (partial) fragment.append(partial);
  if (!data.thread_id) {
    fragment.append(emptyState("没有找到 Codex 会话日志。请确认 CODEX_HOME 后刷新。"));
    main.replaceChildren(fragment);
    return;
  }
  const metrics = data.metrics || {};
  const cards = h("section", "metrics");
  cards.append(
    metric("TTFT", ms(metrics.ttft_ms), metrics.ttft_source === "turn_official" ? "最近完成轮次 · 官方值" : metrics.ttft_source === "request_estimate" ? "首请求 · 估算" : "最近完成轮次无可用样本", `中位数 ${ms(metrics.median_ttft_ms)}`),
    metric("tok/s", metrics.tokens_per_second === null || metrics.tokens_per_second === undefined ? "--" : decimal(metrics.tokens_per_second), "最近有效请求 · 估算", `中位数 ${decimal(metrics.median_tokens_per_second)} tok/s · 覆盖 ${percent(metrics.speed_coverage == null ? null : metrics.speed_coverage * 100)}`),
    metric("会话消耗", tokens(data.totals?.total_tokens), `${exact(data.requests)} 个已归属请求`, `输入 ${tokens(data.totals?.input_tokens)} · 输出 ${tokens(data.totals?.output_tokens)}`),
    metric("输出 Token", tokens(data.totals?.output_tokens), `推理 ${tokens(data.totals?.reasoning_output_tokens)}`, `缓存命中 ${percent(data.cache_hit_percent)}`)
  );
  fragment.append(cards);
  if (data.unassigned_tokens > 0) {
    fragment.append(h("div", "banner", `累计快照中还有 ${exact(data.unassigned_tokens)} Token 无法归属到具体日期，已计入会话累计。`));
  }
  fragment.append(usageBreakdown(data.totals || {}));
  const latest = data.latest_measured_request;
  if (latest) {
    const card = h("section", "card latest");
    card.append(h("h2", "", "最近有效请求"));
    const facts = h("div", "facts");
    facts.append(
      h("span", "", `时间 ${time(latest.timestamp)}`),
      h("span", "", `模型 ${latest.model || "未记录"}`),
      h("span", "", `输出 ${exact(latest.usage?.output_tokens)} Token`),
      h("span", "", `生成区间 ${ms(latest.generation_ms)}`),
      h("span", "", `${decimal(latest.speed_tps)} tok/s`)
    );
    card.append(facts);
    fragment.append(card);
  }
  const tableCard = h("section", "card table-card");
  tableCard.append(h("h2", "", "轮次明细"), h("p", "muted", "最近 20 轮。TTFT 优先使用 Codex 官方轮次值。"));
  const turns = (data.turns || []).slice(0, 20);
  if (!turns.length) {
    tableCard.append(emptyState("暂无可展示的轮次。"));
  } else {
    const wrapper = h("div", "table-scroll");
    const table = h("table", "");
    const thead = h("thead", "");
    const labels = ["开始时间", "模型", "输入", "输出", "TTFT", "速度", "请求"];
    const headRow = h("tr", "");
    labels.forEach((label) => headRow.append(h("th", "", label)));
    thead.append(headRow);
    const tbody = h("tbody", "");
    turns.forEach((turn) => {
      const row = h("tr", "");
      row.append(
        h("td", "", time(turn.started_at)),
        h("td", "", turn.model || "--"),
        titled(h("td", "", tokens(turn.usage?.input_tokens)), turn.usage?.input_tokens),
        titled(h("td", "", tokens(turn.usage?.output_tokens)), turn.usage?.output_tokens),
        h("td", "", ms(turn.ttft_ms)),
        h("td", "", turn.speed_tps === null || turn.speed_tps === undefined ? "--" : `${decimal(turn.speed_tps)} tok/s`),
        h("td", "", exact(turn.request_count))
      );
      tbody.append(row);
    });
    table.append(thead, tbody);
    wrapper.append(table);
    tableCard.append(wrapper);
  }
  fragment.append(tableCard);
  fragment.append(h("footer", "footer", `本地只读统计  ·  ${time(data.generated_at)}  ·  ${data.timezone || "本地时区"}  ·  速度均为估算`));
  const scroll = main.querySelector(".table-scroll")?.scrollLeft ?? 0;
  const previous = main.querySelector(".select");
  const keepSelector = previous && previous === document.activeElement && previous.value === selector.value;
  if (keepSelector) selector.replaceWith(previous);
  main.replaceChildren(fragment);
  if (keepSelector) previous.focus({ preventScroll: true });
  const tableScroll = main.querySelector(".table-scroll");
  if (tableScroll) tableScroll.scrollLeft = scroll;
}

function chart(days) {
  const card = h("section", "card");
  card.append(h("h2", "", "每日 Token 趋势"), h("p", "muted", "按本地日期统计输入加输出总量。悬停或聚焦可查看精确值。"));
  const scroll = h("div", "chart-scroll");
  const plot = h("div", "chart");
  plot.setAttribute("role", "img");
  plot.setAttribute("aria-label", `每日 Token 趋势，共 ${days.length} 天`);
  const max = Math.max(1, ...days.map((day) => day.usage?.total_tokens || 0));
  days.forEach((day) => {
    const column = h("div", "bar-column");
    column.tabIndex = 0;
    column.title = `${day.date}  ·  ${exact(day.usage?.total_tokens)} Token  ·  ${day.requests} 个请求`;
    const value = h("span", "bar-value", tokens(day.usage?.total_tokens));
    const barArea = h("div", "bar-area");
    const bar = h("div", "bar");
    bar.style.height = `${Math.max(1, (day.usage?.total_tokens || 0) / max * 100)}%`;
    if (!day.usage?.total_tokens) bar.classList.add("zero");
    barArea.append(bar);
    const label = h("span", "bar-label", day.date.slice(5));
    column.append(value, barArea, label);
    plot.append(column);
  });
  scroll.append(plot);
  card.append(scroll);
  return card;
}

export function renderDaily(data, options = {}) {
  const main = document.getElementById("app");
  const fragment = document.createDocumentFragment();
  const daysControl = select([[7, "最近 7 天"], [14, "最近 14 天"], [30, "最近 30 天"], [90, "最近 90 天"]], options.days || 14, (value) => options.onDays?.(Number(value)), "统计天数");
  const refresh = iconButton("刷新", () => options.onRefresh?.());
  fragment.append(header("每日总览", `按本地日期汇总  ·  ${data.timezone || "本地时区"}`, [daysControl, refresh]));
  const partial = partialBanner(data);
  if (partial) fragment.append(partial);
  const today = data.today || { usage: {} };
  const cards = h("section", "metrics daily-metrics");
  cards.append(
    metric("今日消耗", tokens(today.usage?.total_tokens), `${exact(today.requests || 0)} 个请求`, `输入 ${tokens(today.usage?.input_tokens)} · 输出 ${tokens(today.usage?.output_tokens)}`),
    metric("区间消耗", tokens(data.totals?.total_tokens), `${data.days?.length || 0} 天 · ${exact(data.requests)} 个请求`, `输入 ${tokens(data.totals?.input_tokens)} · 输出 ${tokens(data.totals?.output_tokens)}`),
    metric("TTFT 中位数", ms(data.ttft_ms), "请求边界估算", "按本地日期归集"),
    metric("tok/s 中位数", data.tokens_per_second === null || data.tokens_per_second === undefined ? "--" : decimal(data.tokens_per_second), "估算生成速度", `${data.speed_requests || 0} 个可估算样本`),
    metric("区间输出", tokens(data.totals?.output_tokens), `推理 ${tokens(data.totals?.reasoning_output_tokens)}`, `缓存命中 ${percent(data.cache_hit_percent)}`)
  );
  fragment.append(cards, chart(data.days || []));
  const tableCard = h("section", "card table-card");
  tableCard.append(h("h2", "", "逐日明细"), h("p", "muted", "缓存输入是输入的子集，推理输出是输出的子集。"));
  const wrapper = h("div", "table-scroll");
  const table = h("table", "");
  const thead = h("thead", "");
  const headRow = h("tr", "");
  ["日期", "输入", "缓存输入", "输出", "总量", "请求", "TTFT", "速度"].forEach((label) => headRow.append(h("th", "", label)));
  thead.append(headRow);
  const tbody = h("tbody", "");
  (data.days || []).slice().reverse().forEach((day) => {
    const row = h("tr", "");
    row.append(
      h("td", "", day.date),
      titled(h("td", "", tokens(day.usage?.input_tokens)), day.usage?.input_tokens),
      titled(h("td", "", tokens(day.usage?.cached_input_tokens)), day.usage?.cached_input_tokens),
      titled(h("td", "", tokens(day.usage?.output_tokens)), day.usage?.output_tokens),
      titled(h("td", "", tokens(day.usage?.total_tokens)), day.usage?.total_tokens),
      h("td", "", exact(day.requests)),
      h("td", "", ms(day.ttft_ms)),
      h("td", "", day.tokens_per_second === null || day.tokens_per_second === undefined ? "--" : `${decimal(day.tokens_per_second)} tok/s`)
    );
    tbody.append(row);
  });
  table.append(thead, tbody);
  wrapper.append(table);
  tableCard.append(wrapper);
  fragment.append(tableCard);
  if (data.history_unassigned_tokens > 0) fragment.append(h("div", "banner", `另有 ${exact(data.history_unassigned_tokens)} Token 的累计历史无法归属到具体日期，未计入逐日总量。`));
  fragment.append(h("footer", "footer", `本地只读统计  ·  ${time(data.generated_at)}  ·  速度均为估算`));
  main.replaceChildren(fragment);
}
