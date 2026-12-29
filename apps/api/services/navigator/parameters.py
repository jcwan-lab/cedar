"""Gemini planner parameters and validation of model-declared operations."""

import json
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import Field, field_validator

from apps.api.db.serialization import CedarInputSchema
from apps.api.enums.navigator import Target
from apps.api.services.navigator.gateway import Payload, Unavailable, encoded
from apps.api.services.navigator.natural import Reviewed
from apps.api.services.navigator.planner import FEATURES

type Fact = Literal[
    "failure",
    "inputs",
    "model_name",
    "pipeline",
    "metrics",
    "dataset_version",
    "lineage",
    "comparison",
]

# Each output is backed by a typed read. The model alone identifies requested facts.
READERS: dict[Fact, str] = {
    "failure": "inspect_attempt",
    "inputs": "get_evaluation_context",
    "model_name": "get_evaluation_context",
    "pipeline": "get_pipeline_snapshot",
    "metrics": "summarize_report",
    "dataset_version": "get_dataset_version",
    "lineage": "trace_version",
    "comparison": "compare_runs",
}
READ_FACTS = set(READERS.values())
FEATURE_TOOLS = {
    "search_capabilities",
    "get_feature_guide",
    "navigate_to",
    "search_features",
}
OPTIONS = {
    "list_evaluation_options": "create_evaluation_run",
    "list_dataset_options": "create_dataset",
}


type CallIdentity = tuple[str, str | None, tuple[int, ...]]


class Creation(CedarInputSchema):
    feature_id: str = Field(min_length=1, max_length=64)
    request_quote: str = Field(
        min_length=2,
        max_length=240,
        repr=False,
        description="Exact contiguous text requesting creation in the current question.",
    )

    @field_validator("feature_id")
    @classmethod
    def supported_creation(cls, value: str) -> str:
        if value not in FEATURES:
            raise ValueError("Unknown creation feature")
        return value


class Step(CedarInputSchema):
    facts: list[Fact] = Field(
        default_factory=list,
        max_length=3,
        description="All requested outputs, once each. Use [] outside fact queries.",
    )
    tool: str = Field(min_length=1, max_length=64)
    feature_id: str | None = Field(default=None, max_length=64)
    positions: list[Annotated[int, Field(strict=True, ge=1, le=10)]] = Field(
        default_factory=list,
        min_length=1,
        max_length=3,
        description="1-based entries in user order. One ordinal: [2]. A pair: [2,1]. Omit unless selecting list entries.",
    )

    @field_validator("positions")
    @classmethod
    def distinct_positions(cls, values: list[int]) -> list[int]:
        if len(set(values)) != len(values):
            raise ValueError("List positions must be distinct")
        return values

    list_reference: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
        repr=False,
        description="Quote explicit list provenance only. An ordinal alone is not a list reference.",
    )
    position_quote: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        repr=False,
        description="Verbatim ordinal, separate from list_reference when choosing a list over the page.",
    )
    target: Target | None = None
    each_result: bool = Field(
        default=False,
        strict=True,
        description="Read details of each NEW list result only if explicitly asked.",
    )
    keyword: str | None = Field(default=None, min_length=1, max_length=128, repr=False)
    yesterday: bool = Field(default=False, strict=True)
    failed: bool = Field(default=False, strict=True)
    task_status: Literal["reserved", "in_progress"] | None = None
    metric_keys: list[Literal["WER", "CER", "Accuracy"]] = Field(
        default_factory=list,
        max_length=3,
        description="Distinct requested measures within one report or comparison.",
    )
    purpose: Literal["train", "test"] | None = None
    exclude: Literal["train", "test"] | None = None
    creation: Creation | None = None
    finish: bool = Field(default=False, strict=True)

    def identity(self) -> CallIdentity:
        # Irrelevant model arguments must not defeat duplicate detection.
        return (
            self.tool,
            self.creation.feature_id
            if self.creation
            else self.feature_id
            if self.tool in FEATURE_TOOLS
            else self.facts[0]
            if self.facts
            else None,
            tuple(self.positions) if self.tool in READ_FACTS else (),
        )


