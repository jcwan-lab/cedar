"""Local acceptance only. No live Argo client or remote storage is allowed here."""

from dataclasses import dataclass
from hashlib import sha256
import json
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from apps.api.core.settings import get_settings
from apps.api.core.argo import get_argo_client, get_local_argo_simulator
from apps.api.core.storage import get_object_storage, LocalFilesystemS3Storage
from apps.api.db.base import utcnow
from apps.api.db.models.datasets import Dataset, DatasetMember, DatasetVersion
from apps.api.db.models.evaluation import EvaluationTask
from apps.api.db.models.runner import (
    Runner,
    RunnerVersion,
    WorkflowAttempt,
    WorkflowTask,
)
from apps.api.db.models.templates import Batch, Template, TemplateVersion
from apps.api.db.models.workflow import (
    StepAttempt,
    BatchStep,
    WorkItem,
    SourceItem,
    AnnotationRevision,
)
from apps.api.enums.workflow import StepKind
from apps.api.enums.datasets import DatasetPurpose
from apps.api.enums.templates import TemplateOwnership
from apps.api.schemas.navigator import (
    ControlledDraft,
    PublishTemplateDraft,
    PublishRunnerDraft,
    FreezeDatasetDraft,
    SubmitAnnotationDraft,
    SubmitReviewDraft,
    RetryNodeDraft,
    TriggerEvaluationDraft,
    RerunEvaluationDraft,
    CancelEvaluationDraft,
    Option,
)
from apps.api.services.groups import get_eligible_user_ids_for_step
from apps.api.services.datasets.folders import get_accessible_folder_ids
from apps.api.services.datasets.regression import publish_dataset_version
from apps.api.services.drafts import load_draft
from apps.api.services.evaluation.reports import load_authorized_run
from apps.api.services.evaluation.registry import publish_runner_version
from apps.api.services.evaluation.pipeline import (
    trigger_evaluation_run,
    retry_evaluation_node,
)
from apps.api.services.evaluation.runs import rerun_evaluation, cancel_evaluation_run
from apps.api.services.templates import publish_template_version
from apps.api.services.workflow.execution import (
    assert_active_lease_holder,
    submit_annotation,
    submit_review_decision,
)
from apps.api.services.workflow.setup import attempt_draft_key
from apps.api.services.navigator.scope import Scope, missing, conflict

RUN_STATES = {
    "trigger_evaluation": ("queued",),
    "rerun_evaluation": ("succeeded", "failed", "cancelled"),
    "cancel_evaluation": ("queued", "submitted", "running"),
    "retry_node": ("failed",),
}


@dataclass(frozen=True)
class Receipt:
    resource: UUID
    attempt: UUID | None = None


def isolated_environment(db: Session) -> bool:
    """Only dev/test.sh's dedicated Unix-socket database and in-process substitutes."""
    from os import environ
    from sqlalchemy.engine import make_url

    test_url = environ.get("CEDAR_TEST_DATABASE_URL")
    url = db.get_bind().engine.url
    host = url.query.get("host")
    return bool(
        test_url
        and url == make_url(test_url)
        and url.database == "cedar_test"
        and not url.host
        and isinstance(host, str)
        and host.startswith("/")
        and get_settings().argo.mode == "local_sim"
        and get_argo_client() is get_local_argo_simulator()
        and isinstance(get_object_storage(), LocalFilesystemS3Storage)
    )


def require_local(scope: Scope) -> None:
    if not scope.settings.isolated_actions or not isolated_environment(scope.db):
        raise missing()


