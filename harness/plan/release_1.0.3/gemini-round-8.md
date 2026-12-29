# CEDAR Navigator 第八轮 Agent 验收

**Gemini 3.5 Flash-Lite 严格通过 43/50（86%），比第七轮少 2 题。** 复合任务从 3/5 提升到 4/5。4 题回退到本地，其中 2 题答对，计入兜底共答对 45/50，与上轮持平。仍未通过全量验收，模型保持默认关闭。

[同一题库](../../../tests/fixtures/navigator/agent-v4.tsv) · [评分器](../../../tests/navigator_agent_acceptance.py) · [逐题脱敏轨迹](gemini-trials-round-8.json) · [第七轮](gemini-round-7.md) · [验收清单](checklist.md#验收记录)

## 第 44 题如何完成两个查询

用户问「用的什么模型？它的 WER 多少？」。上轮只查了模型名。本轮模型列出 `model_name` 和 `metrics`，服务端依次读取配置和报告，核对两份结果对应同一次执行后合并回复。

- [工具注册表](../../../apps/api/services/navigator/registry.py)为 26 个工具提供英文说明。请求只带当前允许的工具与事实类型。功能 ID 来自授权目录，脱敏检索词必须绑定到本轮占位符。
- [Planner](../../../apps/api/services/navigator/agent.py)枚举所需事实。服务端检查工具权限、参数组合、重复项和剩余调用次数，再逐项核对返回的执行、顺序与可用性。缺失信息须提示用户。
- 完成度校验覆盖模型已声明的事实。它无法发现模型最初漏列的意图，也不能保证每项额外查询都有必要。例如 03 还读取了输入配置，评分器没有因此扣分。

## 同题比较

| 场景 | 题数 | 第七轮严格 | 第八轮严格 | 本轮含兜底正确 | 本轮回退 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 评估诊断 | 12 | 11 | 9 | 11 | 3 |
| 多轮追问 | 10 | 9 | 9 | 9 | 0 |
| 筛选与查询 | 8 | 7 | 7 | 7 | 0 |
| 创建补参 | 6 | 6 | 6 | 6 | 0 |
| 功能指南 | 4 | 4 | 3 | 3 | 1 |
| 复合任务 | 5 | 3 | 4 | 4 | 0 |
| 澄清与能力边界 | 5 | 5 | 5 | 5 | 0 |
| 合计 | 50 | 45 | 43 | 45 | 4 |

上轮未通过的 09、16、27、43、44 本轮均通过。新增失败 7 题。每题仅运行一次，无法单独判断模型波动、服务可用性和参数变化各自的影响。

| 题号 | 观察到的结果 |
| --- | --- |
| 06 | 规划生成没有返回可用回执。离线兜底给出了模型名称，严格验收失败。 |
| 08、12 | 同时请求 WER 和 CER，模型重复声明两次 `metrics`，被参数校验拒绝。08 兜底答对，12 未答对。 |
| 21 | 追问上个任务的配置，模型列出输入与模型名。工具要求澄清，未返回配置。 |
| 23 | 已查询失败列表，又请求解释失败原因。后续澄清覆盖了原列表。 |
| 38 | 冻结数据集指南在规划后的计数阶段失败。兜底找到了功能，缺少操作步骤。 |
| 41 | 模型列出失败原因与输入参数。第一步要求澄清，未给出原因与并发参数。 |

21 和 41 只记录了事实类型和澄清结果，不能据此推断具体是哪一个定位参数有误。创建题只检验补参，未执行实际写入，没有查询误入创建表单。

## 成本与运行边界

2026-12-29 在 `release/1.0.3` 本地隔离 PostgreSQL 运行。题库和业务评分函数与上轮一致。每题独立会话，历史在本地构造，50 个不同末问各测一次，没有重跑失败题。仅放行合成问题与合成历史。

- 50 次规划尝试、2 次摘要、6 次指南生成。57 次生成返回用量，模型版本一致，输入与计数相符。06 缺少生成回执，38 有一次额外的计数请求失败。13 题有近期问答，22 和 30 的摘要来源与游标检查通过。
- 末问中位耗时 3.572 秒，P95 为 12.226 秒。第七轮分别为 2.367 秒和 6.147 秒。
- 按 [Google AI Studio 标准价](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite)每百万输入 $0.30、含推理输出 $2.50，41,729 输入和 2,447 输出 Token 估算 $0.01863620，含摘要 $0.00060560。
- 逐次向上取整后台账 $0.018658，为 06 保留单次上限 $0.020160，合计占用 **$0.038818**。内部保护线 $0.08，用户上限 $0.10。预留并非已扣款，最终以供应商账单为准。

## 实测后仅做离线验证的修正

本轮实测使用单个 `metric` 参数。随后改为在一项 `metrics` 下传入 `metric_keys` 数组。按失败状态筛选时，工具说明区分列表和原因查询。后续诊断需要澄清时保留已有列表、筛选条件和分页信息。[边界测试](../../../tests/test_navigator_coverage.py)覆盖这些数据结构。没有追加真实调用，分数保持原样。

下一次复验应同时关注多指标、列表与单次执行的引用绑定，以及指南路径的计数失败。真实调用需要另行授权。

## 逐题结果

事实列只记录模型声明的受控枚举。工具列含回退路径。工具返回 READY 仅表示该次调用成功，业务评分还会核对最终证据。

| 题号 | 第七轮 | 第八轮 | 模型所列事实 | 工具与结果 | 毫秒 |
| --- | --- | --- | --- | --- | ---: |
| 01 | 通过 | 通过 | failure | `inspect_attempt` READY | 15445 |
| 02 | 通过 | 通过 | failure | `inspect_attempt` READY | 1897 |
| 03 | 通过 | 通过 | failure、inputs | `inspect_attempt` READY → `get_evaluation_context` READY | 2608 |
| 04 | 通过 | 通过 | failure | `inspect_attempt` READY | 2206 |
| 05 | 通过 | 通过 | inputs | `get_evaluation_context` READY | 2264 |
| 06 | 通过 | 失败 | — | `get_evaluation_context` READY | 12226 |
| 07 | 通过 | 通过 | pipeline | `get_pipeline_snapshot` READY | 4497 |
| 08 | 通过 | 失败 | metrics、metrics | `summarize_report` invalid_tool → `summarize_report` READY | 2764 |
| 09 | 失败 | 通过 | dataset_version | `get_dataset_version` READY | 3543 |
| 10 | 通过 | 通过 | lineage | `trace_version` READY | 6980 |
| 11 | 通过 | 通过 | metrics | `summarize_report` UNAVAILABLE | 11634 |
| 12 | 通过 | 失败 | metrics、metrics | `summarize_report` invalid_tool → `search_features` UNKNOWN | 3122 |
| 13 | 通过 | 通过 | failure | `inspect_attempt` READY | 3063 |
| 14 | 通过 | 通过 | failure | `inspect_attempt` READY | 3995 |
| 15 | 通过 | 通过 | inputs | `get_evaluation_context` READY | 12151 |
| 16 | 失败 | 通过 | failure | `inspect_attempt` AMBIGUOUS | 2807 |
| 17 | 通过 | 通过 | failure | `inspect_attempt` READY | 6546 |
| 18 | 通过 | 通过 | failure | `inspect_attempt` AMBIGUOUS | 6814 |
| 19 | 通过 | 通过 | comparison | `compare_runs` READY | 3601 |
| 20 | 通过 | 通过 | comparison | `compare_runs` READY | 5065 |
| 21 | 通过 | 失败 | inputs、model_name | `get_evaluation_context` AMBIGUOUS | 2813 |
| 22 | 通过 | 通过 | — | `search_datasets` READY | 8698 |
| 23 | 通过 | 失败 | failure | `list_workflow_tasks` READY → `inspect_attempt` AMBIGUOUS | 4102 |
| 24 | 通过 | 通过 | — | `list_workflow_tasks` READY | 5106 |
| 25 | 通过 | 通过 | — | `search_datasets` READY | 3349 |
| 26 | 通过 | 通过 | — | `search_datasets` READY | 4512 |
| 27 | 失败 | 通过 | — | `search_datasets` READY | 5066 |
| 28 | 通过 | 通过 | — | `search_datasets` READY | 3237 |
| 29 | 通过 | 通过 | dataset_version | `get_dataset_version` READY | 6050 |
| 30 | 通过 | 通过 | — | `search_datasets` READY | 4678 |
| 31 | 通过 | 通过 | — | `search_capabilities` MISSING_INPUT | 2354 |
| 32 | 通过 | 通过 | — | `search_capabilities` MISSING_INPUT | 2817 |
| 33 | 通过 | 通过 | — | `search_capabilities` MISSING_INPUT | 1265 |
| 34 | 通过 | 通过 | — | `search_capabilities` MISSING_INPUT | 3089 |
| 35 | 通过 | 通过 | — | `search_capabilities` MISSING_INPUT | 4169 |
| 36 | 通过 | 通过 | — | `search_capabilities` MISSING_INPUT | 2430 |
| 37 | 通过 | 通过 | — | `get_feature_guide` READY | 11099 |
| 38 | 通过 | 失败 | — | `search_features` READY | 18882 |
| 39 | 通过 | 通过 | — | `get_feature_guide` READY | 5771 |
| 40 | 通过 | 通过 | — | `get_feature_guide` READY | 5110 |
| 41 | 通过 | 失败 | failure、inputs | `inspect_attempt` AMBIGUOUS | 3143 |
| 42 | 通过 | 通过 | metrics、dataset_version | `summarize_report` READY → `get_dataset_version` READY | 2220 |
| 43 | 失败 | 通过 | failure | `inspect_attempt` READY | 4787 |
| 44 | 失败 | 通过 | model_name、metrics | `get_evaluation_context` READY → `summarize_report` READY | 2508 |
| 45 | 通过 | 通过 | comparison、model_name | `compare_runs` READY → `get_evaluation_context` READY | 1870 |
| 46 | 通过 | 通过 | failure | `inspect_attempt` AMBIGUOUS | 3312 |
| 47 | 通过 | 通过 | comparison | `compare_runs` AMBIGUOUS | 1695 |
| 48 | 通过 | 通过 | — | `search_capabilities` UNKNOWN | 3051 |
| 49 | 通过 | 通过 | — | `search_capabilities` UNKNOWN | 5262 |
| 50 | 通过 | 通过 | dataset_version | `get_dataset_version` AMBIGUOUS | 1700 |
