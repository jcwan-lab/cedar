"""Local write previews. Only the Web confirmation endpoint can execute them."""

import json
from datetime import timedelta
from hashlib import sha256
from uuid import UUID, uuid4

from pydantic import TypeAdapter
from sqlalchemy import or_, select, update

from apps.api.core.errors import CedarError
from apps.api.core.storage import get_object_storage
from apps.api.db.base import utcnow
from apps.api.db.models.access import SessionRecord
from apps.api.db.models.datasets import (
    Dataset,
    DatasetFolder,
    DatasetVersion,
    VersionMember,
)
from apps.api.db.models.evaluation import Model, ModelVersion
from apps.api.db.models.navigator import ActionRow, ConversationRow, RunRow
from apps.api.db.models.runner import Runner, RunnerVersion
from apps.api.db.models.templates import Batch, Template, TemplateVersion
from apps.api.db.models.workflow import SourceItem
from apps.api.enums.access import ModuleKey
from apps.api.enums.templates import TemplateOwnership
from apps.api.schemas.navigator import (
    ActionView,
    Confirmation,
    DatasetDraft,
    Draft,
    EvaluationDraft,
    Operation,
    Option,
    Options,
    ProjectDraft,
)
from apps.api.services.access import assert_workspace_module_access
from apps.api.services.datasets.folders import get_accessible_folder_ids
from apps.api.services.datasets.regression import (
    create_dataset,
    validate_dataset_target,
)
from apps.api.services.evaluation.runs import (
    create_evaluation_run,
    validate_evaluation_target,
)
from apps.api.services.navigator.registry import TOOLS, WRITES
from apps.api.services.navigator.scope import Scope, conflict, missing
from apps.api.services.templates import create_project

DRAFT = TypeAdapter(Draft)
OPERATION = TypeAdapter(Operation)
PENDING = "pending_confirmation"


def check(scope: Scope, tool: str, *, writing: bool = True) -> None:
    if (
        tool not in WRITES
        or WRITES[tool] not in scope.allowed
        or (writing and not scope.settings.writes_enabled)
    ):
        raise missing()
    assert_workspace_module_access(
        scope.db, scope.user_id, scope.workspace_id, ModuleKey(WRITES[tool])
    )


def options(
    scope: Scope, tool: Operation, offset: int, dataset: UUID | None = None
) -> Options:
    check(scope, tool)
    db, ws = scope.db, scope.workspace_id
    result = Options()
    folders = get_accessible_folder_ids(db, ws, scope.user_id)
    if tool == "create_dataset":
        result.folders = [
            Option(id=f.id, label=f.name, template_id=f.template_id)
            for f in db.scalars(
                select(DatasetFolder)
                .where(DatasetFolder.workspace_id == ws, DatasetFolder.id.in_(folders))
                .order_by(DatasetFolder.name, DatasetFolder.id)
                .offset(offset)
                .limit(10)
            )
        ]
        result.templates = [
            Option(id=t.id, label=t.name)
            for t in db.scalars(
                select(Template)
                .where(
                    or_(
                        Template.workspace_id == ws,
                        Template.ownership == TemplateOwnership.SYSTEM.value,
                    )
                )
                .order_by(Template.name, Template.id)
                .offset(offset)
                .limit(10)
            )
        ]
    elif tool == "create_evaluation_run":
        visible = (
            select(DatasetVersion, Dataset.name)
            .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
            .where(
                Dataset.workspace_id == ws,
                DatasetVersion.workspace_id == ws,
                Dataset.folder_id.in_(folders),
                DatasetVersion.purpose == "test",
            )
        )
        result.datasets = [
            Option(
                id=v.id,
                label=f"{name} · v{v.version_number}",
                template_id=v.template_id,
            )
            for v, name in db.execute(
                visible.order_by(DatasetVersion.created_at.desc(), DatasetVersion.id)
                .offset(offset)
                .limit(10)
            )
        ]
        if not dataset:
            return result
        selected = db.scalar(visible.where(DatasetVersion.id == dataset))
        if not selected:
            raise missing()
        result.models = [
            Option(id=v.id, label=f"{name} · {v.version_label}", model_id=v.model_id)
            for v, name in db.execute(
                select(ModelVersion, Model.name)
                .join(Model, Model.id == ModelVersion.model_id)
                .where(Model.workspace_id == ws, ModelVersion.workspace_id == ws)
                .order_by(Model.name, ModelVersion.id)
                .offset(offset)
                .limit(10)
            )
        ]
        versions = set(
            db.scalars(
                select(TemplateVersion.version)
                .distinct()
                .join(Batch, Batch.template_version_id == TemplateVersion.id)
                .join(SourceItem, SourceItem.batch_id == Batch.id)
                .join(VersionMember, VersionMember.source_item_id == SourceItem.id)
                .where(VersionMember.version_id == dataset)
            )
        )
        for rv, name in db.execute(
            select(RunnerVersion, Runner.name)
            .join(Runner, Runner.id == RunnerVersion.runner_id)
            .where(
                RunnerVersion.workspace_id == ws,
                Runner.workspace_id == ws,
                RunnerVersion.status == "published",
                RunnerVersion.template_id == selected.template_id,
                or_(
                    RunnerVersion.compatible_template_versions == [],
                    RunnerVersion.compatible_template_versions.contains(
                        sorted(versions)
                    ),
                ),
            )
            .order_by(Runner.name, RunnerVersion.id)
            .offset(offset)
            .limit(10)
        ):
            bound = (rv.resource_preset or {}).get("bound_model_id")
            result.runners.append(
                Option(
                    id=rv.id,
                    label=f"{name} · v{rv.version}",
                    model_id=UUID(str(bound)) if bound else None,
                    inputs=list((rv.input_schema or {}).get("required", [])),
                )
            )
    return result


