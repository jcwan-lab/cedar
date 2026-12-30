"""Gemini planner parameters and validation of model-declared operations."""

import json
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator

from apps.api.db.serialization import CedarInputSchema
from apps.api.enums.navigator import Destination, Target
from apps.api.services.navigator.gateway import (
    DIRECT_ANSWER_LIMIT,
    Payload,
    Unavailable,
    encoded,
)
from apps.api.services.navigator.natural import Reviewed
from apps.api.services.navigator.discovery import PROJECT_READS, READS
from apps.api.services.navigator.registry import FORMS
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
    following: list[str] = Field(default_factory=list, max_length=2)

    @model_validator(mode="after")
    def validate_following(self) -> "Creation":
        keys = [self.feature_id, *self.following]
        if len(set(keys)) != len(keys) or any(k not in FEATURES for k in keys):
            raise ValueError("Unknown or duplicate creation step")
        return self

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
    topics: list[Destination] = Field(default_factory=list, min_length=1, max_length=3)

    @field_validator("topics")
    @classmethod
    def distinct_topics(cls, topics: list[Destination]) -> list[Destination]:
        if len(set(topics)) != len(topics):
            raise ValueError("Duplicate knowledge topic")
        return topics

    saved_inputs: bool = Field(default=False, strict=True)
    reason: Literal["outside_product"] | None = None
    roster_quote: str | None = Field(
        default=None, min_length=2, max_length=240, repr=False
    )
    facts: list[Fact] = Field(
        default_factory=list,
        max_length=3,
        description="All requested facts once each.",
    )
    tool: str = Field(min_length=1, max_length=64)
    feature_id: str | None = Field(default=None, max_length=64)
    project_source: Literal["page", "previous", "list"] | None = None
    module: str | None = Field(default=None, min_length=1, max_length=32)
    action: str | None = Field(default=None, min_length=1, max_length=64)
    positions: list[Annotated[int, Field(strict=True, ge=1, le=10)]] = Field(
        default_factory=list,
        min_length=1,
        max_length=3,
        description="One-based result positions in user order.",
    )

    page_positions: list[Annotated[int, Field(strict=True, ge=1, le=100)]] = Field(
        default_factory=list,
        min_length=1,
        max_length=10,
        description="One-based visible rows in user order.",
    )

    @field_validator("positions", "page_positions")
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
        description="Quote explicit list provenance, excluding the ordinal.",
    )
    position_quote: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        repr=False,
        description="Quote the ordinal separately.",
    )
    target: Target | None = None
    each_result: bool = Field(
        default=False,
        strict=True,
        description="Only for explicit per-result details.",
    )
    keyword: str | None = Field(default=None, min_length=1, max_length=128, repr=False)
    yesterday: bool = Field(default=False, strict=True)
    failed: bool = Field(default=False, strict=True)
    task_status: Literal["reserved", "in_progress"] | None = None
    metric_keys: list[Literal["WER", "CER", "Accuracy"]] = Field(
        default_factory=list,
        max_length=3,
        description="Distinct requested measures.",
    )
    purpose: Literal["train", "test"] | None = None
    exclude: Literal["train", "test"] | None = None
    creation: Creation | None = None
    finish: bool = Field(default=False, strict=True)

    def identity(self) -> CallIdentity:
        # Irrelevant model arguments must not defeat duplicate detection.
        return (
            self.tool,
            ",".join(sorted(self.topics))
            if self.topics
            else self.creation.feature_id
            if self.creation
            else self.feature_id or self.action or self.module
            if self.tool in FEATURE_TOOLS
            else self.facts[0]
            if self.facts
            else None,
            tuple(self.page_positions)
            if self.tool in ("inspect_page_rows", "get_report_samples")
            else tuple(self.positions)
            if self.tool in READ_FACTS
            else (),
        )


@dataclass(frozen=True)
class References:
    page: bool = False
    previous: int = 0
    ordered: int = 0
    version: bool = False
    projects: int = 0
    open_project: bool = False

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
            **({"project_page": True} if self.open_project else {}),
            **({"project_previous": True} if self.projects == 1 else {}),
        }


