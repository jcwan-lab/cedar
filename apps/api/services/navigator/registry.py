"""Shared service identities and Navigator-local tools. Models never receive commit authority."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal


from apps.api.db.serialization import CedarInputSchema
from apps.api.enums.navigator import Destination as D
from apps.api.schemas.navigator import (
    Ask,
    PublishTemplateDraft,
    PublishRunnerDraft,
    FreezeDatasetDraft,
    SubmitAnnotationDraft,
    SubmitReviewDraft,
    TriggerEvaluationDraft,
    RerunEvaluationDraft,
    CancelEvaluationDraft,
    RetryNodeDraft,
    DatasetDraft,
    EditProjectDraft,
    EditRunnerDraft,
    BatchDraft,
    EvaluationDraft,
    Evidence,
    ProjectDraft,
    RunnerDraft,
    ModelDraft,
)
from apps.api.schemas import navigator_extra as extra
from apps.api.schemas.navigator_tools import ToolResult
from apps.api.services.navigator.discovery import READS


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
    "get_domain_knowledge": Tool(tuple(D), "authorized product concepts", page_size=3),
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


@dataclass(frozen=True)
class Form:
    feature: str
    client: str
    target: str
    request: type[extra.WebDraft]
    description: str


FORMS = {
    "configure_batch_steps": Form(
        "projects.configure",
        "configureBatchStepsApi",
        "batch",
        extra.ConfigureBatchStepsDraft,
        "Configure batch steps after reviewing the target and parameters.",
    ),
    "update_batch_step": Form(
        "projects.step",
        "updateBatchStepApi",
        "step",
        extra.UpdateBatchStepDraft,
        "Edit batch step after reviewing the target and parameters.",
    ),
    "import_batch_samples": Form(
        "projects.samples",
        "importBatchSamplesApi",
        "batch",
        extra.ImportBatchSamplesDraft,
        "Import batch samples after reviewing the target and parameters.",
    ),
    "import_preannotations": Form(
        "projects.preannotations",
        "importMappedPreannotationsApi",
        "batch",
        extra.ImportPreannotationsDraft,
        "Import mapped preannotations after reviewing the target and parameters.",
    ),
    "import_dialogue_package": Form(
        "projects.dialogues",
        "importDialoguePackageApi",
        "batch",
        extra.ImportDialoguePackageDraft,
        "Import dialogue package after reviewing the target and parameters.",
    ),
    "assign_attempt": Form(
        "projects.assign",
        "assignAttemptApi",
        "ready",
        extra.AssignAttemptDraft,
        "Assign task after reviewing the target and parameters.",
    ),
    "cancel_work_item": Form(
        "projects.cancel",
        "cancelWorkItemApi",
        "work",
        extra.CancelWorkItemDraft,
        "Cancel work item after reviewing the target and parameters.",
    ),
    "create_project_export": Form(
        "projects.export",
        "createProjectExportTaskApi",
        "project",
        extra.CreateProjectExportDraft,
        "Export project after reviewing the target and parameters.",
    ),
    "migrate_project_data": Form(
        "projects.migrate",
        "createProjectExportTaskApi.migrate",
        "project",
        extra.MigrateProjectDataDraft,
        "Migrate project data after reviewing the target and parameters.",
    ),
    "claim_task": Form(
        "tasks.claim",
        "claimNextAttempt",
        "queue",
        extra.ClaimTaskDraft,
        "Claim tasks after reviewing the target and parameters.",
    ),
    "open_reserved": Form(
        "tasks.open",
        "openReserved",
        "reserved",
        extra.OpenReservedDraft,
        "Open reserved task after reviewing the target and parameters.",
    ),
    "release_claims": Form(
        "tasks.release",
        "releaseRemainingClaims",
        "release",
        extra.ReleaseClaimsDraft,
        "Release remaining reservations after reviewing the target and parameters.",
    ),
    "save_attempt_draft": Form(
        "tasks.save",
        "saveAttemptDraftApi",
        "active",
        extra.SaveAttemptCommand,
        "Save annotation draft after reviewing the target and parameters.",
    ),
    "skip_attempt": Form(
        "tasks.skip",
        "skipAttemptApi",
        "active",
        extra.SkipAttemptDraft,
        "Skip active task after reviewing the target and parameters.",
    ),
    "create_template": Form(
        "templates.create",
        "createWorkspaceTemplate",
        "workspace",
        extra.CreateTemplateDraft,
        "Create workspace template after reviewing the target and parameters.",
    ),
    "create_template_version": Form(
        "templates.derive",
        "createTemplateVersionApi",
        "template",
        extra.CreateTemplateVersionDraft,
        "Create template version after reviewing the target and parameters.",
    ),
    "update_template_version": Form(
        "templates.edit",
        "updateTemplateVersionApi",
        "template_version",
        extra.UpdateTemplateVersionDraft,
        "Edit template draft after reviewing the target and parameters.",
    ),
    "create_folder": Form(
        "datasets.folder",
        "createDatasetFolder",
        "workspace",
        extra.CreateFolderDraft,
        "Create dataset folder after reviewing the target and parameters.",
    ),
    "update_folder": Form(
        "datasets.rename",
        "updateDatasetFolderApi",
        "folder",
        extra.UpdateFolderDraft,
        "Edit dataset folder after reviewing the target and parameters.",
    ),
    "move_folder": Form(
        "datasets.move",
        "moveDatasetFolderApi",
        "folder",
        extra.MoveFolderDraft,
        "Move dataset folder after reviewing the target and parameters.",
    ),
    "update_dataset": Form(
        "datasets.edit",
        "updateDatasetApi",
        "dataset",
        extra.UpdateDatasetDraft,
        "Edit dataset after reviewing the target and parameters.",
    ),
    "derive_dataset_draft": Form(
        "datasets.derive",
        "deriveDatasetDraftApi",
        "dataset",
        extra.DeriveDatasetCommand,
        "Derive dataset draft after reviewing the target and parameters.",
    ),
    "review_dataset_draft": Form(
        "datasets.review",
        "reviewDatasetDraft",
        "dataset",
        extra.ReviewDatasetCommand,
        "Review dataset draft after reviewing the target and parameters.",
    ),
    "save_item_draft": Form(
        "datasets.save",
        "saveDatasetItemDraftApi",
        "dataset",
        extra.SaveItemCommand,
        "Save sample draft after reviewing the target and parameters.",
    ),
    "create_export": Form(
        "exports.create",
        "createExportApi",
        "train",
        extra.CreateExportDraft,
        "Create training export after reviewing the target and parameters.",
    ),
    "create_runner_version": Form(
        "runners.derive",
        "createRunnerVersionApi",
        "runner",
        extra.CreateRunnerVersionDraft,
        "Create Runner version after reviewing the target and parameters.",
    ),
    "update_runner_version": Form(
        "runners.update",
        "updateRunnerVersionApi",
        "runner_version",
        extra.UpdateRunnerVersionDraft,
        "Edit Runner version after reviewing the target and parameters.",
    ),
    "create_model_version": Form(
        "runners.version",
        "createModelVersionApi",
        "model",
        extra.CreateModelVersionDraft,
        "Create model version after reviewing the target and parameters.",
    ),
}
ISOLATED = {
    **{key: D(spec.feature.partition(".")[0]) for key, spec in FORMS.items()},
    "publish_template": D.TEMPLATES,
    "publish_runner": D.RUNNERS,
    "freeze_dataset": D.DATASETS,
    "submit_annotation": D.TASKS,
    "submit_review": D.TASKS,
    "trigger_evaluation": D.EVALUATIONS,
    "rerun_evaluation": D.EVALUATIONS,
    "cancel_evaluation": D.EVALUATIONS,
    "retry_node": D.EVALUATIONS,
}

WRITES = {
    **ISOLATED,
    "update_project": D.PROJECTS,
    "create_batch": D.PROJECTS,
    "update_runner": D.RUNNERS,
    "create_runner": D.RUNNERS,
    "create_model": D.RUNNERS,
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
    "publish_template": "Publish a validated private template draft.",
    "publish_runner": "Publish a saved Runner version in the local simulator.",
    "freeze_dataset": "Freeze the current accepted members for training or testing.",
    "submit_annotation": "Submit your latest saved annotation after checking the lease and draft version.",
    "submit_review": "Approve or return a review or acceptance task after checking the submitted revision.",
    "trigger_evaluation": "Start the selected queued evaluation attempt in the local simulator.",
    "rerun_evaluation": "Queue a new attempt for a finished evaluation without replacing earlier attempts.",
    "cancel_evaluation": "Request cancellation of the current active evaluation attempt.",
    **{key: spec.description for key, spec in FORMS.items()},
    "retry_node": "Select a failed node from the latest attempt for a simulated retry.",
    "create_batch": "Preview a new project batch using a published template.",
    "update_runner": "Preview runner name and description changes.",
    "update_project": "Preview project name and description changes.",
    "create_runner": "Preview a runner registration.",
    "create_model": "Preview a model registration.",
    "resolve_reference": "Clarify a missing or ambiguous target before reading facts.",
    "search_features": "Find where a feature is located in CEDAR.",
    "get_domain_knowledge": "Explain what CEDAR concepts mean, why they exist and how they relate. Excludes how-to questions and requests to perform an action. Select all needed topics from knowledge_index in one call with finish=true. The writer uses the retrieved text. No live data or UI instructions.",
    "get_feature_guide": "Explain how to do something when guidance is requested, including Web-only procedures. Use the operation feature_id. An imperative to set something up calls for a capability check.",
    "search_projects": "List or locate projects by name or quoted #ID in keyword. For downloads use list_project_exports. For completion, progress or batch counts discover a project reader with search_capabilities first.",
    "list_my_tasks": "List my annotation work or quote its task #ID in keyword.",
    "search_datasets": "List all datasets or find datasets by purpose, name or quoted #ID in keyword. No filters needed to list all. For dataset downloads use list_exports.",
    "get_dataset_version": "Frozen dataset used by a run, version and sample count.",
    "trace_version": "Dataset ancestry and source projects.",
    "list_workflow_tasks": "List evaluations by creation time, status or quoted #ID in keyword.",
    "get_evaluation_context": "Model name or submitted and observed inputs only.",
    "inspect_attempt": "Explain failures, missing scores and predictions per attempt.",
    "get_pipeline_snapshot": "Pipeline nodes and execution phases.",
    "summarize_report": "Report individual metric values or offer report and artifact downloads for a specific attempt. For a comparison between runs use compare_runs.",
    "compare_runs": "Compare any two runs in order, including a comparison of a single metric.",
    "inspect_background_job": "List jobs or look up a job by display number or full UUID quoted in keyword. Omit keyword for lists.",
    "search_capabilities": "Load an unloaded reader by action or module. For commands to create or set up resources, even without parameters, use creation with an exact request_quote if listed in creation_features, otherwise check feature_id for Web support. No procedural guidance.",
    "get_page_context": "Identify the current page and selection.",
    "navigate_to": "Provide a destination when asked to open a feature.",
    "search_memory": "List confirmed preferences.",
    "propose_memory": "Propose a durable preference. Supply remember.quote in the response. Only user confirmation saves it.",
    "forget_memory": "Ask which preference to remove.",
    "list_evaluation_options": "Show available evaluation inputs.",
    "list_dataset_options": "Show available dataset folders.",
    "create_project": "Preview an annotation project.",
    "create_dataset": "Preview creating a dataset after a capability check.",
    "create_evaluation_run": "Preview an evaluation.",
}


def definitions() -> list[tuple[str, Tool]]:
    from dataclasses import replace

    result: list[tuple[str, Tool]] = []
    for name, reader in READS.items():
        result.append(
            (
                name,
                Tool(
                    (*reader.modules, *reader.required),
                    "authorized view and resource",
                    ("code", "message", "data"),
                    description=reader.description,
                    implementation="apps.api.services.navigator.business",
                ),
            )
        )
    for name, tool in _existing.items():
        impl = "apps.api.services.navigator." + (
            "catalog" if name in ("search_features", "get_feature_guide") else "tools"
        )
        if name == "get_domain_knowledge":
            impl = "apps.api.services.navigator.knowledge"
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
                **{key: spec.request for key, spec in FORMS.items()},
                "publish_template": PublishTemplateDraft,
                "publish_runner": PublishRunnerDraft,
                "freeze_dataset": FreezeDatasetDraft,
                "submit_annotation": SubmitAnnotationDraft,
                "submit_review": SubmitReviewDraft,
                "trigger_evaluation": TriggerEvaluationDraft,
                "rerun_evaluation": RerunEvaluationDraft,
                "cancel_evaluation": CancelEvaluationDraft,
                "retry_node": RetryNodeDraft,
                "create_project": ProjectDraft,
                "create_runner": RunnerDraft,
                "update_project": EditProjectDraft,
                "update_runner": EditRunnerDraft,
                "create_batch": BatchDraft,
                "create_model": ModelDraft,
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
        (name, replace(tool, description=DESCRIPTIONS.get(name, tool.description)))
        for name, tool in result
    ]


TOOLS = register(definitions())
