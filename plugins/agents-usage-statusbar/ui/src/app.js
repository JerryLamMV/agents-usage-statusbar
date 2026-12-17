import { App, applyDocumentTheme, applyHostFonts, applyHostStyleVariables } from "@modelcontextprotocol/ext-apps";
import { renderDaily, renderError, renderLoading, renderSession } from "./view.js";
import { createMonitor } from "./monitor.js";

const view = document.documentElement.dataset.view || "session";
const app = new App({ name: "agents-usage-statusbar", version: "0.1.6" }, {}, { autoResize: true, strict: true });
let monitor;
let initialThread = "";
let dailyDays = 14;

function applyContext(context) {
  if (!context) return;
  if (context.theme) applyDocumentTheme(context.theme);
  if (context.styles?.variables) applyHostStyleVariables(context.styles.variables);
  if (context.styles?.css?.fonts) applyHostFonts(context.styles.css.fonts);
}

app.onhostcontextchanged = applyContext;

async function callTool(name, args = {}, signal) {
  const result = await app.callServerTool({ name, arguments: args }, { signal, timeout: 30000 });
  if (result.isError) throw new Error(result.content?.map((item) => item.text || "").join("\n") || "工具调用失败");
  if (!result.structuredContent) throw new Error("工具没有返回 structuredContent");
  return result.structuredContent;
}

if (view === "session") {
  app.ontoolinput = ({ arguments: args }) => {
    const id = typeof args?.thread_id === "string" ? args.thread_id : "";
    if (id === initialThread) return;
    initialThread = id;
    monitor?.select(id);
  };
  app.onteardown = async () => {
    monitor?.stop();
    return {};
  };
  window.addEventListener("pagehide", () => monitor?.stop());
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) monitor?.start(initialThread);
  });
}

function startSession() {
  monitor = createMonitor({
    call: callTool,
    loading: () => renderLoading("session"),
    display: (data, sessions, selected) => renderSession(data, {
      sessions, selected,
      onSelect: (id) => monitor.select(id),
      onRefresh: () => monitor.refresh(),
    }),
    failure: (error, current) => {
      const status = document.querySelector(".sync-status");
      if (current && status) {
        status.textContent = "刷新失败，以下为上次数据。正在自动重试。";
        status.classList.add("warning");
      } else renderError(error);
    },
  });
  return monitor.start(initialThread);
}

async function loadDaily() {
  const data = await callTool("get_daily_usage", { days: dailyDays });
  renderDaily(data, {
    days: dailyDays,
    onDays: (days) => {
      dailyDays = days;
      renderLoading("daily");
      loadDaily().catch(renderError);
    },
    onRefresh: () => {
      renderLoading("daily");
      loadDaily().catch(renderError);
    },
  });
}

async function boot() {
  renderLoading(view);
  try {
    await app.connect();
    applyContext(app.getHostContext());
    if (view === "daily") await loadDaily();
    else await startSession();
  } catch (error) {
    renderError(error);
  }
}

boot();