def _field_schemas(
    available: list[str],
    features: list[str],
    current: Reviewed,
    references: References = References(),
    *,
    creations: tuple[str, ...] = (),
    permitted: set[str] | None = None,
) -> Payload:
    schema = Step.model_json_schema()
    props = schema["properties"]
    definitions = schema.pop("$defs")
    props["tool"]["enum"] = available
    del props["topics"]
    if "get_domain_knowledge" in available:
        topics = sorted({key.split(".")[0] for key in features} & set(Destination))
        if not topics:
            raise Unavailable("invalid_tool")
        props["topics"] = {
            "type": "array",
            "items": {"type": "string", "enum": topics},
            "minItems": 1,
            "maxItems": min(3, len(topics)),
            "description": "Distinct domains needed for the explanation, most relevant first.",
        }
    props["target"] = {
        "type": "string",
        "enum": [t.value for t in references.options()],
        "description": "Existing reference for a fact read.",
    }
    if not references.ordered and not references.projects:
        del props["positions"]
    sources = (
        (["page"] if references.open_project else [])
        + (["previous"] if references.projects == 1 else [])
        + (["list"] if references.projects else [])
    )
    if sources:
        props["project_source"] = {"type": "string", "enum": sources}
    else:
        del props["project_source"]
    if not (references.ordered and references.page):
        del props["list_reference"], props["position_quote"]
    if "search_datasets" not in available:
        del props["purpose"], props["exclude"]
    choices = [key for key in FEATURES if key in features and key in creations]
    if "search_capabilities" in available and choices:
        creation = definitions["Creation"]
        creation["description"] = (
            "Explicit request to act now. Check permission and missing inputs before preview."
        )
        creation["properties"] = {
            "feature_id": {"type": "string", "enum": choices},
            "request_quote": creation["properties"]["request_quote"],
            "following": {
                "type": "array",
                "items": {"type": "string", "enum": choices},
                "maxItems": 2,
                "description": "Other requested actions in order.",
            },
        }
        creation["properties"]["request_quote"].pop("title", None)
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
    # Only advertise lookups backed by a visible reader. This directory grants no execution rights.
    directory = {
        name: spec
        for name, spec in READS.items()
        if spec.feature in features and (permitted is None or name in permitted)
    }
    if directory:
        props["module"] = {
            "type": "string",
            "enum": sorted({key.split(".")[0] for key in features}),
            "description": "Discover a module when the reader is unknown.",
        }
        unloaded = sorted(directory.keys() - set(available))
        if unloaded:
            props["action"] = {
                "type": "string",
                "enum": unloaded,
                "description": "Load a reader from discovery to query next.",
            }
        else:
            del props["action"]
    else:
        del props["module"], props["action"]
    if features:
        props["feature_id"] = {
            "type": "string",
            "enum": features,
            "description": "Visible feature for guidance, navigation or availability.",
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
        spec.pop("minLength", None)
        spec.pop("maxLength", None)
    return props


# Step is the normalized internal operation. Only these fields appear on the wire.
_REFERENCE = ("target", "positions", "list_reference", "position_quote")
_ARGUMENTS: dict[str, tuple[str, ...]] = {
    **{
        name: ("keyword", "project_source", "positions")
        if name in PROJECT_READS
        else ("page_positions",)
        if name in ("inspect_page_rows", "get_report_samples")
        else ()
        for name in READS
    },
    "list_exports": ("keyword",),
    "inspect_attempt": (*_REFERENCE, "outputs"),
    "get_evaluation_context": (*_REFERENCE, "detail", "saved_inputs", "outputs"),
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
    "get_domain_knowledge": ("topics",),
    "get_feature_guide": ("feature_id",),
    "navigate_to": ("feature_id",),
    "search_features": ("feature_id",),
    "search_capabilities": ("creation", "feature_id", "action", "module", "reason"),
    "get_page_context": (),
    "list_workspace_members": ("roster_quote",),
    "search_memory": (),
    "propose_memory": (),
    "forget_memory": (),
    "list_dataset_options": (),
    "list_evaluation_options": (),
    "create_dataset": (),
    "create_evaluation_run": (),
    "create_project": (),
    "create_runner": (),
    "create_model": (),
    "create_batch": (),
    "publish_template": (),
    "publish_runner": (),
    "freeze_dataset": (),
    "submit_annotation": (),
    "submit_review": (),
    "trigger_evaluation": (),
    "rerun_evaluation": (),
    "cancel_evaluation": (),
    "retry_node": (),
    **{name: () for name in FORMS},
    "update_project": (),
    "update_runner": (),
}


@dataclass(frozen=True)
class Contract:
    fields: tuple[str, ...]
    required: tuple[str, ...] = ()

    def variants(self) -> tuple["Contract", ...]:
        if "reason" in self.fields:
            return tuple(Contract((key,), (key,)) for key in self.fields)
        return (self,)


def contract(name: str, fields: Payload) -> Contract:
    if name not in _ARGUMENTS:
        raise Unavailable("invalid_tool")
    required: tuple[str, ...] = ()
    if name in ("get_feature_guide", "search_features", "navigate_to"):
        required = ("feature_id",)
    if name == "get_domain_knowledge":
        required = ("topics",)
    if name == "get_evaluation_context":
        required = ("detail",)
    return Contract(tuple(k for k in _ARGUMENTS[name] if k in fields), required)


class DirectAnswer(CedarInputSchema):
    """Initial, tool-free response. No action, argument or reference is accepted."""

    direct_answer: str = Field(
        min_length=1,
        max_length=DIRECT_ANSWER_LIMIT,
        repr=False,
        description="Use finish=true for greetings, general conversation, reasoning and explaining prior evidence in recent history. Never answer a new CEDAR question from a title or index. Obtain the relevant tool evidence for new concepts, procedures, current facts and action requests. No digits, links, identifiers or execution claims.",
    )


@dataclass(frozen=True)
class PlannerSchema:
    fields: Payload
    tools: dict[str, Contract]
    allow_direct: bool = False

    def wire(self) -> Payload:
        # Only identical signatures share a branch. Capability lookup and form requests are exclusive.
        groups: dict[Contract, list[str]] = {}
        for name, spec in self.tools.items():
            for variant in spec.variants():
                groups.setdefault(variant, []).append(name)
        branches: list[Payload] = []
        definitions: Payload = {}
        for spec in groups:
            names = groups[spec]
            props: Payload = {"tool": {"type": "string", "enum": names}}
            for key in spec.fields:
                rule = self.fields[key]
                if key == "creation":
                    # Both fields draw from the same permission-filtered set.
                    fields = dict(rule["properties"])
                    definitions["operation"] = fields["feature_id"]
                    fields["feature_id"] = {"$ref": "#/$defs/operation"}
                    fields["following"] = {
                        **fields["following"],
                        "items": fields["feature_id"],
                    }
                    rule = {**rule, "properties": fields}
                shared = "outputs" if key == "facts" else key
                uses = sum(
                    len(tools)
                    for branch, tools in groups.items()
                    if shared in branch.fields
                    or shared == "outputs"
                    and "facts" in branch.fields
                )
                if len(encoded(rule)) < 40 or uses == 1:
                    props[key] = rule
                else:
                    definitions[shared] = rule
                    props[key] = {"$ref": f"#/$defs/{shared}"}
            branches.append(
                {
                    "type": "object",
                    "properties": props,
                    "required": ["tool", *spec.required],
                    "additionalProperties": False,
                }
            )
        if self.allow_direct:
            direct = DirectAnswer.model_json_schema()
            direct.pop("title", None)
            direct.pop("description", None)
            direct["properties"]["direct_answer"].pop("title", None)
            branches.insert(0, direct)
        if not branches:
            raise Unavailable("invalid_tool")
        return {
            "type": "object",
            "$defs": definitions,
            "properties": {
                "call": {"anyOf": branches},
                "finish": {
                    "type": "boolean",
                    "description": "Use true for a single lookup or explanation: the answer writer receives all results automatically. False only to plan a distinct additional tool.",
                },
            },
            "required": ["call", "finish"],
            "additionalProperties": False,
        }

    def parse(self, raw: str) -> Step | DirectAnswer:
        response = json.loads(raw)
        if (
            not isinstance(response, dict)
            or response.keys() != {"call", "finish"}
            or not isinstance(response["finish"], bool)
        ):
            raise Unavailable("invalid_reply")
        payload = response["call"]
        if isinstance(payload, dict) and "direct_answer" in payload:
            if not self.allow_direct or not response["finish"]:
                raise Unavailable("invalid_reply")
            return DirectAnswer.model_validate(payload, strict=True)
        if not isinstance(payload, dict) or not isinstance(payload.get("tool"), str):
            raise Unavailable("invalid_reply")
        name = payload["tool"]
        spec = self.tools.get(name)
        if not spec or not any(
            set(payload).issubset({"tool", *v.fields})
            and set(v.required).issubset(payload)
            for v in spec.variants()
        ):
            raise Unavailable("invalid_tool")
        if not all(k in payload for k in spec.required) or any(
            v is None for v in payload.values()
        ):
            raise Unavailable("invalid_reply")
        if "reason" in payload and payload["reason"] != "outside_product":
            raise Unavailable("invalid_tool")
        if "topics" in payload:
            topics = payload["topics"]
            if not isinstance(topics, list) or any(
                item not in self.fields["topics"]["items"]["enum"] for item in topics
            ):
                raise Unavailable("invalid_tool")
        for key in ("module", "action", "project_source"):
            if key in payload and payload[key] not in self.fields[key]["enum"]:
                raise Unavailable("invalid_tool")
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
    permitted: set[str] | None = None,
    manual: tuple[str, ...] = (),
    allow_direct: bool = False,
) -> PlannerSchema:
    fields = _field_schemas(
        available,
        features,
        current,
        references,
        creations=creations,
        permitted=permitted,
    )
    if "search_capabilities" in available:
        fields["reason"] = {
            "type": "string",
            "enum": ["outside_product"],
            "description": "Only when unrelated to CEDAR.",
        }
    if manual:
        fields["action"] = {
            "type": "string",
            "enum": list(manual),
            "description": "Check the selected Web action.",
        }
    if "facts" in fields:
        fields["outputs"] = fields["facts"]
    if "list_workspace_members" in available:
        fields["roster_quote"] = {
            "type": "string",
            "description": "Omit for totals. Only quote a current explicit request to list individual user names.",
        }
    if "get_evaluation_context" in available:
        fields["detail"] = {"type": "string", "enum": ["inputs", "model_name"]}
    return PlannerSchema(
        fields, {name: contract(name, fields) for name in available}, allow_direct
    )


