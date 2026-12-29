from datetime import timedelta
from hashlib import sha256
from time import monotonic
from uuid import UUID

from sqlalchemy import func, select, text

from apps.api.core.errors import CedarError
from apps.api.db.base import utcnow
from apps.api.db.models.access import WorkspaceMember
from apps.api.db.models.navigator import (
    ActionRow,
    ConversationRow,
    MessageRow,
    RunRow,
    ToolCallRow,
)
from apps.api.enums.navigator import Destination, RunState
from apps.api.schemas.navigator import (
    PREFERENCES,
    Ask,
    Capabilities,
    Conversation,
    Evidence,
    Feature,
    Language,
    Message,
    Memory,
    Rate,
    Rename,
    Run,
)
from apps.api.services.navigator import actions, planner
from apps.api.services.navigator.catalog import documents, search_features
from apps.api.services.navigator.context import roll_local_history
from apps.api.services.navigator.agent import plan
from apps.api.services.navigator.natural import review
from apps.api.services.navigator.semantic import roll
from apps.api.services.navigator.memory import memories
from apps.api.services.navigator.registry import TOOLS, WRITES
from apps.api.services.navigator.resources import version_visible
from apps.api.services.navigator.scope import Scope, conflict, missing
from apps.api.services.navigator.tools import (
    Result,
    access_index,
    choice_source,
    evaluation_ref,
    respond,
    select_choice,
    visible,
)

ACTIVE = (RunState.PENDING, RunState.RUNNING)


def features(
    scope: Scope, language: Language, page: Destination | None, query: str
) -> list[Feature]:
    return search_features(scope.allowed, language, query, page)


def capabilities(
    scope: Scope, language: Language, page: Destination | None
) -> Capabilities:
    preferences = PREFERENCES
    return Capabilities(
        model_enabled=scope.settings.model_enabled
        and scope.settings.review_text is not None,
        operations=[
            actions.OPERATION.validate_python(name)
            for name, d in WRITES.items()
            if scope.settings.writes_enabled and d in scope.allowed
        ],
        topics={
            doc.feature.id: doc.feature.title
            for doc in documents(language)
            if doc.feature.destination in scope.allowed
        },
        suggestions=features(scope, language, page, ""),
        preferences=preferences,
    )


def owned(scope: Scope, cid: UUID, *, lock: bool = False) -> ConversationRow:
    query = select(ConversationRow).where(
        ConversationRow.id == cid, ConversationRow.member_id == scope.member_id
    )
    row = scope.db.scalar(query.with_for_update() if lock else query)
    if not row:
        raise missing()
    return row


def describe_all(scope: Scope, rows: list[ConversationRow]) -> list[Conversation]:
    items = {row.id: Conversation.model_validate(row) for row in rows}
    if not items:
        return []
    # A renamed title can depend on any result. Validate the whole page together.
    entries = [
        (cid, Evidence.model_validate(raw))
        for cid, raw in scope.db.execute(
            select(MessageRow.conversation_id, MessageRow.evidence).where(
                MessageRow.conversation_id.in_(items.keys())
            )
        )
    ]
    access = access_index(scope, [item for _, item in entries])
    for cid, evidence in entries:
        if not access.allows(scope, evidence):
            items[cid].title = ""
    for cid, rid in scope.db.execute(
        select(RunRow.conversation_id, RunRow.request_id).where(
            RunRow.conversation_id.in_(items.keys()), RunRow.state.in_(ACTIVE)
        )
    ):
        items[cid].active_request = rid
    return list(items.values())


def describe(scope: Scope, row: ConversationRow) -> Conversation:
    return describe_all(scope, [row])[0]


