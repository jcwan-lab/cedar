"""Workspace personnel groups and project role bindings (W4)."""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from apps.api.core.errors import AccessError, TemplateError, WorkflowError
from apps.api.db.models.access import User, WorkspaceMember
from apps.api.db.models.templates import Batch, Project
from apps.api.db.models.workflow import (
    BatchStep,
    ProjectGroupRole,
    ProjectMemberRole,
    StepAttempt,
    StepReservation,
    WorkspaceGroup,
    WorkspaceGroupMember,
)
from apps.api.enums.access import AccessErrorCode
from apps.api.enums.templates import TemplateErrorCode
from apps.api.enums.workflow import ProjectRole, StepAttemptStatus, WorkflowErrorCode
from apps.api.schemas.workflow import ProjectRolesResponse, WorkspaceGroupResponse


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _to_group_response(db: Session, group: WorkspaceGroup) -> WorkspaceGroupResponse:
    members = list(
        db.scalars(
            select(WorkspaceGroupMember.user_id).where(WorkspaceGroupMember.group_id == group.id)
        ).all()
    )
    projects = list(
        db.scalars(
            select(ProjectGroupRole.project_id).where(ProjectGroupRole.group_id == group.id).distinct()
        ).all()
    )
    return WorkspaceGroupResponse(
        id=group.id,
        workspace_id=group.workspace_id,
        name=group.name,
        member_user_ids=members,
        bound_project_ids=projects,
    )


def create_workspace_group(db: Session, workspace_id: UUID, name: str) -> WorkspaceGroupResponse:
    group = WorkspaceGroup(workspace_id=workspace_id, name=name.strip())
    db.add(group)
    db.commit()
    return _to_group_response(db, group)


def rename_workspace_group(db: Session, workspace_id: UUID, group_id: UUID, name: str) -> WorkspaceGroupResponse:
    group = db.scalar(
        select(WorkspaceGroup).where(WorkspaceGroup.id == group_id, WorkspaceGroup.workspace_id == workspace_id)
    )
    if group is None:
        raise WorkflowError(404, WorkflowErrorCode.GROUP_NOT_FOUND, "Workspace group not found")
    group.name = name.strip()
    db.commit()
    return _to_group_response(db, group)


def list_workspace_groups(db: Session, workspace_id: UUID) -> list[WorkspaceGroupResponse]:
    groups = list(
        db.scalars(
            select(WorkspaceGroup).where(WorkspaceGroup.workspace_id == workspace_id).order_by(WorkspaceGroup.name.asc())
        ).all()
    )
    return [_to_group_response(db, g) for g in groups]


