"""A click can select an offered read or start a form. It cannot authorize a mutation."""

from apps.api.db.base import utcnow
from apps.api.db.models.datasets import DatasetVersion
from apps.api.schemas.navigator import Ask, Evidence, Language, Search
from apps.api.schemas.navigator_views import (
    PageContext,
    Resolution,
    Resolved,
    Shortcut,
    ProjectFocus,
    RegistryFocus,
    CompareFocus,
    DesignerFocus,
    TableFocus,
    ExportsFocus,
    ReportFocus,
    ObjectFocus,
)
from apps.api.services.navigator import (
    business,
    controlled,
    planner,
    tools,
    view_access,
    web_forms,
)
from apps.api.services.navigator.catalog import get_feature_guide
from apps.api.services.navigator.discovery import READS
from apps.api.services.navigator.registry import FORMS, WRITES, TOOLS
from apps.api.enums.navigator import Destination as D
from apps.api.services.navigator.scope import Scope, missing, conflict

LABELS = {
    "page.rows": ("本页列表", "Visible rows", "inspect_page_rows"),
    "compare.pair": (
        "对比所选执行",
        "Compare selected attempts",
        "compare_selected_runs",
    ),
    "report.samples": ("本页预测", "Page predictions", "get_report_samples"),
    "template.saved": ("已保存字段", "Saved fields", "get_template"),
    "form.compatibility": (
        "版本兼容性",
        "Check compatibility",
        "list_evaluation_options",
    ),
    "form.fields": ("必填参数", "Required inputs", "list_evaluation_options"),
    "form.selection": ("已选版本", "Selected versions", "list_evaluation_options"),
    "dataset.summary": ("数据集概况", "Dataset summary", "get_dataset"),
    "dataset.items": ("样本列表", "List samples", "list_dataset_items"),
    "dataset.item": ("样本状态", "Sample status", "get_dataset_item"),
    "dataset.history": ("样本历史", "Sample history", "get_item_lineage"),
    "version.diff": ("版本差异", "Version changes", "get_version_diff"),
    "runner.saved": ("版本与兼容性", "Saved version", "get_runner_version"),
    "tasks.queues": ("我的队列", "My queues", "list_my_queues"),
    "project.steps": ("批次步骤", "Batch steps", "list_batch_steps"),
    "project.assignments": ("步骤分配", "Step assignments", "list_step_assignments"),
    "project.latest": ("最新导出详情", "Latest export", "get_project_export"),
    "run.logs": ("节点日志摘要", "Node log summary", "get_node_log_summary"),
    "run.manifest": (
        "执行清单摘要",
        "Manifest summary",
        "get_pipeline_manifest_summary",
    ),
    "project.exports": ("项目导出记录", "Project exports", "list_project_exports"),
    "exports.records": ("训练导出记录", "Export history", "list_exports"),
    "acl.groups": ("组与项目", "Groups and projects", "list_workspace_groups"),
    "acl.matrix": ("成员统计", "Member counts", "list_workspace_members"),
    "dataset.versions": ("冻结版本列表", "Frozen versions", "list_dataset_versions"),
    "project.overview": ("当前项目进度", "Project progress", "get_project_overview"),
    "project.batches": ("批次进度", "Batch progress", "list_project_batches"),
    "project.details": ("筛选统计", "Filtered totals", "get_project_details"),
    "project.metrics": ("工时与提交", "Work and submissions", "get_project_metrics"),
    "runner.count": ("Runner 数量", "Runner count", "list_runners"),
    "runner.versions": ("已发布版本", "Published versions", "list_runner_versions"),
    "model.count": ("模型数量", "Model count", "list_models"),
    "model.versions": ("模型版本", "Model versions", "list_model_versions"),
    "template.count": ("可见模板", "Visible templates", "list_templates"),
    "template.versions": ("版本历史", "Version history", "get_template"),
    "dataset.count": ("数据集数量", "Dataset count", "count_datasets"),
    "dataset.folders": ("可见目录", "Visible folders", "list_dataset_folders"),
    "jobs.summary": ("作业统计", "Job totals", "list_background_jobs"),
    "jobs.current": ("当前作业", "Current job", "inspect_background_job"),
    "jobs.errors": ("失败作业", "Failed jobs", "inspect_background_job"),
    "projects.list": ("查找项目", "Find projects", "search_projects"),
    "tasks.active": ("我的待办", "My tasks", "list_my_tasks"),
    "tasks.reserved": ("已预留", "Reserved tasks", "list_my_tasks"),
    "version.details": ("版本详情", "Version details", "get_dataset_version"),
    "runs.failed": ("失败任务", "Failed evaluations", "list_workflow_tasks"),
    "run.diagnosis": ("失败原因", "Diagnose failure", "inspect_attempt"),
    "run.metrics": ("指标摘要", "Metric summary", "summarize_report"),
    "run.pipeline": ("节点状态", "Pipeline status", "get_pipeline_snapshot"),
    "run.settings": ("当时配置", "Submitted inputs", "get_evaluation_context"),
}
VIEWS = {
    "template_designer": ("template.saved",),
    "evaluation_form": ("form.compatibility", "form.fields", "form.selection"),
    "projects": ("projects.create", "projects.list"),
    "project": ("project.overview", "project.batches", "projects.newbatch"),
    "details": ("project.overview", "project.details", "project.batches"),
    "metrics": ("project.overview", "project.metrics", "project.batches"),
    "members": ("project.assignments", "acl.groups", "acl.members"),
    "export": ("project.exports", "project.latest", "project.overview"),
    "tasks": ("tasks.active", "tasks.queues", "tasks.reserved"),
    "annotation": ("tasks.resume",),
    "runners": ("runner.count", "runner.versions", "runners.create"),
    "models": ("model.count", "model.versions", "runners.model"),
    "dag": ("runner.versions", "runners.publish"),
    "templates": ("template.count", "templates.create"),
    "template": ("template.versions", "templates.publish", "templates.create"),
    "datasets": ("dataset.count", "datasets.create", "dataset.folders"),
    "folder": ("dataset.count", "datasets.create", "dataset.folders"),
    "dataset": ("dataset.summary", "dataset.items", "datasets.freeze"),
    "exports": ("exports.records", "exports.download", "jobs.summary"),
    "jobs": ("jobs.summary", "jobs.errors"),
    "job": ("jobs.current", "jobs.errors", "jobs.summary"),
    "evaluations": ("evaluations.create", "runs.failed", "evaluations.compare"),
    "runs": ("evaluations.create", "runs.failed", "evaluations.compare"),
    "compare": ("evaluations.compare", "runs.failed"),
    "matrix": ("acl.matrix", "acl.modules", "acl.groups"),
    "acl": ("acl.matrix", "acl.modules"),
    "groups": ("acl.groups", "acl.matrix"),
    "folders": ("dataset.folders", "acl.modules"),
}


