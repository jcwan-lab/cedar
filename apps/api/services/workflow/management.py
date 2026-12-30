"""Project Management read services: Overview, Details (By Tasks / By Data), and Metrics."""

import json
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.core.errors import TemplateError, WorkflowError
from apps.api.db.models.access import User
from apps.api.db.models.dialogue import GraphRevision
from apps.api.db.models.templates import Batch, Project, Template, TemplateVersion
from apps.api.db.models.workflow import (
    AcceptedItem,
    ActiveTimeInterval,
    AnnotationRevision,
    BatchStep,
    SourceItem,
    StepAttempt,
    WorkItem,
)
from apps.api.enums.templates import TemplateErrorCode
from apps.api.enums.workflow import ClaimMode, StepAttemptStatus, WorkflowErrorCode
from apps.api.services.datasets.archive import (
    annotate_archive_paths,
    build_export_zip,
    collect_workspace_attachments,
)
from apps.api.schemas.workflow import (
    BatchStepBrief,
    ProjectBatchProgressResponse,
    ProjectDataDetailRow,
    ProjectDataWorkflowTrailEntry,
    ProjectDetailsResponse,
    ProjectMemberMetricRow,
    ProjectMetricsResponse,
    ProjectOverviewResponse,
    ProjectTaskDetailRow,
)

__all__ = [
    "BatchStepBrief",
    "ProjectBatchProgressResponse",
    "ProjectDataDetailRow",
    "ProjectDataWorkflowTrailEntry",
    "ProjectDetailsResponse",
    "ProjectMemberMetricRow",
    "ProjectMetricsResponse",
    "ProjectOverviewResponse",
    "ProjectTaskDetailRow",
    "export_batch_source_data_zip",
    "export_project_source_data_zip",
    "get_project_details",
    "get_project_metrics",
    "get_project_overview",
]


def _count_unique_media_refs(payloads: list[dict[str, Any]]) -> int:
    seen: set[str] = set()

    def _walk(val: Any) -> None:
        if isinstance(val, list):
            for item in val:
                _walk(item)
        elif isinstance(val, dict):
            sk = val.get("storage_key")
            if isinstance(sk, str) and sk.strip():
                seen.add(sk.strip())
            for v in val.values():
                _walk(v)

    for p in payloads:
        _walk(p)
    return len(seen)


def _assert_project(db: Session, workspace_id: UUID, project_id: UUID) -> Project:
    proj = db.scalar(select(Project).where(Project.id == project_id, Project.workspace_id == workspace_id))
    if proj is None:
        raise TemplateError(404, TemplateErrorCode.PROJECT_NOT_FOUND, "Project not found")
    return proj


