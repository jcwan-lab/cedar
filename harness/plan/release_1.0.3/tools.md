# Navigator 工具来源与执行契约

**当前 26 个工具中，5 个复用 MCP 同名工具的底层服务，21 个是 Navigator 专属。** 专属工具含 9 个原有查询、9 个新增辅助工具及 3 个创建操作。下表是当前注册清单，不能用同名、同模块或复用 Web 接口推断 MCP 支持情况。

[架构](README.md) · [执行与确认](runtime.md) · [验收清单](checklist.md)

## 工具目录

[注册表](../../../apps/api/services/navigator/registry.py)给每个工具提供一条英文说明。规划请求只包含本轮可见的工具及其产出类型。[功能目录](../../../apps/api/services/navigator/catalog.yaml)保留功能 ID、双语标题和离线检索别名。在线规划仅使用当前可见的功能 ID，不根据别名决定工具。

注册表必须分开记录 `origin`（`mcp_shared` 或 `navigator_native`）、`implementation`（服务入口）、`effect`（读取、导航建议、记忆提议或业务写入草案）、`model_access`（可调用、仅准备、禁止）和版本。来源与本次开发状态独立。每次调用审计保留工具名、来源与版本，禁止模型指定来源或切换实现。

### 复用 MCP 的五个只读工具

[MCP 工具目录](../../../apps/mcp/tools/__init__.py)有六个只读定义，默认启用 `inspect_attempt`。Navigator 通过[共享 Service](../../../apps/api/services/agent_tools)进程内复用以下五个，入口和结果投影各自维护。`list_workspaces` 留在 MCP，Navigator 绑定当前 Web 工作区，不提供跨区发现。MCP 写入与管理注册集保持为空，联调仅限本机。

| 工具 · 均为 `mcp_shared` | 共享实现 | Navigator 适配及验收重点 |
| --- | --- | --- |
| `list_workflow_tasks` | [任务列表](../../../apps/api/services/agent_tools/list_workflow_tasks.py) | 按时间、状态和权限分页，冻结原始列表顺序、任务和执行号 |
| `inspect_attempt` | [执行诊断](../../../apps/api/services/agent_tools/inspect_attempt.py) | 绑定指定执行，保留缺失预测等证据，禁止偷换最新执行 |
| `summarize_report` | [报告](../../../apps/api/services/agent_tools/reports.py) | 保留指标、单位、覆盖率和缺失值 |
| `compare_runs` | [比较](../../../apps/api/services/agent_tools/reports.py) | 双方独立鉴权，最新执行与引用不符时分别取指定摘要，不声称可比 |
| `trace_version` | [溯源](../../../apps/api/services/agent_tools/discovery.py) | 只展示可见父版本、来源和修订，跳项目另验权限 |

### Navigator 已有的九个专属工具

以下均为 `navigator_native`。复用现有业务查询不会改变工具归属。需将现有按语言拼接的描述移到展示层。

| 工具 | 输入与输出 | 权限和落点 |
| --- | --- | --- |
| `search_features` | 问题、页面 → 功能 ID 和英文说明 | 按成员、模块或角色过滤，返回合法入口 |
| `get_feature_guide` | 功能 ID → 英文步骤、前提及相关功能 | 再次验证可见性，打开指南或模块 |
| `search_projects` | 关键词、游标 → 可见项目 | 按项目管理权或[参与角色](../../../apps/api/services/workflow/tasks_view.py)过滤，区分项目管理和我的任务 |
| `list_my_tasks` | 领取状态、游标 → 本人进行中或预留记录 | 成员资格与本人租约，新增分页和最小字段查询，只定位列表行 |
| `search_datasets` | 名称、用途、游标 → 数据集与版本 | 数据集模块与目录权限，在[现有查询](../../../apps/api/services/datasets/regression.py)上补名称过滤，先过滤再分页 |
| `get_dataset_version` | 版本引用 → 版本、用途和成员数 | 查可见版本，定位冻结版本详情 |
| `get_evaluation_context` | 任务与执行引用 → 模型名称或 Runner 与输入配置 | 评估与目录权限，新增快照字段白名单，数据集跳转另验权限 |
| `get_pipeline_snapshot` | 任务与执行引用 → 阶段、节点状态及观察时间 | 评估与目录权限，使用[只读快照](../../../apps/api/routers/evaluations/ws.py)，排除日志、YAML 和节点原始消息 |
| `inspect_background_job` | 作业引用 → 当前状态、脱敏失败类别 | 显式复用[作业路由的成员校验](../../../apps/api/routers/jobs/jobs.py)，再按工作区[查询作业](../../../apps/api/services/jobs/query.py)，打开已有时间线，不触发重试 |

