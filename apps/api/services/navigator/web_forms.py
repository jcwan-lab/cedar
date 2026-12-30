"""Adapters for local, confirm-only Web forms. No router dispatch or model-controlled SQL."""

from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
from threading import Lock, Timer
from uuid import UUID

from sqlalchemy import select, func, or_, and_, Select, String
from sqlalchemy.orm import Session

from apps.api.db.base import utcnow
from apps.api.db.models.access import WorkspaceMember
from apps.api.db.models.datasets import (
    Dataset,
    DatasetFolder,
    DatasetFolderMember,
    DatasetMember,
    DatasetVersion,
    ExportRecord,
    ProjectExportTask,
)
from apps.api.db.models.evaluation import Model
from apps.api.db.models.jobs import BackgroundJob
from apps.api.services.jobs.enqueue import workspace_scope_key
from apps.api.db.models.runner import Runner, RunnerVersion
from apps.api.db.models.templates import Project, Batch, Template, TemplateVersion
from apps.api.db.models.workflow import (
    BatchStep,
    StepAttempt,
    StepReservation,
    WorkItem,
    SourceItem,
)
from apps.api.enums.navigator import Destination as D
from apps.api.enums.templates import TemplateOwnership
from apps.api.enums.workflow import DraftModule
from apps.api.schemas.navigator import FormField, Option, LeaseDefaults
from apps.api.schemas import datasets, navigator_extra as x
from apps.api.services import templates, dialogue
from apps.api.services.access import assert_workspace_admin
from apps.api.services.datasets import folders, exports, regression, reviews
from apps.api.services.drafts import DraftKey, load_draft
from apps.api.services.evaluation import registry
from apps.api.core.errors import WorkflowError
from apps.api.services.groups import assigned_step_filter, get_eligible_user_ids_for_step, validate_assignment
from apps.api.services.navigator.controlled import state_digest, require_local
from apps.api.services.navigator.registry import FORMS
from apps.api.services.navigator.scope import Scope, missing, conflict
from apps.api.services.workflow import (
    setup,
    claiming,
    execution,
    project_exports,
    management,
)

ADMIN = {"create_folder", "update_folder", "move_folder"}


def permitted(scope: Scope, tool: str) -> bool:
    if tool in ADMIN:
        return bool(
            scope.db.scalar(
                select(WorkspaceMember.is_workspace_admin).where(
                    WorkspaceMember.id == scope.member_id,
                    WorkspaceMember.workspace_id == scope.workspace_id,
                    WorkspaceMember.user_id == scope.user_id,
                )
            )
        )
    return (
        tool not in ("create_export", "migrate_project_data")
        or D.DATASETS in scope.allowed
    )


# Keep synthetic sample and configuration bodies out of durable chat and action records.
@dataclass(frozen=True)
class Pending:
    expires: datetime
    draft: x.WebCommand
    timer: Timer


_pending: OrderedDict[tuple[UUID, UUID], Pending] = OrderedDict()
_guard = Lock()


def retain(
    session: UUID, action: UUID, expires: datetime, command: x.WebCommand
) -> dict[str, str]:
    with _guard:
        for key in [k for k, v in _pending.items() if v.expires <= utcnow()]:
            _pending.pop(key)
        if len(_pending) >= 64:
            raise conflict()
        timer = Timer(
            max(0, (expires - utcnow()).total_seconds()),
            discard,
            args=(session, action),
        )
        timer.daemon = True
        _pending[session, action] = Pending(
            expires, command.model_copy(deep=True), timer
        )
        timer.start()
    return {"digest": state_digest(command.model_dump(mode="json"))}


def restore(session: UUID, action: UUID) -> x.WebCommand | None:
    with _guard:
        stored = _pending.get((session, action))
        if stored and stored.expires > utcnow():
            return stored.draft
        _pending.pop((session, action), None)
        return None


def discard(session: UUID, action: UUID) -> None:
    with _guard:
        item = _pending.pop((session, action), None)
        if item:
            item.timer.cancel()


type Choices = Select[tuple[UUID, str]]


