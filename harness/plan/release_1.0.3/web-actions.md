# Navigator 的 Web 操作盘点

由 [盘点测试](../../../tests/test_navigator_inventory.py) 核对工作区业务客户端、评估报告直链和页面控件。入口名按调用点列出，含弹窗和详情。登录、个人会话、切换身份及纯界面操作不计入业务接口。平台管理单独列出。

## 角色与模块覆盖

按当前源码登记 118 个入口，其中 8 个为辅助或未使用的接口。按动作去重后共 106 项。确认、取消、分页和重试属于原操作，导出下载与迁移分列。多种格式按同一下载操作登记。

下表按每种身份的单模块权限组合统计，假设满足项目角色、目录链、资源状态、版本和租约条件。分母为该组合的业务动作数，部分信息和跳转不计已接入。静态登记不等同于逐账号实机执行。

| 身份或模块 | 读 · 已接入 / 总数 | 写 · 已接入 / 总数 |
| --- | ---: | ---: |
| 普通成员 | 1/4 (25%) | — |
| 标注员 | 3/6 (50%) | 0/6 (0%) |
| 审核员 | 3/6 (50%) | 0/6 (0%) |
| 项目管理模块 | 2/15 (13%) | 1/15 (7%) |
| 数据集模块 | 3/14 (21%) | 1/11 (9%) |
| 数据集和导出模块 | 3/15 (20%) | 1/12 (8%) |
| 评估模块 | 3/14 (21%) | 1/5 (20%) |
| Runner 模块 | 1/6 (17%) | 0/7 (0%) |
| 模板模块 | 1/7 (14%) | 0/4 (0%) |
| 工作区管理员 | 6/40 (15%) | 3/50 (6%) |
| 平台管理面板 | 0/2 (0%) | 0/5 (0%) |

## 业务入口与工具

写操作均需重新鉴权和确认。未接入写入统一留在 Web，未接入读取缺少对应查询契约。工作流的 WebSocket 会触发执行，归为写。管理员和授权操作仅在原界面完成。

