# agents-usage-statusbar

独立的 Codex 桌面版本地插件，提供官方 MCP 工具、会话侧栏面板和全局每日总览。项目只读解析 Codex 日志，展示会话 Token、每日 Token、TTFT 与估算生成速度，不依赖 Codex++。

## 当前交付状态

- 已实现 Python 标准库数据层、只读 CLI、stdio MCP 服务、官方 `thread` 与 `global` UI 入口。
- 已实现会话面板、每日总览、浅色与深色主题、窄屏布局和开发预览。
- 已用合成日志测试和本机真实日志只读扫描验证数据层。
- 「Codex 会话用量」标签页自动显示估算速度和首 Token 延迟。每日总览仍显示区间中位数。

## 功能

### 会话面板

- 最近完成轮次的 TTFT，优先使用 Codex 官方值。
- 最近有效请求的估算 `tok/s`，同时显示中位数和样本覆盖率。
- 会话累计 Token、输出 Token、缓存输入和推理输出。
- 最近有效请求与最近 20 轮明细。
- 通过右侧「+」打开「Codex 会话用量」。会话标签例如 `≈71.2 tok/s · TTFT 1.23s`。速度来自最近有效请求，TTFT 来自最近完成轮次，两项可能属于不同请求。`≈` 表示估算，`--` 表示暂无可靠样本。
- 页面可见时每 3 秒检查一次，隐藏时每 15 秒检查一次，恢复可见时立即检查。关闭标签页停止轮询。宿主可暂停或卸载后台页面，折叠时无法保证持续运行。日志在请求完成后才提供生成速度所需的计数。
- 默认使用工具请求的 `_meta.threadId`。从下拉列表选择历史会话可固定查看，选「跟随当前聊天」可恢复自动选择。显式传入的会话 ID 优先。首次缺少宿主 ID 时，面板固定环境指定或最近的会话，并显示来源。手动刷新可重新加载会话列表。
- 自动检查会比较日志文件元数据。没有变化时沿用上次结果，失败时提示并退避重试。

### 聊天主标题与左侧会话列表（默认关闭）

这两处共用保存的聊天名称。默认不向名称追加 `tok/s` 和 `TTFT`。右侧用量面板和 Windows 悬浮条可独立使用。旧版已写入的后缀会保留，可以手动编辑聊天名称删除，或在对应聊天中说“关闭这条聊天的标题指标并移除后缀”。

如需显示指标，在「设置 → Hooks」中审核并信任 `agents-usage-statusbar@agents-usage-statusbar-local` 的 **Stop** 钩子（CLI 使用 `/hooks`）。升级后脚本有变化时需要重新审核。仅信任钩子不会开启任何聊天的指标。

在目标聊天中说“开启这条聊天的标题指标”，或在仓库根目录运行下方对应的命令。

- 开启后，每轮正常完成时更新该聊天的名称，例如 `项目排查 · ≈43.97 tok/s · TTFT 1.23s`。
- 速度取本轮有效请求的估算速度中位数，可能与右侧标签的最近有效请求不同。TTFT 优先使用本轮官方值，估算带 `≈`，缺值显示 `--`。
- 仅更新标题末尾的指标，保留手动命名。每轮结束刷新一次，生成过程中不逐字刷新。中断的轮次、子线程和没有已保存名称的聊天会跳过。
- `status` 只检查当前聊天的偏好，钩子的信任状态以 Codex 设置为准。`disable` 只停止后续更新。

```powershell
$hook = '.\plugins\agents-usage-statusbar\server\title_hook.py'
# 按需选择一条命令
py -B $hook status $env:CODEX_THREAD_ID   # 查询
py -B $hook enable $env:CODEX_THREAD_ID   # 开启
py -B $hook disable $env:CODEX_THREAD_ID  # 关闭
```

开启时会创建 `%LOCALAPPDATA%\codex-usage-panel\title\<UUID>.enabled`，关闭时删除。没有启用标记的聊天保持关闭。旧版 `.disabled` 标记优先，显式开启时会清除它。可在 Hooks 设置中禁用此插件的 Stop 钩子以全局停用。

钩子通过本机 `codex app-server --stdio` 的 `thread/read` 和 `thread/name/set` 操作标题。需要可用的 Codex CLI，优先使用桌面提供的 `CODEX_APP_RUNTIME_CLI_PATH`，其次使用 PATH。后台最多等待 5 秒让本轮完成记录写入日志。记录缺失、会话 ID 或日志路径不匹配、该轮已过期、名称没变化或本机接口不可用时不改名。钩子不向聊天注入指令。

### 输入框下方靠右的悬浮条（Windows）

在仓库根目录用 PowerShell 启动。悬浮条在后台独立运行，重复启动只保留一个实例。