def get_project_overview(db: Session, *, workspace_id: UUID, project_id: UUID) -> ProjectOverviewResponse:
    proj = _assert_project(db, workspace_id, project_id)
    batches = list(
        db.scalars(
            select(Batch)
            .where(Batch.project_id == proj.id, Batch.workspace_id == workspace_id)
            .order_by(Batch.created_at.desc())
        ).all()
    )
    batch_ids = [b.id for b in batches]
    if not batch_ids:
        return ProjectOverviewResponse(
            project_id=proj.id,
            project_name=proj.name,
            total_batches=0,
            total_items=0,
            accepted_items=0,
            in_progress_items=0,
            returned_attempts=0,
            overall_completion_rate=0.0,
            batches=[],
        )

    steps = list(
        db.scalars(
            select(BatchStep).where(BatchStep.batch_id.in_(batch_ids)).order_by(BatchStep.step_order.asc())
        ).all()
    )
    steps_by_batch: dict[UUID, list[BatchStepBrief]] = {bid: [] for bid in batch_ids}
    for s in steps:
        steps_by_batch[s.batch_id].append(
            BatchStepBrief(
                display_id=s.display_id,
                id=s.id,
                assigned_user_ids=s.assigned_user_ids,
                assigned_group_ids=s.assigned_group_ids,
                name=s.name,
                kind=s.kind,
                step_order=s.step_order,
                claim_mode=ClaimMode(s.claim_mode),
                max_reserved_per_user=s.max_reserved_per_user,
                lease_seconds=s.lease_seconds,
                reservation_seconds=s.reservation_seconds,
                allow_self_review=s.allow_self_review,
            )
        )

    sources = list(db.scalars(select(SourceItem).where(SourceItem.batch_id.in_(batch_ids))).all())
    source_ids = [s.id for s in sources]
    accepted_ids = set(
        db.scalars(select(AcceptedItem.source_item_id).where(AcceptedItem.source_item_id.in_(source_ids))).all()
        if source_ids
        else []
    )
    attempts = list(db.scalars(select(StepAttempt).where(StepAttempt.batch_id.in_(batch_ids))).all())

    sources_by_batch: dict[UUID, list[SourceItem]] = {bid: [] for bid in batch_ids}
    for src in sources:
        sources_by_batch[src.batch_id].append(src)

    attempts_by_batch: dict[UUID, list[StepAttempt]] = {bid: [] for bid in batch_ids}
    for att in attempts:
        attempts_by_batch[att.batch_id].append(att)

    tv_ids = {b.template_version_id for b in batches}
    tv_rows = list(
        db.execute(
            select(TemplateVersion, Template)
            .join(Template, Template.id == TemplateVersion.template_id)
            .where(TemplateVersion.id.in_(tv_ids))
        ).all()
    )
    tv_info: dict[UUID, tuple[UUID, str, int]] = {
        tv.id: (tpl.id, tpl.name, tv.version) for tv, tpl in tv_rows
    }

    batch_rows: list[ProjectBatchProgressResponse] = []
    total_items = 0
    total_accepted = 0
    total_in_prog = 0
    total_returned = 0

    for b in batches:
        b_sources = sources_by_batch[b.id]
        b_attempts = attempts_by_batch[b.id]
        b_total = len(b_sources)
        b_accepted = sum(1 for s in b_sources if s.id in accepted_ids)
        b_ready = sum(1 for a in b_attempts if a.status == StepAttemptStatus.READY.value)
        b_in_prog = sum(1 for a in b_attempts if a.status == StepAttemptStatus.IN_PROGRESS.value)
        b_submitted = sum(1 for a in b_attempts if a.status == StepAttemptStatus.COMPLETED.value)
        b_returned = sum(1 for a in b_attempts if a.status == StepAttemptStatus.RETURNED.value)
        rate = round((b_accepted / b_total) * 100.0, 1) if b_total > 0 else 0.0
        tpl_id, tpl_name, tpl_ver = tv_info.get(b.template_version_id, (None, "", 1))
        media_count = _count_unique_media_refs([dict(s.input_payload or {}) for s in b_sources])

        total_items += b_total
        total_accepted += b_accepted
        total_in_prog += b_in_prog
        total_returned += b_returned

        batch_rows.append(
            ProjectBatchProgressResponse(
                display_id=b.display_id,
                batch_id=b.id,
                reviewer_user_ids=b.reviewer_user_ids,
                reviewer_group_ids=b.reviewer_group_ids,
                batch_name=b.name,
                template_version_id=b.template_version_id,
                template_id=tpl_id,
                template_name=tpl_name,
                template_version=tpl_ver,
                source_media_count=media_count,
                source_download_url=(
                    f"/api/workspaces/{workspace_id}/batches/{b.id}/source-data"
                    if b_total > 0
                    else None
                ),
                total_items=b_total,
                ready_count=b_ready,
                in_progress_count=b_in_prog,
                submitted_count=b_submitted,
                accepted_count=b_accepted,
                returned_count=b_returned,
                completion_rate=rate,
                steps=steps_by_batch[b.id],
                created_at=b.created_at,
            )
        )

    overall_rate = round((total_accepted / total_items) * 100.0, 1) if total_items > 0 else 0.0
    template_sources: list[str] = []
    seen_tpl_labels: set[str] = set()
    primary_tpl_id: UUID | None = None
    primary_tpl_name: str | None = None
    primary_tpl_ver: int | None = None
    for b in batches:
        tpl_id, tpl_name, tpl_ver = tv_info.get(b.template_version_id, (None, "", 1))
        if tpl_name:
            if primary_tpl_name is None:
                primary_tpl_id, primary_tpl_name, primary_tpl_ver = tpl_id, tpl_name, tpl_ver
            label = f"{tpl_name} v{tpl_ver}"
            if label not in seen_tpl_labels:
                seen_tpl_labels.add(label)
                template_sources.append(label)

    project_media_count = _count_unique_media_refs([dict(s.input_payload or {}) for s in sources])

    return ProjectOverviewResponse(
        project_id=proj.id,
        project_name=proj.name,
        template_id=primary_tpl_id,
        template_name=primary_tpl_name,
        template_version=primary_tpl_ver,
        template_sources=template_sources,
        source_media_count=project_media_count,
        source_download_url=(
            f"/api/workspaces/{workspace_id}/projects/{proj.id}/source-data"
            if total_items > 0
            else None
        ),
        total_batches=len(batches),
        total_items=total_items,
        accepted_items=total_accepted,
        in_progress_items=total_in_prog,
        returned_attempts=total_returned,
        overall_completion_rate=overall_rate,
        batches=batch_rows,
    )


