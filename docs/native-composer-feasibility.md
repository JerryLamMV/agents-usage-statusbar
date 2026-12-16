# 普通聊天输入框下方常驻指标的可行性

评估日期为 2026-12-16。目标环境为 Windows Store 版 OpenAI.Codex 26.1212.2500.0，插件为 Codex Usage Panel 0.1.2。

## 结论

当前公开的插件 API 无法在普通聊天输入框下方嵌入常驻自定义状态条。该位置由桌面宿主控制。现有统计服务可以复用，仍需宿主提供渲染位置和当前对话标识。没有验证过非官方客户端改造能否在本机稳定工作。

## 判断依据

- [OpenAI MCP Extensions 入口规范](https://github.com/openai/mcp-extensions/blob/main/docs/spec.md#mcp-app-entrypoints)将 global 指向全局导航，将 thread 指向对话内的内容标签页。[输入框扩展](https://developers.openai.com/plugins/build/extensions)提供提及和上下文等能力。全屏插件可以获知浮动输入框占用的区域，用于避让控件。
- 只读检查本机桌面版资源发现宿主存在 ComposerFooter 组件。当前入口解析器接受 deepLink、global、thread、settings、file，未发现输入框底部入口。组件名属于内部实现，版本更新可能改变。
- [配置参考](https://developers.openai.com/codex/config-reference)将 tui.status_line 限定在终端界面。[CLI 的 /statusline](https://developers.openai.com/codex/cli/slash-commands)不能配置桌面输入框。

## 真正嵌入所需条件

1. 宿主在普通聊天输入框下方预留一行空间，随输入框换行、窗口缩放和会话切换重新布局。关闭插件面板后该行仍需存在。没有公开接口时，需评估桌面宿主自身的改动，涉及商店包签名、更新兼容和回滚。
2. 宿主传递当前窗口的 thread_id，切换时清空旧值并丢弃迟到的响应。最近更新的会话可能是后台任务。无法识别时应显示 --。
3. 会话查询复用 get_session_usage(thread_id)。最近已完成轮次的官方 TTFT 来自 task_complete.time_to_first_token_ms。请求完成并取得输出 Token 数后才可计算该请求的估算 tok/s。若要求生成过程中持续更新，还需测试流式事件的时间与增量数据。
4. 验收需同时打开两个会话，在后台会话持续生成时切换前台，确认数值不串线。再检查新会话无样本、长输入、缩放、关闭面板和重启。

## 独立的数据质量问题

截图里的 30 天总览显示区间中位数。用同一批日志对比缓存与临时目录全新解析，12 月 15 日共 2,869 个请求，速度样本从 0 恢复到 2,343。旧版解析器缓存需要失效重建。此次只评估嵌入可行性，未升级已安装插件或清理现有缓存。
