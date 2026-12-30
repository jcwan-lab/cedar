"""Workspace reads. Private display strings stay in the local presenter."""

from math import isfinite
from uuid import UUID
from sqlalchemy import func, or_, select

from apps.api.db.display_ids import number_or_name
from apps.api.db.base import utcnow
from apps.api.db.models.datasets import (
    Dataset,
    DatasetFolder,
    DatasetVersion,
    ProjectExportTask,
    ExportRecord,
)
from apps.api.db.models.templates import Batch
from apps.api.db.models.workflow import BatchStep, WorkspaceGroup
from apps.api.db.models.access import User, WorkspaceMember
from apps.api.services.workflow.tasks_view import list_my_task_projects
from apps.api.services.access import list_workspace_members
from apps.api.services.groups import list_workspace_groups, get_eligible_user_ids_for_step
from apps.api.db.models.evaluation import (
    EvaluationPrediction,
    EvaluationTask,
    Model,
    ModelVersion,
)
from apps.api.db.models.runner import WorkflowAttempt
from apps.api.services.evaluation.pipeline import extract_dag_skeleton
from apps.api.db.models.jobs import BackgroundJob
from apps.api.db.models.navigator import MessageRow
from apps.api.db.models.runner import Runner, RunnerVersion
from apps.api.db.models.templates import Project, Template, TemplateVersion
from apps.api.enums.datasets import ExportStatus
from apps.api.enums.navigator import Destination as D
from apps.api.enums.templates import TemplateOwnership
from apps.api.schemas.navigator import Ask, Evidence, Resource
from apps.api.schemas.navigator_views import (
    Counts,
    ObjectFocus,
    ExportsFocus,
    EvaluationFormFocus,
    ProjectFocus,
    TableFocus,
    CompareFocus,
    ReportFocus,
    PipelineFocus,
    DesignerFocus,
    RegistryFocus,
    Window,
)
from apps.api.services.datasets.items import get_item_page, get_item_detail
from packages.contracts.dialogue import validate_dialogue_graph
from apps.api.services.datasets.regression import get_dataset
from apps.api.services.datasets.lineage import (
    list_dataset_version_members_with_diff,
    get_dataset_item_lineage,
)
from apps.api.services.datasets.folders import get_accessible_folder_ids
from apps.api.services.jobs.enqueue import workspace_scope_key
from apps.api.services.navigator import view_access
from apps.api.services.navigator.catalog import get_feature_guide
from apps.api.services.navigator.discovery import READS, PROJECT_READS, PAGE_TOOLS
from apps.api.services.navigator.registry import TOOLS
from apps.api.services.navigator.scope import Scope, missing
from apps.api.services.navigator.tools import Result, visible, evaluation_ref, compare
from apps.api.services.workflow.progress import project_progress
from apps.api.services.workflow.management import (
    get_project_metrics,
    get_project_details,
)