@dataclass(frozen=True)
class References:
    page: bool = False
    previous: int = 0
    ordered: int = 0
    version: bool = False

    def options(self) -> list[Target]:
        choices = [Target.UNRESOLVED]
        if self.page or self.version:
            choices.append(Target.PAGE)
        if self.previous == 1:
            choices.append(Target.PREVIOUS)
        if self.ordered:
            choices.append(Target.LIST)
            if self.ordered <= 3:
                choices.append(Target.ALL)
        return choices

    def describe(self) -> Payload:
        return {
            "page": "run" if self.page else "dataset_version" if self.version else None,
            "previous": "one run" if self.previous == 1 else None,
            "list_positions": list(range(1, self.ordered + 1)),
        }


def _field_schemas(
    available: list[str],
    features: list[str],
    current: Reviewed,
    references: References = References(),
    *,
    creations: tuple[str, ...] = (),
) -> Payload:
    schema = Step.model_json_schema()
    props = schema["properties"]
    definitions = schema.pop("$defs")
    props["tool"]["enum"] = available
    props["target"] = {
        "type": "string",
        "enum": [t.value for t in references.options()],
        "description": "Existing reference for a fact read only. Omit for a new search or action.",
    }
    if not references.ordered:
        del props["positions"]
    if not (references.ordered and references.page):
        del props["list_reference"], props["position_quote"]
    if "search_datasets" not in available:
        del props["purpose"], props["exclude"]
    choices = [key for key in FEATURES if key in features and key in creations]
    if "search_capabilities" in available and choices:
        creation = definitions["Creation"]
        creation["description"] = (
            "Explicit request to create. Use only with search_capabilities, without top-level feature_id."
        )
        creation["properties"] = {
            "feature_id": {"type": "string", "enum": choices},
            "request_quote": {"type": "string"},
        }
        props["creation"] = creation
    else:
        del props["creation"]
    if not {
        "list_workflow_tasks",
        "list_my_tasks",
        "inspect_background_job",
    }.intersection(available):
        del props["failed"]
    if "list_my_tasks" not in available:
        del props["task_status"]
    if "list_workflow_tasks" not in available:
        del props["yesterday"], props["each_result"]
    if not {"compare_runs", "summarize_report"}.intersection(available):
        del props["metric_keys"]
    props["facts"]["items"] = {"type": "string"}
    props["facts"]["items"]["enum"] = [
        key for key, reader in READERS.items() if reader in available
    ]
    if not props["facts"]["items"]["enum"]:
        del props["facts"]
    if current.bindings:
        props["keyword"] = {
            "type": "string",
            "enum": [key for key, _ in current.bindings],
            "description": "Use the exact placeholder for a named search.",
        }
    if features:
        props["feature_id"] = {
            "type": "string",
            "enum": features,
            "description": "Guide, navigation or capability lookup. Use creation for a requested form.",
        }
    else:
        del props["feature_id"]
    for spec in props.values():
        # Optional parameters are omitted. Avoid generating null-valued alternatives.
        if "anyOf" in spec:
            choices = [v for v in spec["anyOf"] if v.get("type") != "null"]
            if len(choices) == 1:
                spec.pop("anyOf")
                spec.update(choices[0])
        spec.pop("default", None)
        spec.pop("title", None)
        spec.pop("description", None)
        spec.pop("minLength", None)
        spec.pop("maxLength", None)
    return props


