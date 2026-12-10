"""Shared versioned draft service used by both Annotation and Dataset modules (D0)."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.core.errors import WorkflowError
from apps.api.db.models.workflow import DraftHead, DraftVersion
from apps.api.enums.workflow import DraftModule, WorkflowErrorCode
from apps.api.schemas.workflow import DraftSnapshotResponse


@dataclass(frozen=True)
class DraftKey:
    workspace_id: UUID
    module: DraftModule
    entity_id: str
    baseline_ref: str = ""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _to_snapshot(head: DraftHead, version: DraftVersion) -> DraftSnapshotResponse:
    return DraftSnapshotResponse(
        draft_id=head.id,
        workspace_id=head.workspace_id,
        module=DraftModule(head.module),
        entity_id=head.entity_id,
        baseline_ref=head.baseline_ref,
        version=version.version,
        is_closed=head.is_closed,
        payload=dict(version.payload),
        author_id=version.author_id,
        updated_at=version.created_at,
    )


def load_draft(db: Session, key: DraftKey) -> DraftSnapshotResponse | None:
    """Return latest saved draft snapshot for key, or None if no draft exists."""
    head = db.scalar(
        select(DraftHead).where(
            DraftHead.workspace_id == key.workspace_id,
            DraftHead.module == key.module.value,
            DraftHead.entity_id == key.entity_id,
            DraftHead.baseline_ref == key.baseline_ref,
        )
    )
    if head is None or head.current_version == 0:
        return None
    latest = db.scalar(
        select(DraftVersion).where(
            DraftVersion.draft_id == head.id,
            DraftVersion.version == head.current_version,
        )
    )
    if latest is None:
        return None
    return _to_snapshot(head, latest)


def save_draft(
    db: Session,
    *,
    key: DraftKey,
    payload: dict[str, Any],
    expected_version: int,
    actor_user_id: UUID,
    request_id: str,
) -> DraftSnapshotResponse:
    """Append a new draft version within the caller's transaction (does not commit)."""
    head = db.scalar(
        select(DraftHead)
        .where(
            DraftHead.workspace_id == key.workspace_id,
            DraftHead.module == key.module.value,
            DraftHead.entity_id == key.entity_id,
            DraftHead.baseline_ref == key.baseline_ref,
        )
        .with_for_update()
    )

    if head is None:
        if expected_version != 0:
            raise WorkflowError(
                409,
                WorkflowErrorCode.DRAFT_VERSION_CONFLICT,
                f"Expected version {expected_version} but no draft exists yet",
            )
        head = DraftHead(
            workspace_id=key.workspace_id,
            module=key.module.value,
            entity_id=key.entity_id,
            baseline_ref=key.baseline_ref,
            current_version=0,
            is_closed=False,
            updated_by=actor_user_id,
        )
        db.add(head)
        db.flush()

    existing_req = db.scalar(
        select(DraftVersion).where(
            DraftVersion.draft_id == head.id,
            DraftVersion.request_id == request_id,
        )
    )
    if existing_req is not None:
        return _to_snapshot(head, existing_req)

    if head.is_closed:
        raise WorkflowError(409, WorkflowErrorCode.DRAFT_CLOSED, "Draft is already closed")

    if head.current_version != expected_version:
        raise WorkflowError(
            409,
            WorkflowErrorCode.DRAFT_VERSION_CONFLICT,
            f"Draft version conflict: expected {expected_version}, current is {head.current_version}",
        )

    next_version = head.current_version + 1
    now = _utcnow()
    ver = DraftVersion(
        draft_id=head.id,
        version=next_version,
        payload=dict(payload),
        author_id=actor_user_id,
        request_id=request_id,
        created_at=now,
    )
    head.current_version = next_version
    head.updated_by = actor_user_id
    head.updated_at = now
    db.add(ver)
    db.flush()
    return _to_snapshot(head, ver)


def close_draft(
    db: Session,
    *,
    key: DraftKey,
    expected_version: int | None,
    actor_user_id: UUID,
) -> DraftSnapshotResponse | None:
    """Close draft within caller's transaction so late saves are rejected while preserving history."""
    head = db.scalar(
        select(DraftHead)
        .where(
            DraftHead.workspace_id == key.workspace_id,
            DraftHead.module == key.module.value,
            DraftHead.entity_id == key.entity_id,
            DraftHead.baseline_ref == key.baseline_ref,
        )
        .with_for_update()
    )
    if head is None:
        return None
    if expected_version is not None and head.current_version != expected_version:
        raise WorkflowError(
            409,
            WorkflowErrorCode.DRAFT_VERSION_CONFLICT,
            f"Draft version conflict on close: expected {expected_version}, current is {head.current_version}",
        )
    head.is_closed = True
    head.updated_by = actor_user_id
    head.updated_at = _utcnow()
    db.flush()
    latest = db.scalar(
        select(DraftVersion).where(
            DraftVersion.draft_id == head.id,
            DraftVersion.version == head.current_version,
        )
    )
    return _to_snapshot(head, latest) if latest is not None else None