def project_read(
    scope: Scope, ask: Ask, name: str, keyword: str | None, previous: UUID | None = None
) -> Result:
    db, ws, zh = scope.db, scope.workspace_id, ask.language == "zh-CN"
    focus = ask.page.focus if ask.page else None
    current = (
        focus
        if isinstance(focus, ProjectFocus) and not keyword and not previous
        else None
    )
    pid = current.project_id if current else previous
    stmt = select(Project.id, Project.name, Project.display_id).where(Project.workspace_id == ws)
    if keyword:
        stmt = stmt.where(
            number_or_name(keyword, Project.display_id, func.lower(Project.name) == keyword.lower())
        )
    elif pid:
        stmt = stmt.where(Project.id == pid)
    projects = [
        Resource(kind="project", id=k, display_id=display_id, label=n, observed_at=utcnow())
        for k, n, display_id in db.execute(stmt.order_by(Project.name, Project.id).limit(10))
    ]
    ev = Evidence(
        requires=[D.PROJECTS], resources=projects, page=ask.page if current else None
    )
    if not projects:
        return Result(
            "未找到可查看的项目。" if zh else "No accessible project found.",
            ev,
            name,
            False,
        )
    if len(projects) != 1 or not (keyword or pid):
        ev.decision = "AMBIGUOUS"
        ev.pending = name
        return Result(
            "请选择一个项目。" if zh else "Choose a project.", ev, name, False
        )
    item = projects[0]
    if name == "list_step_assignments":
        participants: dict[str, set[UUID]] = {"annotate": set(), "review": set(), "acceptance": set()}
        for step in db.scalars(select(BatchStep).join(Batch).where(
            Batch.workspace_id == ws, Batch.project_id == item.id,
        )):
            participants[step.kind].update(get_eligible_user_ids_for_step(db, ws, step))
        a, r, v = (len(participants[k]) for k in ("annotate", "review", "acceptance"))
        text = (
            f"按步骤类型去重后，标注员 {a} 人，审核员 {r} 人，验收人员 {v} 人。"
            if zh else f"Unique participants by step type · Annotation {a}, review {r}, acceptance {v}."
        )
    elif name == "get_project_export":
        latest = db.scalar(
            select(ProjectExportTask)
            .where(
                ProjectExportTask.workspace_id == ws,
                ProjectExportTask.project_id == item.id,
            )
            .order_by(ProjectExportTask.created_at.desc(), ProjectExportTask.id.desc())
            .limit(1)
        )
        if not latest:
            text = "暂无导出。" if zh else "No exports."
        else:
            text = (
                f"最新导出 · {latest.created_at:%Y-%m-%d %H:%M} UTC · {latest.mode} · {latest.status} · {latest.row_count} 行，附件 {latest.attachment_count} 个。"
                if zh
                else f"Latest export · {latest.created_at:%Y-%m-%d %H:%M} UTC · {latest.mode} · {latest.status} · {latest.row_count} rows, {latest.attachment_count} attachments."
            )
    elif name == "list_project_exports":
        exports = db.scalars(
            select(ProjectExportTask)
            .where(
                ProjectExportTask.workspace_id == ws,
                ProjectExportTask.project_id == item.id,
            )
            .order_by(ProjectExportTask.created_at.desc(), ProjectExportTask.id.desc())
            .limit(10)
        )
        text = "\n".join(
            f"{e.created_at:%Y-%m-%d %H:%M} UTC · {e.mode} · {e.export_format or '—'} · {e.status} · {e.row_count}"
            for e in exports
        ) or ("暂无导出。" if zh else "No exports.")
    elif name == "list_batch_steps":
        steps = (
            select(
                Batch.name, BatchStep.step_order, BatchStep.name, BatchStep.claim_mode
            )
            .join(BatchStep, BatchStep.batch_id == Batch.id)
            .where(Batch.workspace_id == ws, Batch.project_id == item.id)
        )
        if current and current.batch_id:
            steps = steps.where(Batch.id == current.batch_id)
        text = "\n".join(
            f"{batch} · {order}. {step} · {mode}"
            for batch, order, step, mode in db.execute(
                steps.order_by(Batch.created_at, Batch.id, BatchStep.step_order).limit(
                    10
                )
            )
        ) or ("暂无步骤。" if zh else "No steps.")
    elif name == "get_project_metrics":
        m = get_project_metrics(
            db,
            workspace_id=ws,
            project_id=item.id,
            batch_id=current.batch_id if current else None,
            step_id=current.step_id if current else None,
            user_id=current.user_id if current else None,
            search=current.query if current else None,
        )
        text = (
            f"活跃工时 {m.total_active_seconds} 秒，已提交 {m.total_submitted} 次。"
            if zh
            else f"{m.total_active_seconds}s active, {m.total_submitted} submissions."
        )
        text += (
            (
                "\n人员 · 批次 · 步骤 · 活跃秒数 / 提交 / 退回"
                if zh
                else "\nMember · batch · step · active seconds / submitted / returned"
            )
            if m.rows
            else ""
        )
        for row in m.rows[:10]:
            text += f"\n{row.username} · {row.batch_name} · {row.step_name} · {row.active_seconds} / {row.submitted_count} / {row.returned_count}"
        if len(m.rows) > 10:
            text += f"\n10 / {len(m.rows)}"
    elif name == "get_project_details":
        d = get_project_details(
            db,
            workspace_id=ws,
            project_id=item.id,
            search=current.query if current else None,
            batch_id=current.batch_id if current else None,
            step_id=current.step_id if current else None,
            user_id=current.user_id if current else None,
            status=current.status if current else None,
        )
        text = (
            f"符合条件的任务 {len(d.tasks)} 条，样本 {len(d.items)} 条。"
            if zh
            else f"{len(d.tasks)} matching tasks, {len(d.items)} samples."
        )
        if current and current.annotation_id:
            task = next(
                (t for t in d.tasks if t.attempt_id == current.annotation_id), None
            )
            if not task:
                return Result(
                    "当前任务不在筛选结果中。"
                    if zh
                    else "The selected task is outside the filter.",
                    ev,
                    name,
                    False,
                )
            text += f"\n{task.batch_name} · {task.step_name} · #{task.round} · {task.status}"
        elif current and current.source_id:
            sample = next(
                (s for s in d.items if s.source_item_id == current.source_id), None
            )
            if not sample:
                return Result(
                    "当前样本不在筛选结果中。"
                    if zh
                    else "The selected sample is outside the filter.",
                    ev,
                    name,
                    False,
                )
            text += f"\n{sample.batch_name} · {sample.current_status} · " + (
                f"{len(sample.trail)} 个步骤记录"
                if zh
                else f"{len(sample.trail)} step records"
            )
    else:
        o = project_progress(
            db,
            ws,
            item.id,
            batch_id=current.batch_id
            if current and name == "list_project_batches"
            else None,
        )
        if name == "list_project_batches":
            batches = o.batches
            text = (
                (f"共 {o.total_batches} 个批次" if zh else f"{o.total_batches} batches")
                + (
                    ("，显示前 10 个" if zh else ", showing first 10")
                    if o.total_batches > len(batches)
                    else ""
                )
                + "\n"
                + "\n".join(
                    f"{b.batch_name} · {b.accepted_count}/{b.total_items} ({b.completion_rate}%)"
                    for b in batches
                )
            )
        elif not o.total_items:
            text = (
                f"共 {o.total_batches} 个批次，暂无样本。"
                if zh
                else f"{o.total_batches} batches, no samples yet."
            )
        else:
            text = (
                f"已通过 {o.accepted_items}/{o.total_items} 条，完成率 {o.overall_completion_rate}%。共 {o.total_batches} 个批次，进行中 {o.in_progress_items} 次，退回 {o.returned_attempts} 次。"
                if zh
                else f"{o.accepted_items}/{o.total_items} samples accepted ({o.overall_completion_rate}%). {o.total_batches} batches, {o.in_progress_items} active attempts, {o.returned_attempts} returns."
            )
    return Result(
        f"{item.label} · {text}\n{item.observed_at:%Y-%m-%d %H:%M} UTC", ev, name
    )