```powershell
.\plugins\agents-usage-statusbar\overlay\overlay.ps1
```

关闭悬浮条时运行以下命令。

```powershell
.\plugins\agents-usage-statusbar\overlay\overlay.ps1 -Stop
```

需要分发时，在仓库根目录运行 `.\plugins\agents-usage-statusbar\overlay\build.ps1`。生成的 `plugins/agents-usage-statusbar/overlay/dist/` 是分发包：把整个目录压缩给用户，运行 `AgentsUsageStatusbar.exe` 启动，运行 `AgentsUsageStatusbar.exe --stop` 关闭。用量读取需要用户安装 Python 3.11+；没有 Python 时仍可显示聊天标题中的指标后缀。

把当前分发包注册为登录后自动启动，无需管理员权限。

```powershell
.\plugins\agents-usage-statusbar\overlay\dist\AgentsUsageStatusbar.exe --enable-startup
```

取消自动启动使用 `AgentsUsageStatusbar.exe --disable-startup`。`--stop` 只关闭当前进程，不取消登录启动。移动分发包后需要在新位置重新执行启用命令。

悬浮条使用 Windows 自带的 Windows PowerShell 5.1、.NET Framework 和 UI Automation。指标紧贴商店版 Codex 输入框下边缘，右侧留出 8px，背景透明、无边框，鼠标可穿透。高度为 16px，字号为 12px，随 Windows 显示缩放调整。

悬浮条只在输入框下方显示。下方空间不足、输入框不可见或位置不唯一、Codex 最小化时自动隐藏，空间恢复后自动显示。切到另一块屏幕上的应用时，只要指标区域仍然可见，悬浮条就会继续显示。宿主升级后控件标识可能变化。

悬浮条约每 300 毫秒检查一次当前聊天。左侧计时从本轮开始累计，完成后保留最终耗时，直到下一轮开始重新计时。优先使用完成记录的 `duration_ms`，缺少该字段时按日志起止时间计算。无法确认耗时时显示 `本轮 --`。中间两项显示累计 Token 数，每约 2 秒在后台检查一次日志变化，用量记录写入后更新。累计数为输入与输出之和，缓存与推理 Token 不重复计入。

- **会话** 统计当前聊天的全部轮次，不含子线程。请求合计与该线程最新累计快照取较大值。无法唯一识别聊天时显示 `--`。
- **今日** 按配置时区汇总当天所有活动和归档会话的请求，含子线程，午夜重新计数。快照中无法归日的历史用量只计入会话累计。

会话和今日累计均保留两位小数，以 M（百万）显示，实际用量达到 1000M 时切换为 B（十亿）。零用量显示 `0.00M`，有消耗但不足 0.01M 时显示 `<0.01M`。宽度不足时隐藏两项累计，保留计时、速度和 TTFT。计时及速度按以下状态更新。

悬浮条使用纯白文字（`#FFFFFF`），速度和 TTFT 的数值分别按下表着色。

- **等待**。日志已记录本轮开始，首个生成片段尚未写入。缺值显示 `--`。
- **输出**。检测到当前助手回复的段落、标题或列表连续增长时，按新增字符数和经过时间估算每秒生成的 Token 数（t/s）。用本会话最近最多 8 条有计数的助手消息校准字符与 Token 的比例，无样本时暂按每 Token 两个字符计算。
- **本轮**。输出暂停约一秒，或当前内容无法用字符增量计量时，显示本轮最近一次有效请求的估算速度。工具运行期间计时继续。TTFT 在首个可用生成片段写入后显示请求估算值。
- **完成**。显示本轮有效请求的估算速度中位数和官方 TTFT。缺少官方值时沿用首请求估算。速度前有 `≈`，TTFT 仅在使用估算值时带 `≈`。两项分别按下表着色。

双屏实机验证时，保持 Codex 输入框可见，在另一屏的终端运行 `powershell.exe -NoProfile -File .\tests\check_overlay.ps1`。脚本核对常驻窗口的置顶状态、透明背景和屏幕上的白色文字，不保存截图。

实时读取器由悬浮条通过 `py.exe` 或 `python.exe` 启动，按当前页面标题的 SHA-256 摘要在只读线程索引中查找唯一会话，再增量读取其日志。新聊天尚未命名、标题重名或读取器不可用时，速度和 TTFT 回退到当前标题的指标后缀，缺少后缀时显示 `--`。今日累计可在无法识别当前聊天时独立更新。

| 颜色 | TTFT（秒） | 估算速度（t/s） |
| --- | --- | --- |
| 绿 | ≤ 4 | ≥ 80 |
| 蓝 | > 4 且 ≤ 8 | ≥ 70 且 < 80 |
| 橙 | > 8 且 ≤ 16 | ≥ 50 且 < 70 |
| 红 | > 16 | < 50 |

