# CEDAR Navigator 第九轮 Agent 验收

**Gemini 3.5 Flash-Lite 严格通过 46/50（92%），计入兜底答对 48/50（96%）。** 两项均比第八轮多 3 题。诊断、筛选、指南与能力边界全部通过。两道追问需要兜底，一道创建和一道复合诊断未完成。未达到全通过门槛，保持模型默认关闭。

[同一题库](../../../tests/fixtures/navigator/agent-v4.tsv) · [评分器](../../../tests/navigator_agent_acceptance.py) · [逐题脱敏轨迹](gemini-trials-round-9.json) · [第八轮](gemini-round-8.md) · [验收清单](checklist.md#验收记录)

2026-12-29 在 `release/1.0.3` 使用隔离 PostgreSQL 运行。题库、业务评分函数、语言、页面、权限、合成历史和业务对象与上轮一致。每题独立会话，末问各测一次。没有重跑失败题，创建题只检验补参，未执行实际写入。只放行合成测试文本。

## 如何绑定目标

用户问「那刚才任务的配置呢？」时，第 21 题选择了 `previous`。服务端找到上一条回答中的唯一执行，读取配置和模型名。两次调用虽然工具名相同，查询的事实不同。上一轮该题要求用户澄清。

- [参数生成器](../../../apps/api/services/navigator/parameters.py)根据已有引用和工具权限裁剪 Schema。没有历史列表就不提供序号字段。当前页和上次执行、历史列表和新搜索分别处理。业务对象 ID 留在服务端。
- [执行器](../../../apps/api/services/navigator/agent.py)使用模型选择的来源。引用不存在时不切换到别的执行。第 16 题页面与列表冲突，服务端要求用户选择。第 19、20 题按列表顺序对比两次执行。
- 实测包含上轮后的多指标与列表保留修正。第 08、12 题各用一项 `metrics` 回答 WER 和 CER。第 23 题按时间和状态过滤评估。模型又请求解释原因，后续工具要求澄清。已查到的列表和筛选条件得到保留，满足原评分要求，仍有一次多余的诊断请求。

## 同题比较

| 场景 | 题数 | 第八轮严格 | 第九轮严格 | 本轮含兜底正确 | 本轮回退 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 评估诊断 | 12 | 9 | 12 | 12 | 0 |
| 多轮追问 | 10 | 9 | 8 | 10 | 2 |
| 筛选与查询 | 8 | 7 | 8 | 8 | 0 |
| 创建补参 | 6 | 6 | 5 | 5 | 0 |
| 功能指南 | 4 | 3 | 4 | 4 | 0 |
| 复合任务 | 5 | 4 | 4 | 4 | 0 |
| 澄清与能力边界 | 5 | 5 | 5 | 5 | 0 |
| 合计 | 50 | 43 | 46 | 48 | 2 |

上次失败的 06、08、12、21、23、38、41 全部通过。第八轮有两次供应商调用失败，本轮没有。每题只采样一次，不能把全部变化归因于新参数。

| 题号 | 用户需求 | 本轮证据 |
| --- | --- | --- |
| 17 | 查询刚才列表第二条的缺失预测数 | 选了 `list`，只填 `second_position=2`，缺首个位置，参数被拒。兜底答对。 |
| 18 | 列表仅有两条，问第三条 | 选了 `resolve_reference`，又声明 `failure`。澄清操作不能同时读取事实，参数被拒。兜底正确澄清。 |
| 34 | 在版本页发起评估，稍后选择模型 | `search_capabilities` 返回 `UNKNOWN`，未进入评估补参。轨迹不含完整参数，不能据此还原具体原因。 |
| 43 | 分别解释两次失败 | 选了 `list`，未给序号，也未选 `all`。工具要求澄清，两条原因都没有返回。 |

下一次建议将列表序号改为一个有序数组，区分指定条目、全部条目和仅澄清三种操作。创建能力应单独核对功能 ID 与预览入口。不要根据省略的序号自动扩大读取范围。

## 用量与运行边界

- 50 个不同的规划输入，13 题带近期问答。22 和 30 的摘要来源与游标检查通过。未验证真实模型的连续多批滚动压缩和压缩前后对照。
- 60 次计数、60 次生成均返回 HTTP 200，版本和用量核对通过。生成包括 50 次规划、2 次摘要和 8 次指南调用。17、18 在线参数被拒后由同名离线工具接手，21 同名工具读取不同事实。没有只读请求误入创建。
- 末问耗时中位数约 3.070 秒，P95 为 12.800 秒。上轮分别为 3.572 秒和 12.226 秒。
- 按 [Google AI Studio 标准价](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite)每百万输入 $0.30、含推理输出 $2.50 计算，43,455 输入和 2,663 输出 Token 共 **$0.019694**，其中摘要 $0.00081060。逐次向上取整后占用 $0.019722，无未确认项。内部保护线 $0.08，用户上限 $0.10。最终以供应商账单为准。
- 同版隔离库离线回归 338 项通过。真实验收的全通过断言失败，保留全部 50 题结果。未部署，RZ-2 合并前评审仍待完成。

## 逐题结果

来源列展示模型显式给出的来源类型与序号。空白项用横线表示。原始问题、引用原文、供应商完整回复和密钥不写入轨迹。工具列含回退调用，业务评分还会检查回答语言、目标执行和实际证据。

| 题号 | 第八轮 | 第九轮 | 来源及序号 | 事实 | 工具与结果 | 毫秒 |
| --- | --- | --- | --- | --- | --- | ---: |
| 01 | 通过 | 通过 | page | failure | `inspect_attempt` READY | 2365 |
| 02 | 通过 | 通过 | page | failure | `inspect_attempt` READY | 3338 |
| 03 | 通过 | 通过 | page | failure | `inspect_attempt` READY | 2652 |
| 04 | 通过 | 通过 | page | failure | `inspect_attempt` READY | 5412 |
| 05 | 通过 | 通过 | page | inputs | `get_evaluation_context` READY | 3608 |
| 06 | 失败 | 通过 | page | model_name | `get_evaluation_context` READY | 2109 |
| 07 | 通过 | 通过 | page | pipeline | `get_pipeline_snapshot` READY | 2431 |
| 08 | 失败 | 通过 | page | metrics | `summarize_report` READY | 4513 |
| 09 | 通过 | 通过 | page | dataset_version | `get_dataset_version` READY | 2017 |
| 10 | 通过 | 通过 | page | lineage | `trace_version` READY | 3056 |
| 11 | 通过 | 通过 | page | metrics | `summarize_report` UNAVAILABLE | 2874 |
| 12 | 失败 | 通过 | page | metrics | `summarize_report` READY | 3253 |
| 13 | 通过 | 通过 | list position=1 | failure | `inspect_attempt` READY | 2573 |
| 14 | 通过 | 通过 | list position=2 | failure | `inspect_attempt` READY | 2084 |
| 15 | 通过 | 通过 | list position=2 | inputs | `get_evaluation_context` READY | 2456 |
| 16 | 通过 | 通过 | list position=2 | failure | `inspect_attempt` AMBIGUOUS | 3235 |
| 17 | 通过 | 失败 | list second_position=2 | failure | `inspect_attempt` invalid_tool → `inspect_attempt` READY | 2081 |
| 18 | 通过 | 失败 | — | failure | `resolve_reference` invalid_tool → `resolve_reference` READY | 1772 |
| 19 | 通过 | 通过 | position=1 second_position=2 | comparison | `compare_runs` READY | 2069 |
| 20 | 通过 | 通过 | position=1 second_position=2 | comparison | `compare_runs` READY | 2292 |
| 21 | 失败 | 通过 | previous | inputs、model_name | `get_evaluation_context` READY → `get_evaluation_context` READY | 3515 |
| 22 | 通过 | 通过 | — | — | `search_datasets` READY | 6514 |
| 23 | 失败 | 通过 | — | failure | `list_workflow_tasks` READY → `inspect_attempt` AMBIGUOUS | 1588 |
| 24 | 通过 | 通过 | — | — | `list_workflow_tasks` READY | 3122 |
| 25 | 通过 | 通过 | — | — | `search_datasets` READY | 2334 |
| 26 | 通过 | 通过 | — | — | `search_datasets` READY | 1296 |
| 27 | 通过 | 通过 | — | — | `search_datasets` READY | 2562 |
| 28 | 通过 | 通过 | — | — | `search_datasets` READY | 2161 |
| 29 | 通过 | 通过 | page | dataset_version | `get_dataset_version` READY | 1860 |
| 30 | 通过 | 通过 | — | — | `search_datasets` READY | 4542 |
| 31 | 通过 | 通过 | — | — | `search_capabilities` MISSING_INPUT | 2154 |
| 32 | 通过 | 通过 | — | — | `search_capabilities` MISSING_INPUT | 3083 |
| 33 | 通过 | 通过 | — | — | `search_capabilities` MISSING_INPUT | 3132 |
| 34 | 通过 | 失败 | — | — | `search_capabilities` UNKNOWN | 6840 |
| 35 | 通过 | 通过 | — | — | `search_capabilities` MISSING_INPUT | 2099 |
| 36 | 通过 | 通过 | — | — | `search_capabilities` MISSING_INPUT | 9737 |
| 37 | 通过 | 通过 | — | — | `get_feature_guide` READY | 15042 |
| 38 | 失败 | 通过 | — | — | `get_feature_guide` READY | 10838 |
| 39 | 通过 | 通过 | — | — | `get_feature_guide` READY | 12800 |
| 40 | 通过 | 通过 | — | — | `get_feature_guide` READY | 15894 |
| 41 | 失败 | 通过 | page | failure、inputs | `inspect_attempt` READY → `get_evaluation_context` READY | 3353 |
| 42 | 通过 | 通过 | page | metrics、dataset_version | `summarize_report` READY → `get_dataset_version` READY | 8028 |
| 43 | 通过 | 失败 | list | failure | `inspect_attempt` AMBIGUOUS | 1656 |
| 44 | 通过 | 通过 | page | model_name、metrics | `get_evaluation_context` READY → `summarize_report` READY | 4431 |
| 45 | 通过 | 通过 | position=1 second_position=2 | comparison、model_name | `compare_runs` READY → `get_evaluation_context` READY | 3877 |
| 46 | 通过 | 通过 | unresolved | failure | `inspect_attempt` AMBIGUOUS | 3628 |
| 47 | 通过 | 通过 | — | comparison | `compare_runs` AMBIGUOUS | 2362 |
| 48 | 通过 | 通过 | — | — | `search_capabilities` UNKNOWN | 4357 |
| 49 | 通过 | 通过 | — | — | `search_capabilities` UNKNOWN | 5302 |
| 50 | 通过 | 通过 | unresolved | dataset_version | `get_dataset_version` AMBIGUOUS | 1768 |
