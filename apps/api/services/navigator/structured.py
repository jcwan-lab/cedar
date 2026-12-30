"""Build budgeted planner and summary requests without changing tool permissions."""

from dataclasses import dataclass, field
from uuid import UUID

from apps.api.enums.navigator import Destination
from apps.api.schemas.navigator import EvaluationRef, Resource
from apps.api.services.navigator.context import Part, Unit, compact
from apps.api.services.navigator.gateway import (
    Budget,
    Payload,
    Turn,
    Unavailable,
    encoded,
)
from apps.api.services.navigator.planner import ToolResult


def response_hints(schema: Payload) -> dict[str, str]:
    """Expose output semantics in the prompt as well as the constrained decoder."""
    properties = schema.get("properties")
    if not isinstance(properties, dict):
        return {}
    hints = {
        key: spec["description"]
        for key, spec in properties.items()
        if isinstance(spec, dict)
        and isinstance(spec.get("description"), str)
        and key not in ("remember", "recall")
    }
    call = properties.get("call")
    branches = call.get("anyOf") if isinstance(call, dict) else None
    if isinstance(branches, list):
        for branch in branches:
            fields = branch.get("properties") if isinstance(branch, dict) else None
            direct = fields.get("direct_answer") if isinstance(fields, dict) else None
            if isinstance(direct, dict) and isinstance(direct.get("description"), str):
                hints["call.direct_answer"] = direct["description"]
    return hints


def schema_units(schema: Payload) -> dict[Part, Unit]:
    """Charge every serialized byte once without rewriting the provider schema."""
    size = len(encoded(schema).encode())
    memory = catalog = response = 0
    props = schema.get("properties")
    if isinstance(props, dict) and "call" in props:
        fields = {k: v for k, v in props.items() if k not in ("remember", "recall")}
        memory = size - len(encoded({**schema, "properties": fields}).encode())
        # The authorized product index is shared across multiple signatures.
        definitions = schema.get("$defs")
        if isinstance(definitions, dict):
            catalog = sum(
                len(encoded(definitions[key]).encode())
                for key in ("feature_id", "operation")
                if key in definitions
            )
        response = (
            len(encoded(fields.get("finish", {})).encode()) if "finish" in fields else 0
        )
        call = fields["call"]
        branches = call.get("anyOf") if isinstance(call, dict) else None
        if isinstance(branches, list):
            for branch in branches:
                arguments = (
                    branch.get("properties") if isinstance(branch, dict) else None
                )
                if not isinstance(arguments, dict):
                    continue
                if "direct_answer" in arguments:
                    response += len(encoded(branch).encode())
                for key in ("action", "module"):
                    field_schema = arguments.get(key)
                    if isinstance(field_schema, dict) and "enum" in field_schema:
                        catalog += len(encoded(field_schema["enum"]).encode())
    return {
        Part.TOOL: Unit("schema", size - memory - catalog - response, True),
        Part.BUSINESS: Unit("catalog_schema", catalog, True),
        Part.MEMORY: Unit("memory_schema", memory, True),
        Part.WORKING: Unit("response_schema", response, True),
    }


