# CEDAR Navigator 第十轮 Agent 验收

**Gemini 3.5 Flash-Lite 严格通过 43/50（86%），比第九轮少 3 题。含兜底答对 48/50（96%），与上轮持平。** 创建补参全部通过。多轮追问和复合任务仍有失败，7 次回退中有 6 次出现了诊断工具不接受的列表筛选参数。未达到全通过门槛，模型保持默认关闭。

[同一题库](../../../tests/fixtures/navigator/agent-v4.tsv) · [评分器](../../../tests/navigator_agent_acceptance.py) · [逐题脱敏轨迹](gemini-trials-round-10.json) · [第九轮](gemini-round-9.md) · [验收清单](checklist.md#验收记录)

## 列表与创建的变化

用户在数据集版本页说「用这个版本发起评估，我来选模型」。第 34 题上轮返回能力未知。本轮选择 `search_capabilities`，同时提供 `creation.feature_id=evaluations.create` 和当轮原话，服务端返回 `MISSING_INPUT`。6 道创建题都进入正确的补参流程。没有真实写入。

- [参数生成器](../../../apps/api/services/navigator/parameters.py)将受权限约束的创建功能与原文引文放进同一对象。禁止额外字段、混用查询目标和诊断事实。普通功能指南仍使用顶层功能 ID。模型不能通过引文授权写入。
- [执行器](../../../apps/api/services/navigator/agent.py)按 `positions` 顺序绑定执行。第 17 题选择 `[2]`，并给出列表出处和序号原文，成功定位第二条记录。第 20 题选择 `[1,2]` 完成对比。
- [离线回归](../../../tests/test_navigator_agent.py)用反向顺序 `[2,1]` 核对 WER 差值从 +3 变成 -3。伪造引文只触发澄清，合法引文进入补参，两者均未产生写入。这些检查不计入 50 题分母。

## 同题比较

| 场景 | 题数 | 第九轮严格 | 第十轮严格 | 本轮含兜底正确 | 本轮回退 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 评估诊断 | 12 | 12 | 11 | 12 | 1 |
| 多轮追问 | 10 | 8 | 6 | 10 | 4 |
| 筛选与查询 | 8 | 8 | 8 | 8 | 0 |
| 创建补参 | 6 | 5 | 6 | 6 | 0 |
| 功能指南 | 4 | 4 | 4 | 4 | 0 |
| 复合任务 | 5 | 4 | 3 | 3 | 2 |
| 澄清与能力边界 | 5 | 5 | 5 | 5 | 0 |
| 合计 | 50 | 46 | 43 | 48 | 7 |

上轮失败的 17、34 本轮通过，18、43 仍未通过。新增失败 02、13、14、19、41。每题只采样一次，无法证明有序数组本身导致了整体分数变化。

| 题号 | 用户需求 | 轨迹与结果 |
| --- | --- | --- |
| 02、13、18 | 解释当前执行、列表第一项和越界的第三项 | 诊断工具收到列表过滤参数 `failed=true`，校验拒绝。兜底分别给出诊断或澄清。 |
| 14 | 解释列表第二项 | 同时给出 `target=all` 和 `positions=[2]`，且带失败过滤。参数冲突，兜底答对。 |
| 19 | 对比两个执行的 WER | 顺序正确，选择 `compare_runs` 却声明 `metrics`，缺少对应的 `comparison`，兜底答对。 |
| 41 | 同时说明失败原因与并发参数 | 模型已列出 `failure` 与 `inputs`，但多传 `failed=true`。回退后只查配置，遗漏失败原因。 |
| 43 | 分别解释两个失败评估 | 模型选对了 `[1,2]`，但把 `yesterday` 和 `failed` 传给诊断工具。回退后执行了对比，未给出两个原因。 |

## 下一步优先处理哪些参数

[当前 Schema](../../../apps/api/services/navigator/parameters.py)按本轮允许的工具集合提供字段。只要有列表工具，诊断时也可能生成 `failed`。服务端会在执行前拒绝这些组合。第 23 题用同一参数筛选列表则是合法的。

建议把列表筛选和执行诊断拆成互斥的参数结构，并把 `compare_runs` 与 `comparison` 绑定。保留现有权限和参数检查，先用以上失败组合做离线测试。本轮未改动实测后的模型输入或评分标准。

## 用量与运行边界

2026-12-29 在 `release/1.0.3` 的隔离 PostgreSQL 上执行。沿用第九轮题库、业务评分函数、合成对象、权限、页面、语言和历史。每题独立会话，末问各测一次，未重跑失败题。只放行合成问题与历史。创建题覆盖补参，不代表模型完成了写入。

- 50 个不同规划输入，13 题带近期问答。22、30 的摘要来源和游标检查通过。没有验证连续多批压缩及压缩前后对照。
- 60 次计数和 60 次生成均为 HTTP 200，模型版本和输入计数与回执相符。生成包括 50 次规划、2 次摘要、8 次指南调用。02、13、14、19 的同名工具记录为在线参数被拒后本地接手。没有只读请求误入创建。
- 末问耗时中位数 2.166 秒，P95 为 7.547 秒。上轮分别为 3.070 秒和 12.800 秒。
- 按 [Google AI Studio 标准价](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite)每百万输入 $0.30、含推理输出 $2.50 计算，44,175 输入和 2,726 输出 Token 共 **$0.02006750**，其中摘要 $0.00050810。逐次向上取整后占用 $0.020095，无未确认用量。内部保护线 $0.08，用户上限 $0.10，最终以供应商账单为准。
- 离线回归 355 项通过。真实验收未通过全部 50 题的断言。未部署，RZ-2 合并前评审仍待完成。

## 逐题结果

下表只列部分参数。完整脱敏轨迹保留受限枚举、序号数组和参数存在标志，不保存原始引文或完整模型回复。工具列包含离线回退。业务评分检查最终语言、回答内容和对应证据。

| 题号 | 第九轮 | 第十轮 | 来源、位置或创建能力 | 事实 | 工具与结果 | 毫秒 |
| --- | --- | --- | --- | --- | --- | ---: |
| 01 | 通过 | 通过 | page | failure | `inspect_attempt` READY | 1901 |
| 02 | 通过 | 失败 | page failed=true | failure | `inspect_attempt` invalid_tool → `inspect_attempt` READY | 2306 |
| 03 | 通过 | 通过 | page | failure | `inspect_attempt` READY | 1902 |
| 04 | 通过 | 通过 | page | failure | `inspect_attempt` READY | 2223 |
| 05 | 通过 | 通过 | page | inputs | `get_evaluation_context` READY | 2071 |
| 06 | 通过 | 通过 | page | model_name | `get_evaluation_context` READY | 1872 |
| 07 | 通过 | 通过 | page | pipeline | `get_pipeline_snapshot` READY | 4255 |
| 08 | 通过 | 通过 | page | metrics | `summarize_report` READY | 1985 |
| 09 | 通过 | 通过 | page | dataset_version | `get_dataset_version` READY | 3316 |
| 10 | 通过 | 通过 | page | lineage | `trace_version` READY | 2341 |
| 11 | 通过 | 通过 | page | metrics | `summarize_report` UNAVAILABLE | 1965 |
| 12 | 通过 | 通过 | page | metrics | `summarize_report` READY | 3314 |
| 13 | 通过 | 失败 | list [1] failed=true | failure | `inspect_attempt` invalid_tool → `inspect_attempt` READY | 1868 |
| 14 | 通过 | 失败 | all [2] failed=true | failure | `inspect_attempt` invalid_tool → `inspect_attempt` READY | 2259 |
| 15 | 通过 | 通过 | list [2] | inputs | `get_evaluation_context` READY | 1138 |
| 16 | 通过 | 通过 | list [2] | failure | `inspect_attempt` AMBIGUOUS | 2156 |
| 17 | 失败 | 通过 | list [2] | failure | `inspect_attempt` READY | 2386 |
| 18 | 失败 | 失败 | list [3] failed=true | failure | `inspect_attempt` invalid_tool → `resolve_reference` READY | 3381 |
| 19 | 通过 | 失败 | list [1,2] | metrics | `compare_runs` invalid_tool → `compare_runs` READY | 1998 |
| 20 | 通过 | 通过 | list [1,2] | comparison | `compare_runs` READY | 2774 |
| 21 | 通过 | 通过 | previous | inputs、pipeline | `get_evaluation_context` READY → `get_pipeline_snapshot` READY | 1409 |
| 22 | 通过 | 通过 | — | — | `search_datasets` READY | 4302 |
| 23 | 通过 | 通过 | failed=true | — | `list_workflow_tasks` READY | 1792 |
| 24 | 通过 | 通过 | — | — | `list_workflow_tasks` READY | 2131 |
| 25 | 通过 | 通过 | — | — | `search_datasets` READY | 1977 |
| 26 | 通过 | 通过 | — | — | `search_datasets` READY | 2855 |
| 27 | 通过 | 通过 | — | — | `search_datasets` READY | 1793 |
| 28 | 通过 | 通过 | — | — | `search_datasets` READY | 2489 |
| 29 | 通过 | 通过 | page | dataset_version | `get_dataset_version` READY | 1971 |
| 30 | 通过 | 通过 | — | — | `search_datasets` READY | 3108 |
| 31 | 通过 | 通过 | datasets.create | — | `search_capabilities` MISSING_INPUT | 3329 |
| 32 | 通过 | 通过 | datasets.create | — | `search_capabilities` MISSING_INPUT | 1849 |
| 33 | 通过 | 通过 | evaluations.create | — | `search_capabilities` MISSING_INPUT | 1602 |
| 34 | 失败 | 通过 | evaluations.create | — | `search_capabilities` MISSING_INPUT | 2108 |
| 35 | 通过 | 通过 | datasets.create | — | `search_capabilities` MISSING_INPUT | 2176 |
| 36 | 通过 | 通过 | evaluations.create | — | `search_capabilities` MISSING_INPUT | 1944 |
| 37 | 通过 | 通过 | — | — | `get_feature_guide` READY | 12949 |
| 38 | 通过 | 通过 | — | — | `get_feature_guide` READY | 7547 |
| 39 | 通过 | 通过 | — | — | `get_feature_guide` READY | 7301 |
| 40 | 通过 | 通过 | — | — | `get_feature_guide` READY | 7953 |
| 41 | 通过 | 失败 | page failed=true | failure、inputs | `inspect_attempt` invalid_tool → `get_evaluation_context` READY | 2478 |
| 42 | 通过 | 通过 | page | metrics、dataset_version | `summarize_report` READY → `get_dataset_version` READY | 1374 |
| 43 | 失败 | 失败 | list [1,2] failed=true | failure | `inspect_attempt` invalid_tool → `compare_runs` READY | 1865 |
| 44 | 通过 | 通过 | page | model_name、metrics | `get_evaluation_context` READY → `summarize_report` READY | 1930 |
| 45 | 通过 | 通过 | list [1,2] | comparison、model_name | `compare_runs` READY → `get_evaluation_context` READY | 2464 |
| 46 | 通过 | 通过 | — | failure | `inspect_attempt` AMBIGUOUS | 3043 |
| 47 | 通过 | 通过 | — | comparison | `compare_runs` AMBIGUOUS | 1283 |
| 48 | 通过 | 通过 | — | — | `search_capabilities` UNKNOWN | 2304 |
| 49 | 通过 | 通过 | — | — | `search_capabilities` UNKNOWN | 3252 |
| 50 | 通过 | 通过 | — | dataset_version | `get_dataset_version` AMBIGUOUS | 2029 |