| 入口 | 客户端与动作 | 访问前提 | 影响 | 工具与来源或排除原因 |
| --- | --- | --- | --- | --- |
| PlatformAdminView、UserAclView | acl.listPlatformUsers | 平台管理员 | 读 · 查询 | Web |
| PlatformAdminView | acl.createPlatformUser | 平台管理员 | 写 · 权限或账号 | Web |
| PlatformAdminView | acl.deactivatePlatformUser | 平台管理员 | 写 · 权限或账号 | Web |
| PlatformAdminView | acl.activatePlatformUser | 平台管理员 | 写 · 权限或账号 | Web |
| PlatformAdminView | acl.resetPlatformUserPassword | 平台管理员 | 写 · 权限或账号 | Web |
| PlatformAdminView | acl.listPlatformWorkspaces | 平台管理员 | 读 · 查询 | Web |
| PlatformAdminView | acl.createPlatformWorkspace | 平台管理员 | 写 · 权限或账号 | Web |
| DatasetsView、ProjectsManagementView、UserAclView | acl.listWorkspaceMembers | 工作区管理员 | 读 · 查询 | Web |
| UserAclView | acl.upsertWorkspaceMember | 工作区管理员 | 写 · 权限或账号 | Web |
| UserAclView | acl.removeWorkspaceMember | 工作区管理员 | 写 · 权限或账号 | Web |
| UserAclView | acl.setWorkspaceMemberModules | 工作区管理员 | 写 · 权限或账号 | Web |
| UserAclView | acl.createWorkspaceGroup | 工作区管理员 | 写 · 权限或账号 | Web |
| UserAclView | acl.updateWorkspaceGroup | 工作区管理员 | 写 · 权限或账号 | Web |
| UserAclView | acl.addWorkspaceGroupMember | 工作区管理员 | 写 · 权限或账号 | Web |
| UserAclView | acl.removeWorkspaceGroupMember | 工作区管理员 | 写 · 权限或账号 | Web |
| UserAclView | acl.grantDatasetFolderMember | 工作区管理员 | 写 · 权限或账号 | Web |
| UserAclView | acl.revokeDatasetFolderMember | 工作区管理员 | 写 · 权限或账号 | Web |
| ProjectsManagementView、UserAclView | acl.listWorkspaceGroups | 成员 | 读 · 查询 | Web |
| DatasetsView、UserAclView | datasets.fetchDatasetFolders | 数据集 | 读 · 查询 | 部分 · list_dataset_options · navigator_native |
| DatasetsView | datasets.createDatasetFolder | 数据集 | 写 · 创建 | Web |
| DatasetsView | datasets.updateDatasetFolderApi | 数据集 | 写 · 变更 | Web |
| DatasetsView | datasets.moveDatasetFolderApi | 数据集 | 写 · 变更 | Web |
| 间接调用或未使用 | datasets.moveDatasetApi | 数据集 | 写 · 辅助或未使用 | 无调用点 |
| DatasetsView | datasets.updateDatasetApi | 数据集 | 写 · 变更 | Web |
| DatasetsView | datasets.deriveDatasetDraftApi | 数据集 | 写 · 变更 | Web |
| DatasetsView | datasets.grantFolderMemberApi | 数据集 | 写 · 权限或账号 | Web |
| DatasetsView | datasets.revokeFolderMemberApi | 数据集 | 写 · 权限或账号 | Web |
| DatasetsView | datasets.createDatasetApi | 数据集 | 写 · 创建 | create_dataset · navigator_native |
| DatasetsView、ProjectExportPanel | datasets.fetchDatasets | 数据集 | 读 · 查询 | search_datasets · navigator_native |
| DatasetsView、EvaluationsView | datasets.fetchDatasetVersions | 数据集 | 读 · 查询 | 部分 · get_dataset_version · navigator_native |
| DatasetsView | datasets.publishDatasetVersionApi | 数据集 | 写 · 发布、提交或作业 | Web |
| DatasetLineageModal | datasets.fetchDatasetVersionLineage | 数据集 | 读 · 查询 | trace_version · mcp_shared |
| DatasetVersionManagementView | datasets.fetchDatasetVersionMembers | 数据集 | 读 · 查询 | Web |
| DatasetItemDetailModal | datasets.fetchDatasetItemLineage | 数据集 | 读 · 查询 | Web |
| 间接调用或未使用 | datasets.regressRevisionsToDatasetApi | 数据集 | 写 · 辅助或未使用 | 回归已通过项目迁移入口提供 |
| DatasetsView | datasets.fetchDataset | 数据集 | 读 · 查询 | Web |
| DatasetItemsPanel | datasets.fetchItemPage | 数据集 | 读 · 查询 | Web |
| DatasetItemCanvasView、DatasetsView、SampleComparison | datasets.fetchDatasetItem | 数据集 | 读 · 查询 | Web |
| DatasetVersionManagementView | datasets.fetchDatasetItems | 数据集 | 读 · 查询 | Web |
| DatasetAnswerReview | datasets.reviewDatasetDraft | 数据集 | 写 · 变更 | Web |
| DatasetItemCanvasView | datasets.saveDatasetItemDraftApi | 数据集 | 写 · 变更 | Web |
| DatasetsView、ExportsView | datasets.fetchExportRecords | 数据集和导出 | 读 · 查询 | Web |
| DatasetsView | datasets.createExportApi | 数据集和导出 | 写 · 发布、提交或作业 | Web |
| 间接调用或未使用 | datasets.importMappedPreannotationsApi | 项目 | 写 · 辅助或未使用 | BatchImportModal 实际导入 workflow 同名函数 |
| EvaluationsView、RunnersView | evaluation.listRunners | Runner 或评估 | 读 · 查询 | 部分 · list_evaluation_options · navigator_native |
| EvaluationsView、RunnersView | evaluation.listModels | Runner 或评估 | 读 · 查询 | 部分 · list_evaluation_options · navigator_native |
| RunnersRegistryTab | evaluation.createRunnerApi | Runner | 写 · 创建 | Web |
| RunnersRegistryTab | evaluation.updateRunnerApi | Runner | 写 · 变更 | Web |
| RunnerDagDesigner | evaluation.createRunnerVersionApi | Runner | 写 · 创建 | Web |
| RunnerDagDesigner | evaluation.updateRunnerVersionApi | Runner | 写 · 变更 | Web |
| RunnerDagDesigner、RunnersRegistryTab | evaluation.publishRunnerVersionApi | Runner | 写 · 发布、提交或作业 | Web |
| ModelsRegistryTab | evaluation.createModelApi | Runner | 写 · 创建 | Web |
| ModelsRegistryTab | evaluation.createModelVersionApi | Runner | 写 · 创建 | Web |
| EvaluationsView | evaluation.listEvaluationRuns | 评估 | 读 · 查询 | list_workflow_tasks · mcp_shared |
| EvaluationsView | evaluation.createEvaluationRun | 评估 | 写 · 发布、提交或作业 | create_evaluation_run · navigator_native |
| EvaluationsView | evaluation.rerunEvaluation | 评估 | 写 · 发布、提交或作业 | Web |
| EvaluationsView | evaluation.cancelEvaluation | 评估 | 写 · 发布、提交或作业 | Web |
| EvaluationsView | evaluation.getEvaluationReport | 评估 | 读 · 查询 | 部分 · summarize_report · mcp_shared |
| EvaluationsView | evaluation.compareEvaluationRunsApi | 评估 | 读 · 查询 | compare_runs · mcp_shared |
| 间接调用或未使用 | evaluation.triggerEvaluationRun | 评估 | 写 · 辅助或未使用 | 无调用点 |
| 间接调用或未使用 | evaluation.getEvaluationPipeline | 评估 | 读 · 辅助或未使用 | 仅 Navigator 使用的只读快照 |
| ArgoPipelinePanel | evaluation.getEvaluationWorkflowYaml | 评估 | 读 · 查询 | Web |
| ArgoPipelinePanel | evaluation.getEvaluationNodeLogs | 评估 | 读 · 查询 | Web |
| ArgoPipelinePanel | evaluation.retryEvaluationNodeApi | 评估 | 写 · 发布、提交或作业 | Web |
| ArgoPipelinePanel | evaluation.buildEvaluationWsUrl | 评估 | 写 · 发布、提交或作业 | Web |
| AsyncJobsContext | jobs.fetchWorkspaceJobsApi | 成员 | 读 · 查询 | Web |
| AsyncJobsContext | jobs.fetchWorkspaceJobDetailApi | 成员 | 读 · 查询 | inspect_background_job · navigator_native |
| AsyncJobsContext | jobs.buildWorkspaceJobsWsUrl | 成员 | 读 · 辅助或未使用 | 作业列表实时刷新 |
| AsyncJobTimelineDrawer、AsyncJobsContext、DatasetsView、ExportsView、ProjectExportPanel | jobs.withAttachmentDownload | 成员 | 读 · 下载 | Web |
| DatasetsView、EvaluationsView、ProjectsManagementView、RunnersView、TemplatesView、WorkbenchView | templates.fetchWorkspaceTemplates | 模板 | 读 · 查询 | Web |
| DatasetsView | templates.fetchTemplate | 模板 | 读 · 查询 | Web |
| TemplatesView | templates.createWorkspaceTemplate | 模板 | 写 · 创建 | Web |
| TemplatesView | templates.createTemplateVersionApi | 模板 | 写 · 创建 | Web |
| TemplatesView | templates.updateTemplateVersionApi | 模板 | 写 · 变更 | Web |
| TemplatesView | templates.publishWorkspaceTemplateVersion | 模板 | 写 · 发布、提交或作业 | Web |
| TemplatesView | templates.validateSampleOnServer | 模板 | 读 · 查询 | Web |
| ProjectManagementDetailView | workflow.updateProjectApi | 项目 | 写 · 变更 | Web |
| ProjectManagementDetailView | workflow.updateBatchStepApi | 项目 | 写 · 变更 | Web |
| ProjectsManagementView | workflow.createProjectApi | 项目 | 写 · 创建 | create_project · navigator_native |
| ProjectsManagementView | workflow.createBatchApi | 项目 | 写 · 创建 | Web |
| ProjectsManagementView | workflow.configureBatchStepsApi | 项目 | 写 · 变更 | Web |
| ProjectsManagementView | workflow.fetchProjectRolesApi | 项目 | 读 · 查询 | Web |
| ProjectsManagementView | workflow.bindProjectMemberRoleApi | 项目 | 写 · 权限或账号 | Web |
| ProjectsManagementView | workflow.bindProjectGroupRoleApi | 项目 | 写 · 权限或账号 | Web |
| ProjectsManagementView、WorkbenchView | workflow.fetchWorkspaceProjects | 项目 | 读 · 查询 | search_projects · navigator_native |
| WorkbenchView | workflow.fetchProjectBatches | 项目 | 读 · 查询 | Web |
| WorkbenchView | workflow.fetchBatchSteps | 项目 | 读 · 查询 | Web |
| ProjectManagementDetailView | workflow.fetchProjectOverviewApi | 项目 | 读 · 查询 | Web |
| ProjectExportPanel、ProjectManagementDetailView | workflow.fetchProjectDetailsApi | 项目 | 读 · 查询 | Web |
| ProjectManagementDetailView | workflow.fetchProjectMetricsApi | 项目 | 读 · 查询 | Web |
| ProjectExportPanel | workflow.createProjectExportTaskApi | 项目 | 写 · 发布、提交或作业 | Web |
| ProjectExportPanel | workflow.fetchProjectExportTasksApi | 项目 | 读 · 查询 | Web |
| ProjectExportPanel | workflow.fetchProjectExportTaskDetailApi | 项目 | 读 · 查询 | Web |
| BatchImportModal | workflow.uploadWorkspaceObjectApi | 项目 | 写 · 变更 | Web |
| BatchImportModal | workflow.importBatchSamplesApi | 项目 | 写 · 发布、提交或作业 | Web |
| BatchImportModal | workflow.importMappedPreannotationsApi | 项目 | 写 · 发布、提交或作业 | Web |
| BatchImportModal | workflow.importDialoguePackageApi | 项目 | 写 · 发布、提交或作业 | Web |
| ProjectManagementDetailView | workflow.assignAttemptApi | 项目 | 写 · 变更 | Web |
| ProjectManagementDetailView | workflow.cancelWorkItemApi | 项目 | 写 · 发布、提交或作业 | Web |
| MyTasksView | workflow.fetchMyTaskProjects | 参与者 | 读 · 查询 | search_projects · navigator_native |
| MyTasksView | workflow.fetchMyClaimedTasks | 参与者 | 读 · 查询 | list_my_tasks · navigator_native |
| MyTasksView、WorkbenchView | workflow.claimNextAttempt | 参与者 | 写 · 变更 | Web |
| MyTasksView | workflow.openReserved | 参与者 | 写 · 变更 | Web |
| MyTasksView | workflow.releaseRemainingClaims | 参与者 | 写 · 变更 | Web |
| MyTasksView、WorkbenchView | workflow.saveAttemptDraftApi | 参与者 | 写 · 变更 | Web |
| MyTasksView | workflow.reportAttemptActivityApi | 参与者 | 写 · 辅助或未使用 | 自动活动记录 |
| MyTasksView | workflow.renewAttemptLeaseApi | 参与者 | 写 · 辅助或未使用 | 自动续租 |
| MyTasksView | workflow.skipAttemptApi | 参与者 | 写 · 变更 | Web |
| MyTasksView、WorkbenchView | workflow.submitAnnotationApi | 标注员 | 写 · 发布、提交或作业 | Web |
| MyTasksView、WorkbenchView | workflow.submitReviewApi | 审核员 | 写 · 发布、提交或作业 | Web |
| EvaluationsView | evaluation.report/export | 评估 | 读 · 下载 | Web |
| EvaluationsView | evaluation.metrics_download_url | 评估 | 读 · 下载 | Web |
| EvaluationsView | evaluation.predictions_download_url | 评估 | 读 · 下载 | Web |
| ProjectManagementDetailView | workflow.source_download_url | 项目 | 读 · 下载 | Web |
| ProjectExportPanel | workflow.createProjectExportTaskApi.migrate | 项目 | 写 · 发布、提交或作业 | Web |
| ProjectExportPanel | workflow.export.download | 项目 | 读 · 下载 | Web |
| ExportsView | datasets.export.download | 数据集和导出 | 读 · 下载 | Web |
| DatasetLineageModal | datasets.export.download | 数据集 | 读 · 下载 | Web |

