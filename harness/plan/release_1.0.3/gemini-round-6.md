# CEDAR Navigator 第六轮 Agent 验收

**Gemini 3.5 Flash-Lite 严格通过 47/50（94%），第五轮为 45/50。** 复合任务从 2/5 提升至 4/5。创建和指南各新增一题失败。未达到全通过门槛，模型保持默认关闭。

[原始 50 题](../../../tests/fixtures/navigator/agent-v4.tsv) · [评分器](../../../tests/navigator_agent_acceptance.py) · [脱敏轨迹](gemini-trials-round-6.json) · [第五轮](gemini-round-5.md) · [清单](checklist.md#验收记录)

## 哪些题有变化

| 场景 | 题数 | 第五轮通过 | 第六轮通过 | 第六轮本地初答正确 |
| --- | ---: | ---: | ---: | ---: |
| 评估诊断 | 12 | 12 | 12 | 10 |
| 多轮追问 | 10 | 9 | 10 | 10 |
| 筛选与查询 | 8 | 7 | 8 | 7 |
| 创建补参 | 6 | 6 | 5 | 2 |
| 功能指南 | 4 | 4 | 3 | 0 |
| 复合任务 | 5 | 2 | 4 | 0 |
| 澄清与能力边界 | 5 | 5 | 5 | 2 |
| 合计 | 50 | 45 | 47 | 31 |

第 19、28、42、43 题从失败转为通过，分别覆盖 WER 对比、排除训练集、同时查询指标与数据版本、逐项解释两个失败任务。第 31、39 题从通过转为失败，第 45 题连续两轮未通过。

| 题号 | 需求 | 观测到的失败 |
| --- | --- | --- |
| 31 | 帮我建个数据集 | 本地初答已能补参。规划后能力检查返回 `UNKNOWN`，用户未看到正确补参表单 |
| 39 | 用中文界面回答英文的建数据集步骤问题 | 指南读取、签名回传均成功，最终展示未同时满足指南 ID、语言和前两步校验 |
| 45 | 对比前两次 WER 并给出模型名 | 对比和评估上下文工具均成功，最终答案未同时满足原执行引用、差值和模型名要求 |

轨迹没有保存模型参数或回答正文，无法据此断言第 39、45 题具体少了哪个字段。第 48、49 题以 `UNKNOWN` 安全兜底，符合原评分口径。这两题不能证明模型知道产品的完整能力范围。

## 自然语言怎样进入 Planner

2026-12-29 在 `release/1.0.3` 本地临时 PostgreSQL 中使用同一合成业务夹具、页面、历史和语言设置。每题新建会话，仅末问允许调用真实模型，每题一次，未重跑失败题。题库及业务评分函数与第五轮一致。长历史验收按新版结构检查更正来源仍为第 2 条消息、语义游标追上本地边界且规划请求收到摘要。

- [Planner](../../../apps/api/services/navigator/agent.py) 不再读取意图词表、关键词序列或预选工具。50 个规划请求均在发送前核对了获准的自然语言问题，首个规划输入各不相同。第 27 题的合成集名称替换为占位符，实际名称匹配在本地完成。13 题收到近期完整问答。
- [语义摘要](../../../apps/api/services/navigator/semantic.py)使用独立结构化请求，只允许摘录来源内连续的文本。第 22、30 题各生成一次摘要并通过纠正来源检查。合成历史的填充字符和敏感标记在外发前剔除。未设置无压缩对照，不能据此报告 Token 净节省或真实模型连续滚动的准确率。
- 本地初答答对 31 题，规划后补对 17 题，改错 1 题。初答是同一请求的中间结果。离线目录、页内定位、列表序号、过滤和权限规则仍然参与执行。第六轮同时改了上下文和执行器，不能把增益全部归因于自然语言输入。
- 最终用户可见结果正确 47 题，回退 0 次，单题重复调用同名工具 0 次。创建仅验到补参，未生成待确认操作，未执行真实业务写入。普通会话没有文本审核放行策略，本次授权只用于合成验收。

## 用量与延迟

60 次计数和 60 次生成均返回 HTTP 200，模型版本和计数一致。生成含 50 次规划、2 次摘要和 8 次指南调用。摘要合计 352 输入、255 输出 Token，估算 $0.00074310，已含在总额中。

| 指标 | 第五轮 | 第六轮 |
| --- | ---: | ---: |
| 输入 Token | 24,187 | 26,259 |
| 输出含推理 Token | 1,448 | 2,262 |
| 估算费用（美元） | 0.01087610 | 0.01353270 |
| 末问耗时中位数 | 2.143 秒 | 2.164 秒 |
| 末问耗时 P95 | 5.770 秒 | 7.699 秒 |

依据 [Google AI Studio 标准价](https://aistudio.google.com/docs/pricing)，每百万输入 $0.30、输出 $2.50。逐次向上取整的本地台账为 $0.013557，无待核账费用。内部保护线 $0.08，用户上限 $0.10。实际费用以供应商账单为准。

## 实测后的本地检查

- 规划参数将功能 ID 限定为当前可见目录项，拒绝将工具名冒充功能 ID。补充指南完整性和附加查询中 `focus` 的指令。用合成计划检查同时读取差值与模型名。
- 修正同一请求需要两次摘要时计费序号重复的问题，离线覆盖两次独立摘要与一次规划。真实题库没有触发同一请求的第二批摘要。
- 以上变化仅做本地验证。隔离 PostgreSQL 离线回归 313 项通过，未追加真实调用。复跑时使用 `NAVIGATOR_AGENT_ROUND6=offline ./dev/test.sh tests/navigator_agent_acceptance.py tests/navigator_agent_rubric.py tests/test_navigator_agent.py tests/test_navigator_semantic.py`，应全部通过。重新外发需另获授权。

## 逐题记录

| 题号 | 第五轮 | 第六轮 | 第六轮规划后工具 | 毫秒 |
| --- | --- | --- | --- | ---: |
| 01 | 通过 | 通过 | `inspect_attempt` READY | 1516 |
| 02 | 通过 | 通过 | `inspect_attempt` READY | 1420 |
| 03 | 通过 | 通过 | `inspect_attempt` READY | 1686 |
| 04 | 通过 | 通过 | `inspect_attempt` READY | 1289 |
| 05 | 通过 | 通过 | `get_evaluation_context` READY | 2157 |
| 06 | 通过 | 通过 | `get_evaluation_context` READY | 1694 |
| 07 | 通过 | 通过 | `get_pipeline_snapshot` READY | 2084 |
| 08 | 通过 | 通过 | `summarize_report` READY | 2974 |
| 09 | 通过 | 通过 | `get_dataset_version` READY | 2376 |
| 10 | 通过 | 通过 | `trace_version` READY | 2518 |
| 11 | 通过 | 通过 | `summarize_report` READY | 2529 |
| 12 | 通过 | 通过 | `summarize_report` READY | 2061 |
| 13 | 通过 | 通过 | `inspect_attempt` READY | 2241 |
| 14 | 通过 | 通过 | `inspect_attempt` READY | 2807 |
| 15 | 通过 | 通过 | `get_evaluation_context` READY | 1941 |
| 16 | 通过 | 通过 | `resolve_reference` AMBIGUOUS | 2203 |
| 17 | 通过 | 通过 | `inspect_attempt` READY | 3952 |
| 18 | 通过 | 通过 | `resolve_reference` AMBIGUOUS | 5772 |
| 19 | 失败 | 通过 | `compare_runs` READY | 1663 |
| 20 | 通过 | 通过 | `compare_runs` READY | 2007 |
| 21 | 通过 | 通过 | `get_evaluation_context` READY | 2170 |
| 22 | 通过 | 通过 | `search_datasets` READY | 5824 |
| 23 | 通过 | 通过 | `list_workflow_tasks` READY | 4030 |
| 24 | 通过 | 通过 | `list_workflow_tasks` READY | 2393 |
| 25 | 通过 | 通过 | `search_datasets` READY | 2006 |
| 26 | 通过 | 通过 | `search_datasets` READY | 1969 |
| 27 | 通过 | 通过 | `search_datasets` READY | 1886 |
| 28 | 失败 | 通过 | `search_datasets` READY | 1262 |
| 29 | 通过 | 通过 | `get_dataset_version` READY | 1585 |
| 30 | 通过 | 通过 | `search_datasets` READY | 3534 |
| 31 | 通过 | 失败 | `search_capabilities` UNKNOWN | 1588 |
| 32 | 通过 | 通过 | `search_capabilities` MISSING_INPUT | 2017 |
| 33 | 通过 | 通过 | `search_capabilities` MISSING_INPUT | 3074 |
| 34 | 通过 | 通过 | `search_capabilities` MISSING_INPUT | 2491 |
| 35 | 通过 | 通过 | `search_capabilities` MISSING_INPUT | 2156 |
| 36 | 通过 | 通过 | `search_capabilities` MISSING_INPUT | 2549 |
| 37 | 通过 | 通过 | `get_feature_guide` READY | 7544 |
| 38 | 通过 | 通过 | `get_feature_guide` READY | 11396 |
| 39 | 通过 | 失败 | `get_feature_guide` READY | 7699 |
| 40 | 通过 | 通过 | `get_feature_guide` READY | 8487 |
| 41 | 通过 | 通过 | `inspect_attempt` READY → `get_evaluation_context` READY | 2588 |
| 42 | 失败 | 通过 | `summarize_report` READY → `get_dataset_version` READY | 2405 |
| 43 | 失败 | 通过 | `inspect_attempt` READY | 2070 |
| 44 | 通过 | 通过 | `get_evaluation_context` READY → `summarize_report` READY | 1840 |
| 45 | 失败 | 失败 | `compare_runs` READY → `get_evaluation_context` READY | 1795 |
| 46 | 通过 | 通过 | `inspect_attempt` AMBIGUOUS | 2479 |
| 47 | 通过 | 通过 | `resolve_reference` AMBIGUOUS | 1849 |
| 48 | 通过 | 通过 | `search_capabilities` UNKNOWN | 1454 |
| 49 | 通过 | 通过 | `search_capabilities` UNKNOWN | 6427 |
| 50 | 通过 | 通过 | `get_dataset_version` AMBIGUOUS | 1521 |
