# Navigator 的 Web 操作盘点

由 [盘点测试](../../../tests/test_navigator_inventory.py) 核对工作区业务客户端、评估报告直链和页面控件。入口名按调用点列出，含弹窗和详情。登录、个人会话、切换身份及纯界面操作不计入业务接口。平台管理单独列出。

## 角色与模块覆盖

按当前源码登记 118 个入口，其中 9 个为辅助或未使用的接口。按动作去重后共 105 项。确认、取消、分页和重试属于原操作，导出下载与迁移分列。多种格式按同一下载操作登记。

下表按每种身份的单模块权限组合统计，假设满足步骤分配、目录链、资源状态、版本和租约条件。分母为该组合的业务动作数，部分信息和跳转不计已接入。仅隔离环境可用的操作另列，包含在分母内。静态登记不等同于逐账号实机执行。

| 身份或模块 | 读 · 已接入 / 总数 | 写 · 已接入 / 总数 | 另有隔离写 |
| --- | ---: | ---: | ---: |
| 普通成员 | 1/4 (25%) | — | 0 |
| 标注员 | 3/6 (50%) | 0/6 (0%) | 6 |
| 审核员 | 3/6 (50%) | 0/6 (0%) | 6 |
| 项目管理模块 | 3/15 (20%) | 3/12 (25%) | 8 |
| 项目和数据集模块 | 5/25 (20%) | 4/21 (19%) | 14 |
| 数据集模块 | 3/14 (21%) | 1/8 (12%) | 5 |
| 数据集和导出模块 | 3/15 (20%) | 1/9 (11%) | 6 |
| 评估模块 | 5/14 (36%) | 1/5 (20%) | 4 |
| Runner 模块 | 3/6 (50%) | 3/7 (43%) | 4 |
| 模板模块 | 1/7 (14%) | 0/4 (0%) | 4 |
| 工作区管理员 | 9/40 (22%) | 8/49 (16%) | 30 |
| 平台管理面板 | 0/2 (0%) | 0/5 (0%) | 0 |

## 业务入口与工具

写操作均需重新鉴权和确认。未接入写入统一留在 Web。工作流的 WebSocket 会触发执行，归为写。管理员和授权操作仅在原界面完成。