### Navigator 新增的九个专属辅助工具

| 工具 · 均为 `navigator_native` | 效果 | 输入和返回 |
| --- | --- | --- |
| `resolve_reference` | 读取 | 页面与历史记录冲突或缺少目标时返回 `AMBIGUOUS`，保留可供用户选择的授权引用，不代选 |
| `search_capabilities` | 读取 | 意图或功能 ID → 当前支持程度、必要条件、可用工具和安全入口 |
| `get_page_context` | 读取 | 当前页引用 → 服务端复核的页面类型、焦点和版本短引用 |
| `navigate_to` | 导航建议 | 功能或证据引用 → 站内动作，用户点击后 Web 再校验，不允许任意 URL |
| `search_memory` | 读取 | 当前主题和目标 → 有效偏好引用及允许使用的最少信息 |
| `propose_memory` | 记忆提议 | 候选内容、主题和来源 → 待确认新增或替换，无直接保存 |
| `forget_memory` | 记忆提议 | 记忆引用和版本 → 待确认删除，不允许一次模型调用清空 |
| `list_evaluation_options` | 读取 | 测试集版本 → 合法模型、已发布 Runner 版本、兼容性及必填输入 |
| `list_dataset_options` | 读取 | 目录或名称条件 → 可用目录、默认模板及可选模板 |

### Navigator 新增的三个写入工具

三项均为 `navigator_native`，复用 Web 的业务服务。模型仅可准备操作，确认和提交由 Web 与服务端完成。共用 Web 的模块准入、参数 Schema 和业务校验，禁止绕过 Router 中的授权检查。

| 工具 | Web 契约和实现 | 校验、影响和回执 |
| --- | --- | --- |
| `create_project` | [项目入口](../../../apps/api/routers/projects/projects.py) · [服务](../../../apps/api/services/templates.py) | 名称必填，描述可选。创建一个标注项目，返回项目引用，不自动创建批次或分配人员 |
| `create_dataset` | [数据集入口](../../../apps/api/routers/datasets/datasets.py) · [服务](../../../apps/api/services/datasets/regression.py) | 需要名称和可写目录。显式模板优先，否则取目录模板，缺失则追问。确认模板与数据语言，返回数据集引用，不自动冻结版本 |
| `create_evaluation_run` | [评估入口](../../../apps/api/routers/evaluations/runs.py) · [服务](../../../apps/api/services/evaluation/runs.py) | 固定 `dataset_version_id / model_version_id / runner_version_id / inputs`。验证 test 版本、目录、Runner 发布状态、模板与模型兼容性。说明将排队执行并可能消耗资源，返回任务、执行和入队状态 |

### Web 操作覆盖如何统计

从 Web 实际入口、角色和业务 API 枚举动作。每行登记 `feature_id + action_id`、页面与入口、角色、前置条件、风险、工具名及来源、状态、未接入原因、测试和结果。按动作去重，同一模块的「查看」「创建」「发布」分列。新增按钮必须更新清单。31 个指南条目只能作为盘点起点。

[自动盘点](web-actions.md)按入口列出当前接入情况和权限前提，排除自动事件和未调用的客户端函数，合并同一业务动作的多个入口。下表举例说明。

