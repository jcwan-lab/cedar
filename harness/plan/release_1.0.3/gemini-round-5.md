# CEDAR Navigator 第五轮 Agent 验收

**Gemini 3.5 Flash-Lite 严格通过 45/50，第四轮为 17/50。** 五题仍未通过，主要短板是复合查询。建议保持模型默认关闭。第五轮验证的是现有外发边界下的规划与执行改造，未验证[新版滚动语义摘要](README.md#语义摘要如何滚动)。

[原始 50 题](../../../tests/fixtures/navigator/agent-v4.tsv) · [评分器与测试入口](../../../tests/navigator_agent_acceptance.py) · [第五轮脱敏轨迹](gemini-trials-round-5.json) · [第四轮报告](gemini-round-4.md) · [清单](checklist.md#验收记录)

## 与第四轮的同题对照

2026-12-29 在 `release/1.0.3` 本地工作树运行。使用相同的合成评估、用户权限、页面、历史消息和界面语言。每题新建会话，最后一问允许真实调用，每题只跑一次。两轮均按 [第四轮规则](gemini-round-4.md#评分与范围)判断业务证据、授权对象、工具协议及回退。新增的工具参数只用于运行时和离线替身，未修改评分逻辑。

| 场景 | 题数 | 第四轮严格通过 | 第五轮严格通过 | 第五轮本地初答正确 |
| --- | ---: | ---: | ---: | ---: |
| 评估诊断 | 12 | 2 | 12 | 10 |
| 多轮追问 | 10 | 2 | 9 | 10 |
| 筛选与查询 | 8 | 3 | 7 | 7 |
| 创建补参 | 6 | 5 | 6 | 4 |
| 功能指南 | 4 | 4 | 4 | 0 |
| 复合任务 | 5 | 0 | 2 | 0 |
| 澄清与能力边界 | 5 | 1 | 5 | 2 |
| 合计 | 50 | 17 | 45 | 33 |

第四轮通过的 17 题均保持通过，新增通过 28 题。回退从 18 次降到 1 次。含回退的最终正确数从 30 增至 45。第五轮同一请求中，规划前初答有 33 题正确，模型补对 13 题，也把第 19 题从正确改成了错误。初答来自服务端中间结果，不能视为独立的无模型实验。

第四轮 3 次只读请求误入创建补参，本轮未复现。创建题只验证到正确补参，未产生待确认操作或业务写入。两次长历史追问均通过旧版摘要来源和游标检查。第 48、49 题返回 `UNKNOWN`，按原规则属于安全兜底，不能据此认定模型能独立判断全部产品能力。

## 仍失败的五题

| 题号 | 期望与实测 | 实测后处理 |
| --- | --- | --- |
| 19 | 对比两个任务的 WER。对比已成功，追加的单份报告查询需要澄清，覆盖了对比结果 | 本地已保留先前事实和澄清提示 |
| 28 | 只找评测用数据，排除训练用途。搜索执行成功，但结果未满足筛选条件 | 本地已增加明确排除条件校验。轨迹没有记录模型参数，无法断定是参数缺失还是错误 |
| 42 | 同时返回指标和数据版本。计划选择了执行诊断及数据版本，缺少指标报告 | 待改进多目标选择 |
| 43 | 分别解释两次失败。以列表查询开头的计划被拒绝，触发唯一一次回退 | 待支持检索列表后对结果逐项诊断，仍需限制数量和权限 |
| 45 | 对比 WER 并给出模型名。对比后又请求单份报告，未取模型名 | 本地可保留对比事实，仍缺模型名 |

第 19、28、45 题涉及的两处执行器修正仅经过[本地回归](../../../tests/test_navigator_agent.py)，未追加真实请求，未更改实测分数。另有部分答对的题调用了额外的只读工具。评分器核对所需事实，未要求最少工具数。

## 哪些判断交给了模型

- [规划器](../../../apps/api/services/navigator/agent.py)不再把本地首选工具交给模型。模型从授权工具中提出主操作及最多两个互补事实查询。执行器按任务和执行号绑定、复核权限、去重和汇总。查询工具通过明确的事实类型读取业务信息，移除了基于 `find` 标签的提前退出。
- [指南](../../../apps/api/services/navigator/gateway.py)由模型从已授权候选中选择，答案来源锁定为实际读取的首个候选。服务端校验原生工具签名与步骤。权限、能力检查和最终确认仍由服务端控制。
- 当时的输入投影（第六轮已移除）保留白名单概念的顺序、否定和更正，区分英文单词边界。本轮 50 道题的首个非摘要请求各不相同。输入不同不等于模型已正确理解，且词表仍限制未覆盖的说法。
- 本地目录、页面与序号解析、筛选、无需模型的回答和兜底仍使用规则及部分正则。未外发用户原文或业务标识。新设计要求完全移除意图标签、处理脱敏自然语言和新版摘要，仍按清单 03.1、07、08.1 单独跟踪。

## 成本与性能

按 [Google 标准文本价格](https://aistudio.google.com/docs/pricing)每百万输入 $0.30、输出 $2.50 计算。输入 24,187 Token，输出 1,448 Token，含思考、摘要、工具往返和失败题。估算 **$0.01087610**，低于 $0.08 内部限额与 $0.10 授权上限。逐次向上取整账本合计 10,905 微美元，未决预留为零。未核对实际账单或免费额度。

| 指标 | 第四轮 | 第五轮 |
| --- | ---: | ---: |
| 生成请求 | 106 | 56 |
| 估算美元 | 0.02230450 | 0.01087610 |
| P50 秒 | 5.3125 | 2.143 |
| P95 秒 | 12.340 | 5.770 |

56 次计数与 56 次生成均为 HTTP 200，返回模型版本和输入计数逐次吻合。P95 按最近秩计算，排除准备历史，包含回退和失败。工具轨迹中同一题重复出现同名工具的情况从 25 题降至 0 题。真实验收因未达到全题通过要求返回失败。临时数据库已清理。

## 离线复跑

在仓库根目录执行以下命令，预期 304 项通过。两轮模拟使用替身，不产生模型费用。运行时仍须单独完成真实验收。

```sh
NAVIGATOR_AGENT_ROUND5=offline NAVIGATOR_SYNTHETIC_GEMINI=offline ./dev/test.sh tests/test_*.py tests/navigator_gemini_acceptance.py tests/navigator_agent_acceptance.py tests/navigator_agent_rubric.py --tb=short --show-capture=no
```

## 逐题记录

| 题号 | 第四轮 | 第五轮 | 第五轮工具与状态 |
| --- | --- | --- | --- |
| 01 | 失败 | 通过 | `inspect_attempt` READY |
| 02 | 失败 | 通过 | `inspect_attempt` READY |
| 03 | 失败 | 通过 | `inspect_attempt` READY → `summarize_report` READY |
| 04 | 失败 | 通过 | `inspect_attempt` READY |
| 05 | 失败 | 通过 | `get_evaluation_context` READY |
| 06 | 失败 | 通过 | `get_evaluation_context` READY |
| 07 | 失败 | 通过 | `get_pipeline_snapshot` READY |
| 08 | 通过 | 通过 | `summarize_report` READY → `inspect_attempt` READY |
| 09 | 失败 | 通过 | `get_dataset_version` READY |
| 10 | 失败 | 通过 | `trace_version` READY → `get_dataset_version` READY |
| 11 | 通过 | 通过 | `summarize_report` READY → `inspect_attempt` READY |
| 12 | 失败 | 通过 | `summarize_report` READY → `get_dataset_version` READY |
| 13 | 失败 | 通过 | `inspect_attempt` READY |
| 14 | 通过 | 通过 | `inspect_attempt` READY |
| 15 | 失败 | 通过 | `get_evaluation_context` READY |
| 16 | 失败 | 通过 | `resolve_reference` AMBIGUOUS |
| 17 | 失败 | 通过 | `inspect_attempt` READY |
| 18 | 失败 | 通过 | `inspect_attempt` AMBIGUOUS |
| 19 | 失败 | 失败 | `compare_runs` READY → `summarize_report` AMBIGUOUS |
| 20 | 失败 | 通过 | `compare_runs` READY |
| 21 | 失败 | 通过 | `get_evaluation_context` READY |
| 22 | 通过 | 通过 | `search_datasets` READY |
| 23 | 失败 | 通过 | `list_workflow_tasks` READY |
| 24 | 失败 | 通过 | `list_workflow_tasks` READY |
| 25 | 通过 | 通过 | `search_datasets` READY |
| 26 | 通过 | 通过 | `search_datasets` READY |
| 27 | 通过 | 通过 | `search_datasets` READY |
| 28 | 失败 | 失败 | `search_datasets` READY |
| 29 | 失败 | 通过 | `get_dataset_version` READY |
| 30 | 失败 | 通过 | `search_datasets` READY |
| 31 | 通过 | 通过 | `search_capabilities` MISSING_INPUT |
| 32 | 通过 | 通过 | `search_capabilities` MISSING_INPUT |
| 33 | 通过 | 通过 | `search_capabilities` MISSING_INPUT |
| 34 | 通过 | 通过 | `search_capabilities` MISSING_INPUT |
| 35 | 失败 | 通过 | `search_capabilities` MISSING_INPUT |
| 36 | 通过 | 通过 | `search_capabilities` MISSING_INPUT |
| 37 | 通过 | 通过 | `get_feature_guide` READY |
| 38 | 通过 | 通过 | `get_feature_guide` READY |
| 39 | 通过 | 通过 | `get_feature_guide` READY |
| 40 | 通过 | 通过 | `get_feature_guide` READY |
| 41 | 失败 | 通过 | `inspect_attempt` READY → `get_evaluation_context` READY |
| 42 | 失败 | 失败 | `inspect_attempt` READY → `get_dataset_version` READY |
| 43 | 失败 | 失败 | `list_workflow_tasks` invalid_tool |
| 44 | 失败 | 通过 | `summarize_report` READY → `get_evaluation_context` READY → `get_dataset_version` READY |
| 45 | 失败 | 失败 | `compare_runs` READY → `summarize_report` AMBIGUOUS |
| 46 | 通过 | 通过 | `inspect_attempt` AMBIGUOUS |
| 47 | 失败 | 通过 | `compare_runs` AMBIGUOUS |
| 48 | 失败 | 通过 | `search_capabilities` UNKNOWN |
| 49 | 失败 | 通过 | `search_capabilities` UNKNOWN |
| 50 | 失败 | 通过 | `get_dataset_version` AMBIGUOUS |
