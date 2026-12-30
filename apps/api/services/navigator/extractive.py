"""Select identifiers of approved quotations. Only the server reconstructs citations."""

from dataclasses import dataclass, field
from typing import Literal, Self

from pydantic import Field, model_validator

from apps.api.db.serialization import CedarInputSchema
from apps.api.schemas.navigator import Evidence
from apps.api.services.navigator.gateway import Payload, Unavailable
from apps.api.services.navigator.natural import Reviewed


class Citation(CedarInputSchema):
    source: int = Field(gt=0, strict=True)
    text: str = Field(min_length=1, max_length=180, strict=True, pattern=r"\S")


class Digest(CedarInputSchema):
    decisions: list[Citation] = Field(
        max_length=6,
        description="All active choices. Keep unchanged choices, replacements and constraints. Omit retired values.",
    )
    corrections: list[Citation] = Field(
        max_length=4,
        description="Explicit user revisions, including corrected requests.",
    )
    key_facts: list[Citation] = Field(max_length=8)
    pending_tasks: list[Citation] = Field(max_length=4)
    current_goal: Citation | None
    summary: Citation

    @model_validator(mode="after")
    def distinct(self) -> Self:
        for group in (
            self.key_facts,
            self.decisions,
            self.corrections,
            self.pending_tasks,
        ):
            if len({(v.source, v.text) for v in group}) != len(group):
                raise ValueError("Duplicate citation")
        return self

    def citations(self) -> list[Citation]:
        return [
            self.summary,
            *([self.current_goal] if self.current_goal else []),
            *self.key_facts,
            *self.decisions,
            *self.corrections,
            *self.pending_tasks,
        ]


class Summary(CedarInputSchema):
    schema_version: Literal[2]
    version: int = Field(gt=0, strict=True)
    cursor: int = Field(gt=0, strict=True)
    selected: Digest
    references: list[int] = Field(min_length=1, max_length=24)

    def planner_context(self) -> Payload:
        """Avoid repeating the headline quote. Keep all roles and the persisted digest intact."""
        data = self.model_dump(mode="json", exclude_none=True)
        if self.selected.citations().count(self.selected.summary) > 1:
            del data["selected"]["summary"]
        return data

    @model_validator(mode="after")
    def validate_refs(self) -> Self:
        sources = sorted({c.source for c in self.selected.citations()})
        if self.references != sources or sources[-1] > self.cursor:
            raise ValueError("Invalid summary coverage")
        return self


@dataclass(frozen=True)
class Pair:
    sequence: int
    question: Reviewed
    reply: Reviewed
    evidence: tuple[Evidence, Evidence]
    size: int

    def document(self) -> Payload:
        return {
            "sequence": self.sequence,
            "question": self.question.text,
            "answer": self.reply.text,
        }


def fragments(text: str) -> list[str]:
    """Bound quotes at clause or word boundaries without interpreting their meaning."""
    pieces: list[str] = []
    start = 0
    for i, ch in enumerate(text):
        # Keep long homogeneous runs separate from adjacent words or identifiers.
        if i == 0 or text[i - 1] != ch:
            if text.startswith(ch * 32, i):
                pieces.append(text[start:i])
                start = i
            elif i >= 32 and text[i - 32 : i] == text[i - 1] * 32:
                pieces.append(text[start:i])
                start = i
        # Preserve short sentence prefixes with the following clause.
        if ch in "，," and (
            i - start <= 3 or text[start:i].isalpha() and text[start:i].isascii()
        ):
            continue
        if ch in "，,。！？!?；;\n()（）":
            pieces.append(text[start:i])
            start = i + 1
    pieces.append(text[start:])
    quotes: list[str] = []
    for piece in pieces:
        piece = piece.strip()
        while len(piece) > 180:
            cut = piece.rfind(" ", 0, 181)
            if cut <= 0:
                cut = 180
            quotes.append(piece[:cut].strip())
            piece = piece[cut:].strip()
        if piece:
            quotes.append(piece)
    if not quotes and text.strip():
        quotes.append(text.strip()[:180])
    return list(dict.fromkeys(quotes))


class Selection(CedarInputSchema):
    """IDs are scoped to one summary request. Model-generated prose is never accepted."""

    decisions: list[str] = Field(max_length=6)
    corrections: list[str] = Field(max_length=4)
    retire: list[str] = Field(max_length=10)
    key_facts: list[str] = Field(max_length=8)
    pending_tasks: list[str] = Field(max_length=4)
    current_goal: str | None
    summary: str


