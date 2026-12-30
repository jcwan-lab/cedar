"""Workspace groups and step-scoped participation."""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import String, cast, delete, exists, or_, select, update
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.orm import Session

from apps.api.core.errors import AccessError, WorkflowError
from apps.api.db.models.access import User, WorkspaceMember
from apps.api.db.models.templates import Batch
from apps.api.db.models.workflow import (
    BatchStep,
    StepAttempt,
    StepReservation,
    WorkspaceGroup,
    WorkspaceGroupMember,
)
from apps.api.enums.access import AccessErrorCode
from apps.api.enums.workflow import StepAttemptStatus, WorkflowErrorCode
from apps.api.schemas.workflow import (
    Participant,
    StepAssignment,
    WorkspaceGroupResponse,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _to_group_response(db: Session, group: WorkspaceGroup) -> WorkspaceGroupResponse:
    members = list(
        db.scalars(
            select(WorkspaceGroupMember.user_id).where(
                WorkspaceGroupMember.group_id == group.id
            )
        ).all()
    )
    projects = list(
        db.scalars(
            select(Batch.project_id)
            .join(BatchStep, BatchStep.batch_id == Batch.id)
            .where(
                Batch.workspace_id == group.workspace_id,
                or_(
                    BatchStep.assigned_group_ids.bool_op("?")(str(group.id)),
                    Batch.reviewer_group_ids.bool_op("?")(str(group.id)),
                ),
            )
            .distinct()
        ).all()
    )
    return WorkspaceGroupResponse(
        display_id=group.display_id,
        id=group.id,
        workspace_id=group.workspace_id,
        name=group.name,
        member_user_ids=members,
        bound_project_ids=projects,
    )


def create_workspace_group(
    db: Session, workspace_id: UUID, name: str
) -> WorkspaceGroupResponse:
    group = WorkspaceGroup(workspace_id=workspace_id, name=name.strip())
    db.add(group)
    db.commit()
    return _to_group_response(db, group)


def rename_workspace_group(
    db: Session, workspace_id: UUID, group_id: UUID, name: str
) -> WorkspaceGroupResponse:
    group = db.scalar(
        select(WorkspaceGroup).where(
            WorkspaceGroup.id == group_id, WorkspaceGroup.workspace_id == workspace_id
        )
    )
    if group is None:
        raise WorkflowError(
            404, WorkflowErrorCode.GROUP_NOT_FOUND, "Workspace group not found"
        )
    group.name = name.strip()
    db.commit()
    return _to_group_response(db, group)


def list_workspace_groups(
    db: Session, workspace_id: UUID
) -> list[WorkspaceGroupResponse]:
    groups = list(
        db.scalars(
            select(WorkspaceGroup)
            .where(WorkspaceGroup.workspace_id == workspace_id)
            .order_by(WorkspaceGroup.name.asc())
        ).all()
    )
    return [_to_group_response(db, g) for g in groups]


def add_group_member(
    db: Session, workspace_id: UUID, group_id: UUID, user_id: UUID
) -> WorkspaceGroupResponse:
    group = db.scalar(
        select(WorkspaceGroup).where(
            WorkspaceGroup.id == group_id, WorkspaceGroup.workspace_id == workspace_id
        )
    )
    if group is None:
        raise WorkflowError(
            404, WorkflowErrorCode.GROUP_NOT_FOUND, "Workspace group not found"
        )

    ws_member = db.scalar(
        select(WorkspaceMember.id).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        ).with_for_update(read=True)
    )
    if ws_member is None:
        raise AccessError(
            404,
            AccessErrorCode.MEMBER_NOT_FOUND,
            "User is not a member of this workspace",
        )

    existing = db.scalar(
        select(WorkspaceGroupMember.id).where(
            WorkspaceGroupMember.group_id == group.id,
            WorkspaceGroupMember.user_id == user_id,
        )
    )
    if existing is None:
        db.add(WorkspaceGroupMember(group_id=group.id, user_id=user_id))
        db.commit()
    return _to_group_response(db, group)


def list_participants(db: Session, workspace_id: UUID) -> list[Participant]:
    rows = db.execute(
        select(User.id, User.username)
        .join(WorkspaceMember, WorkspaceMember.user_id == User.id)
        .where(WorkspaceMember.workspace_id == workspace_id, User.is_active.is_(True))
        .order_by(User.username)
    )
    return [Participant(user_id=uid, username=name) for uid, name in rows]


def assigned_step_filter(workspace_id: UUID, user_id: UUID) -> ColumnElement[bool]:
    """PostgreSQL JSONB membership predicate for queues and Navigator discovery."""
    active = exists().where(
        WorkspaceMember.workspace_id == workspace_id,
        WorkspaceMember.user_id == user_id,
        User.id == WorkspaceMember.user_id,
        User.is_active.is_(True),
    )
    group_match = exists().where(
        WorkspaceGroup.workspace_id == workspace_id,
        WorkspaceGroupMember.group_id == WorkspaceGroup.id,
        WorkspaceGroupMember.user_id == user_id,
        BatchStep.assigned_group_ids.bool_op("?")(cast(WorkspaceGroup.id, String)),
    )
    return active & or_(
        BatchStep.assigned_user_ids.bool_op("?")(str(user_id)), group_match
    )


