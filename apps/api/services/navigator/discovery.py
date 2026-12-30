"""Bounded selection of extra contracts. The question is never a selection input."""

from dataclasses import dataclass

from apps.api.enums.navigator import Destination as D
from apps.api.schemas.navigator_views import PageContext


@dataclass(frozen=True)
class Reader:
    modules: tuple[D, ...]
    feature: str
    description: str
    required: tuple[D, ...] = ()

    def permitted(self, allowed: set[D]) -> bool:
        return bool(allowed.intersection(self.modules)) and allowed.issuperset(
            self.required
        )


PAGE_TOOLS = {
    "inspect_page_rows": {
        "projects",
        "templates",
        "runs",
        "models",
        "runners",
        "matrix",
        "groups",
        "exports",
    },
    "compare_selected_runs": {"compare"},
    "get_report_samples": {"outputs"},
}
READS = {
    "inspect_page_rows": Reader(
        (
            D.PROJECTS,
            D.TEMPLATES,
            D.EVALUATIONS,
            D.RUNNERS,
            D.ACL,
            D.DATASETS,
            D.EXPORTS,
        ),
        "projects.home",
        "Visible page rows in display order. Use page_positions for explicit positions in the current UI, never for previous results.",
    ),
    "compare_selected_runs": Reader(
        (D.EVALUATIONS,),
        "evaluations.compare",
        "Compare the two pinned attempts in the open comparison, including selected sample coverage.",
    ),
    "get_report_samples": Reader(
        (D.EVALUATIONS,),
        "evaluations.report",
        "Report sample coverage, missing predictions and safe scores. No raw predictions.",
    ),
    "get_project_export": Reader(
        (D.PROJECTS,),
        "projects.home",
        "Latest project export status, row count and attachments. Never issues download links.",
    ),
    "get_node_log_summary": Reader(
        (D.EVALUATIONS,),
        "evaluations.pipeline",
        "Count saved diagnostic nodes, failures and recorded log lines on the selected attempt. No live logs.",
    ),
    "get_pipeline_manifest_summary": Reader(
        (D.EVALUATIONS,),
        "evaluations.pipeline",
        "Summarize the pinned attempt's Runner version, DAG and manifest availability without returning YAML.",
    ),
    "get_dataset": Reader(
        (D.DATASETS,),
        "datasets.home",
        "Dataset language, working member count and draft state.",
    ),
    "list_dataset_items": Reader(
        (D.DATASETS,), "datasets.home", "Sample keys for the selected version or draft."
    ),
    "get_dataset_item": Reader(
        (D.DATASETS,),
        "datasets.home",
        "Saved sample status and draft revision, without content.",
    ),
    "get_item_lineage": Reader(
        (D.DATASETS,),
        "datasets.lineage",
        "Version membership history of the selected sample.",
    ),
    "get_version_diff": Reader(
        (D.DATASETS,),
        "datasets.versions",
        "Added, modified and unchanged members for a frozen version.",
    ),
    "get_runner_version": Reader(
        (D.RUNNERS, D.EVALUATIONS),
        "runners.home",
        "Saved DAG version, publication state and compatible template versions.",
    ),
    "list_my_queues": Reader(
        (D.TASKS,), "tasks.mine", "My eligible steps with ready and active work counts."
    ),
    "list_batch_steps": Reader(
        (D.PROJECTS,), "projects.progress", "Ordered steps and claim modes per batch."
    ),
    "list_step_assignments": Reader(
        (D.PROJECTS,), "projects.home", "Unique participants by workflow step type."
    ),
    "list_project_exports": Reader(
        (D.PROJECTS,),
        "projects.home",
        "Open the in-chat project ZIP download picker and show export status. Supply the exact project ID digits or name as keyword, or use the current project. The user chooses filters and confirms.",
    ),
    "list_exports": Reader(
        (D.EXPORTS,),
        "exports.home",
        "Open the in-chat dataset export and download picker, including TEST and TRAIN, even without an existing ZIP. For a specific dataset quote its ID digits or name in keyword, otherwise use the current selection. The user chooses version and format.",
        required=(D.DATASETS,),
    ),
    "list_workspace_groups": Reader(
        (D.ACL,), "acl.members", "Workspace group membership and project counts."
    ),
    "list_workspace_members": Reader(
        (D.ACL,), "acl.members", "Count workspace users and administrators with finish=true. Omit roster_quote for counts. Quote only explicit requests for individual names."
    ),
    "list_dataset_versions": Reader(
        (D.DATASETS,), "datasets.versions", "Frozen versions of the selected dataset."
    ),
    "list_runners": Reader(
        (D.RUNNERS, D.EVALUATIONS),
        "runners.home",
        "Count workspace runners, filtered and current page results, and list names.",
    ),
    "list_models": Reader(
        (D.RUNNERS, D.EVALUATIONS),
        "runners.home",
        "Count registered models and list names, not evaluation results.",
    ),
    "list_runner_versions": Reader(
        (D.RUNNERS, D.EVALUATIONS),
        "runners.home",
        "Published runner versions for this workspace or open DAG.",
    ),
    "list_model_versions": Reader(
        (D.RUNNERS, D.EVALUATIONS),
        "runners.home",
        "List model versions and their source types.",
    ),
    "get_project_overview": Reader(
        (D.PROJECTS,),
        "projects.progress",
        "Progress of the open annotation project or a project by exact name. Include accepted count and rate.",
    ),
    "list_project_batches": Reader(
        (D.PROJECTS,), "projects.batch", "Batch completion rates for a project."
    ),
    "get_project_details": Reader(
        (D.PROJECTS,),
        "projects.progress",
        "Count project tasks and samples matching the current filters.",
    ),
    "get_project_metrics": Reader(
        (D.PROJECTS,),
        "projects.progress",
        "Active work duration and submissions for an annotation project.",
    ),
    "list_templates": Reader(
        (D.TEMPLATES,), "templates.home", "Count and list visible annotation templates."
    ),
    "get_template": Reader(
        (D.TEMPLATES,),
        "templates.home",
        "Open template versions and publication status.",
    ),
    "list_dataset_folders": Reader(
        (D.DATASETS,), "datasets.home", "List authorized dataset folders."
    ),
    "count_datasets": Reader(
        (D.DATASETS,),
        "datasets.home",
        "Count datasets, not versions, within the current folder or workspace.",
    ),
    "list_background_jobs": Reader(
        (D.JOBS,), "jobs.timeline", "Workspace job status counts."
    ),
}
PROJECT_READS = {
    name
    for name, item in READS.items()
    if D.PROJECTS in item.modules and name not in PAGE_TOOLS
}


def active(page: PageContext | None, discovered: set[str]) -> set[str]:
    if not page:
        return discovered
    view = page.focus.view if page.focus else page.page.value
    return discovered | {
        name
        for name, item in READS.items()
        if (
            view in PAGE_TOOLS.get(name, set())
            or item.modules[0] == page.page
            or (page.page == D.DATASETS and name == "list_exports")
            or view == "exports"
            and D.EXPORTS in item.modules
            or view in ("runners", "models", "dag")
            and D.RUNNERS in item.modules
        )
    }


def directory(actions: list[str]) -> dict[str, list[str]]:
    """Group only the unloaded actions offered by this turn's authorized schema."""
    groups: dict[str, list[str]] = {}
    for action in actions:
        reader = READS.get(action)
        module = reader.modules[0].value if reader else "web"
        groups.setdefault(module, []).append(action)
    return groups
