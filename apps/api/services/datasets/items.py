"""Bounded sample browsing and direct links to draft or frozen items."""

from uuid import UUID

from sqlalchemy import String, and_, cast, func, literal, select
from sqlalchemy.orm import Session

from apps.api.core.errors import DatasetError
from apps.api.db.models.datasets import DatasetMember, DatasetVersion, VersionMember
from apps.api.db.models.workflow import DraftHead, SourceItem
from apps.api.enums.workflow import DraftModule
from apps.api.enums.datasets import DatasetErrorCode
from apps.api.schemas.datasets import DatasetItemDetailResponse, DatasetItemPage, DatasetItemSummary
from apps.api.services.datasets.reviews import changed_answers, review_info
from apps.api.services.media import with_media_download_urls
from apps.api.services.datasets.regression import get_dataset, list_dataset_items


def get_item_page(
    db: Session, workspace_id: UUID, user_id: UUID, dataset_id: UUID,
    version_id: UUID | None, limit: int, offset: int,
) -> DatasetItemPage:
    dataset = get_dataset(db, workspace_id, user_id, dataset_id)
    if version_id is None:
        query = (
            select(SourceItem.id, SourceItem.stable_sample_key, func.coalesce(DraftHead.current_version, 0))
            .join(DatasetMember, DatasetMember.source_item_id == SourceItem.id)
            .outerjoin(DraftHead, and_(
                DraftHead.workspace_id == workspace_id,
                DraftHead.module == DraftModule.DATASET.value,
                DraftHead.entity_id == str(dataset_id) + ":" + cast(SourceItem.id, String),
                DraftHead.baseline_ref == cast(DatasetMember.accepted_revision_id, String),
                DraftHead.is_closed.is_(False),
            ))
            .where(DatasetMember.dataset_id == dataset.id)
        )
        total = dataset.member_count
    else:
        version = db.scalar(select(DatasetVersion.id).where(
            DatasetVersion.dataset_id == dataset.id, DatasetVersion.id == version_id,
        ))
        if version is None:
            raise DatasetError(404, DatasetErrorCode.VERSION_NOT_FOUND, "Dataset version not found")
        query = select(VersionMember.source_item_id, VersionMember.stable_sample_key, literal(0)).where(
            VersionMember.version_id == version_id
        )
        total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    sample_id, sample_key, _ = query.selected_columns
    rows = db.execute(query.order_by(sample_key, sample_id).offset(offset).limit(limit))
    return DatasetItemPage(total=total, items=[
        DatasetItemSummary(source_item_id=item_id, stable_sample_key=key, draft_version=version)
        for item_id, key, version in rows
    ])


def get_item_detail(
    db: Session, workspace_id: UUID, user_id: UUID, dataset_id: UUID,
    source_item_id: UUID, version_id: UUID | None,
    *, include_media_urls: bool = True,
) -> DatasetItemDetailResponse:
    items = list_dataset_items(
        db, workspace_id=workspace_id, user_id=user_id, dataset_id=dataset_id,
        version_id=version_id, source_item_id=source_item_id,
    )
    if not items:
        raise DatasetError(404, DatasetErrorCode.DATASET_NOT_FOUND, "Dataset item not found")
    item = items[0]
    if version_id is None and item.draft_version:
        pending = changed_answers(db, dataset_id, [source_item_id])
        if pending and pending[0].draft.version == item.draft_version and pending[0].accepted.id == item.accepted_revision_id:
            item.review = review_info(db, pending[0], user_id)
    if include_media_urls:
        item.input_payload = with_media_download_urls(item.input_payload, workspace_id=workspace_id)
    return item
