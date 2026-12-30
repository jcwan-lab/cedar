"""Return a bounded task projection, scoped by the selected task type's access policy."""

from uuid import UUID

from sqlalchemy import literal, or_, select
from sqlalchemy.orm import Session

from apps.api.db.display_ids import number_or_name
from apps.api.db.models.datasets import Dataset, DatasetVersion
from apps.api.db.models.evaluation import EvaluationTask
from apps.api.db.models.runner import WorkflowTask
from apps.api.enums.access import ModuleKey
from apps.api.schemas.agent_tools import ListWorkflowTasksInput, ListWorkflowTasksResult, WorkflowTaskSummary
from apps.api.services.access import assert_workspace_module_access
from apps.api.services.agent_tools.permissions import has_module
from apps.api.services.datasets.folders import get_accessible_folder_ids


def list_workflow_tasks(
    db: Session, *, user_id: UUID, request: ListWorkflowTasksInput
) -> ListWorkflowTasksResult:
    # Evaluation is the only admitted type until general tasks have their own visibility policy.
    workspace_id = request.workspace_id
    assert_workspace_module_access(db, user_id, workspace_id, ModuleKey.EVALUATIONS)
    folders = get_accessible_folder_ids(db, workspace_id, user_id)
    if not folders:
        return ListWorkflowTasksResult(items=[], next_offset=None)

    show_version = has_module(db, user_id, workspace_id, ModuleKey.DATASETS)
    extension = EvaluationTask.__table__
    version_id = extension.c.dataset_version_id if show_version else literal(None)
    runner = WorkflowTask.request_snapshot["runner_name"].astext
    model = WorkflowTask.request_snapshot["model_name"].astext
    statement = (
        select(
            WorkflowTask.id.label("task_id"), WorkflowTask.type, WorkflowTask.status,
            WorkflowTask.created_at, WorkflowTask.latest_attempt_id,
            runner.label("runner_name"), model.label("model_name"), version_id.label("dataset_version_id"),
        )
        .select_from(WorkflowTask)
        .join(extension, extension.c.id == WorkflowTask.id)
        .join(DatasetVersion, DatasetVersion.id == extension.c.dataset_version_id)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .where(
            WorkflowTask.workspace_id == workspace_id,
            WorkflowTask.type == request.type,
            DatasetVersion.workspace_id == workspace_id,
            Dataset.workspace_id == workspace_id,
            Dataset.folder_id.in_(folders),
        )
    )
    if request.status:
        statement = statement.where(WorkflowTask.status == request.status.value)
    if request.created_from:
        statement = statement.where(WorkflowTask.created_at >= request.created_from)
    if request.created_before:
        statement = statement.where(WorkflowTask.created_at < request.created_before)
    if request.query:
        names = or_(
            runner.icontains(request.query, autoescape=True),
            model.icontains(request.query, autoescape=True),
        )
        statement = statement.where(number_or_name(request.query, WorkflowTask.display_id, names))

    rows = db.execute(
        statement.order_by(WorkflowTask.created_at.desc(), WorkflowTask.id.desc())
        .offset(request.offset).limit(request.limit + 1)
    ).mappings().all()
    items = [WorkflowTaskSummary.model_validate(row) for row in rows[:request.limit]]
    return ListWorkflowTasksResult(
        items=items, next_offset=request.offset + request.limit if len(rows) > request.limit else None,
    )
