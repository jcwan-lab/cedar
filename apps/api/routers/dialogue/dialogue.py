from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from apps.api.core.deps import get_current_auth
from apps.api.db.session import get_db
from apps.api.enums.access import ModuleKey
from apps.api.schemas.dialogue import (
    DiffDialogueGraphsRequest,
    DiffDialogueGraphsResponse,
    ExportDialogueRequest,
    ExportDialogueResponse,
    GraphRevisionResponse,
    ImportDialoguePackageRequest,
    ImportedDialogueItemResponse,
    ValidateDialogueGraphRequest,
    ValidateDialogueGraphResponse,
)
from apps.api.services.access import AuthenticatedContext, assert_workspace_module_access
from apps.api.services.dialogue import (
    diff_dialogue_payloads,
    export_dialogue_revisions,
    get_graph_revision,
    import_dialogue_package_to_batch,
    validate_dialogue_payload,
)

router = APIRouter(prefix="/workspaces/{workspace_id}/dialogue", tags=["dialogue"])


@router.post("/validate", response_model=ValidateDialogueGraphResponse)
def post_validate_dialogue(
    workspace_id: UUID,
    payload: ValidateDialogueGraphRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ValidateDialogueGraphResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return validate_dialogue_payload(payload.graph)


@router.post("/diff", response_model=DiffDialogueGraphsResponse)
def post_diff_dialogue(
    workspace_id: UUID,
    payload: DiffDialogueGraphsRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> DiffDialogueGraphsResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return diff_dialogue_payloads(payload.left, payload.right)


@router.post(
    "/batches/{batch_id}/import-package",
    response_model=list[ImportedDialogueItemResponse],
    status_code=status.HTTP_201_CREATED,
)
def post_import_dialogue_package(
    workspace_id: UUID,
    batch_id: UUID,
    payload: ImportDialoguePackageRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ImportedDialogueItemResponse]:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return import_dialogue_package_to_batch(
        db,
        workspace_id=workspace_id,
        batch_id=batch_id,
        actor_user_id=auth.user.id,
        mode=payload.mode,
        content=payload.content,
    )


@router.get("/revisions/{revision_id}", response_model=GraphRevisionResponse)
def get_dialogue_revision_route(
    workspace_id: UUID,
    revision_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> GraphRevisionResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return get_graph_revision(db, workspace_id, revision_id)


@router.post("/export", response_model=ExportDialogueResponse)
def post_export_dialogue(
    workspace_id: UUID,
    payload: ExportDialogueRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ExportDialogueResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return export_dialogue_revisions(db, workspace_id, payload.revision_ids)
