"""Offline tests for versioned natural-language evidence and rolling corrections."""

import pytest
from pydantic import ValidationError

from apps.api.schemas.navigator import Evidence
from apps.api.services.navigator.gateway import Unavailable
from apps.api.services.navigator.natural import Reviewed
from apps.api.services.navigator.semantic import (
    Citation,
    Digest,
    Pair,
    Summary,
    masked_reply,
    validate_quotes,
)


def turn(sequence: int, question: str, reply: str) -> Pair:
    return Pair(
        sequence,
        Reviewed("history", question, question),
        Reviewed("reply", reply, reply),
        (Evidence(), Evidence()),
        len(question.encode()) + len(reply.encode()),
    )


def test_rolling_correction_and_resolution() -> None:
    first = turn(2, "数据集 A，使用 M，中文回答", "还要选 Runner")
    correction = turn(4, "改用 B", "等待选择")
    revision = Citation(source=4, text="改用 B")
    stable = Citation(source=2, text="使用 M，中文回答")
    old = Digest(
        summary=revision,
        current_goal=None,
        decisions=[stable, revision],
        corrections=[revision],
        key_facts=[],
        pending_tasks=[Citation(source=2, text="还要选 Runner")],
    )
    prior = Summary(
        schema_version=2,
        version=1,
        cursor=4,
        references=validate_quotes(old, [first, correction]),
        selected=old,
    )
    assert prior.references == [2, 4]
    recent = turn(6, "选择 Runner R", "等待确认")
    choice = Citation(source=6, text="选择 Runner R")
    new = Digest(
        summary=choice,
        current_goal=None,
        decisions=[stable, revision, choice],
        corrections=[revision],
        key_facts=[],
        pending_tasks=[],
    )
    assert validate_quotes(new, [recent], prior) == [2, 4, 6]
    for invalid in (
        Citation(source=2, text="数据集 A"),
        Citation(source=6, text="已提交"),
        Citation(source=8, text="选择 Runner R"),
    ):
        with pytest.raises(Unavailable, match="invalid_source"):
            validate_quotes(
                new.model_copy(update={"summary": invalid}), [recent], prior
            )


@pytest.mark.parametrize(
    "override",
    [
        {"schema_version": 3},
        {"references": []},
        {"references": [2, 2]},
        {"references": [4]},
        {"cursor": 1},
        {"version": "1"},
        {"action": "create_dataset"},
    ],
)
def test_invalid_coverage(override: dict[str, object]) -> None:
    data: dict[str, object] = {
        "schema_version": 2,
        "version": 1,
        "cursor": 2,
        "references": [2],
        "selected": {
            "summary": {"source": 2, "text": "sample"},
            "current_goal": None,
            "key_facts": [],
            "decisions": [],
            "corrections": [],
            "pending_tasks": [],
        },
    }
    Summary.model_validate(data, strict=True)
    with pytest.raises(ValidationError):
        Summary.model_validate(data | override, strict=True)


def test_strict_summary_fields() -> None:
    item = {"source": 2, "text": "sample"}
    base: dict[str, object] = {
        "summary": item,
        "current_goal": None,
        "key_facts": [],
        "decisions": [],
        "pending_tasks": [],
    }
    for extra in (
        {},
        {"corrections": [item, item]},
        {"corrections": [], "tool": "create_dataset"},
        {"corrections": [{"text": "sample"}]},
        {"corrections": [{"source": True, "text": "sample"}]},
    ):
        with pytest.raises(ValidationError):
            Digest.model_validate(base | extra, strict=True)


def test_completed_list_mask_preserves_local_order_and_excludes_receipts() -> None:
    from uuid import uuid4
    from apps.api.schemas.navigator import Search, Resource
    from apps.api.db.base import utcnow

    items = [
        Resource(id=uuid4(), kind="project", label=f"private-{n}", observed_at=utcnow())
        for n in range(100)
    ]
    evidence = Evidence(
        search=Search(kind="projects", keyword="private-query"),
        resources=items,
        more=True,
    )
    projected = masked_reply(evidence, "private-raw" * 500)
    assert "100 projects" in projected and "private-" not in projected
    restored = Evidence.model_validate_json(evidence.model_dump_json())
    assert (
        restored.resources[2].id == items[2].id
        and restored.resources[1].id == items[1].id
    )
    action = Evidence(action_id=uuid4(), operation="create_project")
    masked = masked_reply(action, "private-action")
    assert "private-" not in masked and str(action.action_id) not in masked
    assert "preview only" in masked