def options(scope: Scope, page: PageContext, language: Language) -> list[Shortcut]:
    if not view_access.allowed(scope, page):
        raise missing()
    if page.task_id:
        tools.evaluation_ref(
            scope, page.task_id, page.attempt_id, latest=not page.attempt_id
        )
    focus = page.focus
    view = focus.view if focus else page.page.value
    if isinstance(focus, ProjectFocus) and focus.tab != "overview":
        view = focus.tab
    choices = VIEWS.get(view, VIEWS.get(page.page.value, ()))
    if page.task_id:
        choices = (
            "run.metrics" if view == "outputs" else "run.diagnosis",
            "run.pipeline",
            "run.settings",
        )
        if view == "pipeline" and page.attempt_id:
            choices = ("run.pipeline", "run.logs", "run.manifest")
    elif page.version_id:
        version = scope.db.get(DatasetVersion, page.version_id)
        choices = (
            "version.details",
            "datasets.lineage",
            "evaluations.create"
            if version and version.purpose == "test"
            else "exports.create",
        )
    if (
        isinstance(focus, TableFocus)
        and focus.view == "projects"
        and focus.window.bound
        and focus.window.rows
    ):
        choices = ("projects.create", "projects.list", "page.rows")
    if (
        isinstance(focus, ObjectFocus)
        and focus.view == "template"
        and focus.template_tab == "validate"
    ):
        choices = ("template.versions", "templates.publish")
    if (
        isinstance(focus, (TableFocus, ExportsFocus))
        and focus.window.bound
        and len(choices) < 3
    ):
        choices = (*choices, "page.rows")
    if isinstance(focus, DesignerFocus) and not focus.template_id:
        choices = ()
    if isinstance(focus, CompareFocus) and focus.pair:
        choices = ("compare.pair",)
    if isinstance(focus, ReportFocus) and focus.samples and page.attempt_id:
        choices = ("run.metrics", "report.samples", "run.settings")
    if isinstance(focus, ObjectFocus):
        if focus.view == "dag" and focus.runner_version_id:
            choices = ("runner.saved", "runner.versions", "runners.publish")
        if focus.view == "dataset" and focus.source_item_id:
            choices = (
                "dataset.item",
                "dataset.history",
                "version.diff" if page.version_id else "dataset.summary",
            )
    if scope.settings.isolated_actions and scope.settings.writes_enabled:
        if view == "annotation":
            choices = ("tasks.submit", "tasks.review", "tasks.active")
        elif page.attempt_id and view in ("pipeline", "outputs"):
            candidates = (
                "evaluations.retry",
                "evaluations.cancel",
                "evaluations.trigger",
                "evaluations.rerun",
            )
            available = tuple(
                key
                for key in candidates
                if controlled.options(
                    scope, planner.FEATURES[key], 0, target=page.attempt_id
                )
            )
            choices = (choices[0], *available, *choices[1:])[:3]
    result: list[Shortcut] = []
    for key in choices:
        if key in LABELS:
            zh, en, tool = LABELS[key]
            if tool in READS and not READS[tool].permitted(scope.allowed):
                continue
            if not scope.allowed.intersection(TOOLS[tool].destinations):
                continue
            result.append(
                Shortcut(key=key, label=zh if language == "zh-CN" else en, kind="read")
            )
        else:
            feature = get_feature_guide(scope.allowed, language, key)
            if not feature:
                continue
            prepare = key in planner.FEATURES and (
                planner.FEATURES[key] not in planner.ISOLATED
                or (
                    scope.settings.isolated_actions
                    and web_forms.permitted(scope, planner.FEATURES[key])
                )
            )
            if (
                prepare
                and planner.FEATURES[key] in planner.ISOLATED
                and isinstance(focus, ObjectFocus)
                and focus.view in ("annotation", "template", "dag")
            ):
                target = (
                    focus.runner_version_id
                    if focus.view == "dag"
                    else focus.template_version_id
                    if focus.view == "template"
                    else focus.object_id
                )
                if not target or not controlled.options(
                    scope, planner.FEATURES[key], 0, target=target
                ):
                    continue
            if prepare and not scope.settings.writes_enabled:
                continue
            prefix = "" if prepare else "指南 · " if language == "zh-CN" else "Guide · "
            result.append(
                Shortcut(
                    key=key,
                    label=prefix + feature.title,
                    kind="prepare" if prepare else "guide",
                )
            )
    return result