def choices(scope: Scope, target: str) -> Choices:
    ws, user = scope.workspace_id, scope.user_id
    if target == "workspace":
        return select(
            WorkspaceMember.workspace_id,
            func.concat("Workspace ", WorkspaceMember.workspace_id.cast(String)),
        ).where(WorkspaceMember.id == scope.member_id)
    if target == "project":
        return select(Project.id, Project.name).where(Project.workspace_id == ws)
    if target == "batch":
        return (
            select(Batch.id, func.concat(Project.name, " / ", Batch.name))
            .join(Project, Project.id == Batch.project_id)
            .where(Batch.workspace_id == ws, Project.workspace_id == ws)
        )
    if target in ("step", "queue", "release"):
        return (
            select(BatchStep.id, func.concat(Batch.name, " / ", BatchStep.name))
            .join(Batch, Batch.id == BatchStep.batch_id)
            .where(Batch.workspace_id == ws, assigned_step_filter(ws, user) if target != "step" else True)
        )
    if target == "work":
        return (
            select(
                WorkItem.id,
                func.concat(Batch.name, " / ", SourceItem.stable_sample_key),
            )
            .join(Batch, Batch.id == WorkItem.batch_id)
            .join(SourceItem, SourceItem.id == WorkItem.source_item_id)
            .where(
                WorkItem.workspace_id == ws,
                Batch.workspace_id == ws,
                SourceItem.batch_id == Batch.id,
                SourceItem.workspace_id == ws,
                WorkItem.lifecycle == "active",
            )
        )
    if target in ("reserved", "ready", "active"):
        stmt = (
            select(
                StepAttempt.id,
                func.concat(
                    Batch.name,
                    " / ",
                    BatchStep.name,
                    " / ",
                    SourceItem.stable_sample_key,
                    " #",
                    StepAttempt.round,
                ),
            )
            .select_from(StepAttempt)
            .join(BatchStep, BatchStep.id == StepAttempt.step_id)
            .join(Batch, Batch.id == StepAttempt.batch_id)
            .join(WorkItem, WorkItem.id == StepAttempt.work_item_id)
            .join(SourceItem, SourceItem.id == WorkItem.source_item_id)
            .where(
                StepAttempt.workspace_id == ws,
                WorkItem.workspace_id == ws,
                Batch.workspace_id == ws,
                SourceItem.workspace_id == ws,
                BatchStep.batch_id == Batch.id,
                SourceItem.batch_id == Batch.id,
                WorkItem.lifecycle == "active",
                StepAttempt.status.in_(("ready", "in_progress")),
            )
        )
        if target == "reserved":
            return stmt.join(
                StepReservation, StepReservation.attempt_id == StepAttempt.id
            ).where(
                StepReservation.user_id == user,
                StepReservation.released_at.is_(None),
                StepReservation.expires_at > utcnow(),
                StepAttempt.status == "ready",
            )
        if target == "active":
            return stmt.where(
                StepAttempt.lease_holder_id == user,
                StepAttempt.status == "in_progress",
                StepAttempt.lease_expires_at > utcnow(),
            )
        return stmt
    if target == "folder":
        return select(DatasetFolder.id, DatasetFolder.name).where(
            DatasetFolder.workspace_id == ws
        )
    if target in ("dataset", "train"):
        allowed = folders.get_accessible_folder_ids(scope.db, ws, user)
        if target == "train":
            return (
                select(
                    DatasetVersion.id,
                    func.concat(Dataset.name, " v", DatasetVersion.version_number),
                )
                .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
                .where(
                    DatasetVersion.workspace_id == ws,
                    Dataset.workspace_id == ws,
                    DatasetVersion.purpose == "train",
                    Dataset.folder_id.in_(allowed),
                )
            )
        return select(Dataset.id, Dataset.name).where(
            Dataset.workspace_id == ws, Dataset.folder_id.in_(allowed)
        )
    if target == "template":
        return select(Template.id, Template.name).where(
            Template.workspace_id == ws, Template.ownership != TemplateOwnership.SYSTEM
        )
    if target == "template_version":
        return (
            select(
                TemplateVersion.id,
                func.concat(Template.name, " v", TemplateVersion.version),
            )
            .join(Template, Template.id == TemplateVersion.template_id)
            .where(
                Template.workspace_id == ws,
                Template.ownership != TemplateOwnership.SYSTEM,
                TemplateVersion.status == "draft",
            )
        )
    if target == "runner":
        return select(Runner.id, Runner.name).where(Runner.workspace_id == ws)
    if target == "runner_version":
        return (
            select(
                RunnerVersion.id, func.concat(Runner.name, " v", RunnerVersion.version)
            )
            .join(Runner, Runner.id == RunnerVersion.runner_id)
            .where(
                Runner.workspace_id == ws,
                RunnerVersion.workspace_id == ws,
                RunnerVersion.status == "draft",
            )
        )
    if target == "model":
        return select(Model.id, Model.name).where(Model.workspace_id == ws)
    raise missing()


