"""Server-reviewed natural language. The Chat client never supplies approval or a redactor."""

import re
from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID

from apps.api.core.settings import RedactedText
from apps.api.schemas.navigator import Language
from apps.api.services.navigator.scope import Scope

type Source = Literal["current", "history", "reply"]


def contains_han(text: str) -> bool:
    return any(
        "\u3400" <= char <= "\u9fff" or "\U00020000" <= char <= "\U000323af"
        for char in text
    )


def question_language(text: str) -> Language | None:
    """Classify writing systems only. Quoted labels and identifiers are not instructions."""
    prose = re.sub(r'`[^`]*`|"[^"]*"|“[^”]*”|「[^」]*」|《[^》]*》', " ", text)
    if contains_han(prose):
        return "zh-CN"
    words = re.findall(r"[A-Za-z]+", prose)
    if words and (len(words) > 1 or not words[0].isupper()):
        return "en"
    if contains_han(text):
        return "zh-CN"
    return None


@dataclass(frozen=True)
class Reviewed:
    source: Source
    original: str = field(repr=False)
    text: str = field(repr=False)

    bindings: tuple[tuple[str, str], ...] = field(default=(), repr=False)

    def valid(self, scope: Scope, cid: UUID) -> bool:
        return review(scope, cid, self.source, self.original) == self


def review(scope: Scope, cid: UUID, source: Source, text: str) -> Reviewed | None:
    policy = scope.settings.review_text
    if policy is None:
        return None
    try:
        approved = policy(scope.member_id, cid, source, text)
    except Exception:
        # Policy failures never authorize sending any part of a private source.
        return None
    bindings = ()
    if isinstance(approved, RedactedText):
        bindings = approved.bindings
        approved = approved.text
        if len(dict(bindings)) != len(bindings) or any(
            not label
            or label not in approved
            or not value
            or value not in text
            or len(value) > 128
            or (scope.settings.key and scope.settings.key in value)
            for label, value in bindings
        ):
            return None
    if not isinstance(approved, str) or not approved.strip() or len(approved) > 4000:
        return None
    if scope.settings.key and scope.settings.key in approved:
        return None
    return Reviewed(source, text, approved.strip(), bindings)