def graph_summary(graph: object, zh: bool) -> str:
    issues = validate_dialogue_graph(graph)
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    count = len(nodes) if isinstance(nodes, list) else 0
    return (
        f"对话图节点 {count} 个，结构问题 {len(issues)} 项"
        if zh
        else f"Dialogue nodes: {count}, structural issues: {len(issues)}"
    )


def sample_scores(values: object) -> str:
    # A sample can carry arbitrary JSON. Only numeric scores from known fields are displayed.
    if not isinstance(values, dict):
        return ""
    scores: list[str] = []
    for key, value in values.items():
        if (
            not isinstance(key, str)
            or not key.isascii()
            or key.casefold() not in {"wer", "cer", "accuracy"}
        ):
            continue
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and -1e12 <= value <= 1e12
            and isfinite(value)
        ):
            scores.append(f"{key} {value:g}")
    return " · ".join(scores)


def page_read(scope: Scope, ask: Ask, name: str, positions: list[int]) -> Result:
    page = ask.page
    zh = ask.language == "zh-CN"
    f = page.focus if page else None
    if (
        not page
        or not f
        or f.view not in PAGE_TOOLS[name]
        or not view_access.allowed(scope, page)
    ):
        raise missing()
    ev = Evidence(requires=[page.page], page=page)

    def clarify() -> Result:
        ev.decision = "AMBIGUOUS"
        return Result(
            "请核对当前选择或页内位置。"
            if zh
            else "Check your selection or page positions.",
            ev,
            name,
            False,
        )

    if isinstance(f, CompareFocus):
        if not f.pair:
            return clarify()
        for ref in f.pair:
            run = evaluation_ref(scope, ref.task_id, ref.attempt_id, latest=False)
            run.dataset_version_id = run.dataset_version = None
            ev.evaluations.append(run)
        result = compare(scope, ev.evaluations, zh)
        text = result.text
        if f.sample_id:
            p = EvaluationPrediction
            states = dict(
                scope.db.execute(
                    select(p.attempt_id, p.is_empty_prediction).where(
                        p.attempt_id.in_([r.attempt_id for r in f.pair]),
                        p.source_item_id == f.sample_id,
                    )
                ).all()
            )
            text += (
                "\n所选样本，左 / 右：" if zh else "\nSelected sample, left / right: "
            ) + " / ".join(
                ("缺失" if zh else "Missing")
                if states.get(r.attempt_id, True)
                else ("有预测" if zh else "Predicted")
                for r in f.pair
            )
        return Result(text, ev, name, result.available)
    window = (
        f.samples
        if isinstance(f, ReportFocus)
        else f.window
        if isinstance(f, (TableFocus, RegistryFocus, ExportsFocus))
        else None
    )
    if (
        not window
        or not (window.bound or window.rows)
        or any(i > len(window.rows) for i in positions)
    ):
        return clarify()
    indices = positions or list(range(1, min(10, len(window.rows)) + 1))
    keys = [window.rows[i - 1] for i in indices]
    lines = [
        f"第 {window.number} 页，共 {len(window.rows)} 条。"
        if zh
        else f"Page {window.number}, {len(window.rows)} entries."
    ]
    if isinstance(f, ReportFocus):
        if not page.task_id or not page.attempt_id:
            return clarify()
        p = EvaluationPrediction
        rows = scope.db.execute(
            select(p.source_item_id, p.is_empty_prediction, p.sample_metrics).where(
                p.run_id == page.task_id,
                p.attempt_id == page.attempt_id,
                p.source_item_id.in_(keys),
            )
        )
        metrics = {
            source: (empty, scores if isinstance(scores, dict) else {})
            for source, empty, scores in rows
        }
        for i, key in zip(indices, keys, strict=True):
            if key not in metrics:
                raise missing()
            empty, scores = metrics[key]
            n = len(scores)
            state = (
                ("预测为空" if zh else "Empty prediction")
                if empty
                else ("有预测" if zh else "Predicted")
            )
            summary = f"{i}. {state} · " + (f"{n} 个指标" if zh else f"{n} metrics")
            safe_scores = sample_scores(scores) if not empty else ""
            lines.append(summary + (f" · {safe_scores}" if safe_scores else ""))
    elif isinstance(f, ExportsFocus):
        ev.requires = [D.DATASETS, D.EXPORTS]
        records = {
            row_id: (recipe, status)
            for row_id, recipe, status in scope.db.execute(
                select(
                    ExportRecord.id, ExportRecord.recipe_name, ExportRecord.status
                ).where(
                    ExportRecord.workspace_id == scope.workspace_id,
                    ExportRecord.id.in_(keys),
                )
            )
        }
        for i, key in zip(indices, keys, strict=True):
            if key not in records:
                raise missing()
            recipe, status = records[key]
            lines.append(f"{i}. {recipe} · {status}")
    elif isinstance(f, TableFocus) and f.view == "runs":
        for i, key in zip(indices, keys, strict=True):
            ref = evaluation_ref(scope, key, f.attempts[i - 1], latest=False)
            ref.dataset_version_id = ref.dataset_version = None
            ev.evaluations.append(ref)
            lines.append(f"{i}. {ref.model or '—'} · {ref.status}")
        ev.ordered = True
    else:
        model = {
            "matrix": User,
            "groups": WorkspaceGroup,
            "templates": Template,
            "projects": Project,
            "runners": Runner,
            "models": Model,
        }.get(f.view)
        if not model:
            raise missing()
        names = {
            key: (label, number)
            for key, label, number in scope.db.execute(
                select(model.id, User.username if model is User else model.name, model.display_id)
                .where(model.id.in_(keys))
            )
        }
        for i, key in zip(indices, keys, strict=True):
            if key not in names:
                raise missing()
            label, number = names[key]
            lines.append(f"{i}. {label}")
            if f.view == "projects":
                ev.resources.append(
                    Resource(
                        kind="project", id=key, display_id=number, label=label, observed_at=utcnow()
                    )
                )
    return Result("\n".join(lines), ev, name)


