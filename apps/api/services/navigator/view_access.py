"""Validate a page pointer on every boundary, including history replay."""

from uuid import UUID

from sqlalchemy import Select, func, select, or_

from apps.api.db.display_ids import display_number
from apps.api.db.models.access import WorkspaceMember
from apps.api.db.models.datasets import (
    Dataset,
    DatasetVersion,
    DatasetMember,
    VersionMember,
)
from apps.api.db.models.evaluation import Model, ModelVersion
from apps.api.db.models.jobs import BackgroundJob
from apps.api.db.models.runner import Runner, RunnerVersion
from apps.api.db.models.templates import Batch, Project, Template, TemplateVersion
from apps.api.db.models.workflow import BatchStep, SourceItem, StepAttempt
from apps.api.enums.navigator import Destination as D
from apps.api.enums.templates import TemplateOwnership
from apps.api.schemas.navigator_views import (
    PageContext,
    RegistryFocus,
    TableFocus,
    CompareFocus,
    DesignerFocus,
    ReportFocus,
    PipelineFocus,
    ProjectFocus,
    ObjectFocus,
    ExportsFocus,
    EvaluationFormFocus,
)
from apps.api.services.datasets.folders import get_accessible_folder_ids
from apps.api.services.jobs.enqueue import workspace_scope_key
from apps.api.services.navigator import tables
from apps.api.services.navigator.resources import lease_filter, version_visible
from apps.api.services.navigator.scope import Scope


def registry_rows(
    ws: UUID, model: type[Model] | type[Runner], query: str
) -> Select[tuple[UUID, str]]:
    records = select(model.id, model.name).where(model.workspace_id == ws)
    term = query.strip().lower()
    if term:
        records = records.where(
            or_(
                model.display_id == display_number(term),
                func.lower(model.name).contains(term, autoescape=True),
                func.lower(model.description).contains(term, autoescape=True),
            )
        )
    return records