@dataclass
class StructuredTurn(Turn):
    instruction: str = ""
    document: Payload = field(default_factory=dict)
    observations: list[ToolResult] = field(default_factory=list)
    schema: Payload = field(default_factory=dict)
    targets: list[EvaluationRef] = field(default_factory=list)
    bound_version: UUID | None = None
    ordered: list[EvaluationRef] = field(default_factory=list)
    previous: list[EvaluationRef] = field(default_factory=list)
    projects: list[Resource] = field(default_factory=list)

    knowledge_topics: list[Destination] = field(default_factory=list)
    recalled: set[UUID] = field(default_factory=set)
    checks: list[Budget] = field(default_factory=list)

    def check_result(self) -> None:
        """Measure the complete result batch locally, without another provider call."""
        last = self.budget
        try:
            self.request()
        finally:
            if self.budget is not None and self.budget is not last:
                self.checks.append(self.budget)
            self.budget = last

    def request(self, *, minimal: bool = False) -> Payload:
        if self.route.provider != "gemini" or self.route.interface != "generateContent":
            raise Unavailable("protocol")
        budget = self.scope.settings.context
        data = self.document.copy()
        if self.purpose in ("plan", "answer"):
            data["response_options"] = response_hints(self.schema)
        if minimal:
            if data.get("history") or data.get("recent"):
                data["incomplete_history"] = True
            data.pop("history", None)
            data.pop("recent", None)
            data.pop("preferences", None)
        reports = [
            item.model_dump(mode="json", exclude_defaults=True)
            for item in self.observations
        ]
        section_for = {
            "tools": Part.TOOL,
            "guides": Part.TOOL,
            "contracts": Part.BUSINESS,
            "discovery": Part.BUSINESS,
            "knowledge_index": Part.BUSINESS,
            "knowledge": Part.BUSINESS,
            "view": Part.BUSINESS,
            "history": Part.HISTORY,
            "preferences": Part.MEMORY,
            "features": Part.BUSINESS,
            "creation_features": Part.BUSINESS,
            "page": Part.BUSINESS,
        }
        parts: dict[Part, list[Unit]] = {part: [] for part in Part}
        parts[Part.SYSTEM].append(Unit("rules", len(self.instruction.encode()), True))
        recent = data.pop("recent", [])
        # Each item contains a complete, already reviewed question/answer pair.
        # An oversized older pair must not evict all newer turns at once.
        for index, pair in enumerate(recent):
            parts[Part.WORKING].append(
                Unit(f"recent.{index}", len(encoded(pair).encode()) + 1)
            )
        for part, unit in schema_units(self.schema).items():
            if unit.tokens:
                parts[part].append(unit)
        hints = data.pop("guide_hints", None)
        for key, value in data.items():
            parts[section_for.get(key, Part.WORKING)].append(
                Unit(
                    key,
                    len(encoded(value).encode()),
                    key not in ("history", "preferences"),
                )
            )
        business = parts[Part.BUSINESS]
        if self.purpose == "plan" and (
            "knowledge" in data
            or sum(unit.tokens for unit in business) > budget.business * budget.borrow_percent // 100
        ):
            # The same authorized IDs are in the response schema. Drop only the
            # duplicate index, never the reader directory or a tool contract.
            definitions = self.schema.get("$defs", {})
            if definitions.get("feature_id", {}).get("enum") == data.get("features"):
                data.pop("features", None)
                business[:] = [unit for unit in business if unit.key != "features"]
        parts[Part.TOOL].append(Unit("results", len(encoded(reports).encode()), True))
        # Keep loaded descriptions and the unloaded reader index intact. Only
        # optional hints can be trimmed. Prefer the current page and descriptive
        # purposes over short labels that largely repeat their feature IDs.
        if isinstance(hints, dict) and not minimal:
            remaining = budget.business * budget.borrow_percent // 100 - sum(
                u.tokens for u in parts[Part.BUSINESS]
            )
            short = dict(hints)
            for key in sorted(
                short,
                key=lambda k: (k.split(".")[0] == data.get("page"), len(short[k])),
            ):
                if len(encoded(short).encode()) <= remaining:
                    break
                del short[key]
            if short:
                data["guide_hints"] = short
                parts[Part.BUSINESS].append(
                    Unit("guide_hints", len(encoded(short).encode()), True)
                )
        window = compact(budget, parts)
        retained = {item.key for group in window.sections.values() for item in group}
        dropped_history = "history" in data and "history" not in retained
        data = {key: value for key, value in data.items() if key in retained}
        kept = [pair for i, pair in enumerate(recent) if f"recent.{i}" in retained]
        if kept:
            data["recent"] = kept
        if dropped_history or len(kept) != len(recent):
            data["incomplete_history"] = True
        self.budget = Budget(
            before=window.before,
            after=window.after,
            sections={
                p: sum(u.tokens for u in units) for p, units in window.sections.items()
            },
            borrowed=window.borrowed,
            pressure=window.global_pressure,
        )
        if not window.can_generate:
            raise Unavailable("context_limit")
        config: Payload = {
            "responseMimeType": "application/json",
            "responseJsonSchema": self.schema,
            "maxOutputTokens": 1024 if self.purpose == "plan" else 2000,
        }
        if self.purpose != "summary":
            config["temperature"] = 0.1
        if self.route.model.startswith("gemini-3."):
            config["thinkingConfig"] = {"thinkingLevel": "minimal"}
        return {
            "systemInstruction": {"parts": [{"text": self.instruction}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": encoded({"context": data, "observations": reports})}
                    ],
                }
            ],
            "generationConfig": config,
        }

    def complete(self) -> str:
        parts = self.generate()
        if any("functionCall" in p for p in parts):
            raise Unavailable("invalid_tool")
        return "".join(
            str(part.get("text", "")) for part in parts if not part.get("thought")
        )
