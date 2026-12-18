# agents-usage-statusbar

在 Codex 桌面版查看 Token 用量、首 Token 延迟（TTFT）和估算生成速度。插件以只读方式访问本机日志和线程索引，缓存不保存聊天正文。

## 快速开始

需要 Python 3.11+ 和支持本地 MCP 插件、MCP Apps 及 OpenAI MCP Extensions 的 Codex 桌面版。在仓库根目录运行以下命令安装插件。

```powershell
codex plugin marketplace add .
codex plugin add agents-usage-statusbar@agents-usage-statusbar-local
```

## 会话侧边栏

点击聊天右侧的「+」→「Codex 会话用量」，查看当前会话的用量和最近 20 轮明细。要看跨会话的用量趋势，从全局导航打开「[Codex 每日总览](docs/screenshots/daily-overview.png)」。

<img src="docs/screenshots/session-sidebar.png" width="500" alt="会话侧边栏显示 TTFT、估算生成速度、会话消耗和输出 Token">

## Windows 悬浮栏

双击 [overlay/dist](plugins/agents-usage-statusbar/overlay/dist/) 下的 `AgentsUsageStatusbar.exe`，即可在输入框下方查看本轮计时、会话用量和今日用量。请保留同目录下的 `server` 文件夹。

![输入框下方的 Windows 悬浮栏，显示计时、用量、估算速度和 TTFT](docs/screenshots/overlay-strip.png)

截图均使用示例数据。自动启动、标题指标、CLI、卸载和常见问题见[使用指南](docs/usage.md)。
