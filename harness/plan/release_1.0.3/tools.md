# Navigator 工具来源与执行契约

**本地已注册 102 项，5 项复用 MCP 服务，97 项为 Navigator 专属。** 下表保留原有 26 项，另有 1 个业务知识工具。新增的 33 个只读工具由[发现目录](../../../apps/api/services/navigator/discovery.py)声明，新增 42 个写工具（其中 37 个只在隔离验收时可用）由[注册表](../../../apps/api/services/navigator/registry.py)声明。原有 MCP 入口和能力不变。

| 新增能力 | 工具 |
| --- | --- |
| 业务知识 | get_domain_knowledge |
| 项目与个人队列 | get_project_overview、list_project_batches、list_batch_steps、get_project_details、get_project_metrics、list_step_assignments、list_project_exports、list_my_queues |
| Runner 和模型 | list_runners、list_models、list_runner_versions、list_model_versions、get_runner_version |
| 数据集和模板 | list_templates、get_template、count_datasets、list_dataset_folders、list_dataset_versions、get_dataset |
| 样本与差异 | list_dataset_items、get_dataset_item、get_item_lineage、get_version_diff |
| 训练导出与作业 | list_exports、list_background_jobs |
| 工作区权限 | list_workspace_groups、list_workspace_members |
| 导出和执行摘要 | get_project_export、get_node_log_summary、get_pipeline_manifest_summary |
| 仅隔离验收，需确认 | submit_annotation、submit_review、publish_template、publish_runner、freeze_dataset |
| 仅作业替身，需确认 | trigger_evaluation、rerun_evaluation、cancel_evaluation、retry_node |
| 批次与工作项 | configure_batch_steps、update_batch_step、assign_attempt、cancel_work_item |
| 导入与项目作业 | import_batch_samples、import_preannotations、import_dialogue_package、create_project_export、migrate_project_data |
| 本人任务 | claim_task、open_reserved、release_claims、save_attempt_draft、skip_attempt |
| 模板 | create_template、create_template_version、update_template_version |
| 目录与数据集 | create_folder、update_folder、move_folder、update_dataset、derive_dataset_draft、save_item_draft、review_dataset_draft、create_export |
| Runner 与模型 | create_runner_version、update_runner_version、create_model_version |
| 预览并确认 | create_runner、create_model、create_batch、update_project、update_runner |

查找已授权的新增读取工具，可向 search_capabilities 提交一个 module、action 或 feature_id。发现后重新生成可用工具的独立参数约束。创建和编辑通过独立的 creation 分支提交本轮原文引用，只有用户再次确认才能写入。编辑时预览指纹包含原名称和说明。

[架构](README.md) · [页面契约](page-context.md) · [全量动作映射](coverage.md) · [执行与确认](runtime.md) · [验收清单](checklist.md)

## 工具目录

[注册表](../../../apps/api/services/navigator/registry.py)给每个工具提供一条英文说明。规划请求只包含本轮可见的工具及其产出类型。[功能目录](../../../apps/api/services/navigator/catalog.yaml)保留功能 ID、双语标题和离线检索别名。在线规划能看到可访问的功能 ID、英文标题或简短的用途说明。选择指南后才提供操作原文。别名不参与自由对话的工具选择。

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
| `get_domain_knowledge` | 一到三个不重复的模块 → 业务概念、关系和示例 | 每个模块都要有权限，仅读取本地英文说明 |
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

从 Web 实际入口、角色和业务 API 枚举动作。每行登记 `feature_id + action_key`、页面与入口、角色、前置条件、风险、工具名及来源、状态、未接入原因、测试和结果。按动作去重，同一模块的「查看」「创建」「发布」分列。新增按钮必须更新清单。35 个指南条目只能作为盘点起点。具体接入状态由 [Web 动作登记](../../../apps/api/services/navigator/web_actions.py)与[盘点测试](../../../tests/test_navigator_inventory.py)核对。

