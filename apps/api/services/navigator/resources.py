"""Workspace-bound projections. No locks, task activation, file signing or workflow polling."""

from uuid import UUID

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.sql.elements import ColumnElement

from apps.api.db.display_ids import display_number, number_or_name
from apps.api.db.base import utcnow
from apps.api.db.models.datasets import Dataset, DatasetVersion, VersionMember
from apps.api.db.models.jobs import BackgroundJob
from apps.api.db.models.templates import Batch, Project
from apps.api.db.models.workflow import (
    BatchStep,
    StepAttempt,
    StepReservation,
)
from apps.api.enums.jobs import BackgroundJobStatus
from apps.api.enums.navigator import Destination
from apps.api.enums.workflow import StepAttemptStatus
from apps.api.schemas.navigator import Evidence, Resource, Search
from apps.api.services.groups import assigned_step_filter
from apps.api.services.access import assert_workspace_member
from apps.api.services.datasets.folders import get_accessible_folder_ids
from apps.api.services.jobs.enqueue import workspace_scope_key
from apps.api.services.navigator.scope import Scope, missing


def project_filter(scope: Scope) -> ColumnElement[bool]:
    return Project.id.in_(
        select(Batch.project_id).join(BatchStep).where(
            Batch.workspace_id == scope.workspace_id,
            assigned_step_filter(scope.workspace_id, scope.user_id),
        )
    )


def lease_filter(scope: Scope) -> ColumnElement[bool]:
    now = utcnow()
    visible = select(BatchStep.id).where(assigned_step_filter(scope.workspace_id, scope.user_id))
    return StepAttempt.step_id.in_(visible) & or_(
        and_(
            StepAttempt.status == StepAttemptStatus.IN_PROGRESS,
            StepAttempt.lease_holder_id == scope.user_id,
            StepAttempt.lease_expires_at > now,
        ),
        and_(
            StepAttempt.status == StepAttemptStatus.READY,
            exists().where(
                StepReservation.attempt_id == StepAttempt.id,
                StepReservation.user_id == scope.user_id,
                StepReservation.released_at.is_(None),
                StepReservation.expires_at > now,
            ),
        ),
    )


