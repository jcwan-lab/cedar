"""Local, read-only routing. A stored list retains its original order and attempt IDs."""

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select

from apps.api.core.errors import CedarError
from apps.api.db.base import utcnow
from apps.api.db.models.datasets import Dataset, DatasetVersion
from apps.api.db.models.evaluation import EvaluationTask
from apps.api.db.models.navigator import ConversationRow, MessageRow
from apps.api.db.models.runner import WorkflowAttempt
from apps.api.db.models.templates import Project
from apps.api.enums.navigator import Destination, Preference
from apps.api.enums.runner import WorkflowTaskStatus, WorkflowTaskType
from apps.api.schemas.agent_tools import (
    CompareRunsInput,
    InspectAttemptInput,
    ListWorkflowTasksInput,
    TraceVersionInput,
)
from apps.api.schemas.navigator import (
    Ask,
    EvaluationRef,
    Evidence,
    Language,
    Memory,
    PublicInputs,
    Resource,
    Search,
)
from apps.api.services.agent_tools.discovery import trace_version
from apps.api.services.agent_tools.inspect_attempt import inspect_attempt
from apps.api.services.agent_tools.list_workflow_tasks import list_workflow_tasks
from apps.api.services.agent_tools.reports import compare_runs, summarize_report
from apps.api.services.datasets.folders import get_accessible_folder_ids
from apps.api.services.evaluation.pipeline import build_pipeline_snapshot
from apps.api.services.evaluation.reports import load_authorized_run, select_attempt
from apps.api.services.navigator import resources
from apps.api.services.navigator.catalog import get_feature_guide, search_features
from apps.api.services.navigator.context import LocalHistory
from apps.api.services.navigator.registry import TOOLS
from apps.api.services.navigator.scope import Scope, missing


@dataclass(frozen=True)
class Result:
    text: str
    evidence: Evidence
    tool: str
    available: bool = True


@dataclass(frozen=True)
class AccessIndex:
    """Rebuild for each read. Never trust the visibility recorded at write time."""

    versions: dict[UUID, UUID]
    attempts: dict[UUID, UUID]

    def allows(self, scope: Scope, evidence: Evidence) -> bool:
        if (
            evidence.page
            and evidence.page.version_id
            and not resources.version_visible(scope, evidence.page.version_id)
        ):
            return False
        if not scope.allowed.issuperset(evidence.requires) or not resources.authorized(
            scope, evidence.resources
        ):
            return False
        if any(
            get_feature_guide(
                scope.allowed, "zh-CN" if "/zh-CN#" in card.source else "en", card.id
            )
            != card
            for card in evidence.features
        ):
            return False
        for ref in evidence.evaluations:
            if ref.task_id not in self.versions:
                return False
            if ref.attempt_id and self.attempts.get(ref.attempt_id) != ref.task_id:
                return False
            if ref.dataset_version_id and (
                Destination.DATASETS not in scope.allowed
                or self.versions[ref.task_id] != ref.dataset_version_id
            ):
                return False
        return True


def access_index(scope: Scope, items: Sequence[Evidence]) -> AccessIndex:
    tasks = {ref.task_id for item in items for ref in item.evaluations}
    if not tasks or Destination.EVALUATIONS not in scope.allowed:
        return AccessIndex({}, {})
    ws = scope.workspace_id
    folders = get_accessible_folder_ids(scope.db, ws, scope.user_id)
    visible_tasks = scope.db.execute(
        select(EvaluationTask.id, DatasetVersion.id)
        .select_from(EvaluationTask)
        .join(DatasetVersion, DatasetVersion.id == EvaluationTask.dataset_version_id)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .where(
            EvaluationTask.workspace_id == ws,
            DatasetVersion.workspace_id == ws,
            Dataset.workspace_id == ws,
            EvaluationTask.id.in_(tasks),
            Dataset.folder_id.in_(folders),
        )
    )
    versions = {task_id: version_id for task_id, version_id in visible_tasks}
    attempts = {
        ref.attempt_id for item in items for ref in item.evaluations if ref.attempt_id
    }
    rows = scope.db.execute(
        select(WorkflowAttempt.id, WorkflowAttempt.task_id).where(
            WorkflowAttempt.workspace_id == ws,
            WorkflowAttempt.task_id.in_(versions.keys()),
            WorkflowAttempt.id.in_(attempts),
        )
    )
    return AccessIndex(versions, {attempt_id: task_id for attempt_id, task_id in rows})