# Step is the normalized internal operation. Only these fields appear on the wire.
_REFERENCE = ("target", "positions", "list_reference", "position_quote")
_ARGUMENTS: dict[str, tuple[str, ...]] = {
    "inspect_attempt": (*_REFERENCE, "outputs"),
    "get_evaluation_context": (*_REFERENCE, "detail", "outputs"),
    "get_pipeline_snapshot": (*_REFERENCE, "outputs"),
    "summarize_report": (*_REFERENCE, "metric_keys", "outputs"),
    "get_dataset_version": (*_REFERENCE, "outputs"),
    "trace_version": (*_REFERENCE, "outputs"),
    "compare_runs": (*_REFERENCE, "metric_keys", "outputs"),
    "resolve_reference": _REFERENCE,
    "search_datasets": ("keyword", "purpose", "exclude"),
    "search_projects": ("keyword",),
    "list_workflow_tasks": ("keyword", "yesterday", "failed", "each_result", "facts"),
    "list_my_tasks": ("keyword", "task_status", "failed"),
    "inspect_background_job": ("keyword", "failed"),
    "get_feature_guide": ("feature_id",),
    "navigate_to": ("feature_id",),
    "search_features": ("feature_id",),
    "search_capabilities": ("creation", "feature_id"),
    "get_page_context": (),
    "search_memory": (),
    "propose_memory": (),
    "forget_memory": (),
    "list_dataset_options": (),
    "list_evaluation_options": (),
    "create_dataset": (),
    "create_evaluation_run": (),
    "create_project": (),
}


@dataclass(frozen=True)
class Contract:
    fields: tuple[str, ...]
    required: tuple[str, ...] = ()

    def variants(self) -> tuple["Contract", ...]:
        if "creation" in self.fields:
            return (Contract(("creation",), ("creation",)), Contract(("feature_id",)))
        return (self,)


def contract(name: str, fields: Payload) -> Contract:
    if name not in _ARGUMENTS:
        raise Unavailable("invalid_tool")
    required: tuple[str, ...] = ()
    if name in ("get_feature_guide", "search_features", "navigate_to"):
        required = ("feature_id",)
    if name == "get_evaluation_context":
        required = ("detail",)
    return Contract(tuple(k for k in _ARGUMENTS[name] if k in fields), required)


@dataclass(frozen=True)
class PlannerSchema:
    fields: Payload
    tools: dict[str, Contract]

    def wire(self) -> Payload:
        # Only identical signatures share a branch. Capability lookup and form requests are exclusive.
        groups: dict[Contract, list[str]] = {}
        for name, spec in self.tools.items():
            for variant in spec.variants():
                groups.setdefault(variant, []).append(name)
        branches: list[Payload] = []
        definitions: Payload = {}
        for spec, names in groups.items():
            props: Payload = {"tool": {"type": "string", "enum": names}}
            for key in spec.fields:
                rule = self.fields[key]
                if (
                    len(encoded(rule)) < 40
                    or sum(key in branch.fields for branch in groups) == 1
                ):
                    props[key] = rule
                else:
                    definitions[key] = rule
                    props[key] = {"$ref": f"#/$defs/{key}"}
            branches.append(
                {
                    "type": "object",
                    "properties": props,
                    "required": ["tool", *spec.required],
                    "additionalProperties": False,
                }
            )
        if not branches:
            raise Unavailable("invalid_tool")
        return {
            "type": "object",
            "$defs": definitions,
            "properties": {"call": {"anyOf": branches}, "finish": {"type": "boolean"}},
            "required": ["call", "finish"],
            "additionalProperties": False,
        }

    def parse(self, raw: str) -> Step:
        response = json.loads(raw)
        if (
            not isinstance(response, dict)
            or response.keys() != {"call", "finish"}
            or not isinstance(response["finish"], bool)
        ):
            raise Unavailable("invalid_reply")
        payload = response["call"]
        if not isinstance(payload, dict) or not isinstance(payload.get("tool"), str):
            raise Unavailable("invalid_reply")
        name = payload["tool"]
        spec = self.tools.get(name)
        if not spec or not any(
            set(payload).issubset({"tool", *v.fields}) for v in spec.variants()
        ):
            raise Unavailable("invalid_tool")
        if not all(k in payload for k in spec.required) or any(
            v is None for v in payload.values()
        ):
            raise Unavailable("invalid_reply")
        if "outputs" in spec.fields:
            requested = payload.pop("outputs", [])
            if not isinstance(requested, list):
                raise Unavailable("invalid_reply")
            if "detail" in spec.fields:
                primary = payload.pop("detail")
                if primary not in ("inputs", "model_name"):
                    raise Unavailable("invalid_tool")
            else:
                primary = next(f for f, reader in READERS.items() if reader == name)
            # The tool already supplies its primary output. Never manufacture a
            # duplicate. Repeated entries submitted by the model still fail validation.
            payload["facts"] = (
                requested if primary in requested else [primary, *requested]
            )
        payload["finish"] = response["finish"]
        return Step.model_validate_json(json.dumps(payload), strict=True)