def eligible_users(
    db: Session,
    workspace_id: UUID,
    users: list[UUID],
    groups: list[UUID],
) -> set[UUID]:
    grouped = (
        select(WorkspaceGroupMember.user_id)
        .join(WorkspaceGroup, WorkspaceGroupMember.group_id == WorkspaceGroup.id)
        .where(
            WorkspaceGroup.workspace_id == workspace_id, WorkspaceGroup.id.in_(groups)
        )
    )
    return set(
        db.scalars(
            select(WorkspaceMember.user_id)
            .join(User, User.id == WorkspaceMember.user_id)
            .where(
                WorkspaceMember.workspace_id == workspace_id,
                User.is_active.is_(True),
                or_(User.id.in_(users), User.id.in_(grouped)),
            )
        )
    )


def validate_assignment(
    db: Session, workspace_id: UUID, assignment: StepAssignment
) -> None:
    users, groups = assignment.assigned_user_ids, assignment.assigned_group_ids
    valid_groups = set(
        db.scalars(
            select(WorkspaceGroup.id).where(
                WorkspaceGroup.workspace_id == workspace_id,
                WorkspaceGroup.id.in_(groups),
            )
        )
    )
    direct = set(
        db.scalars(
            select(WorkspaceMember.user_id)
            .join(User, User.id == WorkspaceMember.user_id)
            .where(
                WorkspaceMember.workspace_id == workspace_id,
                User.is_active.is_(True),
                User.id.in_(users),
            )
            .with_for_update(read=True, of=WorkspaceMember)
        )
    )
    if (
        valid_groups != set(groups)
        or direct != set(users)
        or not eligible_users(db, workspace_id, users, groups)
    ):
        raise WorkflowError(
            422,
            WorkflowErrorCode.INVALID_STEP_CONFIG,
            "Assign active workspace members or valid groups",
        )


def get_eligible_user_ids_for_step(
    db: Session, workspace_id: UUID, step: BatchStep
) -> set[UUID]:
    return eligible_users(
        db,
        workspace_id,
        [UUID(u) for u in step.assigned_user_ids],
        [UUID(g) for g in step.assigned_group_ids],
    )


def revoke_ineligible_assignments(
    db: Session, workspace_id: UUID, step: BatchStep
) -> None:
    """Keep overlapping grants and drafts. Only touch open work on this step."""
    eligible = get_eligible_user_ids_for_step(db, workspace_id, step)
    now = _utcnow()
    active = (
        StepAttempt.workspace_id == workspace_id,
        StepAttempt.step_id == step.id,
        StepAttempt.status.in_(
            (StepAttemptStatus.READY.value, StepAttemptStatus.IN_PROGRESS.value)
        ),
    )
    db.execute(
        update(StepAttempt)
        .where(
            *active,
            StepAttempt.status == StepAttemptStatus.IN_PROGRESS.value,
            StepAttempt.lease_holder_id.not_in(eligible),
        )
        .values(
            status=StepAttemptStatus.READY.value,
            lease_holder_id=None,
            lease_expires_at=None,
            lease_generation=StepAttempt.lease_generation + 1,
            updated_at=now,
        )
    )
    db.execute(
        update(StepAttempt)
        .where(
            *active,
            StepAttempt.designated_user_id.is_not(None),
            StepAttempt.designated_user_id.not_in(eligible),
        )
        .values(designated_user_id=None, updated_at=now)
    )
    db.execute(
        update(StepReservation)
        .where(
            StepReservation.attempt_id.in_(select(StepAttempt.id).where(*active)),
            StepReservation.released_at.is_(None),
            StepReservation.user_id.not_in(eligible),
        )
        .values(released_at=now)
    )


def remove_group_member(
    db: Session, workspace_id: UUID, group_id: UUID, user_id: UUID
) -> WorkspaceGroupResponse:
    group = db.scalar(
        select(WorkspaceGroup).where(
            WorkspaceGroup.id == group_id, WorkspaceGroup.workspace_id == workspace_id
        )
    )
    if group is None:
        raise WorkflowError(
            404, WorkflowErrorCode.GROUP_NOT_FOUND, "Workspace group not found"
        )

    db.execute(
        delete(WorkspaceGroupMember).where(
            WorkspaceGroupMember.group_id == group.id,
            WorkspaceGroupMember.user_id == user_id,
        )
    )
    db.flush()
    affected = (
        select(BatchStep)
        .join(Batch)
        .where(
            Batch.workspace_id == workspace_id,
            BatchStep.assigned_group_ids.bool_op("?")(str(group.id)),
        )
        .order_by(BatchStep.id)
        .with_for_update(of=BatchStep)
    )
    for step in db.scalars(affected):
        revoke_ineligible_assignments(db, workspace_id, step)
    db.commit()
    return _to_group_response(db, group)