def eligible(scope: Scope, target: str, key: UUID) -> bool:
    if target not in ("queue", "release", "active", "reserved"):
        return True
    step_id = (
        key
        if target in ("queue", "release")
        else scope.db.scalar(
            select(StepAttempt.step_id).where(
                StepAttempt.id == key, StepAttempt.workspace_id == scope.workspace_id
            )
        )
    )
    step = scope.db.get(BatchStep, step_id) if step_id else None
    batch = scope.db.get(Batch, step.batch_id) if step else None
    return bool(
        step
        and batch
        and batch.workspace_id == scope.workspace_id
        and scope.user_id
        in get_eligible_user_ids_for_step(
            scope.db, scope.workspace_id, step
        )
    )


def fields(tool: str) -> list[FormField]:
    # Only expose editable top-level fields. Pydantic validates nested objects on receipt.
    model = FORMS[tool].request.model_fields["params"].annotation
    if not isinstance(model, type) or not issubclass(model, x.CedarInputSchema):
        raise missing()
    schema = model.model_json_schema()
    result: list[FormField] = []
    for name, item in schema["properties"].items():
        if (
            name in ("media_assets", "preview_only")
            or "const" in item
            or item.get("type") == "null"
        ):
            continue
        field = item.get("anyOf", [item])[0]
        if "$ref" in field:
            field = schema["$defs"][field["$ref"].rsplit("/", 1)[-1]]
        typ = field.get("type")
        initial = item.get("default")
        result.append(
            FormField(
                name=name,
                kind="uuid"
                if field.get("format") == "uuid"
                else "json"
                if typ in ("object", "array")
                else "integer"
                if typ == "integer"
                else "boolean"
                if typ == "boolean"
                else "text",
                choices=field.get("enum", []),
                required=name in schema.get("required", []) and name != "new_parent_id",
                initial=""
                if initial is None
                else str(initial).lower()
                if isinstance(initial, bool)
                else str(initial),
            )
        )
    return result


def options(scope: Scope, tool: str, offset: int) -> list[Option]:
    require_local(scope)
    if not permitted(scope, tool):
        raise missing()
    target = FORMS[tool].target
    stmt = choices(scope, target)
    out: list[Option] = []
    for key, label in scope.db.execute(
        stmt.order_by(*reversed(list(stmt.selected_columns))).execution_options(
            yield_per=32
        )
    ):
        if not eligible(scope, target, key):
            continue
        if offset:
            offset -= 1
            continue
        item = Option(id=key, label=label)
        if target == "active":
            attempt = scope.db.get(StepAttempt, key)
            if not attempt or attempt.lease_holder_id != scope.user_id:
                continue
            item.lease = LeaseDefaults(lease_generation=attempt.lease_generation)
            if tool == "save_attempt_draft":
                head = load_draft(scope.db, setup.attempt_draft_key(attempt))
                item.lease.expected_version = head.version if head else 0
        out.append(item)
        if len(out) == 10:
            break
    return out


def snapshot[T](db: Session, model: type[T], key: UUID) -> T:
    row = db.get(model, key, populate_existing=True, with_for_update=True)
    if row is None:
        raise missing()
    return row


def signature(row: object) -> str:
    from sqlalchemy import inspect

    mapper = inspect(type(row))
    return state_digest(*(getattr(row, c.key) for c in mapper.column_attrs))


