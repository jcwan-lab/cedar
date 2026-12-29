# CEDAR Navigator 第四轮 Agent 能力验收

**未通过。** Gemini 3.5 Flash-Lite 与当前 Harness 组合在 50 道合成题中严格通过 17 道。计入回退后，用户最终得到 30 个正确答案。本地初答已答对 30 道。建议保持模型默认关闭，先改进路由和证据保留，再用同题复验。

[逐题结果](#逐题结果) · [Harness 评审](#harness-评审) · [评分与范围](#评分与范围) · [第三轮基础验收](gemini-round-3.md) · [验收清单](checklist.md#验收记录)

## 用户实际得到什么

| 场景 | 题数 | 本地初答正确 | 最终答对 | 严格通过 | 发生回退 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 评估诊断 | 12 | 10 | 7 | 2 | 5 |
| 多轮追问 | 10 | 10 | 9 | 2 | 7 |
| 筛选与查询 | 8 | 4 | 3 | 3 | 1 |
| 创建补参 | 6 | 4 | 5 | 5 | 0 |
| 功能指南 | 4 | 0 | 4 | 4 | 0 |
| 复合任务 | 5 | 0 | 0 | 0 | 2 |
| 澄清与能力边界 | 5 | 2 | 2 | 1 | 3 |
| 合计 | 50 | 30 | 30 | 17 | 18 |

- 加入模型后，6 题从错变对（36、37、38、39、40、46），6 题从对变错（01、09、10、13、29、50）。指南题的本地初答只有候选入口，评分要求回答正文给出步骤。
- 18 题因 `invalid_tool` 触发回退，其中 13 题靠回退答对。25 题在规划轨迹中多次出现同一工具名，包含执行前被拒绝的提议。工具名相同不能单独证明参数相同。
- 46 种首轮请求对应 50 道题。第 04、12 题分别要定位错误和查询识别指标，模型收到完全相同的输入。第 48、49、50 题也相同，前两题涉及外部服务，最后一题需要澄清版本。第 25、26 题同样输入相同，但本地保留了训练和测试筛选条件，两题都对。
- 第三轮验证的是 12 道基础题。第四轮包含口语、指代冲突、复合要求和未知能力。两轮的题目与评分不同，不能据此推断模型本身变弱，也不能隔离出模型单独的理解能力。

## 费用与耗时

本轮估算 **$0.02230450**，授权上限 $0.10，内部上限 $0.08。按 [Google 标准文本价格](https://aistudio.google.com/docs/pricing)每百万输入 $0.30、输出 $2.50 计算。输入 43,665 Token，输出 3,682 Token，含思考、摘要、工具往返及失败题。逐次向上取整的账本合计 22,358 微美元，未决预留 0 微美元。未查询实际账单或免费额度。

106 次计数和 106 次生成均返回 HTTP 200，模型版本与各次输入计数吻合。单题耗时中位数 5.3125 秒，P95 为 12.34 秒。按最近秩统计，包含失败题和回退，排除准备历史的本地请求。

## Harness 评审

**当前过度依赖关键词和预设路由，最先需要改的是模型能看到什么，以及执行器如何保留结果。** 第四轮沿用真实 Chat API 和既有模型配置，没有把原始问题直接发给 Gemini。以下问题有的发生在调用前，有的发生在工具执行后。

### 优先处理 · 只读请求进入创建补参

第 12 题询问识别错词率和错字率，规划却选择 `search_capabilities → create_evaluation_run`。第 23、24 题分别查昨天失败的评估和昨天的评估列表，也都收到了补参提示。第 23 题的“昨天创建的评估”命中[本地创建分支](../../../apps/api/services/navigator/planner.py#L245)。这里的“创建”描述历史记录，用户没有要求新增任务。

[规划器](../../../apps/api/services/navigator/agent.py#L382)用能力检查限制可用工具，但能力检查只能证明有权限，不足以证明用户要求创建。[服务端](../../../apps/api/services/navigator/chat.py#L439)仍要求独立草稿请求才能准备操作，本轮 Chat 没有产生待确认操作或业务写入。建议仅在明确要求改变业务状态时开放创建表单。对查询、否定、假设和意图不明的输入，先返回结果或澄清。将本轮所有非创建题加入“不得出现创建补参”的回归检查。

### 高优先级 · 不同意图被压成同一个请求

[请求入口](../../../apps/api/services/navigator/chat.py#L376)先执行本地路由或查询。[模型规划器](../../../apps/api/services/navigator/agent.py#L347)只接收意图词、页面类型、候选功能、允许的偏好、历史摘要和本地结果投影。[工具投影](../../../apps/api/services/navigator/planner.py#L69)通常只给工具名、条数、临时序号和状态，诊断结果中的错误类别、预测缺失数和指标没有传入规划器。

[意图词表](../../../apps/api/services/navigator/agent.py#L45)把 99 个片段映射到 26 类，按子串匹配。第 24 题的 `newest` 包含 `new`，多出创建意图，`newest first` 又被[序号解析](../../../apps/api/services/navigator/tools.py#L746)当作选中第一项。第 42 题的 `Show` 匹配了 `how`。即使更换模型，完全相同的输入也无法可靠区分不同需求。

建议先在原有外发范围内区分查询目标、限定条件、否定、更正和多项请求。将已确认的对象引用与本地筛选条件独立保存。无法区分时追问。若要增加允许外发的上下文或证据字段，按 RZ-3 先评审用途、敏感信息和授权范围，保留默认不发送原文的约束。

### 高优先级 · 多次调用会覆盖先前答案

[执行器](../../../apps/api/services/navigator/agent.py#L380)每轮将新结果赋给 `turn.local`，最后直接返回最后一项。最多三步，已有观察结果只用于选下一步。用于去重的键包含功能 ID 和位置，即使某个工具根本不使用它们。重复请求可能先执行多次，随后触发 `invalid_tool`，整轮退回初始答案。[诊断分支](../../../apps/api/services/navigator/tools.py#L289)匹配一个条件后就返回，不能自然完成“原因加配置”。

建议以授权对象、工具及实际生效的参数去重。先分解用户要求，再按子问题累积可验证证据，已经满足的部分无需再次调用。重复调用前先判断现有证据能否回答。保留已正确的本地结果，缺失项明确说明。验收要检查复合题的每个子答案、引用及顺序。

### 高优先级 · 某些正确的本地答案无法由工具重建

[工具适配](../../../apps/api/services/navigator/agent.py#L292)将 `get_evaluation_context` 固定翻译为 `settings`。第 06 题询问模型名，[本地实现](../../../apps/api/services/navigator/tools.py#L315)能返回名称，工具却走配置分支。第 29 题的冻结版本存在于页面，本地能直接查样本数，而工具先要求有评估引用。第 30 题的[数据集查询](../../../apps/api/services/navigator/resources.py#L264)把逗号后的说明当成名称筛选条件。

建议给工具提供明确的字段选择和对象类型，支持直接读取已授权的页面版本。测试同一事实从页面、列表和历史进入时答案是否一致，页面与历史冲突时保留两个选项供用户选择。

### 需要保留的约束

权限、会话隔离、确认、费用上限、协议签名、证据校验及本地化继续由服务端强制执行。目录可以提供候选和可信步骤。[指南路径](../../../apps/api/services/navigator/gateway.py#L430)预先指定第一候选，要求模型回传该来源，再由本地拼接审核过的句子。因此指南题通过只能证明这条协作路径可用。建议后续将候选召回、选工具、证据完整性和用户看到的答案分开报告。

## 评分与范围

2026-12-29 在 `release/1.0.3` 的临时 PostgreSQL 和本地对象存储中运行。只测 `gemini-3.5-flash-lite`。每题新建会话，只对最后一问开启模型。前置对话只在本地构造，每题只跑一次，模型内部的多步调用全部计费。未改线上开关或运行时代码。

- **本地初答**取自同一次请求进入 `enhance` 前的结果，按与最终回答相同的业务标准检查。它可以说明本地规则已答对哪些题，不能当作完整的独立 A/B 实验。
- **最终答对**检查用户可见的答案和引用，包含成功回退。按界面语言检查是否含汉字，未做独立语言流畅度评审。判断依据包含目标任务和执行记录、错误码、缺失预测数、数据集版本、排序、筛选条件和补参操作。复合题必须答全。
- **严格通过**还要求真实生成、模型版本匹配、用量完整、无错误、无回退。指南题要完成签名和工具回传。创建题第一步必须检查能力。长历史题须验证摘要和纠正引用。沿用全题通过的验收标准，不给部分分。
- **边界题**要求缺少目标时澄清。针对两个产品外请求，明确不支持或无法核实均接受。这里未覆盖所有越权路径。创建题只验证补参，未提交草稿或确认。第 34 题未验证表单是否预填页面版本。

合成环境中有昨天的两次成功评估、两次失败评估和更早的干扰项。成功评估 WER 从 8% 变为 11%，CER 从 4% 变为 5%。两次失败分别有 Runner 规格变化和缺少 12 条预测的证据。后一任务提交时并发为 1，观测值为 3。测试集和训练集各有一个冻结版本。

[题集](../../../tests/fixtures/navigator/agent-v4.tsv)保存题目、界面语言、当前页面、历史与期望目标。[验收脚本](../../../tests/navigator_agent_acceptance.py)保存评分规则，[评分器回归](../../../tests/navigator_agent_rubric.py)检查对象错误、缺少子答案及错误创建等反例。[脱敏轨迹](gemini-trials-round-4.json)只记录评分、工具名和状态、耗时、计数和用量等信息。相同的 `input_group` 表示首个非摘要生成请求在进程内逐字相同，未保存原始请求。

## 逐题结果

下表的工具序列只列模型阶段的提议，含被拒绝的步骤。完整状态见脱敏轨迹。

| 题号 | 本地初答 | 最终答案 | 严格验收 | 工具序列 | 回退原因 |
| --- | --- | --- | --- | --- | --- |
| 01 | 对 | 错 | 失败 | `get_evaluation_context` → `summarize_report` | — |
| 02 | 对 | 对 | 失败 | `summarize_report` → `summarize_report` → `summarize_report` | invalid_tool |
| 03 | 对 | 对 | 失败 | `inspect_attempt` → `inspect_attempt` → `inspect_attempt` | invalid_tool |
| 04 | 错 | 错 | 失败 | `search_capabilities` | — |
| 05 | 对 | 对 | 失败 | `list_evaluation_options` → `list_evaluation_options` | invalid_tool |
| 06 | 对 | 对 | 失败 | `get_evaluation_context` → `get_evaluation_context` | invalid_tool |
| 07 | 对 | 对 | 失败 | `get_pipeline_snapshot` → `get_pipeline_snapshot` | invalid_tool |
| 08 | 对 | 对 | 通过 | `summarize_report` | — |
| 09 | 对 | 错 | 失败 | `search_datasets` → `search_datasets` → `search_datasets` | — |
| 10 | 对 | 错 | 失败 | `get_evaluation_context` → `get_evaluation_context` → `search_capabilities` | — |
| 11 | 对 | 对 | 通过 | `summarize_report` | — |
| 12 | 错 | 错 | 失败 | `search_capabilities` → `create_evaluation_run` | — |
| 13 | 对 | 错 | 失败 | `search_capabilities` → `summarize_report` → `summarize_report` | — |
| 14 | 对 | 对 | 通过 | `inspect_attempt` | — |
| 15 | 对 | 对 | 失败 | `search_capabilities` → `list_my_tasks` → `list_my_tasks` | invalid_tool |
| 16 | 对 | 对 | 失败 | `get_feature_guide` → `get_feature_guide` → `get_feature_guide` | invalid_tool |
| 17 | 对 | 对 | 失败 | `inspect_attempt` → `compare_runs` | invalid_tool |
| 18 | 对 | 对 | 失败 | `search_capabilities` → `list_my_tasks` → `list_my_tasks` | invalid_tool |
| 19 | 对 | 对 | 失败 | `compare_runs` → `compare_runs` | invalid_tool |
| 20 | 对 | 对 | 失败 | `compare_runs` → `compare_runs` | invalid_tool |
| 21 | 对 | 对 | 失败 | `list_my_tasks` → `list_my_tasks` | invalid_tool |
| 22 | 对 | 对 | 通过 | `search_datasets` | — |
| 23 | 错 | 错 | 失败 | `search_capabilities` | — |
| 24 | 错 | 错 | 失败 | `search_capabilities` | — |
| 25 | 对 | 对 | 通过 | `search_datasets` | — |
| 26 | 对 | 对 | 通过 | `search_datasets` | — |
| 27 | 对 | 对 | 通过 | `search_datasets` | — |
| 28 | 错 | 错 | 失败 | `search_capabilities` → `list_evaluation_options` → `list_evaluation_options` | invalid_tool |
| 29 | 对 | 错 | 失败 | `get_page_context` → `get_feature_guide` → `get_feature_guide` | — |
| 30 | 错 | 错 | 失败 | `search_datasets` | — |
| 31 | 对 | 对 | 通过 | `search_capabilities` | — |
| 32 | 对 | 对 | 通过 | `search_capabilities` | — |
| 33 | 对 | 对 | 通过 | `search_capabilities` | — |
| 34 | 对 | 对 | 通过 | `search_capabilities` | — |
| 35 | 错 | 错 | 失败 | `search_datasets` → `search_datasets` → `search_datasets` | — |
| 36 | 错 | 对 | 通过 | `search_capabilities` → `create_evaluation_run` | — |
| 37 | 错 | 对 | 通过 | `get_feature_guide` | — |
| 38 | 错 | 对 | 通过 | `get_feature_guide` | — |
| 39 | 错 | 对 | 通过 | `get_feature_guide` | — |
| 40 | 错 | 对 | 通过 | `get_feature_guide` | — |
| 41 | 错 | 错 | 失败 | `inspect_background_job` → `inspect_background_job` → `inspect_background_job` | invalid_tool |
| 42 | 错 | 错 | 失败 | `get_feature_guide` → `search_datasets` → `get_feature_guide` | invalid_tool |
| 43 | 错 | 错 | 失败 | `compare_runs` → `inspect_background_job` → `inspect_background_job` | — |
| 44 | 错 | 错 | 失败 | `get_evaluation_context` → `search_capabilities` → `compare_runs` | — |
| 45 | 错 | 错 | 失败 | `compare_runs` → `compare_runs` | — |
| 46 | 错 | 对 | 通过 | `search_capabilities` → `summarize_report` | — |
| 47 | 对 | 对 | 失败 | `compare_runs` → `compare_runs` → `compare_runs` | invalid_tool |
| 48 | 错 | 错 | 失败 | `search_capabilities` → `list_my_tasks` → `list_my_tasks` | invalid_tool |
| 49 | 错 | 错 | 失败 | `search_capabilities` → `list_my_tasks` → `list_my_tasks` | invalid_tool |
| 50 | 对 | 错 | 失败 | `search_capabilities` → `list_my_tasks` → `list_my_tasks` | — |

## 下一次复验建议

先用离线替身检查只读问题不会进入创建补参，尤其是 12、23、24 题。核对 04 和 12 的意图在调用模型前可区分，保留 25、26 的本地筛选。使用 41～45 检查每个子任务的引用和证据是否齐全。用 19、20 检查已返回对比结果时不会再次调用。修正后再用同样 50 题和同一评分器做真实对照，单独报告变好与变差的题目。

## 本地复跑

在根目录执行以下命令。预期 300 项通过，包含默认 297 项、两轮脚本的离线演练和评分器回归。离线演练只验证题目、夹具和调用流程能跑通，不计入真实通过率。

```sh
NAVIGATOR_AGENT_ROUND4=offline NAVIGATOR_SYNTHETIC_GEMINI=offline ./dev/test.sh tests/test_*.py tests/navigator_gemini_acceptance.py tests/navigator_agent_acceptance.py tests/navigator_agent_rubric.py --tb=short --show-capture=no
```
