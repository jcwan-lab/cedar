"""Web action inventory and drift checks. Refresh the reviewed snapshot only after reviewing new controls."""

import re
from dataclasses import dataclass
from pathlib import Path

from apps.api.services.navigator.registry import TOOLS

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "apps/web/src"
REPORT = ROOT / "harness/plan/release_1.0.3/web-actions.md"
# Each symbol is intentionally listed. Unreviewed wrappers must fail the inventory check.
GROUPS = {
    (
        "acl",
        "平台管理员",
    ): "listPlatformUsers createPlatformUser deactivatePlatformUser activatePlatformUser resetPlatformUserPassword listPlatformWorkspaces createPlatformWorkspace",
    (
        "acl",
        "工作区管理员",
    ): "listWorkspaceMembers upsertWorkspaceMember removeWorkspaceMember setWorkspaceMemberModules createWorkspaceGroup updateWorkspaceGroup addWorkspaceGroupMember removeWorkspaceGroupMember grantDatasetFolderMember revokeDatasetFolderMember",
    ("acl", "成员"): "listWorkspaceGroups",
    (
        "templates",
        "模板",
    ): "fetchWorkspaceTemplates fetchTemplate createWorkspaceTemplate createTemplateVersionApi updateTemplateVersionApi publishWorkspaceTemplateVersion validateSampleOnServer",
    (
        "datasets",
        "数据集",
    ): "fetchDatasetFolders createDatasetFolder updateDatasetFolderApi moveDatasetFolderApi moveDatasetApi updateDatasetApi deriveDatasetDraftApi grantFolderMemberApi revokeFolderMemberApi createDatasetApi fetchDatasets fetchDatasetVersions publishDatasetVersionApi fetchDatasetVersionLineage fetchDatasetVersionMembers fetchDatasetItemLineage regressRevisionsToDatasetApi fetchDataset fetchItemPage fetchDatasetItem fetchDatasetItems reviewDatasetDraft saveDatasetItemDraftApi",
    ("datasets", "数据集和导出"): "fetchExportRecords fetchExportRecord createExportApi",
    ("datasets", "项目"): "importMappedPreannotationsApi",
    ("evaluation", "Runner 或评估"): "listRunners listModels",
    (
        "evaluation",
        "Runner",
    ): "createRunnerApi updateRunnerApi createRunnerVersionApi updateRunnerVersionApi publishRunnerVersionApi createModelApi createModelVersionApi",
    (
        "evaluation",
        "评估",
    ): "listEvaluationRuns createEvaluationRun rerunEvaluation cancelEvaluation getEvaluationReport compareEvaluationRunsApi triggerEvaluationRun getEvaluationPipeline getEvaluationWorkflowYaml getEvaluationNodeLogs retryEvaluationNodeApi buildEvaluationWsUrl",
    (
        "workflow",
        "项目",
    ): "updateProjectApi updateBatchStepApi createProjectApi createBatchApi configureBatchStepsApi fetchWorkflowOptionsApi fetchWorkspaceProjects fetchProjectBatches fetchBatchSteps fetchProjectOverviewApi fetchProjectDetailsApi fetchProjectMetricsApi createProjectExportTaskApi fetchProjectExportTasksApi fetchProjectExportTaskDetailApi uploadWorkspaceObjectApi importBatchSamplesApi importMappedPreannotationsApi importDialoguePackageApi assignAttemptApi cancelWorkItemApi",
    (
        "workflow",
        "参与者",
    ): "fetchMyTaskProjects fetchMyClaimedTasks claimNextAttempt openReserved releaseRemainingClaims saveAttemptDraftApi reportAttemptActivityApi renewAttemptLeaseApi skipAttemptApi",
    ("workflow", "工作区管理员"): "setBatchReviewersApi",
    ("workflow", "标注员"): "submitAnnotationApi",
    ("workflow", "审核员"): "submitReviewApi",
    (
        "jobs",
        "成员",
    ): "fetchWorkspaceJobsApi fetchWorkspaceJobDetailApi buildWorkspaceJobsWsUrl withAttachmentDownload",
}