def read(
    scope: Scope,
    ask: Ask,
    name: str,
    keyword: str | None = None,
    previous: UUID | None = None,
    *,
    positions: list[int] | None = None,
) -> Result:
    result = (
        page_read(scope, ask, name, positions or [])
        if name in PAGE_TOOLS
        else _read(scope, ask, name, keyword, previous)
    )
    TOOLS[name].validate(scope.allowed, result.evidence)
    return result


def attempt_summary(scope: Scope, ask: Ask, name: str) -> Result:
    page = ask.page
    zh = ask.language == "zh-CN"
    if not page or not page.task_id or not page.attempt_id:
        return Result(
            "请先选择一次评估执行。" if zh else "Select an evaluation attempt first.",
            Evidence(decision="AMBIGUOUS", requires=[D.EVALUATIONS]),
            name,
            False,
        )
    ref = evaluation_ref(scope, page.task_id, page.attempt_id, latest=False)
    ref.dataset_version_id = None
    ref.dataset_version = None
    ev = Evidence(evaluations=[ref], page=page, requires=[D.EVALUATIONS])
    attempt = scope.db.get(WorkflowAttempt, page.attempt_id)
    if (
        not attempt
        or attempt.workspace_id != scope.workspace_id
        or attempt.task_id != page.task_id
    ):
        raise missing()
    if name == "get_node_log_summary":
        nodes = [n for n in attempt.node_diagnostics or [] if isinstance(n, dict)]
        if isinstance(page.focus, PipelineFocus) and page.focus.node:
            nodes = [n for n in nodes if n.get("node") == page.focus.node]
            if not nodes:
                return Result(
                    "所选节点暂无已保存的诊断。"
                    if zh
                    else "No saved diagnostics for this node.",
                    ev,
                    name,
                    False,
                )
        failures = sum(n.get("phase") in ("Failed", "Error") for n in nodes)
        lines = sum(len(n["logs"]) for n in nodes if isinstance(n.get("logs"), list))
        text = (
            f"已保存 {len(nodes)} 个节点的诊断，失败或异常 {failures} 个，留存日志 {lines} 行。实时日志请在节点面板查看。"
            if zh
            else f"Saved diagnostics for {len(nodes)} nodes, {failures} failed or errored, {lines} recorded log lines. See the node panel for live logs."
        )
    else:
        runner = scope.db.scalar(
            select(RunnerVersion)
            .join(EvaluationTask, EvaluationTask.runner_version_id == RunnerVersion.id)
            .where(
                EvaluationTask.id == page.task_id,
                EvaluationTask.workspace_id == scope.workspace_id,
                RunnerVersion.workspace_id == scope.workspace_id,
            )
        )
        if not runner:
            raise missing()
        count = len(extract_dag_skeleton(runner.workflow_template_spec))
        ready = bool(attempt.outputs_manifest_digest)
        text = (
            f"Runner v{runner.version}，DAG 共 {count} 个节点。输出清单摘要{'已记录' if ready else '尚未记录'}。"
            if zh
            else f"Runner v{runner.version}, {count} DAG nodes. Output manifest digest {'recorded' if ready else 'not recorded'}."
        )
    prefix = (
        f"第 {attempt.attempt_number} 次执行"
        if zh
        else f"Attempt {attempt.attempt_number}"
    )
    return Result(f"{prefix} · {text}", ev, name)