def recent(scope: Scope, limit: int, offset: int) -> list[Conversation]:
    rows = scope.db.scalars(
        select(ConversationRow)
        .where(ConversationRow.member_id == scope.member_id)
        .order_by(ConversationRow.updated_at.desc(), ConversationRow.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return describe_all(scope, list(rows))


def create(scope: Scope) -> Conversation:
    row = ConversationRow(member_id=scope.member_id)
    scope.db.add(row)
    scope.db.commit()
    return Conversation.model_validate(row)


def rename(scope: Scope, cid: UUID, data: Rename) -> Conversation:
    row = owned(scope, cid, lock=True)
    if row.version != data.version:
        raise conflict()
    row.title = data.title
    row.version += 1
    scope.db.flush()
    item = describe(scope, row)
    scope.db.commit()
    return item


def delete(scope: Scope, cid: UUID) -> None:
    thread = owned(scope, cid, lock=True)
    actions.invalidate(scope, cid)
    scope.db.delete(thread)
    scope.db.commit()


def history(scope: Scope, cid: UUID, before: int | None, limit: int) -> list[Message]:
    owned(scope, cid)
    query = select(MessageRow).where(MessageRow.conversation_id == cid)
    if before is not None:
        query = query.where(MessageRow.sequence < before)
    rows = scope.db.scalars(
        query.order_by(MessageRow.sequence.desc()).limit(limit)
    ).all()
    messages = [Message.model_validate(row) for row in reversed(rows)]
    access = access_index(scope, [msg.evidence for msg in messages])
    return [msg for msg in messages if access.allows(scope, msg.evidence)]


def find_run(scope: Scope, cid: UUID, request_id: UUID) -> RunRow:
    row = scope.db.scalar(
        select(RunRow).where(
            RunRow.conversation_id == cid, RunRow.request_id == request_id
        )
    )
    if not row:
        raise missing()
    if row.state in ACTIVE and row.deadline <= utcnow():
        row.state = RunState.TIMED_OUT
    return row


def snapshot(scope: Scope, conversation: ConversationRow, run: RunRow) -> Run:
    answer = scope.db.get(MessageRow, run.answer_id) if run.answer_id else None
    result = Run(
        id=run.id,
        request_id=run.request_id,
        state=RunState(run.state),
        stage=run.stage if run.state in ACTIVE else run.state,
        fallback=run.fallback,
        feedback=run.feedback,
        version=conversation.version,
    )
    if answer and visible(scope, Evidence.model_validate(answer.evidence)):
        result.answer = Message.model_validate(answer)
    scope.db.commit()
    return result


def status(
    scope: Scope,
    cid: UUID,
    request_id: UUID,
    *,
    cancel: bool = False,
    rating: Rate | None = None,
) -> Run:
    row = owned(scope, cid, lock=True)
    run = find_run(scope, cid, request_id)
    if cancel and run.state in ACTIVE:
        run.state = RunState.CANCELLED
    if rating:
        if run.state != RunState.COMPLETED:
            raise conflict()
        answer = scope.db.get(MessageRow, run.answer_id)
        if not answer or not visible(scope, Evidence.model_validate(answer.evidence)):
            raise missing()
        if rating.feature_id and rating.feature_id not in {
            f.id for f in Evidence.model_validate(answer.evidence).features
        }:
            raise CedarError(422, "navigator.feature", "Unknown feature")
        if rating.feedback:
            run.feedback = rating.feedback
        if rating.navigation:
            run.navigation = rating.navigation
    return snapshot(scope, row, run)


def register(scope: Scope, cid: UUID, ask: Ask) -> Run | None:
    db = scope.db
    settings = scope.settings
    db.scalar(
        select(WorkspaceMember.id)
        .where(WorkspaceMember.id == scope.member_id)
        .with_for_update()
    )
    db.execute(
        text("SELECT pg_advisory_xact_lock(:user)"),
        {"user": scope.user_id.int % (2**62)},
    )
    row = owned(scope, cid, lock=True)
    # Preserve replay of read requests created before d107 added the optional draft.
    payload = ask.model_dump_json(exclude={"draft"} if ask.draft is None else None)
    digest = sha256(payload.encode()).hexdigest()
    existing = db.scalar(
        select(RunRow).where(
            RunRow.conversation_id == cid, RunRow.request_id == ask.request_id
        )
    )
    if existing:
        if existing.fingerprint != digest:
            raise conflict()
        return status(scope, cid, ask.request_id)
    if row.version != ask.version:
        raise conflict()
    active = db.scalar(
        select(RunRow).where(RunRow.conversation_id == cid, RunRow.state.in_(ACTIVE))
    )
    if active:
        if active.deadline > utcnow():
            raise conflict()
        active.state = RunState.TIMED_OUT
        db.flush()
    if ask.retry_of and find_run(scope, cid, ask.retry_of).state not in (
        RunState.FAILED,
        RunState.TIMED_OUT,
        RunState.CANCELLED,
    ):
        raise conflict()
    count = db.scalar(
        select(func.count())
        .select_from(MessageRow)
        .join(ConversationRow)
        .join(WorkspaceMember)
        .where(
            WorkspaceMember.user_id == scope.user_id,
            MessageRow.role == "user",
            MessageRow.created_at >= utcnow() - timedelta(minutes=1),
        )
    )
    in_flight = db.scalar(
        select(func.count())
        .select_from(RunRow)
        .join(ConversationRow, ConversationRow.id == RunRow.conversation_id)
        .join(WorkspaceMember)
        .where(
            WorkspaceMember.user_id == scope.user_id,
            RunRow.state.in_(ACTIVE),
            RunRow.deadline > utcnow(),
        )
    )
    if (count and count >= settings.queries_per_minute) or (
        in_flight and in_flight >= settings.concurrent_per_user
    ):
        raise CedarError(429, "navigator.limit", "Please wait before asking again")
    evidence = Evidence(page=ask.page)
    if ask.choice:
        choice_source(scope, cid, ask)
    if ask.page:
        if ask.page.page not in scope.allowed:
            raise missing()
        if ask.page.version_id and not version_visible(scope, ask.page.version_id):
            raise missing()
        evidence.requires = [ask.page.page]
        if ask.page.task_id:
            evidence.evaluations = [
                evaluation_ref(
                    scope,
                    ask.page.task_id,
                    ask.page.attempt_id,
                    latest=not ask.page.attempt_id,
                )
            ]
    if ask.draft:
        actions.labels(scope, ask.draft)
    actions.invalidate(scope, cid)
    sequence = (
        db.scalar(
            select(func.max(MessageRow.sequence)).where(
                MessageRow.conversation_id == cid
            )
        )
        or 0
    )
    message = MessageRow(
        conversation_id=cid,
        request_id=ask.request_id,
        role="user",
        language=ask.language,
        text=ask.text,
        sequence=sequence + 1,
        evidence=evidence.model_dump(mode="json"),
    )
    row.version += 1
    db.add(message)
    db.flush()
    db.add(
        RunRow(
            conversation_id=cid,
            input_id=message.id,
            request_id=ask.request_id,
            fingerprint=digest,
            state=RunState.PENDING,
            retry_of=ask.retry_of,
            deadline=utcnow() + timedelta(seconds=settings.request_timeout_seconds),
        )
    )
    db.commit()
    return None


def offline(scope: Scope, cid: UUID, ask: Ask, preferences: list[Memory]) -> Result:
    """Only invoked for a local request or after the online attempt has stopped."""
    return planner.local_route(scope, ask) or respond(scope, cid, ask, preferences)


def submit(scope: Scope, cid: UUID, ask: Ask) -> Run:
    existing = register(scope, cid, ask)
    if existing:
        return existing
    db = scope.db
    try:
        scope = scope.refresh()
        thread = owned(scope, cid, lock=True)
        run = find_run(scope, cid, ask.request_id)
        if run.state != RunState.PENDING:
            return snapshot(scope, thread, run)
        run.stage = "querying"
        run.state = RunState.RUNNING
        # Resolve "latest" once, at submission, even if the task reruns during lookup.
        initial = db.get(MessageRow, run.input_id)
        if not initial:
            raise missing()
        page_evidence = Evidence.model_validate(initial.evidence)
        page_refs = page_evidence.evaluations
        if ask.page and page_refs:
            ask.page.attempt_id = page_refs[0].attempt_id
        usage = roll_local_history(scope, thread, initial)
        db.commit()
        requested = bool(
            ask.allow_model
            and scope.settings.model_enabled
            and not ask.draft
            and not ask.choice
        )
        current = review(scope, cid, "current", ask.text) if requested else None
        result = None
        if current:
            preferences = memories(scope, active=True, question=ask, online=True)
            blocked = roll(scope, run.id, cid, ask, page_evidence, preferences)
            if blocked:
                run.fallback = blocked
            else:
                result = plan(
                    scope, run.id, cid, ask, page_evidence, preferences, current
                )
        elif requested:
            run.fallback = "text_not_approved"
        local = result is None
        if local:
            db.flush()
            scope = scope.refresh()
            run = find_run(scope, cid, ask.request_id)
            if run.state != RunState.RUNNING or run.fallback == "stale":
                if run.state == RunState.RUNNING:
                    run.state = RunState.CANCELLED
                return snapshot(scope, owned(scope, cid), run)
            start = monotonic()
            db.execute(text("SET LOCAL statement_timeout = '5s'"))
            preferences = memories(
                scope, active=True, question=ask, online=bool(ask.draft or ask.choice)
            )
            if ask.draft:
                result = planner.preview(scope, ask)
            elif ask.choice:
                result = select_choice(scope, cid, ask, preferences)
                TOOLS[result.tool].validate(scope.allowed, result.evidence)
            else:
                result = offline(scope, cid, ask, preferences)
            elapsed = int((monotonic() - start) * 1000)
            if elapsed > 5000:
                raise CedarError(504, "navigator.timeout", "Query timed out")
            db.commit()
        assert result is not None
        scope = scope.refresh()
        thread = owned(scope, cid, lock=True)
        run = find_run(scope, cid, ask.request_id)
        if run.state != RunState.RUNNING:
            return snapshot(scope, thread, run)
        if (
            run.fallback == "stale"
            or thread.version != ask.version + 1
            or not visible(scope, result.evidence)
            or (
                not ask.ignore_memory
                and preferences
                != memories(
                    scope,
                    active=True,
                    question=ask,
                    online=not local or bool(ask.draft or ask.choice),
                )
            )
        ):
            run.state = RunState.CANCELLED
            return snapshot(scope, thread, run)
        question = db.get(MessageRow, run.input_id)
        if not question or not visible(
            scope, Evidence.model_validate(question.evidence)
        ):
            raise missing()
        if result.evidence.operation:
            raw = db.scalar(
                select(MessageRow.evidence)
                .where(
                    MessageRow.conversation_id == cid, MessageRow.role == "assistant"
                )
                .order_by(MessageRow.sequence.desc())
                .limit(1)
            )
            if raw:
                previous = Evidence.model_validate(raw)
                if ask.draft and previous.operation == ask.draft.tool:
                    result.evidence.remaining = previous.remaining
                elif (
                    previous.action_id
                    and previous.remaining
                    and result.evidence.operation == previous.remaining[0]
                ):
                    completed = db.get(ActionRow, previous.action_id)
                    if (
                        completed
                        and completed.state == "succeeded"
                        and completed.conversation_id == cid
                    ):
                        result.evidence.remaining = previous.remaining[1:]
        if ask.draft:
            result.evidence.action_id = actions.prepare(
                scope, run, ask.draft, thread.version
            )
        if usage:
            result.evidence.compacted = usage.compacted
            run.budget = {
                "schema_version": 1,
                **(run.budget or {}),
                "local": usage.model_dump(mode="json"),
            }
        # Protect the user's words and generated title with the same dependencies.
        deps = Evidence.model_validate(question.evidence)
        deps.requires.extend(card.destination for card in result.evidence.features)
        deps.requires.extend(result.evidence.requires)
        deps.evaluations.extend(result.evidence.evaluations)
        deps.resources.extend(result.evidence.resources)
        question.evidence = deps.model_dump(mode="json")
        if not thread.title:
            # Never copy a private question or a business identifier into the sidebar.
            if result.evidence.features:
                thread.title = result.evidence.features[0].title[:80]
            elif result.evidence.evaluations:
                thread.title = (
                    "评估诊断" if ask.language == "zh-CN" else "Evaluation details"
                )
            else:
                thread.title = (
                    "工作区查询" if ask.language == "zh-CN" else "Workspace search"
                )
        thread.updated_at = utcnow()
        answer = MessageRow(
            conversation_id=cid,
            request_id=ask.request_id,
            role="assistant",
            language=ask.language,
            text=result.text,
            sequence=question.sequence + 1,
            evidence=result.evidence.model_dump(mode="json"),
        )
        db.add(answer)
        if local:
            last = (
                db.scalar(
                    select(func.max(ToolCallRow.ordinal)).where(
                        ToolCallRow.run_id == run.id
                    )
                )
                or 0
            )
            db.add(
                ToolCallRow(
                    conversation_id=cid,
                    request_id=ask.request_id,
                    run_id=run.id,
                    ordinal=last + 1,
                    name=result.tool,
                    origin=TOOLS[result.tool].origin
                    if result.tool in TOOLS
                    else "navigator_native",
                    tool_version=1,
                    outcome=planner.projection(result).code.value,
                    elapsed_ms=elapsed,
                    result_count=planner.projection(result).data.count,
                )
            )
        db.flush()
        run.answer_id, run.state = answer.id, RunState.COMPLETED
        return snapshot(scope, thread, run)
    except Exception:
        db.rollback()
        thread = owned(scope, cid, lock=True)
        failed = find_run(scope, cid, ask.request_id)
        if failed.state in ACTIVE:
            failed.state = RunState.FAILED
        db.commit()
        raise