### 每日总览

- 最近 7、14、30 或 90 天切换。
- 今日与所选区间的输入、输出和总 Token。
- 每日趋势柱状图与逐日明细。
- 每日 TTFT 中位数、估算速度中位数和样本数。
- 活动、归档及可识别子线程的请求统计。

## 目录

```text
agents-usage-statusbar/
├── .agents/plugins/marketplace.json
├── plugins/agents-usage-statusbar/
│   ├── plugin.json
│   ├── mcp.json
│   ├── hooks/hooks.json
│   ├── overlay/
│   │   ├── overlay.ps1
│   │   ├── LiveUsage.cs
│   │   └── UsageStrip.cs
│   ├── server/
│   │   ├── codex_usage/
│   │   ├── live_usage.py
│   │   ├── title_hook.py
│   │   ├── usage_cli.py
│   │   └── mcp_entry.py
│   ├── skills/usage/SKILL.md
│   └── ui/
│       ├── src/
│       ├── dist/
│       └── dev/
├── scripts/check.py
├── tests/
└── docs/superpowers/
```

## 环境要求

- Python 3.11 或更高版本。Windows 插件默认使用 `py` 启动器，终端示例使用 `python`。系统本地时区只需标准库，显式指定 IANA 时区名时需要该解释器能读取对应时区数据库。
- Codex 桌面版需要支持本地 stdio MCP 插件、MCP Apps 和 OpenAI MCP Extensions。
- 只有构建 UI 时需要 Node.js 20+ 和 npm。插件运行时直接使用已构建的 `ui/dist`，不访问 CDN。

## 本地安装

以下命令会修改当前用户的 Codex 插件配置，请仅在你准备实际安装时执行。

插件标识已更新。若之前安装过旧版，只执行与原安装标识对应的卸载命令，再按新标识安装：

```powershell
# 原标识 codex-usage-panel
codex plugin remove codex-usage-panel@codex-usage-panel-local
codex plugin marketplace remove codex-usage-panel-local

# 上一版标识 codex-usage-statusbar
codex plugin remove codex-usage-statusbar@codex-usage-statusbar-local
codex plugin marketplace remove codex-usage-statusbar-local
```

```powershell
codex plugin marketplace add 'D:\Project\OpenSource\codex-usage-panel'
codex plugin add agents-usage-statusbar@agents-usage-statusbar-local
```

安装后可从两个入口打开面板。

