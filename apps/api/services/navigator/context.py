"""Budget whole units. Active tool exchanges must arrive as a single protected unit."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from pydantic import Field
from sqlalchemy import func, select

from apps.api.core.settings import ContextPolicy
from apps.api.db.models.navigator import (
    ConversationRow,
    MessageRow,
    RunRow,
)
from apps.api.db.serialization import CedarSchema
from apps.api.enums.navigator import RunState
from apps.api.services.navigator.scope import Scope


class Part(StrEnum):
    SYSTEM = "system"
    HISTORY = "history"
    WORKING = "working"
    MEMORY = "memory"
    BUSINESS = "business"
    TOOL = "tool"


@dataclass(frozen=True)
class Unit:
    key: str
    tokens: int
    protected: bool = False


type Sections = dict[Part, list[Unit]]


@dataclass(frozen=True)
class Window:
    sections: Sections
    before: int
    after: int
    global_pressure: bool
    urgent: bool
    borrowed: dict[Part, int]
    fits: bool
    can_generate: bool


def compact(policy: ContextPolicy, sections: Sections) -> Window:
    """Items in each section are ordered from least to most valuable."""
    if not policy.valid or any(u.tokens < 0 for group in sections.values() for u in group):
        raise ValueError("Invalid context budget")
    limits = {
        Part.SYSTEM: policy.system,
        Part.HISTORY: policy.history,
        Part.WORKING: policy.working,
        Part.MEMORY: policy.memory,
        Part.BUSINESS: policy.business,
        Part.TOOL: policy.tool,
    }
    retained = {part: list(sections.get(part, [])) for part in Part}
    sizes = {part: sum(unit.tokens for unit in retained[part]) for part in Part}
    before = sum(sizes.values())
    global_pressure = before >= policy.global_high
    urgent = sizes[Part.WORKING] >= policy.urgent

    def trim(part: Part, target: int) -> None:
        kept: list[Unit] = []
        for unit in retained[part]:
            if not unit.protected and sizes[part] > target:
                sizes[part] -= unit.tokens
            else:
                kept.append(unit)
        retained[part] = kept

    trim(Part.MEMORY, limits[Part.MEMORY])
    for part in (Part.BUSINESS, Part.TOOL, Part.WORKING, Part.HISTORY):
        if sizes[part] * 100 >= limits[part] * policy.local_high:
            trim(part, limits[part] * policy.local_target // 100)
    if global_pressure:
        for part in (Part.TOOL, Part.BUSINESS, Part.MEMORY, Part.WORKING, Part.HISTORY):
            remaining = sum(sizes.values()) - policy.global_target
            if remaining <= 0:
                break
            trim(part, sizes[part] - remaining)
    after = sum(sizes.values())
    borrowed = {part: size - limits[part] for part, size in sizes.items() if size > limits[part]}
    fits = after <= policy.total - policy.reserved and all(
        part in (Part.BUSINESS, Part.WORKING, Part.TOOL)
        and sizes[part] * 100 <= limits[part] * policy.borrow_percent
        for part in borrowed
    )
    return Window(
        retained, before, after, global_pressure, urgent, borrowed, fits, fits and after < policy.global_high
    )


class Segment(CedarSchema):
    start: int
    end: int
    turns: int
    last_list_sequence: int | None = None
    # Ignore the obsolete tool list on reads. Persist only range and list pointers.


class LocalHistory(CedarSchema):
    schema_version: Literal[1] = 1
    segments: list[Segment] = Field(default_factory=list)


class LocalUsage(CedarSchema):
    unit: Literal["utf8_bytes"] = "utf8_bytes"
    before: int
    after: int
    history: int
    cursor: int
    summary_version: int
    compacted: bool
    previous_cursor: int
    triggers: list[Literal["working", "history", "global"]]


def merge_history(history: LocalHistory, policy: ContextPolicy) -> None:
    """Coalesce ranges without advancing the persisted message cursor."""
    if len(history.segments) < 2 or len(history.model_dump_json().encode()) > 16000:
        return
    if (
        len(history.model_dump_json().encode()) * 100
        >= policy.history * policy.local_high
    ):
        history.segments = [
            Segment(
                start=history.segments[0].start,
                end=history.segments[-1].end,
                turns=sum(s.turns for s in history.segments),
                last_list_sequence=max(
                    (
                        s.last_list_sequence
                        for s in history.segments
                        if s.last_list_sequence
                    ),
                    default=None,
                ),
            )
        ]


def roll_local_history(
    scope: Scope, thread: ConversationRow, current: MessageRow
) -> LocalUsage | None:
    """Offline index only. Store sequence numbers, never user text or inferred facts.

    UTF-8 length provides a deterministic local estimate. It must not be used to
    authorize an external request, which requires a provider-specific recount.
    """
    policy = scope.settings.context
    if not policy.valid:
        return
    history = (
        LocalHistory.model_validate(thread.context)
        if thread.context
        else LocalHistory()
    )
    query = (
        select(
            MessageRow.sequence,
            MessageRow.role,
            func.octet_length(MessageRow.text),
            MessageRow.evidence["ordered"].as_boolean(),
        )
        .join(
            RunRow,
            (RunRow.conversation_id == MessageRow.conversation_id)
            & (RunRow.request_id == MessageRow.request_id),
        )
        .where(
            MessageRow.conversation_id == thread.id,
            MessageRow.sequence > thread.cursor,
            MessageRow.sequence < current.sequence,
            RunRow.state == RunState.COMPLETED,
        )
        .order_by(MessageRow.sequence)
    )
    turns: list[Unit] = []
    lists: set[int] = set()
    question_size = 0
    for sequence, role, byte_count, ordered in scope.db.execute(query):
        if role == "user":
            question_size = byte_count
        else:
            turns.append(Unit(str(sequence), question_size + byte_count))
            if ordered:
                lists.add(sequence)
    units = turns + [Unit("current", len(current.text.encode()), protected=True)]
    prior = len(history.model_dump_json().encode())
    previous_cursor = thread.cursor
    window = compact(
        policy,
        {Part.WORKING: units, Part.HISTORY: [Unit("index", prior, protected=True)]},
    )
    triggers: list[Literal["working", "history", "global"]] = []
    if (window.before - prior) * 100 >= policy.working * policy.local_high:
        triggers.append("working")
    if prior * 100 >= policy.history * policy.local_high:
        triggers.append("history")
    if window.global_pressure:
        triggers.append("global")
    count = len(units) - len(window.sections[Part.WORKING])

    def usage(compacted: bool) -> LocalUsage:
        return LocalUsage(
            previous_cursor=previous_cursor,
            triggers=triggers,
            before=window.before - prior,
            after=(window.after if compacted else window.before) - prior,
            history=len(history.model_dump_json().encode()) if compacted else prior,
            cursor=thread.cursor,
            summary_version=thread.summary_version,
            compacted=compacted,
        )

    if not count and prior * 100 < policy.history * policy.local_high:
        return usage(False)
    end = int(turns[count - 1].key) if count else thread.cursor
    if count:
        history.segments.append(
            Segment(
                start=int(turns[0].key) - 1,
                end=end,
                turns=count,
                last_list_sequence=max((n for n in lists if n <= end), default=None),
            )
        )
        if len(history.segments[-1].model_dump_json().encode()) > 2000:
            return usage(False)
    merge_history(history, policy)
    if len(history.model_dump_json().encode()) > policy.history:
        return usage(False)
    if len(history.model_dump_json().encode()) + window.after >= prior + window.before:
        return usage(False)
    thread.context = history.model_dump(mode="json")
    thread.cursor = end
    thread.summary_version += 1
    return usage(True)