def visible(scope: Scope, evidence: Evidence) -> bool:
    return access_index(scope, [evidence]).allows(scope, evidence)


def public_inputs(data: object) -> PublicInputs | None:
    if not isinstance(data, dict):
        return None
    values = {
        key: value
        for key, value in data.items()
        if key in PublicInputs.model_fields
        and type(value) is int
        and 1 <= value <= 65536
    }
    return PublicInputs.model_validate(values) if values else None


def evaluation_ref(
    scope: Scope, task_id: UUID, attempt_id: UUID | None, *, latest: bool
) -> EvaluationRef:
    if Destination.EVALUATIONS not in scope.allowed:
        raise missing()
    try:
        run = load_authorized_run(
            scope.db,
            workspace_id=scope.workspace_id,
            user_id=scope.user_id,
            run_id=task_id,
        )
        if latest:
            attempt_id = run.latest_attempt_id
        attempt = select_attempt(scope.db, run, attempt_id) if attempt_id else None
    except CedarError as exc:
        raise missing() from exc
    version = (
        scope.db.get(DatasetVersion, run.dataset_version_id)
        if Destination.DATASETS in scope.allowed
        else None
    )
    model = run.request_snapshot.get("model_name")
    return EvaluationRef(
        task_id=task_id,
        submitted=public_inputs(run.request_snapshot.get("inputs")),
        observed=public_inputs(run.inputs),
        inputs_observed_at=utcnow(),
        attempt_id=attempt_id,
        attempt_number=attempt.attempt_number if attempt else None,
        status=attempt.status if attempt else run.status,
        runner=str(run.request_snapshot["runner_name"])[:128]
        if isinstance(run.request_snapshot.get("runner_name"), str)
        else None,
        model=model[:128] if isinstance(model, str) else None,
        dataset_version_id=version.id if version else None,
        dataset_version=version.version_number if version else None,
        observed_at=utcnow(),
    )


def evaluation_search(
    timezone: str, now: datetime, *, yesterday: bool, failed: bool
) -> Search:
    zone = ZoneInfo(timezone)
    today = datetime.combine(now.astimezone(zone).date(), time.min, tzinfo=zone)
    return Search(
        kind="evaluations",
        timezone=timezone,
        start=today - timedelta(days=1) if yesterday else None,
        end=today if yesterday else None,
        failed=failed,
    )


def list_tasks(scope: Scope, zh: bool, filters: Search) -> Result:
    failed = filters.failed
    response = list_workflow_tasks(
        scope.db,
        user_id=scope.user_id,
        request=ListWorkflowTasksInput(
            workspace_id=scope.workspace_id,
            type=WorkflowTaskType.EVALUATION,
            status=WorkflowTaskStatus.FAILED if failed else None,
            created_from=filters.start,
            created_before=filters.end,
            offset=filters.offset,
            query=filters.keyword or None,
            limit=10,
        ),
    )
    refs = [
        evaluation_ref(scope, item.task_id, item.latest_attempt_id, latest=False)
        for item in response.items
    ]
    period = (
        f"{filters.start.astimezone(ZoneInfo(filters.timezone)).date()} ({filters.timezone}) "
        if filters.start
        else ""
    )
    status = ("当前失败的" if zh else "currently failed ") if failed else ""
    label = (
        f"{period}{status}评估，按创建时间倒序"
        if zh
        else f"{period}{status}evaluations, newest first"
    )
    if not refs:
        label = (
            f"未找到{period}{status}评估。"
            if zh
            else f"No matching {period}{status}evaluations."
        )
    if response.next_offset is not None:
        label += "（还有更多）" if zh else " (more available)"
    return Result(
        label,
        Evidence(
            evaluations=refs,
            ordered=True,
            search=filters,
            more=response.next_offset is not None,
            requires=[Destination.EVALUATIONS],
        ),
        "list_workflow_tasks",
    )


