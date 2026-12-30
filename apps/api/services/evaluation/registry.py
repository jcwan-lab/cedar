"""Runner & Model registry services with Argo WorkflowTemplate lint and reproducibility guards (E1, E5)."""

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from apps.api.core.argo import get_argo_client
from apps.api.core.errors import EvaluationError, TemplateError
from apps.api.core.settings import get_settings
from apps.api.db.models.evaluation import Model, ModelVersion
from apps.api.db.models.runner import Runner, RunnerVersion
from apps.api.db.models.templates import Template
from apps.api.enums.evaluation import (
    EvaluationErrorCode,
    ModelSourceType,
    RunnerVersionStatus,
)
from apps.api.enums.templates import TemplateErrorCode, TemplateOwnership
from apps.api.schemas.evaluation import (
    ModelResponse,
    ModelVersionResponse,
    RunnerResponse,
    RunnerVersionResponse,
)
from packages.contracts.evaluation import (
    lint_runner_workflow_template,
    validate_model_version_reproducibility,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _extract_bound_model_id(resource_preset: dict[str, Any] | None) -> UUID | None:
    raw = (resource_preset or {}).get("bound_model_id")
    if not raw:
        return None
    try:
        return UUID(str(raw))
    except ValueError:
        return None


def _to_runner_version(rv: RunnerVersion) -> RunnerVersionResponse:
    return RunnerVersionResponse(
        display_id=rv.display_id,
        id=rv.id,
        workspace_id=rv.workspace_id,
        runner_id=rv.runner_id,
        version=rv.version,
        status=RunnerVersionStatus(rv.status),
        template_id=rv.template_id,
        bound_model_id=_extract_bound_model_id(rv.resource_preset),
        compatible_template_versions=list(rv.compatible_template_versions),
        namespace=rv.namespace,
        workflow_template_name=rv.workflow_template_name,
        workflow_template_spec=dict(rv.workflow_template_spec or {}),
        spec_digest=rv.spec_digest,
        dependency_digests=dict(rv.dependency_digests),
        image_digests=list(rv.image_digests),
        resource_preset=dict(rv.resource_preset),
        input_schema=dict(rv.input_schema),
        output_schema=dict(rv.output_schema),
        published_at=rv.published_at,
        created_at=rv.created_at,
    )


def _to_runner(db: Session, runner: Runner) -> RunnerResponse:
    versions = list(
        db.scalars(
            select(RunnerVersion)
            .where(RunnerVersion.runner_id == runner.id)
            .order_by(RunnerVersion.version.asc())
        ).all()
    )
    return RunnerResponse(
        display_id=runner.display_id,
        id=runner.id,
        workspace_id=runner.workspace_id,
        name=runner.name,
        description=runner.description,
        versions=[_to_runner_version(v) for v in versions],
        created_at=runner.created_at,
    )


def create_runner(
    db: Session,
    *,
    workspace_id: UUID,
    actor_user_id: UUID,
    name: str,
    description: str = "",
    commit: bool = True,
) -> RunnerResponse:
    runner = Runner(
        workspace_id=workspace_id,
        name=name.strip(),
        description=description,
        created_by=actor_user_id,
    )
    db.add(runner)
    if commit:
        db.commit()
    else:
        db.flush()
    return _to_runner(db, runner)


def update_runner(
    db: Session,
    *,
    workspace_id: UUID,
    runner_id: UUID,
    name: str,
    description: str = "",
    commit: bool = True,
) -> RunnerResponse:
    runner = db.scalar(select(Runner).where(Runner.id == runner_id, Runner.workspace_id == workspace_id))
    if runner is None:
        raise EvaluationError(404, EvaluationErrorCode.RUNNER_NOT_FOUND, "Runner not found")
    runner.name = name.strip()
    runner.description = description
    if commit:
        db.commit()
    else:
        db.flush()
    return _to_runner(db, runner)


def list_runners(db: Session, workspace_id: UUID) -> list[RunnerResponse]:
    rows = list(
        db.scalars(
            select(Runner).where(Runner.workspace_id == workspace_id).order_by(Runner.created_at.asc(), Runner.id)
        ).all()
    )
    return [_to_runner(db, r) for r in rows]


def create_runner_version(
    db: Session,
    *,
    workspace_id: UUID,
    runner_id: UUID,
    template_id: UUID,
    bound_model_id: UUID | None = None,
    compatible_template_versions: list[int],
    namespace: str,
    workflow_template_name: str,
    workflow_template_spec: dict[str, Any],
    dependency_digests: dict[str, str],
    resource_preset: dict[str, Any],
    input_schema: dict[str, Any],
    output_schema: dict[str, Any],
) -> RunnerVersionResponse:
    runner = db.scalar(select(Runner).where(Runner.id == runner_id, Runner.workspace_id == workspace_id))
    if runner is None:
        raise EvaluationError(404, EvaluationErrorCode.RUNNER_NOT_FOUND, "Runner not found")

    tpl = db.scalar(
        select(Template).where(
            Template.id == template_id,
            or_(Template.workspace_id == workspace_id, Template.ownership == TemplateOwnership.SYSTEM.value),
        )
    )
    if tpl is None:
        raise TemplateError(404, TemplateErrorCode.TEMPLATE_NOT_FOUND, "Template not found")

    lint_errors, image_digests, spec_digest = lint_runner_workflow_template(workflow_template_spec)
    if lint_errors:
        raise EvaluationError(
            422,
            EvaluationErrorCode.RUNNER_LINT_FAILED,
            "Runner WorkflowTemplate failed lint validation",
            details=[{"message": e} for e in lint_errors],
        )

    merged_preset = dict(resource_preset)
    if bound_model_id is not None:
        bound_model = db.scalar(select(Model).where(Model.id == bound_model_id, Model.workspace_id == workspace_id))
        if bound_model is None:
            raise EvaluationError(404, EvaluationErrorCode.MODEL_NOT_FOUND, "Bound model not found")
        merged_preset["bound_model_id"] = str(bound_model.id)
    else:
        merged_preset.pop("bound_model_id", None)

    max_ver = db.scalar(select(func.max(RunnerVersion.version)).where(RunnerVersion.runner_id == runner.id)) or 0
    rv = RunnerVersion(
        workspace_id=workspace_id,
        runner_id=runner.id,
        version=max_ver + 1,
        status=RunnerVersionStatus.DRAFT.value,
        template_id=tpl.id,
        compatible_template_versions=sorted(set(compatible_template_versions)),
        namespace=namespace.strip(),
        workflow_template_name=workflow_template_name.strip(),
        workflow_template_spec=workflow_template_spec,
        spec_digest=spec_digest,
        dependency_digests=dict(dependency_digests),
        image_digests=image_digests,
        resource_preset=merged_preset,
        input_schema=dict(input_schema),
        output_schema=dict(output_schema),
    )
    db.add(rv)
    db.commit()
    return _to_runner_version(rv)


def update_runner_version(
    db: Session,
    *,
    workspace_id: UUID,
    runner_id: UUID,
    version_id: UUID,
    template_id: UUID,
    bound_model_id: UUID | None = None,
    compatible_template_versions: list[int],
    namespace: str,
    workflow_template_name: str,
    workflow_template_spec: dict[str, Any],
    dependency_digests: dict[str, str],
    resource_preset: dict[str, Any],
    input_schema: dict[str, Any],
    output_schema: dict[str, Any],
) -> RunnerVersionResponse:
    rv = db.scalar(
        select(RunnerVersion).where(
            RunnerVersion.id == version_id,
            RunnerVersion.runner_id == runner_id,
            RunnerVersion.workspace_id == workspace_id,
        )
    )
    if rv is None:
        raise EvaluationError(404, EvaluationErrorCode.RUNNER_VERSION_NOT_FOUND, "Runner version not found")
    if rv.status != RunnerVersionStatus.DRAFT.value:
        raise EvaluationError(
            409,
            EvaluationErrorCode.RUNNER_LINT_FAILED,
            "Published runner versions are immutable; create a new draft version instead",
        )

    tpl = db.scalar(
        select(Template).where(
            Template.id == template_id,
            or_(Template.workspace_id == workspace_id, Template.ownership == TemplateOwnership.SYSTEM.value),
        )
    )
    if tpl is None:
        raise TemplateError(404, TemplateErrorCode.TEMPLATE_NOT_FOUND, "Template not found")

    lint_errors, image_digests, spec_digest = lint_runner_workflow_template(workflow_template_spec)
    if lint_errors:
        raise EvaluationError(
            422,
            EvaluationErrorCode.RUNNER_LINT_FAILED,
            "Runner WorkflowTemplate failed lint validation",
            details=[{"message": e} for e in lint_errors],
        )

    merged_preset = dict(resource_preset)
    if bound_model_id is not None:
        bound_model = db.scalar(select(Model).where(Model.id == bound_model_id, Model.workspace_id == workspace_id))
        if bound_model is None:
            raise EvaluationError(404, EvaluationErrorCode.MODEL_NOT_FOUND, "Bound model not found")
        merged_preset["bound_model_id"] = str(bound_model.id)
    else:
        merged_preset.pop("bound_model_id", None)

    rv.template_id = tpl.id
    rv.compatible_template_versions = sorted(set(compatible_template_versions))
    rv.namespace = namespace.strip()
    rv.workflow_template_name = workflow_template_name.strip()
    rv.workflow_template_spec = workflow_template_spec
    rv.spec_digest = spec_digest
    rv.dependency_digests = dict(dependency_digests)
    rv.image_digests = image_digests
    rv.resource_preset = merged_preset
    rv.input_schema = dict(input_schema)
    rv.output_schema = dict(output_schema)
    db.commit()
    return _to_runner_version(rv)


def publish_runner_version(
    db: Session,
    *,
    workspace_id: UUID,
    runner_id: UUID,
    version_id: UUID,
    actor_user_id: UUID,
) -> RunnerVersionResponse:
    rv = db.scalar(
        select(RunnerVersion).where(
            RunnerVersion.id == version_id,
            RunnerVersion.runner_id == runner_id,
            RunnerVersion.workspace_id == workspace_id,
        )
    )
    if rv is None:
        raise EvaluationError(404, EvaluationErrorCode.RUNNER_VERSION_NOT_FOUND, "Runner version not found")

    lint_errors, image_digests, spec_digest = lint_runner_workflow_template(rv.workflow_template_spec)
    if lint_errors:
        raise EvaluationError(
            422,
            EvaluationErrorCode.RUNNER_LINT_FAILED,
            "Runner WorkflowTemplate failed pre-publish lint validation",
            details=[{"message": e} for e in lint_errors],
        )

    if get_settings().argo.mode == "http":
        template_doc = dict(rv.workflow_template_spec or {})
        meta = dict(template_doc.get("metadata") or {})
        meta["name"] = rv.workflow_template_name
        meta["namespace"] = rv.namespace
        template_doc["metadata"] = meta
        get_argo_client().upsert_workflow_template(rv.namespace, template_doc)

    rv.image_digests = image_digests
    rv.spec_digest = spec_digest
    rv.status = RunnerVersionStatus.PUBLISHED.value
    rv.published_by = actor_user_id
    rv.published_at = _utcnow()
    db.commit()
    return _to_runner_version(rv)


def _to_model_version(mv: ModelVersion) -> ModelVersionResponse:
    return ModelVersionResponse(
        display_id=mv.display_id,
        id=mv.id,
        workspace_id=mv.workspace_id,
        model_id=mv.model_id,
        version_label=mv.version_label,
        source_type=ModelSourceType(mv.source_type),
        image_digest=mv.image_digest,
        endpoint_url=mv.endpoint_url,
        endpoint_version=mv.endpoint_version,
        reproducibility_note=mv.reproducibility_note,
        created_at=mv.created_at,
    )


def _to_model(db: Session, model: Model) -> ModelResponse:
    versions = list(
        db.scalars(
            select(ModelVersion)
            .where(ModelVersion.model_id == model.id)
            .order_by(ModelVersion.created_at.asc())
        ).all()
    )
    return ModelResponse(
        display_id=model.display_id,
        id=model.id,
        workspace_id=model.workspace_id,
        name=model.name,
        description=model.description,
        versions=[_to_model_version(v) for v in versions],
        created_at=model.created_at,
    )


def create_model(
    db: Session,
    *,
    workspace_id: UUID,
    actor_user_id: UUID,
    name: str,
    description: str = "",
    commit: bool = True,
) -> ModelResponse:
    model = Model(
        workspace_id=workspace_id,
        name=name.strip(),
        description=description,
        created_by=actor_user_id,
    )
    db.add(model)
    if commit:
        db.commit()
    else:
        db.flush()
    return _to_model(db, model)


def list_models(db: Session, workspace_id: UUID) -> list[ModelResponse]:
    rows = list(
        db.scalars(select(Model).where(Model.workspace_id == workspace_id).order_by(Model.created_at.asc(), Model.id)).all()
    )
    return [_to_model(db, m) for m in rows]


def create_model_version(
    db: Session,
    *,
    workspace_id: UUID,
    model_id: UUID,
    actor_user_id: UUID,
    version_label: str,
    source_type: ModelSourceType,
    image_digest: str | None = None,
    endpoint_url: str | None = None,
    endpoint_version: str | None = None,
    reproducibility_note: str = "",
) -> ModelVersionResponse:
    model = db.scalar(select(Model).where(Model.id == model_id, Model.workspace_id == workspace_id))
    if model is None:
        raise EvaluationError(404, EvaluationErrorCode.MODEL_NOT_FOUND, "Model not found")

    errors = validate_model_version_reproducibility(
        source_type=source_type.value,
        image_digest=image_digest,
        endpoint_url=endpoint_url,
        endpoint_version=endpoint_version,
        reproducibility_note=reproducibility_note,
    )
    if errors:
        raise EvaluationError(
            422,
            EvaluationErrorCode.MODEL_VERSION_INVALID,
            "Model version failed reproducibility validation",
            details=[{"message": e} for e in errors],
        )

    mv = ModelVersion(
        workspace_id=workspace_id,
        model_id=model.id,
        version_label=version_label.strip(),
        source_type=source_type.value,
        image_digest=image_digest,
        endpoint_url=endpoint_url,
        endpoint_version=endpoint_version,
        reproducibility_note=reproducibility_note,
        created_by=actor_user_id,
    )
    db.add(mv)
    db.commit()
    return _to_model_version(mv)