def get_project_details(
    db: Session,
    *,
    workspace_id: UUID,
    project_id: UUID,
    search: str | None = None,
    batch_id: UUID | None = None,
    step_id: UUID | None = None,
    status: str | None = None,
    user_id: UUID | None = None,
) -> ProjectDetailsResponse:
    proj = _assert_project(db, workspace_id, project_id)
    batch_stmt = select(Batch).where(Batch.project_id == proj.id, Batch.workspace_id == workspace_id)
    if batch_id is not None:
        batch_stmt = batch_stmt.where(Batch.id == batch_id)
    batches = list(db.scalars(batch_stmt).all())
    batch_map = {b.id: b for b in batches}
    batch_ids = list(batch_map.keys())
    if not batch_ids:
        return ProjectDetailsResponse(project_id=proj.id, tasks=[], items=[])

    steps = list(db.scalars(select(BatchStep).where(BatchStep.batch_id.in_(batch_ids))).all())
    step_map = {s.id: s for s in steps}

    sources = list(
        db.scalars(
            select(SourceItem)
            .where(SourceItem.batch_id.in_(batch_ids))
            .order_by(SourceItem.stable_sample_key.asc())
        ).all()
    )
    source_map = {s.id: s for s in sources}
    source_ids = list(source_map.keys())

    work_items = list(
        db.scalars(select(WorkItem).where(WorkItem.source_item_id.in_(source_ids))).all() if source_ids else []
    )
    wi_by_id = {wi.id: wi for wi in work_items}
    wi_by_source = {wi.source_item_id: wi for wi in work_items}

    accepted_map: dict[UUID, UUID] = {}
    if source_ids:
        for acc in db.scalars(select(AcceptedItem).where(AcceptedItem.source_item_id.in_(source_ids))).all():
            accepted_map[acc.source_item_id] = acc.accepted_revision_id

    attempts = list(
        db.scalars(
            select(StepAttempt)
            .where(StepAttempt.batch_id.in_(batch_ids))
            .order_by(StepAttempt.created_at.asc())
        ).all()
    )

    user_ids = {a.lease_holder_id for a in attempts if a.lease_holder_id is not None}
    user_map = (
        {u.id: u.username for u in db.scalars(select(User).where(User.id.in_(user_ids))).all()}
        if user_ids
        else {}
    )

    rev_ids = set(accepted_map.values())
    for a in attempts:
        if a.submitted_revision_id:
            rev_ids.add(a.submitted_revision_id)
        if a.input_revision_id:
            rev_ids.add(a.input_revision_id)
    graph_map: dict[UUID, dict[str, Any]] = (
        {
            g.revision_id: {"graph": dict(g.graph_snapshot)}
            for g in db.scalars(select(GraphRevision).where(GraphRevision.revision_id.in_(rev_ids))).all()
        }
        if rev_ids
        else {}
    )
    rev_map: dict[UUID, dict[str, Any]] = (
        {
            r.id: (graph_map[r.id] if r.id in graph_map else dict(r.payload or {}))
            for r in db.scalars(select(AnnotationRevision).where(AnnotationRevision.id.in_(rev_ids))).all()
        }
        if rev_ids
        else {}
    )

    q = search.strip().lower() if search and search.strip() else None

    # 1. Task rows (By Tasks)
    task_rows: list[ProjectTaskDetailRow] = []
    attempts_by_wi: dict[UUID, list[StepAttempt]] = {}
    for a in attempts:
        attempts_by_wi.setdefault(a.work_item_id, []).append(a)
        wi = wi_by_id.get(a.work_item_id)
        src = source_map.get(wi.source_item_id) if wi else None
        step = step_map.get(a.step_id)
        batch = batch_map.get(a.batch_id)
        if not wi or not src or not step or not batch:
            continue

        if step_id is not None and a.step_id != step_id:
            continue
        if status and status != "all":
            if status == "accepted":
                if src.id not in accepted_map:
                    continue
            elif a.status != status:
                continue
        if user_id is not None and a.lease_holder_id != user_id:
            continue

        uname = user_map.get(a.lease_holder_id) if a.lease_holder_id else None
        if q and not (
            q.removeprefix("#") == str(a.display_id)
            or q in src.stable_sample_key.lower()
            or q in batch.name.lower()
            or q in step.name.lower()
            or (uname and q in uname.lower())
        ):
            continue

        payload_rev_id = a.submitted_revision_id or a.input_revision_id or accepted_map.get(src.id)
        task_rows.append(
            ProjectTaskDetailRow(
                display_id=a.display_id,
                attempt_id=a.id,
                work_item_id=wi.id,
                source_item_id=src.id,
                stable_sample_key=src.stable_sample_key,
                batch_id=batch.id,
                batch_name=batch.name,
                step_id=step.id,
                step_name=step.name,
                step_kind=step.kind,
                round=a.round,
                status=a.status,
                assignee_user_id=a.lease_holder_id,
                assignee_username=uname,
                started_at=a.started_at,
                finished_at=a.finished_at,
                return_reason=a.return_reason,
                accepted_revision_id=accepted_map.get(src.id),
                input_payload=dict(src.input_payload or {}),
                annotation_payload=rev_map.get(payload_rev_id, {}) if payload_rev_id else {},
            )
        )

    # 2. Data rows (By Data with full workflow trail)
    data_rows: list[ProjectDataDetailRow] = []
    for src in sources:
        batch = batch_map[src.batch_id]
        wi = wi_by_source.get(src.id)
        wi_attempts = attempts_by_wi.get(wi.id, []) if wi else []
        acc_rev_id = accepted_map.get(src.id)

        if acc_rev_id is not None:
            curr_status = "accepted"
        elif wi_attempts:
            curr_status = wi_attempts[-1].status
        else:
            curr_status = "ready"

        if step_id is not None and not any(a.step_id == step_id for a in wi_attempts):
            continue
        if user_id is not None and not any(a.lease_holder_id == user_id for a in wi_attempts):
            continue
        if status and status != "all" and curr_status != status:
            continue

        trail: list[ProjectDataWorkflowTrailEntry] = []
        latest_rev_id = acc_rev_id
        for a in wi_attempts:
            st = step_map.get(a.step_id)
            if not st:
                continue
            if a.submitted_revision_id:
                latest_rev_id = a.submitted_revision_id
            trail.append(
                ProjectDataWorkflowTrailEntry(
                    attempt_id=a.id,
                    step_id=st.id,
                    step_name=st.name,
                    step_kind=st.kind,
                    round=a.round,
                    status=a.status,
                    assignee_username=user_map.get(a.lease_holder_id) if a.lease_holder_id else None,
                    started_at=a.started_at,
                    finished_at=a.finished_at,
                    return_reason=a.return_reason,
                    submitted_revision_id=a.submitted_revision_id,
                )
            )

        if q and not (
            q in src.stable_sample_key.lower()
            or q in batch.name.lower()
            or any(t.assignee_username and q in t.assignee_username.lower() for t in trail)
        ):
            continue

        data_rows.append(
            ProjectDataDetailRow(
                display_id=src.display_id,
                source_item_id=src.id,
                stable_sample_key=src.stable_sample_key,
                batch_id=batch.id,
                batch_name=batch.name,
                current_status=curr_status,
                accepted_revision_id=acc_rev_id,
                input_payload=dict(src.input_payload or {}),
                latest_payload=rev_map.get(latest_rev_id, {}) if latest_rev_id else {},
                trail=trail,
            )
        )

    return ProjectDetailsResponse(project_id=proj.id, tasks=task_rows, items=data_rows)