def _read(
    scope: Scope,
    ask: Ask,
    name: str,
    keyword: str | None = None,
    previous: UUID | None = None,
) -> Result:
    spec = READS[name]
    page = ask.page
    if (
        not spec.permitted(scope.allowed)
        or page
        and not view_access.allowed(scope, page)
    ):
        raise missing()
    if name in ("get_node_log_summary", "get_pipeline_manifest_summary"):
        return attempt_summary(scope, ask, name)
    if name in PROJECT_READS:
        return project_read(scope, ask, name, keyword, previous)
    db, ws, zh = scope.db, scope.workspace_id, ask.language == "zh-CN"
    f = page.focus if page else None
    key = (
        f.object_id
        if isinstance(f, ObjectFocus)
        else f.template_id
        if isinstance(f, DesignerFocus)
        else None
    )
    module = next(d for d in spec.modules if d in scope.allowed)
    ev = Evidence(requires=[module, *spec.required], page=page)
    labels: list[str] = []
    if name in (
        "get_dataset",
        "list_dataset_items",
        "get_dataset_item",
        "get_item_lineage",
        "get_version_diff",
    ):
        if not isinstance(f, ObjectFocus) or f.view != "dataset" or not page:
            return Result(
                "请先选择数据集。" if zh else "Choose a dataset.",
                Evidence(decision="AMBIGUOUS"),
                name,
                False,
            )
        ds = get_dataset(db, ws, scope.user_id, f.object_id)
        ev.resources = [
            Resource(kind="dataset", id=ds.id, display_id=ds.display_id, label=ds.name, observed_at=utcnow())
        ]
        if name == "get_dataset":
            text = (
                f"{ds.name} · 工作区样本 {ds.member_count} 条 · "
                + ("有草稿" if ds.has_draft else "无草稿")
                if zh
                else f"{ds.name} · {ds.member_count} working samples · "
                + ("Has draft" if ds.has_draft else "No draft")
            )
            if ds.language:
                text += f" · {ds.language}"
        elif name == "list_dataset_items":
            items = get_item_page(db, ws, scope.user_id, ds.id, page.version_id, 10, 0)
            text = f"共 {items.total} 条样本。" if zh else f"{items.total} samples."
            labels = [
                i.stable_sample_key
                + (
                    f" · draft v{i.draft_version}"
                    if i.draft_version and not page.version_id
                    else ""
                )
                for i in items.items
            ]
        elif name == "get_version_diff":
            if not page.version_id:
                return Result(
                    "请先选择冻结版本。" if zh else "Choose a frozen version.",
                    Evidence(decision="AMBIGUOUS"),
                    name,
                    False,
                )
            diff = list_dataset_version_members_with_diff(
                db,
                workspace_id=ws,
                user_id=scope.user_id,
                version_id=page.version_id,
                limit=10,
            )
            counts_diff = diff.counts
            labels = [
                f"{entry.stable_sample_key} · {entry.diff_status}"
                for entry in diff.items
            ]
            text = f"v{diff.version_number} · " + (
                f"新增 {counts_diff.added}，变更 {counts_diff.modified}，未变 {counts_diff.unchanged}。"
                if zh
                else f"{counts_diff.added} added, {counts_diff.modified} modified, {counts_diff.unchanged} unchanged."
            )
        elif not f.source_item_id:
            return Result(
                "请先打开样本。" if zh else "Open a sample.",
                Evidence(decision="AMBIGUOUS"),
                name,
                False,
            )
        elif name == "get_item_lineage":
            history = get_dataset_item_lineage(
                db,
                workspace_id=ws,
                user_id=scope.user_id,
                dataset_id=ds.id,
                source_item_id=f.source_item_id,
            )
            versions = sorted(
                history.memberships, key=lambda v: v.version_number, reverse=True
            )
            if page.version_id:
                frozen = next(
                    (v for v in versions if v.version_id == page.version_id), None
                )
                if not frozen:
                    raise missing()
                versions = [
                    v for v in versions if v.version_number <= frozen.version_number
                ]
            revisions = len({v.accepted_revision_id for v in versions})
            text = (
                f"该样本所在版本 · {revisions} 次采纳修订"
                if zh
                else f"Versions containing this sample · {revisions} accepted revisions"
            )
            labels = [
                f"v{v.version_number} · {v.purpose} · {v.diff_status}"
                for v in versions[:10]
            ]
            if not labels:
                text += " · 暂无记录" if zh else " · No records"
        else:
            item = get_item_detail(
                db,
                ws,
                scope.user_id,
                ds.id,
                f.source_item_id,
                page.version_id,
                include_media_urls=False,
            )
            text = f"{item.stable_sample_key} · {item.status} · " + (
                f"已保存草稿版本 {item.draft_version}"
                if zh
                else f"Saved draft revision {item.draft_version}"
            )
            if item.review:
                text += (
                    (" · 已退回" if zh else " · Returned")
                    if item.review.return_reason
                    else (" · 待审核" if zh else " · Pending review")
                )
                accepted = item.review.accepted_payload
                changed = sum(
                    1
                    for k in accepted.keys() | item.annotation_payload.keys()
                    if k not in accepted
                    or k not in item.annotation_payload
                    or accepted[k] != item.annotation_payload[k]
                )
                text += (
                    f" · {changed} 个顶层字段变化"
                    if zh
                    else f" · {changed} top-level fields changed"
                )
            if "graph" in item.annotation_payload:
                text += " · " + graph_summary(item.annotation_payload["graph"], zh)
        return Result(text + ("\n" + "\n".join(labels) if labels else ""), ev, name)
    if name == "get_runner_version":
        if not isinstance(f, ObjectFocus) or f.view != "dag" or not f.runner_version_id:
            return Result(
                "请先打开已保存的 DAG 版本。" if zh else "Open a saved DAG version.",
                Evidence(decision="AMBIGUOUS"),
                name,
                False,
            )
        version = db.get(RunnerVersion, f.runner_version_id)
        if not version:
            raise missing()
        template = db.get(Template, version.template_id)
        if not template or (
            template.workspace_id != ws
            and template.ownership != TemplateOwnership.SYSTEM
        ):
            raise missing()
        supported = ", ".join(str(v) for v in version.compatible_template_versions) or (
            "全部" if zh else "all"
        )
        text = (
            f"已保存版本 v{version.version} · {version.status} · 兼容模板 {template.name} · {supported}"
            if zh
            else f"Saved v{version.version} · {version.status} · Compatible template {template.name} · {supported}"
        )
        return Result(text, ev, name)
    if name == "list_my_queues":
        queues = list_my_task_projects(db, workspace_id=ws, user_id=scope.user_id)
        text = "我的队列 · 待处理 / 进行中" if zh else "My queues · Ready / in progress"
        for project in queues:
            if len(labels) >= 10:
                break
            ev.resources.append(
                Resource(
                    kind="project" if D.ACL in scope.allowed else "assignment",
                    id=project.project_id,
                    display_id=project.display_id,
                    label=project.project_name,
                    observed_at=utcnow(),
                )
            )
            labels.extend(
                [
                    f"{project.project_name} · {batch.name} · {step.name} · {step.ready_count} / {step.in_progress_count}"
                    for batch in project.batches
                    for step in batch.steps
                ][: 10 - len(labels)]
            )
            if len(ev.resources) >= 10:
                break
    elif name == "list_workspace_members":
        members = list_workspace_members(db, ws)
        admins = sum(m.is_workspace_admin for m in members)
        text = (
            f"成员 {len(members)} 人，其中管理员 {admins} 人。"
            if zh
            else f"{len(members)} workspace members including {admins} administrators."
        )
        labels = [f"{m.username} · " + ", ".join(m.modules) for m in members[:10]]
    elif name == "list_workspace_groups":
        groups = list_workspace_groups(db, ws)
        text = (
            f"{len(groups)} 个组 · 成员数 / 绑定项目数"
            if zh
            else f"{len(groups)} groups · Members / linked projects"
        )
        labels = [
            f"{g.name} · {len(g.member_user_ids)} / {len(g.bound_project_ids)}"
            for g in groups[:10]
        ]
    elif name == "list_exports":
        folders = get_accessible_folder_ids(db, ws, scope.user_id)
        if isinstance(f, ExportsFocus) and f.folder_id:
            folders = {f.folder_id} & set(folders)
        records_export = db.execute(
            select(
                Dataset.folder_id,
                Dataset.name,
                DatasetVersion.version_number,
                ExportRecord.status,
                ExportRecord.export_format,
                ExportRecord.recipe_name,
                ExportRecord.include_attachments,
                ExportRecord.attachment_count,
                func.length(ExportRecord.artifact_storage_key) > 0,
            )
            .select_from(ExportRecord)
            .join(DatasetVersion, DatasetVersion.id == ExportRecord.dataset_version_id)
            .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
            .where(
                ExportRecord.workspace_id == ws,
                DatasetVersion.workspace_id == ws,
                Dataset.workspace_id == ws,
                Dataset.folder_id.in_(folders),
            )
            .order_by(ExportRecord.created_at.desc(), ExportRecord.id)
            .limit(10)
        )
        guide = get_feature_guide(scope.allowed, ask.language, "exports.home")
        if guide:
            ev.features = [guide]
        text = "最近的训练导出" if zh else "Recent training exports"
        for (
            folder,
            label,
            number,
            state,
            fmt,
            recipe,
            attachments,
            count,
            has_artifact,
        ) in records_export:
            if folder not in ev.folder_ids:
                ev.folder_ids.append(folder)
            details = (
                (f"附件 {count} 个" if zh else f"{count} attachments")
                if attachments
                else ("不含附件" if zh else "No attachments")
            )
            if state == ExportStatus.READY and has_artifact:
                action = (
                    "到训练导出页下载"
                    if zh
                    else "Download on the training exports page"
                )
            elif state == ExportStatus.FAILED:
                action = "导出失败，查看作业" if zh else "Export failed. Check the job."
            else:
                action = "文件尚未就绪" if zh else "File not ready"
            labels.append(
                f"{label} · v{number} · {recipe} · {fmt} · {state} · {details} · {action}"
            )
    elif name == "list_dataset_versions":
        if not f or f.view != "dataset":
            return Result(
                "请先选择数据集。" if zh else "Choose a dataset.",
                Evidence(decision="AMBIGUOUS"),
                name,
                False,
            )
        text = "冻结版本" if zh else "Frozen versions"
        labels = [
            f"v{v} · {purpose} · {date:%Y-%m-%d}"
            for v, purpose, date in db.execute(
                select(
                    DatasetVersion.version_number,
                    DatasetVersion.purpose,
                    DatasetVersion.created_at,
                )
                .where(
                    DatasetVersion.dataset_id == key, DatasetVersion.workspace_id == ws
                )
                .order_by(DatasetVersion.version_number.desc())
                .limit(10)
            )
        ]
    elif name in ("list_runners", "list_models"):
        runners = name == "list_runners"
        model = Runner if runners else Model
        window = (
            f.window
            if isinstance(f, RegistryFocus)
            and f.view == ("runners" if runners else "models")
            else Window()
        )
        q = window.query.strip().lower()
        records = view_access.registry_rows(ws, model, "")
        filtered = view_access.registry_rows(ws, model, q)
        total = db.scalar(select(func.count()).select_from(records.subquery())) or 0
        hits = (
            db.scalar(select(func.count()).select_from(filtered.subquery())) or 0
            if q
            else total
        )
        rows = db.execute(
            filtered.order_by(model.created_at, model.id)
            .offset((window.number - 1) * window.size)
            .limit(window.size)
        ).all()
        counts = Counts(total=total, filtered_total=hits, page_count=len(rows))
        ev.counts = counts
        title = "Runner" if runners else ("模型" if zh else "model")
        text = (
            f"当前工作区共有 {counts.total} 个{title}。"
            if zh
            else f"{title} count in this workspace: {counts.total}."
        )
        if q or len(rows) != total:
            text += (
                f" 筛选命中 {hits} 个，本页 {len(rows)} 个。"
                if zh
                else f" {hits} matching, {len(rows)} on this page."
            )
        labels = [r.name for r in rows[:10]]
    elif name == "list_runner_versions":
        stmt = (
            select(Runner.name, RunnerVersion.version)
            .join(RunnerVersion, RunnerVersion.runner_id == Runner.id)
            .where(
                Runner.workspace_id == ws,
                RunnerVersion.workspace_id == ws,
                RunnerVersion.status == "published",
            )
        )
        if f and f.view == "dag":
            stmt = stmt.where(Runner.id == key)
        labels = [
            f"{r} · v{v}"
            for r, v in db.execute(
                stmt.order_by(Runner.name, RunnerVersion.version.desc()).limit(10)
            )
        ]
        text = "已发布的 Runner 版本" if zh else "Published runner versions"
    elif name == "list_model_versions":
        labels = [
            f"{n} · {v} ({src})"
            for n, v, src in db.execute(
                select(Model.name, ModelVersion.version_label, ModelVersion.source_type)
                .join(ModelVersion, ModelVersion.model_id == Model.id)
                .where(Model.workspace_id == ws, ModelVersion.workspace_id == ws)
                .order_by(Model.name, ModelVersion.id)
                .limit(10)
            )
        ]
        text = "模型版本" if zh else "Model versions"
    elif name == "list_background_jobs":
        labels = [
            f"{status} · {count}"
            for status, count in db.execute(
                select(BackgroundJob.status, func.count())
                .where(BackgroundJob.scope_key == workspace_scope_key(ws))
                .group_by(BackgroundJob.status)
            )
        ]
        text = "作业统计" if zh else "Background jobs"
    elif name == "list_templates":
        templates = list(
            db.scalars(
                select(Template.name)
                .where(
                    or_(
                        Template.workspace_id == ws,
                        Template.ownership == TemplateOwnership.SYSTEM,
                    )
                )
                .order_by(Template.name)
            )
        )
        text = (
            f"可见模板 {len(templates)} 个。"
            if zh
            else f"{len(templates)} visible templates."
        )
        labels = templates[:10]
    elif name == "get_template":
        if not f or f.view not in ("template", "template_designer") or not key:
            return Result(
                "请先选择模板。" if zh else "Choose a template.",
                Evidence(decision="AMBIGUOUS"),
                name,
                False,
            )
        labels = [
            f"v{v} · {s}"
            for v, s in db.execute(
                select(TemplateVersion.version, TemplateVersion.status)
                .where(TemplateVersion.template_id == key)
                .order_by(TemplateVersion.version.desc())
                .limit(10)
            )
        ]
        selected = (
            f.template_version_id
            if isinstance(f, ObjectFocus)
            else f.version_id
            if isinstance(f, DesignerFocus)
            else None
        )
        tpl = db.get(Template, key)
        if not tpl:
            raise missing()
        text = (
            "模板版本" if zh else "Template versions"
        ) + f" · {tpl.name} · {tpl.ownership}"
        if selected:
            saved = db.get(TemplateVersion, selected)
            if not saved or saved.template_id != key:
                raise missing()
            input_fields = saved.input_schema.get("properties")
            annotation_fields = saved.annotation_schema.get("properties")
            required_fields = saved.annotation_schema.get("required")
            inputs = len(input_fields) if isinstance(input_fields, dict) else 0
            answers = (
                len(annotation_fields) if isinstance(annotation_fields, dict) else 0
            )
            required = len(required_fields) if isinstance(required_fields, list) else 0
            text += f" · v{saved.version} · {saved.renderer_key} · " + (
                f"已保存输入 {inputs} 项，标注 {answers} 项，必填 {required} 项"
                if zh
                else f"Saved inputs: {inputs}, annotation fields: {answers}, required: {required}"
            )
        if isinstance(f, DesignerFocus):
            text += "。未读取未保存的编辑。" if zh else ". Unsaved edits are excluded."
    elif name in ("count_datasets", "list_dataset_folders"):
        folders = get_accessible_folder_ids(db, ws, scope.user_id)
        ev.folder_ids = (
            list(folders)
            if name == "list_dataset_folders" or not f or f.view != "folder"
            else [f.object_id]
        )
        if name == "list_dataset_folders":
            labels = list(
                db.scalars(
                    select(DatasetFolder.name)
                    .where(
                        DatasetFolder.workspace_id == ws, DatasetFolder.id.in_(folders)
                    )
                    .order_by(DatasetFolder.name)
                    .limit(10)
                )
            )
            text = "可见目录" if zh else "Visible folders"
        else:
            stmt_ds = select(func.count(Dataset.id)).where(
                Dataset.workspace_id == ws, Dataset.folder_id.in_(folders)
            )
            if f and f.view == "folder":
                stmt_ds = stmt_ds.where(Dataset.folder_id == key)
            count = db.scalar(stmt_ds)
            text = (
                f"共有 {count} 个可见数据集。"
                if zh
                else "1 visible dataset." if count == 1 else f"{count} visible datasets."
            )
    else:
        raise missing()
    if not labels and name not in (
        "count_datasets",
        "list_runners",
        "list_models",
        "list_templates",
    ):
        text += " · 暂无记录" if zh else " · No records"
    return Result(text + ("\n" + "\n".join(labels) if labels else ""), ev, name)


