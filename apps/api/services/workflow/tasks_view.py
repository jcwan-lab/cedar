"""Default member task-queue discovery (Tasks) and project-level accepted batch export."""

import json
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from apps.api.core.errors import WorkflowError
from apps.api.services.groups import assigned_step_filter
from apps.api.db.models.dialogue import GraphRevision
from apps.api.db.models.templates import Batch, Project, Template, TemplateVersion
from apps.api.db.models.workflow import (
    AcceptedItem,
    AnnotationRevision,
    BatchStep,
    SourceItem,
    StepAttempt,
    StepReservation,
    WorkItem,
)
from apps.api.enums.templates import TemplateRendererKey
from apps.api.enums.workflow import ClaimMode, StepAttemptStatus, StepKind, WorkflowErrorCode
from apps.api.schemas.workflow import (
    MyClaimedTaskResponse,
    MyTaskBatchSummary,
    MyTaskProjectResponse,
    MyTaskStepSummary,
)


def list_my_task_projects(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
) -> list[MyTaskProjectResponse]:
    """Only include the caller's assigned steps, including for administrators."""
    assigned = assigned_step_filter(workspace_id, user_id)
    visible = select(Batch.project_id).join(BatchStep).where(Batch.workspace_id == workspace_id, assigned)
    projects = db.scalars(select(Project).where(
        Project.workspace_id == workspace_id, Project.id.in_(visible),
    ).order_by(Project.created_at.desc()))

    result: list[MyTaskProjectResponse] = []
    for proj in projects:
        batch_rows = db.execute(
            select(Batch, TemplateVersion, Template)
            .join(TemplateVersion, TemplateVersion.id == Batch.template_version_id)
            .join(Template, Template.id == TemplateVersion.template_id)
            .where(
                Batch.project_id == proj.id, Batch.workspace_id == workspace_id,
                Batch.id.in_(select(BatchStep.batch_id).where(assigned)),
            )
            .order_by(Batch.created_at.desc())
        ).all()

        batch_dtos: list[MyTaskBatchSummary] = []
        for batch, tv, tpl in batch_rows:
            total_items = (
                db.scalar(
                    select(func.count(WorkItem.id)).where(
                        WorkItem.batch_id == batch.id,
                        WorkItem.workspace_id == workspace_id,
                    )
                )
                or 0
            )
            steps = list(
                db.scalars(
                    select(BatchStep)
                    .where(BatchStep.batch_id == batch.id, assigned)
                    .order_by(BatchStep.step_order.asc())
                ).all()
            )
            if not steps:
                continue
            # Group attempt counts by (step_id, status) — strictly aggregate counts, never expose assignees
            status_rows = db.execute(
                select(StepAttempt.step_id, StepAttempt.status, func.count(StepAttempt.id))
                .where(StepAttempt.batch_id == batch.id)
                .group_by(StepAttempt.step_id, StepAttempt.status)
            ).all()
            counts_by_step: dict[UUID, dict[str, int]] = {}
            for sid, st_status, cnt in status_rows:
                counts_by_step.setdefault(sid, {})[st_status] = int(cnt)

            step_dtos: list[MyTaskStepSummary] = []
            for st in steps:
                sc = counts_by_step.get(st.id, {})
                ready_cnt = sc.get(StepAttemptStatus.READY.value, 0)
                in_prog_cnt = sc.get(StepAttemptStatus.IN_PROGRESS.value, 0)
                completed_cnt = sc.get(StepAttemptStatus.COMPLETED.value, 0)
                returned_cnt = sc.get(StepAttemptStatus.RETURNED.value, 0)
                cancelled_cnt = sc.get(StepAttemptStatus.CANCELLED.value, 0)
                step_dtos.append(
                    MyTaskStepSummary(
                        display_id=st.display_id,
                        id=st.id,
                        step_order=st.step_order,
                        name=st.name,
                        kind=StepKind(st.kind),
                        claim_mode=ClaimMode(st.claim_mode),
                        max_reserved_per_user=st.max_reserved_per_user,
                        total_count=total_items,
                        ready_count=ready_cnt,
                        in_progress_count=in_prog_cnt,
                        completed_count=completed_cnt,
                        returned_count=returned_cnt,
                        cancelled_count=cancelled_cnt,
                    )
                )
            batch_dtos.append(
                MyTaskBatchSummary(
                    display_id=batch.display_id,
                    id=batch.id,
                    name=batch.name,
                    template_version_id=tv.id,
                    template_name=tpl.name,
                    renderer_key=tv.renderer_key,
                    annotation_schema=dict(tv.annotation_schema),
                    total_items=total_items,
                    steps=step_dtos,
                )
            )

        if not batch_dtos:
            continue
        result.append(
            MyTaskProjectResponse(
                display_id=proj.display_id,
                project_id=proj.id,
                project_name=proj.name,
                project_description=proj.description,
                batches=batch_dtos,
            )
        )
    return result