def get_project_metrics(
    db: Session,
    *,
    workspace_id: UUID,
    project_id: UUID,
    search: str | None = None,
    batch_id: UUID | None = None,
    step_id: UUID | None = None,
    user_id: UUID | None = None,
) -> ProjectMetricsResponse:
    proj = _assert_project(db, workspace_id, project_id)
    batch_stmt = select(Batch).where(Batch.project_id == proj.id, Batch.workspace_id == workspace_id)
    if batch_id is not None:
        batch_stmt = batch_stmt.where(Batch.id == batch_id)
    batches = list(db.scalars(batch_stmt).all())
    batch_map = {b.id: b for b in batches}
    batch_ids = list(batch_map.keys())
    if not batch_ids:
        return ProjectMetricsResponse(project_id=proj.id, total_active_seconds=0, total_submitted=0, rows=[])

    steps = list(db.scalars(select(BatchStep).where(BatchStep.batch_id.in_(batch_ids))).all())
    step_map = {s.id: s for s in steps}

    att_stmt = select(StepAttempt).where(
        StepAttempt.batch_id.in_(batch_ids),
        StepAttempt.lease_holder_id.is_not(None),
    )
    if step_id is not None:
        att_stmt = att_stmt.where(StepAttempt.step_id == step_id)
    if user_id is not None:
        att_stmt = att_stmt.where(StepAttempt.lease_holder_id == user_id)
    attempts = list(db.scalars(att_stmt).all())

    attempt_ids = [a.id for a in attempts]
    time_by_attempt: dict[UUID, int] = {}
    if attempt_ids:
        for iv in db.scalars(
            select(ActiveTimeInterval).where(ActiveTimeInterval.attempt_id.in_(attempt_ids))
        ).all():
            time_by_attempt[iv.attempt_id] = time_by_attempt.get(iv.attempt_id, 0) + iv.duration_seconds

    accepted_final_ids = set(
        db.scalars(select(AcceptedItem.final_attempt_id).where(AcceptedItem.final_attempt_id.in_(attempt_ids))).all()
        if attempt_ids
        else []
    )

    user_ids = {a.lease_holder_id for a in attempts if a.lease_holder_id is not None}
    user_map = (
        {u.id: u.username for u in db.scalars(select(User).where(User.id.in_(user_ids))).all()}
        if user_ids
        else {}
    )

    buckets: dict[tuple[UUID, UUID, UUID], dict[str, int]] = {}
    for a in attempts:
        if a.lease_holder_id is None or a.step_id not in step_map or a.batch_id not in batch_map:
            continue
        key = (a.lease_holder_id, a.batch_id, a.step_id)
        b = buckets.setdefault(
            key,
            {"claimed": 0, "submitted": 0, "accepted": 0, "returned": 0, "seconds": 0},
        )
        b["claimed"] += 1
        if a.status == StepAttemptStatus.COMPLETED.value:
            b["submitted"] += 1
        if a.status == StepAttemptStatus.RETURNED.value:
            b["returned"] += 1
        if a.id in accepted_final_ids:
            b["accepted"] += 1

        sec = time_by_attempt.get(a.id, 0)
        if sec == 0 and a.started_at and a.finished_at:
            sec = max(0, int((a.finished_at - a.started_at).total_seconds()))
        b["seconds"] += sec

    q = search.strip().lower() if search and search.strip() else None
    rows: list[ProjectMemberMetricRow] = []
    total_seconds = 0
    total_submitted = 0

    for (uid, bid, sid), stat in buckets.items():
        uname = user_map.get(uid, str(uid)[:8])
        batch = batch_map[bid]
        step = step_map[sid]
        if q and not (q in uname.lower() or q in batch.name.lower() or q in step.name.lower()):
            continue
        avg_sec = round(stat["seconds"] / stat["submitted"], 1) if stat["submitted"] > 0 else 0.0
        total_seconds += stat["seconds"]
        total_submitted += stat["submitted"]
        rows.append(
            ProjectMemberMetricRow(
                user_id=uid,
                username=uname,
                batch_id=bid,
                batch_name=batch.name,
                step_id=sid,
                step_name=step.name,
                step_kind=step.kind,
                claimed_count=stat["claimed"],
                submitted_count=stat["submitted"],
                accepted_count=stat["accepted"],
                returned_count=stat["returned"],
                active_seconds=stat["seconds"],
                avg_seconds_per_submit=avg_sec,
            )
        )

    rows.sort(key=lambda r: (r.batch_name, r.step_name, r.username))
    return ProjectMetricsResponse(
        project_id=proj.id,
        total_active_seconds=total_seconds,
        total_submitted=total_submitted,
        rows=rows,
    )