def plan_schema(
    available: list[str],
    features: list[str],
    current: Reviewed,
    references: References = References(),
    *,
    creations: tuple[str, ...] = (),
) -> PlannerSchema:
    fields = _field_schemas(
        available, features, current, references, creations=creations
    )
    if "facts" in fields:
        fields["outputs"] = fields["facts"]
    if "get_evaluation_context" in available:
        fields["detail"] = {"type": "string", "enum": ["inputs", "model_name"]}
    return PlannerSchema(fields, {name: contract(name, fields) for name in available})


def compile_reads(proposal: Step, allowed: list[str], remaining: int) -> list[Step]:
    """Bind only model-declared outputs to registered readers, before any execution."""
    facts = proposal.facts
    if proposal.tool not in allowed or len(set(facts)) != len(facts):
        raise Unavailable("invalid_tool")
    if proposal.positions and proposal.target not in (None, Target.LIST):
        raise Unavailable("invalid_tool")
    if (
        proposal.positions or proposal.target not in (None, Target.UNRESOLVED)
    ) and proposal.tool not in READ_FACTS | {"resolve_reference"}:
        raise Unavailable("invalid_tool")
    if (proposal.list_reference or proposal.position_quote) and not proposal.positions:
        raise Unavailable("invalid_tool")
    if proposal.each_result and (proposal.tool != "list_workflow_tasks" or not facts):
        raise Unavailable("invalid_tool")
    if proposal.yesterday and proposal.tool != "list_workflow_tasks":
        raise Unavailable("invalid_tool")
    if proposal.metric_keys and (
        len(set(proposal.metric_keys)) != len(proposal.metric_keys)
        or not {"metrics", "comparison"}.intersection(facts)
    ):
        raise Unavailable("invalid_tool")
    if proposal.failed and proposal.tool not in {
        "list_workflow_tasks",
        "inspect_background_job",
        "list_my_tasks",
    }:
        raise Unavailable("invalid_tool")
    if proposal.task_status and proposal.tool != "list_my_tasks":
        raise Unavailable("invalid_tool")
    if (proposal.purpose or proposal.exclude) and proposal.tool != "search_datasets":
        raise Unavailable("invalid_tool")
    if proposal.creation and (
        proposal.tool != "search_capabilities"
        or proposal.feature_id is not None
        or proposal.target is not None
        or facts
    ):
        raise Unavailable("invalid_tool")
    if proposal.feature_id and proposal.tool not in FEATURE_TOOLS:
        raise Unavailable("invalid_tool")
    if proposal.keyword and proposal.tool not in {
        "search_datasets",
        "search_projects",
        "list_workflow_tasks",
        "list_my_tasks",
        "inspect_background_job",
    }:
        raise Unavailable("invalid_tool")
    if proposal.purpose and proposal.exclude == proposal.purpose:
        raise Unavailable("invalid_tool")
    if not facts:
        if proposal.tool in READ_FACTS:
            raise Unavailable("invalid_tool")
        return [proposal]
    readers = [READERS[key] for key in facts]
    listing = proposal.tool == "list_workflow_tasks"
    if (
        (not listing and proposal.tool not in readers)
        or not set(readers).issubset(allowed)
        or len(facts) + int(listing) > remaining
    ):
        raise Unavailable("invalid_tool")
    batch = [proposal.model_copy(update={"facts": []})] if listing else []
    # Bind the pair before executing any per-run reads in the same plan.
    for key in sorted(facts, key=lambda item: item != "comparison"):
        batch.append(
            proposal.model_copy(
                update={"tool": READERS[key], "facts": [key], "finish": True}
            )
        )
    return batch
