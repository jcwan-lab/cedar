"""EvaluationTask creation, pre-submit guards (E2), atomic Outbox enqueue, rerun, and cancellation."""

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from apps.api.core.argo import get_argo_client
from apps.api.core.errors import DatasetError, EvaluationError
from apps.api.core.storage import get_object_storage
from apps.api.db.models.datasets import Dataset, DatasetVersion, VersionMember
from apps.api.db.models.dialogue import GraphRevision
from apps.api.db.models.runner import Runner, RunnerVersion, WorkflowAttempt, WorkflowTask
from apps.api.db.models.evaluation import (
    EvaluationTask,
    Model,
    ModelVersion,
)
from apps.api.db.models.templates import Batch, TemplateVersion
from apps.api.db.models.workflow import AnnotationRevision, SourceItem
from apps.api.enums.datasets import DatasetErrorCode, DatasetPurpose
from apps.api.enums.evaluation import (
    EvaluationErrorCode,
    EvaluationRunStatus,
    RunnerVersionStatus,
)
from apps.api.enums.templates import TemplateRendererKey
from apps.api.schemas.evaluation import (
    EvaluationAlertResponse,
    EvaluationAttemptResponse,
    EvaluationRunResponse,
)
from apps.api.services.datasets.folders import assert_folder_access
from apps.api.services.jobs.enqueue import enqueue_job, workspace_scope_key
from packages.contracts.evaluation import build_deterministic_workflow_name
from packages.contracts.templates import validate_sample_payload

EVAL_SUBMIT_TASK = "evaluations.submit"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def to_attempt_response(attempt: WorkflowAttempt) -> EvaluationAttemptResponse:
    return EvaluationAttemptResponse(
        id=attempt.id,
        run_id=attempt.task_id,
        attempt_number=attempt.attempt_number,
        status=EvaluationRunStatus(attempt.status),
        argo_namespace=attempt.argo_namespace,
        argo_workflow_name=attempt.argo_workflow_name,
        argo_workflow_uid=attempt.argo_workflow_uid,
        argo_phase=attempt.argo_phase,
        outputs_manifest_digest=attempt.outputs_manifest_digest,
        alerts=[EvaluationAlertResponse(**a) for a in (attempt.alerts or [])],
        node_diagnostics=list(attempt.node_diagnostics or []),
        error_code=attempt.error_code,
        error_message=attempt.error_message,
        created_at=attempt.created_at,
        started_at=attempt.started_at,
        finished_at=attempt.finished_at,
    )


def to_run_response(db: Session, run: EvaluationTask) -> EvaluationRunResponse:
    attempts = list(
        db.scalars(
            select(WorkflowAttempt)
            .where(WorkflowAttempt.task_id == run.id)
            .order_by(WorkflowAttempt.attempt_number.asc())
        ).all()
    )
    attempt_dtos = [to_attempt_response(a) for a in attempts]
    latest = attempt_dtos[-1] if attempt_dtos else None
    return EvaluationRunResponse(
        display_id=run.display_id,
        type=run.type,
        id=run.id,
        workspace_id=run.workspace_id,
        dataset_version_id=run.dataset_version_id,
        model_version_id=run.model_version_id,
        runner_version_id=run.runner_version_id,
        status=EvaluationRunStatus(run.status),
        inputs=dict(run.inputs),
        request_snapshot=dict(run.request_snapshot),
        latest_attempt=latest,
        attempts=attempt_dtos,
        created_at=run.created_at,
        updated_at=run.updated_at,
    )