def allowed(scope: Scope, page: PageContext, *, replay: bool = False) -> bool:
    db, ws, f = scope.db, scope.workspace_id, page.focus
    if (
        page.page not in scope.allowed
        or page.version_id
        and not version_visible(scope, page.version_id)
    ):
        return False
    if isinstance(f, TableFocus):
        return tables.visible(scope, f, replay)
    if isinstance(f, CompareFocus):
        return tables.comparison(scope, f)
    if isinstance(f, ReportFocus) and f.samples:
        return bool(
            page.task_id
            and page.attempt_id
            and tables.samples(scope, page.task_id, page.attempt_id, f.samples, replay)
        )
    if isinstance(f, PipelineFocus) and f.node:
        return bool(
            page.task_id
            and page.attempt_id
            and tables.attempts(scope, [(page.task_id, page.attempt_id)])
        )
    if isinstance(f, DesignerFocus):
        if not f.template_id:
            return True
        f = ObjectFocus(
            view="template", object_id=f.template_id, template_version_id=f.version_id
        )
    if isinstance(f, EvaluationFormFocus):
        if f.dataset_version_id and not db.scalar(
            select(DatasetVersion.id)
            .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
            .where(
                DatasetVersion.id == f.dataset_version_id,
                DatasetVersion.workspace_id == ws,
                Dataset.workspace_id == ws,
                DatasetVersion.purpose == "test",
                Dataset.folder_id.in_(get_accessible_folder_ids(db, ws, scope.user_id)),
            )
        ):
            return False
        if f.runner_version_id and not db.scalar(
            select(RunnerVersion.id)
            .join(Runner, Runner.id == RunnerVersion.runner_id)
            .where(
                RunnerVersion.id == f.runner_version_id,
                RunnerVersion.workspace_id == ws,
                Runner.workspace_id == ws,
                RunnerVersion.status == "published",
            )
        ):
            return False
        if f.model_version_id and not db.scalar(
            select(ModelVersion.id)
            .join(Model, Model.id == ModelVersion.model_id)
            .where(
                ModelVersion.id == f.model_version_id,
                ModelVersion.workspace_id == ws,
                Model.workspace_id == ws,
            )
        ):
            return False
        return True
    if isinstance(f, ProjectFocus):
        if not db.scalar(
            select(Project.id).where(
                Project.id == f.project_id, Project.workspace_id == ws
            )
        ):
            return False
        batches = select(Batch.id).where(
            Batch.workspace_id == ws, Batch.project_id == f.project_id
        )
        if f.batch_id:
            batches = batches.where(Batch.id == f.batch_id)
            if not db.scalar(batches):
                return False
        if f.user_id and not db.scalar(
            select(WorkspaceMember.id).where(
                WorkspaceMember.workspace_id == ws, WorkspaceMember.user_id == f.user_id
            )
        ):
            return False
        if f.step_id and not db.scalar(
            select(BatchStep.id).where(
                BatchStep.id == f.step_id, BatchStep.batch_id.in_(batches)
            )
        ):
            return False
        if f.source_id and not db.scalar(
            select(SourceItem.id).where(
                SourceItem.workspace_id == ws,
                SourceItem.id == f.source_id,
                SourceItem.batch_id.in_(batches),
            )
        ):
            return False
        if f.annotation_id:
            stmt = select(StepAttempt.id).where(
                StepAttempt.workspace_id == ws,
                StepAttempt.id == f.annotation_id,
                StepAttempt.batch_id.in_(batches),
            )
            if f.step_id:
                stmt = stmt.where(StepAttempt.step_id == f.step_id)
            return db.scalar(stmt) is not None
    elif isinstance(f, RegistryFocus) and (f.window.rows or f.window.bound):
        model = Runner if f.view == "runners" else Model
        if not replay:
            window = f.window
            current = registry_rows(ws, model, window.query).order_by(
                model.created_at, model.id
            )
            current = current.offset((window.number - 1) * window.size).limit(
                window.size
            )
            return list(db.scalars(current)) == window.rows
        # History retains its original order. Recheck ownership even after a reorder.
        return set(
            db.scalars(
                select(model.id).where(
                    model.workspace_id == ws, model.id.in_(f.window.rows)
                )
            )
        ) == set(f.window.rows)
    elif isinstance(f, ObjectFocus):
        key = f.object_id
        if f.view == "job":
            return (
                db.scalar(
                    select(BackgroundJob.id).where(
                        BackgroundJob.id == key,
                        BackgroundJob.scope_key == workspace_scope_key(ws),
                    )
                )
                is not None
            )
        if f.view == "annotation":
            return (
                db.scalar(
                    select(StepAttempt.id).where(
                        StepAttempt.id == key,
                        StepAttempt.workspace_id == ws,
                        lease_filter(scope),
                    )
                )
                is not None
            )
        if f.view == "template":
            if f.template_version_id and not db.scalar(
                select(TemplateVersion.id).where(
                    TemplateVersion.template_id == key,
                    TemplateVersion.id == f.template_version_id,
                )
            ):
                return False
            return (
                db.scalar(
                    select(Template.id).where(
                        Template.id == key,
                        or_(
                            Template.workspace_id == ws,
                            Template.ownership == TemplateOwnership.SYSTEM,
                        ),
                    )
                )
                is not None
            )
        if f.view == "dag":
            runner = select(Runner.id).where(
                Runner.id == key, Runner.workspace_id == ws
            )
            if f.runner_version_id:
                runner = runner.join(
                    RunnerVersion, RunnerVersion.runner_id == Runner.id
                ).where(
                    RunnerVersion.workspace_id == ws,
                    RunnerVersion.id == f.runner_version_id,
                )
            return db.scalar(runner) is not None
        folders = get_accessible_folder_ids(db, ws, scope.user_id)
        if f.view == "folder":
            return key in folders
        stmt_ds = select(Dataset.id).where(
            Dataset.workspace_id == ws,
            Dataset.id == key,
            Dataset.folder_id.in_(folders),
        )
        if page.version_id:
            stmt_ds = stmt_ds.join(
                DatasetVersion, DatasetVersion.dataset_id == Dataset.id
            ).where(DatasetVersion.id == page.version_id)
            if f.source_item_id:
                stmt_ds = stmt_ds.join(
                    VersionMember, VersionMember.version_id == DatasetVersion.id
                ).where(VersionMember.source_item_id == f.source_item_id)
        elif f.source_item_id:
            stmt_ds = stmt_ds.join(
                DatasetMember, DatasetMember.dataset_id == Dataset.id
            ).where(
                DatasetMember.workspace_id == ws,
                DatasetMember.source_item_id == f.source_item_id,
            )
        return db.scalar(stmt_ds) is not None
    elif isinstance(f, ExportsFocus):
        if f.window.bound or f.window.rows:
            if D.DATASETS not in scope.allowed or D.EXPORTS not in scope.allowed:
                return False
            if not tables.visible(scope, f, replay):
                return False
        return D.EXPORTS in scope.allowed and (
            not f.folder_id
            or f.folder_id in get_accessible_folder_ids(db, ws, scope.user_id)
        )
    return True