def search(scope: Scope, query: Search) -> Evidence:
    ws, now = scope.workspace_id, utcnow()
    cards: list[Resource] = []
    required: list[Destination] = []
    number = display_number(query.keyword)
    if query.kind == "projects":
        management = Destination.PROJECTS in scope.allowed
        projects = select(Project.id, Project.name, Project.display_id).where(Project.workspace_id == ws)
        if not management:
            projects = projects.where(project_filter(scope))
        if query.keyword:
            projects = projects.where(
                number_or_name(
                    query.keyword, Project.display_id, Project.name.icontains(query.keyword, autoescape=True)
                )
            )
        required.append(Destination.PROJECTS if management else Destination.TASKS)
        for pid, name, project_number in scope.db.execute(
            projects.order_by(Project.name, Project.id).offset(query.offset).limit(11)
        ):
            cards.append(
                Resource(
                    kind="project" if management else "assignment",
                    id=pid,
                    display_id=project_number,
                    label=name,
                    observed_at=now,
                )
            )
    elif query.kind == "tasks":
        required.append(Destination.TASKS)
        tasks = (
            select(StepAttempt.id, Batch.name, StepAttempt.status, StepAttempt.display_id)
            .join(Batch, Batch.id == StepAttempt.batch_id)
            .where(
                StepAttempt.workspace_id == ws,
                Batch.workspace_id == ws,
                lease_filter(scope),
            )
        )
        if query.keyword:
            tasks = tasks.where(StepAttempt.display_id == number)
        if query.task_status:
            tasks = tasks.where(
                StepAttempt.status
                == (
                    StepAttemptStatus.READY
                    if query.task_status == "reserved"
                    else StepAttemptStatus.IN_PROGRESS
                )
            )
        for tid, name, status, task_number in scope.db.execute(
            tasks.order_by(StepAttempt.updated_at.desc(), StepAttempt.id)
            .offset(query.offset)
            .limit(11)
        ):
            cards.append(
                Resource(
                    kind="task",
                    id=tid,
                    display_id=task_number,
                    label=name,
                    detail="reserved"
                    if status == StepAttemptStatus.READY
                    else "in_progress",
                    observed_at=now,
                )
            )
    elif query.kind == "datasets":
        if Destination.DATASETS not in scope.allowed:
            raise missing()
        required.append(Destination.DATASETS)
        folders = get_accessible_folder_ids(scope.db, ws, scope.user_id)
        members = (
            select(func.count(VersionMember.id))
            .where(VersionMember.version_id == DatasetVersion.id)
            .scalar_subquery()
        )
        datasets = (
            select(
                Dataset.id,
                Dataset.name,
                Dataset.display_id,
                DatasetVersion.id,
                DatasetVersion.display_id,
                DatasetVersion.version_number,
                DatasetVersion.purpose,
                members,
            )
            .select_from(Dataset)
            .outerjoin(
                DatasetVersion,
                and_(
                    DatasetVersion.dataset_id == Dataset.id,
                    DatasetVersion.workspace_id == ws,
                ),
            )
            .where(Dataset.workspace_id == ws, Dataset.folder_id.in_(folders))
        )
        if query.keyword:
            datasets = datasets.where(
                number_or_name(
                    query.keyword, Dataset.display_id, Dataset.name.icontains(query.keyword, autoescape=True)
                )
            )
        if query.purpose:
            datasets = datasets.where(DatasetVersion.purpose == query.purpose)
        for did, name, dataset_number, vid, version_display_id, num, purpose, count in scope.db.execute(
            datasets.order_by(
                Dataset.name, Dataset.id, DatasetVersion.version_number.desc()
            )
            .offset(query.offset)
            .limit(11)
        ):
            cards.append(
                Resource(
                    kind="version" if vid else "dataset",
                    id=vid or did,
                    display_id=version_display_id if vid else dataset_number,
                    dataset_display_id=dataset_number if vid else None,
                    label=name,
                    detail=f"v{num} · {purpose} · n={count}" if vid else "",
                    observed_at=now,
                )
            )
    elif query.kind == "jobs":
        assert_workspace_member(scope.db, scope.user_id, ws)
        required.append(Destination.JOBS)
        jobs = select(
            BackgroundJob.id,
            BackgroundJob.display_id,
            BackgroundJob.status,
            BackgroundJob.progress_percent,
            BackgroundJob.last_error_code,
        ).where(BackgroundJob.scope_key == workspace_scope_key(ws))
        if query.job_id:
            jobs = jobs.where(BackgroundJob.id == query.job_id)
        if query.keyword:
            jobs = jobs.where(BackgroundJob.display_id == number)
        if query.failed:
            jobs = jobs.where(BackgroundJob.status == BackgroundJobStatus.FAILED)
        for jid, job_number, state, progress, error_code in scope.db.execute(
            jobs.order_by(BackgroundJob.created_at.desc(), BackgroundJob.id)
            .offset(query.offset)
            .limit(11)
        ):
            category = ""
            if state == BackgroundJobStatus.FAILED:
                code = (error_code or "").casefold()
                category = " · " + next(
                    (
                        label
                        for label in ("timeout", "validation", "storage", "dispatch")
                        if label in code
                    ),
                    "unknown",
                )
            cards.append(
                Resource(
                    kind="job",
                    id=jid,
                    display_id=job_number,
                    label=f"#{job_number}",
                    detail=f"{BackgroundJobStatus(state)} · {progress}%{category}",
                    observed_at=now,
                )
            )
    else:
        raise missing()
    return Evidence(
        resources=cards[:10], requires=required, search=query, more=len(cards) > 10
    )


def version_visible(scope: Scope, version_id: UUID) -> bool:
    if Destination.DATASETS not in scope.allowed:
        return False
    ws = scope.workspace_id
    folders = get_accessible_folder_ids(scope.db, ws, scope.user_id)
    return (
        scope.db.scalar(
            select(DatasetVersion.id)
            .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
            .where(
                DatasetVersion.id == version_id,
                DatasetVersion.workspace_id == ws,
                Dataset.workspace_id == ws,
                Dataset.folder_id.in_(folders),
            )
        )
        is not None
    )


def authorized(scope: Scope, cards: list[Resource]) -> bool:
    ws = scope.workspace_id
    for card in cards:
        if card.kind in ("project", "assignment"):
            stmt = select(Project.id).where(
                Project.workspace_id == ws, Project.id == card.id
            )
            if card.kind == "assignment":
                stmt = stmt.where(project_filter(scope))
            elif Destination.PROJECTS not in scope.allowed:
                return False
        elif card.kind == "task":
            stmt = select(StepAttempt.id).where(
                StepAttempt.id == card.id,
                StepAttempt.workspace_id == ws,
                lease_filter(scope),
            )
        elif card.kind == "job":
            stmt = select(BackgroundJob.id).where(
                BackgroundJob.id == card.id,
                BackgroundJob.scope_key == workspace_scope_key(ws),
            )
        else:
            if Destination.DATASETS not in scope.allowed:
                return False
            stmt = select(Dataset.id).where(
                Dataset.workspace_id == ws,
                Dataset.folder_id.in_(
                    get_accessible_folder_ids(scope.db, ws, scope.user_id)
                ),
            )
            if card.kind == "dataset":
                stmt = stmt.where(Dataset.id == card.id)
            else:
                stmt = stmt.join(
                    DatasetVersion, DatasetVersion.dataset_id == Dataset.id
                ).where(DatasetVersion.workspace_id == ws, DatasetVersion.id == card.id)
        if scope.db.scalar(stmt) is None:
            return False
    return True