def release_set(scope: Scope, key: UUID) -> list[UUID]:
    return list(
        scope.db.scalars(
            select(StepAttempt.id)
            .where(
                StepAttempt.step_id == key,
                StepAttempt.workspace_id == scope.workspace_id,
                or_(
                    and_(
                        StepAttempt.status == "in_progress",
                        StepAttempt.lease_holder_id == scope.user_id,
                    ),
                    StepAttempt.id.in_(
                        select(StepReservation.attempt_id).where(
                            StepReservation.user_id == scope.user_id,
                            StepReservation.released_at.is_(None),
                        )
                    ),
                ),
            )
            .order_by(StepAttempt.id)
            .with_for_update()
        )
    )


def move_access(
    scope: Scope, source: UUID, parent: UUID | None, *, directory: bool
) -> str:
    """A move must not make existing data visible to additional non-admins."""
    db, ws = scope.db, scope.workspace_id

    def chain(leaf: UUID | None) -> list[UUID]:
        result: list[UUID] = []
        while leaf:
            if leaf in result:
                raise conflict()
            row = db.scalar(
                select(DatasetFolder)
                .where(DatasetFolder.id == leaf, DatasetFolder.workspace_id == ws)
                .with_for_update()
            )
            if not row:
                raise missing()
            result.append(row.id)
            leaf = row.parent_id
        return result

    before, after = chain(source), chain(parent)
    if directory:
        if source in after:
            raise conflict()
        after.insert(0, source)
    grants: dict[UUID, set[UUID]] = {key: set() for key in before + after}
    for folder, user in db.execute(
        select(DatasetFolderMember.folder_id, DatasetFolderMember.user_id)
        .join(
            WorkspaceMember,
            and_(
                WorkspaceMember.user_id == DatasetFolderMember.user_id,
                WorkspaceMember.workspace_id == ws,
            ),
        )
        .where(
            DatasetFolderMember.workspace_id == ws,
            DatasetFolderMember.folder_id.in_(list(grants)),
            WorkspaceMember.is_workspace_admin.is_(False),
        )
        .with_for_update()
    ):
        grants[folder].add(user)
    old = set.intersection(*(grants[k] for k in before))
    new = set.intersection(*(grants[k] for k in after))
    if not new.issubset(old):
        raise conflict()
    return state_digest(before, after, sorted(old), sorted(new))