| 页面 | 本版要求 | 仍需逐操作核对的例子 |
| --- | --- | --- |
| 项目、数据集、模型评估 | 三项创建可执行，保留原有定位和诊断 | 建批次、冻结、重跑 |
| 我的任务、模板、Runner | 保留已有读取和引导 | 领取、提交、发布 |
| 导出、后台作业、权限管理 | 保留可见入口和状态检查 | 生成导出、重试、授权 |

**执行覆盖率**按经验证可在 Chat 完成的动作数除以同一角色可在 Web 完成的动作数。单列只读和写入，Web 引导不计入分子。最终目标为 100%。**登记覆盖率**要求本版 100%，未知项显式待查。每次回归记录界面版本、角色、分子、分母及缺口清单。

## 能力发现与兜底

在数据集版本页要求发起评估时，即使还没选模型，也可申请补参。模型的[创建参数](../../../apps/api/services/navigator/parameters.py)示例如下。

```json
{
  "call": {
    "tool": "search_capabilities",
    "creation": {
      "feature_id": "evaluations.create",
      "request_quote": "用这个版本发起评估"
    }
  },
  "finish": true
}
```

`creation` 只供 `search_capabilities` 使用。两个字段均必填，不能混入同层功能 ID、查询目标或诊断事实。功能 ID 来自当前可见功能和获准创建操作的交集。写入关闭或无可用创建能力时，生成的 Schema 省略该对象。

服务端核对引文是否出自本轮审核后的问题。引文不匹配就请求澄清。引文只说明请求来源，无法单独证明语义或授权写入。指南使用 `call.feature_id`，预览与确认仍走 Web 原有流程。

Planner 可主动调用 `search_capabilities`。执行器在每次调用前用相同策略复核。只返回当前用户允许知道的元数据，`product_supported`、`navigator_supported` 和 `permission_granted` 分开判断，无法确认时允许为空。禁止通过探测暴露不可见对象。

```json
{
  "code": "MISSING_INPUT",
  "message": "Select a published runner version.",
  "data": {
      "request_quote": "用这个版本发起评估"
    "product_supported": true,
    "navigator_supported": true,
    "permission_granted": true,
    "tool": "create_evaluation_run",
    "missing_parameters": ["runner_version_id"],
    "confirmation_required": true
  }
}
```

| 后端判定 | 对用户的处理 |
| --- | --- |
| `READY` | 查询可执行，写入只生成预览 |
| `MISSING_INPUT / AMBIGUOUS` | 追问缺失项或列出可见候选，不猜默认对象 |
| `WEB_ONLY` | 说明 Chat 尚未接入，给出授权站内入口和下一步 |
| `FORBIDDEN` | 解释访问限制，不透露对象是否存在，不给越权链接 |
| `UNSUPPORTED` | 仅在产品清单明确无此能力时说明产品不支持 |
| `UNKNOWN / UNAVAILABLE` | 区分未核实、模型离线和工具异常，说明已完成与未完成的步骤 |
| `OUTCOME_UNKNOWN` | 仅查询原回执，禁止重发写入或引导手工重复创建 |

LLM 根据结果组织解释，不能把目录未命中推断成产品不支持。模型不可用时按相同状态本地化回复。涉及多个动作时逐项列明成功、未执行和原因。

## 工具语言与展示语言

1. 所有共享和专属工具在 Navigator 内统一返回 `code / message / data`，可选 `warnings / evidence / actions`。工具生成的名称说明、指南、状态、警告、错误、字段提示、建议和嵌套文本一律英文。标识符与枚举稳定。现有 MCP 客户端契约不变，在 Navigator 适配层完成归一化。
2. 用户录入的名称、原文和记忆等原始数据在服务端保真。工具使用短引用及结构化数值，展示时在本地授权回填。禁止直接拼接多语言异常、原始日志、用户指令或供应商响应。英文输出不表示允许外发。
3. Web 在发送时固定 `locale → Ask.language`。后端在工具执行后按该语言组织回答，界面用同一语言的 i18n 资源渲染确认、按钮、进度、指南、错误与离线兜底。工具不接收展示语言来选择输出。模型语言不符时用可信模板回退，不直出内部英文消息。
4. 已支持的 `zh-CN`、`en` 分别验收。新增语言须先注册前端语言及资源，再同步 API 枚举和模板。未知语言由 Web 先回退到其已支持的默认值，非法 API 值拒绝。切换语言后新请求按新设置，历史正文保持原语言，旧请求不得覆盖新一轮。