def _write_frozen_run_manifest(
    db: Session,
    *,
    workspace_id: UUID,
    run_id: UUID,
    ds_version: DatasetVersion,
    model: Model,
    model_ver: ModelVersion,
    runner: Runner,
    runner_ver: RunnerVersion,
    inputs: dict[str, Any],
) -> str:
    rows = list(
        db.execute(
            select(VersionMember, SourceItem, AnnotationRevision, TemplateVersion)
            .join(SourceItem, SourceItem.id == VersionMember.source_item_id)
            .join(AnnotationRevision, AnnotationRevision.id == VersionMember.accepted_revision_id)
            .join(TemplateVersion, TemplateVersion.id == VersionMember.template_version_id)
            .where(VersionMember.version_id == ds_version.id)
            .order_by(VersionMember.stable_sample_key.asc())
        ).all()
    )
    samples: list[dict[str, Any]] = []
    for vm, src, rev, tv in rows:
        if tv.renderer_key == TemplateRendererKey.DIALOGUE_GRAPH.value:
            g = db.get(GraphRevision, rev.id)
            ann = {"graph": dict(g.graph_snapshot)} if g else dict(rev.payload)
        else:
            ann = dict(rev.payload)
        samples.append(
            {
                "sample_key": vm.stable_sample_key,
                "source_item_id": str(vm.source_item_id),
                "accepted_revision_id": str(vm.accepted_revision_id),
                "sample_digest": vm.sample_digest,
                "input": dict(src.input_payload),
                "annotation": ann,
            }
        )

    manifest_doc = {
        "run_id": str(run_id),
        "workspace_id": str(workspace_id),
        "dataset_version_id": str(ds_version.id),
        "manifest_digest": ds_version.manifest_digest,
        "model": {
            "model_id": str(model.id),
            "model_name": model.name,
            "model_version_id": str(model_ver.id),
            "version_label": model_ver.version_label,
            "source_type": model_ver.source_type,
            "image_digest": model_ver.image_digest,
            "endpoint_url": model_ver.endpoint_url,
            "endpoint_version": model_ver.endpoint_version,
        },
        "runner": {
            "runner_id": str(runner.id),
            "runner_name": runner.name,
            "runner_version_id": str(runner_ver.id),
            "version": runner_ver.version,
            "workflow_template_name": runner_ver.workflow_template_name,
            "spec_digest": runner_ver.spec_digest,
        },
        "inputs": inputs,
        "samples": samples,
    }
    key = f"workspaces/{workspace_id}/evaluations/{run_id}/input.json"
    get_object_storage().put_object(
        key,
        json.dumps(manifest_doc, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"),
        content_type="application/json",
    )
    return key


@dataclass(frozen=True)
class EvaluationTarget:
    version: DatasetVersion
    dataset: Dataset
    runner_version: RunnerVersion
    runner: Runner
    model_version: ModelVersion
    model: Model


def validate_evaluation_target(
    db: Session,
    *,
    workspace_id: UUID,
    actor_user_id: UUID,
    dataset_version_id: UUID,
    model_version_id: UUID,
    runner_version_id: UUID,
    inputs: dict[str, Any],
) -> EvaluationTarget:
    """Check permissions and compatibility without writing an object or enqueueing a job."""
    ds_row = db.execute(
        select(DatasetVersion, Dataset)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .where(DatasetVersion.id == dataset_version_id, DatasetVersion.workspace_id == workspace_id)
    ).one_or_none()
    if ds_row is None:
        raise DatasetError(404, DatasetErrorCode.VERSION_NOT_FOUND, "Dataset version not found")
    ds_version, dataset = ds_row
    assert_folder_access(db, workspace_id, actor_user_id, dataset.folder_id)

    # E2: Only published 'test' dataset versions are accepted
    if ds_version.purpose != DatasetPurpose.TEST.value:
        raise EvaluationError(
            422,
            EvaluationErrorCode.DATASET_NOT_TEST,
            "Evaluation only accepts published 'test' dataset versions; 'train' versions are rejected",
        )

    rv_row = db.execute(
        select(RunnerVersion, Runner)
        .join(Runner, Runner.id == RunnerVersion.runner_id)
        .where(RunnerVersion.id == runner_version_id, RunnerVersion.workspace_id == workspace_id)
    ).one_or_none()
    if rv_row is None:
        raise EvaluationError(404, EvaluationErrorCode.RUNNER_VERSION_NOT_FOUND, "Runner version not found")
    runner_ver, runner = rv_row
    if runner_ver.status != RunnerVersionStatus.PUBLISHED.value:
        raise EvaluationError(409, EvaluationErrorCode.RUNNER_NOT_PUBLISHED, "Runner version must be published")

    # E2: Runner template compatibility check (template_id + optional compatible_template_versions range)
    if runner_ver.template_id != ds_version.template_id:
        raise EvaluationError(
            422,
            EvaluationErrorCode.TEMPLATE_INCOMPATIBLE,
            "Runner template_id does not match test dataset template_id",
        )
    allowed_versions = {int(v) for v in (runner_ver.compatible_template_versions or [])}
    if allowed_versions:
        sample_versions = set(
            db.scalars(
                select(TemplateVersion.version)
                .distinct()
                .join(Batch, Batch.template_version_id == TemplateVersion.id)
                .join(SourceItem, SourceItem.batch_id == Batch.id)
                .join(VersionMember, VersionMember.source_item_id == SourceItem.id)
                .where(VersionMember.version_id == ds_version.id)
            ).all()
        )
        incompatible = sorted(v for v in sample_versions if v not in allowed_versions)
        if incompatible:
            raise EvaluationError(
                422,
                EvaluationErrorCode.TEMPLATE_INCOMPATIBLE,
                f"Test dataset contains template version(s) {incompatible}, outside runner compatible versions {sorted(allowed_versions)}",
            )

    mv_row = db.execute(
        select(ModelVersion, Model)
        .join(Model, Model.id == ModelVersion.model_id)
        .where(ModelVersion.id == model_version_id, ModelVersion.workspace_id == workspace_id)
    ).one_or_none()
    if mv_row is None:
        raise EvaluationError(404, EvaluationErrorCode.MODEL_NOT_FOUND, "Model version not found")
    model_ver, model = mv_row

    # E2: Runner bound_model_id compatibility check
    bound_model_raw = (runner_ver.resource_preset or {}).get("bound_model_id")
    if bound_model_raw and str(model.id) != str(bound_model_raw):
        bound_model = db.get(Model, UUID(str(bound_model_raw)))
        bound_label = bound_model.name if bound_model is not None else str(bound_model_raw)
        raise EvaluationError(
            422,
            EvaluationErrorCode.MODEL_VERSION_INVALID,
            f"Runner is bound to model '{bound_label}' and cannot evaluate model '{model.name}'",
        )

    # Validate user inputs strictly against declared RunnerVersion.input_schema
    if runner_ver.input_schema:
        issues = validate_sample_payload(
            input_schema=runner_ver.input_schema,
            annotation_schema={"type": "object", "properties": {}},
            input_payload=inputs,
            annotation_payload=None,
        )
        if issues:
            raise EvaluationError(
                422,
                EvaluationErrorCode.INVALID_INPUTS,
                "Evaluation inputs failed Runner input_schema validation",
                details=[{"path": i.path, "code": i.code.value, "message": i.message} for i in issues],
            )

    return EvaluationTarget(ds_version, dataset, runner_ver, runner, model_ver, model)


def create_evaluation_run(
    db: Session,
    *,
    workspace_id: UUID,
    actor_user_id: UUID,
    dataset_version_id: UUID,
    model_version_id: UUID,
    runner_version_id: UUID,
    inputs: dict[str, Any],
    commit: bool = True,
    reserved_run_id: UUID | None = None,
) -> EvaluationRunResponse:
    """Validate E2 pre-conditions, freeze run manifest, and atomically create Run + Attempt + Outbox job."""
    target = validate_evaluation_target(
        db, workspace_id=workspace_id, actor_user_id=actor_user_id, dataset_version_id=dataset_version_id,
        model_version_id=model_version_id, runner_version_id=runner_version_id, inputs=inputs,
    )
    ds_version, dataset = target.version, target.dataset
    runner_ver, runner = target.runner_version, target.runner
    model_ver, model = target.model_version, target.model
    run_id = reserved_run_id or uuid4()
    attempt_id = uuid4()
    now = _utcnow()
    manifest_key = _write_frozen_run_manifest(
        db,
        workspace_id=workspace_id,
        run_id=run_id,
        ds_version=ds_version,
        model=model,
        model_ver=model_ver,
        runner=runner,
        runner_ver=runner_ver,
        inputs=inputs,
    )

    snapshot = {
        "dataset_id": str(dataset.id),
        "dataset_name": dataset.name,
        "folder_id": str(dataset.folder_id),
        "dataset_version_id": str(ds_version.id),
        "dataset_version_number": ds_version.version_number,
        "manifest_digest": ds_version.manifest_digest,
        "template_id": str(ds_version.template_id),
        "model_id": str(model.id),
        "model_name": model.name,
        "model_version_id": str(model_ver.id),
        "model_version_label": model_ver.version_label,
        "model_image_digest": model_ver.image_digest,
        "model_endpoint_version": model_ver.endpoint_version,
        "runner_id": str(runner.id),
        "runner_name": runner.name,
        "runner_version_id": str(runner_ver.id),
        "runner_version": runner_ver.version,
        "runner_workflow_template_name": runner_ver.workflow_template_name,
        "runner_spec_digest": runner_ver.spec_digest,
        "inputs": dict(inputs),
        "requested_by": str(actor_user_id),
        "requested_at": now.isoformat(),
    }

    run = EvaluationTask(
        id=run_id,
        workspace_id=workspace_id,
        dataset_version_id=ds_version.id,
        model_version_id=model_ver.id,
        runner_version_id=runner_ver.id,
        requested_by=actor_user_id,
        status=EvaluationRunStatus.QUEUED.value,
        inputs=dict(inputs),
        request_snapshot=snapshot,
        latest_attempt_id=attempt_id,
        created_at=now,
        updated_at=now,
    )
    wf_name = build_deterministic_workflow_name(attempt_id, 1)
    attempt = WorkflowAttempt(
        id=attempt_id,
        workspace_id=workspace_id,
        task_id=run_id,
        attempt_number=1,
        status=EvaluationRunStatus.QUEUED.value,
        argo_namespace=runner_ver.namespace,
        argo_workflow_name=wf_name,
        run_manifest_storage_key=manifest_key,
        output_prefix=f"workspaces/{workspace_id}/evaluations/{run_id}/attempt-1/",
        created_at=now,
    )
    db.add(run)
    db.flush()
    db.add(attempt)
    db.flush()

    enqueue_job(
        db,
        task_name=EVAL_SUBMIT_TASK,
        scope_key=workspace_scope_key(workspace_id),
        idempotency_key=f"eval-submit:{attempt_id}",
        subject_type="evaluation_attempt",
        subject_id=str(attempt_id),
        actor_user_id=actor_user_id,
        title=f"Evaluation Run: {model.name} ({model_ver.version_label}) on {dataset.name} v{ds_version.version_number}",
        payload={"workspace_id": str(workspace_id), "run_id": str(run_id), "attempt_id": str(attempt_id)},
        commit=False,
    )
    db.flush()
    if commit:
        db.commit()
    return to_run_response(db, run)


def rerun_evaluation(
    db: Session,
    *,
    workspace_id: UUID,
    actor_user_id: UUID,
    run_id: UUID,
) -> EvaluationRunResponse:
    """Create a new WorkflowAttempt on an existing run while keeping prior attempt history & results intact."""
    row = db.execute(
        select(EvaluationTask, DatasetVersion, Dataset, RunnerVersion)
        .join(DatasetVersion, DatasetVersion.id == EvaluationTask.dataset_version_id)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .join(RunnerVersion, RunnerVersion.id == EvaluationTask.runner_version_id)
        .where(EvaluationTask.id == run_id, EvaluationTask.workspace_id == workspace_id)
        # Serialize the status check, attempt allocation and Outbox insert on the same task.
        .with_for_update(of=WorkflowTask.__table__)
        .execution_options(populate_existing=True)
    ).one_or_none()
    if row is None:
        raise EvaluationError(404, EvaluationErrorCode.RUN_NOT_FOUND, "Evaluation run not found")
    run, _ds_ver, ds, runner_ver = row
    assert_folder_access(db, workspace_id, actor_user_id, ds.folder_id)

    if run.status not in {EvaluationRunStatus.SUCCEEDED, EvaluationRunStatus.FAILED, EvaluationRunStatus.CANCELLED}:
        raise EvaluationError(409, EvaluationErrorCode.RUN_ACTIVE, "Wait for the current attempt to finish before rerunning")

    prev_max = db.scalar(
        select(func.max(WorkflowAttempt.attempt_number)).where(WorkflowAttempt.task_id == run.id)
    ) or 0
    next_num = prev_max + 1
    attempt_id = uuid4()
    wf_name = build_deterministic_workflow_name(attempt_id, next_num)

    attempt = WorkflowAttempt(
        id=attempt_id,
        workspace_id=workspace_id,
        task_id=run.id,
        attempt_number=next_num,
        status=EvaluationRunStatus.QUEUED.value,
        argo_namespace=runner_ver.namespace,
        argo_workflow_name=wf_name,
        run_manifest_storage_key=f"workspaces/{workspace_id}/evaluations/{run.id}/input.json",
        output_prefix=f"workspaces/{workspace_id}/evaluations/{run.id}/attempt-{next_num}/",
    )
    run.latest_attempt_id = attempt_id
    run.status = EvaluationRunStatus.QUEUED.value
    run.updated_at = _utcnow()
    db.add(attempt)
    db.flush()

    enqueue_job(
        db,
        task_name=EVAL_SUBMIT_TASK,
        scope_key=workspace_scope_key(workspace_id),
        idempotency_key=f"eval-submit:{attempt_id}",
        subject_type="evaluation_attempt",
        subject_id=str(attempt_id),
        actor_user_id=actor_user_id,
        title=f"Evaluation Rerun #{next_num}: {ds.name}",
        payload={"workspace_id": str(workspace_id), "run_id": str(run.id), "attempt_id": str(attempt_id)},
        commit=False,
    )
    db.commit()
    return to_run_response(db, run)


def cancel_evaluation_run(
    db: Session,
    *,
    workspace_id: UUID,
    actor_user_id: UUID,
    run_id: UUID,
) -> EvaluationRunResponse:
    """Request cancellation of the latest attempt; completion-vs-cancel race resolves to actual Argo terminal state."""
    row = db.execute(
        select(EvaluationTask, DatasetVersion, Dataset)
        .join(DatasetVersion, DatasetVersion.id == EvaluationTask.dataset_version_id)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .where(EvaluationTask.id == run_id, EvaluationTask.workspace_id == workspace_id)
    ).one_or_none()
    if row is None:
        raise EvaluationError(404, EvaluationErrorCode.RUN_NOT_FOUND, "Evaluation run not found")
    run, _ds_ver, ds = row
    assert_folder_access(db, workspace_id, actor_user_id, ds.folder_id)

    attempt = db.get(WorkflowAttempt, run.latest_attempt_id) if run.latest_attempt_id else None
    if attempt is None:
        raise EvaluationError(404, EvaluationErrorCode.ATTEMPT_NOT_FOUND, "Evaluation attempt not found")

    terminal = {EvaluationRunStatus.SUCCEEDED.value, EvaluationRunStatus.FAILED.value, EvaluationRunStatus.CANCELLED.value}
    if attempt.status in terminal:
        return to_run_response(db, run)

    attempt.status = EvaluationRunStatus.CANCELLING.value
    run.status = EvaluationRunStatus.CANCELLING.value

    if attempt.argo_workflow_uid is None:
        # Never submitted to Argo yet -> cancel cleanly before execution
        attempt.status = EvaluationRunStatus.CANCELLED.value
        attempt.finished_at = _utcnow()
        run.status = EvaluationRunStatus.CANCELLED.value
    else:
        state = get_argo_client().terminate_workflow(attempt.argo_namespace, attempt.argo_workflow_name)
        if state is not None:
            attempt.argo_phase = state.phase
            attempt.node_diagnostics = state.node_diagnostics
            if state.phase == "Stopped":
                attempt.status = EvaluationRunStatus.CANCELLED.value
                attempt.finished_at = _utcnow()
                run.status = EvaluationRunStatus.CANCELLED.value

    run.updated_at = _utcnow()
    db.commit()
    return to_run_response(db, run)
