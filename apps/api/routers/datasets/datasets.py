from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from apps.api.core.deps import get_current_auth
from apps.api.db.session import get_db
from apps.api.enums.access import ModuleKey
from apps.api.enums.datasets import DatasetPurpose, MemberDiffStatus
from apps.api.schemas.datasets import (
    CreateDatasetRequest,
    DatasetDraftReviewRequest,
    DatasetDraftReviewResult,
    DatasetItemDetailResponse,
    DatasetItemPage,
    DatasetItemLineageResponse,
    DatasetListResponse,
    DatasetMemberResponse,
    DatasetResponse,
    DatasetVersionLineageResponse,
    DatasetVersionListItemResponse,
    DatasetVersionMembersPageResponse,
    DatasetVersionResponse,
    MoveDatasetRequest,
    PublishDatasetVersionRequest,
    RegressRevisionsRequest,
    SaveDatasetItemDraftRequest,
    UpdateDatasetRequest,
)
from apps.api.schemas.workflow import DraftSnapshotResponse
from apps.api.services.access import AuthenticatedContext, assert_workspace_module_access
from apps.api.services.datasets import (
    create_dataset,
    derive_dataset_draft,
    get_dataset,
    get_dataset_item_lineage,
    get_dataset_version,
    get_dataset_version_lineage,
    list_dataset_items,
    list_dataset_version_members_with_diff,
    list_dataset_versions,
    list_datasets,
    move_dataset,
    publish_dataset_version,
    regress_revisions,
    save_dataset_item_draft,
    update_dataset,
)

from apps.api.services.datasets.reviews import decide_draft
from apps.api.services.datasets.items import get_item_detail, get_item_page

router = APIRouter(prefix="/workspaces/{workspace_id}/datasets", tags=["datasets"])