def list_my_claimed_tasks(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
) -> list[MyClaimedTaskResponse]:
    """List all active in-progress leases and unexpired reservations currently held by this user."""
    now = datetime.now(timezone.utc)

    in_prog_rows = db.execute(
        select(StepAttempt, WorkItem, SourceItem, BatchStep, Batch, Project, TemplateVersion, Template)
        .join(WorkItem, WorkItem.id == StepAttempt.work_item_id)
        .join(SourceItem, SourceItem.id == WorkItem.source_item_id)
        .join(BatchStep, BatchStep.id == StepAttempt.step_id)
        .join(Batch, Batch.id == StepAttempt.batch_id)
        .join(Project, Project.id == Batch.project_id)
        .join(TemplateVersion, TemplateVersion.id == Batch.template_version_id)
        .join(Template, Template.id == TemplateVersion.template_id)
        .where(
            StepAttempt.workspace_id == workspace_id,
            assigned_step_filter(workspace_id, user_id),
            StepAttempt.status == StepAttemptStatus.IN_PROGRESS.value,
            StepAttempt.lease_holder_id == user_id,
            StepAttempt.lease_expires_at > now,
        )
        .order_by(StepAttempt.updated_at.desc())
    ).all()

    reserved_rows = db.execute(
        select(StepReservation, StepAttempt, WorkItem, SourceItem, BatchStep, Batch, Project, TemplateVersion, Template)
        .join(StepAttempt, StepAttempt.id == StepReservation.attempt_id)
        .join(WorkItem, WorkItem.id == StepAttempt.work_item_id)
        .join(SourceItem, SourceItem.id == WorkItem.source_item_id)
        .join(BatchStep, BatchStep.id == StepAttempt.step_id)
        .join(Batch, Batch.id == StepAttempt.batch_id)
        .join(Project, Project.id == Batch.project_id)
        .join(TemplateVersion, TemplateVersion.id == Batch.template_version_id)
        .join(Template, Template.id == TemplateVersion.template_id)
        .where(
            StepAttempt.workspace_id == workspace_id,
            assigned_step_filter(workspace_id, user_id),
            StepAttempt.status == StepAttemptStatus.READY.value,
            StepReservation.user_id == user_id,
            StepReservation.released_at.is_(None),
            StepReservation.expires_at > now,
        )
        .order_by(StepReservation.created_at.asc())
    ).all()

    items: list[MyClaimedTaskResponse] = []
    seen_ids: set[UUID] = set()

    for att, wi, src, step, batch, proj, tv, tpl in in_prog_rows:
        seen_ids.add(att.id)
        items.append(
            MyClaimedTaskResponse(
                display_id=att.display_id,
                attempt_id=att.id,
                work_item_id=wi.id,
                source_item_id=src.id,
                stable_sample_key=src.stable_sample_key,
                project_id=proj.id,
                project_name=proj.name,
                batch_id=batch.id,
                batch_name=batch.name,
                step_id=step.id,
                step_name=step.name,
                step_kind=StepKind(step.kind),
                round=att.round,
                claim_state="in_progress",
                expires_at=att.lease_expires_at,
                template_name=tpl.name,
                renderer_key=tv.renderer_key,
                annotation_schema=dict(tv.annotation_schema),
            )
        )

    for res, att, wi, src, step, batch, proj, tv, tpl in reserved_rows:
        if att.id in seen_ids:
            continue
        seen_ids.add(att.id)
        items.append(
            MyClaimedTaskResponse(
                display_id=att.display_id,
                attempt_id=att.id,
                work_item_id=wi.id,
                source_item_id=src.id,
                stable_sample_key=src.stable_sample_key,
                project_id=proj.id,
                project_name=proj.name,
                batch_id=batch.id,
                batch_name=batch.name,
                step_id=step.id,
                step_name=step.name,
                step_kind=StepKind(step.kind),
                round=att.round,
                claim_state="reserved",
                expires_at=res.expires_at,
                template_name=tpl.name,
                renderer_key=tv.renderer_key,
                annotation_schema=dict(tv.annotation_schema),
            )
        )

    return items


def export_batch_accepted_jsonl(
    db: Session,
    *,
    workspace_id: UUID,
    batch_id: UUID,
) -> tuple[str, str]:
    """Export all accepted annotations in a project batch as downloadable JSONL."""
    batch = db.scalar(select(Batch).where(Batch.id == batch_id, Batch.workspace_id == workspace_id))
    if batch is None:
        raise WorkflowError(404, WorkflowErrorCode.BATCH_NOT_FOUND, "Batch not found")

    rows = db.execute(
        select(AcceptedItem, SourceItem, AnnotationRevision, TemplateVersion)
        .join(SourceItem, SourceItem.id == AcceptedItem.source_item_id)
        .join(AnnotationRevision, AnnotationRevision.id == AcceptedItem.accepted_revision_id)
        .join(TemplateVersion, TemplateVersion.id == AnnotationRevision.template_version_id)
        .where(
            SourceItem.batch_id == batch.id,
            AcceptedItem.workspace_id == workspace_id,
        )
        .order_by(SourceItem.stable_sample_key.asc())
    ).all()

    lines: list[str] = []
    for _acc, src, rev, tv in rows:
        if tv.renderer_key == TemplateRendererKey.DIALOGUE_GRAPH.value:
            g = db.get(GraphRevision, rev.id)
            ann = {"graph": dict(g.graph_snapshot)} if g else dict(rev.payload)
        else:
            ann = dict(rev.payload)
        lines.append(
            json.dumps(
                {
                    "sample_key": src.stable_sample_key,
                    "batch_id": str(batch.id),
                    "revision_id": str(rev.id),
                    "input": dict(src.input_payload),
                    "annotation": ann,
                },
                ensure_ascii=False,
                separators=(",", ":"),
            )
        )
    content = "\n".join(lines) + ("\n" if lines else "")
    safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in batch.name).strip("_") or str(batch.id)[:8]
    return f"{safe_name}-accepted.jsonl", content