def add_group_member(db: Session, workspace_id: UUID, group_id: UUID, user_id: UUID) -> WorkspaceGroupResponse:
    group = db.scalar(
        select(WorkspaceGroup).where(WorkspaceGroup.id == group_id, WorkspaceGroup.workspace_id == workspace_id)
    )
    if group is None:
        raise WorkflowError(404, WorkflowErrorCode.GROUP_NOT_FOUND, "Workspace group not found")

    ws_member = db.scalar(
        select(WorkspaceMember.id).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if ws_member is None:
        raise AccessError(404, AccessErrorCode.MEMBER_NOT_FOUND, "User is not a member of this workspace")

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


def get_eligible_user_ids_for_step(db: Session, workspace_id: UUID, project_id: UUID, step: BatchStep) -> set[UUID]:
    """Compute deduplicated eligible user IDs for a batch step based on current group/project/workspace state."""
    return eligible_project_role_users(
        db, workspace_id, project_id, ProjectRole(step.allowed_role),
        [UUID(gid) for gid in (step.assigned_group_ids or [])],
    )


def eligible_project_role_users(
    db: Session, workspace_id: UUID, project_id: UUID, role: ProjectRole, assigned_groups: list[UUID],
) -> set[UUID]:

    # Users must be active members of the workspace; explicit project roles (direct or group)
    # grant task participation in My Tasks / claim_next without requiring ModuleKey.PROJECTS admin access.
    valid_ws_users = set(
        db.scalars(
            select(WorkspaceMember.user_id)
            .join(User, User.id == WorkspaceMember.user_id)
            .where(
                WorkspaceMember.workspace_id == workspace_id,
                User.is_active.is_(True),
            )
        ).all()
    )

    if assigned_groups:
        # Only members of selected groups that are bound to the project with this role
        bound_groups = set(
            db.scalars(
                select(ProjectGroupRole.group_id).where(
                    ProjectGroupRole.project_id == project_id,
                    ProjectGroupRole.role == role,
                    ProjectGroupRole.group_id.in_(assigned_groups),
                )
            ).all()
        )
        if not bound_groups:
            return set()
        group_users = set(
            db.scalars(
                select(WorkspaceGroupMember.user_id).where(WorkspaceGroupMember.group_id.in_(bound_groups))
            ).all()
        )
        return group_users & valid_ws_users

    # Unscoped step: direct project role members + all project-bound groups for this role
    direct_users = set(
        db.scalars(
            select(ProjectMemberRole.user_id).where(
                ProjectMemberRole.project_id == project_id,
                ProjectMemberRole.role == role,
            )
        ).all()
    )
    bound_group_ids = set(
        db.scalars(
            select(ProjectGroupRole.group_id).where(
                ProjectGroupRole.project_id == project_id,
                ProjectGroupRole.role == role,
            )
        ).all()
    )
    group_users = (
        set(
            db.scalars(
                select(WorkspaceGroupMember.user_id).where(WorkspaceGroupMember.group_id.in_(bound_group_ids))
            ).all()
        )
        if bound_group_ids
        else set()
    )
    return (direct_users | group_users) & valid_ws_users


def _revoke_ineligible_assignments_for_user(db: Session, workspace_id: UUID, user_id: UUID) -> None:
    """When a user leaves a group, release leases, reservations, and personal designations where no longer eligible."""
    now = _utcnow()
    attempts = list(
        db.execute(
            select(StepAttempt, BatchStep, Batch)
            .join(BatchStep, BatchStep.id == StepAttempt.step_id)
            .join(Batch, Batch.id == StepAttempt.batch_id)
            .where(
                StepAttempt.workspace_id == workspace_id,
                StepAttempt.status.in_((StepAttemptStatus.READY.value, StepAttemptStatus.IN_PROGRESS.value)),
            )
            .with_for_update()
        ).all()
    )

    eligibility_cache: dict[UUID, set[UUID]] = {}
    for attempt, step, batch in attempts:
        if step.id not in eligibility_cache:
            eligibility_cache[step.id] = get_eligible_user_ids_for_step(db, workspace_id, batch.project_id, step)
        if user_id in eligibility_cache[step.id]:
            continue

        # Release active lease (preserve drafts!)
        if attempt.status == StepAttemptStatus.IN_PROGRESS.value and attempt.lease_holder_id == user_id:
            attempt.status = StepAttemptStatus.READY.value
            attempt.lease_holder_id = None
            attempt.lease_expires_at = None
            attempt.lease_generation += 1
            attempt.updated_at = now

        # Clear personal designation so work item does not stall
        if attempt.designated_user_id == user_id:
            attempt.designated_user_id = None
            attempt.updated_at = now

        # Release active reservations for this attempt
        reservations = list(
            db.scalars(
                select(StepReservation).where(
                    StepReservation.attempt_id == attempt.id,
                    StepReservation.user_id == user_id,
                    StepReservation.released_at.is_(None),
                )
            ).all()
        )
        for res in reservations:
            res.released_at = now


def remove_group_member(db: Session, workspace_id: UUID, group_id: UUID, user_id: UUID) -> WorkspaceGroupResponse:
    group = db.scalar(
        select(WorkspaceGroup).where(WorkspaceGroup.id == group_id, WorkspaceGroup.workspace_id == workspace_id)
    )
    if group is None:
        raise WorkflowError(404, WorkflowErrorCode.GROUP_NOT_FOUND, "Workspace group not found")

    db.execute(
        delete(WorkspaceGroupMember).where(
            WorkspaceGroupMember.group_id == group.id,
            WorkspaceGroupMember.user_id == user_id,
        )
    )
    db.flush()
    _revoke_ineligible_assignments_for_user(db, workspace_id, user_id)
    db.commit()
    return _to_group_response(db, group)


def _get_project_roles_response(db: Session, workspace_id: UUID, project_id: UUID) -> ProjectRolesResponse:
    m_rows = list(
        db.scalars(select(ProjectMemberRole).where(ProjectMemberRole.project_id == project_id)).all()
    )
    g_rows = list(
        db.scalars(select(ProjectGroupRole).where(ProjectGroupRole.project_id == project_id)).all()
    )

    def _dedup_count(role: ProjectRole) -> int:
        direct = {r.user_id for r in m_rows if r.role == role.value}
        gids = [r.group_id for r in g_rows if r.role == role.value]
        from_groups = (
            set(
                db.scalars(
                    select(WorkspaceGroupMember.user_id).where(WorkspaceGroupMember.group_id.in_(gids))
                ).all()
            )
            if gids
            else set()
        )
        return len(direct | from_groups)

    return ProjectRolesResponse(
        project_id=project_id,
        member_roles=[{"user_id": str(r.user_id), "role": r.role} for r in m_rows],
        group_roles=[{"group_id": str(r.group_id), "role": r.role} for r in g_rows],
        deduped_annotator_count=_dedup_count(ProjectRole.ANNOTATOR),
        deduped_reviewer_count=_dedup_count(ProjectRole.REVIEWER),
    )


def bind_project_member_role(
    db: Session,
    workspace_id: UUID,
    project_id: UUID,
    user_id: UUID,
    role: ProjectRole,
) -> ProjectRolesResponse:
    project = db.scalar(select(Project).where(Project.id == project_id, Project.workspace_id == workspace_id))
    if project is None:
        raise TemplateError(404, TemplateErrorCode.PROJECT_NOT_FOUND, "Project not found")
    ws_member = db.scalar(
        select(WorkspaceMember.id).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if ws_member is None:
        raise AccessError(404, AccessErrorCode.MEMBER_NOT_FOUND, "User is not a member of this workspace")

    existing = db.scalar(
        select(ProjectMemberRole.id).where(
            ProjectMemberRole.project_id == project_id,
            ProjectMemberRole.user_id == user_id,
            ProjectMemberRole.role == role.value,
        )
    )
    if existing is None:
        db.add(ProjectMemberRole(project_id=project_id, user_id=user_id, role=role.value))
        db.commit()
    return _get_project_roles_response(db, workspace_id, project_id)


def bind_project_group_role(
    db: Session,
    workspace_id: UUID,
    project_id: UUID,
    group_id: UUID,
    role: ProjectRole,
) -> ProjectRolesResponse:
    project = db.scalar(select(Project).where(Project.id == project_id, Project.workspace_id == workspace_id))
    if project is None:
        raise TemplateError(404, TemplateErrorCode.PROJECT_NOT_FOUND, "Project not found")
    group = db.scalar(
        select(WorkspaceGroup).where(WorkspaceGroup.id == group_id, WorkspaceGroup.workspace_id == workspace_id)
    )
    if group is None:
        raise WorkflowError(404, WorkflowErrorCode.GROUP_NOT_FOUND, "Workspace group not found")

    existing = db.scalar(
        select(ProjectGroupRole.id).where(
            ProjectGroupRole.project_id == project_id,
            ProjectGroupRole.group_id == group_id,
            ProjectGroupRole.role == role.value,
        )
    )
    if existing is None:
        db.add(ProjectGroupRole(project_id=project_id, group_id=group_id, role=role.value))
        db.commit()
    return _get_project_roles_response(db, workspace_id, project_id)


def get_project_roles(db: Session, workspace_id: UUID, project_id: UUID) -> ProjectRolesResponse:
    project = db.scalar(select(Project).where(Project.id == project_id, Project.workspace_id == workspace_id))
    if project is None:
        raise TemplateError(404, TemplateErrorCode.PROJECT_NOT_FOUND, "Project not found")
    return _get_project_roles_response(db, workspace_id, project_id)