@router.get("", response_model=DatasetListResponse)
def get_datasets(
    workspace_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    folder_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DatasetListResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    return list_datasets(
        db,
        workspace_id=workspace_id,
        user_id=auth.user.id,
        folder_id=folder_id,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=DatasetResponse, status_code=status.HTTP_201_CREATED)
def post_create_dataset(
    workspace_id: UUID,
    payload: CreateDatasetRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    return create_dataset(
        db,
        workspace_id=workspace_id,
        user_id=auth.user.id,
        folder_id=payload.folder_id,
        template_id=payload.template_id,
        name=payload.name,
        description=payload.description,
        language=payload.language,
    )


@router.get("/versions", response_model=list[DatasetVersionListItemResponse])
def get_versions_list(
    workspace_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    purpose: DatasetPurpose | None = None,
    dataset_id: UUID | None = None,
) -> list[DatasetVersionListItemResponse]:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    return list_dataset_versions(
        db,
        workspace_id=workspace_id,
        user_id=auth.user.id,
        purpose=purpose,
        dataset_id=dataset_id,
    )


@router.get("/versions/{version_id}", response_model=DatasetVersionResponse)
def get_version_detail(
    workspace_id: UUID,
    version_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetVersionResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    return get_dataset_version(db, workspace_id, auth.user.id, version_id)


@router.get("/versions/{version_id}/lineage", response_model=DatasetVersionLineageResponse)
def get_version_lineage(
    workspace_id: UUID,
    version_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetVersionLineageResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    return get_dataset_version_lineage(db, workspace_id=workspace_id, user_id=auth.user.id, version_id=version_id)


@router.get("/versions/{version_id}/members", response_model=DatasetVersionMembersPageResponse)
def get_version_members_diff(
    workspace_id: UUID,
    version_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    search: str | None = None,
    diff_status: MemberDiffStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DatasetVersionMembersPageResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    return list_dataset_version_members_with_diff(
        db,
        workspace_id=workspace_id,
        user_id=auth.user.id,
        version_id=version_id,
        search=search,
        diff_status=diff_status,
        limit=limit,
        offset=offset,
    )


@router.get("/{dataset_id}/items", response_model=list[DatasetItemDetailResponse])
def get_dataset_items(
    workspace_id: UUID,
    dataset_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    version_id: UUID | None = None,
) -> list[DatasetItemDetailResponse]:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    return list_dataset_items(
        db,
        workspace_id=workspace_id,
        user_id=auth.user.id,
        dataset_id=dataset_id,
        version_id=version_id,
    )


@router.get("/{dataset_id}/items/page", response_model=DatasetItemPage)
def get_dataset_item_page(
    workspace_id: UUID, dataset_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    version_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DatasetItemPage:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    return get_item_page(db, workspace_id, auth.user.id, dataset_id, version_id, limit, offset)


@router.get("/{dataset_id}/items/{source_item_id}", response_model=DatasetItemDetailResponse)
def get_single_dataset_item(
    workspace_id: UUID, dataset_id: UUID, source_item_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    version_id: UUID | None = None,
) -> DatasetItemDetailResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    return get_item_detail(db, workspace_id, auth.user.id, dataset_id, source_item_id, version_id)


@router.post("/{dataset_id}/items/{source_item_id}/review", response_model=DatasetDraftReviewResult)
def review_dataset_draft(
    workspace_id: UUID, dataset_id: UUID, source_item_id: UUID, payload: DatasetDraftReviewRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)], db: Annotated[Session, Depends(get_db)],
) -> DatasetDraftReviewResult:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    return decide_draft(db, workspace_id, auth.user.id, dataset_id, source_item_id, payload)


@router.put("/{dataset_id}/items/{source_item_id}/draft", response_model=DraftSnapshotResponse)
def put_dataset_item_draft(
    workspace_id: UUID,
    dataset_id: UUID,
    source_item_id: UUID,
    payload: SaveDatasetItemDraftRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> DraftSnapshotResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    return save_dataset_item_draft(
        db,
        workspace_id=workspace_id,
        user_id=auth.user.id,
        dataset_id=dataset_id,
        source_item_id=source_item_id,
        payload=payload.payload,
        expected_version=payload.expected_version,
        request_id=payload.request_id,
        baseline_revision_id=payload.baseline_revision_id,
    )


@router.get("/{dataset_id}/items/{source_item_id}/lineage", response_model=DatasetItemLineageResponse)
def get_item_lineage(
    workspace_id: UUID,
    dataset_id: UUID,
    source_item_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetItemLineageResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    return get_dataset_item_lineage(
        db,
        workspace_id=workspace_id,
        user_id=auth.user.id,
        dataset_id=dataset_id,
        source_item_id=source_item_id,
    )


@router.post("/{dataset_id}/derive-draft", response_model=DatasetResponse)
def post_derive_dataset_draft(
    workspace_id: UUID,
    dataset_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    return derive_dataset_draft(
        db,
        workspace_id=workspace_id,
        user_id=auth.user.id,
        dataset_id=dataset_id,
    )


@router.get("/{dataset_id}", response_model=DatasetResponse)
def get_dataset_detail(
    workspace_id: UUID,
    dataset_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    return get_dataset(db, workspace_id, auth.user.id, dataset_id)


@router.patch("/{dataset_id}", response_model=DatasetResponse)
def patch_dataset(
    workspace_id: UUID,
    dataset_id: UUID,
    payload: UpdateDatasetRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    return update_dataset(
        db,
        workspace_id=workspace_id,
        user_id=auth.user.id,
        dataset_id=dataset_id,
        name=payload.name,
        description=payload.description,
        language=payload.language,
        folder_id=payload.folder_id,
    )


@router.post("/{dataset_id}/move", response_model=DatasetResponse)
def post_move_dataset(
    workspace_id: UUID,
    dataset_id: UUID,
    payload: MoveDatasetRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    return move_dataset(
        db,
        workspace_id=workspace_id,
        user_id=auth.user.id,
        dataset_id=dataset_id,
        target_folder_id=payload.folder_id,
    )


@router.post("/{dataset_id}/regress", response_model=list[DatasetMemberResponse])
def post_regress_revisions(
    workspace_id: UUID,
    dataset_id: UUID,
    payload: RegressRevisionsRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[DatasetMemberResponse]:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    return regress_revisions(
        db,
        workspace_id=workspace_id,
        user_id=auth.user.id,
        dataset_id=dataset_id,
        accepted_revision_ids=payload.accepted_revision_ids,
    )


@router.post("/{dataset_id}/versions", response_model=DatasetVersionResponse, status_code=status.HTTP_201_CREATED)
def post_publish_version(
    workspace_id: UUID,
    dataset_id: UUID,
    payload: PublishDatasetVersionRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetVersionResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.DATASETS)
    return publish_dataset_version(
        db,
        workspace_id=workspace_id,
        user_id=auth.user.id,
        dataset_id=dataset_id,
        purpose=payload.purpose,
        parent_version_id=payload.parent_version_id,
        split_batch_id=payload.split_batch_id,
        split_seed=payload.split_seed,
        selection_criteria=payload.selection_criteria,
        source_item_ids=payload.source_item_ids,
    )
