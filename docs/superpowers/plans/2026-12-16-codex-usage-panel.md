# Codex Usage Panel Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking. 本计划在当前会话内执行，不派发子代理。

**Goal:** 交付可本地安装的官方 Codex MCP 插件，包含会话面板、每日总览、只读 CLI 和合成日志测试。

**Architecture:** Python 标准库解析 Codex JSONL 与只读线程索引，磁盘缓存只保存结构化统计。`UsageService` 完成跨文件去重和聚合，手写 stdio MCP JSON-RPC 服务暴露数据工具与两个 MCP Apps HTML 资源。原生 JavaScript 使用官方 `@modelcontextprotocol/ext-apps` 构建轻量 UI。

**Tech Stack:** Python 3.11+、JavaScript ES modules、`@modelcontextprotocol/ext-apps@2.0.4`、`esbuild@0.28.2`、`unittest`、Codex Agent Plugins 1.0。

**Spec:** `docs/superpowers/specs/2026-12-16-codex-usage-panel-design.md`

## Global Constraints

- 项目根目录是 `D:\Project\OpenSource\codex-usage-panel`，插件根目录是 `plugins/agents-usage-statusbar`。
- 不修改 `D:\Project\OpenSource\zcode-token-usage-statusbar`，不修改 Codex 安装或配置，不安装插件，不重启宿主。
- 不提交、不推送、不触发远端 CI。计划中的 Git 操作仅初始化独立仓库。
- Python 数据层和 MCP 服务只使用标准库。Node.js 只用于构建 UI。
- 缓存与日志输出不得包含聊天正文、首条用户消息、命令参数、工具输出、推理内容或凭据。
- 所有速度都是估算，所有 `--` 都表示无可靠样本。不得用最近日志冒充当前会话。
- 每轮验证命令为 `python -B -m unittest discover -s tests -v`。UI 构建后追加 `python -B scripts/check.py --quick`。

## File Map

- `.agents/plugins/marketplace.json` 本地市场入口。
- `plugins/agents-usage-statusbar/plugin.json` 便携插件清单与 OpenAI 展示信息。
- `plugins/agents-usage-statusbar/mcp.json` stdio 服务启动配置。
- `plugins/agents-usage-statusbar/server/codex_usage/timeutil.py` 时间、时区与本地日期。
- `plugins/agents-usage-statusbar/server/codex_usage/usage.py` 用量规范化和聚合。
- `plugins/agents-usage-statusbar/server/codex_usage/parser.py` 单文件流式解析与请求计时。
- `plugins/agents-usage-statusbar/server/codex_usage/repository.py` 文件发现、线程索引和磁盘缓存。
- `plugins/agents-usage-statusbar/server/codex_usage/service.py` 会话与每日查询。
- `plugins/agents-usage-statusbar/server/codex_usage/mcp_server.py` MCP JSON-RPC 与资源。
- `plugins/agents-usage-statusbar/server/usage_cli.py` CLI 入口。
- `plugins/agents-usage-statusbar/server/mcp_entry.py` stdio 入口。
- `plugins/agents-usage-statusbar/ui/src/app.js` 原生 JavaScript 面板。
- `plugins/agents-usage-statusbar/ui/src/styles.css` 响应式与主题样式。
- `plugins/agents-usage-statusbar/ui/scripts/build.mjs` 可重复内联构建。
- `plugins/agents-usage-statusbar/ui/dist/app.js`、`styles.css` 随插件分发的构建产物。
- `plugins/agents-usage-statusbar/skills/usage/SKILL.md` 模型调用说明。
- `tests/` 单元与协议测试。
- `scripts/check.py` 快速验证入口。
- `README.md` 安装、使用、统计口径、隐私和限制。

---

### Task 1: 建立独立项目与基础数据约束

**Files:** Create `.gitignore`, `.agents/plugins/marketplace.json`, `plugins/agents-usage-statusbar/plugin.json`, `plugins/agents-usage-statusbar/mcp.json`, `server/codex_usage/__init__.py`, `timeutil.py`, `usage.py`, `tests/__init__.py`, `tests/test_basics.py`.

**Interfaces:** Produces `normalize_usage(raw)`, `add_usage(target, source)`, `empty_usage()`, `resolve_timezone(name)`, `local_day(timestamp_ms, tz)`, `median(values)`.

