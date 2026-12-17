# Codex Usage Panel 设计规格

## 目标与范围

新建独立项目 `codex-usage-panel`，为 Windows 上的 Codex 桌面版提供官方本地插件。首版包含会话面板和每日总览，展示 TTFT、生成速度、会话消耗与每日消耗。

项目采用官方仓库式插件市场布局。运行时只读取 Codex 本地会话日志和线程索引，不依赖 Codex++，不注入 Codex，不修改安装文件，不启动调试端口，不重启宿主，不上传数据。

首版不包含费用估算、额度查询、常驻输入框状态条、生命周期 hooks、自动修改会话或自动推断当前聊天。

## 官方插件结构

项目根目录是本地 marketplace，实际插件位于 `plugins/agents-usage-statusbar`。

- `plugin.json` 使用 Agent Plugins 1.0 清单。
- `mcp.json` 注册一个 Python stdio MCP 服务。
- 会话工具使用 `openai/ui` 的 `thread` 入口。
- 每日总览工具使用 `openai/ui` 的 `global` 入口。
- UI 使用 MCP Apps 标准的 `_meta.ui.resourceUri`、`text/html;profile=mcp-app` 和官方 `@modelcontextprotocol/ext-apps` 浏览器桥。
- UI 构建产物随插件提供，运行时不需要 Node.js 或 npm。
- 服务端与数据层只使用 Python 标准库。

## 会话绑定

官方文档只保证入口以空参数打开工具，没有保证传递当前线程 ID。服务端可读取显式 `thread_id`，也检查 `CODEX_THREAD_ID` 或 `OPENAI_THREAD_ID`，但不得把最近修改的文件直接标记为当前聊天。

会话面板首次加载时列出最近会话，默认选择最近更新的根会话，并显示“最近会话”或“已指定会话”。用户可以切换。若传入不存在的线程 ID，返回明确错误和可选会话列表。

## 数据来源与隐私

读取 `$CODEX_HOME/sessions` 与 `$CODEX_HOME/archived_sessions` 下的 `rollout-*.jsonl`。`CODEX_HOME` 未设置时使用 `~/.codex`。

线程标题、归档状态和工作目录从版本号最高的 `state_*.sqlite` 获取，连接字符串必须包含 `mode=ro`。日志分析不依赖 SQLite 也可运行，但会话标题会退化为短 ID。

只保留时间戳、线程与轮次标识、模型、工作目录、标题、结构化用量和计时字段。缓存不得包含聊天正文、首条用户消息、推理内容、命令参数、工具输出、凭据或环境变量值。日志解析只提取白名单字段。

## Token 统计口径

- `input_tokens` 包含缓存输入，`cached_input_tokens` 是其中的子集。
- `output_tokens` 包含推理输出，`reasoning_output_tokens` 通常是其中的子集。
- `total_tokens = input_tokens + output_tokens`，不得再叠加缓存或推理 Token。
- 新格式以 `thread_id + response_id` 去重，使用 `token_usage_record.usage` 的请求增量。
- `turn_token_usage` 与 `thread_token_usage` 是累计快照，只用于历史补差和一致性检查，不逐条累加。
- 旧格式从连续 `token_count.info.total_token_usage` 快照求正向差分。首个快照作为基线，不把继承历史错误计入当天。
- 同一线程存在新格式记录时，旧格式差分不再叠加，避免重复计数。
- 会话累计取“可归属请求总量”与“最新线程累计快照”的较大者，并单列历史未归属 Token。每日视图只使用带本地日期的增量，历史未归属部分会触发 `partial`。
- 重复响应用量一致时合并计时。用量冲突时排除冲突记录并标记 `partial`。
- 分叉文件中的同一响应只计一次。缓存损坏、末行未写完和单文件读取失败均不得导致整个面板失败。

## 本地日期

所有日期按配置时区归日，默认使用系统本地时区。CLI 可传 `--timezone`，服务端可读取 `CODEX_USAGE_TIMEZONE`。响应包含时区名称或偏移。

每日总览默认最近 14 天，允许 1 到 365 天。没有数据的日期补零。统计包含活动与归档会话，也包含可识别的子线程请求。

