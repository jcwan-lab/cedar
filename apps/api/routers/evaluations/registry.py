from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from apps.api.core.deps import get_current_auth
from apps.api.db.session import get_db
from apps.api.enums.access import ModuleKey
from apps.api.schemas.evaluation import (
    CreateModelRequest,
    CreateModelVersionRequest,
    CreateRunnerRequest,
    CreateRunnerVersionRequest,
    ModelResponse,
    ModelVersionResponse,
    RunnerResponse,
    RunnerVersionResponse,
)
from apps.api.services.access import (
    AuthenticatedContext,
    assert_workspace_any_module_access,
    assert_workspace_module_access,
)
from apps.api.services.evaluation import (
    create_model,
    create_model_version,
    create_runner,
    create_runner_version,
    list_models,
    list_runners,
    publish_runner_version,
    update_runner,
    update_runner_version,
)

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["evaluations"])


@router.get("/runners", response_model=list[RunnerResponse])
def get_runners(
    workspace_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[RunnerResponse]:
    assert_workspace_any_module_access(db, auth.user.id, workspace_id, (ModuleKey.RUNNERS, ModuleKey.EVALUATIONS))
    return list_runners(db, workspace_id)


@router.post("/runners", response_model=RunnerResponse, status_code=status.HTTP_201_CREATED)
def post_create_runner(
    workspace_id: UUID,
    payload: CreateRunnerRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> RunnerResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.RUNNERS)
    return create_runner(
        db,
        workspace_id=workspace_id,
        actor_user_id=auth.user.id,
        name=payload.name,
        description=payload.description,
    )


@router.put("/runners/{runner_id}", response_model=RunnerResponse)
def put_update_runner(
    workspace_id: UUID,
    runner_id: UUID,
    payload: CreateRunnerRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> RunnerResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.RUNNERS)
    return update_runner(
        db,
        workspace_id=workspace_id,
        runner_id=runner_id,
        name=payload.name,
        description=payload.description,
    )


@router.post(
    "/runners/{runner_id}/versions",
    response_model=RunnerVersionResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_create_runner_version(
    workspace_id: UUID,
    runner_id: UUID,
    payload: CreateRunnerVersionRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> RunnerVersionResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.RUNNERS)
    return create_runner_version(
        db,
        workspace_id=workspace_id,
        runner_id=runner_id,
        template_id=payload.template_id,
        bound_model_id=payload.bound_model_id,
        compatible_template_versions=payload.compatible_template_versions,
        namespace=payload.namespace,
        workflow_template_name=payload.workflow_template_name,
        workflow_template_spec=payload.workflow_template_spec,
        dependency_digests=payload.dependency_digests,
        resource_preset=payload.resource_preset,
        input_schema=payload.input_schema,
        output_schema=payload.output_schema,
    )


@router.put(
    "/runners/{runner_id}/versions/{version_id}",
    response_model=RunnerVersionResponse,
)
def put_update_runner_version(
    workspace_id: UUID,
    runner_id: UUID,
    version_id: UUID,
    payload: CreateRunnerVersionRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> RunnerVersionResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.RUNNERS)
    return update_runner_version(
        db,
        workspace_id=workspace_id,
        runner_id=runner_id,
        version_id=version_id,
        template_id=payload.template_id,
        bound_model_id=payload.bound_model_id,
        compatible_template_versions=payload.compatible_template_versions,
        namespace=payload.namespace,
        workflow_template_name=payload.workflow_template_name,
        workflow_template_spec=payload.workflow_template_spec,
        dependency_digests=payload.dependency_digests,
        resource_preset=payload.resource_preset,
        input_schema=payload.input_schema,
        output_schema=payload.output_schema,
    )


@router.post(
    "/runners/{runner_id}/versions/{version_id}/publish",
    response_model=RunnerVersionResponse,
)
def post_publish_runner_version(
    workspace_id: UUID,
    runner_id: UUID,
    version_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> RunnerVersionResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.RUNNERS)
    return publish_runner_version(
        db,
        workspace_id=workspace_id,
        runner_id=runner_id,
        version_id=version_id,
        actor_user_id=auth.user.id,
    )


@router.get("/models", response_model=list[ModelResponse])
def get_models(
    workspace_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ModelResponse]:
    assert_workspace_any_module_access(db, auth.user.id, workspace_id, (ModuleKey.RUNNERS, ModuleKey.EVALUATIONS))
    return list_models(db, workspace_id)


@router.post("/models", response_model=ModelResponse, status_code=status.HTTP_201_CREATED)
def post_create_model(
    workspace_id: UUID,
    payload: CreateModelRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ModelResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.RUNNERS)
    return create_model(
        db,
        workspace_id=workspace_id,
        actor_user_id=auth.user.id,
        name=payload.name,
        description=payload.description,
    )


@router.post(
    "/models/{model_id}/versions",
    response_model=ModelVersionResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_create_model_version(
    workspace_id: UUID,
    model_id: UUID,
    payload: CreateModelVersionRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ModelVersionResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.RUNNERS)
    return create_model_version(
        db,
        workspace_id=workspace_id,
        model_id=model_id,
        actor_user_id=auth.user.id,
        version_label=payload.version_label,
        source_type=payload.source_type,
        image_digest=payload.image_digest,
        endpoint_url=payload.endpoint_url,
        endpoint_version=payload.endpoint_version,
        reproducibility_note=payload.reproducibility_note,
    )
