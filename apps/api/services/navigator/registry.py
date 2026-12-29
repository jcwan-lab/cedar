"""Shared service identities and Navigator-local tools. Models never receive commit authority."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from pydantic import Field

from apps.api.db.serialization import CedarInputSchema
from apps.api.enums.navigator import Destination as D
from apps.api.schemas.navigator import (
    Ask,
    DatasetDraft,
    EvaluationDraft,
    Evidence,
    ProjectDraft,
)
from apps.api.schemas.navigator_tools import ToolResult


class GuideInput(CedarInputSchema):
    id: str = Field(min_length=1, max_length=64)


@dataclass(frozen=True)
class Tool:
    destinations: tuple[D, ...]
    permission: str
    outbound: tuple[str, ...] = ()
    request: type[CedarInputSchema] = Ask
    response: type[ToolResult] = ToolResult
    timeout_seconds: int = 5
    page_size: int = 10
    parallel: bool = False
    description: str = ""
    origin: Literal["mcp_shared", "navigator_native"] = "navigator_native"
    implementation: str = ""
    effect: Literal["read", "navigation", "memory", "write"] = "read"
    model_access: Literal["call", "prepare", "deny"] = "call"
    version: int = 1

    def validate(self, allowed: set[D], evidence: Evidence) -> None:
        targets = {
            *evidence.requires,
            *(card.destination for card in evidence.features),
        }
        if evidence.evaluations:
            targets.add(D.EVALUATIONS)
        if any(ref.dataset_version_id for ref in evidence.evaluations):
            targets.add(D.DATASETS)
        if not targets.issubset(allowed) or not targets.issubset(self.destinations):
            raise ValueError("Unavailable tool destination")
        if (
            len(evidence.features) + len(evidence.resources) + len(evidence.evaluations)
            > self.page_size
        ):
            raise ValueError("Invalid tool page")


EVALUATION = Tool(
    (D.EVALUATIONS, D.DATASETS),
    "evaluation and folder, separately authorized dataset link",
)
_existing = {
    "resolve_reference": Tool(
        tuple(D), "ask for a target without selecting on behalf of the user"
    ),
    "search_features": Tool(
        tuple(D), "module or role", ("id", "title", "steps"), page_size=3
    ),
    "get_feature_guide": Tool(
        tuple(D), "authorized candidate", ("steps",), page_size=1
    ),
    "search_projects": Tool((D.PROJECTS, D.TASKS), "manager or participant"),
    "list_my_tasks": Tool((D.TASKS,), "own active lease or reservation"),
    "search_datasets": Tool((D.DATASETS,), "module and folder"),
    "get_dataset_version": EVALUATION,
    "trace_version": Tool(
        (*EVALUATION.destinations, D.PROJECTS), "evaluation, folder and project module"
    ),
    "list_workflow_tasks": EVALUATION,
    "get_evaluation_context": EVALUATION,
    "inspect_attempt": EVALUATION,
    "get_pipeline_snapshot": EVALUATION,
    "summarize_report": EVALUATION,
    "compare_runs": EVALUATION,
    "inspect_background_job": Tool((D.JOBS,), "workspace membership and scope"),
}

SHARED = {
    "list_workflow_tasks": "list_workflow_tasks",
    "trace_version": "discovery",
    "inspect_attempt": "inspect_attempt",
    "summarize_report": "reports",
    "compare_runs": "reports",
}
WRITES = {
    "create_project": D.PROJECTS,
    "create_dataset": D.DATASETS,
    "create_evaluation_run": D.EVALUATIONS,
}


def register(entries: list[tuple[str, Tool]]) -> MappingProxyType[str, Tool]:
    import importlib
    from importlib.util import find_spec

    tools: dict[str, Tool] = {}
    for name, tool in entries:
        if (
            not name
            or name in tools
            or not tool.implementation
            or not tool.description.strip()
            or not tool.description.isascii()
            or not tool.permission
            or not tool.destinations
            or tool.version < 1
            or not 0 < tool.page_size <= 10
            or not 0 < tool.timeout_seconds <= 5
            or not issubclass(tool.request, CedarInputSchema)
            or not issubclass(tool.response, ToolResult)
            or not set(tool.outbound).issubset(
                {"code", "message", "data", "id", "title", "steps"}
            )
            or not {"code", "message", "data"}.issubset(tool.outbound)
            or tool.origin not in ("navigator_native", "mcp_shared")
            or tool.effect not in ("memory", "navigation", "write", "read")
            or tool.model_access not in ("call", "prepare", "deny")
            or (tool.effect == "write") != (name in WRITES)
        ):
            raise ValueError("Invalid tool registration")
        if (name in SHARED) != (tool.origin == "mcp_shared") or (
            tool.effect in ("memory", "write") and tool.model_access != "prepare"
        ):
            raise ValueError("Invalid tool authority")
        expected = (
            ("apps.api.services.agent_tools." + SHARED[name])
            if name in SHARED
            else None
        )
        if expected and tool.implementation != expected:
            raise ValueError("Invalid shared implementation")
        if not expected and not tool.implementation.startswith(
            "apps.api.services.navigator."
        ):
            raise ValueError("Invalid local implementation")
        if not find_spec(tool.implementation):
            raise ValueError("Missing implementation")
        if name in SHARED and not callable(
            getattr(importlib.import_module(tool.implementation), name, None)
        ):
            raise ValueError("Missing shared service")
        tools[name] = tool
    return MappingProxyType(tools)


# Public English contracts. Only descriptions of currently offered tools reach the model.
DESCRIPTIONS = {
    "resolve_reference": "Ask for an absent or ambiguous target.",
    "search_features": "Find a product entry.",
    "get_feature_guide": "Explain how to use a feature, without acting.",
    "search_projects": "Find visible annotation projects.",
    "list_my_tasks": "Show my annotation work.",
    "search_datasets": "Find datasets by purpose or exact name.",
    "get_dataset_version": "Frozen dataset used by a run, version and sample count.",
    "trace_version": "Dataset ancestry and source projects.",
    "list_workflow_tasks": "List evaluations by creation time and status.",
    "get_evaluation_context": "Model name or submitted and observed inputs only.",
    "inspect_attempt": "Explain failures, missing scores and predictions per attempt.",
    "get_pipeline_snapshot": "Pipeline nodes and execution phases.",
    "summarize_report": "Measured values such as WER and CER.",
    "compare_runs": "Metric deltas for two runs in order.",
    "inspect_background_job": "Inspect background jobs.",
    "search_capabilities": "No arguments for unsupported requests. Use creation only for explicit CEDAR project, dataset or evaluation creation.",
    "get_page_context": "Identify the open page.",
    "navigate_to": "Open a product entry.",
    "search_memory": "List confirmed preferences.",
    "propose_memory": "Propose a preference for confirmation.",
    "forget_memory": "Ask which preference to remove.",
    "list_evaluation_options": "Show available evaluation inputs.",
    "list_dataset_options": "Show available dataset folders.",
    "create_project": "Preview an annotation project.",
    "create_dataset": "Preview a dataset.",
    "create_evaluation_run": "Preview an evaluation.",
}


def definitions() -> list[tuple[str, Tool]]:
    from dataclasses import replace

    result: list[tuple[str, Tool]] = []
    for name, tool in _existing.items():
        impl = "apps.api.services.navigator." + (
            "catalog" if name in ("search_features", "get_feature_guide") else "tools"
        )
        if name in SHARED:
            tool = replace(tool, origin="mcp_shared")
            impl = "apps.api.services.agent_tools." + SHARED[name]
        result.append(
            (
                name,
                replace(
                    tool,
                    implementation=impl,
                    outbound=(*tool.outbound, "code", "message", "data"),
                ),
            )
        )
    for name in (
        "search_capabilities",
        "get_page_context",
        "navigate_to",
        "search_memory",
        "propose_memory",
        "forget_memory",
        "list_evaluation_options",
        "list_dataset_options",
        *WRITES,
    ):
        target = WRITES.get(name) or {
            "list_dataset_options": D.DATASETS,
            "list_evaluation_options": D.EVALUATIONS,
        }.get(name)
        tool = Tool(
            (target,) if target else tuple(D),
            "workspace membership and resource grants",
            request={
                "create_project": ProjectDraft,
                "create_dataset": DatasetDraft,
                "create_evaluation_run": EvaluationDraft,
            }.get(name, Ask),
            outbound=("code", "message", "data"),
            implementation="apps.api.services.navigator."
            + (
                "actions"
                if target
                else "memory"
                if name.endswith("_memory")
                else "planner"
            ),
            effect="write"
            if name in WRITES
            else "memory"
            if name in ("propose_memory", "forget_memory")
            else "navigation"
            if name == "navigate_to"
            else "read",
            model_access="prepare"
            if name in WRITES or name in ("propose_memory", "forget_memory")
            else "call",
        )
        result.append((name, tool))
    return [
        (name, replace(tool, description=DESCRIPTIONS[name])) for name, tool in result
    ]


TOOLS = register(definitions())
MODEL_TOOLS = MappingProxyType({"get_feature_guide": GuideInput})