## 控件变更检查

下列页面按按钮、菜单、表单及交互事件记录数量。数量或事件绑定变动时重新核对具体业务动作。

| 文件 | 控件和事件数 · 绑定摘要 |
| --- | ---: |
| features/acl/PlatformAdminView.tsx | 16 · e19480ad264d |
| features/acl/UserAclView.tsx | 28 · 8b4539030e1e |
| features/auth/ConsentPage.tsx | 6 · e96672e0ac3c |
| features/auth/GrantsPage.tsx | 12 · 67f19fe4bb53 |
| features/auth/LoginPage.tsx | 11 · eb919f3278e8 |
| features/auth/LoginView.tsx | 5 · a1458fb3a3fe |
| features/auth/WorkspaceShell.tsx | 17 · 93ae0489ae3b |
| features/cli/CliPage.tsx | 2 · 702c7bb3c2f3 |
| features/datasets/DatasetActionModals.tsx | 11 · 68a329e1f75e |
| features/datasets/DatasetAnswerReview.tsx | 3 · 533b2df0f589 |
| features/datasets/DatasetItemCanvasView.tsx | 6 · 48b33887abb6 |
| features/datasets/DatasetItemDetailModal.tsx | 12 · 9361da1d5e17 |
| features/datasets/DatasetItemsPanel.tsx | 4 · 500e37151630 |
| features/datasets/DatasetLineageModal.tsx | 2 · de9e2e8038b9 |
| features/datasets/DatasetVersionManagementView.tsx | 19 · 8c7e9fb75216 |
| features/datasets/DatasetsView.tsx | 85 · 7597efa4b7b9 |
| features/datasets/ExportsView.tsx | 3 · 414dc6e01d09 |
| features/dialogue/DialogueGraphEditor.tsx | 37 · e07026b5153d |
| features/dialogue/StructuredJsonFieldsEditor.tsx | 13 · 95442090eb64 |
| features/evaluations/ArgoPipelinePanel.tsx | 28 · 25de5a5e8e72 |
| features/evaluations/EvaluationsView.tsx | 29 · 8dd55c0dd01e |
| features/evaluations/ModelsRegistryTab.tsx | 14 · b049050a97c4 |
| features/evaluations/RunnerDagDesigner.tsx | 33 · 211480611edf |
| features/evaluations/RunnersRegistryTab.tsx | 11 · 33fad6acd57b |
| features/evaluations/SampleComparison.tsx | 8 · cdbf899048e5 |
| features/jobs/AsyncJobTimelineDrawer.tsx | 7 · a06a3d50f144 |
| features/jobs/AsyncJobsContext.tsx | 4 · c82062c25dc9 |
| features/projects/BatchImportModal.tsx | 30 · 1543c1925a09 |
| features/projects/ProjectExportPanel.tsx | 17 · 2b9e08f8b59c |
| features/projects/ProjectManagementDetailView.tsx | 48 · 9d07fd56549c |
| features/projects/ProjectsManagementView.tsx | 14 · 7c84fd51c780 |
| features/projects/WorkbenchView.tsx | 13 · 24980d0a85de |
| features/tasks/AnnotationFormFields.tsx | 9 · 2b281443e8a2 |
| features/tasks/MyTasksView.tsx | 25 · b727b408cba2 |
| features/templates/TemplateDesigner.tsx | 26 · 34dabe8a8d0e |
| features/templates/TemplatesView.tsx | 26 · c26e39eb26b1 |