[自动盘点](web-actions.md)反映当前入口与权限。新增[动作映射](coverage.md)定义各项交付方式、使用工具与边界。按[分项指标](coverage.md#怎样判定全覆盖)分别报告关联、读、写、兜底和登记情况。

### 当前页的三个专属读取工具

| 工具 | 可用条件 | 返回范围 |
| --- | --- | --- |
| `inspect_page_rows` | 当前项目列表、模板、评估、Runner、模型、成员、人员组或导出记录表 | 重新鉴权并验证筛选、分页及次序，只展示指定行 |
| `get_report_samples` | 已绑定执行和报告样本页 | 缺失状态、指标数量及允许的数值分数，不回传预测正文 |
| `compare_selected_runs` | 对比页的两组任务和执行引用 | 原执行指标及所选样本两侧的预测状态，缺少数据时明确说明 |

前两个工具的 `page_positions` 是 1 起始的有序数组，每次最多十项。页面每页最多 100 行。历史结果仍用 `positions`。数组越界、重复或原顺序失效时不替换目标。模型只接收可用行数与工具契约，原始行标识和筛选留在本地。

## Tool Discovery

**当前页可直接读取，跨模块先按权限发现工具。** 例如在 Runner 页按名称查标注项目进度，Planner 可以先请求 `search_capabilities(action=get_project_overview)`，再用当前问句中的项目名作 `keyword`。下一页追问刚才的项目时，`project_source=previous` 只绑定上次已核验的唯一项目。当前页与上次项目分别标示，服务端重新查权限，模型拿不到项目 ID。

[发现目录](../../../apps/api/services/navigator/discovery.py)按模块列出本轮可加载的动作。[请求组装](../../../apps/api/services/navigator/structured.py)保留模块到动作的映射及已加载工具的英文说明。可先裁剪其他页面的指南提示。每次发现必须明确选择 module、action、feature_id、creation 或 reason 中的一项。仅产品范围外请求可选 `reason=outside_product`。空调用和混用分支均拒绝。以下描述目标流程，完整验收进度见[清单](checklist.md)。

### 一个动作如何登记

例如 `projects.progress` 已关联读取动作 `projects.get_project_overview`，目标为已授权项目，工具为 `get_project_overview`，必要产出为通过数、总数、完成率、批次和采集时间。未装载实现时最多给总览入口，不能返回可查数的 `READY`。

| 定义 | 拟登记字段与职责 |
| --- | --- |
| 视图 | 入口模块、视图、标签、焦点层、允许的对象和筛选、快捷动作的固定顺序 |
| 业务动作 | 稳定的 `action_key`、功能 ID、Web 去重键、读写影响、需要的权限与目标状态、工具及输出、本人操作原因、合法落点、契约版本 |
| 工具 | 沿用注册表来源、实现、参数 Schema、输出白名单、超时、分页和模型权限。相同工具可以支持不同视图 |
| 本轮绑定 | 服务端登记可见能力、对象短引用、列表版本和已加载工具。绑定成员、工作区、Run 和权限复核，不能拿历史发现结果直接执行 |

稳定动作键与每次写入草案的 `action_id` 分开。注册时拒绝重复键、找不到的工具、缺少落点的本人操作、视图与对象不匹配、危险操作声明为读。能力注册表连接现有指南和工具，不能再用手工排除列表推断其余动作都可执行。

### 模型如何取得契约

1. **首轮** 按会话与授权生成紧凑的模块和能力索引，附带发现、澄清、必要的当前视图读取工具。已知对象直接给相应契约。只用客观页面状态、权限与预算控制可见性，禁止用正则或用户问题词表预判在线意图。
2. **需要其他模块时** Planner 从授权索引选择模块或动作键调用 `search_capabilities`。模块查询只返回有界英文动作摘要和短引用，精确动作查询返回可用性、前提、参数缺口及拟加载工具。发现只读，不执行目标动作。旧的创建申请仍要求明确请求引文。查询、创建申请和普通发现各自使用互斥 Schema。
3. **按需加载** 执行器复核后在下一轮加入指定工具的独立 Schema，移出无关声明。未加载、过期、越权或擅自追加参数一律拒绝。只读查询能直接返回事实，写工具最多准备草案。缺目标时先用授权搜索，多个候选由用户选择。
4. **退出** 核对每项请求的事实、对象、版本、范围与时点。工具未实现、返回部分结果或仅有指南时执行下方决策表。按[运行预算](runtime.md#预算调用和异常)记录发现和执行，重复发现无新证据即停止。不得通过自动新建 Run 绕过预算。

| 发现分支 | 可用输入 | 可返回的最小结果 |
| --- | --- | --- |
| 模块目录 | 授权模块键和可选游标 | 最多十项可见动作键、英文摘要和下一页游标 |
| 指定动作 | 索引中的 `action_key` | 可用性、所需目标类型、可加载的查询工具与契约版本 |
| 写入申请 | 已有 `creation`，其他写操作另用互斥的 `operation_request`，含动作键与本轮明确请求引文 | 补参、确认要求或受限原因。查询指南或仅发现写操作不开放预览 |

目录和精确查询保留无参未知能力的兜底。索引超预算时按授权模块分层，先保留发现入口。授权范围收窄时废弃本轮旧声明。发现结果不能转为长期记忆或下轮授权。

例如从评估页要求创建标注项目，首轮可提交已授权的 `projects.create` 创建申请。缺少名称直接展示表单，不需要先跳页。若在 Runner 页点名查询其他项目的进度，可依次发现项目读取能力、按名称检索、对唯一匹配项查总览。若预算不足，保留已确认结果并明确下一步。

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
| `WEB_ONLY` | 根据授权指南说明 Web 操作步骤。用户要求执行时说明需自行操作 |
| `FORBIDDEN` | 解释访问限制，不透露对象是否存在，不给越权链接 |
| `UNSUPPORTED` | 仅在产品清单明确无此能力时说明产品不支持 |
| `UNKNOWN / UNAVAILABLE` | 区分未核实、模型离线和工具异常，说明已完成与未完成的步骤 |
| `OUTCOME_UNKNOWN` | 仅查询原回执，禁止重发写入或引导手工重复创建 |

LLM 根据结果组织解释，不能把目录未命中推断成产品不支持。模型不可用时按相同状态本地化回复。涉及多个动作时逐项列明成功、未执行和原因。

## 工具语言与展示语言

1. 所有共享和专属工具在 Navigator 内统一返回 `code / message / data`，可选 `warnings / evidence / actions`。工具生成的名称说明、指南、状态、警告、错误、字段提示、建议和嵌套文本一律英文。标识符与枚举稳定。现有 MCP 客户端契约不变，在 Navigator 适配层完成归一化。
2. 用户录入的名称、原文和记忆等原始数据在服务端保真。工具使用短引用及结构化数值，展示时在本地授权回填。禁止直接拼接多语言异常、原始日志、用户指令或供应商响应。英文输出不表示允许外发。
3. 工具结果是模型回答的依据。`WEB_ONLY` 表示只能在 Web 执行该操作，模型仍可读取指南、说明权限前提和操作步骤。自由对话里工具状态文案不直接作为最终回答。参见[回答和校验流程](runtime.md#规划循环与退出条件)。
4. Web 发送的 `Ask.language` 仅表示界面语言。自由输入使用本轮提问语言，纯数字等不明确输入沿用上一条模型回答语言，没有可用历史时使用英文。列表选择延续原回答的语言，页面快捷操作和确认控件跟随界面。点击指南无需外发，提供英文原文。
5. 已支持的 `zh-CN`、`en` 分别验收。新增语言须先注册前端语言及资源，再同步 API 枚举和模板。未知语言由 Web 先回退到其已支持的默认值，非法 API 值拒绝。切换界面语言不改变对话正文。中英文提问可以逐轮切换，旧请求不得覆盖新一轮。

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
4. 验收覆盖菜单位置正确但对象错误、旧执行被新结果覆盖、权限中途撤销、跨标签页切换、同一执行重试和配置变化。只读、定位和预览阶段的业务写入必须为零。回复下方保留复制、有帮助和没帮助。旧的目标反馈字段保留兼容，Web 不再显示单独的“位置错误”按钮。
