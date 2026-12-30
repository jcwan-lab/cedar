from dataclasses import replace

import pytest

from apps.api.core.settings import ContextPolicy
from apps.api.services.navigator.context import (
    LocalHistory,
    Part,
    Segment,
    Unit,
    compact,
    merge_history,
)

POLICY = ContextPolicy()


def test_planner_instructions_fit_reserved_system_budget() -> None:
    from apps.api.services.navigator.agent import PLAN_INSTRUCTION

    from apps.api.services.navigator.gateway import COMPOSE
    from apps.api.services.navigator.registry import TOOLS

    for instruction in (PLAN_INSTRUCTION, COMPOSE):
        assert all(
            key not in instruction
            for key in (*TOOLS, "direct_answer", "request_quote", "WEB_ONLY")
        )
    # StructuredTurn charges the UTF-8 size before any provider count.
    assert len(PLAN_INSTRUCTION.encode()) <= POLICY.system


@pytest.mark.parametrize(
    ("part", "threshold", "target"),
    [
        (Part.WORKING, 8960, 5600),
        (Part.BUSINESS, 3840, 2400),
        (Part.TOOL, 3840, 2400),
        (Part.HISTORY, 2560, 1600),
    ],
)
def test_local_pressure(part: Part, threshold: int, target: int) -> None:
    for size in (threshold - 1, threshold, threshold + 1, 10080, 11200):
        result = compact(
            POLICY, {part: [Unit("old", size - target), Unit("keep", target, True)]}
        )
        assert result.after == (size if size < threshold else target)
        assert result.urgent == (part == Part.WORKING and size >= 10080)


@pytest.mark.parametrize("size", [1599, 1600, 1601])
def test_complete_memories(size: int) -> None:
    result = compact(
        POLICY, {Part.MEMORY: [Unit("optional", 1), Unit("preferred", size - 1)]}
    )
    assert result.after == min(1600, size)


@pytest.mark.parametrize("size", [25599, 25600, 25601, 29000])
def test_global_pressure_before_local_trimming(size: int) -> None:
    result = compact(
        POLICY,
        {
            Part.SYSTEM: [Unit("rules", 1600)],
            Part.WORKING: [Unit("current", 10000, True)],
            Part.TOOL: [Unit("chain", 4000, True)],
            Part.BUSINESS: [
                Unit("optional", size - 22200),
                Unit("evidence", 3600, True),
            ],
            Part.MEMORY: [Unit("preferences", 1500)],
            Part.HISTORY: [Unit("summary", 1500)],
        },
    )
    assert result.before == size
    assert result.global_pressure == (size >= 25600)
    assert result.after == (19200 if size >= 25600 else 22200)
    assert result.sections[Part.TOOL] == [Unit("chain", 4000, True)]


def test_limits_and_invalid_policy() -> None:
    assert compact(POLICY, {Part.TOOL: [Unit("chain", 5500, True)]}).borrowed == {
        Part.TOOL: 700
    }
    assert not compact(POLICY, {Part.TOOL: [Unit("chain", 7201, True)]}).fits
    for size in (27200, 27201):
        result = compact(
            POLICY,
            {
                Part.WORKING: [Unit("active", size - 14400, True)],
                Part.BUSINESS: [Unit("version", 7200, True)],
                Part.TOOL: [Unit("chain", 7200, True)],
            },
        )
        assert result.fits == (size == 27200)
        assert not result.can_generate
    for policy in [
        replace(POLICY, total=0),
        replace(POLICY, local_high=30),
        replace(POLICY, borrow_percent=151),
    ]:
        with pytest.raises(ValueError):
            compact(policy, {})