按动作键定位[测试证据](local-acceptance.md#按动作核对本地证据)。部分查询只核对限定字段。平台和 CLI 只切换本地标签。登录、个人授权和 OAuth 同意页不注入工作区工具。

| 入口 | 客户端与动作 | 目标视图与动作键 | 访问前提 | 影响 | 工具与来源或排除原因 |
| --- | --- | --- | --- | --- | --- |
| PlatformAdminView、UserAclView | acl.listPlatformUsers | platform_users · platform.listPlatformUsers | 平台管理员 | 读 · 查询 | Web |
| PlatformAdminView | acl.createPlatformUser | platform_users · platform.createPlatformUser | 平台管理员 | 写 · 权限或账号 | Web |
| PlatformAdminView | acl.deactivatePlatformUser | platform_users · platform.deactivatePlatformUser | 平台管理员 | 写 · 权限或账号 | Web |
| PlatformAdminView | acl.activatePlatformUser | platform_users · platform.activatePlatformUser | 平台管理员 | 写 · 权限或账号 | Web |
| PlatformAdminView | acl.resetPlatformUserPassword | platform_users · platform.resetPlatformUserPassword | 平台管理员 | 写 · 权限或账号 | Web |
| PlatformAdminView | acl.listPlatformWorkspaces | platform_workspaces · platform.listPlatformWorkspaces | 平台管理员 | 读 · 查询 | Web |
| PlatformAdminView | acl.createPlatformWorkspace | platform_workspaces · platform.createPlatformWorkspace | 平台管理员 | 写 · 权限或账号 | Web |
| DatasetsView、UserAclView | acl.listWorkspaceMembers | matrix · acl.list_workspace_members | 工作区管理员 | 读 · 查询 | 部分 · list_workspace_members · navigator_native |
| UserAclView | acl.upsertWorkspaceMember | matrix · acl.upsertWorkspaceMember | 工作区管理员 | 写 · 权限或账号 | Web |
| UserAclView | acl.removeWorkspaceMember | matrix · acl.removeWorkspaceMember | 工作区管理员 | 写 · 权限或账号 | Web |
| UserAclView | acl.setWorkspaceMemberModules | matrix · acl.setWorkspaceMemberModules | 工作区管理员 | 写 · 权限或账号 | Web |
| UserAclView | acl.createWorkspaceGroup | groups · acl.createWorkspaceGroup | 工作区管理员 | 写 · 权限或账号 | Web |
| UserAclView | acl.updateWorkspaceGroup | groups · acl.updateWorkspaceGroup | 工作区管理员 | 写 · 权限或账号 | Web |
| UserAclView | acl.addWorkspaceGroupMember | groups · acl.addWorkspaceGroupMember | 工作区管理员 | 写 · 权限或账号 | Web |
| UserAclView | acl.removeWorkspaceGroupMember | groups · acl.removeWorkspaceGroupMember | 工作区管理员 | 写 · 权限或账号 | Web |
| UserAclView | acl.grantDatasetFolderMember | folders · acl.grantDatasetFolderMember | 工作区管理员 | 写 · 权限或账号 | Web |
| UserAclView | acl.revokeDatasetFolderMember | folders · acl.revokeDatasetFolderMember | 工作区管理员 | 写 · 权限或账号 | Web |
| ProjectsManagementView、UserAclView | acl.listWorkspaceGroups | groups · acl.list_workspace_groups | 成员 | 读 · 查询 | 部分 · list_workspace_groups · navigator_native |
| DatasetsView、UserAclView | datasets.fetchDatasetFolders | dataset_folders · datasets.list_dataset_folders | 数据集 | 读 · 查询 | 部分 · list_dataset_folders · navigator_native |
| DatasetsView | datasets.createDatasetFolder | dataset_folders · datasets.create_folder | 数据集 + 工作区管理员 | 写 · 创建 | 仅隔离验收 · create_folder · navigator_native |
| DatasetsView | datasets.updateDatasetFolderApi | folder · datasets.update_folder | 数据集 + 工作区管理员 | 写 · 变更 | 仅隔离验收 · update_folder · navigator_native |
| DatasetsView | datasets.moveDatasetFolderApi | folder · datasets.move_folder | 数据集 + 工作区管理员 | 写 · 变更 | 仅隔离验收 · move_folder · navigator_native |
| 间接调用或未使用 | datasets.moveDatasetApi | — | 数据集 | 写 · 辅助或未使用 | 无调用点 |
| DatasetsView | datasets.updateDatasetApi | dataset · datasets.update_dataset | 数据集 | 写 · 变更 | 仅隔离验收 · update_dataset · navigator_native |
| DatasetsView | datasets.deriveDatasetDraftApi | dataset · datasets.derive_dataset_draft | 数据集 | 写 · 变更 | 仅隔离验收 · derive_dataset_draft · navigator_native |
| DatasetsView | datasets.grantFolderMemberApi | folders · acl.grantDatasetFolderMember | 数据集 | 写 · 权限或账号 | Web |
| DatasetsView | datasets.revokeFolderMemberApi | folders · acl.revokeDatasetFolderMember | 数据集 | 写 · 权限或账号 | Web |
| DatasetsView | datasets.createDatasetApi | folder · datasets.create_dataset | 数据集 | 写 · 创建 | create_dataset · navigator_native |
| DatasetsView、ProjectExportPanel | datasets.fetchDatasets | dataset_folders · datasets.search_datasets | 数据集 | 读 · 查询 | search_datasets · navigator_native |
| DatasetsView、EvaluationsView | datasets.fetchDatasetVersions | dataset · datasets.list_dataset_versions | 数据集 | 读 · 查询 | 部分 · list_dataset_versions · navigator_native |
| DatasetsView | datasets.publishDatasetVersionApi | dataset · datasets.freeze_dataset | 数据集 | 写 · 发布、提交或作业 | 仅隔离验收 · freeze_dataset · navigator_native |
| DatasetLineageModal | datasets.fetchDatasetVersionLineage | dataset · datasets.trace_version | 数据集 | 读 · 查询 | trace_version · mcp_shared |
| DatasetVersionManagementView | datasets.fetchDatasetVersionMembers | dataset · datasets.get_version_diff | 数据集 | 读 · 查询 | 部分 · get_version_diff · navigator_native |
| DatasetItemDetailModal | datasets.fetchDatasetItemLineage | dataset · datasets.get_item_lineage | 数据集 | 读 · 查询 | 部分 · get_item_lineage · navigator_native |
| 间接调用或未使用 | datasets.regressRevisionsToDatasetApi | — | 数据集 | 写 · 辅助或未使用 | 回归已通过项目迁移入口提供 |
| DatasetsView | datasets.fetchDataset | dataset · datasets.get_dataset | 数据集 | 读 · 查询 | 部分 · get_dataset · navigator_native |
| DatasetItemsPanel | datasets.fetchItemPage | dataset · datasets.list_dataset_items | 数据集 | 读 · 查询 | 部分 · list_dataset_items · navigator_native |
| DatasetItemCanvasView、DatasetsView、SampleComparison | datasets.fetchDatasetItem | dataset · datasets.get_dataset_item | 数据集 | 读 · 查询 | 部分 · get_dataset_item · navigator_native |
| DatasetVersionManagementView | datasets.fetchDatasetItems | dataset · datasets.list_dataset_items | 数据集 | 读 · 查询 | 部分 · list_dataset_items · navigator_native |
| DatasetAnswerReview | datasets.reviewDatasetDraft | dataset · datasets.review_dataset_draft | 数据集 | 写 · 变更 | 仅隔离验收 · review_dataset_draft · navigator_native |
| DatasetItemCanvasView | datasets.saveDatasetItemDraftApi | dataset · datasets.save_item_draft | 数据集 | 写 · 变更 | 仅隔离验收 · save_item_draft · navigator_native |
| DatasetsView、ExportsView | datasets.fetchExportRecords | exports · exports.list_exports | 数据集和导出 | 读 · 查询 | 部分 · list_exports · navigator_native |
| DatasetsView | datasets.fetchExportRecord | — | 数据集和导出 | 读 · 辅助或未使用 | 数据集列表与 Navigator 下载前刷新签名与进度，计入 datasets.export.download |
| DatasetsView | datasets.createExportApi | exports · exports.create_export | 数据集和导出 | 写 · 发布、提交或作业 | 仅隔离验收 · create_export · navigator_native |
| 间接调用或未使用 | datasets.importMappedPreannotationsApi | — | 项目 | 写 · 辅助或未使用 | BatchImportModal 实际导入 workflow 同名函数 |
| EvaluationsView、RunnersView | evaluation.listRunners | runners · runners.list_runners | Runner 或评估 | 读 · 查询 | list_runners · navigator_native |
| EvaluationsView、RunnersView | evaluation.listModels | models · runners.list_models | Runner 或评估 | 读 · 查询 | list_models · navigator_native |
| RunnersRegistryTab | evaluation.createRunnerApi | runners · runners.create_runner | Runner | 写 · 创建 | create_runner · navigator_native |
| RunnersRegistryTab | evaluation.updateRunnerApi | runners · runners.update_runner | Runner | 写 · 变更 | update_runner · navigator_native |
| RunnerDagDesigner | evaluation.createRunnerVersionApi | dag · runners.create_runner_version | Runner | 写 · 创建 | 仅隔离验收 · create_runner_version · navigator_native |
| RunnerDagDesigner | evaluation.updateRunnerVersionApi | dag · runners.update_runner_version | Runner | 写 · 变更 | 仅隔离验收 · update_runner_version · navigator_native |
| RunnerDagDesigner、RunnersRegistryTab | evaluation.publishRunnerVersionApi | dag · runners.publish_runner | Runner | 写 · 发布、提交或作业 | 仅隔离验收 · publish_runner · navigator_native |
| ModelsRegistryTab | evaluation.createModelApi | models · runners.create_model | Runner | 写 · 创建 | create_model · navigator_native |
| ModelsRegistryTab | evaluation.createModelVersionApi | models · runners.create_model_version | Runner | 写 · 创建 | 仅隔离验收 · create_model_version · navigator_native |
| EvaluationsView | evaluation.listEvaluationRuns | runs · evaluations.list_workflow_tasks | 评估 | 读 · 查询 | list_workflow_tasks · mcp_shared |
| EvaluationsView | evaluation.createEvaluationRun | evaluation_form · evaluations.create_evaluation_run | 评估 | 写 · 发布、提交或作业 | create_evaluation_run · navigator_native |
| EvaluationsView | evaluation.rerunEvaluation | outputs · evaluations.rerun_evaluation | 评估 | 写 · 发布、提交或作业 | 仅隔离验收 · rerun_evaluation · navigator_native |
| EvaluationsView | evaluation.cancelEvaluation | pipeline · evaluations.cancel_evaluation | 评估 | 写 · 发布、提交或作业 | 仅隔离验收 · cancel_evaluation · navigator_native |
| EvaluationsView | evaluation.getEvaluationReport | outputs · evaluations.summarize_report | 评估 | 读 · 查询 | 部分 · summarize_report · mcp_shared |
| EvaluationsView | evaluation.compareEvaluationRunsApi | compare · evaluations.compare_runs | 评估 | 读 · 查询 | compare_runs · mcp_shared |
| 间接调用或未使用 | evaluation.triggerEvaluationRun | — | 评估 | 写 · 辅助或未使用 | 无调用点 |
| 间接调用或未使用 | evaluation.getEvaluationPipeline | — | 评估 | 读 · 辅助或未使用 | 仅 Navigator 使用的只读快照 |
| ArgoPipelinePanel | evaluation.getEvaluationWorkflowYaml | pipeline · evaluations.get_pipeline_manifest_summary | 评估 | 读 · 查询 | 部分 · get_pipeline_manifest_summary · navigator_native |
| ArgoPipelinePanel | evaluation.getEvaluationNodeLogs | pipeline · evaluations.get_node_log_summary | 评估 | 读 · 查询 | 部分 · get_node_log_summary · navigator_native |
| ArgoPipelinePanel | evaluation.retryEvaluationNodeApi | pipeline · evaluations.retry_node | 评估 | 写 · 发布、提交或作业 | 仅隔离验收 · retry_node · navigator_native |
| ArgoPipelinePanel | evaluation.buildEvaluationWsUrl | pipeline · evaluations.trigger_evaluation | 评估 | 写 · 发布、提交或作业 | 仅隔离验收 · trigger_evaluation · navigator_native |
| AsyncJobsContext | jobs.fetchWorkspaceJobsApi | timeline · jobs.list_background_jobs | 成员 | 读 · 查询 | 部分 · list_background_jobs · navigator_native |
| AsyncJobsContext | jobs.fetchWorkspaceJobDetailApi | job · jobs.inspect_background_job | 成员 | 读 · 查询 | inspect_background_job · navigator_native |
| AsyncJobsContext | jobs.buildWorkspaceJobsWsUrl | — | 成员 | 读 · 辅助或未使用 | 作业列表实时刷新 |
| AsyncJobTimelineDrawer、AsyncJobsContext、DatasetsView、ExportsView、ProjectExportPanel | jobs.withAttachmentDownload | job · jobs.withAttachmentDownload | 成员 | 读 · 下载 | Web |
| DatasetsView、EvaluationsView、RunnersView、TemplatesView、WorkbenchView | templates.fetchWorkspaceTemplates | templates · templates.list_templates | 模板 | 读 · 查询 | 部分 · list_templates · navigator_native |
| DatasetsView | templates.fetchTemplate | template · templates.get_template | 模板 | 读 · 查询 | 部分 · get_template · navigator_native |
| TemplatesView | templates.createWorkspaceTemplate | template_designer · templates.create_template | 模板 | 写 · 创建 | 仅隔离验收 · create_template · navigator_native |
| TemplatesView | templates.createTemplateVersionApi | template · templates.create_template_version | 模板 | 写 · 创建 | 仅隔离验收 · create_template_version · navigator_native |
| TemplatesView | templates.updateTemplateVersionApi | template · templates.update_template_version | 模板 | 写 · 变更 | 仅隔离验收 · update_template_version · navigator_native |
| TemplatesView | templates.publishWorkspaceTemplateVersion | template · templates.publish_template | 模板 | 写 · 发布、提交或作业 | 仅隔离验收 · publish_template · navigator_native |
| TemplatesView | templates.validateSampleOnServer | template · templates.validateSampleOnServer | 模板 | 读 · 查询 | Web |
| ProjectManagementDetailView | workflow.updateProjectApi | project · projects.update_project | 项目 | 写 · 变更 | update_project · navigator_native |
| ProjectManagementDetailView | workflow.updateBatchStepApi | project · projects.update_batch_step | 项目 | 写 · 权限或账号 | 仅隔离验收 · update_batch_step · navigator_native |
| ProjectsManagementView | workflow.createProjectApi | projects · projects.create_project | 项目 | 写 · 创建 | create_project · navigator_native |
| ProjectsManagementView | workflow.createBatchApi | project · projects.create_batch | 项目 | 写 · 创建 | create_batch · navigator_native |
| ProjectsManagementView | workflow.configureBatchStepsApi | project · projects.configure_batch_steps | 项目 | 写 · 变更 | 仅隔离验收 · configure_batch_steps · navigator_native |
| ProjectsManagementView | workflow.fetchWorkflowOptionsApi | project · projects.list_step_assignments | 项目 | 读 · 查询 | 部分 · list_step_assignments · navigator_native |
| ProjectsManagementView、WorkbenchView | workflow.fetchWorkspaceProjects | projects · projects.search_projects | 项目 | 读 · 查询 | search_projects · navigator_native |
| WorkbenchView | workflow.fetchProjectBatches | project · projects.list_project_batches | 项目 | 读 · 查询 | 部分 · list_project_batches · navigator_native |
| WorkbenchView | workflow.fetchBatchSteps | project · projects.list_batch_steps | 项目 | 读 · 查询 | 部分 · list_batch_steps · navigator_native |
| ProjectManagementDetailView | workflow.fetchProjectOverviewApi | project · projects.get_project_overview | 项目 | 读 · 查询 | get_project_overview · navigator_native |
| ProjectExportPanel、ProjectManagementDetailView | workflow.fetchProjectDetailsApi | project · projects.get_project_details | 项目 | 读 · 查询 | 部分 · get_project_details · navigator_native |
| ProjectManagementDetailView | workflow.fetchProjectMetricsApi | project · projects.get_project_metrics | 项目 | 读 · 查询 | 部分 · get_project_metrics · navigator_native |
| ProjectExportPanel | workflow.createProjectExportTaskApi | project · projects.create_project_export | 项目 | 写 · 发布、提交或作业 | 仅隔离验收 · create_project_export · navigator_native |
| ProjectExportPanel | workflow.fetchProjectExportTasksApi | project · projects.list_project_exports | 项目 | 读 · 查询 | 部分 · list_project_exports · navigator_native |
| ProjectExportPanel | workflow.fetchProjectExportTaskDetailApi | project · projects.get_project_export | 项目 | 读 · 查询 | 部分 · get_project_export · navigator_native |
| BatchImportModal | workflow.uploadWorkspaceObjectApi | project · projects.uploadWorkspaceObjectApi | 项目 | 写 · 变更 | Web |
| BatchImportModal | workflow.importBatchSamplesApi | project · projects.import_batch_samples | 项目 | 写 · 发布、提交或作业 | 仅隔离验收 · import_batch_samples · navigator_native |
| BatchImportModal | workflow.importMappedPreannotationsApi | project · projects.import_preannotations | 项目 | 写 · 发布、提交或作业 | 仅隔离验收 · import_preannotations · navigator_native |
| BatchImportModal | workflow.importDialoguePackageApi | project · projects.import_dialogue_package | 项目 | 写 · 发布、提交或作业 | 仅隔离验收 · import_dialogue_package · navigator_native |
| ProjectManagementDetailView | workflow.assignAttemptApi | project · projects.assign_attempt | 项目 | 写 · 变更 | 仅隔离验收 · assign_attempt · navigator_native |
| ProjectManagementDetailView | workflow.cancelWorkItemApi | project · projects.cancel_work_item | 项目 | 写 · 发布、提交或作业 | 仅隔离验收 · cancel_work_item · navigator_native |
| MyTasksView | workflow.fetchMyTaskProjects | task_queues · tasks.search_projects | 参与者 | 读 · 查询 | search_projects · navigator_native |
| MyTasksView | workflow.fetchMyClaimedTasks | task_queues · tasks.list_my_tasks | 参与者 | 读 · 查询 | list_my_tasks · navigator_native |
| MyTasksView、WorkbenchView | workflow.claimNextAttempt | task_queues · tasks.claim_task | 参与者 | 写 · 变更 | 仅隔离验收 · claim_task · navigator_native |
| MyTasksView | workflow.openReserved | task_queues · tasks.open_reserved | 参与者 | 写 · 变更 | 仅隔离验收 · open_reserved · navigator_native |
| MyTasksView | workflow.releaseRemainingClaims | task_queues · tasks.release_claims | 参与者 | 写 · 变更 | 仅隔离验收 · release_claims · navigator_native |
| MyTasksView、WorkbenchView | workflow.saveAttemptDraftApi | annotation · tasks.save_attempt_draft | 参与者 | 写 · 变更 | 仅隔离验收 · save_attempt_draft · navigator_native |
| MyTasksView | workflow.reportAttemptActivityApi | — | 参与者 | 写 · 辅助或未使用 | 自动活动记录 |
| MyTasksView | workflow.renewAttemptLeaseApi | — | 参与者 | 写 · 辅助或未使用 | 自动续租 |
| MyTasksView | workflow.skipAttemptApi | annotation · tasks.skip_attempt | 参与者 | 写 · 变更 | 仅隔离验收 · skip_attempt · navigator_native |
| ProjectManagementDetailView | workflow.setBatchReviewersApi | project · projects.setBatchReviewersApi | 工作区管理员 | 写 · 权限或账号 | Web |
| MyTasksView、WorkbenchView | workflow.submitAnnotationApi | annotation · tasks.submit_annotation | 标注员 | 写 · 发布、提交或作业 | 仅隔离验收 · submit_annotation · navigator_native |
| MyTasksView、WorkbenchView | workflow.submitReviewApi | annotation · tasks.submit_review | 审核员 | 写 · 发布、提交或作业 | 仅隔离验收 · submit_review · navigator_native |
| EvaluationsView | evaluation.report/export | outputs · evaluations.report/export | 评估 | 读 · 下载 | Web |
| EvaluationsView | evaluation.metrics_download_url | outputs · evaluations.metrics_download_url | 评估 | 读 · 下载 | Web |
| EvaluationsView | evaluation.predictions_download_url | outputs · evaluations.predictions_download_url | 评估 | 读 · 下载 | Web |
| ProjectManagementDetailView | workflow.source_download_url | project · projects.source_download_url | 项目 | 读 · 下载 | Web |
| ProjectExportPanel | workflow.createProjectExportTaskApi.migrate | project · projects.migrate_project_data | 项目 + 数据集 | 写 · 发布、提交或作业 | 仅隔离验收 · migrate_project_data · navigator_native |
| ProjectExportPanel | workflow.export.download | project · projects.workflow.export.download | 项目 | 读 · 下载 | Web |
| ExportsView | datasets.export.download | dataset · datasets.datasets.export.download | 数据集和导出 | 读 · 下载 | Web |
| DatasetLineageModal | datasets.export.download | dataset · datasets.datasets.export.download | 数据集 | 读 · 下载 | Web |

## 控件变更检查

下列页面按按钮、菜单、表单及交互事件记录数量。数量或事件绑定变动时重新核对具体业务动作。

| 文件 | 控件和事件数 · 绑定摘要 |
| --- | ---: |
| features/acl/PlatformAdminView.tsx | 16 · e3756e53ed07 |
| features/acl/UserAclView.tsx | 26 · 70ecc38ab18e |
| features/auth/ConsentPage.tsx | 6 · e96672e0ac3c |
| features/auth/GrantsPage.tsx | 12 · 67f19fe4bb53 |
| features/auth/LoginPage.tsx | 11 · eb919f3278e8 |
| features/auth/LoginView.tsx | 5 · a1458fb3a3fe |
| features/auth/WorkspaceShell.tsx | 17 · 93ae0489ae3b |
| features/cli/CliPage.tsx | 2 · 3811e778711f |
| features/datasets/DatasetActionModals.tsx | 11 · 68a329e1f75e |
| features/datasets/DatasetAnswerReview.tsx | 3 · 533b2df0f589 |
| features/datasets/DatasetItemCanvasView.tsx | 6 · 48b33887abb6 |
| features/datasets/DatasetItemDetailModal.tsx | 12 · 9361da1d5e17 |
| features/datasets/DatasetItemsPanel.tsx | 4 · 500e37151630 |
| features/datasets/DatasetLineageModal.tsx | 2 · de9e2e8038b9 |
| features/datasets/DatasetVersionManagementView.tsx | 19 · 8c7e9fb75216 |
| features/datasets/DatasetsView.tsx | 88 · 0cb135a6b277 |
| features/datasets/ExportsView.tsx | 3 · 414dc6e01d09 |
| features/dialogue/DialogueGraphEditor.tsx | 37 · e07026b5153d |
| features/dialogue/StructuredJsonFieldsEditor.tsx | 13 · b1d55b47f38b |
| features/evaluations/ArgoPipelinePanel.tsx | 28 · 25de5a5e8e72 |
| features/evaluations/EvaluationsView.tsx | 29 · 8dd55c0dd01e |
| features/evaluations/ModelsRegistryTab.tsx | 14 · b049050a97c4 |
| features/evaluations/RunnerDagDesigner.tsx | 33 · 211480611edf |
| features/evaluations/RunnersRegistryTab.tsx | 11 · 33fad6acd57b |
| features/evaluations/SampleComparison.tsx | 8 · 54be76b66f08 |
| features/jobs/AsyncJobTimelineDrawer.tsx | 7 · a06a3d50f144 |
| features/jobs/AsyncJobsContext.tsx | 4 · c82062c25dc9 |
| features/projects/BatchImportModal.tsx | 30 · 1543c1925a09 |
| features/projects/ProjectExportPanel.tsx | 18 · df3705b8ede8 |
| features/projects/ProjectManagementDetailView.tsx | 45 · cb2ab260d7f4 |
| features/projects/ProjectsManagementView.tsx | 15 · 00ba6d57e2c8 |
| features/projects/StepParticipants.tsx | 4 · 17607ddedb59 |
| features/projects/WorkbenchView.tsx | 13 · 24980d0a85de |
| features/tasks/AnnotationFormFields.tsx | 9 · 68f500fc4a67 |
| features/tasks/MyTasksView.tsx | 25 · b727b408cba2 |
| features/templates/TemplateDesigner.tsx | 26 · 0e87430bc89b |
| features/templates/TemplatesView.tsx | 26 · f79077447c18 |