def state_digest(*values: object) -> str:
    return sha256(
        json.dumps(values, default=str, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def failed_nodes(attempt: WorkflowAttempt) -> list[str]:
    return sorted(
        {
            name
            for node in attempt.node_diagnostics or []
            if isinstance(node, dict)
            and node.get("phase") in ("Error", "Failed")
            and isinstance(
                name := node.get("node") or node.get("name") or node.get("id"), str
            )
            and 0 < len(name) <= 256
        }
    )[:100]


def options(
    scope: Scope, tool: str, offset: int, *, target: UUID | None = None
) -> list[Option]:
    require_local(scope)
    db, ws, user = scope.db, scope.workspace_id, scope.user_id
    if tool == "publish_template":
        templates = (
            select(TemplateVersion, Template.name)
            .join(Template, Template.id == TemplateVersion.template_id)
            .where(
                Template.workspace_id == ws,
                Template.ownership != TemplateOwnership.SYSTEM,
                TemplateVersion.status == "draft",
            )
        )
        if target:
            templates = templates.where(TemplateVersion.id == target)
        return [
            Option(id=v.id, label=f"{name} · v{v.version}")
            for v, name in db.execute(
                templates.order_by(Template.name, TemplateVersion.id)
                .offset(offset)
                .limit(10)
            )
        ]
    if tool == "publish_runner":
        runners = (
            select(RunnerVersion, Runner.name)
            .join(Runner, Runner.id == RunnerVersion.runner_id)
            .where(
                Runner.workspace_id == ws,
                RunnerVersion.workspace_id == ws,
                RunnerVersion.status == "draft",
            )
        )
        if target:
            runners = runners.where(RunnerVersion.id == target)
        return [
            Option(id=v.id, label=f"{name} · v{v.version}")
            for v, name in db.execute(
                runners.order_by(Runner.name, RunnerVersion.id).offset(offset).limit(10)
            )
        ]
    if tool in ("submit_annotation", "submit_review"):
        kinds = (
            (StepKind.ANNOTATE.value,)
            if tool == "submit_annotation"
            else (StepKind.REVIEW.value, StepKind.ACCEPTANCE.value)
        )
        leases = (
            select(StepAttempt, Batch, BatchStep, SourceItem.stable_sample_key)
            .join(Batch, Batch.id == StepAttempt.batch_id)
            .join(BatchStep, BatchStep.id == StepAttempt.step_id)
            .join(WorkItem, WorkItem.id == StepAttempt.work_item_id)
            .join(SourceItem, SourceItem.id == WorkItem.source_item_id)
            .where(
                StepAttempt.workspace_id == ws,
                Batch.workspace_id == ws,
                SourceItem.workspace_id == ws,
                StepAttempt.lease_holder_id == user,
                StepAttempt.status == "in_progress",
                StepAttempt.lease_expires_at > utcnow(),
                BatchStep.kind.in_(kinds),
            )
        )
        result: list[Option] = []

        if target:
            leases = leases.where(StepAttempt.id == target)
        for attempt, batch, step, key in db.execute(
            leases.order_by(StepAttempt.id).offset(offset).limit(10)
        ):
            if user in get_eligible_user_ids_for_step(db, ws, step):
                result.append(
                    Option(
                        id=attempt.id,
                        label=f"{batch.name} · {step.name} · {key} · #{attempt.round}",
                    )
                )
        return result
    folders = get_accessible_folder_ids(db, ws, user)
    if tool == "freeze_dataset":
        datasets = select(Dataset).where(
            Dataset.workspace_id == ws, Dataset.folder_id.in_(folders)
        )
        return [
            Option(id=d.id, label=d.name)
            for d in db.scalars(
                datasets.order_by(Dataset.name, Dataset.id).offset(offset).limit(10)
            )
        ]
    if tool not in RUN_STATES:
        raise missing()
    attempts = (
        select(WorkflowAttempt, Dataset.name)
        .select_from(EvaluationTask)
        .join(WorkflowAttempt, WorkflowAttempt.id == EvaluationTask.latest_attempt_id)
        .join(DatasetVersion, DatasetVersion.id == EvaluationTask.dataset_version_id)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .where(
            EvaluationTask.workspace_id == ws,
            DatasetVersion.workspace_id == ws,
            Dataset.workspace_id == ws,
            Dataset.folder_id.in_(folders),
            WorkflowAttempt.workspace_id == ws,
            WorkflowAttempt.task_id == EvaluationTask.id,
            WorkflowAttempt.status.in_(RUN_STATES[tool]),
            EvaluationTask.status == WorkflowAttempt.status,
        )
    )
    if target:
        attempts = attempts.where(WorkflowAttempt.id == target)
    return [
        Option(
            id=a.id,
            label=f"{name} · {str(a.task_id)[:8]} · #{a.attempt_number} · {a.status}",
            inputs=failed_nodes(a) if tool == "retry_node" else [],
        )
        for a, name in db.execute(
            attempts.order_by(EvaluationTask.created_at.desc(), WorkflowAttempt.id)
            .offset(offset)
            .limit(10)
        )
        if tool != "retry_node" or failed_nodes(a)
    ]


def labels(scope: Scope, command: ControlledDraft) -> dict[str, str]:
    require_local(scope)
    db, ws, user, key = scope.db, scope.workspace_id, scope.user_id, command.target_id
    if isinstance(command, PublishTemplateDraft):
        template_row = db.execute(
            select(TemplateVersion, Template)
            .join(Template, Template.id == TemplateVersion.template_id)
            .where(
                Template.workspace_id == ws,
                Template.ownership != TemplateOwnership.SYSTEM,
                TemplateVersion.id == key,
                TemplateVersion.status == "draft",
            )
            .with_for_update()
        ).one_or_none()
        if not template_row:
            raise missing()
        tv, t = template_row
        return {
            "target": f"{t.name} · v{tv.version}",
            "state_digest": state_digest(
                t.id,
                tv.renderer_key,
                tv.component_registry_version,
                tv.input_schema,
                tv.annotation_schema,
                tv.ui_schema,
                tv.schema_digest,
            ),
        }
    if isinstance(command, PublishRunnerDraft):
        runner_row = db.execute(
            select(RunnerVersion, Runner)
            .join(Runner, Runner.id == RunnerVersion.runner_id)
            .where(
                Runner.workspace_id == ws,
                RunnerVersion.workspace_id == ws,
                RunnerVersion.id == key,
                RunnerVersion.status == "draft",
            )
            .with_for_update()
        ).one_or_none()
        if not runner_row:
            raise missing()
        rv, r = runner_row
        return {
            "target": f"{r.name} · v{rv.version}",
            "state_digest": state_digest(
                r.id,
                rv.workflow_template_spec,
                rv.workflow_template_name,
                rv.namespace,
                rv.template_id,
                rv.compatible_template_versions,
                rv.spec_digest,
                rv.dependency_digests,
                rv.image_digests,
                rv.resource_preset,
                rv.input_schema,
                rv.output_schema,
            ),
        }
    if isinstance(command, FreezeDatasetDraft):
        ds = db.scalar(
            select(Dataset)
            .where(
                Dataset.id == key,
                Dataset.workspace_id == ws,
                Dataset.folder_id.in_(get_accessible_folder_ids(db, ws, user)),
            )
            .with_for_update()
        )
        if not ds:
            raise missing()
        members = list(
            db.execute(
                select(DatasetMember.source_item_id, DatasetMember.accepted_revision_id)
                .where(
                    DatasetMember.workspace_id == ws, DatasetMember.dataset_id == key
                )
                .order_by(DatasetMember.source_item_id)
                .with_for_update()
            )
        )
        if not members:
            raise conflict()
        version = (
            db.scalar(
                select(func.max(DatasetVersion.version_number)).where(
                    DatasetVersion.workspace_id == ws, DatasetVersion.dataset_id == key
                )
            )
            or 0
        )
        return {
            "target": ds.name,
            "members": str(len(members)),
            "version": str(version + 1),
            "state_digest": state_digest(
                ds.folder_id,
                ds.template_id,
                ds.updated_at,
                [tuple(row) for row in members],
            ),
        }
    if isinstance(command, (SubmitAnnotationDraft, SubmitReviewDraft)):
        task = db.execute(
            select(
                StepAttempt, BatchStep, Batch, WorkItem, SourceItem.stable_sample_key
            )
            .join(BatchStep, BatchStep.id == StepAttempt.step_id)
            .join(Batch, Batch.id == StepAttempt.batch_id)
            .join(WorkItem, WorkItem.id == StepAttempt.work_item_id)
            .join(SourceItem, SourceItem.id == WorkItem.source_item_id)
            .where(
                StepAttempt.id == key,
                StepAttempt.workspace_id == ws,
                Batch.workspace_id == ws,
                BatchStep.batch_id == Batch.id,
                SourceItem.workspace_id == ws,
                SourceItem.batch_id == Batch.id,
                WorkItem.lifecycle == "active",
            )
            .with_for_update(of=StepAttempt)
        ).one_or_none()
        if not task:
            raise missing()
        attempt, step, batch, work, sample = task
        assert_active_lease_holder(
            db, attempt, batch, step, user, attempt.lease_generation, utcnow()
        )
        data = {
            "target": f"{batch.name} · {step.name} · {sample} · #{attempt.round}",
            "lease": str(attempt.lease_generation),
            "state_digest": state_digest(
                work.id,
                work.source_item_id,
                step.id,
                step.allow_self_review,
                attempt.input_revision_id,
            ),
        }
        if isinstance(command, SubmitAnnotationDraft):
            draft = load_draft(db, attempt_draft_key(attempt))
            if (
                step.kind != StepKind.ANNOTATE.value
                or not draft
                or draft.is_closed
                or draft.author_id != user
            ):
                raise conflict()
            data["version"] = str(draft.version)
            data["state_digest"] = state_digest(
                data["state_digest"], draft.draft_id, draft.payload
            )
        else:
            revision = (
                db.get(AnnotationRevision, attempt.input_revision_id)
                if attempt.input_revision_id
                else None
            )
            if (
                step.kind not in (StepKind.REVIEW.value, StepKind.ACCEPTANCE.value)
                or not revision
                or revision.workspace_id != ws
                or revision.source_item_id != work.source_item_id
                or (not step.allow_self_review and revision.author_id == user)
            ):
                raise missing()
            data["revision_id"] = str(revision.id)
            if command.decision == "return":
                prior = db.scalar(
                    select(BatchStep)
                    .where(
                        BatchStep.batch_id == batch.id,
                        BatchStep.step_order < step.step_order,
                    )
                    .order_by(BatchStep.step_order)
                    .limit(1)
                )
                if not prior:
                    raise conflict()
                data.update(return_step=prior.name, return_to_step_id=str(prior.id))
        return data
    if not isinstance(
        command,
        (
            TriggerEvaluationDraft,
            RerunEvaluationDraft,
            CancelEvaluationDraft,
            RetryNodeDraft,
        ),
    ):
        raise missing()
    run_id = db.scalar(
        select(WorkflowAttempt.task_id).where(
            WorkflowAttempt.id == key, WorkflowAttempt.workspace_id == ws
        )
    )
    if not run_id:
        raise missing()
    db.scalar(
        select(WorkflowTask.id)
        .where(WorkflowTask.workspace_id == ws, WorkflowTask.id == run_id)
        .with_for_update()
    )
    run = load_authorized_run(db, workspace_id=ws, user_id=user, run_id=run_id)
    a = db.scalar(
        select(WorkflowAttempt)
        .where(WorkflowAttempt.id == key, WorkflowAttempt.task_id == run.id)
        .with_for_update()
    )
    if (
        not a
        or run.latest_attempt_id != key
        or a.status not in RUN_STATES[command.tool]
        or run.status != a.status
    ):
        raise conflict()
    if isinstance(command, RetryNodeDraft) and command.node not in failed_nodes(a):
        raise conflict()
    return {
        "target": f"{str(run.id)[:8]} · #{a.attempt_number} · {a.status}",
        "run_id": str(run.id),
        "state_digest": state_digest(
            run.inputs,
            run.request_snapshot,
            run.updated_at,
            a.argo_workflow_uid,
            a.node_diagnostics,
        ),
    }


def execute(
    scope: Scope, command: ControlledDraft, execution_key: UUID, fields: dict[str, str]
) -> Receipt:
    """Keep existing domain commits inside the transaction that records the receipt."""
    require_local(scope)
    ws, user, key = scope.workspace_id, scope.user_id, command.target_id
    with Session(
        bind=scope.db.connection(), join_transaction_mode="create_savepoint"
    ) as db:
        if isinstance(command, PublishTemplateDraft):
            tv = db.get(TemplateVersion, key)
            if not tv:
                raise missing()
            publish_template_version(db, ws, tv.template_id, key)
            return Receipt(key)
        if isinstance(command, PublishRunnerDraft):
            rv = db.get(RunnerVersion, key)
            if not rv:
                raise missing()
            publish_runner_version(
                db,
                workspace_id=ws,
                runner_id=rv.runner_id,
                version_id=key,
                actor_user_id=user,
            )
            return Receipt(key)
        if isinstance(command, FreezeDatasetDraft):
            frozen = publish_dataset_version(
                db,
                workspace_id=ws,
                user_id=user,
                dataset_id=key,
                purpose=DatasetPurpose(command.purpose),
            )
            return Receipt(frozen.id)
        if isinstance(command, (SubmitAnnotationDraft, SubmitReviewDraft)):
            generation = int(fields["lease"])
            if isinstance(command, SubmitAnnotationDraft):
                attempt = db.get(StepAttempt, key)
                if not attempt:
                    raise missing()
                head = load_draft(db, attempt_draft_key(attempt))
                if (
                    not head
                    or head.is_closed
                    or head.author_id != user
                    or head.version != int(fields["version"])
                ):
                    raise conflict()
                submit_annotation(
                    db,
                    workspace_id=ws,
                    attempt_id=key,
                    user_id=user,
                    lease_generation=generation,
                    payload=head.payload,
                    expected_draft_version=head.version,
                    idempotency_key=str(execution_key),
                )
            else:
                submit_review_decision(
                    db,
                    workspace_id=ws,
                    attempt_id=key,
                    user_id=user,
                    lease_generation=generation,
                    approved=command.decision == "approve",
                    return_to_step_id=UUID(fields["return_to_step_id"])
                    if command.decision == "return"
                    else None,
                    return_reason=command.reason,
                    idempotency_key=str(execution_key),
                )
            return Receipt(key)
        run_id = UUID(fields["run_id"])
        if isinstance(command, RerunEvaluationDraft):
            rerun_evaluation(db, workspace_id=ws, actor_user_id=user, run_id=run_id)
        elif isinstance(command, CancelEvaluationDraft):
            cancel_evaluation_run(
                db, workspace_id=ws, actor_user_id=user, run_id=run_id
            )
        elif isinstance(command, RetryNodeDraft):
            retry_evaluation_node(
                db,
                workspace_id=ws,
                actor_user_id=user,
                run_id=run_id,
                node_name=command.node,
                restart_successful=False,
            )
        elif isinstance(command, TriggerEvaluationDraft):
            trigger_evaluation_run(db, workspace_id=ws, user_id=user, run_id=run_id)
        else:
            raise missing()
        db.expire_all()
        task = db.get(EvaluationTask, run_id)
        if not task or not task.latest_attempt_id:
            raise conflict()
        active = db.get(WorkflowAttempt, task.latest_attempt_id)
        if not active:
            raise conflict()
        if isinstance(command, CancelEvaluationDraft):
            if active.status not in ("cancelled", "cancelling"):
                raise conflict()
        elif active.status not in ("submitted", "queued", "running", "succeeded"):
            raise conflict()
        if (
            isinstance(command, (RetryNodeDraft, RerunEvaluationDraft))
            and active.id == key
        ):
            raise conflict()
        if isinstance(command, TriggerEvaluationDraft) and active.status == "queued":
            raise conflict()
        return Receipt(run_id, active.id)


def check_receipt(scope: Scope, tool: str, resource: UUID) -> None:
    if tool in ("submit_annotation", "submit_review"):
        target = scope.db.scalar(
            select(BatchStep)
            .select_from(StepAttempt)
            .join(BatchStep, BatchStep.id == StepAttempt.step_id)
            .join(Batch, Batch.id == StepAttempt.batch_id)
            .where(
                StepAttempt.workspace_id == scope.workspace_id,
                StepAttempt.id == resource,
                Batch.workspace_id == scope.workspace_id,
                BatchStep.batch_id == Batch.id,
            )
        )
        if not target or scope.user_id not in get_eligible_user_ids_for_step(
            scope.db, scope.workspace_id, target
        ):
            raise missing()
    if tool in RUN_STATES:
        load_authorized_run(
            scope.db,
            workspace_id=scope.workspace_id,
            user_id=scope.user_id,
            run_id=resource,
        )
    if tool == "freeze_dataset":
        if not scope.db.scalar(
            select(DatasetVersion.id)
            .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
            .where(
                DatasetVersion.id == resource,
                DatasetVersion.workspace_id == scope.workspace_id,
                Dataset.workspace_id == scope.workspace_id,
                Dataset.folder_id.in_(
                    get_accessible_folder_ids(
                        scope.db, scope.workspace_id, scope.user_id
                    )
                ),
            )
        ):
            raise missing()
