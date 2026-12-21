# CEDAR MCP 工具清单

**1.0.2 首批 6 个只读工具已通过本地集成测试，目前只有 `inspect_attempt` 可通过 stdio 和本机 Streamable HTTP 调用。** 首次外部 Agent 远程会话只验收这一个工具。远程 HTTPS 与授权联调待验收，其余五项只在测试中注册。

[服务端注册清单](../../../apps/mcp/tools/__init__.py)决定实际开放范围。[MCP 架构](../../architecture/mcp.md)说明新增工具的步骤。[API 逐项映射](#api-逐项映射)覆盖 126 个 HTTP 操作和 2 个 WebSocket 入口。

## P0 · 首批六个只读工具

| 顺序 | 业务模块 | Tool | 用户要解决的问题 | 状态 |
| --- | --- | --- | --- | --- |
| 1 | 评估 | `inspect_attempt` | 这次评估失败时，哪些样本缺少预测？ | 本地已注册，远程待验收 |
| 2 | 工作区 | `list_workspaces` | 我能访问哪些工作区？ | 本地已验证，待注册 |
| 3 | 工作流 | `list_workflow_tasks` | 昨天创建的评估中，哪些目前失败了？ | 本地已验证，待注册 |
| 4 | 评估 | `summarize_report` | 这次执行的分数和覆盖率是多少？ | 本地已验证，待注册 |
| 5 | 数据集 | `trace_version` | 这次评估用了哪版数据，来源是什么？ | 本地已验证，待注册 |
| 6 | 评估 | `compare_runs` | 两个模型的结果可比吗，哪些指标改善了？ | 本地已验证，待注册 |

### 从用户问题走到工具调用

**现在可以验收**　用户提供工作区、评估任务和第一次执行的 ID，询问「重跑已经成功，第一次为什么没出分？」。调用 `inspect_attempt` 并传入旧执行 ID。若返回工作流成功、产物校验失败及缺失键 `utt-002`，可以指出这条预测缺失，不能推断模型超时。

**六项开放后**　用户问「昨天创建的 ASR 评估里，失败的那次缺了哪些预测？用的是哪版数据？」。按以下顺序查找，已知 ID 时跳过对应步骤。

1. 调用 `list_workspaces` 确定工作区。多个工作区都可能匹配时，请用户选择。
2. 调用 `list_workflow_tasks`，指定 `type="evaluation"` 和 `status="failed"`，按用户时区换算昨天的时间范围，筛选当前失败的任务。若有多个候选，展示创建时间、模型和 Runner 名称让用户选择。
3. 若 `latest_attempt_id` 为空，说明尚无可定位的执行。否则调用 `inspect_attempt`，直接传入 `task_id`，将 `latest_attempt_id` 传给 `attempt_id`。即使查询期间又发起重跑，也只解释刚才选中的执行。
4. 若有数据集权限，把该任务的 `dataset_version_id` 作为 `version_id` 传给 `trace_version`。拒绝访问时停止追溯，保留已授权的诊断结果。

## 工具输入与输出

除 `list_workspaces` 外均必填 `workspace_id`。所有 ID 使用 UUID，表中 `?` 表示可选。用户身份来自服务端认证，工具不接受 `user_id` 或凭据。

| 工具 | 其余输入 | 最小输出 |
| --- | --- | --- |
| `inspect_attempt` | `task_id`、`attempt_id?` | 任务类型和 ID、执行 ID 与序号、状态、Argo 阶段、错误码、告警数、缺预测数、最多 10 个去重样本键、证据不足标志 |
| `list_workspaces` | `limit?`、`offset?` | `items` 包含本人的工作区 ID、名称、slug 和可用模块，另附 `next_offset` |
| `list_workflow_tasks` | `type="evaluation"`、`status?`、`created_from?`、`created_before?`、`query?`、`limit?`、`offset?` | `items` 每条含 `task_id`、`type`、`latest_attempt_id`、状态、创建时间、模型名、Runner 名和获准读取的数据集版本 ID，另附 `next_offset` |
| `summarize_report` | `task_id`、`attempt_id?` | 选中的执行 ID、冻结数据集版本 ID、指标值与单位、覆盖统计、异常总数及最多 10 个异常键 |
| `trace_version` | `version_id` | 可见的数据集、冻结版本、父版本、来源与修订引用 |
| `compare_runs` | `baseline_task_id`、`candidate_task_id` | 双方最新执行 ID、可比性、差异原因、指标方向和增减值 |

### 如何使用返回值

- 诊断和摘要使用同一组 ID。兼容旧参数 `run_id`，同一次调用中只能使用一种任务 ID 写法。诊断响应中的 `task_id` 和 `run_id` 相同。
- `summarize_report` 的覆盖率是成功执行中非空预测命中的冻结样本数除以冻结成员数。缺行和空预测都算异常。执行未成功或分母为零时覆盖率为 `null`。最多返回 100 个指标，截断时 `metrics_truncated` 为真。
- `trace_version` 只展示同一数据集中的父版本。有项目权限时返回最多 10 组冻结来源及修订 ID，否则 `sources` 为 `null`。
- `compare_runs` 计算候选值减基线值，按指标方向解释增减。执行未成功、冻结证据不足、指标被截断、有效样本数为零或不一致时不判断优劣。参数只返回变更的键名，最多 20 个。

### 如何查询工作流任务

例如，查找某个工作区当天创建、目前失败的 ASR 评估。注册后可传入以下参数，工作区 ID 换成实际值。

```json
{
  "workspace_id": "11111111-1111-4111-8111-111111111111",
  "type": "evaluation",
  "status": "failed",
  "query": "ASR",
  "created_from": "2026-12-17T00:00:00+08:00",
  "created_before": "2026-12-18T00:00:00+08:00"
}
```

- `type` 必填。当前仅接受 `evaluation`。后续任务类型可以复用此入口，开放前须定义各自的可见范围与状态。
- `query` 在任务创建时记录的 Runner 名和模型名中做不区分大小写的子串匹配。时间须带时区，含起点、不含终点。
- 每个任务只返回一条记录，按创建时间、任务 ID 降序排列。默认每页 20 条，最多 100 条。保持筛选条件不变，将 `next_offset` 作为下一页的 `offset`，直到返回 `null`。
- 重跑成功的任务不会命中 `status="failed"`。要查它上一次失败的原因，需要历史执行 ID。

### 实现与验收清单

- [x] **本地执行诊断**　[诊断服务](../../../apps/api/services/agent_tools/inspect_attempt.py)复用 [get_authorized_attempt](../../../apps/api/services/evaluation/reports.py)。省略执行 ID 时取最新一次。只有明确的缺预测告警才能定位样本。失败但无对应样本键时，`insufficient_evidence` 为真。不会读取原始日志、完整预测或触发重跑。
- [ ] **远程执行诊断**　按[接入清单](checklist.md#04-外部-agent-接入)验证外部 Agent 实际调用、历史执行、缺参追问、拒绝访问和撤权。通过前不追加注册。
- [x] **工作区发现**　从[用户会话](../../../apps/api/services/access.py)提取本人可见范围。验证无工作区、同名工作区和撤权，不返回管理员用户列表或会话明细。
- [x] **工作流任务查询**　[查询服务](../../../apps/api/services/agent_tools/list_workflow_tasks.py)先按模块、工作区和目录过滤，再分页。无数据集模块权限时，版本 ID 返回 `null`。已覆盖跨页、空结果、撤权和时间边界。
- [ ] **其余工具注册**　首次远程诊断通过后，依次开放工作区、工作流、摘要、版本追溯和比较，验收同名澄清和指定执行诊断。
- [x] **报告摘要**　在查询层聚合，明确覆盖率的分子和分母。报告未生成、无样本和指标值为零须区分。用 1,000 条预测验证输出上限。
- [x] **版本追溯**　复用[血缘服务](../../../apps/api/services/datasets/lineage.py)，独立校验数据集模块和目录权限。不得以当前草稿替代冻结版本，隐藏无权访问的上下游引用。
- [x] **评估对比**　复用[比较规则](../../../apps/api/services/evaluation/reports.py)，分别验证两边权限。只比较两个不同任务的最新执行。检查冻结清单、Runner、参数和指标定义。未成功、指标为空或不可比时不判断优劣。缺失样本不计为零分。

## 工作流类型与后续候选

[WorkflowTask](../../architecture/runner.md) 表示工作流任务，WorkflowAttempt 表示一次实际执行。REST 的 `run_id` 和 MCP 的 `task_id` 指向同一任务，类型为 `evaluation`。当前 `inspect_attempt` 仅诊断评估。通用任务 `general` 只支持存储，不经过评估工具。人工标注任务和后台作业也分别处理。

| 优先级 | 候选工具 | 何时需要 |
| --- | --- | --- |
| P1 · 历史执行查找 | `list_attempts` | 已知任务 ID，用户想找重跑前的失败记录。先按评估权限分页返回执行 ID、序号、状态与时间。可复用任务详情中的执行历史，暂无独立列表接口 |
| P1 · 数据浏览 | `list_datasets` → `list_dataset_versions` → `list_dataset_items` → `get_dataset_item` | 从目录逐步定位一条样本 |
| P2 · 按业务扩展 | 下方接口表列出项目、模板、作业等候选 | 逐项验证实际需求后开放 |
| 通用工作流 · 待设计 | `get_workflow_task` | 等通用任务查询服务及权限策略明确后再评估，避免与标注任务混淆 |
| 仅内置助手 | `preview_rerun` | 仅做全量重跑预检，提交仍需本人在 Web 确认 |


## 为什么数据集列表和样本列表分开

假设用户要看「客服质检 v2 的前 5 条样本」。工作区已确定时，按下列顺序查找，已知 ID 的步骤可以跳过。

1. `list_datasets` 返回有权限的数据集名称和 ID。重名时返回可见目录供选择。
2. `list_dataset_versions(dataset_id)` 找到 v2 的冻结版本 ID。找不到时停止，不能回退到草稿。
3. `list_dataset_items(dataset_id, version_id, limit=5)` 返回样本键、样本 ID 和分页信息。需要单条详情时再调 `get_dataset_item`。

前两步定位资源，第三步浏览成员。设计成一个带可选 `dataset_id` 的工具，漏传 ID 就会把样本查询变成目录查询，返回结构也随之改变。**同一类样本的草稿和冻结版可以合并**，建议工具显式选择 `scope=draft` 或 `scope=version`。前者禁止传版本 ID，后者必填并校验归属。[现有样本查询](../../../apps/api/services/datasets/items.py)在未传版本时读取当前工作集，适配层应先校验再调用。

## 接入前的检查

- **发现与授权分开。** 首次会话的 `tools/list` 只公布 `inspect_attempt`。每次调用都检查身份，按资源复核工作区、模块和目录可见性。评估权限不能代替数据集权限，直接调用服务层也要补齐路由里的检查。
- **先限制查询，再交给模型。** 大列表在查询层分页。工作流任务查询已支持状态筛选与分页，版本列表需补分页。报告和版本详情使用轻量投影，避免先读整份预测或成员再截断。只返回授权字段，不外发正文、音频、凭据、原始日志或签名链接。
- **验证边界。** 用两个账号测试跨工作区、撤权、伪造执行归属、错误版本、空结果和分页上限。用 1,000 条预测验证异常键上限，并确认调用前后业务状态一致。完整验收见[执行设计](implementation.md)。

## API 逐项映射

按 HTTP 方法和路径计数，同路径不同方法分开。每个入口只列一次，共用时同格列出工具。P2 共 21 个候选，均未纳入首版承诺。接口用于定位业务逻辑，MCP 适配层复用服务，不必在进程内回调 HTTP。框架自动生成的文档与 OpenAPI 描述页不计入业务接口。


### 评估与执行

| 优先级 | 工具 | 现有接口 | 取舍依据 |
| --- | --- | --- | --- |
| P0 | `inspect_attempt` | `GET /api/workspaces/{workspace_id}/evaluations/{run_id}`<br>`GET /api/workspaces/{workspace_id}/evaluations/{run_id}/pipeline` | 当前取执行记录上的状态和告警。按执行 ID 补流水线节点诊断为后续候选。 |
| P0 | `summarize_report`<br>`inspect_attempt` | `GET /api/workspaces/{workspace_id}/evaluations/{run_id}/report` | 共享执行归属校验。摘要取指标与覆盖，诊断只取错误证据。 |
| P0 | `compare_runs` | `GET /api/workspaces/{workspace_id}/evaluations/compare` | 保留独立的双 Run 比较规则，不让模型自行相减。 |
| P0 | `list_workflow_tasks` | `GET /api/workspaces/{workspace_id}/evaluations` | 对应 `type="evaluation"`。MCP 独立查询任务摘要，REST 接口保持原样。 |
| 内部 | `preview_rerun` | `POST /api/workspaces/{workspace_id}/evaluations/{run_id}/rerun` | 只复用前置校验。此 POST 会创建新执行，禁止作为预览调用。 |
| 保留 | — | `POST /api/workspaces/{workspace_id}/evaluations`<br>`POST /api/workspaces/{workspace_id}/evaluations/{run_id}/trigger`<br>`POST /api/workspaces/{workspace_id}/evaluations/{run_id}/cancel`<br>`POST /api/workspaces/{workspace_id}/evaluations/{run_id}/nodes/{node_name}/retry` | 创建、触发、取消和节点重试的成本与状态约束不同，保持独立操作。 |
| 保留 | — | `GET /api/workspaces/{workspace_id}/evaluations/{run_id}/report/export`<br>`GET /api/workspaces/{workspace_id}/evaluations/{run_id}/yaml`<br>`GET /api/workspaces/{workspace_id}/evaluations/{run_id}/nodes/{node_name}/logs` | 导出文件、工作流配置和原始日志不进入模型上下文。 |
| 保留 | — | `WS /api/workspaces/{workspace_id}/evaluations/{run_id}/ws` | Web 实时订阅，工具只读某一时刻的快照。 |

### 数据集、版本与目录

| 优先级 | 工具 | 现有接口 | 取舍依据 |
| --- | --- | --- | --- |
| P0 | `trace_version` | `GET /api/workspaces/{workspace_id}/datasets/versions/{version_id}/lineage`<br>`GET /api/workspaces/{workspace_id}/datasets/versions/{version_id}` | 血缘为主，按需补冻结版本元数据，不加载完整成员表。 |
| P1 | `list_datasets` | `GET /api/workspaces/{workspace_id}/datasets`<br>`GET /api/workspaces/{workspace_id}/dataset-folders` | 目录用于解析可见范围，只返回数据集摘要，剔除成员名单。 |
| P1 | `list_dataset_versions` | `GET /api/workspaces/{workspace_id}/datasets/versions` | 按数据集查可选版本，补有界分页。 |
| P1 | `list_dataset_items` | `GET /api/workspaces/{workspace_id}/datasets/{dataset_id}/items/page` | 按数据集和版本分页，返回样本键与状态。 |
| P1 | `get_dataset_item` | `GET /api/workspaces/{workspace_id}/datasets/{dataset_id}/items/{source_item_id}` | 只在指定样本时取单条元数据，正文不外发。 |
| P2 | `get_dataset` | `GET /api/workspaces/{workspace_id}/datasets/{dataset_id}` | 单个数据集概况，避免列表为每条记录追加详情查询。 |
| P2 | `list_version_changes` | `GET /api/workspaces/{workspace_id}/datasets/versions/{version_id}/members` | 沿用成员差异和筛选规则，明确比较基准。 |
| P2 | `trace_dataset_item` | `GET /api/workspaces/{workspace_id}/datasets/{dataset_id}/items/{source_item_id}/lineage` | 从单样本追溯修订，区别于整版来源。 |
| 保留 | — | `GET /api/workspaces/{workspace_id}/datasets/{dataset_id}/items` | 全量列表已有分页替代，不再注册同义工具。 |
| 保留 | — | `POST /api/workspaces/{workspace_id}/dataset-folders`<br>`PATCH /api/workspaces/{workspace_id}/dataset-folders/{folder_id}`<br>`POST /api/workspaces/{workspace_id}/dataset-folders/{folder_id}/move`<br>`POST /api/workspaces/{workspace_id}/dataset-folders/{folder_id}/members`<br>`DELETE /api/workspaces/{workspace_id}/dataset-folders/{folder_id}/members/{user_id}` | 目录维护与成员授权会改变资源可见性，留给管理界面。 |
| 保留 | — | `POST /api/workspaces/{workspace_id}/datasets`<br>`PATCH /api/workspaces/{workspace_id}/datasets/{dataset_id}`<br>`POST /api/workspaces/{workspace_id}/datasets/{dataset_id}/move` | 创建、编辑、移动数据集由用户操作。 |
| 保留 | — | `PUT /api/workspaces/{workspace_id}/datasets/{dataset_id}/items/{source_item_id}/draft`<br>`POST /api/workspaces/{workspace_id}/datasets/{dataset_id}/items/{source_item_id}/review`<br>`POST /api/workspaces/{workspace_id}/datasets/{dataset_id}/regress`<br>`POST /api/workspaces/{workspace_id}/datasets/{dataset_id}/versions` | 编辑、验收、回归和发布分别保留。修改参考答案后须重新验收通过才能发布。 |

### 身份、工作区与运维

| 优先级 | 工具 | 现有接口 | 取舍依据 |
| --- | --- | --- | --- |
| P0 | `list_workspaces` | `GET /api/auth/session` | 只复用本人可见工作区投影，不转发会话或管理员列表。 |
| 保留 | — | `GET /api/health`<br>`GET /api/ready` | 存活与就绪由运维探针检查。 |
| 保留 | — | `POST /api/auth/login`<br>`POST /api/auth/logout`<br>`POST /api/auth/active-workspace`<br>`POST /api/auth/redeem-token` | 登录、退出、切换和兑换凭据由宿主与认证流程处理。 |
| 保留 | — | `GET /api/admin/users`<br>`POST /api/admin/users`<br>`POST /api/admin/users/invite`<br>`POST /api/admin/users/{user_id}/reset-token`<br>`POST /api/admin/users/{user_id}/deactivate`<br>`POST /api/admin/users/{user_id}/activate`<br>`POST /api/admin/users/{user_id}/reset-password` | 用户目录、邀请、账户状态与密码管理限管理端。 |
| 保留 | — | `GET /api/admin/workspaces`<br>`POST /api/admin/workspaces` | 平台级工作区管理超出本人资源发现范围。 |
| 保留 | — | `GET /api/workspaces/{workspace_id}/members`<br>`PUT /api/workspaces/{workspace_id}/members`<br>`DELETE /api/workspaces/{workspace_id}/members/{user_id}`<br>`PUT /api/workspaces/{workspace_id}/members/{user_id}/modules`<br>`GET /api/workspaces/{workspace_id}/modules/{module_key}/access` | 成员、模块权限与探测留给授权层，每次调用仍需校验。 |
| 保留 | — | `GET /api/workspaces/{workspace_id}/groups`<br>`POST /api/workspaces/{workspace_id}/groups`<br>`PATCH /api/workspaces/{workspace_id}/groups/{group_id}`<br>`POST /api/workspaces/{workspace_id}/groups/{group_id}/members`<br>`DELETE /api/workspaces/{workspace_id}/groups/{group_id}/members/{user_id}` | 组织关系与组成员管理不用于评估取证。 |

### 模板与对话

| 优先级 | 工具 | 现有接口 | 取舍依据 |
| --- | --- | --- | --- |
| P2 | `list_templates` | `GET /api/workspaces/{workspace_id}/templates` | 发现可用模板。 |
| P2 | `get_template` | `GET /api/workspaces/{workspace_id}/templates/{template_id}` | 按 ID 查询模板及版本摘要。 |
| P2 | `validate_sample` | `POST /api/workspaces/{workspace_id}/templates/{template_id}/versions/{version_id}/validate-sample` | 校验样本与模板的匹配性，只返回字段错误，限获准输入。 |
| P2 | `validate_dialogue` | `POST /api/workspaces/{workspace_id}/dialogue/validate` | 校验对话结构，独立于模板样本校验。 |
| P2 | `diff_dialogue` | `POST /api/workspaces/{workspace_id}/dialogue/diff` | 比较两个输入，只返回结构变化和计数。 |
| 保留 | — | `POST /api/workspaces/{workspace_id}/templates`<br>`POST /api/workspaces/{workspace_id}/templates/{template_id}/versions`<br>`PUT /api/workspaces/{workspace_id}/templates/{template_id}/versions/{version_id}`<br>`POST /api/workspaces/{workspace_id}/templates/{template_id}/versions/{version_id}/publish` | 模板创建、修订、发布具有不同生命周期约束。 |
| 保留 | — | `POST /api/workspaces/{workspace_id}/dialogue/batches/{batch_id}/import-package`<br>`GET /api/workspaces/{workspace_id}/dialogue/revisions/{revision_id}`<br>`POST /api/workspaces/{workspace_id}/dialogue/export` | 导入会写数据，修订详情和导出可能包含对话正文。 |

### 项目、批次与标注

| 优先级 | 工具 | 现有接口 | 取舍依据 |
| --- | --- | --- | --- |
| P2 | `list_projects` | `GET /api/workspaces/{workspace_id}/projects` | 按权限发现项目。 |
| P2 | `summarize_project` | `GET /api/workspaces/{workspace_id}/projects/{project_id}/overview`<br>`GET /api/workspaces/{workspace_id}/projects/{project_id}/details`<br>`GET /api/workspaces/{workspace_id}/projects/{project_id}/metrics` | 合并概览、必要配置与统计，只返回项目进度和瓶颈。 |
| P2 | `list_batches` | `GET /api/workspaces/{workspace_id}/projects/{project_id}/batches` | 分页定位批次，避免项目摘要嵌套所有批次。 |
| P2 | `get_batch_steps` | `GET /api/workspaces/{workspace_id}/batches/{batch_id}/steps` | 指定批次后才展开步骤。 |
| P2 | `list_my_tasks` | `GET /api/workspaces/{workspace_id}/tasks/projects`<br>`GET /api/workspaces/{workspace_id}/tasks/claimed` | 按待办项目和本人已领取记录组织个人概览，不自动领单。 |
| P2 | `list_project_exports` | `GET /api/workspaces/{workspace_id}/projects/{project_id}/exports` | 按项目发现已有导出记录。 |
| P2 | `get_project_export_status` | `GET /api/workspaces/{workspace_id}/projects/{project_id}/exports/{export_id}` | 只取指定项目导出状态，排除文件地址。 |
| 保留 | — | `POST /api/workspaces/{workspace_id}/projects`<br>`PATCH /api/workspaces/{workspace_id}/projects/{project_id}`<br>`POST /api/workspaces/{workspace_id}/projects/{project_id}/batches`<br>`POST /api/workspaces/{workspace_id}/batches/{batch_id}/steps`<br>`PATCH /api/workspaces/{workspace_id}/batches/{batch_id}/steps/{step_id}`<br>`POST /api/workspaces/{workspace_id}/batches/{batch_id}/samples` | 项目、批次、流程配置及批量录入会改动生产数据。 |
| 保留 | — | `POST /api/workspaces/{workspace_id}/projects/{project_id}/export`<br>`GET /api/workspaces/{workspace_id}/batches/{batch_id}/export-accepted`<br>`GET /api/workspaces/{workspace_id}/projects/{project_id}/source-data`<br>`GET /api/workspaces/{workspace_id}/batches/{batch_id}/source-data` | 创建导出或下载验收结果、源数据，走已有文件流程。 |
| 保留 | — | `GET /api/workspaces/{workspace_id}/projects/{project_id}/roles`<br>`POST /api/workspaces/{workspace_id}/projects/{project_id}/roles/members`<br>`POST /api/workspaces/{workspace_id}/projects/{project_id}/roles/groups` | 角色名单与绑定留给权限管理。 |
| 保留 | — | `POST /api/workspaces/{workspace_id}/batches/{batch_id}/claims/next`<br>`POST /api/workspaces/{workspace_id}/batches/{batch_id}/claims/open-reserved`<br>`POST /api/workspaces/{workspace_id}/batches/{batch_id}/claims/release-remaining`<br>`POST /api/workspaces/{workspace_id}/attempts/{attempt_id}/renew` | 领取、打开预留、释放和续租影响任务占用。 |
| 保留 | — | `PUT /api/workspaces/{workspace_id}/attempts/{attempt_id}/draft`<br>`POST /api/workspaces/{workspace_id}/attempts/{attempt_id}/submit`<br>`POST /api/workspaces/{workspace_id}/attempts/{attempt_id}/review`<br>`POST /api/workspaces/{workspace_id}/attempts/{attempt_id}/assign`<br>`POST /api/workspaces/{workspace_id}/attempts/{attempt_id}/skip`<br>`POST /api/workspaces/{workspace_id}/work-items/{work_item_id}/cancel` | 草稿、提交、审核、分派、跳过和取消分别保留人工责任。 |
| 保留 | — | `POST /api/workspaces/{workspace_id}/attempts/{attempt_id}/activity`<br>`GET /api/workspaces/{workspace_id}/attempts/{attempt_id}/active-time` | 活跃上报与工时统计属于人员行为数据。 |

### 模型与 Runner

| 优先级 | 工具 | 现有接口 | 取舍依据 |
| --- | --- | --- | --- |
| P2 | `list_models` | `GET /api/workspaces/{workspace_id}/models` | 返回可见模型和版本标识，过滤配置。 |
| P2 | `list_runners` | `GET /api/workspaces/{workspace_id}/runners` | 返回工作流方案及版本摘要，过滤运行环境。 |
| 保留 | — | `POST /api/workspaces/{workspace_id}/models`<br>`POST /api/workspaces/{workspace_id}/models/{model_id}/versions` | 模型登记与新增版本留给模型管理。 |
| 保留 | — | `POST /api/workspaces/{workspace_id}/runners`<br>`PUT /api/workspaces/{workspace_id}/runners/{runner_id}`<br>`POST /api/workspaces/{workspace_id}/runners/{runner_id}/versions`<br>`PUT /api/workspaces/{workspace_id}/runners/{runner_id}/versions/{version_id}`<br>`POST /api/workspaces/{workspace_id}/runners/{runner_id}/versions/{version_id}/publish` | Runner 定义与版本发布影响后续执行环境。 |

### 后台作业、数据交换与存储

| 优先级 | 工具 | 现有接口 | 取舍依据 |
| --- | --- | --- | --- |
| P2 | `list_jobs` | `GET /api/workspaces/{workspace_id}/jobs` | 发现可见后台作业，只返回状态摘要。 |
| P2 | `get_job_status` | `GET /api/workspaces/{workspace_id}/jobs/{job_id}` | 指定作业查进度和脱敏错误，隐藏原始载荷。 |
| P2 | `list_exports` | `GET /api/workspaces/{workspace_id}/exports` | 发现工作区内可见导出，与项目导出的权限范围分开。 |
| P2 | `get_export_status` | `GET /api/workspaces/{workspace_id}/exports/{export_id}` | 指定导出查状态，不返回签名链接。 |
| 保留 | — | `POST /api/workspaces/{workspace_id}/exports`<br>`POST /api/workspaces/{workspace_id}/batches/{batch_id}/import-preannotations` | 创建导出与导入预标注均有副作用。 |
| 保留 | — | `PUT /api/workspaces/{workspace_id}/storage/objects/{object_key}`<br>`GET /api/storage/signed/{bucket}/{object_key}` | 上传对象和签名下载属于文件传输通道。 |
| 保留 | — | `WS /api/workspaces/{workspace_id}/jobs/ws` | 作业推送留给实时客户端。 |