def previous(
    scope: Scope, conversation_id: UUID, *, ordered: bool
) -> list[EvaluationRef]:
    query = select(MessageRow.evidence).where(
        MessageRow.conversation_id == conversation_id,
        MessageRow.role == "assistant",
    )
    if ordered:
        thread = scope.db.get(ConversationRow, conversation_id)
        if not thread or thread.member_id != scope.member_id:
            raise missing()
        history = (
            LocalHistory.model_validate(thread.context)
            if thread.context
            else LocalHistory()
        )
        last = next(
            (
                seg.last_list_sequence
                for seg in reversed(history.segments)
                if seg.last_list_sequence
            ),
            None,
        )
        query = query.where(
            MessageRow.evidence["ordered"].as_boolean().is_(True),
            (MessageRow.sequence > thread.cursor) | (MessageRow.sequence == last),
        )
    raw = scope.db.scalar(query.order_by(MessageRow.sequence.desc()).limit(1))
    if not raw:
        return []
    evidence = Evidence.model_validate(raw)
    return evidence.evaluations if visible(scope, evidence) else []


type Aspect = Literal[
    "settings", "model", "dataset", "lineage", "pipeline", "metrics", "attempt"
]


def offline_diagnosis(
    scope: Scope, ref: EvaluationRef, question: str, zh: bool, preferences: list[Memory]
) -> Result:
    """Only offline requests infer an aspect from words."""
    aspect: Aspect
    if re.search("配置|参数|inputs|settings|configuration|runner", question):
        aspect = "settings"
    elif re.search(
        "什么模型|哪个模型|模型名|用的模型|which model|what model", question
    ):
        aspect = "model"
    elif re.search("数据集|哪版数据|dataset|which version|血缘|lineage", question):
        aspect = "lineage" if re.search("血缘|lineage", question) else "dataset"
    elif re.search("流水线|节点状态|pipeline|node status", question):
        aspect = "pipeline"
    elif re.search(
        "指标|得分|结果怎么样|wer|cer|accuracy|metrics|scores?", question
    ) and not re.search("为什么|why|missing|失败", question):
        aspect = "metrics"
    else:
        aspect = "attempt"
    metric = re.search(r"(?<![a-z])(wer|cer|accuracy)(?![a-z])", question)
    return diagnose(
        scope,
        ref,
        zh,
        preferences,
        aspect=aspect,
        metric_keys=(metric[1],) if metric else (),
        refresh=bool(re.search("当前|现在|current|now", question)),
    )


