from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from apps.api.core.errors import TemplateError
from apps.api.db.models.templates import Batch, Project, Template, TemplateVersion
from apps.api.db.serialization import to_schema
from apps.api.enums.templates import (
    TemplateErrorCode,
    TemplateOwnership,
    TemplateRendererKey,
    TemplateVersionStatus,
)
from apps.api.schemas.workflow import BatchStepInput, PublishedTemplateOption, WorkflowOptions
from apps.api.services.groups import list_participants
from apps.api.schemas.templates import (
    BatchResponse,
    ProjectResponse,
    TemplateResponse,
    TemplateVersionResponse,
    ValidateSampleResponse,
    ValidationIssueResponse,
)
from packages.contracts.templates import (
    BUILTIN_DIALOGUE_TEMPLATE_ID,
    BUILTIN_DIALOGUE_VERSION_V1_ID,
    COMPONENT_REGISTRY_VERSION,
    builtin_dialogue_schemas,
    compute_schema_digest,
    validate_sample_payload,
    validate_template_definition,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _to_version_response(row: TemplateVersion) -> TemplateVersionResponse:
    return to_schema(row, TemplateVersionResponse)


def _to_template_response(template: Template, versions: list[TemplateVersion]) -> TemplateResponse:
    return TemplateResponse(
        display_id=template.display_id,
        id=template.id,
        data_type=template.id,
        workspace_id=template.workspace_id,
        ownership=TemplateOwnership(template.ownership),
        name=template.name,
        description=template.description,
        versions=[_to_version_response(v) for v in versions],
    )


def ensure_builtin_templates(db: Session) -> None:
    """Idempotently register built-in system templates (Dialogue v1)."""
    existing = db.get(Template, BUILTIN_DIALOGUE_TEMPLATE_ID)
    if existing is not None:
        return

    input_schema, annotation_schema, ui_schema = builtin_dialogue_schemas()
    digest = compute_schema_digest(
        renderer_key=TemplateRendererKey.DIALOGUE_GRAPH.value,
        input_schema=input_schema,
        annotation_schema=annotation_schema,
        ui_schema=ui_schema,
        component_registry_version=COMPONENT_REGISTRY_VERSION,
    )
    now = _utcnow()
    template = Template(
        id=BUILTIN_DIALOGUE_TEMPLATE_ID,
        workspace_id=None,
        ownership=TemplateOwnership.SYSTEM.value,
        name="Dialogue",
        description="Built-in multi-turn tool-use dialogue graph template",
    )
    version = TemplateVersion(
        id=BUILTIN_DIALOGUE_VERSION_V1_ID,
        template_id=BUILTIN_DIALOGUE_TEMPLATE_ID,
        version=1,
        status=TemplateVersionStatus.PUBLISHED.value,
        renderer_key=TemplateRendererKey.DIALOGUE_GRAPH.value,
        input_schema=input_schema,
        annotation_schema=annotation_schema,
        ui_schema=ui_schema,
        schema_digest=digest,
        component_registry_version=COMPONENT_REGISTRY_VERSION,
        published_at=now,
    )
    db.add(template)
    db.add(version)
    db.commit()


def _get_accessible_template(db: Session, workspace_id: UUID, template_id: UUID) -> Template:
    ensure_builtin_templates(db)
    template = db.scalar(
        select(Template).where(
            Template.id == template_id,
            or_(Template.workspace_id == workspace_id, Template.ownership == TemplateOwnership.SYSTEM.value),
        )
    )
    if template is None:
        raise TemplateError(404, TemplateErrorCode.TEMPLATE_NOT_FOUND, "Template not found")
    return template


def list_templates(db: Session, workspace_id: UUID) -> list[TemplateResponse]:
    ensure_builtin_templates(db)
    templates = list(
        db.scalars(
            select(Template)
            .where(or_(Template.workspace_id == workspace_id, Template.ownership == TemplateOwnership.SYSTEM.value))
            .order_by(Template.ownership.asc(), Template.created_at.asc(), Template.id)
        ).all()
    )
    if not templates:
        return []
    tids = [t.id for t in templates]
    versions = list(
        db.scalars(
            select(TemplateVersion)
            .where(TemplateVersion.template_id.in_(tids))
            .order_by(TemplateVersion.template_id.asc(), TemplateVersion.version.asc())
        ).all()
    )
    by_template: dict[UUID, list[TemplateVersion]] = {}
    for v in versions:
        by_template.setdefault(v.template_id, []).append(v)
    return [_to_template_response(t, by_template.get(t.id, [])) for t in templates]


def get_template(db: Session, workspace_id: UUID, template_id: UUID) -> TemplateResponse:
    template = _get_accessible_template(db, workspace_id, template_id)
    versions = list(
        db.scalars(
            select(TemplateVersion)
            .where(TemplateVersion.template_id == template.id)
            .order_by(TemplateVersion.version.asc())
        ).all()
    )
    return _to_template_response(template, versions)


def create_template(
    db: Session,
    workspace_id: UUID,
    actor_user_id: UUID,
    name: str,
    description: str,
    renderer_key: TemplateRendererKey,
    input_schema: dict[str, Any],
    annotation_schema: dict[str, Any],
    ui_schema: dict[str, Any],
) -> TemplateResponse:
    template = Template(
        workspace_id=workspace_id,
        ownership=TemplateOwnership.USER.value,
        name=name,
        description=description,
        created_by=actor_user_id,
    )
    db.add(template)
    db.flush()

    digest = compute_schema_digest(
        renderer_key=renderer_key.value,
        input_schema=input_schema,
        annotation_schema=annotation_schema,
        ui_schema=ui_schema,
        component_registry_version=COMPONENT_REGISTRY_VERSION,
    )
    version = TemplateVersion(
        template_id=template.id,
        version=1,
        status=TemplateVersionStatus.DRAFT.value,
        renderer_key=renderer_key.value,
        input_schema=input_schema,
        annotation_schema=annotation_schema,
        ui_schema=ui_schema,
        schema_digest=digest,
        component_registry_version=COMPONENT_REGISTRY_VERSION,
        created_by=actor_user_id,
    )
    db.add(version)
    db.commit()
    return _to_template_response(template, [version])


def create_template_version(
    db: Session,
    workspace_id: UUID,
    actor_user_id: UUID,
    template_id: UUID,
    renderer_key: TemplateRendererKey,
    input_schema: dict[str, Any],
    annotation_schema: dict[str, Any],
    ui_schema: dict[str, Any],
) -> TemplateVersionResponse:
    template = _get_accessible_template(db, workspace_id, template_id)
    if template.ownership == TemplateOwnership.SYSTEM.value:
        raise TemplateError(403, TemplateErrorCode.SYSTEM_TEMPLATE_READONLY, "System templates cannot be modified")

    max_ver = db.scalar(select(func.max(TemplateVersion.version)).where(TemplateVersion.template_id == template.id)) or 0
    digest = compute_schema_digest(
        renderer_key=renderer_key.value,
        input_schema=input_schema,
        annotation_schema=annotation_schema,
        ui_schema=ui_schema,
        component_registry_version=COMPONENT_REGISTRY_VERSION,
    )
    version = TemplateVersion(
        template_id=template.id,
        version=max_ver + 1,
        status=TemplateVersionStatus.DRAFT.value,
        renderer_key=renderer_key.value,
        input_schema=input_schema,
        annotation_schema=annotation_schema,
        ui_schema=ui_schema,
        schema_digest=digest,
        component_registry_version=COMPONENT_REGISTRY_VERSION,
        created_by=actor_user_id,
    )
    db.add(version)
    db.commit()
    return _to_version_response(version)


def update_template_version_draft(
    db: Session,
    workspace_id: UUID,
    template_id: UUID,
    version_id: UUID,
    input_schema: dict[str, Any],
    annotation_schema: dict[str, Any],
    ui_schema: dict[str, Any],
) -> TemplateVersionResponse:
    template = _get_accessible_template(db, workspace_id, template_id)
    if template.ownership == TemplateOwnership.SYSTEM.value:
        raise TemplateError(403, TemplateErrorCode.SYSTEM_TEMPLATE_READONLY, "System templates cannot be modified")

    version = db.scalar(
        select(TemplateVersion).where(
            TemplateVersion.id == version_id,
            TemplateVersion.template_id == template.id,
        )
    )
    if version is None:
        raise TemplateError(404, TemplateErrorCode.VERSION_NOT_FOUND, "Template version not found")
    if version.status == TemplateVersionStatus.PUBLISHED.value:
        raise TemplateError(
            409,
            TemplateErrorCode.VERSION_IMMUTABLE,
            "Published template versions are immutable; create a new draft version instead",
        )

    version.input_schema = input_schema
    version.annotation_schema = annotation_schema
    version.ui_schema = ui_schema
    version.schema_digest = compute_schema_digest(
        renderer_key=version.renderer_key,
        input_schema=input_schema,
        annotation_schema=annotation_schema,
        ui_schema=ui_schema,
        component_registry_version=version.component_registry_version,
    )
    db.commit()
    return _to_version_response(version)


def publish_template_version(
    db: Session,
    workspace_id: UUID,
    template_id: UUID,
    version_id: UUID,
) -> TemplateVersionResponse:
    template = _get_accessible_template(db, workspace_id, template_id)
    if template.ownership == TemplateOwnership.SYSTEM.value:
        raise TemplateError(403, TemplateErrorCode.SYSTEM_TEMPLATE_READONLY, "System templates cannot be modified")

    version = db.scalar(
        select(TemplateVersion).where(
            TemplateVersion.id == version_id,
            TemplateVersion.template_id == template.id,
        )
    )
    if version is None:
        raise TemplateError(404, TemplateErrorCode.VERSION_NOT_FOUND, "Template version not found")
    if version.status == TemplateVersionStatus.PUBLISHED.value:
        return _to_version_response(version)

    issues = validate_template_definition(
        input_schema=version.input_schema,
        annotation_schema=version.annotation_schema,
        ui_schema=version.ui_schema,
    )
    if issues:
        raise TemplateError(
            422,
            TemplateErrorCode.DEFINITION_INVALID,
            "Template definition failed pre-publish checks",
            details=[issue.to_dict() for issue in issues],
        )

    version.status = TemplateVersionStatus.PUBLISHED.value
    version.published_at = _utcnow()
    db.commit()
    return _to_version_response(version)


def validate_sample_for_version(
    db: Session,
    workspace_id: UUID,
    template_id: UUID,
    version_id: UUID,
    input_payload: dict[str, Any],
    annotation_payload: dict[str, Any] | None,
) -> ValidateSampleResponse:
    template = _get_accessible_template(db, workspace_id, template_id)
    version = db.scalar(
        select(TemplateVersion).where(
            TemplateVersion.id == version_id,
            TemplateVersion.template_id == template.id,
        )
    )
    if version is None:
        raise TemplateError(404, TemplateErrorCode.VERSION_NOT_FOUND, "Template version not found")

    issues = validate_sample_payload(
        input_schema=version.input_schema,
        annotation_schema=version.annotation_schema,
        input_payload=input_payload,
        annotation_payload=annotation_payload,
    )
    return ValidateSampleResponse(
        valid=len(issues) == 0,
        issues=[ValidationIssueResponse(path=i.path, code=i.code.value, message=i.message) for i in issues],
    )


def create_project(
    db: Session,
    workspace_id: UUID,
    actor_user_id: UUID,
    name: str,
    description: str,
    *, commit: bool = True,
) -> ProjectResponse:
    project = Project(
        workspace_id=workspace_id,
        name=name,
        description=description,
        created_by=actor_user_id,
    )
    db.add(project)
    db.flush()
    if commit:
        db.commit()
    return to_schema(project, ProjectResponse)


def list_projects(db: Session, workspace_id: UUID) -> list[ProjectResponse]:
    rows = db.scalars(select(Project).where(Project.workspace_id == workspace_id).order_by(Project.created_at.asc(), Project.id)).all()
    return [to_schema(r, ProjectResponse) for r in rows]


def update_project(
    db: Session,
    *,
    workspace_id: UUID,
    project_id: UUID,
    name: str | None = None,
    description: str | None = None,
    commit: bool = True,
) -> ProjectResponse:
    project = db.scalar(select(Project).where(Project.id == project_id, Project.workspace_id == workspace_id))
    if project is None:
        raise TemplateError(404, TemplateErrorCode.PROJECT_NOT_FOUND, "Project not found")
    if name is not None:
        project.name = name.strip()
    if description is not None:
        project.description = description.strip()
    if commit:
        db.commit()
    else:
        db.flush()
    db.refresh(project)
    return to_schema(project, ProjectResponse)


def workflow_options(db: Session, workspace_id: UUID) -> WorkflowOptions:
    """Only expose published labels to project managers, never template drafts or schemas."""
    ensure_builtin_templates(db)
    rows = db.execute(
        select(TemplateVersion.id, Template.name, TemplateVersion.version)
        .join(Template, Template.id == TemplateVersion.template_id)
        .where(
            TemplateVersion.status == TemplateVersionStatus.PUBLISHED,
            or_(Template.workspace_id == workspace_id, Template.ownership == TemplateOwnership.SYSTEM),
        )
        .order_by(Template.name, TemplateVersion.version.desc(), TemplateVersion.id)
    )
    return WorkflowOptions(
        participants=list_participants(db, workspace_id),
        templates=[PublishedTemplateOption(id=vid, name=name, version=version) for vid, name, version in rows],
    )


def create_batch(
    db: Session,
    workspace_id: UUID,
    actor_user_id: UUID,
    project_id: UUID,
    name: str,
    template_version_id: UUID,
    *,
    commit: bool = True,
    steps: list[BatchStepInput] | None = None,
) -> BatchResponse:
    if commit:
        ensure_builtin_templates(db)
    project = db.scalar(select(Project).where(Project.id == project_id, Project.workspace_id == workspace_id))
    if project is None:
        raise TemplateError(404, TemplateErrorCode.PROJECT_NOT_FOUND, "Project not found")

    row = db.execute(
        select(TemplateVersion, Template)
        .join(Template, Template.id == TemplateVersion.template_id)
        .where(
            TemplateVersion.id == template_version_id,
            or_(Template.workspace_id == workspace_id, Template.ownership == TemplateOwnership.SYSTEM.value),
        )
    ).one_or_none()
    if row is None:
        raise TemplateError(404, TemplateErrorCode.VERSION_NOT_FOUND, "Template version not found")

    version, template = row
    if version.status != TemplateVersionStatus.PUBLISHED.value:
        raise TemplateError(
            409,
            TemplateErrorCode.VERSION_NOT_PUBLISHED,
            "Batches can only bind to a published template version",
        )

    batch = Batch(
        workspace_id=workspace_id,
        project_id=project.id,
        name=name,
        template_id=template.id,
        template_version_id=version.id,
        created_by=actor_user_id,
    )
    db.add(batch)
    if steps is not None:
        from apps.api.services.workflow.setup import configure_batch_steps

        db.flush()
        configure_batch_steps(db, workspace_id, batch.id, steps, commit=False)
    if commit:
        db.commit()
    else:
        db.flush()
    return BatchResponse(
        display_id=batch.display_id,
        id=batch.id,
        workspace_id=batch.workspace_id,
        project_id=batch.project_id,
        name=batch.name,
        template_id=batch.template_id,
        template_version_id=batch.template_version_id,
        template_version=version.version,
        schema_digest=version.schema_digest,
        created_at=batch.created_at,
    )


def list_project_batches(db: Session, workspace_id: UUID, project_id: UUID) -> list[BatchResponse]:
    project = db.scalar(select(Project).where(Project.id == project_id, Project.workspace_id == workspace_id))
    if project is None:
        raise TemplateError(404, TemplateErrorCode.PROJECT_NOT_FOUND, "Project not found")

    rows = db.execute(
        select(Batch, TemplateVersion)
        .join(TemplateVersion, TemplateVersion.id == Batch.template_version_id)
        .where(Batch.project_id == project.id, Batch.workspace_id == workspace_id)
        .order_by(Batch.created_at.asc())
    ).all()
    return [
        BatchResponse(
            display_id=batch.display_id,
            id=batch.id,
            workspace_id=batch.workspace_id,
            project_id=batch.project_id,
            name=batch.name,
            template_id=batch.template_id,
            template_version_id=batch.template_version_id,
            template_version=ver.version,
            schema_digest=ver.schema_digest,
            created_at=batch.created_at,
        )
        for batch, ver in rows
    ]
