# CEDAR Navigator 第七轮 Agent 验收

**Gemini 3.5 Flash-Lite 通过 45/50（90%），比第六轮少 2 题。** 全部末问先进入在线规划。49 题从未进入本地快捷路由，1 题在模型计划无效后回退，回退未答对。成本估算 $0.01374380。尚未达到全通过门槛，保持默认关闭。

[同一题库](../../../tests/fixtures/navigator/agent-v4.tsv) · [评分器](../../../tests/navigator_agent_acceptance.py) · [逐题脱敏轨迹](gemini-trials-round-7.json) · [第六轮](gemini-round-6.md) · [验收清单](checklist.md#验收记录)

## 在线规划发生了什么变化

在评估页说「帮我创建一个标注项目」时，服务端提供当前页、授权功能和可用工具。由模型选择 `search_capabilities` 和 `projects.create`。服务端验证该操作后才展示补参入口。实际创建仍需表单预览和用户确认。这个跨页例子使用[离线替身](../../../tests/test_navigator_agent.py)单独验证，不在 50 题分母中。

- [Chat](../../../apps/api/services/navigator/chat.py) 在解释用户问题前确定在线或离线路径。在线没有本地初答，跳过目录别名命中、记忆关键词匹配和问题正则路由。因此本轮不再比较本地初答正确率。
- [Planner](../../../apps/api/services/navigator/agent.py) 提供操作、事实类型、查询条件及列表位置。服务端验证授权范围、执行引用和参数。模型明确返回澄清或能力未知时保留该结果。
- 测试在离线入口记录末问是否经过兜底，并在发出首次规划生成请求时核对获准的问题。回退、未生成、工具协议失败均不能计为严格通过。审计从实际第一步开始，不再排除第一个工具。表单、选项和翻页沿用服务端绑定的参数。

## 同题比较

| 场景 | 题数 | 第六轮通过 | 第七轮通过 | 本轮回退 |
| --- | ---: | ---: | ---: | ---: |
| 评估诊断 | 12 | 12 | 11 | 0 |
| 多轮追问 | 10 | 10 | 9 | 0 |
| 筛选与查询 | 8 | 8 | 7 | 0 |
| 创建补参 | 6 | 5 | 6 | 0 |
| 功能指南 | 4 | 3 | 4 | 0 |
| 复合任务 | 5 | 4 | 3 | 1 |
| 澄清与能力边界 | 5 | 5 | 5 | 0 |
| 合计 | 50 | 47 | 45 | 1 |

第六轮未通过的 31、39、45 本轮全部通过。新增五题失败。单次跑分无法区分随机波动、模型输入变化与移除本地初答各自的影响。

| 题号 | 期望 | 实际证据 |
| --- | --- | --- |
| 09 | 当前评估引用的数据集版本 | 选择 `get_evaluation_context`，缺少数据集版本 |
| 16 | 当前页面和列表第二项冲突时请求选择 | 返回第二项缺少预测的诊断，未提供澄清选项 |
| 27 | 按原合成名称查找数据集，返回空列表 | 执行了带名称的搜索，未满足原名精确绑定及空结果的联合检查 |
| 43 | 分别解释两次失败 | 包含 `inspect_attempt` 的计划被判为 `invalid_tool`，离线兜底执行了对比，没有给出两个原因 |
| 44 | 同时给出模型名和 WER | 只查询评估配置，返回了模型名，缺少 WER |

第 27 题在外发前用占位符替换合成名称。没有记录原始模型参数，无法推断第 27 题具体返回的关键词或第 43 题违反的子条件。没有查询误入创建表单。创建题只核对补参阶段，未发起实际写入。

## 用量与验收边界

2026-12-29 在 `release/1.0.3` 本地隔离 PostgreSQL 运行。沿用上轮题库、业务评分函数、合成业务对象、权限、页面和界面语言。每题独立会话，前置历史仅在本地构造，末问各测一次，失败未重跑。只放行合成问题与合成历史，普通会话文本外发未开放。

- 50 个不同规划输入，13 题带近期完整问答。22、30 各调用一次摘要，纠正来源和游标检查通过。未验证真实模型的多批连续压缩。
- 60 次计数、60 次生成均为 HTTP 200。生成含 50 次规划、2 次摘要、8 次指南调用。回执版本一致，计数与实际输入一致。单题重复调用同名工具 0 次。
- 末问耗时中位数 2.367 秒，P95 为 6.147 秒。第六轮对应 2.164 秒和 7.699 秒。
- 按 [Google AI Studio 标准价](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite)每百万输入 $0.30、含推理输出 $2.50 计算，29,296 输入和 1,982 输出 Token 共 $0.01374380。两次摘要共 $0.00066310，已计入总额。逐次向上取整的台账为 $0.013771，无待确认项。内部保护线 $0.08，用户上限 $0.10，实际以供应商账单为准。

## 后续本地验证

真实运行启动后，进一步拆分离线诊断与结构化执行接口。为数据集版本查询补充工具说明，要求覆盖页面引用时分别给出列表出处和序号原句，限制脱敏搜索参数只能选择获准占位符。上述调整未追加真实调用，不能据此更改分数。

本地复跑使用以下命令，预期全部通过，不调用 Gemini。

```sh
NAVIGATOR_AGENT_ROUND7=offline NAVIGATOR_SYNTHETIC_GEMINI=offline ./dev/test.sh tests/test_navigator*.py tests/navigator_gemini_acceptance.py tests/navigator_agent_acceptance.py tests/navigator_agent_rubric.py
```

## 逐题记录

| 题号 | 第六轮 | 第七轮 | 实际工具及状态（含回退） | 毫秒 |
| --- | --- | --- | --- | ---: |
| 01 | 通过 | 通过 | `inspect_attempt` READY | 2631 |
| 02 | 通过 | 通过 | `inspect_attempt` READY | 1764 |
| 03 | 通过 | 通过 | `inspect_attempt` READY | 2015 |
| 04 | 通过 | 通过 | `inspect_attempt` READY | 5290 |
| 05 | 通过 | 通过 | `get_evaluation_context` READY | 6147 |
| 06 | 通过 | 通过 | `get_evaluation_context` READY | 2490 |
| 07 | 通过 | 通过 | `get_pipeline_snapshot` READY | 2963 |
| 08 | 通过 | 通过 | `summarize_report` READY | 3259 |
| 09 | 通过 | 失败 | `get_evaluation_context` READY | 1856 |
| 10 | 通过 | 通过 | `trace_version` READY | 3467 |
| 11 | 通过 | 通过 | `summarize_report` READY | 2057 |
| 12 | 通过 | 通过 | `summarize_report` READY | 2381 |
| 13 | 通过 | 通过 | `inspect_attempt` READY | 3114 |
| 14 | 通过 | 通过 | `inspect_attempt` READY | 3369 |
| 15 | 通过 | 通过 | `get_evaluation_context` READY | 2633 |
| 16 | 通过 | 失败 | `inspect_attempt` READY | 1884 |
| 17 | 通过 | 通过 | `inspect_attempt` READY | 1816 |
| 18 | 通过 | 通过 | `inspect_attempt` AMBIGUOUS | 1461 |
| 19 | 通过 | 通过 | `compare_runs` READY | 1354 |
| 20 | 通过 | 通过 | `compare_runs` READY | 1874 |
| 21 | 通过 | 通过 | `get_evaluation_context` READY | 1789 |
| 22 | 通过 | 通过 | `search_datasets` READY | 4817 |
| 23 | 通过 | 通过 | `list_workflow_tasks` READY | 1738 |
| 24 | 通过 | 通过 | `list_workflow_tasks` READY | 2612 |
| 25 | 通过 | 通过 | `search_datasets` READY | 3218 |
| 26 | 通过 | 通过 | `search_datasets` READY | 1676 |
| 27 | 通过 | 失败 | `search_datasets` READY | 1355 |
| 28 | 通过 | 通过 | `search_datasets` READY | 1875 |
| 29 | 通过 | 通过 | `get_dataset_version` READY | 1750 |
| 30 | 通过 | 通过 | `search_datasets` READY | 3257 |
| 31 | 失败 | 通过 | `search_capabilities` MISSING_INPUT | 2696 |
| 32 | 通过 | 通过 | `search_capabilities` MISSING_INPUT | 1376 |
| 33 | 通过 | 通过 | `search_capabilities` MISSING_INPUT | 1717 |
| 34 | 通过 | 通过 | `search_capabilities` MISSING_INPUT | 1718 |
| 35 | 通过 | 通过 | `search_capabilities` MISSING_INPUT | 1898 |
| 36 | 通过 | 通过 | `search_capabilities` MISSING_INPUT | 1700 |
| 37 | 通过 | 通过 | `get_feature_guide` READY | 5496 |
| 38 | 通过 | 通过 | `get_feature_guide` READY | 8606 |
| 39 | 失败 | 通过 | `get_feature_guide` READY | 4171 |
| 40 | 通过 | 通过 | `get_feature_guide` READY | 8915 |
| 41 | 通过 | 通过 | `inspect_attempt` READY → `get_evaluation_context` READY | 1597 |
| 42 | 通过 | 通过 | `summarize_report` READY → `get_dataset_version` READY | 4682 |
| 43 | 通过 | 失败 | `inspect_attempt` invalid_tool → `compare_runs` READY | 2352 |
| 44 | 通过 | 失败 | `get_evaluation_context` READY | 4041 |
| 45 | 失败 | 通过 | `compare_runs` READY → `get_evaluation_context` READY | 2181 |
| 46 | 通过 | 通过 | `inspect_attempt` AMBIGUOUS | 2080 |
| 47 | 通过 | 通过 | `compare_runs` AMBIGUOUS | 1785 |
| 48 | 通过 | 通过 | `search_capabilities` UNKNOWN | 2383 |
| 49 | 通过 | 通过 | `search_capabilities` UNKNOWN | 4464 |
| 50 | 通过 | 通过 | `get_dataset_version` AMBIGUOUS | 2689 |
