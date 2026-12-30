"""Replay only the ordered IDs that a scoped Web query could return."""

from uuid import UUID

from sqlalchemy import Select, func, or_, select
from apps.api.db.display_ids import display_number
from apps.api.db.models.datasets import Dataset, DatasetVersion, ExportRecord
from apps.api.db.models.access import User, WorkspaceMember
from apps.api.db.models.workflow import SourceItem, WorkspaceGroup
from apps.api.db.models.evaluation import EvaluationTask, EvaluationPrediction
from apps.api.db.models.runner import WorkflowAttempt
from apps.api.db.models.templates import Project, Template
from apps.api.enums.templates import TemplateOwnership
from apps.api.schemas.navigator_views import (
    CompareFocus,
    TableFocus,
    ExportsFocus,
    Window,
)
from apps.api.services.datasets.folders import get_accessible_folder_ids
from apps.api.services.navigator.scope import Scope


def runs(scope: Scope) -> Select[tuple[UUID, UUID | None]]:
    ws = scope.workspace_id
    return (
        select(EvaluationTask.id, EvaluationTask.latest_attempt_id)
        .join(DatasetVersion, DatasetVersion.id == EvaluationTask.dataset_version_id)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .where(
            EvaluationTask.workspace_id == ws,
            DatasetVersion.workspace_id == ws,
            Dataset.workspace_id == ws,
            Dataset.folder_id.in_(
                get_accessible_folder_ids(scope.db, ws, scope.user_id)
            ),
        )
    )


def attempts(scope: Scope, pairs: list[tuple[UUID, UUID]]) -> bool:
    if not pairs:
        return True
    found = scope.db.execute(
        select(WorkflowAttempt.task_id, WorkflowAttempt.id).where(
            WorkflowAttempt.workspace_id == scope.workspace_id,
            WorkflowAttempt.task_id.in_(
                runs(scope).with_only_columns(EvaluationTask.id)
            ),
            WorkflowAttempt.id.in_([attempt for _, attempt in pairs]),
        )
    )
    return {(task, attempt) for task, attempt in found} == set(pairs)


def comparison(scope: Scope, focus: CompareFocus) -> bool:
    if not attempts(scope, [(ref.task_id, ref.attempt_id) for ref in focus.pair]):
        return False
    if focus.sample_id:
        return bool(
            scope.db.scalar(
                select(EvaluationPrediction.id)
                .where(
                    EvaluationPrediction.attempt_id.in_(
                        [ref.attempt_id for ref in focus.pair]
                    ),
                    EvaluationPrediction.source_item_id == focus.sample_id,
                )
                .limit(1)
            )
        )
    return True


def samples(
    scope: Scope, task: UUID, attempt: UUID, window: Window, replay: bool
) -> bool:
    if not attempts(scope, [(task, attempt)]):
        return False
    p = EvaluationPrediction
    stmt = select(p.source_item_id).where(p.attempt_id == attempt, p.run_id == task)
    if replay:
        return set(
            scope.db.scalars(stmt.where(p.source_item_id.in_(window.rows)))
        ) == set(window.rows)
    if window.query:
        q = window.query.strip().lower()
        stmt = stmt.join(SourceItem, SourceItem.id == p.source_item_id).where(
            or_(
                SourceItem.display_id == display_number(q),
                func.lower(p.stable_sample_key).contains(q, autoescape=True),
            )
        )
    return (
        list(
            scope.db.scalars(
                stmt.order_by(p.stable_sample_key)
                .offset((window.number - 1) * window.size)
                .limit(window.size)
            )
        )
        == window.rows
    )