def resolve(scope: Scope, request: Resolution) -> Resolved:
    if not request.page.revision:
        raise conflict()
    page = request.page
    quick = options(scope, page, request.language)
    result = Resolved(revision=page.revision, quick_actions=quick)
    if page.page in (D.DATASETS, D.EXPORTS) and READS["list_exports"].permitted(
        scope.allowed
    ):
        result.more_actions.append(
            Shortcut(
                key="download.dataset",
                label="导出与下载"
                if request.language == "zh-CN"
                else "Export & download",
                kind="read",
            )
        )
    elif page.page == D.PROJECTS and D.PROJECTS in scope.allowed:
        result.more_actions.append(
            Shortcut(
                key="download.project",
                label="导出与下载"
                if request.language == "zh-CN"
                else "Export & download",
                kind="read",
            )
        )
    elif page.page == D.EVALUATIONS and D.EVALUATIONS in scope.allowed:
        result.more_actions.append(
            Shortcut(
                key="download.report",
                label="下载评估报告"
                if request.language == "zh-CN"
                else "Download report",
                kind="read",
            )
        )
    if not scope.settings.isolated_actions or not scope.settings.writes_enabled:
        return result
    module = page.page
    if isinstance(page.focus, RegistryFocus):
        module = D.RUNNERS
    elif page.focus and page.focus.view == "exports":
        module = D.EXPORTS
    for name, spec in FORMS.items():
        if WRITES[name] != module or any(s.key == spec.feature for s in quick):
            continue
        if module not in scope.allowed or not web_forms.permitted(scope, name):
            continue
        if isinstance(page.focus, RegistryFocus) and (page.focus.view == "models") != (
            spec.target == "model"
        ):
            continue
        guide = get_feature_guide(scope.allowed, request.language, spec.feature)
        if guide:
            result.more_actions.append(
                Shortcut(key=spec.feature, label=guide.title, kind="prepare")
            )
    return result