def test_active_chain_survives_pressure() -> None:
    from apps.api.services.navigator.protocol import (
        GeminiExchange,
        ModelRoute,
        Signatures,
        exchange_for,
    )

    route = ModelRoute(
        "gemini", "gemini-3.5-flash-lite", "generateContent", Signatures.REQUIRED
    )
    adapter = exchange_for(route)
    assert isinstance(adapter, GeminiExchange)
    first = {
        "functionCall": {"name": "read", "id": "a"},
        "thoughtSignature": "synthetic-a",
    }
    parallel = {"functionCall": {"name": "read", "id": "b"}}
    responses = [
        {"functionResponse": {"name": "read", "id": key, "response": {}}}
        for key in ("a", "b")
    ]
    with pytest.raises(ValueError):
        adapter.append([parallel], responses[1:])
    with pytest.raises(ValueError):
        adapter.append([first, parallel], responses[::-1])
    adapter.append([first, parallel], responses)
    adapter.append(
        [
            {
                "functionCall": {"name": "read", "id": "c"},
                "thoughtSignature": "synthetic-c",
            }
        ],
        [{"functionResponse": {"name": "read", "id": "c", "response": {}}}],
    )
    before = adapter.replay()
    with pytest.raises(ValueError, match="duplicate"):
        adapter.append([first], responses[:1])
    assert not compact(
        POLICY, {Part.TOOL: [adapter.protect("native", 7201)]}
    ).can_generate
    assert adapter.replay() == before
    chain = adapter.protect("native", 4200)
    result = compact(
        POLICY,
        {
            Part.TOOL: [Unit("done", 1400), chain],
            Part.BUSINESS: [Unit("other", 6000)],
            Part.WORKING: [Unit("old", 10000), Unit("active", 4000, True)],
        },
    )
    assert result.global_pressure and result.sections[Part.TOOL] == [chain]
    assert adapter.replay() == before
    assert before[0] == {"role": "model", "parts": [first, parallel]}
    assert [item["role"] for item in before] == ["model", "user", "model", "user"]
    for mode in (Signatures.OPTIONAL, Signatures.SDK):
        local = exchange_for(replace(route, signatures=mode))
        assert isinstance(local, GeminiExchange)
        local.append([parallel], responses[1:])
        assert bool(local.replay()) == (mode == Signatures.OPTIONAL)
    for change in [
        replace(route, interface="other"),
        replace(route, model="gemini-unknown"),
        replace(route, signatures=None),
    ]:
        with pytest.raises(ValueError):
            exchange_for(change)


def test_non_gemini_never_invokes_native_handler(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from apps.api.services.navigator import protocol

    class Other:
        def protect(self, key: str, tokens: int) -> Unit:
            return Unit(key, tokens, True)

    other = Other()
    monkeypatch.setattr(
        protocol, "GeminiExchange", lambda *_: pytest.fail("Wrong protocol")
    )
    route = protocol.ModelRoute(
        "other",
        "gemini-3.5-flash-lite",
        "generateContent",
        protocol.Signatures.REQUIRED,
    )
    assert protocol.exchange_for(route, other=other) is other


def test_merge_only_preserves_source_range_and_pointer() -> None:
    history = LocalHistory(
        segments=[
            Segment(
                start=2 * i + 1,
                end=2 * i + 2,
                turns=1,
                last_list_sequence=2 * i + 2 if i % 3 == 0 else None,
            )
            for i in range(45)
        ]
    )
    assert len(history.model_dump_json().encode()) >= 2560
    merge_history(history, POLICY)
    assert history.segments == [
        Segment(start=1, end=90, turns=45, last_list_sequence=86)
    ]
    assert len(history.model_dump_json().encode()) < 1600
    stable = history.model_copy(deep=True)
    merge_history(history, POLICY)
    assert history == stable


def test_memory_capacity_and_explicit_consent() -> None:
    from uuid import uuid4

    from pydantic import ValidationError

    from apps.api.schemas.navigator import ClearMemories

    versions = {uuid4(): 1 for _ in range(100)}
    assert len(ClearMemories(confirmed=True, versions=versions).versions) == 100
    with pytest.raises(ValidationError):
        ClearMemories(confirmed=True, versions={**versions, uuid4(): 1})
    with pytest.raises(ValidationError):
        ClearMemories(confirmed=False, versions=versions)
