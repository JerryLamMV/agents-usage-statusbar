const NORMAL = 3000;
const BACKGROUND = 15000;

export function sessionTitle(data) {
  const { tokens_per_second: speed, ttft_ms: delay, ttft_source: source } = data.metrics ?? {};
  const rate = Number.isFinite(speed) ? "≈" + speed.toFixed(1) : "--";
  const latency = !Number.isFinite(delay) ? "--" :
    (source === "turn_official" ? "" : "≈") +
    (delay < 1000 ? Math.round(delay) + "ms" : (delay / 1000).toFixed(2) + "s");
  return rate + " tok/s · TTFT " + latency;
}

// Each panel owns its selection, timer and in-flight request. No shared storage between chats.
export function createMonitor({ call, display, loading, failure, doc = document, clock = globalThis }) {
  let selected = "", revision, current, timer, active = false, generation = 0;
  let sessions = [], needList = true, failures = 0;
  let request;

  function schedule() {
    clock.clearTimeout(timer);
    const delay = doc.hidden ? BACKGROUND : NORMAL;
    timer = clock.setTimeout(poll, Math.min(60000, delay * 2 ** Math.min(failures, 5)));
  }

  async function poll() {
    if (!active || request) return;
    const token = generation;
    const controller = new AbortController();
    request = controller;
    try {
      if (needList) {
        const list = await call("list_sessions", { limit: 50 }, controller.signal);
        if (token !== generation) return;
        sessions = list.sessions ?? [];
        needList = false;
      }
      const args = selected ? { thread_id: selected } : {};
      if (revision) args.if_revision = revision;
      const data = await call("get_session_usage", args, controller.signal);
      if (token !== generation) return;
      if ((selected && data.thread_id !== selected) ||
          (data.unchanged && (!current || current.thread_id !== data.thread_id))) {
        throw new Error("会话标识不一致，正在重新读取。");
      }
      if (!data.unchanged) {
        // When the host supplies no identity, pin the first fallback instead of chasing
        // whichever unrelated background thread happened to write most recently.
        const mode = data.selection?.mode;
        if (!selected && (mode === "recent" || mode === "environment")) {
          selected = data.thread_id || "";
        }
        revision = data.revision;
        current = data;
        display(data, sessions, selected);
      }
      doc.title = sessionTitle(current);
      failures = 0;
    } catch (error) {
      if (token !== generation) return;
      failures++;
      revision = undefined;
      doc.title = "会话用量 · 重试中";
      failure(error, current);
    } finally {
      if (request === controller) request = undefined;
      if (active && token === generation) schedule();
    }
  }

  function cancel() {
    generation++;
    clock.clearTimeout(timer);
    request?.abort();
    request = undefined;
  }

  function select(id = "") {
    cancel();
    selected = id;
    revision = current = undefined;
    failures = 0;
    doc.title = "会话用量 · 读取中";
    loading();
    return poll();
  }

  function visibility() {
    if (!active) return;
    if (doc.hidden) {
      if (!request) schedule();
    } else {
      cancel();
      return poll();
    }
  }

  return {
    start(id) {
      active = true;
      doc.addEventListener("visibilitychange", visibility);
      return select(id);
    },
    select,
    refresh() {
      cancel();
      needList = true;
      revision = undefined;
      return poll();
    },
    stop() {
      active = false;
      cancel();
      doc.removeEventListener("visibilitychange", visibility);
    },
  };
}
