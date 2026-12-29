from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from apps.api.core.errors import CedarError
from apps.api.db.base import utcnow
from apps.api.db.models.access import WorkspaceMember
from apps.api.db.models.navigator import ConversationRow, MemoryRow, MessageRow
from apps.api.enums.navigator import Preference
from apps.api.schemas.navigator import (
    Ask,
    ChangeMemory,
    ClearMemories,
    ConfirmMemory,
    Memory,
)
from apps.api.services.navigator.catalog import get_feature_guide, search_features
from apps.api.services.navigator.scope import Scope, conflict, missing


def memories(
    scope: Scope,
    *,
    active: bool = False,
    question: Ask | None = None,
    online: bool = False,
) -> list[Memory]:
    stmt = select(MemoryRow).where(MemoryRow.member_id == scope.member_id)
    if question:
        if question.ignore_memory:
            return []
        keys = set(Preference) - {Preference.LANGUAGE}
        candidates = (
            []
            if online
            else search_features(
                scope.allowed,
                question.language,
                question.text,
                question.page.page if question.page else None,
            )
        )
        topics = ["workspace"]
        if len(candidates) == 1:
            topics.append(candidates[0].id)
        if (
            question.choice
            or (question.page and question.page.task_id)
            or any(c.id == "evaluations.report" for c in candidates)
        ) and get_feature_guide(scope.allowed, question.language, "evaluations.report"):
            topics = ["workspace", "evaluations.report"]
        stmt = stmt.where(MemoryRow.key.in_(keys), MemoryRow.topic.in_(topics))
    if active:
        stmt = stmt.where(
            MemoryRow.enabled.is_(True),
            MemoryRow.expires_at.is_(None) | (MemoryRow.expires_at > utcnow()),
        )
    rows = [
        Memory.model_validate(row)
        for row in scope.db.scalars(stmt.order_by(MemoryRow.key, MemoryRow.topic))
    ]
    if not question:
        return rows
    # A scoped value overrides the workspace default for that key only.
    selected = {
        item.key: item for item in sorted(rows, key=lambda m: m.topic != "workspace")
    }
    remaining = scope.settings.context.memory
    matches: list[Memory] = []
    for item in sorted(selected.values(), key=lambda m: -(m.importance or 50)):
        size = len(item.value.encode()) + len(item.topic) + 32
        if size <= remaining:
            matches.append(item)
            remaining -= size
    return matches


def check_source(scope: Scope, data: ConfirmMemory) -> None:
    if not data.source_id:
        return
    row = scope.db.scalar(
        select(MessageRow)
        .join(ConversationRow)
        .where(
            ConversationRow.member_id == scope.member_id,
            MessageRow.id == data.source_id,
            MessageRow.role == "user",
        )
    )
    if not row or data.value not in row.text:
        raise missing()
    from apps.api.schemas.navigator import Evidence
    from apps.api.services.navigator.tools import visible

    if not visible(scope, Evidence.model_validate(row.evidence)):
        raise missing()


def create_memory(scope: Scope, data: ConfirmMemory) -> Memory:
    scope.db.scalar(
        select(WorkspaceMember.id)
        .where(WorkspaceMember.id == scope.member_id)
        .with_for_update()
    )
    if data.topic != "workspace" and not get_feature_guide(
        scope.allowed, "en", data.topic
    ):
        raise missing()
    count = scope.db.scalar(
        select(func.count())
        .select_from(MemoryRow)
        .where(MemoryRow.member_id == scope.member_id)
    )
    if count and count >= 100:
        raise CedarError(
            409, "navigator.capacity", "At most 100 preferences per workspace"
        )
    check_source(scope, data)
    row = MemoryRow(
        category="preference" if data.key == Preference.NOTE else None,
        member_id=scope.member_id,
        **data.model_dump(exclude={"confirmed"}),
    )
    scope.db.add(row)
    try:
        scope.db.commit()
    except IntegrityError as exc:
        scope.db.rollback()
        raise conflict() from exc
    return Memory.model_validate(row)


def select_memory(scope: Scope, memory_id: UUID, version: int) -> MemoryRow:
    row = scope.db.scalar(
        select(MemoryRow)
        .where(
            MemoryRow.id == memory_id,
            MemoryRow.member_id == scope.member_id,
        )
        .with_for_update()
    )
    if not row:
        raise missing()
    if row.version != version:
        raise conflict()
    return row


def update_memory(scope: Scope, memory_id: UUID, data: ChangeMemory) -> Memory:
    row = select_memory(scope, memory_id, data.version)
    if data.topic != "workspace" and not get_feature_guide(
        scope.allowed, "en", data.topic
    ):
        raise missing()
    if data.key != row.key or data.topic != row.topic:
        raise conflict()
    check_source(scope, data)
    row.source_id = data.source_id
    row.importance = data.importance
    row.value, row.enabled, row.expires_at = data.value, data.enabled, data.expires_at
    row.version += 1
    scope.db.commit()
    return Memory.model_validate(row)


def delete_memory(scope: Scope, memory_id: UUID, version: int) -> None:
    scope.db.delete(select_memory(scope, memory_id, version))
    scope.db.commit()


def clear(scope: Scope, data: ClearMemories) -> None:
    scope.db.scalar(
        select(WorkspaceMember.id)
        .where(WorkspaceMember.id == scope.member_id)
        .with_for_update()
    )
    rows = scope.db.scalars(
        select(MemoryRow)
        .where(MemoryRow.member_id == scope.member_id)
        .with_for_update()
    ).all()
    if {row.id: row.version for row in rows} != data.versions:
        raise conflict()
    for row in rows:
        scope.db.delete(row)
    scope.db.commit()