ISOLATED = {
    "configureBatchStepsApi": "configure_batch_steps",
    "updateBatchStepApi": "update_batch_step",
    "importBatchSamplesApi": "import_batch_samples",
    "importMappedPreannotationsApi": "import_preannotations",
    "importDialoguePackageApi": "import_dialogue_package",
    "assignAttemptApi": "assign_attempt",
    "cancelWorkItemApi": "cancel_work_item",
    "createProjectExportTaskApi": "create_project_export",
    "createProjectExportTaskApi.migrate": "migrate_project_data",
    "claimNextAttempt": "claim_task",
    "openReserved": "open_reserved",
    "releaseRemainingClaims": "release_claims",
    "saveAttemptDraftApi": "save_attempt_draft",
    "skipAttemptApi": "skip_attempt",
    "createWorkspaceTemplate": "create_template",
    "createTemplateVersionApi": "create_template_version",
    "updateTemplateVersionApi": "update_template_version",
    "createDatasetFolder": "create_folder",
    "updateDatasetFolderApi": "update_folder",
    "moveDatasetFolderApi": "move_folder",
    "updateDatasetApi": "update_dataset",
    "deriveDatasetDraftApi": "derive_dataset_draft",
    "reviewDatasetDraft": "review_dataset_draft",
    "saveDatasetItemDraftApi": "save_item_draft",
    "createExportApi": "create_export",
    "createRunnerVersionApi": "create_runner_version",
    "updateRunnerVersionApi": "update_runner_version",
    "createModelVersionApi": "create_model_version",
    "publishWorkspaceTemplateVersion": "publish_template",
    "publishRunnerVersionApi": "publish_runner",
    "publishDatasetVersionApi": "freeze_dataset",
    "submitAnnotationApi": "submit_annotation",
    "submitReviewApi": "submit_review",
    "buildEvaluationWsUrl": "trigger_evaluation",
    "rerunEvaluation": "rerun_evaluation",
    "cancelEvaluation": "cancel_evaluation",
    "retryEvaluationNodeApi": "retry_node",
}
SUPPORTED = {
    "createBatchApi": "create_batch",
    "updateProjectApi": "update_project",
    "updateRunnerApi": "update_runner",
    "fetchProjectOverviewApi": "get_project_overview",
    "listRunners": "list_runners",
    "listModels": "list_models",
    "createRunnerApi": "create_runner",
    "createModelApi": "create_model",
    "fetchWorkspaceProjects": "search_projects",
    "fetchMyTaskProjects": "search_projects",
    "fetchMyClaimedTasks": "list_my_tasks",
    "createProjectApi": "create_project",
    "createDatasetApi": "create_dataset",
    "createEvaluationRun": "create_evaluation_run",
    "fetchDatasets": "search_datasets",
    "fetchDatasetVersionLineage": "trace_version",
    "listEvaluationRuns": "list_workflow_tasks",
    "getEvaluationPipeline": "get_pipeline_snapshot",
    "compareEvaluationRunsApi": "compare_runs",
    "fetchWorkspaceJobDetailApi": "inspect_background_job",
}
PARTIAL = {
    "fetchProjectExportTaskDetailApi": "get_project_export",
    "getEvaluationWorkflowYaml": "get_pipeline_manifest_summary",
    "getEvaluationNodeLogs": "get_node_log_summary",
    "fetchDataset": "get_dataset",
    "fetchItemPage": "list_dataset_items",
    "fetchDatasetItems": "list_dataset_items",
    "fetchDatasetItem": "get_dataset_item",
    "fetchDatasetItemLineage": "get_item_lineage",
    "fetchDatasetVersionMembers": "get_version_diff",
    "listWorkspaceMembers": "list_workspace_members",
    "listWorkspaceGroups": "list_workspace_groups",
    "fetchExportRecords": "list_exports",
    "fetchBatchSteps": "list_batch_steps",
    "fetchWorkflowOptionsApi": "list_step_assignments",
    "fetchProjectExportTasksApi": "list_project_exports",
    "getEvaluationReport": "summarize_report",
    "fetchDatasetVersions": "list_dataset_versions",
    "fetchProjectDetailsApi": "get_project_details",
    "fetchProjectMetricsApi": "get_project_metrics",
    "fetchWorkspaceTemplates": "list_templates",
    "fetchTemplate": "get_template",
    "fetchWorkspaceJobsApi": "list_background_jobs",
    "fetchProjectBatches": "list_project_batches",
    "fetchDatasetFolders": "list_dataset_folders",
}
ROLES = {
    "普通成员": {"成员"},
    "标注员": {"成员", "参与者", "标注员"},
    "审核员": {"成员", "参与者", "审核员"},
    "项目管理模块": {"成员", "项目"},
    "项目和数据集模块": {"成员", "项目", "数据集"},
    "数据集模块": {"成员", "数据集"},
    "数据集和导出模块": {"成员", "数据集", "数据集和导出"},
    "评估模块": {"成员", "评估", "Runner 或评估"},
    "Runner 模块": {"成员", "Runner", "Runner 或评估"},
    "模板模块": {"成员", "模板"},
    "工作区管理员": {
        role
        for _, role in GROUPS
        if role not in {"平台管理员", "参与者", "标注员", "审核员"}
    },
    "平台管理面板": {"平台管理员"},
}


