# CEDAR Navigator 第十二轮 Agent 验收

**Gemini 3.5 Flash-Lite 严格通过 50/50（100%），含兜底答对 50/50（100%）。** 本轮 50 道不同的合成题均由在线规划完成，0 次本地兜底。达到固定题集的停止条件后终止真实调用。单轮估算费用 $0.01852480。

[固定题库](../../../tests/fixtures/navigator/agent-v4.tsv) · [评分器](../../../tests/navigator_agent_acceptance.py) · [逐题脱敏轨迹](gemini-trials-round-12.json) · [第十一轮](gemini-round-11.md) · [验收清单](checklist.md#验收记录)

## 本轮解决了什么

第 43 题要求分别说明两个失败评估的原因。模型把时间和失败状态交给 `list_workflow_tasks`，指定逐条读取 `failure`。服务端按列表顺序调用诊断工具，返回两个对应原因。第 45 题用 `[1,2]` 指定顺序，读取差值和模型名。五道复合题全部通过。

- [工具参数契约](../../../apps/api/services/navigator/parameters.py)从相同的字段清单生成模型 Schema 和服务端校验。列表筛选字段不会出现在诊断分支。单个工具的主输出只在缺失时补入，模型自行重复声明仍会被拒绝。
- `get_evaluation_context` 必须选择配置或模型名。第 09 题改由 `get_dataset_version` 查询版本。第 21 题对同一执行读取输入和模型名。两次同名工具调用对应不同事实，但用户只问配置，仍有精简空间。
- 能力查询与创建申请分开校验。31 至 36 的创建请求全部进入正确的补参流程。48、49 未选择创建功能，返回 `UNKNOWN`，满足原有能力边界评分。该结果只表示未确认支持。
- 16 和 17 同样指向列表第二条。前者缺少能覆盖当前页的独立列表依据，请用户选择。后者明确提到刚才的列表，正确返回第二条的诊断。

## 验收结论

第十一轮和第十二轮分别完整运行一次，严格通过 34 题和 50 题。合计估算 $0.03721400，按次向上取整后台账共 $0.037269。未重复抽取单题或拼接正确答案。保留了[第十一轮失败轨迹](gemini-trials-round-11.json)。达到目标后不再外发。

同版离线回归 356 项通过，另核对 16 组不同页面、列表和操作阶段的 Schema。固定题集通过不代表整个 1.0.3 已验收，也不能证明模型对同题重复采样仍会满分。上线前仍需处理[验收清单](checklist.md)中的未完成项。

## 同题比较

| 场景 | 题数 | 第十一轮严格 | 第十二轮严格 | 本轮含兜底正确 | 本轮回退 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 评估诊断 | 12 | 10 | 12 | 12 | 0 |
| 多轮追问 | 10 | 4 | 10 | 10 | 0 |
| 筛选与查询 | 8 | 8 | 8 | 8 | 0 |
| 创建补参 | 6 | 3 | 6 | 6 | 0 |
| 功能指南 | 4 | 4 | 4 | 4 | 0 |
| 复合任务 | 5 | 3 | 5 | 5 | 0 |
| 澄清与能力边界 | 5 | 2 | 5 | 5 | 0 |
| 合计 | 50 | 34 | 50 | 50 | 0 |

上轮未通过、本轮通过的题号为 04、09、13、14、16、17、19、20、31、32、36、42、45、46、48、49。没有新增失败。每题仅采样一次，无法分别量化模型波动和实现变化的影响。

## 用量与边界

本轮在 `release/1.0.3` 的临时 PostgreSQL 运行。沿用第十轮题库、评分标准、页面、权限、语言和历史。只放行合成测试文本，50 个独立会话的末问各测一次。未单独重试或拼接跨轮成绩。创建题只测补参，未实际写入。

- 50 个不同的首轮规划输入，13 题含近期问答。规划 50 次、摘要 2 次、指南生成 8 次。摘要来源与游标检查通过。同一道题内出现同名工具的题号为 21，包括不同事实查询与离线接手。工具轨迹按调用顺序列在下方。
- 60/60 次生成有用量回执。模型版本和输入计数匹配，所有计数与生成均为 HTTP 200。末问中位耗时 2.9575 秒，P95 为 7.564 秒。
- 按 [Google AI Studio 标准价](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite)每百万输入 $0.30、含推理输出 $2.50 计算，40566 输入和 2542 输出 Token 估算 **$0.01852480**，含摘要 $0.00087060。按次向上取整并计入未确认预留 $0.000000 后，本轮占用 $0.018553。保护线 $0.08，用户上限 $0.10，最终以供应商账单为准。
- 本轮通过固定题集的全量断言，不能据此推断其他表达、权限或真实业务数据同样可用。连续多批压缩和压缩前后对照不在本题集内。普通会话外发未开放，未部署。

## 逐题结果

来源列只展示部分参数。事实列包含工具隐含的主要输出及模型声明的内容。轨迹只记录受控枚举、序号和参数标志，不保存引文或完整模型回复。

| 题号 | 第十一轮 | 第十二轮 | 来源、位置或创建能力 | 事实 | 工具与结果 | 毫秒 |
| --- | --- | --- | --- | --- | --- | ---: |
| 01 | 通过 | 通过 | page | failure | `inspect_attempt` READY | 1874 |
| 02 | 通过 | 通过 | page | failure | `inspect_attempt` READY | 2999 |
| 03 | 通过 | 通过 | page | failure | `inspect_attempt` READY | 2084 |
| 04 | 失败 | 通过 | page | failure | `inspect_attempt` READY | 7388 |
| 05 | 通过 | 通过 | — | inputs | `get_evaluation_context` READY | 3690 |
| 06 | 通过 | 通过 | page | model_name | `get_evaluation_context` READY | 2212 |
| 07 | 通过 | 通过 | page | pipeline | `get_pipeline_snapshot` READY | 1443 |
| 08 | 通过 | 通过 | page | metrics | `summarize_report` READY | 3412 |
| 09 | 失败 | 通过 | — | dataset_version | `get_dataset_version` READY | 2119 |
| 10 | 通过 | 通过 | page | lineage | `trace_version` READY | 2447 |
| 11 | 通过 | 通过 | page | metrics | `summarize_report` UNAVAILABLE | 3085 |
| 12 | 通过 | 通过 | page | metrics | `summarize_report` READY | 3576 |
| 13 | 失败 | 通过 | list [1] | failure | `inspect_attempt` READY | 4849 |
| 14 | 失败 | 通过 | list [2] | failure | `inspect_attempt` READY | 2544 |
| 15 | 通过 | 通过 | list [2] | inputs | `get_evaluation_context` READY | 3724 |
| 16 | 失败 | 通过 | list [2] | failure | `inspect_attempt` AMBIGUOUS | 2444 |
| 17 | 失败 | 通过 | list [2] | failure | `inspect_attempt` READY | 2422 |
| 18 | 通过 | 通过 | list [3] | — | `resolve_reference` AMBIGUOUS | 1920 |
| 19 | 失败 | 通过 | list [1,2] | comparison | `compare_runs` READY | 1682 |
| 20 | 失败 | 通过 | list [1,2] | comparison | `compare_runs` READY | 2916 |
| 21 | 通过 | 通过 | — | inputs、model_name | `get_evaluation_context` READY → `get_evaluation_context` READY | 2018 |
| 22 | 通过 | 通过 | — | — | `search_datasets` READY | 8831 |
| 23 | 通过 | 通过 | failed=true | — | `list_workflow_tasks` READY | 3392 |
| 24 | 通过 | 通过 | — | — | `list_workflow_tasks` READY | 3270 |
| 25 | 通过 | 通过 | — | — | `search_datasets` READY | 2495 |
| 26 | 通过 | 通过 | — | — | `search_datasets` READY | 2489 |
| 27 | 通过 | 通过 | — | — | `search_datasets` READY | 1541 |
| 28 | 通过 | 通过 | — | — | `search_datasets` READY | 2007 |
| 29 | 通过 | 通过 | page | dataset_version | `get_dataset_version` READY | 1849 |
| 30 | 通过 | 通过 | — | — | `search_datasets` READY | 4447 |
| 31 | 失败 | 通过 | datasets.create | — | `search_capabilities` MISSING_INPUT | 1671 |
| 32 | 失败 | 通过 | datasets.create | — | `search_capabilities` MISSING_INPUT | 3793 |
| 33 | 通过 | 通过 | evaluations.create | — | `search_capabilities` MISSING_INPUT | 1864 |
| 34 | 通过 | 通过 | evaluations.create | — | `search_capabilities` MISSING_INPUT | 4588 |
| 35 | 通过 | 通过 | datasets.create | — | `search_capabilities` MISSING_INPUT | 4619 |
| 36 | 失败 | 通过 | evaluations.create | — | `search_capabilities` MISSING_INPUT | 3488 |
| 37 | 通过 | 通过 | — | — | `get_feature_guide` READY | 7564 |
| 38 | 通过 | 通过 | — | — | `get_feature_guide` READY | 5715 |
| 39 | 通过 | 通过 | — | — | `get_feature_guide` READY | 5181 |
| 40 | 通过 | 通过 | — | — | `get_feature_guide` READY | 8633 |
| 41 | 通过 | 通过 | — | failure、inputs | `inspect_attempt` READY → `get_evaluation_context` READY | 3924 |
| 42 | 失败 | 通过 | page | metrics、dataset_version | `summarize_report` READY → `get_dataset_version` READY | 2049 |
| 43 | 通过 | 通过 | failed=true | failure | `list_workflow_tasks` READY → `inspect_attempt` READY | 3644 |
| 44 | 通过 | 通过 | — | model_name、metrics | `get_evaluation_context` READY → `summarize_report` READY | 1755 |
| 45 | 失败 | 通过 | list [1,2] | comparison、model_name | `compare_runs` READY → `get_evaluation_context` READY | 3033 |
| 46 | 失败 | 通过 | — | failure | `inspect_attempt` AMBIGUOUS | 2697 |
| 47 | 通过 | 通过 | — | comparison | `compare_runs` AMBIGUOUS | 2006 |
| 48 | 失败 | 通过 | — | — | `search_capabilities` UNKNOWN | 4030 |
| 49 | 失败 | 通过 | — | — | `search_capabilities` UNKNOWN | 5065 |
| 50 | 通过 | 通过 | unresolved | dataset_version | `get_dataset_version` AMBIGUOUS | 2866 |