## TTFT 与生成速度

每个轮次保留官方 `task_complete.time_to_first_token_ms`。面板主 TTFT 显示最近已完成轮次的官方值，缺失时显示首请求估算值并注明来源。

每个模型请求还保存估算计时。生成片段指 `Reasoning` 和 `AgentMessage`，首个可见生成片段开始时间作为首 Token 代理。请求边界取上一响应完成时间、已知工具完成时间和轮次开始时间的最大值。

生成速度使用请求 `output_tokens / (响应完成时间 - 首个生成片段开始时间)`。该区间包含后续推理、文本和工具参数生成，不包含工具执行和模型等待。持续时间为零、负数或不足 100 ms 的样本不显示速度。缺少生成片段时显示 `--`。

面板主速度显示最近一个有效请求的估算值，同时显示中位数和有效样本覆盖率。所有速度字段都带 `estimated=true`，不得描述为服务端精确速率。

## 服务接口

`UsageRepository` 负责文件发现、只读解析、磁盘缓存和刷新。缓存键包含缓存格式版本、文件大小和纳秒修改时间。`UsageService` 负责去重、聚合、会话查询和每日聚合。

MCP 暴露以下工具。

- `list_sessions(limit)` 返回最近会话的标识、标题、模型、工作目录、更新时间和归档状态。
- `get_session_usage(thread_id?)` 返回会话累计、最近请求、轮次表、TTFT、速度和覆盖信息。
- `get_daily_usage(days?)` 返回逐日用量、合计、趋势、TTFT 中位数和速度中位数。
- `open_session_panel` 返回无 UI 也可读的会话摘要，并声明会话侧栏 UI。
- `open_daily_overview` 返回无 UI 也可读的每日摘要，并声明全局 UI。

UI 刷新通过标准 `tools/call` 完成。数据工具返回 `structuredContent` 和简短文本摘要。服务端支持 MCP `initialize`、`ping`、`tools/list`、`tools/call`、`resources/list` 和 `resources/read`。

## 界面

会话面板包含会话选择、更新时间、四张指标卡、用量拆分、最近请求和轮次表。每日总览包含天数选择、今日与所选区间合计、每日柱状图、逐日明细和缓存占比。

界面适配浅色与深色主题，使用宿主提供的主题变量。大数字使用等宽数字，长标题截断并可查看完整文本。加载、空数据、部分数据、缓存错误和协议错误都有可见状态。所有金额无关指标使用整数 Token 与合理单位，不展示虚构费用。

## 错误与边界

- 参数错误返回 MCP 错误或 `isError=true`，消息不得包含本地敏感路径以外的堆栈。
- 单文件 malformed 行计数并标记部分数据，末尾未完整 JSON 行在文件继续增长后重新解析。
- 缓存写入采用临时文件替换，缓存读取失败时回退到重新解析。
- 大日志按行流式解析，不一次性读取整个文件。
- 没有可用日志时返回空统计和 `partial=false`，并明确文件数。
- 实际协议兼容性需要在本机 Codex 手动安装后验证。未验证前不得声称已完成桌面内渲染验收。

## 测试与验收

使用 `unittest` 和合成 JSONL，覆盖新格式去重、旧格式差分、首快照基线、跨本地日期、归档、冲突、分叉复制、损坏缓存、未完整末行、TTFT、生成速度和覆盖率。

MCP 集成测试通过子进程完成初始化、工具列表、资源读取、数据工具调用和 UI 元数据检查。CLI 使用临时 `CODEX_HOME` 输出 JSON，并额外对本机真实数据执行只读冒烟检查。

验收标准如下。

1. 清单和市场文件可被 Codex CLI 解析，无需修改现有 ZCode 仓库或运行目录。
2. 数据层只读且无第三方 Python 依赖。
3. 会话与每日 Token 不重复计算快照、缓存或推理。
4. TTFT 和速度标明来源，缺数据不伪造数值。
5. 每日统计包含归档会话并按本地日期归日。
6. UI 构建可重复，协议测试通过，真实日志扫描无正文进入结构化缓存。
7. README 明确本地安装、刷新、卸载、统计口径和当前会话识别限制。