# Each exception has a checked call site or an explicit reason for exclusion.
EXCLUDED = {
    "datasets.fetchExportRecord": "数据集列表与 Navigator 下载前刷新签名与进度，计入 datasets.export.download",
    "datasets.importMappedPreannotationsApi": "BatchImportModal 实际导入 workflow 同名函数",
    "datasets.moveDatasetApi": "无调用点",
    "datasets.regressRevisionsToDatasetApi": "回归已通过项目迁移入口提供",
    "evaluation.triggerEvaluationRun": "无调用点",
    "evaluation.getEvaluationPipeline": "仅 Navigator 使用的只读快照",
    "jobs.buildWorkspaceJobsWsUrl": "作业列表实时刷新",
    "workflow.reportAttemptActivityApi": "自动活动记录",
    "workflow.renewAttemptLeaseApi": "自动续租",
}
ALIASES = {
    "grantFolderMemberApi": "grantDatasetFolderMember",
    "revokeFolderMemberApi": "revokeDatasetFolderMember",
    "fetchDatasetItems": "fetchItemPage",
}
# Downloads and distinct submit modes are user actions even without separate API wrappers.
EXTRA = (
    ("评估", "读", "report/export", "evaluation", "EvaluationsView", "report/export?"),
    (
        "评估",
        "读",
        "metrics_download_url",
        "evaluation",
        "EvaluationsView",
        "report.metrics_download_url",
    ),
    (
        "评估",
        "读",
        "predictions_download_url",
        "evaluation",
        "EvaluationsView",
        "report.predictions_download_url",
    ),
    (
        "项目",
        "读",
        "source_download_url",
        "workflow",
        "ProjectManagementDetailView",
        "overview.source_download_url",
    ),
    (
        "项目",
        "写",
        "createProjectExportTaskApi.migrate",
        "workflow",
        "ProjectExportPanel",
        "PROJECT_EXPORT_MODES.MIGRATE",
    ),
    ("项目", "读", "export.download", "workflow", "ProjectExportPanel", "a.download"),
    (
        "数据集和导出",
        "读",
        "export.download",
        "datasets",
        "ExportsView",
        "r.download_url",
    ),
    (
        "数据集",
        "读",
        "export.download",
        "datasets",
        "DatasetLineageModal",
        "exp.download_url",
    ),
)


@dataclass(frozen=True)
class Entry:
    role: str
    effect: str
    name: str
    client: str
    views: str

    @property
    def action(self) -> str:
        return (
            ALIASES.get(self.name, self.name)
            if self.name != "export.download"
            else self.client + "." + self.name
        )

    @property
    def exclusion(self) -> str | None:
        return EXCLUDED.get(self.client + "." + self.name)

    @property
    def risk(self) -> str:
        if self.exclusion:
            return "辅助或未使用"
        if self.effect == "读":
            return (
                "下载"
                if "download" in self.name.lower() or self.name == "report/export"
                else "查询"
            )
        if (
            self.client == "acl"
            or "FolderMember" in self.name
            or self.name in {"setBatchReviewersApi", "updateBatchStepApi"}
        ):
            return "权限或账号"
        if self.name.startswith(
            (
                "cancel",
                "publish",
                "submit",
                "retry",
                "rerun",
                "buildEvaluation",
                "createEvaluation",
                "createExport",
                "createProjectExport",
                "import",
            )
        ):
            return "发布、提交或作业"
        return "创建" if self.name.startswith("create") else "变更"


