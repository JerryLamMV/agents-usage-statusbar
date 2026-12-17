# agents-usage-statusbar

独立的 Codex 桌面版本地用量插件。只读解析本机 Codex 日志，在右侧面板查看当前会话、在全局页查看每日汇总，并在 Windows 输入框下方显示实时悬浮条。展示 Token 构成、TTFT 与估算生成速度，不依赖 Codex++。

![Codex 会话用量面板](docs/screenshots/session-panel.png)

> 界面截图使用示例数据渲染，仅作样式示意，不代表真实聊天内容。

## 功能

### 会话面板

- 在会话右侧「+」中添加「Codex 会话用量」；全局导航中可打开「Codex 每日总览」。
- 显示最近完成轮次的 TTFT（优先官方值）、最近有效请求的估算 `tok/s`、会话累计 Token、缓存输入、输出 Token、推理输出，以及最近 20 轮明细。
- 会话标签显示 `≈71.2 tok/s · TTFT 1.23s` 这类摘要。速度来自最近有效请求，TTFT 来自最近完成轮次，两者可能不是同一请求；`≈` 表示估算，`--` 表示暂无可靠样本。
- 面板可见时每 3 秒检查一次，隐藏时每 15 秒检查一次；关闭标签页停止轮询。
- 默认跟随当前聊天，也可从下拉列表固定查看历史会话或切回「跟随当前聊天」。

### 每日总览

- 支持 7 / 14 / 30 / 90 天区间，统计今日与区间输入、输出和总 Token。
- 提供每日 Token 趋势柱状图、逐日明细，以及区间 TTFT 与估算速度的中位数和样本数。
- 汇总活动、归档及可识别子线程的请求，按本地时区归日。

![每日总览](docs/screenshots/daily-overview.png)

### Windows 悬浮条

悬浮条位于 Codex 输入框下方靠右，背景透明、无边框、鼠标可穿透；输入框不可见、位置不唯一或 Codex 最小化时自动隐藏。

- 每约 300 ms 检查当前聊天，显示本轮计时、会话累计、今日累计、估算速度和 TTFT。
- 左侧显示本轮状态与计时（等待 / 输出 / 本轮）；两处累计按 M / B 显示，宽度不足时自动隐藏。
- 速度和 TTFT 按下表着色，带 `≈` 表示估算：

| 颜色 | TTFT（秒） | 估算速度（t/s） |
| --- | --- | --- |
| 绿 | ≤ 4 | ≥ 80 |
| 蓝 | > 4 且 ≤ 8 | ≥ 70 且 < 80 |
| 橙 | > 8 且 ≤ 16 | ≥ 50 且 < 70 |
| 红 | > 16 | < 50 |

![Windows 悬浮条](docs/screenshots/overlay-strip.png)

在仓库根目录用 PowerShell 启动或关闭：

```powershell
.\plugins\agents-usage-statusbar\overlay\overlay.ps1
.\plugins\agents-usage-statusbar\overlay\overlay.ps1 -Stop
```

生成可分发的 `overlay/dist/` 目录后，可直接运行其中的 `AgentsUsageStatusbar.exe`，`--stop` 关闭。`overlay/dist/` 可单独分发，也可与插件放在同一个压缩包内：

```powershell
.\plugins\agents-usage-statusbar\overlay\build.ps1
.\plugins\agents-usage-statusbar\overlay\dist\AgentsUsageStatusbar.exe --enable-startup
.\plugins\agents-usage-statusbar\overlay\dist\AgentsUsageStatusbar.exe --disable-startup
```

`--enable-startup` 将当前 EXE 写入当前用户登录启动项，无需管理员权限；`--stop` 只关闭当前悬浮条，不取消开机自启；移动分发目录后需在新位置重新启用。实时累计与流式估算需要 PATH 中的 Python 3.11+，没有 Python 时仍可显示聊天标题中的指标后缀。

### 聊天标题与左侧会话列表（默认关闭）

右侧面板和悬浮条可独立使用。默认不向聊天名称追加指标；如需显示：

1. 在「设置 → Hooks」中审核并信任 `agents-usage-statusbar@agents-usage-statusbar-local` 的 **Stop** 钩子（CLI 使用 `/hooks`）。
2. 在目标聊天中说「开启这条聊天的标题指标」，或运行：

```powershell
$hook = '.\plugins\agents-usage-statusbar\server\title_hook.py'
py -B $hook enable $env:CODEX_THREAD_ID
py -B $hook status $env:CODEX_THREAD_ID
py -B $hook disable $env:CODEX_THREAD_ID
```

开启后每轮正常完成时更新标题末尾的指标，保留手动命名；速度取本轮有效请求中位数，TTFT 优先使用官方值。旧版已写入的后缀可在对应聊天中说「关闭这条聊天的标题指标并移除后缀」。钩子通过 Codex 官方 App Server 接口修改保存的会话名称，不直接写入日志或数据库。

## 环境要求