def labels(scope: Scope, command: x.WebCommand) -> dict[str, str]:
    require_local(scope)
    db, ws, user, key = scope.db, scope.workspace_id, scope.user_id, command.target_id
    if not permitted(scope, command.tool):
        raise missing()
    if command.tool in ADMIN:
        assert_workspace_admin(db, user, ws)
    target = FORMS[command.tool].target
    stmt = choices(scope, target)
    row = db.execute(
        stmt.where(stmt.selected_columns[0] == key).with_for_update()
    ).one_or_none()
    if not row or not eligible(scope, target, key):
        raise missing()
    fields = {"target": row[1]}
    state: list[object] = [key]
    if target != "workspace":
        model = {
            "project": Project,
            "batch": Batch,
            "step": BatchStep,
            "queue": BatchStep,
            "release": BatchStep,
            "work": WorkItem,
            "active": StepAttempt,
            "reserved": StepAttempt,
            "ready": StepAttempt,
            "folder": DatasetFolder,
            "dataset": Dataset,
            "train": DatasetVersion,
            "template": Template,
            "template_version": TemplateVersion,
            "runner": Runner,
            "runner_version": RunnerVersion,
            "model": Model,
        }[target]
        state.append(signature(snapshot(db, model, key)))
    if isinstance(command, x.UpdateBatchStepDraft) and command.params.assignment is not None:
        try:
            validate_assignment(db, ws, command.params.assignment)
        except WorkflowError:
            raise missing() from None
    if target == "template":
        state.append(
            db.scalar(
                select(func.max(TemplateVersion.version)).where(
                    TemplateVersion.template_id == key
                )
            )
        )
    if target == "runner":
        state.append(
            db.scalar(
                select(func.max(RunnerVersion.version)).where(
                    RunnerVersion.runner_id == key
                )
            )
        )
    if target in ("queue", "step", "release"):
        step = snapshot(db, BatchStep, key)
        state.append(signature(snapshot(db, Batch, step.batch_id)))
        if target == "release":
            owned = release_set(scope, key)
            if not owned:
                raise conflict()
            fields["affected"] = str(len(owned))
            state.extend(
                signature(attempt)
                for attempt in db.scalars(
                    select(StepAttempt)
                    .where(StepAttempt.id.in_(owned))
                    .order_by(StepAttempt.id)
                )
            )
            state.extend(
                signature(reservation)
                for reservation in db.scalars(
                    select(StepReservation)
                    .where(
                        StepReservation.attempt_id.in_(owned),
                        StepReservation.released_at.is_(None),
                    )
                    .order_by(StepReservation.id)
                    .with_for_update()
                )
            )
    if target in ("active", "reserved", "ready"):
        attempt = snapshot(db, StepAttempt, key)
        step = snapshot(db, BatchStep, attempt.step_id)
        batch = snapshot(db, Batch, attempt.batch_id)
        state.append(signature(step))
        if target in ("ready", "reserved"):
            reservations = db.scalars(
                select(StepReservation)
                .where(
                    StepReservation.attempt_id == key,
                    StepReservation.released_at.is_(None),
                )
                .order_by(StepReservation.id)
                .with_for_update()
            )
            state.extend(signature(reservation) for reservation in reservations)
        if isinstance(command, x.AssignAttemptDraft):
            if (
                command.params.user_id
                and command.params.user_id
                not in get_eligible_user_ids_for_step(db, ws, step)
            ):
                raise missing()
        if isinstance(command, (x.SaveAttemptCommand, x.SkipAttemptDraft)):
            execution.assert_active_lease_holder(
                db,
                attempt,
                batch,
                step,
                user,
                command.params.lease_generation,
                utcnow(),
            )
            head = load_draft(db, setup.attempt_draft_key(attempt))
            version = head.version if head else 0
            if (
                isinstance(command, x.SaveAttemptCommand)
                and command.params.expected_version != version
            ):
                raise conflict()
            fields.update(version=str(version), lease=str(attempt.lease_generation))
            state.append(version)
    if target == "work":
        attempts = db.scalars(
            select(StepAttempt)
            .where(StepAttempt.work_item_id == key, StepAttempt.workspace_id == ws)
            .order_by(StepAttempt.id)
            .with_for_update()
        )
        state.extend(signature(a) for a in attempts)
    if target == "batch":
        steps = list(
            db.scalars(
                select(BatchStep)
                .where(BatchStep.batch_id == key)
                .order_by(BatchStep.step_order)
            )
        )
        state.extend(signature(step) for step in steps)
        n = db.scalar(
            select(func.count(SourceItem.id)).where(
                SourceItem.batch_id == key, SourceItem.workspace_id == ws
            )
        )
        state.append(n)
        if isinstance(command, x.ConfigureBatchStepsDraft):
            if n or steps or command.params.steps[0].kind != "annotate":
                raise conflict()
            try:
                for spec in command.params.steps:
                    validate_assignment(db, ws, spec)
            except WorkflowError:
                raise missing() from None
        elif not steps:
            raise conflict()
        if isinstance(command, x.ImportBatchSamplesDraft):
            keys = [item.stable_sample_key for item in command.params.samples]
            if len(set(keys)) != len(keys) or db.scalar(
                select(SourceItem.id)
                .where(
                    SourceItem.workspace_id == ws,
                    SourceItem.batch_id == key,
                    SourceItem.stable_sample_key.in_(keys),
                )
                .limit(1)
            ):
                raise conflict()
            fields["affected"] = str(len(keys))
        if isinstance(command, x.ImportPreannotationsDraft) and (
            command.params.preview_only or command.params.media_assets
        ):
            raise conflict()
    if isinstance(command, (x.CreateProjectExportDraft, x.MigrateProjectDataDraft)):
        if command.params.batch_id:
            batch = snapshot(db, Batch, command.params.batch_id)
            if batch.workspace_id != ws or batch.project_id != key:
                raise missing()
            state.append(signature(batch))
        items = management.get_project_details(
            db,
            workspace_id=ws,
            project_id=key,
            search=(command.params.search or "").strip() or None,
            batch_id=command.params.batch_id,
            status=command.params.status,
        ).items
        state.append(
            state_digest(
                sorted(
                    (
                        str(item.source_item_id),
                        item.current_status,
                        str(item.accepted_revision_id),
                    )
                    for item in items
                )
            )
        )
        fields["affected"] = str(len(items))
        if isinstance(command, x.MigrateProjectDataDraft):
            ds = regression.lock_dataset(db, ws, user, command.params.target_dataset_id)
            revisions = [
                item.accepted_revision_id for item in items if item.accepted_revision_id
            ]
            if not revisions:
                raise conflict()
            validated = regression.validate_regression(db, ds, revisions)
            existing = list(
                db.scalars(
                    select(DatasetMember)
                    .where(
                        DatasetMember.workspace_id == ws,
                        DatasetMember.dataset_id == ds.id,
                        DatasetMember.source_item_id.in_(
                            [source.id for source, _ in validated]
                        ),
                    )
                    .order_by(DatasetMember.id)
                )
            )
            state.extend(signature(member) for member in existing)
            fields["affected"] = str(len(validated))
            fields["existing"] = str(len(existing))
            fields["dataset"] = ds.name
            state.append(signature(ds))
    if (
        isinstance(
            command,
            (
                x.CreateFolderDraft,
                x.UpdateFolderDraft,
                x.CreateRunnerVersionDraft,
                x.UpdateRunnerVersionDraft,
            ),
        )
        and command.params.template_id
    ):
        template = snapshot(db, Template, command.params.template_id)
        if (
            template.workspace_id != ws
            and template.ownership != TemplateOwnership.SYSTEM
        ):
            raise missing()
        state.append(signature(template))
    if isinstance(command, (x.CreateRunnerVersionDraft, x.UpdateRunnerVersionDraft)):
        if (
            command.params.bound_model_id
            and snapshot(db, Model, command.params.bound_model_id).workspace_id != ws
        ):
            raise missing()
        versions = command.params.compatible_template_versions
        if len(set(versions)) != len(versions):
            raise conflict()
    if isinstance(
        command, (x.CreateFolderDraft, x.UpdateDatasetDraft, x.MoveFolderDraft)
    ):
        parent = (
            command.params.parent_id
            if isinstance(command, x.CreateFolderDraft)
            else command.params.new_parent_id
            if isinstance(command, x.MoveFolderDraft)
            else command.params.folder_id
        )
        if parent:
            folder = snapshot(db, DatasetFolder, parent)
            if parent == key or folder.workspace_id != ws:
                raise missing()
            if isinstance(command, x.UpdateDatasetDraft):
                folders.assert_folder_access(db, ws, user, parent)
            fields["folder"] = folder.name
            state.append(signature(folder))
    if isinstance(command, x.MoveFolderDraft):
        state.append(
            move_access(scope, key, command.params.new_parent_id, directory=True)
        )
    if isinstance(command, x.UpdateDatasetDraft) and command.params.folder_id:
        state.append(
            move_access(
                scope,
                snapshot(db, Dataset, key).folder_id,
                command.params.folder_id,
                directory=False,
            )
        )
    if isinstance(command, (x.ReviewDatasetCommand, x.SaveItemCommand)):
        item = command.params.source_item_id
        member = db.scalar(
            select(DatasetMember)
            .where(
                DatasetMember.workspace_id == ws,
                DatasetMember.dataset_id == key,
                DatasetMember.source_item_id == item,
            )
            .with_for_update()
        )
        if not member:
            raise missing()
        state.append(signature(member))
        if isinstance(command, x.SaveItemCommand):
            if command.params.baseline_revision_id != member.accepted_revision_id:
                raise conflict()
            head = load_draft(
                db,
                DraftKey(
                    workspace_id=ws,
                    module=DraftModule.DATASET,
                    entity_id=f"{key}:{item}",
                    baseline_ref=str(member.accepted_revision_id),
                ),
            )
            if command.params.expected_version != (
                head.version if head and not head.is_closed else 0
            ):
                raise conflict()
        else:
            pending = reviews.changed_answers(db, key, [item])
            if (
                not pending
                or pending[0].decision
                or pending[0].draft.id != command.params.draft_version_id
                or not reviews.can_review(
                    db, pending[0].source, pending[0].draft.author_id, user
                )
            ):
                raise missing()
    fields["state_digest"] = state_digest(*state)
    return fields


