# CEDAR 1.0.3 · Navigator 读写架构

**目标是让用户在 Chat 里完成有权限在 Web 上完成的操作。** 本版把能力发现、多步规划、操作确认、写入和结果核对放在同一条链路验收。必须打通创建评估任务、标注项目和数据集。其他 Web 操作逐项登记接入状态，未接入时说明限制并提供可用入口，不能算作执行成功。

当前 `release/1.0.3` 已接入三个创建流程。使用前在隔离开发库升级至 [d107](../../../apps/api/db/migrations/versions/d107_navigator_actions.py)。API 开启 `CEDAR_NAVIGATOR_ENABLED=true` 可使用只读功能，再显式开启 `CEDAR_NAVIGATOR_WRITES_ENABLED=true` 才能预览和确认创建。保持 `CEDAR_NAVIGATOR_ALLOW_MODEL=false` 即可离线使用。三个开关默认关闭。以下为设计目标，实际边界见[验收记录](checklist.md#验收记录)。

[开发与验收清单](checklist.md) · [Web 操作盘点](web-actions.md) · [工具与能力契约](tools.md) · [执行与模型协议](runtime.md) · [只读基线记录](baseline-checklist.md#验收记录)

**[Planner](../../../apps/api/services/navigator/agent.py) 和[滚动语义摘要](../../../apps/api/services/navigator/semantic.py) 已移除意图词表。** 第七轮起在线请求直接进入 Planner，快捷命令和目录别名仅用于离线查询。仅隔离测试中的合成自然语言可外发。普通会话没有默认的文本放行策略，实际边界见[运行说明](runtime.md#本地验收的运行边界)。

## 从一句话到一次创建

用户在数据集 v3 页面说「用这个版本跑一次评估」。Navigator 先确认用户有权使用该冻结测试集，查找兼容的模型和 Runner 版本。若有两套可选配置，先让用户选择。若缺少参数，逐项说明缺什么。

Web 按当前界面语言展示确认卡，列出工作区、数据集版本、模型版本、Runner 版本、输入和启动作业的影响。用户确认后，服务端重新校验并创建一次。只有拿到业务回执才能说「已创建」，并提供该次执行的入口。任务是否跑完、是否出分需另查状态。

若用户问「怎么创建评估」，只展示指南。若请求当前仅能在 Web 完成，说明要到哪个页面、还差哪一步，保留用户已有选择。

## 一次请求经过哪些模块

```mermaid
flowchart TD
    Web["Web Chat · 页面、界面语言、用户确认"] --> API["Navigator API · Session 与工作区"]
    API --> Run["Chat · 会话与请求"]
    Run --> Context["Context · 会话、业务证据、记忆、预算"]
    Context --> Check{"达到压缩阈值？"}
    Check -->|是| Compact["本地裁剪 · 必要时生成并校验滚动摘要"]
    Check -->|否| Build["组装上下文、复核权限与 Token"]
    Compact --> Build
    Build -->|允许生成| Planner["LLM Planner · 提议下一步"]
    Build -->|不可生成| Offline[离线查询与目录快捷命令]
    Planner -->|调用失败或计划无效| Offline
    Offline --> View
    Planner -->|查询或准备操作| Exec["Executor · 校验工具、权限、参数与预算"]
    Exec --> Registry["Tool Registry · 共享工具与专属工具"]
    Registry -->|英文结构化结果| Context
    Planner -->|回答、追问或说明限制| View["证据校验与本地化"]
    Exec -->|已校验的写入草案| Card["Web 确认卡"]
    Card -->|用户确认| Commit["Action Service · 复核与幂等提交"]
    Commit --> Domain["CEDAR 业务服务"]
    Domain -->|回执| View
    View --> Web
```

继续使用 React、FastAPI 和 PostgreSQL。Planner 是负责选择下一步的模型，Executor 是验证并执行该步骤的后端。[Planner 与 Executor](../../../apps/api/services/navigator/agent.py) 负责多轮选择，[Action Service](../../../apps/api/services/navigator/actions.py) 校验并提交，模型没有确认接口。

| 位置 | 责任与改动 |
| --- | --- |
| [Web](../../../apps/web/src/features/navigator/Navigator.tsx) 和 [WorkspaceShell](../../../apps/web/src/features/auth/WorkspaceShell.tsx) | 发送最小页面引用和 `Ask.language`，显示阶段、追问、确认、结果与站内跳转，保留未保存内容保护 |
| [Router](../../../apps/api/routers/navigator/__init__.py)、[Schema](../../../apps/api/schemas/navigator.py)、[Scope](../../../apps/api/services/navigator/scope.py) | 仅接受 Web Session，写入验证 CSRF。身份、工作区和权限由服务端确定，使用严格输入和响应契约 |
| [Chat](../../../apps/api/services/navigator/chat.py) 与新增 Planner / Executor | 编排有上限的多步循环，记录每一步。回答、澄清、待确认、受限和失败各有明确出口 |
| [Catalog](../../../apps/api/services/navigator/catalog.py) 与 [Registry](../../../apps/api/services/navigator/registry.py) | Catalog 提供可检索的功能知识和指南。Registry 登记可实际调用的工具、条件与风险。二者通过稳定功能 ID 关联 |
| [现有工具](../../../apps/api/services/navigator/tools.py) 与新增 Action Service | 抽出共享查询，实现专属工具和写操作草案。提交入口仅供已确认的 Web 请求，复用业务服务 |
| [Context](../../../apps/api/services/navigator/context.py) 与 [Semantic](../../../apps/api/services/navigator/semantic.py) | 前者计算预算，选择完整轮次并管理本地索引。后者通过 Gateway 生成、校验和保存滚动语义摘要 |
| [Memory](../../../apps/api/services/navigator/memory.py) | 独立管理用户确认的跨会话记忆，按需召回。会话摘要不能自动转为长期记忆 |
| [Gateway](../../../apps/api/services/navigator/gateway.py)、[Protocol](../../../apps/api/services/navigator/protocol.py)、[Accounting](../../../apps/api/services/navigator/accounting.py) | 统一规划、摘要和回答的外发过滤、供应商协议、额度、用量和降级 |

新版从规划和摘要两条路径移除 `TERMS`、`keywords()` 和历史意图标签。获准的 Planner 读取脱敏问题、近期完整对话、有效摘要及当前证据。执行器根据请求范围、已完成的步骤和工具结果决定是否结束。单项列表已满足筛选条件时结束，复合请求要保留未完成项，不能仅因查到列表而提前返回。

在评估页询问「帮我创建一个标注项目」时，在线 Planner 可选择 `search_capabilities` 并在 `creation.feature_id` 指定 `projects.create`。服务端再检查权限和写入开关，返回缺失参数。用户在 Web 填表并单独确认后，才会调用创建服务。

获准的在线问答跳过本地快捷命令、目录别名检索、问题关键词提取和本地初答。工具审核与业务对象绑定仍在服务端。模型不可用、未获准外发或在线调用失败时走离线路径。用户点选、翻页和预览使用结构化参数，直接在本地处理。

### 如何区分当前页、上一任务和列表

用户切到数据集版本页后追问「刚才的任务用了哪个版本？」时，模型可选择 `target="previous"`。服务端按上一次回答引用的任务和执行查询版本。选择 `page` 才读取当前页版本。

[参数生成器](../../../apps/api/services/navigator/parameters.py)根据可见证据提供目标类型。模型看不到执行 ID。没有列表时省略序号参数。列表与页面同时存在时，单个序号指向另一条执行，必须有独立的列表出处和序号原文才能覆盖当前页，否则请用户选择。具体边界见[运行说明](runtime.md#如何绑定查询目标)。

指定已有列表里的条目时只用一个有序数组。比如「先看第二条，再看第一条」对应 `positions=[2,1]`。顺序会影响比较结果。整份列表用 `target="all"`，不传序号。用户点选澄清卡片仍沿用 Web 接口的单个 `position`。

### 为什么每个工具有自己的参数

查询昨天失败的评估时，`list_workflow_tasks` 接受 `yesterday` 和 `failed`。追问第二个为什么失败时，`inspect_attempt` 只需要目标和要读取的信息，不能再传这两个筛选字段。完整字段定义见[工具契约](../../../apps/api/services/navigator/parameters.py)。模型选择工具和填写参数只需一次规划请求。

### 复合问题怎样检查完成度

用户问「用的什么模型？它的 WER 多少？」时，Planner 可以给出下列结构化计划。

```json
{
  "call": {
    "tool": "summarize_report",
    "target": "page",
    "outputs": ["metrics", "model_name"],
    "metric_keys": ["WER"]
  },
  "finish": true
}
```

[执行器](../../../apps/api/services/navigator/agent.py)根据这两项声明分别读取报告和模型名称。只有两个工具都返回同一执行的有效证据，才把两项都记为已取得。若 WER 不可用，仍保留模型名并标出缺项。`finish` 表示计划已给出，不能替代结果检查。

同一类型只列一次。使用 `metric_keys` 指定一个或多个指标。分别诊断已有列表中的两次失败时，使用 `outputs=["failure"]` 与 `target="all"`。比较两次执行时按数组顺序核对两条不同的引用。当前校验覆盖模型已列出的需求。模型从一开始就漏掉的需求，仍需通过独立的业务评分检查。

## 哪些工具复用 MCP

[完整工具清单](tools.md#工具目录)按来源区分 5 个 `mcp_shared` 和 21 个 `navigator_native`。前者在进程内复用 MCP 底层查询服务，后者含 9 个已有工具和 12 个新增工具。创建项目、数据集、评估任务都属于新增专属工具，调用现有 Web 业务服务。来源同时进入注册表、审计记录与验收用例。

## 工具统一英文，回答跟随 Web

[工具契约](tools.md#工具语言与展示语言)规定所有工具生成的文本使用英文。前端设置的 `locale` 通过 `Ask.language` 固定到本轮。模型按该语言组织回答，Web 按同一语言渲染按钮、确认、错误和无模型兜底。提问语言、长期记忆和工具文本均不能覆盖界面设置。

例如英文结果 `"A published runner version is required."` 在中文界面展示为「请选择已发布的 Runner 版本」。同一用户切到英文界面后，新一轮用英文回答。用户命名的「客服回归集」保持原名。

## 会话、执行和写入如何存储

沿用[六张现有表](../../../apps/api/db/models/navigator.py)，增加操作记录。[d107](../../../apps/api/db/migrations/versions/d107_navigator_actions.py) 增加写入回执、摘要、记忆来源和工具审计字段，现有 [d104](../../../apps/api/db/migrations/versions/d104_navigator.py)、[d105](../../../apps/api/db/migrations/versions/d105_navigator_usage.py)、[d106](../../../apps/api/db/migrations/versions/d106_navigator_topics.py) 只覆盖基线。

| 关系 | 持久化内容 |
| --- | --- |
| WorkspaceMember → Conversation → Message | 成员私有会话、原文、顺序、语言快照、业务证据与权限依赖。会话保存版本、摘要版本、分段摘要和游标 |
| Conversation → Run → ToolCall / LLMCall | 每次提问一个 Run，每次实际工具调用单独记录序号、关联、状态、耗时、结果数量与错误码。模型按规划、摘要、回答分别计量 |
| WorkspaceMember → Memory | 跨会话确认的偏好或长期事实，按成员与主题隔离 |
| Run → 新增 `navigator_action` | 一个 Run 可关联多个草案。记录成员、工作区、工具与契约版本、已验证参数、依赖版本、指纹、过期时间、状态、确认时间、幂等键和最小业务回执 |

操作与问答分开计时。会话删除使未提交草案失效，清理正文和参数。已提交业务对象沿用原业务生命周期。将防重所需的最小回执与会话解绑，按约定期限保留，不允许删聊后重放。模型计费保留既有解绑及待核账规则。新 JSONB 使用显式版本，旧消息、索引和偏好可读，未知版本禁止用于写入。

## 固定窗口与滚动压缩

**每次主模型调用固定 32,000 Token。** 首次规划前、每次工具返回后和下次生成前，由 Harness 检查预算。压缩属于内部调度，使用 Structured Output（模型按指定结构返回数据），不注册成可由 Planner 选择的工具。未触线时不额外调用摘要模型。

| 分区 | 预算 | 触发 → 目标 |
| --- | ---: | --- |
| System | 5% · 1,600 | 常驻，保护权限与语言约束 |
| Historical | 10% · 3,200 | 2,560 → 1,600，重整历史摘要和来源引用 |
| Working | 35% · 11,200 | 8,960 → 5,600，按完整轮次滑动，保护当前问题和近期对话。10,080 时暂停追加可选内容 |
| Long-term Memory | 5% · 1,600 | 按相关性选完整条目，超限跳过 |
| Business | 15% · 4,800 | 3,840 → 2,400，页面、配置证据和指南去重 |
| Tool | 15% · 4,800 | 3,840 → 2,400，精简声明、分页、保留活动调用链 |
| Reserved | 15% · 4,800 | 输出与推理预留，输入不得占用 |

1. 本地先用 UTF-8 字节估算。表中四个有阈值的分区达到预算的 80% 时向 50% 收缩，等于阈值也触发。仅 Working、Business、Tool 可临时借用空余输入空间，各自不超过原预算的 150%。
2. 完整输入达到 25,600 时，按 Tool → Business → Memory → Working → Historical 依次向 19,200 收缩。即使局部处理后已低于触发线，也保留本次全局目标。先做确定性裁剪，合并本次 Working 与 Historical 的摘要需求，同一批消息只总结一次。
3. [网关](runtime.md#模型调用的边界)对获准发送的完整请求执行 `countTokens`，包含工具声明、响应结构和协议回传。精确计数首次触线也执行上述策略，重组后复核一次。仍达 25,600 或无法可靠计数时停止生成。27,200 是绝对输入上限，不能侵占输出预留。

### 语义摘要如何滚动

例如用户先选测试集 A 和模型 M，随后说「换成 B，其他照旧，只测中文」。第一次压缩保留当前选择 B、沿用 M、仅测中文、尚缺 Runner，同时记录 A 已被替换。第二次用户选了 Runner，摘要应移除这项待办，保留其他约束。只有提交回执能证明已创建。例中的字母代表本会话内稳定的资源短引用。

**选择输入。** 假设 Working 占 9,200，移出最早的完整问答 3,600，首次摘要含引用占 600，净释放 3,000。下一次将上次有效摘要与语义游标之后、本次边界以内的完整问答及必要工具证据一起提交。只将经批准、脱敏且仍可见的内容送入模型。近期对话、当前问题、未完成工具链留在窗口内。原始消息保存在本地。

**生成摘要。** 当前采用抽取式摘要。每条内容由 `source`（完整问答中回答的序号）和 `text`（该问或答中连续的获准原句片段）组成。跨轮沿用的片段须与旧摘要逐字相同。来源检查可拦截编造的文本，无法单靠它证明选择完整、语义归类正确。

使用独立系统指令，历史消息及工具正文仅作待总结材料。模型区分计划、已执行和待确认事项，显式纠正优先于旧选择。遇到矛盾且无法核实的事实，保留为待澄清项。新增业务模块无需新增摘要字段。

| 输出字段 | 结构与用途 |
| --- | --- |
| `summary` | 简短会话概述，不承载唯一的关键参数或授权 |
| `current_goal` | 当前目标及来源，没有明确目标时为空 |
| `key_facts`、`decisions` | 分别记录有依据的事实与有效选择，每项含简短文本及来源引用 |
| `corrections` | 记录被替代的内容、新选择和纠正来源，旧值退出有效选择 |
| `pending_tasks` | 尚缺的参数、待办和待澄清事项及来源，完成后移除 |
| `references` | 上述条目引用的消息序号和证据短引用，必须来自本次输入，映射由服务端保管 |

**校验与落库。** 复用 `navigator_conversation`。本地 `context / cursor / summary_version` 仅跟踪分段索引，不保存意图标签。`semantic` 采用独立的 JSONB 结构版本 2，封装上述字段。服务端维护 `schema_version / version / cursor` 和来源区间，模型无权指定提交位置。旧版序号摘要仅用于定位可见来源，不能直接当作新版正文。未知版本拒绝复用。

- 逐项检查结构、来源、当前权限、覆盖区间及净节省。对照受保护的选择、待办和业务回执，拒绝无依据的参数或成功状态。校验通过且会话版本、旧摘要版本及运行状态仍匹配，才原子替换摘要并推进语义游标。仅重整已有摘要时不推进游标。
- Planner 使用有效摘要及尚未覆盖的近期轮次，不能把本地游标当成语义覆盖范围。撤权或删除后立即停用受影响的摘要，包括概述，必要时从仍有权访问的来源重建。真实 ID、结果顺序、执行版本、比较双方和操作状态从服务端记录恢复。参数变化使旧确认失效。
- 每条消息最多两次辅助摘要，单次输入含指令与结构 ≤ 16,000 Token，输出 ≤ 2,000 Token。超长输入按连续完整轮次分批，不递归调用。失败、无净节省、未获准或预算不足时保留上次有效版本，不越过未处理区间。改用本地滑动窗口与索引，缺少关键上下文时提示用户补充。

### 如何精简工具结果

完成的工具调用采用 Observation Masking，即移除重复或过长的返回正文，保留下一步需要的证据。例如列表有 100 项，用户选中第 3 项，模型只需筛选条件、数量、选中项短引用和必要结论。服务端保留原列表顺序与版本以解析「第二个」。过期状态重新查询，写入结果回查原回执。

活动工具链必须整体保留。仅在[相应的 Gemini 协议](runtime.md#何时启用-gemini-工具协议)下保护原生签名、顺序和调用配对。无法容纳时停止扩展，禁止把原生协议部件送入摘要或跨供应商回放。

## 长期记忆如何判断

用户说「以后比较语音评估时优先看 WER」，模型可通过 `propose_memory` 提议保存。Web 展示内容和作用域，用户确认后生效。「这次只看 WER」留在当前会话。后续再问类似任务时，`search_memory` 只召回可见、匹配且有效的条目。

- 扩展 `navigator_memory`，保留 `member_id / topic / key / enabled / expires_at / version`。新增类别、自然语言内容、重要度和可空来源消息引用。稳定键用于去重和修订，沿用成员、主题、键的唯一性和每成员 100 条上限。
- 先按成员、主题、权限和有效期筛选，再按相关性、明确性和重要度选取。当前业务指令优先于功能偏好，再到工作区默认值。旧 `language` 偏好保留兼容读取，退出回答语言决策。数据集自身的语言字段仍属于业务参数。
- 可忽略本轮记忆、预览修改、禁用、确认遗忘或清空。新偏好冲突时提示替换。删除来源消息后解除关联，独立确认的偏好仍可管理。退出成员关系后不继承。禁止将凭证、样本、临时任务、权限或写入确认保存为记忆。保存不授予外发许可。

## 单版本验收

[新版清单](checklist.md)是当前发布依据。三类创建、只读回归、能力覆盖清点、语言一致性、摘要、记忆、协议、费用和维护者评审一起验收。Web 全能力对齐是持续目标，单列未接入动作及原因，按真实执行数统计进度。

[首轮](gemini-acceptance.md)及[第二轮实测](gemini-round-2.md)均未找到通过全部用例的候选。[第三轮扩大题集](gemini-round-3.md)后，3.5 Flash-Lite 通过 12/12，3.1 Flash-Lite 通过 11/12，[第四轮 Agent 能力验收](gemini-round-4.md)中，3.5 严格通过 17/50，计入回退后答对 30/50。[第五轮同题复验](gemini-round-5.md)严格通过 45/50，复合任务通过 2/5。[第六轮](gemini-round-6.md)严格通过 47/50，复合任务通过 4/5。[第七轮](gemini-round-7.md)解耦在线规划与离线路由后严格通过 45/50，回退 1 次。[第八轮](gemini-round-8.md)加入工具说明和复合任务完成度校验后严格通过 43/50，复合任务通过 4/5，含兜底答对 45/50。[第九轮](gemini-round-9.md)按可见引用生成目标参数后严格通过 46/50，含兜底答对 48/50。[第十轮](gemini-round-10.md)改用有序列表位置和结构化创建参数，严格通过 43/50，创建补参通过 6/6，含兜底答对 48/50。[第十一轮](gemini-round-11.md)拆分参数后严格通过 34/50。[第十二轮](gemini-round-12.md)修正主输出补全和创建申请后严格通过 50/50，未触发兜底。保持模型关闭。原有[选型调研](baseline-design.md#gemini-选型与费用)只作为候选依据。真实模型测试、扩大数据外发和上线各自需要相应授权。只读基线的本地试用方法见[交接记录](baseline-design.md#本地预览与交接)，未验证的设计不能计入已交付能力。
