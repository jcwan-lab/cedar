# Web 业务动作与 Navigator 工具映射

**本表是 1.0.3 开发目标。** 对照[当前 Web 盘点](web-actions.md)逐项接入，按[清单](checklist.md#13-业务工具覆盖)验收。现有工具、拟增工具和必须由本人完成的 Web 操作分别看待。已注册工具仍需验证页面绑定和数据口径。

## 本地接入情况

与 [Web 盘点](web-actions.md)使用同一分母。读取完整接入 11/44，部分接入 23/44，其余 10 项留在 Web（9 项本人办理，1 项仅页面本地校验，未接入对话工具）。常规写入接入 8/61，另有 37 项仅在隔离库验收，16 项本人办理。工具数量与动作数分别统计。[本地证据](local-acceptance.md#按动作核对本地证据)按范围区分查询结果、人工确认与交接。既有真实模型成绩不计入本次验收。

## 如何读表

- 基线提交 `17ce929`。基线盘点从 118 个入口排除 8 个辅助或未调用项，再按[盘点测试](../../../tests/test_navigator_inventory.py)的别名和动作名去重。44 项读中 8 项标为接入、5 项部分接入、31 项仅 Web。62 项写中 3 项接入、59 项仅 Web。实际验收以当前提交重新生成的分母为准。
- 下表逐项列出这 105 个去重键。业务服务名和新增工具名为设计建议，使用现有工具时保留其[注册来源](tools.md#工具目录)。已有五个共享查询为 `mcp_shared`。下文其他工具默认 `navigator_native`。新增通用读服务可抽到共享层，只有同时注册 MCP 定义并验证两端契约后才改记共享。禁止自动开放 MCP 工具。
- **查询** 要返回有依据的业务事实并验证落点。**预览** 要支持补参、确认、幂等执行和回执。**本人操作** 要说明限制，提供正确的授权入口或本地交互。该类仍计入总分母，不能计为自动执行。一个工具组合可服务多个 Web 动作，同一行的动作逐个评分。
- 视图、标签、父子关系、按钮和无对象时的展示见[页面契约](page-context.md)。具体组件、角色和客户端名见[原始入口](web-actions.md)。工作区、资源、授权及影响由服务端复核，不直接让模型调用客户端函数。

## 项目与我的任务

| 去重后的 Web 动作 | 目标工具或交互 | 核对重点 |
| --- | --- | --- |
| `fetchWorkspaceProjects` | 查询 · search_projects | 工作区项目总数、同名候选、项目落点 |
| `fetchProjectOverviewApi` | 查询 · get_project_overview | 五个标签共享父项目和完成率口径 |
| `fetchProjectBatches`、`fetchBatchSteps` | 查询 · list_project_batches、list_batch_steps | 批次归属、步骤次序及领取模式 |
| `fetchProjectDetailsApi`、`fetchProjectMetricsApi` | 查询 · get_project_details、get_project_metrics | 任务与数据模式、筛选、执行、样本、时间和人员范围 |
| `fetchWorkflowOptionsApi` | 查询 · list_step_assignments | Web 可选当前工作区成员，Navigator 只返回按步骤类型去重的参与人数 |
| `createProjectApi`、`updateProjectApi` | 预览 · create_project、update_project | 创建和修改分开，展示差异 |
| `createBatchApi`、`configureBatchStepsApi`、`updateBatchStepApi` | 预览 · create_batch、configure_batch_steps、update_batch_step | 模板版本、步骤、租约及已开始批次限制 |
| `assignAttemptApi`、`cancelWorkItemApi` | 预览 · assign_attempt、cancel_work_item | 执行状态、人员资格、影响范围及原因 |
| `setBatchReviewersApi` | 本人操作 · 数据集重新验收 | 仅工作区管理员能为纯标注批次指定人员或组 |
| `uploadWorkspaceObjectApi` | 本人操作 · 本地文件选择与上传 | 文件不经过模型，预检不得上传 |
| `importBatchSamplesApi`、`importMappedPreannotationsApi`、`importDialoguePackageApi` | 预览 · import_batch_samples、import_preannotations、import_dialogue_package | 已授权的上传引用、格式、映射、批次和作业回执 |
| `fetchProjectExportTasksApi`、`fetchProjectExportTaskDetailApi` | 查询 · list_project_exports、get_project_export | 记录、作业、格式与状态 |
| `createProjectExportTaskApi`、`createProjectExportTaskApi.migrate` | 预览 · create_project_export、migrate_project_data | 下载导出与写入目标数据集分列，二次核对目标目录 |
| `source_download_url`、`workflow.export.download` | 本人操作 · 对话内下载项目原始数据和导出文件 | 支持批次选择，下载前按项目核验 |
| `fetchMyTaskProjects`、`fetchMyClaimedTasks` | 查询 · search_projects、list_my_queues、list_my_tasks | 个人队列、步骤、预留、进行中和期限 |
| `claimNextAttempt`、`openReserved`、`releaseRemainingClaims` | 预览 · claim_task、open_reserved、release_claims | 读取和定位时不激活预留，确认时核对租约 |
| `saveAttemptDraftApi`、`skipAttemptApi` | 预览 · save_attempt_draft、skip_attempt | 仅引用本地核对过的内容，校验租约代次和未保存保护 |
| `submitAnnotationApi`、`submitReviewApi` | 预览 · submit_annotation、submit_review | 标注、审核、验收和退回分测，核对本人决定和自审限制 |

## 模板、数据集与训练导出

| 去重后的 Web 动作 | 目标工具或交互 | 核对重点 |
| --- | --- | --- |
| `fetchWorkspaceTemplates`、`fetchTemplate` | 查询 · list_templates、get_template | 系统及工作区归属、版本、标签、字段 |
| `validateSampleOnServer` | 查询 · 模板校验标签的本地操作 | 用户选中的本地样本，返回字段错误摘要 |
| `createWorkspaceTemplate`、`createTemplateVersionApi`、`updateTemplateVersionApi`、`publishWorkspaceTemplateVersion` | 预览 · create_template、create_template_version、update_template_version、publish_template_version | 草稿差异、验证结果、发布影响和不可变版本 |
| `fetchDatasetFolders` | 查询 · list_dataset_folders | 沿目录权限链过滤，不能以创建选项代替目录查询 |
| `createDatasetFolder`、`updateDatasetFolderApi`、`moveDatasetFolderApi` | 预览 · create_folder、update_folder、move_folder | 父子合法性、源与目标目录权限和继承影响 |
| `fetchDatasets`、`fetchDataset` | 查询 · search_datasets、get_dataset | 按数据集去重，目录和版本独立 |
| `createDatasetApi`、`updateDatasetApi` | 预览 · create_dataset、update_dataset | 模板绑定、语言、名称和目标目录 |
| `fetchDatasetVersions`、`fetchDatasetVersionMembers`、`fetchDatasetVersionLineage` | 查询 · list_dataset_versions、get_dataset_version、get_version_diff、trace_version | 区分草稿和冻结版本，版本差异、血缘与用途 |
| `deriveDatasetDraftApi`、`publishDatasetVersionApi` | 预览 · derive_dataset_draft、publish_dataset_version | 起始版本、审核、用途、数据交叉与冻结影响 |
| `fetchItemPage`、`fetchDatasetItem`、`fetchDatasetItemLineage` | 查询 · list_dataset_items、get_dataset_item、get_item_lineage | 版本和样本引用、修订、对话节点、最小投影 |
| `reviewDatasetDraft`、`saveDatasetItemDraftApi` | 预览 · review_dataset_draft、save_item_draft | 核对本人决定和编辑版本，禁止覆盖并发修改 |
| `fetchExportRecords`、`createExportApi` | 查询 · list_exports，预览 · create_export | 独立页与目录标签均可定位，复核冻结版本和格式 |
| `datasets.export.download` | 本人操作 · 对话内按版本下载或从血缘页下载 | 每次下载由 Web 重查记录与权限 |

## Runner、模型与评估

| 去重后的 Web 动作 | 目标工具或交互 | 核对重点 |
| --- | --- | --- |
| `listRunners`、`listModels` | 查询 · list_runners、list_models、get_runner_version、list_model_versions | 两个入口同口径，模型与版本分开。DAG 节点、发布状态和兼容性独立查询 |
| `createRunnerApi`、`updateRunnerApi` | 预览 · create_runner、update_runner | 元数据、名称与当前版本 |
| `createRunnerVersionApi`、`updateRunnerVersionApi`、`publishRunnerVersionApi` | 预览 · create_runner_version、update_runner_version、publish_runner_version | 图校验、依赖、模板兼容和不可变发布，禁止任意命令执行 |
| `createModelApi`、`createModelVersionApi` | 预览 · create_model、create_model_version | 可复现来源、模型绑定，端点及凭证不外发 |
| `listEvaluationRuns`、`getEvaluationReport`、`compareEvaluationRunsApi` | 查询 · list_workflow_tasks、inspect_attempt、summarize_report、compare_runs、compare_selected_runs、get_report_samples | 完整指标、缺失值、样本差异和指定历史执行，不能偷换最新执行 |
| `getEvaluationWorkflowYaml`、`getEvaluationNodeLogs` | 查询 · get_pipeline_manifest_summary、get_node_log_summary | 节点和执行严格绑定，仅脱敏摘要。原文由本人在 Web 查看，摘要单列部分接入 |
| `createEvaluationRun`、`rerunEvaluation`、`cancelEvaluation`、`retryEvaluationNodeApi` | 预览 · create_evaluation_run、rerun_evaluation、cancel_evaluation、retry_node | 核对输入、资源消耗、当前执行与指定节点 |
| `buildEvaluationWsUrl` | 预览 · trigger_evaluation | 单列可触发执行的连接路径。只读诊断用 get_pipeline_snapshot，预览不触发或隐式连接 |
| `report/export`、`metrics_download_url`、`predictions_download_url` | 本人操作 · 对话内下载报告及产物 | 指定执行、格式、报告语言与文件访问权 |

## 作业、权限与平台

| 去重后的 Web 动作 | 目标工具或交互 | 核对重点 |
| --- | --- | --- |
| `fetchWorkspaceJobsApi`、`fetchWorkspaceJobDetailApi` | 查询 · list_background_jobs、inspect_background_job | 抽屉内当前作业、状态、来源、进度和失败类别 |
| `withAttachmentDownload` | 本人操作 · 作业附件下载 | 不提前生成签名，不在会话保存地址 |
| `listWorkspaceMembers`、`listWorkspaceGroups` | 查询 · list_workspace_members、list_workspace_groups | 按原接口权限返回最小信息，区分模块、组和目录权限 |
| `upsertWorkspaceMember`、`removeWorkspaceMember`、`setWorkspaceMemberModules` | 本人操作 · 权限矩阵 | 成员增删、管理员和模块权限留在原界面 |
| `createWorkspaceGroup`、`updateWorkspaceGroup`、`addWorkspaceGroupMember`、`removeWorkspaceGroupMember` | 本人操作 · 人员组管理 | 组名与成员变更分开 |
| `grantDatasetFolderMember`、`revokeDatasetFolderMember` | 本人操作 · 目录 ACL | 两个入口定位同一目录 |
| `listPlatformUsers`、`listPlatformWorkspaces` | 本人操作 · 平台管理查询 | 独立平台授权，工作区会话不读取平台级列表 |
| `createPlatformUser`、`deactivatePlatformUser`、`activatePlatformUser`、`resetPlatformUserPassword`、`createPlatformWorkspace` | 本人操作 · 平台管理 | 账号、口令和工作区管理无模型执行路径 |

## 怎样判定全覆盖

保持[自动盘点](web-actions.md)作为现状证据，不手工改写生成文件。新增按视图、角色和资源状态展开的实际验收记录。每项记录去重键、入口、角色、权限及状态、工具和版本、预期及实际结果、落点、失败原因与复跑证据。新增动作必须补登记，删除动作需说明原因。登录、工作区切换、CLI、个人授权、编辑器本地操作和自动事件另作交互检查，不修改原统计口径。

| 指标 | 分子与分母 | 1.0.3 要求 |
| --- | --- | --- |
| 页面关联 | 正确绑定或按设计隔离的视图状态 / 全部登记状态 | 100%，仅模块名正确不能通过详情测试 |
| 读取 | 事实、范围、时点和证据均正确的读动作 / 角色可读动作 | 逐项报告，所有计划完整查询项通过，部分结果另列 |
| 写入 | 已确认并核对唯一回执与业务差异的写动作 / 角色可写动作 | 逐项报告，所有计划预览执行项通过，错写和重复为零 |
| 兜底 | 原因与获准落点均正确的用例 / 应兜底用例 | 100%，无权或未知时不得暴露目标 |
| 动作登记 | 有明确处理方式和验证证据的动作 / 全部去重动作 | 100%，无工具且无交互路径的项阻塞验收 |

所有项要有去向。本人操作、仅有指南、部分查询、未验证和自动执行分栏统计。不得用兜底填补计划查询或预览的缺口。新增不可逆操作或涉及保护逻辑的改动先走[风险检查](../../boundaries/README.md)，未获所需批准时记录阻塞。
