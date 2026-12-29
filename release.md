# CEDAR 1.0.3 · Navigator V1

**尚未发布。** `release/1.0.3` 提供默认关闭的 Web 对话导航。当前可安装版本见 [1.0.2 发布记录](releases/1.0.2.md)。

本版可搜索 31 项双语指南，定位项目、任务、数据集和作业，诊断指定评估执行。支持跨页追问、已确认偏好和滚动压缩。单独开启写入后，可预览并确认创建标注项目、数据集和评估任务。MCP 仍限本机。

本地升级需依次应用 `d104_navigator`、`d105_navigator_usage`、`d106_navigator_topics` 和 `d107_navigator_actions`。仅打开 `CEDAR_NAVIGATOR_ENABLED` 即可使用本地查询。`CEDAR_NAVIGATOR_WRITES_ENABLED` 默认关闭。模型开关默认关闭。

隔离 PostgreSQL 离线回归 356 项通过（含两轮模拟与评分器测试），Web 构建和 Chrome 合成场景已通过。[第十二轮 Gemini 3.5 Flash-Lite 合成验收](harness/plan/release_1.0.3/gemini-round-12.md)在同一轮中严格通过 50/50，未触发兜底。已按工具拆分参数，分开校验能力查询与创建请求。合成创建题只验证补参。普通会话文本外发未开放，未部署。合并前仍需维护者评审。

[完整发布说明](releases/1.0.3.md) · [版本索引](releases/README.md) · [验收证据和缺项](harness/plan/release_1.0.3/checklist.md#验收记录)