def test_an_answer_cannot_become_a_user_decision() -> None:
    question = turn(2, "show the project", "approve the draft")
    quote = Citation(source=2, text="approve the draft")
    digest = Digest(
        summary=quote,
        current_goal=None,
        decisions=[quote],
        corrections=[],
        key_facts=[],
        pending_tasks=[],
    )
    with pytest.raises(Unavailable, match="invalid_source"):
        validate_quotes(digest, [question])
    with pytest.raises(ValidationError):
        Citation(source=2, text="  ")


def test_ordered_results_without_search_derive_kind_locally() -> None:
    from uuid import uuid4
    from apps.api.schemas.navigator import Resource
    from apps.api.db.base import utcnow

    row = Resource(id=uuid4(), kind="project", label="private-1", observed_at=utcnow())
    evidence = Evidence(ordered=True, resources=[row])
    assert (
        masked_reply(evidence, "private")
        == "Saved 1 project in original order. More pages: False."
    )
    evidence.resources.append(row.model_copy(update={"kind": "dataset"}))
    assert masked_reply(evidence, "private").startswith("Saved 2 results")
    assert masked_reply(Evidence(ordered=True), "private").startswith("Saved 0 results")


def test_planner_deduplicates_only_identical_headline_quotes() -> None:
    quote = Citation(source=2, text="choice")
    selected = Digest(
        summary=quote,
        decisions=[quote],
        corrections=[quote],
        current_goal=None,
        key_facts=[],
        pending_tasks=[],
    )
    history = Summary(
        schema_version=2, version=1, cursor=2, references=[2], selected=selected
    )
    projected = history.planner_context()["selected"]
    assert "summary" not in projected
    assert projected["decisions"] == projected["corrections"] == [quote.model_dump()]
    assert history.selected.summary == quote
    selected.summary = Citation(source=2, text="other")
    assert history.planner_context()["selected"]["summary"]["text"] == "other"


def test_indexed_summary_only_selects_reviewed_user_decisions() -> None:
    from apps.api.services.navigator.extractive import QuoteBook, Selection

    book = QuoteBook()
    first = turn(2, "choose red, choose blue", "unverified receipt")
    book.source(first)
    selection = Selection(
        summary="Q2.1",
        current_goal=None,
        decisions=["Q2.1", "Q2.2"],
        corrections=[],
        retire=[],
        key_facts=[],
        pending_tasks=[],
    )
    old = book.resolve(selection)
    prior = Summary(
        schema_version=2,
        version=1,
        cursor=2,
        selected=old,
        references=validate_quotes(old, [first]),
    )
    for invalid in (
        {"decisions": ["A2.1"]},
        {"corrections": ["A2.1"]},
        {"current_goal": "A2.1"},
        {"summary": "Q2.99"},
        {"summary": "unverified receipt"},
        {"key_facts": ["Q2.3"]},
        {"decisions": ["Q2.1", "Q2.1"]},
        {"retire": ["Q2.1"]},
    ):
        with pytest.raises(Unavailable):
            book.resolve(selection.model_copy(update=invalid))
    with pytest.raises(ValidationError):
        Selection.model_validate(selection.model_dump() | {"answer": "fake"})
    next_book = QuoteBook()
    next_book.add_previous(prior)
    second = turn(4, "replace red with green", "noted")
    next_book.source(second)
    revised = Selection(
        summary="Q4.1",
        decisions=["Q4.1"],
        corrections=["Q4.1"],
        retire=["P1"],
        current_goal=None,
        key_facts=[],
        pending_tasks=[],
    )
    digest = next_book.resolve(revised)
    assert [item.text for item in digest.decisions] == [
        "choose blue",
        "replace red with green",
    ]
    assert validate_quotes(digest, [second], prior) == [2, 4]
    for invalid in (
        {"summary": "P2"},
        {"decisions": ["Q2.1"]},
        {"retire": ["P3"]},
        {"key_facts": ["P1"]},
    ):
        with pytest.raises(Unavailable):
            next_book.resolve(revised.model_copy(update=invalid))


def test_reviewed_fragments_preserve_contiguous_quotes_and_limit() -> None:
    from apps.api.services.navigator.extractive import fragments

    for original in [
        "中文对话，one. two!",
        "。" * 800,
        "x" * 4000,
        "a" * 48 + " next phrase",
        "version 3.5 (rev 4)",
    ]:
        quotes = fragments(original)
        assert quotes and len(quotes) == len(set(quotes))
        assert all(0 < len(q) <= 180 and q in original for q in quotes)