def diagnose(
    scope: Scope,
    ref: EvaluationRef,
    zh: bool,
    preferences: list[Memory],
    *,
    aspect: Aspect,
    metric_keys: Sequence[str] = (),
    refresh: bool = True,
) -> Result:
    evidence = Evidence(evaluations=[ref])
    if aspect == "settings":
        if refresh:
            ref = evaluation_ref(scope, ref.task_id, ref.attempt_id, latest=False)
            evidence.evaluations = [ref]

        def describe(inputs: PublicInputs | None) -> str:
            if not inputs:
                return "无可用记录" if zh else "not recorded"
            return ", ".join(
                f"{key}={value}"
                for key, value in inputs.model_dump(exclude_none=True).items()
            )

        stamp = ref.inputs_observed_at.isoformat() if ref.inputs_observed_at else "—"
        answer = (
            f"创建时的 Runner · {ref.runner or '—'}。提交参数 · {describe(ref.submitted)}。"
            f"任务输入观测（{stamp}）· {describe(ref.observed)}。无法据此推断未记录的重试参数。"
            if zh
            else f"Runner at creation · {ref.runner or '—'}. Submitted · {describe(ref.submitted)}. "
            f"Task inputs observed at {stamp} · {describe(ref.observed)}. Unrecorded retry inputs are unknown."
        )
        return Result(
            answer,
            evidence,
            "get_evaluation_context",
            available=bool(ref.submitted or ref.observed),
        )
    if aspect == "model":
        if ref.model:
            answer = (
                f"创建任务时记录的模型是 {ref.model}。"
                if zh
                else f"The model recorded at creation was {ref.model}."
            )
        else:
            answer = (
                "创建快照中没有模型名称。"
                if zh
                else "No model name in the creation snapshot."
            )
        return Result(
            answer, evidence, "get_evaluation_context", available=bool(ref.model)
        )
    if aspect in ("dataset", "lineage"):
        if ref.dataset_version_id and Destination.DATASETS in scope.allowed:
            version = trace_version(
                scope.db,
                user_id=scope.user_id,
                request=TraceVersionInput(
                    workspace_id=scope.workspace_id, version_id=ref.dataset_version_id
                ),
            )
            answer = (
                f"任务使用 {version.dataset_name} 的冻结版本 v{version.version_number}（{version.purpose}），共 {version.member_count} 条样本。"
                if zh
                else f"The task uses {version.dataset_name} v{version.version_number} ({version.purpose}) with {version.member_count} samples."
            )
            if aspect == "lineage":
                if version.parent_version_id:
                    parent = scope.db.get(DatasetVersion, version.parent_version_id)
                    if parent:
                        answer += (
                            f" 父版本为 v{parent.version_number}。"
                            if zh
                            else f" Parent version v{parent.version_number}."
                        )
                else:
                    answer += (
                        " 未记录父版本。" if zh else " No parent version recorded."
                    )
                if version.sources and Destination.PROJECTS in scope.allowed:
                    projects = scope.db.execute(
                        select(Project.id, Project.name)
                        .where(
                            Project.workspace_id == scope.workspace_id,
                            Project.id.in_(
                                {source.project_id for source in version.sources}
                            ),
                        )
                        .order_by(Project.id)
                        .limit(9)
                    )
                    evidence.resources = [
                        Resource(
                            kind="project", id=pid, label=name, observed_at=utcnow()
                        )
                        for pid, name in projects
                    ]
                    evidence.requires.append(Destination.PROJECTS)
                    answer += (
                        " 以下为可见来源项目示例。"
                        if zh
                        else " Visible source projects are listed below."
                    )
                return Result(answer, evidence, "trace_version")
        else:
            answer = "无法查看数据集版本。" if zh else "Dataset version unavailable."
        return Result(
            answer,
            evidence,
            "get_dataset_version",
            available=bool(
                ref.dataset_version_id and Destination.DATASETS in scope.allowed
            ),
        )
    if not ref.attempt_id:
        return Result(
            "查询时尚无执行记录。" if zh else "No attempt at query time.",
            evidence,
            "get_evaluation_context",
            available=False,
        )
    if aspect == "pipeline":
        pipeline = build_pipeline_snapshot(
            scope.db,
            workspace_id=scope.workspace_id,
            user_id=scope.user_id,
            run_id=ref.task_id,
            attempt_id=ref.attempt_id,
        )
        phases = {
            "Succeeded",
            "Failed",
            "Running",
            "Skipped",
            "Error",
            "Pending",
            "Omitted",
        }
        counts = Counter(
            node.phase if node.phase in phases else "Unknown" for node in pipeline.nodes
        )
        detail = " · ".join(f"{name} {count}" for name, count in sorted(counts.items()))
        ref.status, ref.observed_at = pipeline.status, utcnow()
        answer = (
            f"第 {pipeline.attempt_number} 次执行的流水线快照"
            if zh
            else f"Attempt {pipeline.attempt_number} pipeline snapshot"
        )
        return Result(
            answer + " · " + (detail or str(pipeline.status)),
            evidence,
            "get_pipeline_snapshot",
        )
    request = InspectAttemptInput(
        workspace_id=scope.workspace_id, task_id=ref.task_id, attempt_id=ref.attempt_id
    )
    if aspect == "metrics":
        summary = summarize_report(scope.db, user_id=scope.user_id, request=request)
        preferred = metric_keys[0].casefold() if metric_keys else ""
        if not preferred:
            for item in preferences:
                if item.key == Preference.METRIC:
                    preferred = item.value.casefold()
                    evidence.memory_ids.append(item.id)
        if not preferred:
            for item in preferences:
                if item.key == Preference.NOTE:
                    matches = [
                        m.metric_key
                        for m in summary.metrics
                        if m.metric_key.casefold() in item.value.casefold()
                    ]
                    if len(matches) == 1:
                        preferred = matches[0].casefold()
                        evidence.memory_ids.append(item.id)
        if not preferred:
            for item in preferences:
                if item.key == Preference.DOMAIN:
                    candidate = "wer" if item.value == "speech" else "accuracy"
                    if any(
                        m.metric_key.casefold() == candidate for m in summary.metrics
                    ):
                        preferred = candidate
                        evidence.memory_ids.append(item.id)
        ref.status, ref.observed_at = summary.status, utcnow()
        requested = [key.casefold() for key in metric_keys] or (
            [preferred] if preferred else []
        )
        order = {key: i for i, key in enumerate(requested)}
        ordered = sorted(
            summary.metrics,
            key=lambda m: order.get(m.metric_key.casefold(), len(order)),
        )
        shown = {m.metric_key.casefold() for m in ordered[:5]}
        parts = [
            f"{key.upper()} " + ("暂无数据" if zh else "unavailable")
            for key in requested
            if key not in shown
        ]
        parts.extend(
            f"{m.metric_key} {m.value:g} {m.unit}".strip() for m in ordered[:5]
        )
        if summary.coverage is not None:
            parts.append(("覆盖率 " if zh else "Coverage ") + f"{summary.coverage:.1%}")
        if summary.metrics_truncated or len(ordered) > 5:
            parts.append("仅显示部分指标" if zh else "Partial metric list")
        text = " · ".join(parts) or (
            "该执行暂无可用指标。" if zh else "No metrics available for this attempt."
        )
        return Result(
            text,
            evidence,
            "summarize_report",
            available=bool(summary.metrics)
            and all(key.casefold() in shown for key in metric_keys),
        )
    report = inspect_attempt(scope.db, user_id=scope.user_id, request=request)
    number, count = report.attempt_number, report.missing_prediction_count
    ref.status, ref.observed_at = report.status, utcnow()
    answer = (
        f"第 {number} 次执行状态为 {report.status}。"
        if zh
        else f"Attempt {number} is {report.status}."
    )
    if count:
        answer += (
            f"告警显示缺少 {count} 条预测。请检查预测节点的输出。"
            if zh
            else f" Alerts indicate {count} missing predictions. Check the prediction output."
        )
    else:
        answer += (
            " 暂无缺失预测的样本证据。"
            if zh
            else " No sample evidence of missing predictions."
        )
    if report.error_code:
        answer += f" [{report.error_code}]"
    return Result(answer, evidence, "inspect_attempt")