def compile_reads(proposal: Step, allowed: list[str], remaining: int) -> list[Step]:
    """Bind only model-declared outputs to registered readers, before any execution."""
    facts = proposal.facts
    if proposal.tool not in allowed or len(set(facts)) != len(facts):
        raise Unavailable("invalid_tool")
    if proposal.page_positions and proposal.tool not in (
        "inspect_page_rows",
        "get_report_samples",
    ):
        raise Unavailable("invalid_tool")
    if proposal.project_source and proposal.tool not in PROJECT_READS:
        raise Unavailable("invalid_tool")
    if proposal.tool in PROJECT_READS and (
        (proposal.keyword and (proposal.project_source or proposal.positions))
        or (bool(proposal.positions) != (proposal.project_source == "list"))
        or len(proposal.positions) > 1
        or proposal.target
    ):
        raise Unavailable("invalid_tool")
    if proposal.positions and proposal.target not in (None, Target.LIST):
        raise Unavailable("invalid_tool")
    if (
        proposal.positions or proposal.target not in (None, Target.UNRESOLVED)
    ) and proposal.tool not in READ_FACTS | PROJECT_READS | {"resolve_reference"}:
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
    if (proposal.action or proposal.module) and (
        proposal.tool != "search_capabilities"
        or proposal.creation
        or proposal.feature_id
        or proposal.action
        and proposal.module
    ):
        raise Unavailable("invalid_tool")
    if proposal.creation and (
        proposal.tool != "search_capabilities"
        or proposal.feature_id is not None
        or proposal.target is not None
        or facts
    ):
        raise Unavailable("invalid_tool")
    if bool(proposal.topics) != (proposal.tool == "get_domain_knowledge"):
        raise Unavailable("invalid_tool")
    if proposal.feature_id and proposal.tool not in FEATURE_TOOLS:
        raise Unavailable("invalid_tool")
    if proposal.keyword and proposal.tool not in PROJECT_READS | {
        "list_exports",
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