def last_projects(scope: Scope, cid: UUID) -> list[Resource]:
    if D.PROJECTS not in scope.allowed:
        return []
    raw = scope.db.scalar(
        select(MessageRow.evidence)
        .where(
            MessageRow.conversation_id == cid,
            MessageRow.role == "assistant",
            MessageRow.evidence["resources"][0]["kind"].as_string() == "project",
        )
        .order_by(MessageRow.sequence.desc())
        .limit(1)
    )
    old = Evidence.model_validate(raw or {})
    if not visible(scope, old) or not all(r.kind == "project" for r in old.resources):
        return []
    return old.resources


def evaluation_form(scope: Scope, ask: Ask, key: str) -> Result:
    """Check published selections without submitting or reading unsaved parameters."""
    from apps.api.core.errors import CedarError
    from apps.api.enums.evaluation import EvaluationErrorCode
    from apps.api.services.evaluation.runs import validate_evaluation_target

    page = ask.page
    if (
        not page
        or not isinstance(page.focus, EvaluationFormFocus)
        or not view_access.allowed(scope, page)
    ):
        raise missing()
    f = page.focus
    zh = ask.language == "zh-CN"
    ev = Evidence(page=page, requires=[D.EVALUATIONS])

    def reply(value: str) -> Result:
        return Result(value, ev, "list_evaluation_options")

    if key == "form.fields":
        if not f.runner_version_id:
            return reply(
                "请先选择 Runner 版本。" if zh else "Select a Runner version first."
            )
        runner = scope.db.get(RunnerVersion, f.runner_version_id)
        if not runner:
            raise missing()
        required = (runner.input_schema or {}).get("required", [])
        fields = (
            [s for s in required if isinstance(s, str)]
            if isinstance(required, list)
            else []
        )
        names = ", ".join(fields[:10])
        return reply(
            (
                f"Runner 必填参数共 {len(fields)} 项。未读取表单值。"
                if zh
                else f"{len(fields)} required Runner parameters. Form values were not read."
            )
            + " "
            + names
        )
    if not f.dataset_version_id or not f.runner_version_id or not f.model_version_id:
        missing_names = [
            name
            for value, name in [
                (f.dataset_version_id, "测试集" if zh else "test dataset"),
                (f.runner_version_id, "Runner"),
                (f.model_version_id, "模型" if zh else "model"),
            ]
            if not value
        ]
        return reply(
            ("请先选择以下版本。" if zh else "Select these versions first. ")
            + ", ".join(missing_names)
        )
    if key == "form.selection":
        model = scope.db.get(ModelVersion, f.model_version_id)
        rv = scope.db.get(RunnerVersion, f.runner_version_id)
        ds = scope.db.get(DatasetVersion, f.dataset_version_id)
        if not ds or not model or not rv:
            raise missing()
        return reply(
            (
                f"测试集 v{ds.version_number} · Runner v{rv.version} · 模型 {model.version_label}"
                if zh
                else f"Test dataset v{ds.version_number} · Runner v{rv.version} · Model {model.version_label}"
            )
        )
    try:
        validate_evaluation_target(
            scope.db,
            workspace_id=scope.workspace_id,
            actor_user_id=scope.user_id,
            dataset_version_id=f.dataset_version_id,
            runner_version_id=f.runner_version_id,
            model_version_id=f.model_version_id,
            inputs={},
        )
    except CedarError as exc:
        if exc.code in (
            EvaluationErrorCode.MODEL_VERSION_INVALID.value,
            EvaluationErrorCode.TEMPLATE_INCOMPATIBLE.value,
        ):
            return reply(
                "所选版本不兼容。请核对 Runner 绑定的模型和模板版本。"
                if zh
                else "Versions are incompatible. Check the Runner model and template constraints."
            )
        if exc.code != EvaluationErrorCode.INVALID_INPUTS.value:
            raise missing() from exc
    return reply(
        "所选版本兼容。未检查表单值，未创建任务。"
        if zh
        else "Versions are compatible. Form values were not checked. No evaluation was created."
    )


def member_counts(scope: Scope, ask: Ask) -> Result:
    """Count the same workspace memberships as the ACL matrix without loading identities."""
    name = "list_workspace_members"
    if not READS[name].permitted(scope.allowed) or (
        ask.page and not view_access.allowed(scope, ask.page)
    ):
        raise missing()
    evidence = Evidence(requires=[D.ACL], page=ask.page)
    TOOLS[name].validate(scope.allowed, evidence)
    total, admins = scope.db.execute(
        select(
            func.count(WorkspaceMember.id),
            func.count(WorkspaceMember.id).filter(WorkspaceMember.is_workspace_admin),
        ).where(WorkspaceMember.workspace_id == scope.workspace_id)
    ).one()
    text = (
        f"当前工作区共有 {total} 名成员，其中管理员 {admins} 人。"
        if ask.language == "zh-CN"
        else f"{total} workspace members including {admins} administrators."
    )
    return Result(text, evidence, name)
