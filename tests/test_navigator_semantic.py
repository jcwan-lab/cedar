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
