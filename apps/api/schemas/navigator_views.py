"""Only opaque resource pointers and bounded view settings may cross this boundary."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from apps.api.db.serialization import CedarInputSchema, CedarSchema
from apps.api.enums.navigator import Destination as D


class Window(CedarInputSchema):
    query: str = Field(default="", max_length=256)
    number: int = Field(default=1, ge=1, le=100000, strict=True)
    size: int = Field(default=10, ge=1, le=100, strict=True)
    rows: list[UUID] = Field(default_factory=list, max_length=100)
    bound: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def check_rows(self) -> Self:
        if len(self.rows) > self.size or len(set(self.rows)) != len(self.rows):
            raise ValueError("Invalid ordered row references")
        return self


class RegistryFocus(CedarInputSchema):
    view: Literal["runners", "models"]
    window: Window = Field(default_factory=Window)


class TableFocus(CedarInputSchema):
    view: Literal["projects", "templates", "runs", "matrix", "groups"]
    window: Window = Field(default_factory=Window)
    attempts: list[UUID | None] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def check_attempts(self) -> Self:
        if len(self.attempts) != (len(self.window.rows) if self.view == "runs" else 0):
            raise ValueError("Mismatched attempt references")
        return self


class AttemptPointer(CedarInputSchema):
    task_id: UUID
    attempt_id: UUID


class CompareFocus(CedarInputSchema):
    view: Literal["compare"]
    pair: list[AttemptPointer] = Field(default_factory=list, max_length=2)
    sample_id: UUID | None = None

    @model_validator(mode="after")
    def check_pair(self) -> Self:
        if not self.pair and not self.sample_id:
            return self
        if (
            len(self.pair) != 2
            or len({r.task_id for r in self.pair}) != 2
            or len({r.attempt_id for r in self.pair}) != 2
        ):
            raise ValueError("Choose two distinct runs")
        return self


class ReportFocus(CedarInputSchema):
    view: Literal["outputs"]
    samples: Window | None = None


class PipelineFocus(CedarInputSchema):
    view: Literal["pipeline"]
    node: str | None = Field(default=None, min_length=1, max_length=256)
    node_attempt_id: UUID | None = None

    @model_validator(mode="after")
    def check_node(self) -> Self:
        if bool(self.node) != bool(self.node_attempt_id):
            raise ValueError("Missing node or attempt")
        return self


class DesignerFocus(CedarInputSchema):
    view: Literal["template_designer"]
    template_id: UUID | None = None
    version_id: UUID | None = None

    @model_validator(mode="after")
    def check_template(self) -> Self:
        if self.version_id and not self.template_id:
            raise ValueError("Missing template")
        return self


class ProjectFocus(CedarInputSchema):
    view: Literal["project"]
    project_id: UUID
    tab: Literal["overview", "details", "metrics", "members", "export"]
    batch_id: UUID | None = None
    step_id: UUID | None = None
    user_id: UUID | None = None
    mode: Literal["tasks", "data"] | None = None
    query: str = Field(default="", max_length=256)
    status: str | None = Field(default=None, max_length=48)
    annotation_id: UUID | None = None
    source_id: UUID | None = None

    @model_validator(mode="after")
    def check_details(self) -> Self:
        if self.tab != "details" and (
            self.mode or self.status or self.annotation_id or self.source_id
        ):
            raise ValueError("Unexpected project detail")
        if (self.annotation_id and self.mode != "tasks") or (
            self.source_id and self.mode != "data"
        ):
            raise ValueError("Unexpected inspector")
        if self.tab not in ("details", "metrics") and (
            self.step_id or self.user_id or self.query
        ):
            raise ValueError("Unexpected project filters")
        return self


class ObjectFocus(CedarInputSchema):
    view: Literal["job", "annotation", "template", "folder", "dataset", "dag"]
    object_id: UUID
    runner_version_id: UUID | None = None
    template_version_id: UUID | None = None
    template_tab: Literal["versions", "schema", "validate"] | None = None
    source_item_id: UUID | None = None

    @model_validator(mode="after")
    def validate_child(self) -> Self:
        if (self.template_version_id or self.template_tab) and self.view != "template":
            raise ValueError("Unexpected template context")
        if self.template_tab == "validate" and not self.template_version_id:
            raise ValueError("Validation requires a template version")
        if self.runner_version_id and self.view != "dag":
            raise ValueError("Unexpected runner version")
        if self.source_item_id and self.view != "dataset":
            raise ValueError("Unexpected dataset item")
        return self


class ExportsFocus(CedarInputSchema):
    view: Literal["exports"]
    window: Window = Field(default_factory=Window)
    folder_id: UUID | None = None


class EvaluationFormFocus(CedarInputSchema):
    view: Literal["evaluation_form"]
    dataset_version_id: UUID | None = None
    runner_version_id: UUID | None = None
    model_version_id: UUID | None = None


class SectionFocus(CedarInputSchema):
    view: Literal[
        "task_queues",
        "dataset_folders",
        "timeline",
        "snapshot",
        "folders",
    ]


type Focus = Annotated[
    RegistryFocus
    | TableFocus
    | CompareFocus
    | ReportFocus
    | PipelineFocus
    | DesignerFocus
    | ProjectFocus
    | ObjectFocus
    | SectionFocus
    | ExportsFocus
    | EvaluationFormFocus,
    Field(discriminator="view"),
]
MODULES: dict[str, tuple[D, ...]] = {
    "projects": (D.PROJECTS,),
    "templates": (D.TEMPLATES,),
    "template_designer": (D.TEMPLATES,),
    "runners": (D.RUNNERS, D.EVALUATIONS),
    "models": (D.RUNNERS, D.EVALUATIONS),
    "dag": (D.RUNNERS, D.EVALUATIONS),
    "evaluation_form": (D.EVALUATIONS,),
    "project": (D.PROJECTS,),
    "timeline": (D.JOBS,),
    "task_queues": (D.TASKS,),
    "dataset_folders": (D.DATASETS,),
    "job": (D.JOBS,),
    "annotation": (D.TASKS,),
    "template": (D.TEMPLATES,),
    "folder": (D.DATASETS,),
    "dataset": (D.DATASETS,),
    "exports": (D.DATASETS, D.EXPORTS),
    **{
        k: (D.EVALUATIONS,)
        for k in ("pipeline", "outputs", "snapshot", "compare", "runs")
    },
    **{k: (D.ACL,) for k in ("matrix", "folders", "groups")},
}


class PageContext(CedarInputSchema):
    # Keep original field order for pre-extension request fingerprints.
    version_id: UUID | None = None
    page: D
    task_id: UUID | None = None
    attempt_id: UUID | None = None
    revision: UUID | None = None
    focus: Focus | None = None
    schema_version: Literal[2] | None = None

    @model_validator(mode="after")
    def validate_target(self) -> Self:
        if self.version_id and self.page != D.DATASETS:
            raise ValueError("Version requires the dataset page")
        if self.task_id and self.page != D.EVALUATIONS:
            raise ValueError("Only evaluation tasks can be selected")
        if self.attempt_id and not self.task_id:
            raise ValueError("Missing task")
        if (self.focus or self.revision or self.schema_version) and not (
            self.revision and self.schema_version
        ):
            raise ValueError("Missing page revision")
        if self.focus:
            if (
                isinstance(self.focus, PipelineFocus)
                and self.focus.node
                and self.focus.node_attempt_id != self.attempt_id
            ):
                raise ValueError("Node and attempt do not match")
            if (
                isinstance(self.focus, ReportFocus)
                and self.focus.samples
                and not self.attempt_id
            ):
                raise ValueError("Missing report attempt")
            if self.page not in MODULES[self.focus.view]:
                raise ValueError("Invalid view")
            if isinstance(self.focus, ExportsFocus) and (
                bool(self.focus.folder_id) != (self.page == D.DATASETS)
            ):
                raise ValueError("Invalid export folder")
            if self.task_id and self.focus.view not in (
                "pipeline",
                "outputs",
                "snapshot",
            ):
                raise ValueError("Unexpected evaluation")
            if self.version_id and self.focus.view != "dataset":
                raise ValueError("Unexpected version")
        return self


class Quick(CedarInputSchema):
    key: str = Field(pattern=r"^[a-z_]+[.][a-z_]+$", max_length=64)
    revision: UUID


class Resolution(CedarInputSchema):
    page: PageContext
    language: Literal["zh-CN", "en"]


class Shortcut(CedarSchema):
    key: str
    label: str
    kind: Literal["read", "prepare", "guide"]


class Resolved(CedarSchema):
    revision: UUID
    quick_actions: list[Shortcut] = Field(max_length=3)
    more_actions: list[Shortcut] = Field(default_factory=list)


class Counts(CedarSchema):
    total: int
    filtered_total: int
    page_count: int