def receipt_labels(scope: Scope, tool: str, key: UUID) -> dict[str, str]:
    job_id: UUID | None = None
    db, ws = scope.db, scope.workspace_id
    target = FORMS[tool].target
    if target in ("queue", "reserved", "active", "release") and not eligible(
        scope, "release" if target == "release" else "active", key
    ):
        raise missing()
    if target == "train":
        record = db.scalar(
            select(ExportRecord).where(
                ExportRecord.id == key,
                ExportRecord.workspace_id == ws,
                ExportRecord.requested_by == scope.user_id,
            )
        )
        if not record:
            raise missing()
        job_id = record.job_id
        key = record.dataset_version_id
    if tool in ("migrate_project_data", "create_project_export"):
        task = db.scalar(
            select(ProjectExportTask).where(
                ProjectExportTask.id == key,
                ProjectExportTask.workspace_id == ws,
                ProjectExportTask.created_by == scope.user_id,
            )
        )
        if not task:
            raise missing()
        job_id = task.job_id
        if tool == "migrate_project_data":
            if not task.target_dataset_id:
                raise missing()
            target, key = "dataset", task.target_dataset_id
    if target in ("train", "dataset"):
        stmt = choices(scope, target)
        if db.scalar(stmt.where(stmt.selected_columns[0] == key)) is None:
            raise missing()

    if job_id and db.scalar(
        select(BackgroundJob.id).where(
            BackgroundJob.id == job_id,
            BackgroundJob.scope_key == workspace_scope_key(ws),
        )
    ):
        return {"job_id": str(job_id)}
    return {}


