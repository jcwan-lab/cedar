from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from apps.api.core.errors import CedarError
from apps.api.db.base import utcnow
from apps.api.db.models.access import WorkspaceMember
from apps.api.db.models.navigator import (
    ConversationRow,
    MemoryRow,
    MessageRow,
    MemorySettingRow,
)
from apps.api.enums.navigator import Preference
from apps.api.schemas.navigator import (
    Ask,
    ChangeMemory,
    ClearMemories,
    ConfirmMemory,
    Memory,
    MemorySetting,
    Evidence,
)
from apps.api.services.navigator.catalog import get_feature_guide, documents
from apps.api.services.navigator.scope import Scope, conflict, missing


def enabled(scope: Scope) -> bool:
    # During a rolling upgrade, keep chat usable without ever assuming consent.
    if scope.db.scalar(select(func.to_regclass("navigator_memory_setting"))) is None:
        return False
    return (
        scope.db.scalar(
            select(MemorySettingRow.enabled).where(
                MemorySettingRow.member_id == scope.member_id
            )
        )
        is not False
    )


def lock_member(scope: Scope) -> None:
    if not scope.db.scalar(
        select(WorkspaceMember.id)
        .where(WorkspaceMember.id == scope.member_id)
        .with_for_update()
    ):
        raise missing()


def set_enabled(scope: Scope, data: MemorySetting) -> MemorySetting:
    lock_member(scope)
    if scope.db.scalar(select(func.to_regclass("navigator_memory_setting"))) is None:
        raise CedarError(
            503, "navigator.memory_unavailable", "Memory settings are unavailable"
        )
    row = scope.db.get(MemorySettingRow, scope.member_id)
    if row is None:
        scope.db.add(MemorySettingRow(member_id=scope.member_id, enabled=data.enabled))
    else:
        row.enabled = data.enabled
    scope.db.commit()
    return data


def memories(
    scope: Scope,
    *,
    active: bool = False,
    question: Ask | None = None,
) -> list[Memory]:
    stmt = select(MemoryRow).where(MemoryRow.member_id == scope.member_id)
    if question:
        if question.ignore_memory or not enabled(scope):
            return []
        keys = set(Preference) - {Preference.LANGUAGE}
        topics = ["workspace"]
        if question.page and question.page.page in scope.allowed:
            topics.extend(
                doc.feature.id
                for doc in documents("en")
                if doc.feature.destination == question.page.page
            )
        if (
            question.choice or (question.page and question.page.task_id)
        ) and get_feature_guide(scope.allowed, question.language, "evaluations.report"):
            topics.append("evaluations.report")
        relevant = MemoryRow.topic.in_(topics)
        if question.allow_model and not question.choice:
            # Cross-page questions can select an authorized topic even when the
            # current page is unrelated. Values stay local until the model asks.
            visible_topics = [
                doc.feature.id
                for doc in documents("en")
                if doc.feature.destination in scope.allowed
            ]
            relevant = relevant | (
                (MemoryRow.category == "confirmed_quote")
                & MemoryRow.topic.in_(visible_topics)
            )
        stmt = stmt.where(MemoryRow.key.in_(keys), relevant)
    if active:
        stmt = stmt.where(
            MemoryRow.enabled.is_(True),
            MemoryRow.expires_at.is_(None) | (MemoryRow.expires_at > utcnow()),
        )
    rows = [
        Memory.model_validate(row)
        for row in scope.db.scalars(
            stmt.order_by(MemoryRow.updated_at.desc(), MemoryRow.id)
        )
    ]
    if not question:
        return rows
    # Keep distinct notes, with scoped preferences ahead of workspace defaults.
    selected: dict[tuple[Preference, str], Memory] = {}
    candidates: list[Memory] = []
    for item in sorted(rows, key=lambda m: m.topic == "workspace"):
        if item.category == "confirmed_quote" and question.allow_model:
            # Budget only the selected excerpts, after the first planning call.
            candidates.append(item)
            continue
        selected.setdefault(
            (item.key, item.value if item.key == Preference.NOTE else ""), item
        )
    remaining = scope.settings.context.memory
    matches: list[Memory] = []
    for item in sorted(
        selected.values(), key=lambda m: (m.topic == "workspace", -(m.importance or 50))
    ):
        size = len(item.value.encode()) + len(item.topic) + 32
        if size <= remaining:
            matches.append(item)
            remaining -= size
    return [*candidates, *matches]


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
    from apps.api.services.navigator.tools import visible

    if not visible(scope, Evidence.model_validate(row.evidence)):
        raise missing()


def create_memory(scope: Scope, data: ConfirmMemory) -> Memory:
    return _save(scope, data, proposed=False)


def _save(scope: Scope, data: ConfirmMemory, *, proposed: bool) -> Memory:
    lock_member(scope)
    if not enabled(scope):
        raise conflict()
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
        category="confirmed_quote"
        if proposed
        else "preference"
        if data.key == Preference.NOTE
        else None,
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
    try:
        scope.db.commit()
    except IntegrityError:
        scope.db.rollback()
        raise conflict() from None
    return Memory.model_validate(row)


def delete_memory(scope: Scope, memory_id: UUID, version: int) -> None:
    scope.db.delete(select_memory(scope, memory_id, version))
    scope.db.commit()


def clear(scope: Scope, data: ClearMemories) -> None:
    lock_member(scope)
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


def decide(scope: Scope, message_id: UUID, *, confirmed: bool) -> None:
    """Consume a server-generated suggestion exactly once, in the save transaction."""
    from apps.api.services.navigator.tools import visible

    lock_member(scope)
    answer = scope.db.scalar(
        select(MessageRow)
        .join(ConversationRow)
        .where(
            ConversationRow.member_id == scope.member_id,
            MessageRow.id == message_id,
            MessageRow.role == "assistant",
        )
        .with_for_update(of=MessageRow)
    )
    if not answer:
        raise missing()
    evidence = Evidence.model_validate(answer.evidence)
    suggestion = evidence.memory_proposal
    if (
        not suggestion
        or not evidence.generated
        or evidence.memory_action != "propose_memory"
    ):
        raise conflict()
    if not visible(scope, evidence):
        raise missing()
    evidence.memory_proposal = None
    evidence.memory_action = None
    answer.evidence = evidence.model_dump(mode="json")
    if not confirmed:
        scope.db.commit()
        return
    source = scope.db.scalar(
        select(MessageRow.id).where(
            MessageRow.conversation_id == answer.conversation_id,
            MessageRow.request_id == answer.request_id,
            MessageRow.role == "user",
        )
    )
    if not source:
        raise missing()
    _save(
        scope,
        ConfirmMemory(
            key=Preference.NOTE,
            topic=suggestion.topic,
            value=suggestion.quote,
            source_id=source,
            confirmed=True,
        ),
        proposed=True,
    )