- Python 3.11+，以及支持本地 stdio MCP 插件、MCP Apps 和 OpenAI MCP Extensions 的 Codex 桌面版。
- Windows 悬浮条及开机自启仅支持 Windows。
- 仅构建 UI 时需要 Node.js 20+ 与 npm。运行时直接使用已构建的 `ui/dist`，不访问 CDN。

## 安装

在仓库根目录执行（以下命令会修改当前用户的 Codex 插件配置）：

```powershell
codex plugin marketplace add .
codex plugin add agents-usage-statusbar@agents-usage-statusbar-local
```

<details>
<summary>卸载旧标识（如曾安装）</summary>

```powershell
codex plugin remove codex-usage-panel@codex-usage-panel-local
codex plugin marketplace remove codex-usage-panel-local
codex plugin remove codex-usage-statusbar@codex-usage-statusbar-local
codex plugin marketplace remove codex-usage-statusbar-local
```

</details>

若曾安装旧标识，请先按需卸载旧插件与旧市场，再执行上述安装命令。安装后可从全局导航打开「Codex 每日总览」，从会话右侧「+」打开「Codex 会话用量」，或直接让对话调用 `open_daily_overview` 与 `open_session_panel`。

卸载：

```powershell
codex plugin remove agents-usage-statusbar@agents-usage-statusbar-local
codex plugin marketplace remove agents-usage-statusbar-local
```

## 直接使用 CLI

```powershell
$cli = '.\plugins\agents-usage-statusbar\server\usage_cli.py'
python -B $cli sessions --limit 10 --timezone Asia/Shanghai --pretty
python -B $cli session --timezone Asia/Shanghai --pretty
python -B $cli daily --days 14 --timezone Asia/Shanghai --pretty
```

常用选项：`--codex-home`（默认 `CODEX_HOME` 或 `~/.codex`）、`--cache-dir`、`--timezone`；`session --thread-id '<ID>'` 查看指定会话；`--include-children` 包含子线程；`daily --days` 支持 1–365。

## 统计口径与隐私

- **Token**：`total_tokens = input_tokens + output_tokens`。缓存输入已包含在输入中，推理输出通常已包含在输出中，不重复叠加。新格式按 `thread_id + response_id` 去重；旧格式累计快照取正向差分，首个快照仅作基线。每日只统计能归属日期的增量，历史未归属部分不计入某一天。
- **TTFT**：优先 `task_complete.time_to_first_token_ms`（`turn_official`）；缺失时使用首个可见生成片段估算（`request_estimate`）。
- **生成速度**：`输出 Token × 1000 / 生成持续毫秒`，为日志估算值，不是模型服务端精确速率。区间包含 `Reasoning` 与 `AgentMessage`，排除已知工具执行和模型等待；不足 100 ms 或缺少片段时不显示。
- **数据访问**：仅只读解析 `sessions` / `archived_sessions` 下的 `rollout-*.jsonl` 与最高版本 `state_*.sqlite`（`mode=ro`）。缓存默认位于 `%LOCALAPPDATA%\codex-usage-panel\cache`，不保存聊天正文、首条用户消息、推理内容、命令参数、工具输出或凭据。

清理缓存：

```powershell
Remove-Item -LiteralPath "$env:LOCALAPPDATA\codex-usage-panel\cache" -Recurse
```

## 开发与验证

在仓库根目录运行：

```powershell
python -B scripts/check.py --quick
```

检查脚本覆盖单元测试、CLI/MCP 协议测试、UI 构建和清单校验。修改 `ui/src/` 后重建并核对 `ui/dist/`：

```powershell
Set-Location plugins\agents-usage-statusbar\ui
npm ci
npm run build
```

使用内置静态示例数据预览浅色、深色和窄屏布局：

```powershell
Set-Location plugins\agents-usage-statusbar\ui
python -B -m http.server 8765 --bind 127.0.0.1
```

打开 `http://127.0.0.1:8765/dev/preview.html?view=session` 或 `?view=daily&theme=dark`。设计文档与实施计划位于 `docs/superpowers/`。

## 故障处理

- MCP 启动报 `program not found`：确认桌面环境可运行 `py -B --version`，必要时将 `mcp.json` 的 `command` 改为 Python 绝对路径后重新安装。
- 已有聊天未加载新工具或入口：新建一个本地聊天，或保存工作后重启 Codex。
- 面板显示部分数据或 `--`：检查返回的 `warnings`；常见原因包括旧历史无法归日、累计回退、损坏日志行或缺少可靠计时样本，Token 统计不受影响。
- 会话选择器一直固定：选择「跟随当前聊天」，或显式传入 `thread_id`；缓存异常可删除缓存目录后刷新。

## 参考

- [Codex Hooks](https://developers.openai.com/codex/hooks/)
- [Codex App Server](https://developers.openai.com/codex/app-server/)
- [插件打包](https://developers.openai.com/plugins/build/plugins)
- [MCP Apps UI](https://developers.openai.com/plugins/build/chatgpt-ui)
- [OpenAI MCP Extensions](https://developers.openai.com/plugins/build/extensions)
- [OpenAI MCP Extensions 规范](https://github.com/openai/mcp-extensions/blob/main/docs/spec.md)