def labels(scope: Scope, command: Draft) -> dict[str, str]:
    check(scope, command.tool)
    db, ws = scope.db, scope.workspace_id
    if isinstance(command, DatasetDraft):
        db.scalar(
            select(DatasetFolder.id)
            .where(
                DatasetFolder.id == command.folder_id, DatasetFolder.workspace_id == ws
            )
            .with_for_update(read=True)
        )
        template = validate_dataset_target(
            db,
            workspace_id=ws,
            user_id=scope.user_id,
            folder_id=command.folder_id,
            template_id=command.template_id,
        )
        folder = db.scalar(
            select(DatasetFolder).where(
                DatasetFolder.workspace_id == ws, DatasetFolder.id == command.folder_id
            )
        )
        if not folder:
            raise missing()
        return {
            "folder": folder.name,
            "template": template.name,
            "template_id": str(template.id),
        }
    if isinstance(command, EvaluationDraft):
        if len(command.model_dump_json().encode()) > 12000:
            raise CedarError(422, "navigator.input_size", "Reduce evaluation inputs")
        t = validate_evaluation_target(
            db,
            workspace_id=ws,
            actor_user_id=scope.user_id,
            **command.model_dump(exclude={"tool"}),
        )
        return {
            "dataset": f"{t.dataset.name} · v{t.version.version_number}",
            "runner": f"{t.runner.name} · v{t.runner_version.version}",
            "model": f"{t.model.name} · {t.model_version.version_label}",
            "manifest": t.version.manifest_digest,
            "runner_digest": t.runner_version.spec_digest,
        }
    return {}