- [x] 写失败测试，验证总量不叠加缓存与推理、非法用量返回 `None`、UTC 时间在 `Asia/Shanghai` 归入次日。
- [x] 运行 `python -B -m unittest tests.test_basics -v`，确认模块缺失导致失败。
- [x] 实现纯函数并保证 `normalize_usage` 只接受非负整数、缓存不超过输入、推理不超过输出。
- [x] 写入官方市场与便携清单，stdio 命令使用 `python -B ${PLUGIN_ROOT}/server/mcp_entry.py`，`PYTHONUTF8=1`。
- [x] 执行 `git init -b codex/initial-plugin`，运行基础测试至通过。

### Task 2: 流式解析新格式请求与估算计时

**Files:** Create `server/codex_usage/parser.py`, `tests/fixtures.py`, `tests/test_parser.py`.

**Interfaces:** Produces `analyze_file(path) -> dict`。结果包含 `session_meta`、`requests`、`legacy_requests`、`checkpoints`、`turn_meta`、`warnings`、`malformed_lines`。请求字段为 `thread_id`、`response_id`、`turn_id`、`model`、`timestamp`、`timestamp_ms`、`usage`、`ttft_ms`、`generation_ms`、`speed_tps`。

- [x] 写合成日志测试，覆盖 `task_started`、`Reasoning`、`AgentMessage`、`token_usage_record` 和 `task_complete`。
- [x] 断言首请求 TTFT 等于生成开始减轮次开始，后续请求边界包含上一响应和工具完成时间。
- [x] 断言速度包含工具参数生成时间、排除工具执行，少于 100 ms 时返回 `None`。
- [x] 断言未完整末行只增加 `malformed_lines`，空白行和无关事件被忽略，响应正文不会进入结果。
- [x] 运行测试确认失败，再实现按行 `json.loads` 和白名单字段提取。
- [x] 运行解析测试与基础测试至通过。

### Task 3: 旧格式快照差分与跨文件缓存

**Files:** Create `server/codex_usage/repository.py`, `tests/test_repository.py`.

**Interfaces:** Produces `UsageRepository(codex_home, cache_dir=None, timezone=None)`、`refresh() -> dict`、`get_thread_index()`。刷新结果包含所有文件分析和合并警告。

- [x] 写失败测试，验证首个累计快照只建立基线、第二次快照计入增量、累计回退不产生负用量。
- [x] 验证同一 `thread_id + response_id` 的分叉副本只保留一次，冲突用量进入 `conflicts` 并标记部分数据。
- [x] 验证活动与归档目录都被发现，SQLite 不存在时仍可返回日志会话。
- [x] 验证缓存包含版本、大小和 `st_mtime_ns`，文件增长后重新解析，损坏 JSON 缓存自动回退。
- [x] 实现按哈希分文件缓存与原子替换，缓存目录默认 `%LOCALAPPDATA%/codex-usage-panel/cache`。
- [x] 只读打开最高版本 `state_*.sqlite`，只查询 `id`、`rollout_path`、`title`、`cwd`、`model`、`updated_at_ms`、`archived` 和父子关系。
- [x] 运行仓库测试至通过。

### Task 4: 会话聚合与每日总览

**Files:** Create `server/codex_usage/service.py`, `tests/test_service.py`.

**Interfaces:** Produces `UsageService(repository)`、`list_sessions(limit=30)`、`get_session_usage(thread_id=None, include_children=False)`、`get_daily_usage(days=14)`。

- [x] 写跨日测试，UTC `2026-12-15T16:30:00Z` 必须归入本地 `2026-12-16`。
- [x] 写新格式与旧格式并存测试，断言同线程不重复叠加，并正确计算历史未归属量。
- [x] 写会话测试，断言主 TTFT 使用最近已完成轮次官方值，主速度使用最近有效请求，覆盖率只按可估算请求计算。
- [x] 写每日测试，断言补零、14 天默认值、1 到 365 天边界、缓存命中率和中位数。
- [x] 实现全局响应去重、线程累计补差、轮次表、每日聚合和可序列化字典输出。
- [x] 运行服务测试至通过。

### Task 5: 只读 CLI 与真实数据冒烟检查

**Files:** Create `server/usage_cli.py`, `tests/test_cli.py`.

