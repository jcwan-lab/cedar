"""Web entry points are discovery metadata. They are never dispatched as client calls."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from apps.api.enums.navigator import Destination as D
from apps.api.schemas.navigator_views import MODULES
from apps.api.services.navigator.catalog import get_feature_guide
from apps.api.services.navigator.registry import TOOLS, ISOLATED, FORMS

type Access = Literal["read", "write"]
type Support = Literal["isolated", "full", "partial", "web", "personal"]


# A view may have multiple entry points. Use the focused object for handoff,
# never the URL from a model response or a previous turn.
FOCUS = {
    "projects.home": "projects",
    "projects.create": "projects",
    "tasks.mine": "task_queues",
    "tasks.claim": "task_queues",
    "tasks.open": "task_queues",
    "tasks.release": "task_queues",
    "templates.home": "templates",
    "templates.create": "template_designer",
    "datasets.home": "dataset_folders",
    "datasets.create": "folder",
    "datasets.folder": "dataset_folders",
    "exports.home": "exports",
    "exports.create": "exports",
    "runners.home": "runners",
    "runners.create": "runners",
    "runners.edit": "runners",
    "runners.derive": "dag",
    "evaluations.create": "evaluation_form",
    "jobs.timeline": "timeline",
    "platform.users": "platform_users",
    "platform.workspaces": "platform_workspaces",
    "projects.batch": "project",
    "projects.configure": "project",
    "projects.step": "project",
    "projects.samples": "project",
    "projects.preannotations": "project",
    "projects.dialogues": "project",
    "projects.assign": "project",
    "projects.cancel": "project",
    "projects.export": "project",
    "projects.migrate": "project",
    "projects.newbatch": "project",
    "projects.edit": "project",
    "projects.progress": "project",
    "tasks.save": "annotation",
    "tasks.skip": "annotation",
    "tasks.review": "annotation",
    "tasks.submit": "annotation",
    "templates.publish": "template",
    "datasets.versions": "dataset",
    "datasets.derive": "dataset",
    "datasets.save": "dataset",
    "datasets.review": "dataset",
    "runners.update": "dag",
    "runners.version": "models",
    "datasets.freeze": "dataset",
    "datasets.lineage": "dataset",
    "evaluations.home": "runs",
    "evaluations.pipeline": "pipeline",
    "evaluations.report": "outputs",
    "evaluations.trigger": "pipeline",
    "evaluations.retry": "pipeline",
    "evaluations.cancel": "pipeline",
    "evaluations.rerun": "outputs",
    "evaluations.compare": "compare",
    "runners.model": "models",
    "runners.publish": "dag",
    "acl.members": "matrix",
    "acl.modules": "matrix",
}
ACTION_VIEWS = {
    "source_download_url": "project",
    "workflow.export.download": "project",
    "setBatchReviewersApi": "project",
    "uploadWorkspaceObjectApi": "project",
    "fetchWorkflowOptionsApi": "project",
    "fetchProjectExportTasksApi": "project",
    "fetchProjectExportTaskDetailApi": "project",
    "fetchTemplate": "template",
    "validateSampleOnServer": "template",
    "createTemplateVersionApi": "template",
    "updateTemplateVersionApi": "template",
    "fetchDataset": "dataset",
    "fetchItemPage": "dataset",
    "fetchDatasetItem": "dataset",
    "updateDatasetApi": "dataset",
    "updateDatasetFolderApi": "folder",
    "moveDatasetFolderApi": "folder",
    "listModels": "models",
    "fetchWorkspaceJobDetailApi": "job",
    "withAttachmentDownload": "job",
    "listWorkspaceGroups": "groups",
    "createWorkspaceGroup": "groups",
    "updateWorkspaceGroup": "groups",
    "addWorkspaceGroupMember": "groups",
    "removeWorkspaceGroupMember": "groups",
    "grantDatasetFolderMember": "folders",
    "revokeDatasetFolderMember": "folders",
}


@dataclass(frozen=True)
class Entry:
    key: str
    feature: str
    access: Access
    support: Support
    tool: str | None = None
    version: int = 1
    view: str = ""
    action_key: str = ""

    @property
    def manual_reason(self) -> str | None:
        if self.support == "personal":
            return "Requires a personal Web session."
        if self.support == "isolated":
            return "Only available in isolated acceptance tests."
        if self.support == "web":
            return "Complete this action in the Web interface."
        if self.support == "partial":
            return "Only a limited summary is available."
        return None

    @property
    def module(self) -> str:
        return self.feature.split(".")[0]


def definitions() -> list[Entry]:
    entries: list[Entry] = []

    def add(feature: str, access: Access, support: Support, items: str) -> None:
        for pair in items.split():
            key, _, tool = pair.partition("=")
            module = feature.partition(".")[0]
            view = ACTION_VIEWS.get(key, FOCUS.get(feature, ""))
            # Tool names and Web deduplication keys are stable across locales.
            action_key = f"{module}.{tool or key}"
            entries.append(
                Entry(
                    key,
                    feature,
                    access,
                    support,
                    tool or None,
                    view=view,
                    action_key=action_key,
                )
            )

    add("projects.home", "read", "full", "fetchWorkspaceProjects=search_projects")
    add(
        "projects.progress",
        "read",
        "full",
        "fetchProjectOverviewApi=get_project_overview",
    )
    add(
        "projects.progress",
        "read",
        "partial",
        "fetchProjectDetailsApi=get_project_details fetchProjectMetricsApi=get_project_metrics",
    )
    add(
        "projects.batch",
        "read",
        "partial",
        "fetchProjectBatches=list_project_batches fetchBatchSteps=list_batch_steps",
    )
    add(
        "projects.home",
        "read",
        "partial",
        "fetchWorkflowOptionsApi=list_step_assignments fetchProjectExportTasksApi=list_project_exports",
    )
    add(
        "projects.home",
        "read",
        "partial",
        "fetchProjectExportTaskDetailApi=get_project_export",
    )
    add(
        "projects.export",
        "read",
        "personal",
        "source_download_url workflow.export.download",
    )
    add("projects.create", "write", "full", "createProjectApi=create_project")
    add("projects.edit", "write", "full", "updateProjectApi=update_project")
    add("projects.newbatch", "write", "full", "createBatchApi=create_batch")
    add(
        "projects.home",
        "write",
        "personal",
        "setBatchReviewersApi uploadWorkspaceObjectApi",
    )
    add(
        "tasks.mine",
        "read",
        "full",
        "fetchMyTaskProjects=search_projects fetchMyClaimedTasks=list_my_tasks",
    )
    add(
        "templates.home",
        "read",
        "partial",
        "fetchWorkspaceTemplates=list_templates fetchTemplate=get_template",
    )
    add("templates.home", "read", "web", "validateSampleOnServer")
    add("datasets.home", "read", "full", "fetchDatasets=search_datasets")
    add("datasets.lineage", "read", "full", "fetchDatasetVersionLineage=trace_version")
    add(
        "datasets.lineage",
        "read",
        "partial",
        "fetchDatasetItemLineage=get_item_lineage fetchDatasetVersionMembers=get_version_diff",
    )
    add("datasets.home", "read", "partial", "fetchDatasetFolders=list_dataset_folders")
    add(
        "datasets.versions",
        "read",
        "partial",
        "fetchDatasetVersions=list_dataset_versions",
    )
    add(
        "datasets.home",
        "read",
        "partial",
        "fetchDataset=get_dataset fetchItemPage=list_dataset_items fetchDatasetItem=get_dataset_item",
    )
    add("datasets.lineage", "read", "personal", "datasets.export.download")
    add("datasets.create", "write", "full", "createDatasetApi=create_dataset")
    add("exports.home", "read", "partial", "fetchExportRecords=list_exports")
    add(
        "runners.home",
        "read",
        "full",
        "listRunners=list_runners listModels=list_models",
    )
    add("runners.create", "write", "full", "createRunnerApi=create_runner")
    add("runners.model", "write", "full", "createModelApi=create_model")
    add("runners.edit", "write", "full", "updateRunnerApi=update_runner")
    add("evaluations.home", "read", "full", "listEvaluationRuns=list_workflow_tasks")
    add("evaluations.compare", "read", "full", "compareEvaluationRunsApi=compare_runs")
    add("evaluations.report", "read", "partial", "getEvaluationReport=summarize_report")
    add(
        "evaluations.pipeline",
        "read",
        "partial",
        "getEvaluationWorkflowYaml=get_pipeline_manifest_summary getEvaluationNodeLogs=get_node_log_summary",
    )
    add(
        "evaluations.report",
        "read",
        "personal",
        "report/export metrics_download_url predictions_download_url",
    )
    add(
        "evaluations.create",
        "write",
        "full",
        "createEvaluationRun=create_evaluation_run",
    )
    add(
        "jobs.timeline", "read", "partial", "fetchWorkspaceJobsApi=list_background_jobs"
    )
    add(
        "jobs.timeline",
        "read",
        "full",
        "fetchWorkspaceJobDetailApi=inspect_background_job",
    )
    add("jobs.timeline", "read", "personal", "withAttachmentDownload")
    add(
        "acl.members",
        "read",
        "partial",
        "listWorkspaceMembers=list_workspace_members listWorkspaceGroups=list_workspace_groups",
    )
    add(
        "acl.members",
        "write",
        "personal",
        "upsertWorkspaceMember removeWorkspaceMember createWorkspaceGroup updateWorkspaceGroup addWorkspaceGroupMember removeWorkspaceGroupMember grantDatasetFolderMember revokeDatasetFolderMember",
    )
    add("acl.modules", "write", "personal", "setWorkspaceMemberModules")
    add("platform.users", "read", "personal", "listPlatformUsers")
    add(
        "platform.users",
        "write",
        "personal",
        "createPlatformUser deactivatePlatformUser activatePlatformUser resetPlatformUserPassword",
    )
    add("platform.workspaces", "read", "personal", "listPlatformWorkspaces")
    add("platform.workspaces", "write", "personal", "createPlatformWorkspace")
    add(
        "templates.publish",
        "write",
        "isolated",
        "publishWorkspaceTemplateVersion=publish_template",
    )
    add(
        "runners.publish", "write", "isolated", "publishRunnerVersionApi=publish_runner"
    )
    add(
        "datasets.freeze",
        "write",
        "isolated",
        "publishDatasetVersionApi=freeze_dataset",
    )
    add("tasks.submit", "write", "isolated", "submitAnnotationApi=submit_annotation")
    add("tasks.review", "write", "isolated", "submitReviewApi=submit_review")
    add(
        "evaluations.trigger",
        "write",
        "isolated",
        "buildEvaluationWsUrl=trigger_evaluation",
    )
    add("evaluations.rerun", "write", "isolated", "rerunEvaluation=rerun_evaluation")
    add("evaluations.cancel", "write", "isolated", "cancelEvaluation=cancel_evaluation")
    add("evaluations.retry", "write", "isolated", "retryEvaluationNodeApi=retry_node")
    for tool, form in FORMS.items():
        add(form.feature, "write", "isolated", f"{form.client}={tool}")
    return entries


def register(entries: list[Entry]) -> MappingProxyType[str, Entry]:
    result: dict[str, Entry] = {}
    actions: set[str] = set()
    for e in entries:
        if (
            not e.action_key
            or e.action_key in actions
            or not e.action_key.startswith(e.module + ".")
            or e.support not in ("partial", "personal", "web", "isolated", "full")
            or e.access not in ("read", "write")
            or not e.key
            or e.key in result
            or e.version < 1
        ):
            raise ValueError("Duplicate or invalid Web entry")
        actions.add(e.action_key)
        if not e.view or e.view != ACTION_VIEWS.get(e.key, FOCUS.get(e.feature)):
            raise ValueError("Missing or inconsistent Web view")
        if e.module != "platform" and e.module not in MODULES.get(e.view, ()):
            raise ValueError("Inconsistent Web view")
        if e.module == "platform":
            if (
                e.feature not in ("platform.users", "platform.workspaces")
                or e.support != "personal"
            ):
                raise ValueError("Platform actions are isolated")
        elif not get_feature_guide({D(e.module)}, "en", e.feature):
            raise ValueError("Missing Web destination")
        if e.support == "partial" and e.access != "read":
            raise ValueError("Partial write is unsafe")
        if e.support in ("partial", "full", "isolated"):
            if (e.tool in ISOLATED) != (e.support == "isolated"):
                raise ValueError("Invalid isolated registration")
            if not e.tool or e.tool not in TOOLS:
                raise ValueError("Missing tool")
            tool = TOOLS[e.tool]
            if (
                D(e.module) not in tool.destinations
                or tool.effect != e.access
                or tool.version != e.version
            ):
                raise ValueError("Inconsistent tool contract")
        elif e.tool:
            raise ValueError("Manual action cannot carry a tool")
        result[e.key] = e
    return MappingProxyType(result)


ENTRIES = register(definitions())
if ACTION_VIEWS.keys() - ENTRIES.keys() or FOCUS.keys() - {
    entry.feature for entry in ENTRIES.values()
}:
    raise ValueError("Orphan Web view binding")


def manual_actions(
    module: str, allowed: set[D], *, isolated: bool = False
) -> list[str]:
    """Only list actions lacking an execution contract in a visible workspace module."""
    if module not in allowed:
        return []
    return sorted(
        e.key
        for e in ENTRIES.values()
        if e.module == module
        and (e.key != "setBatchReviewersApi" or D.ACL in allowed)
        and (not e.tool or (e.support == "isolated" and not isolated))
    )