def export_batch_source_data_zip(
    db: Session,
    *,
    workspace_id: UUID,
    batch_id: UUID,
) -> tuple[str, bytes]:
    """Package uploaded source items (JSONL) and referenced media attachments for a batch as a ZIP archive."""
    batch = db.scalar(select(Batch).where(Batch.id == batch_id, Batch.workspace_id == workspace_id))
    if batch is None:
        raise WorkflowError(404, WorkflowErrorCode.BATCH_NOT_FOUND, "Batch not found")

    sources = list(
        db.scalars(
            select(SourceItem)
            .where(SourceItem.batch_id == batch.id, SourceItem.workspace_id == workspace_id)
            .order_by(SourceItem.stable_sample_key.asc())
        ).all()
    )

    records = [
        {
            "source_item_id": str(src.id),
            "stable_sample_key": src.stable_sample_key,
            "input": dict(src.input_payload or {}),
            "created_at": src.created_at.isoformat() if src.created_at else None,
        }
        for src in sources
    ]
    attachments, _missing, path_by_key = collect_workspace_attachments(
        workspace_id=workspace_id,
        payloads=[r["input"] for r in records],
    )
    if path_by_key:
        records = [annotate_archive_paths(r, path_by_key) for r in records]

    jsonl_bytes = "\n".join(json.dumps(r, ensure_ascii=False) for r in records).encode("utf-8")
    slug = batch.name.lower().replace(" ", "-")
    zip_bytes = build_export_zip(
        data_filename=f"{slug}-source-items.jsonl",
        data_bytes=jsonl_bytes,
        attachments=attachments,
    )
    return f"{slug}-source-data.zip", zip_bytes