def execute(scope: Scope, db: Session, cmd: x.WebCommand, execution_key: UUID) -> UUID:
    require_local(scope)
    ws, user, key = scope.workspace_id, scope.user_id, cmd.target_id
    if isinstance(cmd, x.CreateTemplateDraft):
        return templates.create_template(db, ws, user, **cmd.params.model_dump()).id
    if isinstance(cmd, x.CreateTemplateVersionDraft):
        return templates.create_template_version(
            db, ws, user, key, **cmd.params.model_dump()
        ).id
    if isinstance(cmd, x.UpdateTemplateVersionDraft):
        return templates.update_template_version_draft(
            db,
            ws,
            snapshot(db, TemplateVersion, key).template_id,
            key,
            **cmd.params.model_dump(),
        ).id
    if isinstance(cmd, x.CreateRunnerVersionDraft):
        return registry.create_runner_version(
            db, workspace_id=ws, runner_id=key, **cmd.params.model_dump()
        ).id
    if isinstance(cmd, x.UpdateRunnerVersionDraft):
        return registry.update_runner_version(
            db,
            workspace_id=ws,
            runner_id=snapshot(db, RunnerVersion, key).runner_id,
            version_id=key,
            **cmd.params.model_dump(),
        ).id
    if isinstance(cmd, x.CreateModelVersionDraft):
        return registry.create_model_version(
            db,
            workspace_id=ws,
            model_id=key,
            actor_user_id=user,
            **cmd.params.model_dump(),
        ).id
    if isinstance(cmd, x.CreateFolderDraft):
        return folders.create_folder(db, ws, **cmd.params.model_dump()).id
    if isinstance(cmd, x.UpdateFolderDraft):
        return folders.update_folder(
            db, workspace_id=ws, folder_id=key, **cmd.params.model_dump()
        ).id
    if isinstance(cmd, x.MoveFolderDraft):
        return folders.move_folder(
            db, workspace_id=ws, folder_id=key, new_parent_id=cmd.params.new_parent_id
        ).id
    if isinstance(cmd, x.UpdateDatasetDraft):
        return regression.update_dataset(
            db, workspace_id=ws, user_id=user, dataset_id=key, **cmd.params.model_dump()
        ).id
    if isinstance(cmd, x.DeriveDatasetCommand):
        return regression.derive_dataset_draft(
            db, workspace_id=ws, user_id=user, dataset_id=key
        ).id
    if isinstance(cmd, x.SaveItemCommand):
        regression.save_dataset_item_draft(
            db,
            workspace_id=ws,
            user_id=user,
            dataset_id=key,
            request_id=str(execution_key),
            **cmd.params.model_dump(),
        )
    elif isinstance(cmd, x.ReviewDatasetCommand):
        reviews.decide_draft(
            db,
            ws,
            user,
            key,
            cmd.params.source_item_id,
            datasets.DatasetDraftReviewRequest.model_validate(
                cmd.params.model_dump(exclude={"source_item_id"})
            ),
        )
    elif isinstance(cmd, (x.CreateProjectExportDraft, x.MigrateProjectDataDraft)):
        return project_exports.create_project_export_task(
            db, workspace_id=ws, user_id=user, project_id=key, req=cmd.params
        ).id
    elif isinstance(cmd, x.CreateExportDraft):
        return exports.create_training_export(
            db,
            workspace_id=ws,
            user_id=user,
            dataset_version_id=key,
            **cmd.params.model_dump(),
        ).id
    elif isinstance(cmd, x.ImportBatchSamplesDraft):
        if not setup.import_batch_samples(db, ws, key, cmd.params.samples):
            raise conflict()
    elif isinstance(cmd, x.ImportPreannotationsDraft):
        if not exports.import_mapped_preannotations_to_batch(
            db,
            workspace_id=ws,
            batch_id=key,
            actor_user_id=user,
            **cmd.params.model_dump(),
        ):
            raise conflict()
    elif isinstance(cmd, x.ImportDialoguePackageDraft):
        if not dialogue.import_dialogue_package_to_batch(
            db,
            workspace_id=ws,
            batch_id=key,
            actor_user_id=user,
            **cmd.params.model_dump(),
        ):
            raise conflict()
    elif isinstance(cmd, x.ConfigureBatchStepsDraft):
        if not setup.configure_batch_steps(db, ws, key, cmd.params.steps):
            raise conflict()
    elif isinstance(cmd, x.UpdateBatchStepDraft):
        setup.update_batch_step(
            db,
            workspace_id=ws,
            batch_id=snapshot(db, BatchStep, key).batch_id,
            step_id=key,
            assignment=cmd.params.assignment,
            **cmd.params.model_dump(exclude={"assignment"}),
        )
    elif isinstance(cmd, x.ClaimTaskDraft):
        result = claiming.claim_next(
            db,
            workspace_id=ws,
            batch_id=snapshot(db, BatchStep, key).batch_id,
            step_id=key,
            user_id=user,
            count=cmd.params.count,
            idempotency_key=str(execution_key),
        )
        if not result or not result.attempts:
            raise conflict()
        return result.attempts[0].id
    elif isinstance(cmd, x.OpenReservedDraft):
        claiming.open_reserved_attempt(
            db, workspace_id=ws, attempt_id=key, user_id=user
        )
    elif isinstance(cmd, x.ReleaseClaimsDraft):
        if not claiming.release_remaining(
            db,
            workspace_id=ws,
            batch_id=snapshot(db, BatchStep, key).batch_id,
            step_id=key,
            user_id=user,
        ):
            raise conflict()
    elif isinstance(cmd, x.SaveAttemptCommand):
        execution.save_attempt_draft(
            db,
            workspace_id=ws,
            attempt_id=key,
            user_id=user,
            request_id=str(execution_key),
            **cmd.params.model_dump(),
        )
    elif isinstance(cmd, x.SkipAttemptDraft):
        claiming.skip_attempt(
            db, workspace_id=ws, attempt_id=key, user_id=user, **cmd.params.model_dump()
        )
    elif isinstance(cmd, x.AssignAttemptDraft):
        claiming.assign_attempt(
            db, workspace_id=ws, attempt_id=key, target_user_id=cmd.params.user_id
        )
    elif isinstance(cmd, x.CancelWorkItemDraft):
        claiming.cancel_work_item(
            db, workspace_id=ws, work_item_id=key, reason=cmd.params.reason
        )
    else:
        raise missing()
    return key