def compare(
    scope: Scope,
    refs: list[EvaluationRef],
    zh: bool,
    *,
    metric_keys: Sequence[str] = (),
) -> Result:
    evidence = Evidence(evaluations=refs)
    left, right = refs
    if not left.attempt_id or not right.attempt_id:
        return Result(
            "缺少执行记录。" if zh else "An attempt is missing.",
            evidence,
            "compare_runs",
            available=False,
        )
    if left.task_id == right.task_id:
        return Result(
            "请选择两个不同任务。" if zh else "Select different tasks.",
            evidence,
            "compare_runs",
            available=False,
        )
    pair = compare_runs(
        scope.db,
        user_id=scope.user_id,
        request=CompareRunsInput(
            workspace_id=scope.workspace_id,
            baseline_task_id=left.task_id,
            candidate_task_id=right.task_id,
        ),
    )
    if (pair.baseline_attempt_id, pair.candidate_attempt_id) != (
        left.attempt_id,
        right.attempt_id,
    ):
        return Result(
            (
                "执行已更新，仅列出原执行摘要。"
                if zh
                else "Attempts changed. Pinned reports only. "
            )
            + " / ".join(
                f"#{item.attempt_number} · "
                + diagnose(scope, item, zh, [], aspect="metrics").text
                for item in refs
            ),
            evidence,
            "compare_runs",
            available=False,
        )
    if not pair.comparable:
        return Result(
            "这两次执行不满足对比条件。"
            if zh
            else "These attempts are not comparable.",
            evidence,
            "compare_runs",
            available=False,
        )
    order = {key.casefold(): i for i, key in enumerate(metric_keys)}
    metrics = sorted(
        pair.metrics, key=lambda m: order.get(m.metric_key.casefold(), len(order))
    )
    changes = " · ".join(
        f"{m.metric_key} {m.delta:+g} {m.unit} ({m.direction})" for m in metrics[:5]
    )
    if not changes:
        return Result(
            "暂无可对比的指标。" if zh else "No comparable metrics.",
            evidence,
            "compare_runs",
            available=False,
        )
    missing_keys = order.keys() - {m.metric_key.casefold() for m in metrics[:5]}
    if missing_keys:
        changes += (
            " · "
            + ", ".join(sorted(key.upper() for key in missing_keys))
            + (" 暂无数据" if zh else " unavailable")
        )
    return Result(
        ("后一项减前一项 " if zh else "Second minus first ") + changes,
        evidence,
        "compare_runs",
        available=not missing_keys,
    )