- 在全局导航中查找“Codex 每日总览”，或尝试[全局入口深链接](codex://plugins/agents-usage-statusbar@agents-usage-statusbar-local/app/open_daily_overview)。
- 在会话右侧添加内容标签页时查找“Codex 会话用量”。
- 支持 MCP Apps 的对话也可以请求使用插件调用 `open_daily_overview` 或 `open_session_panel`。

如果已有聊天没加载新工具，可先新建一个本地聊天再检查。若仍没有入口，保存工作后完全退出并重新打开 Codex。使用 `codex plugin list -m agents-usage-statusbar-local --json` 检查版本、安装和启用状态。

### 卸载

```powershell
codex plugin remove agents-usage-statusbar@agents-usage-statusbar-local
codex plugin marketplace remove agents-usage-statusbar-local
```

## 直接使用 CLI

以下命令只读访问日志。结构化缓存默认写入 `%LOCALAPPDATA%\codex-usage-panel\cache`。

```powershell
$cli = 'D:\Project\OpenSource\codex-usage-panel\plugins\agents-usage-statusbar\server\usage_cli.py'

python -B $cli sessions --limit 10 --timezone Asia/Shanghai --pretty
python -B $cli session --timezone Asia/Shanghai --pretty
python -B $cli daily --days 14 --timezone Asia/Shanghai --pretty
```

也支持以下选项。

- `--codex-home` 指定 Codex 数据目录，默认 `CODEX_HOME` 或 `~/.codex`。
- `--cache-dir` 指定结构化缓存目录。
- `session --thread-id '会话ID'` 可指定上面 `sessions` 结果中的 `thread_id`。
- `session --include-children` 包含可识别的子线程。每个线程单独核对累计快照后，再对各线程求和。
- `daily --days` 接受 1 到 365。

## 统计口径

### Token

`total_tokens = input_tokens + output_tokens`。

缓存输入已经包含在输入中，推理输出通常已经包含在输出中，二者只用于拆分展示，不再叠加到总量。新格式按 `thread_id + response_id` 对请求增量去重。旧格式从连续累计快照求正向差分，首个快照作为基线，避免把继承历史错误计入当天。

会话累计取可归属请求总量与最新线程累计快照的较大者。每日总览只计入具有本地日期依据的增量。累计快照多出的部分显示为“历史未归属”，不会虚构日期。

### TTFT

轮次表优先使用 `task_complete.time_to_first_token_ms`，来源标记为 `turn_official`。官方值缺失时，使用首个可见生成片段与请求边界的差值，来源标记为 `request_estimate`。

### 生成速度

生成速度是日志估算值，不是模型服务端返回的精确速率。

```text
速度（tok/s）= 请求输出 Token × 1000 / (响应完成时间戳毫秒值 - 首个可见生成片段开始时间戳毫秒值)
```

生成片段包括 `Reasoning` 和 `AgentMessage`。区间覆盖后续文本和工具参数生成，排除已知工具执行与模型等待。持续时间为负、为零或不足 100 ms 的样本不显示速度。缺少可见生成片段时返回 `null`，界面显示 `--`。

### 日期与会话

- 默认使用系统本地时区，可设置 `CODEX_USAGE_TIMEZONE` 或传入 `--timezone`。
- 扫描 `sessions` 和 `archived_sessions` 下的 `rollout-*.jsonl`。
- 线程标题、工作目录和归档状态来自最高版本 `state_*.sqlite`，连接使用 `mode=ro`。
- SQLite 不可用时仍可解析日志，会话标题退化为短 ID。
- 当工具请求缺少宿主线程 ID 时，服务端可读取 `CODEX_THREAD_ID` 或 `OPENAI_THREAD_ID`，否则默认选择最近更新的根会话并明确标记为“最近会话”。

## 隐私与缓存

统计只读解析本地日志和线程索引。悬浮条通过 Windows UI Automation 统计助手回复的可见文字长度，校准时在内存中计算日志内助手消息的长度。悬浮条和读取器之间仅传递标题摘要、状态、时间和数值，不传递或缓存聊天正文。标题钩子通过 Codex 官方接口更新保存的会话名称，插件不直接写入 Codex 日志或数据库。

结构化缓存不保存聊天正文、首条用户消息、推理内容、命令参数、工具输出、凭据或环境变量值。缓存包含会话标识、标题、工作目录和统计信息，仍应按本地个人数据保护。

清理缓存不会影响 Codex 数据。

```powershell
Remove-Item -LiteralPath "$env:LOCALAPPDATA\codex-usage-panel\cache" -Recurse
```

## 开发与验证

```powershell
Set-Location 'D:\Project\OpenSource\codex-usage-panel'
python -B scripts/check.py --quick
```

检查脚本运行全部单元测试、CLI 子进程测试、MCP 协议测试、UI 构建测试和清单检查。

单独重建 UI。

```powershell
Set-Location 'D:\Project\OpenSource\codex-usage-panel\plugins\agents-usage-statusbar\ui'
npm ci
npm run build
```

开发预览使用静态示例数据，可检查浅色、深色和窄屏布局。

```powershell
Set-Location 'D:\Project\OpenSource\codex-usage-panel\plugins\agents-usage-statusbar\ui'
python -B -m http.server 8765 --bind 127.0.0.1
```

打开 `http://127.0.0.1:8765/dev/preview.html?view=session` 或 `http://127.0.0.1:8765/dev/preview.html?view=daily&theme=dark`。

## 故障处理

- 若 MCP 启动报 `program not found`，请检查桌面环境能否运行 `py -B --version`。开发终端激活的虚拟环境可能不在桌面环境的 PATH 中。必要时将 `mcp.json` 的 `command` 改为可用 Python 解释器的绝对路径，再重新安装插件。
- 面板显示部分数据。查看 `warnings`，常见原因包括旧历史无法归日、累计回退、损坏行或单文件读取失败。
- TTFT 或速度显示 `--`。表示没有可靠计时样本，Token 统计不受影响。
- 若选择器显示已固定，请选择「跟随当前聊天」。若宿主未传当前会话标识，可以从列表中手动选择，或显式传入 `thread_id`。
- 缓存异常。删除缓存目录后刷新，服务端会回退到重新解析。

## 当前版本未提供

费用估算、额度查询、宿主原生嵌入的输入框状态条、远程同步，以及在宿主缺少线程标识时自动识别当前聊天。

## 官方参考

- [Codex Hooks](https://developers.openai.com/codex/hooks/)
- [Codex App Server](https://developers.openai.com/codex/app-server/)

- [插件打包](https://developers.openai.com/plugins/build/plugins)
- [MCP Apps UI](https://developers.openai.com/plugins/build/chatgpt-ui)
- [OpenAI MCP Extensions](https://developers.openai.com/plugins/build/extensions)
- [OpenAI MCP Extensions 规范](https://github.com/openai/mcp-extensions/blob/main/docs/spec.md)