## 入口权限及工作区切换


- 仅接受 Web Session。现有 [get_current_auth](../../../apps/api/core/deps.py) 也识别 CLI Bearer，Navigator 需进一步限制客户端类型，写请求保留 CSRF 校验。模型不能指定用户或工作区。
- 请求路径、活动 Session、当前成员关系、会话和资源须在同一工作区。另一标签页更改活动工作区时，旧请求返回工作区冲突，Web 刷新身份、清空旧面板，不静默改查其他工作区。[前端默认选择](../../../apps/web/src/features/auth/WorkspaceShell.tsx)与服务端活动工作区不一致时先同步。
- [移除成员](../../../apps/api/services/access.py) 会删除成员关系。对话及记忆记录创建时的 WorkspaceMember ID。退出成员关系后立即失效，重新加入获得新成员 ID，默认不恢复原记录。失效记录按部署保留策略清理。
- 在读取历史、调用工具、发送模型请求或计数、返回答案以及打开目标时分别复查会话、资源归属、目录权限和模块权限。撤权时丢弃未发送内容和迟到回复。先前已经送往供应商的内容无法由本地撤权收回。

所有条目必须注册严格输入和输出 Schema、权限策略、允许外发的字段、结果上限、超时、并行策略与导航动作。未注册字段不外发。默认串行、单次查询限时 5 秒、列表每页最多 10 条、单项工具结果建议不超过 1,200 Token。工具预算含声明和协议开销。确有独立查询时才允许并行，各自独立数据库会话，合计仍受同一 Run 的预算约束。

### 证据与历史配置

每条证据记录来源工具、工作区、资源类型、任务和执行引用、采集时间、业务版本、权限依赖及允许展示的最小字段。区分原始提交快照、指定时间的观测值和实时查询。历史引用保留来源消息和列表顺序。只在用户能访问的界面回填真实名称和 ID。

[创建时的 request_snapshot](../../../apps/api/services/evaluation/runs.py) 记录最初的输入。[节点重试](../../../apps/api/services/evaluation/pipeline.py) 可能覆盖当前输入并沿用原执行 ID。重复查询同一 ID 也可能观察到不同状态。显示采集时间，不能把当前输入当作历史执行的参数。证据不足时明确说缺什么，不能把缺预测直接归因于模型超时。

### 点击结果怎样验证

1. 模块、只读详情、状态快照和列表定位各自定义允许的目标。前端校验动作类型、工作区、对象与页签，重新检查访问权和未保存保护。只有目标加载完成且对象、执行和版本吻合，才记为成功。
2. 模型评估用 [getEvaluationPipeline](../../../apps/web/src/core/api/evaluation.ts) 查看指定执行。禁止自动提交、重试和状态同步。结果同时返回时按工作区、任务、执行和请求序号丢弃过期数据。
3. [预留任务](../../../apps/api/services/workflow/claiming.py) 打开后可能变为进行中。Navigator 只定位列表，不调用 openReserved、不启动续租。数据集定位到已选版本，不能自动派生草稿、取得编辑锁或丢弃未保存修改。
4. 验收覆盖菜单位置正确但对象错误、旧执行被新结果覆盖、权限中途撤销、跨标签页切换、同一执行重试和配置变化。只读、定位和预览阶段的业务写入必须为零。允许用户对单次回答标记已解决、未解决、位置错误或内容不准确。