def ordinal_number(value: str) -> int:
    if value.isdecimal():
        return int(value)
    if value in ("first", "second", "third"):
        return ("first", "second", "third").index(value) + 1
    return "一二三四五六七八九十".index(value) + 1


def choice_source(scope: Scope, cid: UUID, ask: Ask) -> Evidence:
    raw = scope.db.scalar(
        select(MessageRow.evidence)
        .join(ConversationRow)
        .where(
            MessageRow.id == ask.choice,
            MessageRow.conversation_id == cid,
            ConversationRow.member_id == scope.member_id,
            MessageRow.role == "assistant",
        )
    )
    if raw is None:
        raise missing()
    source = Evidence.model_validate(raw)
    if not visible(scope, source):
        raise missing()
    if (ask.next_page and (not source.more or not source.search)) or (
        ask.position
        and ask.position
        > max(len(source.evaluations), len(source.features), len(source.resources))
    ):
        raise CedarError(422, "navigator.selection", "Invalid selection")
    return source


def resource_result(scope: Scope, query: Search, zh: bool) -> Result:
    found = resources.search(scope, query)
    names = {
        "datasets": "search_datasets",
        "tasks": "list_my_tasks",
        "jobs": "inspect_background_job",
        "projects": "search_projects",
    }
    text = (
        ("请选择要查看的条目。" if zh else "Choose a result.")
        if found.resources
        else ("没有匹配的可见记录。" if zh else "No visible matches.")
    )
    if query.kind == "jobs" and not found.resources and not query.job_id:
        guide = get_feature_guide(
            scope.allowed,
            "zh-CN" if zh else "en",
            "jobs.failed" if query.failed else "jobs.timeline",
        )
        if guide:
            found.features = [guide]
    return Result(text, found, names[query.kind])


def respond(
    scope: Scope, conversation_id: UUID, ask: Ask, preferences: list[Memory]
) -> Result:
    result = resolve(scope, conversation_id, ask, preferences)
    if result.tool != "resolve_reference":
        TOOLS[result.tool].validate(scope.allowed, result.evidence)
    seen = set(result.evidence.memory_ids)
    for pref in preferences:
        if result.evidence.features:
            if pref.key in (Preference.NAVIGATION, Preference.FORMAT) and not re.search(
                "步骤|详细|steps|details", ask.text, re.I
            ):
                seen.add(pref.id)
                if pref.value in ("direct", "brief"):
                    result.evidence.concise = True
    result.evidence.memory_ids = sorted(seen)
    return result


def version_details(scope: Scope, version_id: UUID, zh: bool) -> Result:
    if not resources.version_visible(scope, version_id):
        raise missing()
    trace = trace_version(
        scope.db,
        user_id=scope.user_id,
        request=TraceVersionInput(
            workspace_id=scope.workspace_id, version_id=version_id
        ),
    )
    card = Resource(
        kind="version",
        id=version_id,
        label=trace.dataset_name,
        observed_at=utcnow(),
        detail=f"v{trace.version_number} · {trace.purpose} · n={trace.member_count}",
    )
    explanation = (
        f"当前冻结版本 v{trace.version_number} 包含 {trace.member_count} 条样本。"
        if zh
        else f"Frozen version v{trace.version_number} contains {trace.member_count} samples."
    )
    return Result(
        explanation,
        Evidence(resources=[card], requires=[Destination.DATASETS]),
        "get_dataset_version",
    )


