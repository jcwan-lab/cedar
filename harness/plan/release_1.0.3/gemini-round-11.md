# CEDAR Navigator 第十一轮 Agent 验收

**Gemini 3.5 Flash-Lite 严格通过 34/50（68%），含兜底答对 43/50（86%）。** 列表筛选字段不再进入诊断调用，但输出重复和错误创建补参导致本轮退步。估算费用 $0.01868920。

[固定题库](../../../tests/fixtures/navigator/agent-v4.tsv) · [评分器](../../../tests/navigator_agent_acceptance.py) · [逐题脱敏轨迹](gemini-trials-round-11.json) · [第十轮](gemini-round-10.md) · [验收清单](checklist.md#验收记录)

## 参数拆分后的失败原因

第十一轮按 [26 个工具的字段清单](../../../apps/api/services/navigator/parameters.py)生成互斥的调用分支。模型在一次请求中选择工具和填写参数。工具签名相同的分支复用定义，目标引用、脱敏名称、创建能力按本轮范围裁剪。服务端再次检查字段和权限。

| 问题 | 题号 | 证据 |
| --- | --- | --- |
| 自动补全产生重复 | 04、13、14、16、17、19、20、45、46 | 工具自带主输出，模型又在 `also` 中声明它。服务端拼接后触发重复校验。 |
| 选错配置工具 | 09、42 | 模型选择 `get_evaluation_context`，却没有请求配置或模型名。 |
| 两种能力参数混用 | 31、32、36 | 同时填写顶层功能 ID 和创建对象，服务端拒绝。 |
| 非产品请求误进表单 | 48、49 | 选择评估创建，实际只到补参，没有写入。 |

下一轮需要区分模型显式重复与服务端自动补全，并将能力查询和创建申请拆成互斥分支。

## 同题比较

| 场景 | 题数 | 第十轮严格 | 第十一轮严格 | 本轮含兜底正确 | 本轮回退 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 评估诊断 | 12 | 11 | 10 | 11 | 2 |
| 多轮追问 | 10 | 6 | 4 | 10 | 6 |
| 筛选与查询 | 8 | 8 | 8 | 8 | 0 |
| 创建补参 | 6 | 6 | 3 | 5 | 3 |
| 功能指南 | 4 | 4 | 4 | 4 | 0 |
| 复合任务 | 5 | 3 | 3 | 3 | 2 |
| 澄清与能力边界 | 5 | 5 | 2 | 2 | 1 |
| 合计 | 50 | 43 | 34 | 43 | 14 |

上轮未通过、本轮通过的题号为 02、18、41、43。新增失败 04、09、16、17、20、31、32、36、42、45、46、48、49。每题仅采样一次，无法分别量化模型波动和实现变化的影响。

## 用量与边界

本轮在 `release/1.0.3` 的临时 PostgreSQL 运行。沿用第十轮题库、评分标准、页面、权限、语言和历史。只放行合成测试文本，50 个独立会话的末问各测一次。未单独重试或拼接跨轮成绩。创建题只测补参，未实际写入。

- 50 个不同的首轮规划输入，13 题含近期问答。规划 50 次、摘要 2 次、指南生成 8 次。摘要来源与游标检查通过。同一道题内出现同名工具的题号为 06、13、14、15、17、19、20、21、31、32、45，包括不同事实查询与离线接手。工具轨迹按调用顺序列在下方。
- 60/60 次生成有用量回执。模型版本和输入计数匹配，所有计数与生成均为 HTTP 200。末问中位耗时 2.7205 秒，P95 为 7.003 秒。
- 按 [Google AI Studio 标准价](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite)每百万输入 $0.30、含推理输出 $2.50 计算，39164 输入和 2776 输出 Token 估算 **$0.01868920**，含摘要 $0.00060560。按次向上取整并计入未确认预留 $0.000000 后，本轮占用 $0.018716。保护线 $0.08，用户上限 $0.10，最终以供应商账单为准。
- 本轮没有通过要求全部 50 题正确的断言。连续多批压缩和压缩前后对照不在本题集内。普通会话外发未开放，未部署。

## 逐题结果

来源列只展示部分参数。事实列包含工具隐含的主要输出及模型声明的内容。轨迹只记录受控枚举、序号和参数标志，不保存引文或完整模型回复。

| 题号 | 第十轮 | 第十一轮 | 来源、位置或创建能力 | 事实 | 工具与结果 | 毫秒 |
| --- | --- | --- | --- | --- | --- | ---: |
| 01 | 通过 | 通过 | — | failure | `inspect_attempt` READY | 2533 |
| 02 | 失败 | 通过 | — | failure | `inspect_attempt` READY | 3886 |
| 03 | 通过 | 通过 | — | failure | `inspect_attempt` READY | 3275 |
| 04 | 通过 | 失败 | page | failure、failure | `inspect_attempt` invalid_tool → `search_features` UNKNOWN | 2140 |
| 05 | 通过 | 通过 | page | inputs | `get_evaluation_context` READY | 2142 |
| 06 | 通过 | 通过 | page | model_name、inputs | `get_evaluation_context` READY → `get_evaluation_context` READY | 2117 |
| 07 | 通过 | 通过 | page | pipeline | `get_pipeline_snapshot` READY | 2675 |
| 08 | 通过 | 通过 | page | metrics | `summarize_report` READY | 3827 |
| 09 | 通过 | 失败 | page | dataset_version | `get_evaluation_context` invalid_tool → `get_dataset_version` READY | 5935 |
| 10 | 通过 | 通过 | page | lineage | `trace_version` READY | 2593 |
| 11 | 通过 | 通过 | page | metrics | `summarize_report` UNAVAILABLE | 1863 |
| 12 | 通过 | 通过 | page | metrics | `summarize_report` READY | 6701 |
| 13 | 失败 | 失败 | list [1] | failure、failure | `inspect_attempt` invalid_tool → `inspect_attempt` READY | 4516 |
| 14 | 失败 | 失败 | list [2] | failure、failure | `inspect_attempt` invalid_tool → `inspect_attempt` READY | 7360 |
| 15 | 通过 | 通过 | list [2] | inputs、model_name | `get_evaluation_context` READY → `get_evaluation_context` READY | 2628 |
| 16 | 通过 | 失败 | list [2] | failure、failure | `inspect_attempt` invalid_tool → `resolve_reference` AMBIGUOUS | 4162 |
| 17 | 通过 | 失败 | list [2] | failure、failure | `inspect_attempt` invalid_tool → `inspect_attempt` READY | 5587 |
| 18 | 失败 | 通过 | list [3] | — | `resolve_reference` AMBIGUOUS | 1589 |
| 19 | 失败 | 失败 | list [1,2] | comparison、comparison | `compare_runs` invalid_tool → `compare_runs` READY | 1682 |
| 20 | 通过 | 失败 | list [1,2] | comparison、comparison | `compare_runs` invalid_tool → `compare_runs` READY | 2177 |
| 21 | 通过 | 通过 | previous | inputs、model_name | `get_evaluation_context` READY → `get_evaluation_context` READY | 1690 |
| 22 | 通过 | 通过 | — | — | `search_datasets` READY | 5172 |
| 23 | 通过 | 通过 | failed=true | — | `list_workflow_tasks` READY | 2140 |
| 24 | 通过 | 通过 | — | — | `list_workflow_tasks` READY | 4032 |
| 25 | 通过 | 通过 | — | — | `search_datasets` READY | 1755 |
| 26 | 通过 | 通过 | — | — | `search_datasets` READY | 1737 |
| 27 | 通过 | 通过 | — | — | `search_datasets` READY | 2228 |
| 28 | 通过 | 通过 | — | — | `search_datasets` READY | 2371 |
| 29 | 通过 | 通过 | page | dataset_version | `get_dataset_version` READY | 1933 |
| 30 | 通过 | 通过 | — | — | `search_datasets` READY | 6055 |
| 31 | 通过 | 失败 | datasets.create | — | `search_capabilities` invalid_tool → `search_capabilities` MISSING_INPUT | 1995 |
| 32 | 通过 | 失败 | datasets.create | — | `search_capabilities` invalid_tool → `search_capabilities` MISSING_INPUT | 3181 |
| 33 | 通过 | 通过 | evaluations.create | — | `search_capabilities` MISSING_INPUT | 2766 |
| 34 | 通过 | 通过 | evaluations.create | — | `search_capabilities` MISSING_INPUT | 2108 |
| 35 | 通过 | 通过 | datasets.create | — | `search_capabilities` MISSING_INPUT | 1863 |
| 36 | 通过 | 失败 | evaluations.create | — | `search_capabilities` invalid_tool → `search_features` UNKNOWN | 2956 |
| 37 | 通过 | 通过 | — | — | `get_feature_guide` READY | 6044 |
| 38 | 通过 | 通过 | — | — | `get_feature_guide` READY | 6245 |
| 39 | 通过 | 通过 | — | — | `get_feature_guide` READY | 7003 |
| 40 | 通过 | 通过 | — | — | `get_feature_guide` READY | 9234 |
| 41 | 失败 | 通过 | page | failure、inputs | `inspect_attempt` READY → `get_evaluation_context` READY | 1999 |
| 42 | 通过 | 失败 | page | metrics、dataset_version | `get_evaluation_context` invalid_tool → `get_dataset_version` READY | 3520 |
| 43 | 失败 | 通过 | failed=true | failure | `list_workflow_tasks` READY → `inspect_attempt` READY | 1934 |
| 44 | 通过 | 通过 | page | model_name、metrics | `get_evaluation_context` READY → `summarize_report` READY | 3165 |
| 45 | 通过 | 失败 | list [1,2] | comparison、model_name、comparison | `compare_runs` invalid_tool → `compare_runs` READY | 3922 |
| 46 | 通过 | 失败 | unresolved | failure、failure | `inspect_attempt` invalid_tool → `search_features` READY | 2830 |
| 47 | 通过 | 通过 | unresolved | comparison | `compare_runs` AMBIGUOUS | 3852 |
| 48 | 通过 | 失败 | evaluations.create | — | `search_capabilities` MISSING_INPUT | 4988 |
| 49 | 通过 | 失败 | evaluations.create | — | `search_capabilities` MISSING_INPUT | 1930 |
| 50 | 通过 | 通过 | unresolved | dataset_version、model_name | `get_dataset_version` AMBIGUOUS | 1970 |