def visible(scope: Scope, focus: TableFocus | ExportsFocus, replay: bool) -> bool:
    window = focus.window
    if not window.bound and not window.rows:
        return True
    ws = scope.workspace_id
    q = window.query.strip().lower()
    offset = (window.number - 1) * window.size
    if isinstance(focus, ExportsFocus):
        folders = get_accessible_folder_ids(scope.db, ws, scope.user_id)
        exports = (
            select(ExportRecord.id)
            .join(DatasetVersion, DatasetVersion.id == ExportRecord.dataset_version_id)
            .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
            .where(
                ExportRecord.workspace_id == ws,
                DatasetVersion.workspace_id == ws,
                Dataset.workspace_id == ws,
                Dataset.folder_id.in_(folders),
            )
        )
        if focus.folder_id:
            exports = exports.where(Dataset.folder_id == focus.folder_id)
        if replay:
            return set(
                scope.db.scalars(exports.where(ExportRecord.id.in_(window.rows)))
            ) == set(window.rows)
        if q:
            exports = exports.outerjoin(
                User, User.id == ExportRecord.requested_by
            ).where(
                or_(
                    ExportRecord.display_id == display_number(q),
                    func.lower(ExportRecord.recipe_name).contains(q, autoescape=True),
                    func.lower(User.username).contains(q, autoescape=True),
                )
            )
        return (
            list(
                scope.db.scalars(
                    exports.order_by(ExportRecord.created_at.desc(), ExportRecord.id)
                    .offset(offset)
                    .limit(window.size)
                )
            )
            == window.rows
        )
    if focus.view == "runs":
        stmt = runs(scope)
        if replay:
            if set(
                scope.db.scalars(stmt.where(EvaluationTask.id.in_(window.rows)))
            ) != set(window.rows):
                return False
            return attempts(
                scope,
                [(t, a) for t, a in zip(window.rows, focus.attempts, strict=True) if a],
            )
        if q:
            stmt = stmt.outerjoin(
                WorkflowAttempt, WorkflowAttempt.id == EvaluationTask.latest_attempt_id
            ).where(
                or_(
                    EvaluationTask.display_id == display_number(q),
                    *(
                        func.lower(column).contains(q, autoescape=True)
                        for column in (
                            EvaluationTask.request_snapshot["dataset_name"].as_string(),
                            EvaluationTask.request_snapshot["model_name"].as_string(),
                            WorkflowAttempt.argo_workflow_name,
                        )
                    )
                )
            )
        result = scope.db.execute(
            stmt.order_by(EvaluationTask.created_at.desc(), EvaluationTask.id)
            .offset(offset)
            .limit(window.size)
        )
        return [(t, a) for t, a in result] == list(
            zip(window.rows, focus.attempts, strict=True)
        )
    if focus.view == "matrix":
        listing = (
            select(User.id)
            .join(WorkspaceMember, WorkspaceMember.user_id == User.id)
            .where(WorkspaceMember.workspace_id == ws)
            .order_by(User.username)
        )
        key = User.id
        number = User.display_id
        name = User.username
    elif focus.view == "groups":
        listing = (
            select(WorkspaceGroup.id)
            .where(WorkspaceGroup.workspace_id == ws)
            .order_by(WorkspaceGroup.name)
        )
        key = WorkspaceGroup.id
        number = WorkspaceGroup.display_id
        name = WorkspaceGroup.name
    elif focus.view == "projects":
        listing = (
            select(Project.id)
            .where(Project.workspace_id == ws)
            .order_by(Project.created_at, Project.id)
        )
        key = Project.id
        number = Project.display_id
        name = Project.name
    else:
        listing = (
            select(Template.id)
            .where(
                or_(
                    Template.workspace_id == ws,
                    Template.ownership == TemplateOwnership.SYSTEM,
                )
            )
            .order_by(Template.ownership, Template.created_at, Template.id)
        )
        key = Template.id
        number = Template.display_id
        name = Template.name
    if replay:
        return set(scope.db.scalars(listing.where(key.in_(window.rows)))) == set(
            window.rows
        )
    if q:
        listing = listing.where(or_(number == display_number(q), func.lower(name).contains(q, autoescape=True)))
    return (
        list(scope.db.scalars(listing.offset(offset).limit(window.size))) == window.rows
    )