def select_choice(
    scope: Scope, conversation_id: UUID, ask: Ask, preferences: list[Memory]
) -> Result:
    """A Web selection resumes a saved action, without interpreting the button text."""
    language = ask.language
    zh = language == "zh-CN"
    source = choice_source(scope, conversation_id, ask)
    if ask.next_page and source.search:
        query = source.search
        query.offset += 10
        if query.kind == "evaluations":
            return list_tasks(scope, zh, query)
        return resource_result(scope, query, zh)
    if ask.position:
        index = ask.position - 1
        if source.evaluations:
            if source.generated:
                # A model-created choice already carries the typed fact to fetch.
                from pydantic import TypeAdapter, ValidationError

                try:
                    aspect = TypeAdapter(Aspect).validate_python(source.pending)
                except ValidationError:
                    # Older replies stored an unstructured question. Ask again.
                    return Result(
                        "请补充查询内容。" if zh else "Which detail do you need?",
                        Evidence(decision="AMBIGUOUS"),
                        "resolve_reference",
                    )
                return diagnose(
                    scope, source.evaluations[index], zh, preferences, aspect=aspect
                )
            return offline_diagnosis(
                scope,
                source.evaluations[index],
                source.pending or "",
                zh,
                preferences,
            )
        if source.features:
            guide = get_feature_guide(
                scope.allowed, language, source.features[index].id
            )
            if not guide:
                raise missing()
            return Result(guide.guide, Evidence(features=[guide]), "get_feature_guide")
        if source.resources and source.search:
            return Result(
                "请核对目标。" if zh else "Review the target.",
                Evidence(resources=[source.resources[index]], requires=source.requires),
                "resolve_reference",
            )
    raise missing()


