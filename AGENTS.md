# agents-usage-statusbar 开发指南

agents-usage-statusbar 是独立的 Codex 桌面本地插件，通过 CLI、会话侧栏、全局每日总览和 Windows 悬浮条展示 Token 用量、首 Token 延迟（TTFT）和估算生成速度。

## 操作与隐私边界

- 运行时只读访问 Codex 会话日志与线程索引。未经用户明确要求，不安装或卸载插件，不修改 Codex 配置或安装文件，不重启宿主，不操作运行中的 Codex 窗口。
- 不修改相邻的 `zcode-token-usage-statusbar` 项目，不依赖 Codex++，不开启 CDP 或本地调试端口。
- 不提交、不推送、不触发或等待远端 CI，除非用户明确要求。多会话并行时先创建独立 worktree，不覆盖他人改动。
- 缓存与协议输出不得包含聊天正文、首条用户消息、推理内容、命令参数、工具输出或凭据。
- 只用 `mode=ro` 打开最高版本的 `state_*.sqlite`，按字段白名单读取线程元数据。索引不可用时仍能从日志生成统计。

## 按改动定位代码

插件根目录为 `plugins/agents-usage-statusbar/`。市场清单 `.agents/plugins/marketplace.json`、`README.md`、`scripts/` 和 `tests/` 位于仓库根目录。

| 改动 | 入口与联动检查 |
| --- | --- |
| 插件加载 | 核对市场条目的插件名和路径与 `plugin.json` 及其所在目录一致。`mcp.json` 使用 `py -B` 启动 `${PLUGIN_ROOT}/server/mcp_entry.py`。 |
| 日志解析 | 在 `server/codex_usage/` 下，`parser.py` 逐行解析日志，`usage.py` 校验用量，`repository.py` 负责缓存和去重。若 `analyze_file()` 的持久化结构或计时口径改变，递增 `CACHE_VERSION` 并验证旧缓存失效后会重新解析日志。 |
| CLI 与 MCP | `server/usage_cli.py` 与 `server/codex_usage/mcp_server.py` 复用 `service.py` 的 `UsageService`。MCP 标准输出只写逐行 JSON-RPC。改工具参数或 `structuredContent` 时，核对 `skills/usage/SKILL.md`、UI 调用、协议测试和 `README.md`。 |
| 面板 | `open_session_panel` 对应 `thread`，`open_daily_overview` 对应 `global`。`ui/src/` 下的 `app.js` 对接宿主，`monitor.js` 管理选择和轮询，`view.js` 与 `styles.css` 负责渲染和主题。 |
| 聊天主标题与左侧会话列表 | 标题指标默认关闭。`hooks/hooks.json` 注册异步 Stop。`server/title_hook.py` 核对主线程 UUID、单会话启用标记、活动日志路径和最新完成轮次。`server/codex_usage/title.py` 通过本机 `codex app-server --stdio` 保留已保存的原名，只更新末尾的指标后缀。无法核实时跳过。 |

## 统计与会话选择

- 每日统计按配置时区归日，包含活动与归档日志。缓存和推理 Token 不得重复计算。
- `total_tokens = input_tokens + output_tokens`。每个线程优先用 `token_usage_record.usage`，按 `(thread_id, response_id)` 去重。用量冲突时排除该响应并标记 `partial`。仅缺少新格式记录时才用旧快照的正向差分，首个快照只作基线。
- 会话累计逐线程取请求合计与最新累计快照的较大值，再汇总所选线程。快照多出的历史用量单列，不分摊到任何一天。
- 速度必须标注为估算。TTFT 区分官方轮次值与请求估算。缺数据返回 `null` 或显示 `--`。
- 轮次 TTFT 优先用 `task_complete.time_to_first_token_ms`（`turn_official`），缺失时用首请求估算（`request_estimate`）。会话标签速度取最近有效请求，聊天主标题取本轮有效请求的中位数，每日总览按请求计算区间中位数。
- 显式 `thread_id` 优先于宿主 `_meta.threadId`。日志和索引中都找不到宿主指定的线程时返回 `waiting`，不能切到其他聊天。两个 ID 都缺失时，面板固定首次从环境变量或最近根会话取得的 ID 并标明来源。切换会话后丢弃旧响应，关闭面板时停止轮询。

## 开发与验证

- Python 数据层与 MCP 服务只使用标准库。Node.js 和 npm 只用于构建 UI，运行时分发已构建的 `ui/dist`。
- 使用 Python 3.11+、Node.js 20+ 和 npm。测试需要 Python 能解析 `Asia/Shanghai` 时区。用 `tests/fixtures.py` 生成合成日志，在临时目录隔离索引和缓存。标题测试模拟 App Server，避免改动真实聊天。
- 日常运行 `python -B scripts/check.py --quick`。失败时先修根因，不通过跳过测试或降低断言来通过。
- 在仓库根目录运行检查。`--quick` 会在测试前后检查清单和产物，UI 测试会在插件的 `ui/` 下执行 `npm ci` 和 `npm run build`。若缺少构建产物，先在该目录依次运行这两条命令。修改 `ui/src/` 后核对 `ui/dist/app.js` 与 `ui/dist/styles.css`，不手改产物或引入运行时 CDN。
- 单独验证时，从仓库根目录运行 `python -B -m unittest -v tests.test_repository tests.test_service` 检查缓存与统计，或运行 `node --test tests/monitor.test.mjs` 检查面板轮询。
- 官方入口在当前 Codex 桌面版本中的实际渲染必须单独实机验收，不能用协议测试或浏览器预览代替。