def export_project_source_data_zip(
    db: Session,
    *,
    workspace_id: UUID,
    project_id: UUID,
) -> tuple[str, bytes]:
    """Package all uploaded source items (JSONL) and referenced media attachments across a project as a ZIP archive."""
    proj = _assert_project(db, workspace_id, project_id)
    batches = list(
        db.scalars(
            select(Batch)
            .where(Batch.project_id == proj.id, Batch.workspace_id == workspace_id)
            .order_by(Batch.created_at.asc())
        ).all()
    )
    batch_map = {b.id: b for b in batches}
    batch_ids = list(batch_map.keys())
    sources = (
        list(
            db.scalars(
                select(SourceItem)
                .where(SourceItem.batch_id.in_(batch_ids), SourceItem.workspace_id == workspace_id)
                .order_by(SourceItem.created_at.asc(), SourceItem.stable_sample_key.asc())
            ).all()
        )
        if batch_ids
        else []
    )

    records = [
        {
            "batch_id": str(src.batch_id),
            "batch_name": batch_map[src.batch_id].name if src.batch_id in batch_map else "",
            "source_item_id": str(src.id),
            "stable_sample_key": src.stable_sample_key,
            "input": dict(src.input_payload or {}),
            "created_at": src.created_at.isoformat() if src.created_at else None,
        }
        for src in sources
    ]
    attachments, _missing, path_by_key = collect_workspace_attachments(
        workspace_id=workspace_id,
        payloads=[r["input"] for r in records],
    )
    if path_by_key:
        records = [annotate_archive_paths(r, path_by_key) for r in records]

    jsonl_bytes = "\n".join(json.dumps(r, ensure_ascii=False) for r in records).encode("utf-8")
    slug = proj.name.lower().replace(" ", "-")
    zip_bytes = build_export_zip(
        data_filename=f"{slug}-source-items.jsonl",
        data_bytes=jsonl_bytes,
        attachments=attachments,
    )
    return f"{slug}-source-data.zip", zip_bytes