def resolve(
    scope: Scope, conversation_id: UUID, ask: Ask, preferences: list[Memory]
) -> Result:
    question = ask.text.casefold()
    language: Language = ask.language
    used: list[UUID] = []
    zh = language == "zh-CN"
    page = ask.page.page if ask.page else None
    if page and page not in scope.allowed:
        raise missing()
    if (
        ask.page
        and ask.page.version_id
        and re.search(
            r"当前版本|这个版本|这版|本版本|this version|current version", question
        )
    ):
        return version_details(scope, ask.page.version_id, zh)
    query = resources.parse_search(question)
    if query and (query.kind != "datasets" or Destination.DATASETS in scope.allowed):
        return resource_result(scope, query, zh)
    if re.search("还是昨天|same as yesterday", question):
        raw = scope.db.scalar(
            select(MessageRow.evidence)
            .where(
                MessageRow.conversation_id == conversation_id,
                MessageRow.role == "assistant",
                MessageRow.evidence["ordered"].as_boolean().is_(True),
            )
            .order_by(MessageRow.sequence.desc())
            .limit(1)
        )
        if raw:
            old = Evidence.model_validate(raw)
            if old.search and old.search.start and visible(scope, old):
                return list_tasks(scope, zh, old.search)
    if re.search("这两个|these two", question):
        pair_refs = previous(scope, conversation_id, ordered=False)
        if len(pair_refs) == 2:
            return compare(scope, pair_refs, zh)
        return Result(
            "请指定要对比的两项。" if zh else "Choose two items to compare.",
            Evidence(),
            "resolve_reference",
        )
    selected = None
    if ask.page and ask.page.task_id:
        selected = evaluation_ref(
            scope, ask.page.task_id, ask.page.attempt_id, latest=False
        )
    ordinals = re.findall(
        r"第\s*([一二三四五六七八九十]|\d+)\s*[个条项]|\b(first|second|third)\b(?!\s+attempt)",
        question.replace("newest first", "").replace("oldest first", ""),
    )
    ordinal = bool(ordinals)
    if ordinal:
        positions = [ordinal_number(cn or en) for cn, en in ordinals]
        if len(positions) == 2 and re.search(
            "不是.*(而是|是)|改成|instead of|correction", question
        ):
            positions = [positions[0] if "instead of" in question else positions[-1]]
        pos = positions[0]
        refs = previous(scope, conversation_id, ordered=True)
        if (
            len(positions) == 2
            and positions[0] != positions[1]
            and all(1 <= n <= len(refs) for n in positions)
            and re.search("比较|对比|compare", question)
        ):
            result = compare(scope, [refs[n - 1] for n in positions], zh)
            result.evidence.memory_ids.extend(used)
            return result
        if len(positions) != 1 or not 1 <= pos <= len(refs):
            return Result(
                "请先指定列表中的有效条目。"
                if zh
                else "Which item in the list do you mean?",
                Evidence(),
                "resolve_reference",
            )
        target = refs[pos - 1]
        if (
            selected
            and (selected.task_id, selected.attempt_id)
            != (target.task_id, target.attempt_id)
            and not re.search("刚才|原来|列表|previous|list", question)
        ):
            return Result(
                "当前页面和列表指向不同执行，请选择。"
                if zh
                else "Page and list refer to different attempts. Choose one.",
                Evidence(evaluations=[selected, target], pending=question),
                "resolve_reference",
            )
        selected = target
    specific = re.search(
        r"第\s*([一二三四五六七八九十]|\d+)\s*次|\b(first|second|third)\s+attempt",
        question,
    )
    if (
        not ordinal
        and Destination.EVALUATIONS in scope.allowed
        and re.search(
            r"评估|evaluation|\bruns?\b|失败.*任务|任务.*失败|还是昨天", question
        )
        and re.search("昨天|昨日|yesterday|失败的评估|failed evaluations", question)
        and not re.search("异步|后台|标注", question)
    ):
        filters = evaluation_search(
            ask.timezone,
            utcnow(),
            yesterday=bool(re.search("昨天|昨日|yesterday", question)),
            failed=bool(re.search("失败|fail", question)),
        )
        result = list_tasks(scope, zh, filters)
    elif (
        ordinal
        or specific
        or re.search(
            "配置|参数|inputs|settings|configuration|runner|流水线|节点状态|pipeline|node status|血缘|lineage|指标|得分|结果怎么样|wer|cer|accuracy|metrics|scores?|出分|失败|预测|什么模型|哪个模型|哪版数据|用的|why|prediction|which model|what model|which dataset",
            question,
        )
    ):
        if re.search("刚才|之前|重试前|previous|earlier", question) and not ordinal:
            past = previous(scope, conversation_id, ordered=False)
            if len(past) == 1 and (not selected or selected.task_id == past[0].task_id):
                selected = past[0]
        if not selected:
            refs = previous(scope, conversation_id, ordered=False)
            if len(refs) == 1:
                selected = refs[0]
        if selected and specific:
            num = ordinal_number(specific[1] or specific[2])
            attempt_id = (
                scope.db.scalar(
                    select(WorkflowAttempt.id).where(
                        WorkflowAttempt.task_id == selected.task_id,
                        WorkflowAttempt.workspace_id == scope.workspace_id,
                        WorkflowAttempt.attempt_number == num,
                    )
                )
                if num <= 2147483647
                else None
            )
            if not attempt_id:
                return Result(
                    "未找到指定执行。" if zh else "Attempt unavailable.",
                    Evidence(),
                    "get_evaluation_context",
                )
            selected = evaluation_ref(scope, selected.task_id, attempt_id, latest=False)
        if selected:
            result = offline_diagnosis(scope, selected, question, zh, preferences)
        else:
            result = guides(scope, ask, language, page)
    else:
        result = guides(scope, ask, language, page)
    result.evidence.memory_ids.extend(used)
    return result


def guides(
    scope: Scope, ask: Ask, language: Language, page: Destination | None
) -> Result:
    cards = search_features(scope.allowed, language, ask.text, page)
    if len({card.destination for card in cards}) > 1:
        label = (
            "你想去哪个模块？" if language == "zh-CN" else "Which module do you mean?"
        )
    elif cards:
        label = "可以从这里开始。" if language == "zh-CN" else "Start here."
    else:
        label = (
            "请补充功能名称或要查看的评估任务。"
            if language == "zh-CN"
            else "Which feature or evaluation task do you mean?"
        )
    return Result(label, Evidence(features=cards), "search_features")