@dataclass
class QuoteBook:
    quotes: dict[str, Citation] = field(default_factory=dict, repr=False)
    previous: dict[str, list[str]] = field(default_factory=dict)

    def add_previous(self, prior: Summary) -> None:
        selected = prior.selected
        ids: dict[tuple[int, str], str] = {}
        for role, items in (
            ("decisions", selected.decisions),
            ("corrections", selected.corrections),
            ("key_facts", selected.key_facts),
            ("pending_tasks", selected.pending_tasks),
            ("current_goal", [selected.current_goal] if selected.current_goal else []),
            ("summary", [selected.summary]),
        ):
            for quote in items:
                key = ids.setdefault((quote.source, quote.text), f"P{len(ids)+1}")
                self.quotes[key] = quote
                self.previous.setdefault(role, []).append(key)

    def source(self, pair: Pair) -> Payload:
        result: Payload = {"sequence": pair.sequence}
        for role, prefix, value in (
            ("question", "Q", pair.question.text),
            ("answer", "A", pair.reply.text),
        ):
            group: dict[str, str] = {}
            for i, text in enumerate(fragments(value), 1):
                key = f"{prefix}{pair.sequence}.{i}"
                self.quotes[key] = Citation(source=pair.sequence, text=text)
                group[key] = text
            result[role] = group
        return result

    def previous_document(self) -> Payload | None:
        if not self.previous:
            return None
        return {
            "schema_version": 2,
            "roles": self.previous,
            "quotes": {
                key: q.text for key, q in self.quotes.items() if key.startswith("P")
            },
        }

    def schema(self) -> Payload:
        schema = Selection.model_json_schema()
        # Keep the dynamic enum bounded, even for punctuation-heavy messages.
        # Every ID is checked against this book again, independently of the wire schema.
        if len(self.quotes) <= 96:
            schema["$defs"] = {"Quote": {"type": "string", "enum": list(self.quotes)}}
            props = schema["properties"]
            for spec in props.values():
                if spec.get("type") == "array":
                    spec["items"] = {"$ref": "#/$defs/Quote"}
            new_keys = [k for k in self.quotes if not k.startswith("P")]
            if self.previous:
                props["summary"] = {"type": "string", "enum": new_keys}
                props["retire"]["items"] = {
                    "type": "string",
                    "enum": [k for k in self.quotes if k.startswith("P")],
                }
            else:
                props["summary"] = {"$ref": "#/$defs/Quote"}
                props["retire"]["maxItems"] = 0
            props["current_goal"]["anyOf"] = [
                {"$ref": "#/$defs/Quote"},
                {"type": "null"},
            ]
        return schema

    def resolve(self, plan: Selection) -> Digest:
        def get(key: str) -> Citation:
            if key not in self.quotes:
                raise Unavailable("invalid_source")
            return self.quotes[key]

        retired = set(plan.retire)
        active = set(
            self.previous.get("decisions", []) + self.previous.get("corrections", [])
        )
        if (
            len(retired) != len(plan.retire)
            or not retired.issubset(active)
            or (retired and not any(key.startswith("Q") for key in plan.corrections))
        ):
            raise Unavailable("invalid_source")

        def choices(role: str, keys: list[str], limit: int) -> list[Citation]:
            if (
                len(keys) != len(set(keys))
                or any(
                    not key.startswith("Q") and key not in self.previous.get(role, [])
                    for key in keys
                )
                or retired.intersection(keys)
            ):
                raise Unavailable("invalid_source")
            # Keep unchanged choices without requiring the model to repeat their text.
            carry = [
                k
                for k in self.previous.get(role, [])
                if k not in retired and k not in keys
            ]
            merged = carry + keys
            if role == "corrections":
                merged = merged[-limit:]
            return [get(k) for k in merged]

        if plan.current_goal is not None and not (
            plan.current_goal.startswith("Q")
            or plan.current_goal in self.previous.get("current_goal", [])
        ):
            raise Unavailable("invalid_source")
        if plan.summary.startswith("P") or retired.intersection(
            [*plan.pending_tasks, *plan.key_facts, plan.current_goal]
        ):
            raise Unavailable("invalid_source")
        return Digest(
            summary=get(plan.summary),
            current_goal=get(plan.current_goal)
            if plan.current_goal is not None
            else None,
            decisions=choices("decisions", plan.decisions, 6),
            corrections=choices("corrections", plan.corrections, 4),
            key_facts=[get(k) for k in plan.key_facts],
            pending_tasks=[get(k) for k in plan.pending_tasks],
        )