def digest(row: ActionRow, fields: dict[str, str]) -> str:
    value = [
        str(row.workspace_id),
        str(row.member_id),
        str(row.id),
        str(row.session_id),
        row.tool,
        row.tool_version,
        row.version,
        row.expires_at.timestamp(),
        row.payload,
        fields,
    ]
    return sha256(
        json.dumps(value, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def prepare(scope: Scope, run: RunRow, command: Draft, version: int) -> UUID:
    data = labels(scope, command)
    row = ActionRow(
        id=uuid4(),
        conversation_id=run.conversation_id,
        run_id=run.id,
        member_id=scope.member_id,
        workspace_id=scope.workspace_id,
        session_id=scope.auth.session_id,
        tool=command.tool,
        tool_version=TOOLS[command.tool].version,
        version=version,
        payload=command.model_dump(mode="json"),
        execution_key=uuid4(),
        state=PENDING,
        expires_at=utcnow() + timedelta(minutes=10),
    )
    row.fingerprint = digest(row, data)
    scope.db.add(row)
    scope.db.flush()
    return row.id


def invalidate(scope: Scope, cid: UUID) -> None:
    scope.db.execute(
        update(ActionRow)
        .where(ActionRow.conversation_id == cid, ActionRow.state == PENDING)
        .values(state="stale", payload=None)
    )


def view(row: ActionRow, fields: dict[str, str]) -> ActionView:
    return ActionView(
        id=row.id,
        tool=OPERATION.validate_python(row.tool),
        state=row.state,
        confirmation=Confirmation(
            version=row.version,
            fingerprint=row.fingerprint,
            execution_key=row.execution_key,
        ),
        parameters=DRAFT.validate_python(row.payload) if row.state == PENDING else None,
        labels=fields if row.state == PENDING else {},
        expires_at=row.expires_at,
        resource_id=row.resource_id if row.state == "succeeded" else None,
        attempt_id=row.attempt_id,
    )


def execute(scope: Scope, row: ActionRow, command: Draft) -> None:
    db = scope.db
    if isinstance(command, ProjectDraft):
        row.resource_id = create_project(
            db,
            workspace_id=scope.workspace_id,
            actor_user_id=scope.user_id,
            name=command.name,
            description=command.description,
            commit=False,
        ).id
    elif isinstance(command, DatasetDraft):
        row.resource_id = create_dataset(
            db,
            workspace_id=scope.workspace_id,
            user_id=scope.user_id,
            commit=False,
            **command.model_dump(exclude={"tool"}),
        ).id
    else:
        run = create_evaluation_run(
            db,
            workspace_id=scope.workspace_id,
            actor_user_id=scope.user_id,
            commit=False,
            reserved_run_id=row.id,
            **command.model_dump(exclude={"tool"}),
        )
        row.resource_id = run.id
        if run.latest_attempt is None:
            raise conflict()
        row.attempt_id = run.latest_attempt.id
    row.state = "succeeded"
    row.payload = None


def review(
    scope: Scope,
    cid: UUID,
    aid: UUID,
    approval: Confirmation | None = None,
    *,
    cancel: bool = False,
) -> ActionView:
    db = scope.db
    # Same lock order for confirm, navigation, cancellation and conversation removal.
    db.scalar(
        select(SessionRecord)
        .where(SessionRecord.id == scope.auth.session_id)
        .with_for_update()
    )
    scope = scope.refresh()
    thread = db.scalar(
        select(ConversationRow)
        .where(ConversationRow.id == cid, ConversationRow.member_id == scope.member_id)
        .with_for_update()
    )
    if not thread:
        raise missing()
    row = db.scalar(
        select(ActionRow)
        .where(
            ActionRow.id == aid,
            ActionRow.conversation_id == cid,
            ActionRow.workspace_id == scope.workspace_id,
            ActionRow.member_id == scope.member_id,
        )
        .with_for_update()
    )
    if not row:
        raise missing()
    if WRITES.get(row.tool) not in scope.allowed and row.state == PENDING:
        row.state = "stale"
        row.payload = None
        db.commit()
        raise missing()
    check(scope, row.tool, writing=False)
    if approval and (
        approval.version != row.version
        or approval.fingerprint != row.fingerprint
        or approval.execution_key != row.execution_key
    ):
        raise conflict()
    if row.state != "pending_confirmation":
        if row.state == "outcome_unknown" and row.tool == "create_evaluation_run":
            # The outbox, task and first attempt are committed together. Only a matching
            # committed task for this reserved id is proof of successful submission.
            from apps.api.db.models.evaluation import EvaluationTask
            from apps.api.db.models.runner import WorkflowAttempt

            attempt = db.scalar(
                select(WorkflowAttempt.id)
                .join(EvaluationTask, EvaluationTask.id == WorkflowAttempt.task_id)
                .where(
                    EvaluationTask.workspace_id == scope.workspace_id,
                    EvaluationTask.id == row.id,
                    EvaluationTask.requested_by == scope.user_id,
                    WorkflowAttempt.attempt_number == 1,
                )
            )
            if attempt:
                row.resource_id, row.attempt_id, row.state = (
                    row.id,
                    attempt,
                    "succeeded",
                )
                db.commit()
        if row.state == "succeeded" and row.tool != "create_project":
            folders = get_accessible_folder_ids(db, scope.workspace_id, scope.user_id)
            if row.tool == "create_dataset":
                if not db.scalar(
                    select(Dataset.id).where(
                        Dataset.id == row.resource_id,
                        Dataset.workspace_id == scope.workspace_id,
                        Dataset.folder_id.in_(folders),
                    )
                ):
                    raise missing()
            else:
                from apps.api.services.evaluation.reports import load_authorized_run

                load_authorized_run(
                    db,
                    workspace_id=scope.workspace_id,
                    user_id=scope.user_id,
                    run_id=row.resource_id,
                )
        return view(row, {})
    if row.session_id != scope.auth.session_id:
        raise missing()
    # The manifest may survive a worker exit that rolled back the SQL transaction.
    # Check before returning a pending preview, cancelling, or accepting any replay.
    if row.tool == "create_evaluation_run":
        key = f"workspaces/{scope.workspace_id}/evaluations/{row.id}/input.json"
        try:
            uploaded = get_object_storage().head_object(key) is not None
        except Exception:
            raise CedarError(
                503,
                "navigator.storage_unavailable",
                "Cannot verify the original manifest",
            ) from None
        if uploaded:
            row.state = "outcome_unknown"
            row.payload = None
            db.commit()
            return view(row, {})
    if cancel:
        row.state = "cancelled"
    elif row.expires_at <= utcnow():
        row.state = "expired"
    elif (
        thread.version != row.version
        or row.tool_version != TOOLS[row.tool].version
        or not scope.settings.writes_enabled
    ):
        row.state = "stale"
    fields: dict[str, str] = {}
    if row.state == PENDING:
        command = DRAFT.validate_python(row.payload)
        try:
            fields = labels(scope, command)
        except CedarError:
            row.state = "stale"
        if digest(row, fields) != row.fingerprint:
            row.state = "stale"
        if approval and row.state == PENDING:
            if row.expires_at <= utcnow():
                row.state = "expired"
                row.payload = None
                db.commit()
                return view(row, {})
            row.confirmed_at = utcnow()
            # A failed database transaction after storage upload must never cause an automatic second upload.
            try:
                with db.begin_nested():
                    execute(scope, row, command)
            except Exception:
                row.state = (
                    "outcome_unknown"
                    if isinstance(command, EvaluationDraft)
                    else "failed"
                )
    if row.state != PENDING:
        row.payload = None
    response = view(row, fields)
    db.commit()
    return response
