from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from apps.api.core.deps import get_current_auth
from apps.api.db.session import get_db
from apps.api.enums.access import ModuleKey
from apps.api.schemas.templates import (
    CreateTemplateRequest,
    CreateTemplateVersionRequest,
    TemplateResponse,
    TemplateVersionResponse,
    UpdateTemplateVersionRequest,
    ValidateSampleRequest,
    ValidateSampleResponse,
)
from apps.api.services.access import AuthenticatedContext, assert_workspace_module_access
from apps.api.services.templates import (
    create_template,
    create_template_version,
    get_template,
    list_templates,
    publish_template_version,
    update_template_version_draft,
    validate_sample_for_version,
)

router = APIRouter(prefix="/workspaces/{workspace_id}/templates", tags=["templates"])


@router.get("", response_model=list[TemplateResponse])
def get_workspace_templates(
    workspace_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[TemplateResponse]:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.TEMPLATES)
    return list_templates(db, workspace_id)


@router.post("", response_model=TemplateResponse, status_code=status.HTTP_201_CREATED)
def post_create_template(
    workspace_id: UUID,
    payload: CreateTemplateRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> TemplateResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.TEMPLATES)
    return create_template(
        db=db,
        workspace_id=workspace_id,
        actor_user_id=auth.user.id,
        name=payload.name,
        description=payload.description,
        renderer_key=payload.renderer_key,
        input_schema=payload.input_schema,
        annotation_schema=payload.annotation_schema,
        ui_schema=payload.ui_schema,
    )


@router.get("/{template_id}", response_model=TemplateResponse)
def get_workspace_template(
    workspace_id: UUID,
    template_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> TemplateResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.TEMPLATES)
    return get_template(db, workspace_id, template_id)


@router.post("/{template_id}/versions", response_model=TemplateVersionResponse, status_code=status.HTTP_201_CREATED)
def post_create_template_version(
    workspace_id: UUID,
    template_id: UUID,
    payload: CreateTemplateVersionRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> TemplateVersionResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.TEMPLATES)
    return create_template_version(
        db=db,
        workspace_id=workspace_id,
        actor_user_id=auth.user.id,
        template_id=template_id,
        renderer_key=payload.renderer_key,
        input_schema=payload.input_schema,
        annotation_schema=payload.annotation_schema,
        ui_schema=payload.ui_schema,
    )


@router.put("/{template_id}/versions/{version_id}", response_model=TemplateVersionResponse)
def put_update_template_version(
    workspace_id: UUID,
    template_id: UUID,
    version_id: UUID,
    payload: UpdateTemplateVersionRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> TemplateVersionResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.TEMPLATES)
    return update_template_version_draft(
        db=db,
        workspace_id=workspace_id,
        template_id=template_id,
        version_id=version_id,
        input_schema=payload.input_schema,
        annotation_schema=payload.annotation_schema,
        ui_schema=payload.ui_schema,
    )


@router.post("/{template_id}/versions/{version_id}/publish", response_model=TemplateVersionResponse)
def post_publish_template_version(
    workspace_id: UUID,
    template_id: UUID,
    version_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> TemplateVersionResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.TEMPLATES)
    return publish_template_version(db, workspace_id, template_id, version_id)


@router.post("/{template_id}/versions/{version_id}/validate-sample", response_model=ValidateSampleResponse)
def post_validate_sample(
    workspace_id: UUID,
    template_id: UUID,
    version_id: UUID,
    payload: ValidateSampleRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ValidateSampleResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.TEMPLATES)
    return validate_sample_for_version(
        db=db,
        workspace_id=workspace_id,
        template_id=template_id,
        version_id=version_id,
        input_payload=payload.input,
        annotation_payload=payload.annotation,
    )
