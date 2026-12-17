---
name: usage
description: 查询本机 Codex 的会话 Token、每日消耗、TTFT 与估算生成速度。用户询问用量、消耗、tok/s、首 Token 延迟或开关聊天主标题和左侧会话列表的指标时使用。
---

# 查询 Codex 用量

只使用本插件的结构化工具回答用量问题。不要读取聊天正文来补充统计，不要估算费用或额度。

## 会话查询

1. 用户给出线程 ID 时，直接调用 `get_session_usage`，传入 `thread_id`。
2. 用户没有给出线程 ID 时，先调用 `list_sessions`。说明返回的是最近会话，不得把最近修改的会话称为当前聊天。
3. 用户明确接受最近会话，或运行环境已提供当前线程上下文时，可调用 `get_session_usage` 不传 `thread_id`。
4. 需要子线程累计时才设置 `include_children=true`，并在回答中说明包含子线程。

## 每日查询

调用 `get_daily_usage`，默认 `days=14`。日期范围是 1 到 365 天。回答时说明使用本地日期和响应中的 `timezone`。

## 指标解释

- `total_tokens` 是输入加输出，缓存输入和推理输出不再重复叠加。
- `metrics.ttft_ms` 优先来自最近完成轮次的官方 `time_to_first_token_ms`。`ttft_source` 必须与来源一起解释。
- `tokens_per_second` 是根据日志中可见生成区间计算的估算速度，不是服务端精确速率。需要同时给出样本覆盖率或说明覆盖不足。
- 数值为 `null` 时写“暂无可靠样本”，不要填零。
- `partial=true` 时必须提示数据不完整。
- `unassigned_tokens` 或 `history_unassigned_tokens` 大于零时，说明部分累计历史无法归属到具体日期。

## 展示

用户需要面板时，调用 `open_session_panel` 或 `open_daily_overview`。不支持 UI 的客户端仍可通过同一结果中的结构化数据回答。

## 聊天主标题与左侧会话列表的指标

聊天主标题与左侧会话列表共用保存的聊天名称。标题指标默认关闭，不批量改名。仅在用户明确要求开启、关闭或查询开关时，使用本技能目录下的 `../../server/title_hook.py`，按操作运行 `py -B <脚本路径> enable|disable|status <当前聊天 UUID>`。从运行环境的 CODEX_THREAD_ID 获取当前 ID，缺少可靠 ID 时不要猜测。`status` 仅反映当前聊天偏好。

开启时提醒用户在「设置 → Hooks」审核本插件的 `Stop` 钩子。只有该聊天已开启且钩子受信任时，后台才会在每轮正常完成后更新名称后缀。速度取本轮有效请求的估算中位数，TTFT 优先使用本轮官方值。

关闭后，除非用户要求保留，使用桌面 list_threads 精确匹配当前 ID，仅删除标题末尾符合 ` · (≈数字或--) tok/s · TTFT (可带≈的数字加ms或s，或--)` 的插件后缀，保留其余文字。仅当原名非空且确有后缀时，才使用 set_thread_title 更新该聊天。无法核对时告知用户需手动移除后缀。