def inventory() -> list[Entry]:
    files = {
        p: p.read_text()
        for p in (WEB / "features").rglob("*.tsx")
        if "navigator" not in p.parts
    }
    entries: list[Entry] = []
    for client in sorted({f for f, _ in GROUPS}):
        source = (WEB / "core/api" / (client + ".ts")).read_text()
        actual = set(re.findall(r"^export (?:async )?function (\w+)", source, re.M))
        expected = {
            name
            for (file, _), names in GROUPS.items()
            if file == client
            for name in names.split()
        }
        assert actual == expected
        for (file, role), names in GROUPS.items():
            if file != client:
                continue
            for name in names.split():
                found = [
                    p.stem
                    for p, text in files.items()
                    if re.search(r"\b" + name + r"\b", text)
                ]
                if client == "datasets" and name == "importMappedPreannotationsApi":
                    found = []
                if not found:
                    assert client + "." + name in EXCLUDED
                read = name.startswith(
                    (
                        "fetch",
                        "list",
                        "get",
                        "compare",
                        "validate",
                        "withAttachment",
                        "buildWorkspace",
                    )
                )
                entries.append(
                    Entry(
                        role,
                        "读" if read else "写",
                        name,
                        file,
                        "、".join(sorted(set(found))) or "间接调用或未使用",
                    )
                )
    for role, effect, action, client, view, hook in EXTRA:
        assert any(p.stem == view and hook in source for p, source in files.items())
        entries.append(Entry(role, effect, action, client, view))
    assert {r.client + "." + r.name for r in entries if r.exclusion} == EXCLUDED.keys()
    return entries


