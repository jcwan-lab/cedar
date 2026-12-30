"""Optional, source-bound memory suggestions and on-demand recall for chat."""

import json
from dataclasses import dataclass

from pydantic import ValidationError

from apps.api.enums.navigator import Preference
from apps.api.schemas.navigator import Evidence, MemoryProposal, PREFERENCES
from apps.api.services.navigator.gateway import encoded
from apps.api.services.navigator.natural import Reviewed, review
from apps.api.services.navigator.structured import StructuredTurn


@dataclass
class MemoryPlan:
    suggestion: MemoryProposal | None = None
    scoped: bool = False

    def offer(self, turn: StructuredTurn) -> None:
        """Augment the first model response without changing any tool's arguments."""
        if turn.ask.ignore_memory:
            return
        props = turn.schema["properties"]
        if not isinstance(props, dict):
            raise ValueError("Invalid planning schema")
        props["remember"] = {
            "type": "object",
            "description": (
                "Optional alongside any call. Independently notice a durable personal preference "
                "in the current question, even without a request to remember. Quote just that "
                "clause verbatim. Omit for temporary instructions, secrets, permissions, data, "
                "or guesses. Use propose_memory for a preference alone. Never claim it was saved."
            ),
            "properties": {
                "quote": {"type": "string", "maxLength": 256},
                "topic": {
                    "type": "string",
                    "description": "A relevant feature ID, or workspace for general preferences.",
                },
            },
            "required": ["quote"],
            "additionalProperties": False,
        }
        topics = sorted(
            {p.topic for p in turn.prefs if p.category == "confirmed_quote"}
        )
        if topics:
            props["recall"] = {
                "type": "array",
                "description": "Select relevant feature IDs or workspace for personal style. Use search_memory for explicit recall. Omit if unrelated.",
                "items": {"type": "string", "enum": topics}
                if len(encoded(topics).encode()) <= 480
                else {"type": "string"},
                "maxItems": 3,
            }

    def read(self, turn: StructuredTurn, current: Reviewed, raw: str) -> str:
        if turn.ask.ignore_memory:
            return raw
        data = json.loads(raw)
        if not isinstance(data, dict):
            return raw
        # Invalid optional suggestions must never discard a valid business answer.
        proposed = data.pop("remember", None)
        if proposed is not None:
            try:
                item = MemoryProposal.model_validate(proposed, strict=True)
            except ValidationError:
                item = None
            if (
                item
                and item.quote in current.text
                and item.quote in current.original
                and (
                    item.topic == "workspace" or item.topic in turn.document["features"]
                )
                and not any(
                    p.value == item.quote and p.topic == item.topic for p in turn.prefs
                )
            ):
                self.suggestion = item
        self.scoped = "recall" in data
        topics = data.pop("recall", [])
        call = data.get("call")
        if (
            isinstance(call, dict)
            and "direct_answer" not in call
            and isinstance(topics, list)
            and len(topics) <= 3
            and all(isinstance(k, str) for k in topics)
        ):
            self.recall(turn, set(topics))
        return encoded(data)

    def recall(self, turn: StructuredTurn, topics: set[str]) -> None:
        """Only approved excerpts may enter a new turn. Never share legacy free text."""
        preferences = turn.document["preferences"]
        if not isinstance(preferences, list) or turn.ask.ignore_memory:
            return
        for item in turn.prefs:
            if (
                item.category != "confirmed_quote"
                or item.topic not in topics
                or item.id in turn.recalled
            ):
                continue
            checked = review(turn.scope, turn.cid, "history", item.value)
            if not checked or checked.text != item.value or checked.bindings:
                continue
            excerpt = {"note": checked.text, "topic": item.topic}
            if (
                len(encoded([*preferences, excerpt]).encode())
                > turn.scope.settings.context.memory
            ):
                continue
            preferences.append(excerpt)
            turn.recalled.add(item.id)
            turn.reviewed.append(checked)

    def attach(self, turn: StructuredTurn, evidence: Evidence) -> None:
        if self.suggestion and evidence.memory_action != "forget_memory":
            evidence.memory_action = "propose_memory"
            evidence.memory_proposal = self.suggestion
        evidence.memory_ids.extend(
            sorted(turn.recalled.difference(evidence.memory_ids))
        )


def initial_preferences(turn: StructuredTurn) -> list[dict[str, str]]:
    return [
        {p.key.value: p.value}
        for p in turn.prefs
        if p.key != Preference.NOTE and p.value in PREFERENCES.get(p.key, [])
    ]