def selection(scope: Scope, ask: Ask) -> Shortcut:
    page = ask.page
    if not page or not ask.quick:
        raise conflict()
    key = ask.quick.key
    offered = resolve(scope, Resolution(page=page, language=ask.language))
    selected = next(
        (s for s in [*offered.quick_actions, *offered.more_actions] if s.key == key),
        None,
    )
    if not selected or selected.label != ask.text:
        raise conflict()
    return selected


def click(scope: Scope, ask: Ask) -> tools.Result:
    selected = selection(scope, ask)
    if selected.key in ("download.dataset", "download.project", "download.report"):
        feature = {
            "download.dataset": "exports.download",
            "download.project": "projects.export",
            "download.report": "evaluations.report",
        }[selected.key]
        guide = get_feature_guide(scope.allowed, ask.language, feature)
        if not guide:
            raise missing()
        return tools.Result(
            selected.label,
            Evidence(features=[guide], concise=True, requires=[guide.destination]),
            "get_feature_guide",
        )
    if selected.kind == "read":
        return _read(scope, ask, selected.key)
    key = selected.key
    if selected.kind == "prepare":
        return planner.present(scope, ask, planner.search_capabilities(scope, key))
    if selected.kind == "guide":
        guide = get_feature_guide(scope.allowed, ask.language, key)
        if not guide:
            raise missing()
        return tools.guide_reference(guide, ask.language == "zh-CN")
    raise conflict()


def _read(scope: Scope, ask: Ask, key: str) -> tools.Result:
    page = ask.page
    if not page:
        raise conflict()
    zh = ask.language == "zh-CN"
    name = LABELS[key][2]
    if name == "list_workspace_members":
        return business.member_counts(scope, ask)
    if name == "list_evaluation_options":
        return business.evaluation_form(scope, ask, key)
    if name in READS:
        return business.read(scope, ask, name)
    if key == "runs.failed":
        return tools.list_tasks(
            scope,
            zh,
            tools.evaluation_search(
                ask.timezone, utcnow(), failed=True, yesterday=False
            ),
        )
    if page.task_id:
        ref = tools.evaluation_ref(scope, page.task_id, page.attempt_id, latest=False)
        aspect: tools.Aspect = (
            "attempt"
            if key == "run.diagnosis"
            else "pipeline"
            if key == "run.pipeline"
            else "settings"
            if key == "run.settings"
            else "metrics"
        )
        return tools.diagnose(scope, ref, zh, [], aspect=aspect)
    if page.version_id:
        return tools.version_details(scope, page.version_id, zh)
    if key.startswith("jobs."):
        job = (
            page.focus.object_id
            if key == "jobs.current" and isinstance(page.focus, ObjectFocus)
            else None
        )
        query = Search(kind="jobs", job_id=job, failed=key == "jobs.errors")
    elif key.startswith("tasks."):
        query = Search(
            kind="tasks", task_status="reserved" if key == "tasks.reserved" else None
        )
    elif key == "projects.list":
        query = Search(kind="projects")
    else:
        raise conflict()
    return tools.resource_result(scope, query, zh)