def render() -> str:
    from apps.api.services.navigator.web_actions import ENTRIES

    rows = inventory()
    lines = [
        "# Navigator 的 Web 操作盘点",
        "",
        "由 [盘点测试](../../../tests/test_navigator_inventory.py) 核对工作区业务客户端、评估报告直链和页面控件。入口名按调用点列出，含弹窗和详情。登录、个人会话、切换身份及纯界面操作不计入业务接口。平台管理单独列出。",
        "",
        "## 角色与模块覆盖",
        "",
        f"按当前源码登记 {len(rows)} 个入口，其中 {len(EXCLUDED)} 个为辅助或未使用的接口。按动作去重后共 {len({r.action for r in rows if not r.exclusion})} 项。确认、取消、分页和重试属于原操作，导出下载与迁移分列。多种格式按同一下载操作登记。",
        "",
        "下表按每种身份的单模块权限组合统计，假设满足步骤分配、目录链、资源状态、版本和租约条件。分母为该组合的业务动作数，部分信息和跳转不计已接入。仅隔离环境可用的操作另列，包含在分母内。静态登记不等同于逐账号实机执行。",
        "",
        "| 身份或模块 | 读 · 已接入 / 总数 | 写 · 已接入 / 总数 | 另有隔离写 |",
        "| --- | ---: | ---: | ---: |",
    ]

    def prerequisite(action: str) -> str | None:
        if action in {
            "createDatasetFolder",
            "updateDatasetFolderApi",
            "moveDatasetFolderApi",
        }:
            return "工作区管理员"
        if action == "createProjectExportTaskApi.migrate":
            return "数据集"
        return None

    for role, grants in ROLES.items():
        counts = []
        for effect in ("读", "写"):
            scoped = {
                r.action: r
                for r in rows
                if r.role in grants
                and r.effect == effect
                and not r.exclusion
                and (not prerequisite(r.action) or prerequisite(r.action) in grants)
            }.values()
            n = sum(r.name in SUPPORTED for r in scoped)
            counts.append(f"{n}/{len(scoped)} ({n/len(scoped):.0%})" if scoped else "—")
            if effect == "写":
                counts.append(str(sum(r.action in ISOLATED for r in scoped)))
        lines.append(f"| {role} | {' | '.join(counts)} |")
    lines.extend(
        [
            "",
            "## 业务入口与工具",
            "",
            "写操作均需重新鉴权和确认。未接入写入统一留在 Web。工作流的 WebSocket 会触发执行，归为写。管理员和授权操作仅在原界面完成。",
            "",
            "按动作键定位[测试证据](local-acceptance.md#按动作核对本地证据)。部分查询只核对限定字段。平台和 CLI 只切换本地标签。登录、个人授权和 OAuth 同意页不注入工作区工具。",
            "",
            "| 入口 | 客户端与动作 | 目标视图与动作键 | 访问前提 | 影响 | 工具与来源或排除原因 |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
    )
    for r in rows:
        name = SUPPORTED.get(r.name) or PARTIAL.get(r.name) or ISOLATED.get(r.action)
        suffix = (
            "仅隔离验收 · "
            if r.action in ISOLATED
            else "部分 · "
            if r.name in PARTIAL
            else ""
        ) + (name + " · " + TOOLS[name].origin if name else "Web")
        entry = ENTRIES.get(r.action) if not r.exclusion else None
        access = r.role + (
            " + " + str(prerequisite(r.action)) if prerequisite(r.action) else ""
        )
        binding = f"{entry.view} · {entry.action_key}" if entry else "—"
        lines.append(
            f"| {r.views} | {r.client}.{r.name} | {binding} | {access} | {r.effect} · {r.risk} | {r.exclusion or suffix} |"
        )
    lines.extend(
        [
            "",
            "## 控件变更检查",
            "",
            "下列页面按按钮、菜单、表单及交互事件记录数量。数量或事件绑定变动时重新核对具体业务动作。",
            "",
            "| 文件 | 控件和事件数 · 绑定摘要 |",
            "| --- | ---: |",
        ]
    )
    for file in sorted((WEB / "features").rglob("*.tsx")):
        if "navigator" in file.parts:
            continue
        count = len(
            re.findall(
                r"<(?:button|Button|MenuItem|form)\b|\bon(?:Click|Submit|Change|Select)\s*=",
                file.read_text(),
            )
        )
        if count:
            from hashlib import sha256

            bindings = re.findall(
                r"(?:on(?:Click|Submit|Change|Select)|href)\s*=\s*([^\n]+)",
                file.read_text(),
            )
            digest = sha256("\n".join(bindings).encode()).hexdigest()[:12]
            lines.append(f"| {file.relative_to(WEB)} | {count} · {digest} |")
    return "\n".join(lines) + "\n"


def test_web_inventory() -> None:
    assert render() == REPORT.read_text()


def test_coverage_mapping() -> None:
    doc = REPORT.with_name("coverage.md").read_text()
    refs = [
        k
        for line in doc.splitlines()
        if line.startswith("| `")
        for k in re.findall(r"`([^`]+)`", line.split("|")[1])
    ]
    assert len(refs) == len(set(refs))
    assert set(refs) == {r.action for r in inventory() if not r.exclusion}
    assert not SUPPORTED.keys() & PARTIAL.keys()


def test_registered_web_actions() -> None:
    from dataclasses import replace
    import pytest
    from apps.api.services.navigator.web_actions import (
        ENTRIES,
        register,
        manual_actions,
    )
    from apps.api.enums.navigator import Destination as D
    from apps.api.services.navigator.planner import FEATURES
    from apps.api.services.navigator.registry import WRITES

    rows = {r.action: r for r in inventory() if not r.exclusion}
    assert rows.keys() == ENTRIES.keys()
    assert len({r.action_key for r in ENTRIES.values()}) == len(rows)
    assert ENTRIES["fetchProjectOverviewApi"].view == "project"
    assert ENTRIES["getEvaluationNodeLogs"].view == "pipeline"
    assert ENTRIES["validateSampleOnServer"].view == "template"
    assert all(
        entry.manual_reason for entry in ENTRIES.values() if entry.support != "full"
    )
    for key, row in rows.items():
        target = ENTRIES[key]
        assert target.tool == (ISOLATED.get(key) or (SUPPORTED | PARTIAL).get(row.name))
        assert (target.support == "isolated") == (key in ISOLATED)
        assert target.access == ("read" if row.effect == "读" else "write")
        assert (target.support == "partial") == (row.name in PARTIAL)
        if target.access == "write" and target.tool:
            assert FEATURES[target.feature] == target.tool
    assert {e.tool for e in ENTRIES.values() if e.access == "write" and e.tool} == set(
        WRITES
    )
    assert "retryEvaluationNodeApi" in manual_actions("evaluations", {D.EVALUATIONS})
    assert not manual_actions("acl", {D.TASKS}) and not manual_actions(
        "platform", set(D)
    )
    # A real table can have the same name as its module, a detail cannot.
    with pytest.raises(ValueError, match="view"):
        register([replace(ENTRIES["fetchProjectOverviewApi"], view="projects")])
    item = ENTRIES["createProjectApi"]
    for invalid in (
        item,
        replace(item, key="other"),
        replace(item, key="other", action_key="projects.alt", view="dag"),
        replace(item, key="other", action_key="projects.alt", version=2),
        replace(item, key="other", action_key="projects.alt", support="partial"),
        replace(item, key="other", action_key="projects.alt", access="read"),
        replace(item, key="other", action_key="projects.alt", tool="unknown"),
        replace(
            item, key="other", action_key="projects.alt", feature="projects.invalid"
        ),
    ):
        with pytest.raises(ValueError):
            register([item, invalid])


def test_action_roles_and_tool_ownership() -> None:
    """Each action needs a positive role and a denied control, including manual handoffs."""
    from apps.api.enums.navigator import Destination as D
    from apps.api.schemas.navigator_views import MODULES
    from apps.api.services.navigator.catalog import get_feature_guide
    from apps.api.services.navigator.discovery import READS
    from apps.api.services.navigator.web_actions import ENTRIES, manual_actions

    # Independent from feature declarations. Cross-module readers intentionally
    # reuse the same business service, but not the same landing page.
    grants = {
        "项目": {D.PROJECTS},
        "参与者": {D.TASKS},
        "标注员": {D.TASKS},
        "审核员": {D.TASKS},
        "工作区管理员": {D.ACL},
        "成员": {D.JOBS},
        "数据集": {D.DATASETS},
        "数据集和导出": {D.DATASETS, D.EXPORTS},
        "评估": {D.EVALUATIONS},
        "Runner 或评估": {D.RUNNERS, D.EVALUATIONS},
        "Runner": {D.RUNNERS},
        "模板": {D.TEMPLATES},
        "平台管理员": set(),
    }
    tested = set()
    for row in inventory():
        if row.exclusion:
            continue
        entry = ENTRIES[row.action]
        assert any(row.role in role for role in ROLES.values())
        allowed = grants[row.role]
        tested.add(entry.key)
        if entry.module == "platform":
            assert row.role == "平台管理员" and entry.support == "personal"
            assert entry.view in {"platform_users", "platform_workspaces"}
            assert not manual_actions("platform", set(D))
            continue
        if entry.module == "acl":
            # Directory and group aliases in Web have narrower Navigator visibility.
            allowed = grants["工作区管理员"]
        if entry.key == "setBatchReviewersApi":
            allowed = allowed | {D.PROJECTS}
        if entry.key == "createProjectExportTaskApi.migrate":
            allowed = allowed | {D.DATASETS}
        assert D(entry.module) in allowed, entry.key
        assert D(entry.module) in MODULES[entry.view]
        assert get_feature_guide(allowed, "en", entry.feature)
        assert not get_feature_guide(set(), "en", entry.feature)
        if entry.tool:
            assert allowed.intersection(TOOLS[entry.tool].destinations)
            if entry.tool in READS:
                reader = READS[entry.tool]
                assert reader.permitted(allowed) and not reader.permitted(set())
        if entry.support in {"personal", "web", "isolated"}:
            assert entry.key in manual_actions(entry.module, allowed)
            assert entry.key not in manual_actions(entry.module, set())
    assert tested == ENTRIES.keys()
    # No generic module fallback, and no silently orphaned non-Web helpers.
    native = {
        "context": "search_memory forget_memory propose_memory get_page_context resolve_reference",
        "discovery": "get_domain_knowledge get_feature_guide search_capabilities search_features navigate_to",
        "views": "inspect_page_rows get_report_samples compare_selected_runs get_evaluation_context inspect_attempt get_pipeline_snapshot",
        "selectors": "list_dataset_options list_evaluation_options get_dataset_version count_datasets list_my_queues get_runner_version list_runner_versions list_model_versions",
    }
    indirect = [name for names in native.values() for name in names.split()]
    assert len(indirect) == len(set(indirect))
    assert set(TOOLS) - {entry.tool for entry in ENTRIES.values()} == set(indirect)


def test_v1_release_scope() -> None:
    """Changing these counts requires a new review of the published support matrix."""
    from collections import Counter

    from apps.api.services.navigator.web_actions import ENTRIES

    assert Counter((e.access, e.support) for e in ENTRIES.values()) == {
        ("read", "full"): 11,
        ("read", "partial"): 23,
        ("read", "personal"): 9,
        ("read", "web"): 1,
        ("write", "full"): 8,
        ("write", "isolated"): 37,
        ("write", "personal"): 16,
    }
    assert Counter(t.origin for t in TOOLS.values()) == {
        "mcp_shared": 5,
        "navigator_native": 97,
    }