**Interfaces:** `python -B server/usage_cli.py sessions|session|daily`，支持 `--codex-home`、`--cache-dir`、`--timezone`、`--thread-id`、`--days`、`--pretty`。

- [x] 写子进程测试，用临时 `CODEX_HOME` 调用三个子命令并解析 JSON。
- [x] 验证无效天数、未知线程和非 JSON 输入不会写入任何会话文件。
- [x] 实现参数解析、`json.dump` 和非零退出码，错误输出到 stderr。
- [x] 运行 CLI 测试，再以临时缓存目录对本机真实数据执行 `daily --days 2` 和 `sessions --limit 3`。
- [x] 检查缓存文件不含合成或真实消息正文，记录真实扫描耗时和 `partial` 原因。

### Task 6: stdio MCP 服务与协议集成

**Files:** Create `server/codex_usage/mcp_server.py`, `server/mcp_entry.py`, `tests/test_mcp_server.py`.

**Interfaces:** `McpServer(service, html_dir).handle_message(message) -> dict|None`，`serve_stdio()` 只把协议写入 stdout，诊断写入 stderr。

- [x] 写失败测试，通过子进程发送逐行 JSON-RPC，依次验证 `initialize`、`ping`、`tools/list`、`resources/list`、`resources/read` 和 `tools/call`。
- [x] 断言 `open_session_panel` 有 `thread` 入口，`open_daily_overview` 有 `global` 入口，资源 MIME 为 `text/html;profile=mcp-app`。
- [x] 断言未知方法、无效参数和缺少 UI 构建文件返回结构化错误，堆栈不进入 stdout。
- [x] 实现协议版本协商、三个数据工具、两个 UI 工具和 `structuredContent`。
- [x] UI HTML 将构建 JS/CSS 内联，并将 `</script` 转义，HTML 顶部设置 `data-view`。
- [x] 运行协议集成测试至通过。

### Task 7: 官方 MCP Apps 前端

**Files:** Create `ui/package.json`, `ui/package-lock.json`, `ui/scripts/build.mjs`, `ui/src/app.js`, `ui/src/styles.css`, `ui/dist/app.js`, `ui/dist/styles.css`.

**Interfaces:** `App` 连接宿主后调用 `list_sessions`、`get_session_usage` 与 `get_daily_usage`。`data-view="session"` 渲染会话，`data-view="daily"` 渲染总览。

- [x] 创建固定依赖的 `package.json`，运行 `npm ci` 和 `npm run build` 验证零依赖缺失。
- [x] 实现会话选择、默认最近会话、刷新、错误与空状态，不自动声称当前聊天。
- [x] 实现 TTFT、tok/s、会话总量、输出量四张指标卡，并显示来源、中位数和覆盖率。
- [x] 实现每日柱状图、今日与区间合计、逐日表和缓存占比。
- [x] 实现深浅主题、窄屏布局、等宽数字和完整标题提示。
- [x] 用 Node 冒烟脚本检查构建产物包含 `tools/call`、两个视图和错误状态，无外部 CDN。
- [x] 重新运行 MCP 资源测试，确认 HTML 可读取且脚本已内联。

### Task 8: 文档与最终验证

**Files:** Create `skills/usage/SKILL.md`, `scripts/check.py`, `README.md`, `AGENTS.md`.

**Interfaces:** `python -B scripts/check.py --quick` 运行全部单元测试、CLI 测试、协议测试、清单 JSON 解析和 UI 产物存在性检查。

- [x] 写插件技能，要求无会话 ID 时先列会话并明确选择，不得编造当前会话或速度。
- [x] 写 README，包含本地安装、卸载、刷新、CLI、时区、隐私、缓存清理和当前会话限制。
- [x] 写 AGENTS.md，保留只读、不自动安装、不触碰 ZCode、日常快速检查等约束。
- [x] 运行 `python -B scripts/check.py --quick`，修复所有根因。
- [x] 运行 `codex plugin marketplace add <项目根>` 的只读替代检查 `codex plugin marketplace list`，不实际注册或安装。
- [x] 用 `git status --short` 确认仅新项目有变更，并核对原 ZCode 仓库仍干净。
- [x] 最终报告区分已实现、已自动验证、待用户手动桌面内验收，明确官方入口渲染尚未实机验证。
