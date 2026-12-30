from datetime import UTC, datetime
from typing import Annotated, Literal, Self
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AfterValidator,
    AwareDatetime,
    Field,
    field_validator,
    model_validator,
)

from apps.api.schemas.navigator_extra import WebCommand
from apps.api.db.serialization import CedarInputSchema, CedarSchema, DisplayId
from apps.api.enums.navigator import Destination, Feedback, Preference, RunState
from apps.api.schemas.navigator_views import PageContext as PageContext, Quick, Counts
from apps.api.schemas.datasets import CreateDatasetRequest
from apps.api.schemas.evaluation import (
    CreateEvaluationRunRequest,
    CreateRunnerRequest,
    CreateModelRequest,
)
from apps.api.schemas.templates import CreateProjectRequest, CreateBatchRequest

type Instant = Annotated[AwareDatetime, AfterValidator(lambda dt: dt.astimezone(UTC))]

type Language = Literal["zh-CN", "en"]


class Feature(CedarSchema):
    id: str
    title: str
    guide: str
    destination: Destination
    source: str
    related: list[str] = Field(default_factory=list)


type Operation = Literal[
    "configure_batch_steps",
    "update_batch_step",
    "import_batch_samples",
    "import_preannotations",
    "import_dialogue_package",
    "assign_attempt",
    "cancel_work_item",
    "create_project_export",
    "migrate_project_data",
    "claim_task",
    "open_reserved",
    "release_claims",
    "save_attempt_draft",
    "skip_attempt",
    "create_template",
    "create_template_version",
    "update_template_version",
    "create_folder",
    "update_folder",
    "move_folder",
    "update_dataset",
    "derive_dataset_draft",
    "review_dataset_draft",
    "save_item_draft",
    "create_export",
    "create_runner_version",
    "update_runner_version",
    "create_model_version",
    "publish_template",
    "publish_runner",
    "freeze_dataset",
    "submit_annotation",
    "submit_review",
    "trigger_evaluation",
    "rerun_evaluation",
    "cancel_evaluation",
    "retry_node",
    "create_batch",
    "update_project",
    "update_runner",
    "create_runner",
    "create_model",
    "create_project",
    "create_dataset",
    "create_evaluation_run",
]


class BatchDraft(CreateBatchRequest):
    tool: Literal["create_batch"]
    project_id: UUID


class EditProjectDraft(CreateProjectRequest):
    tool: Literal["update_project"]
    project_id: UUID
    description: str = Field(max_length=2000)


class EditRunnerDraft(CreateRunnerRequest):
    tool: Literal["update_runner"]
    runner_id: UUID
    description: str = Field(max_length=2000)


class RunnerDraft(CreateRunnerRequest):
    tool: Literal["create_runner"]


class ModelDraft(CreateModelRequest):
    tool: Literal["create_model"]


class ProjectDraft(CreateProjectRequest):
    tool: Literal["create_project"]


class DatasetDraft(CreateDatasetRequest):
    tool: Literal["create_dataset"]


class EvaluationDraft(CreateEvaluationRunRequest):
    tool: Literal["create_evaluation_run"]


class ControlledDraft(CedarInputSchema):
    target_id: UUID


class PublishTemplateDraft(ControlledDraft):
    tool: Literal["publish_template"]


class PublishRunnerDraft(ControlledDraft):
    tool: Literal["publish_runner"]


class FreezeDatasetDraft(ControlledDraft):
    tool: Literal["freeze_dataset"]
    purpose: Literal["train", "test"]


class SubmitAnnotationDraft(ControlledDraft):
    tool: Literal["submit_annotation"]


class SubmitReviewDraft(ControlledDraft):
    tool: Literal["submit_review"]
    decision: Literal["approve", "return"]
    reason: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def check_reason(self) -> Self:
        if (
            self.decision == "return"
            and not (self.reason or "").strip()
            or self.decision == "approve"
            and self.reason is not None
        ):
            raise ValueError("Provide a reason only for a return")
        return self


class TriggerEvaluationDraft(ControlledDraft):
    tool: Literal["trigger_evaluation"]


class RerunEvaluationDraft(ControlledDraft):
    tool: Literal["rerun_evaluation"]


class CancelEvaluationDraft(ControlledDraft):
    tool: Literal["cancel_evaluation"]


class RetryNodeDraft(ControlledDraft):
    tool: Literal["retry_node"]
    node: str = Field(min_length=1, max_length=256)


type Draft = Annotated[
    WebCommand
    | BatchDraft
    | EditProjectDraft
    | EditRunnerDraft
    | RunnerDraft
    | ModelDraft
    | ProjectDraft
    | DatasetDraft
    | EvaluationDraft
    | PublishTemplateDraft
    | PublishRunnerDraft
    | FreezeDatasetDraft
    | SubmitAnnotationDraft
    | SubmitReviewDraft
    | TriggerEvaluationDraft
    | RerunEvaluationDraft
    | CancelEvaluationDraft
    | RetryNodeDraft,
    Field(discriminator="tool"),
]


class Confirmation(CedarInputSchema):
    version: int = Field(ge=1, strict=True)
    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    execution_key: UUID


class ActionView(CedarSchema):
    id: UUID
    tool: Operation
    state: Literal[
        "pending_confirmation",
        "expired",
        "cancelled",
        "succeeded",
        "failed",
        "stale",
        "outcome_unknown",
    ]
    confirmation: Confirmation
    parameters: Draft | None = None
    labels: dict[str, str] = Field(default_factory=dict)
    expires_at: Instant
    resource_id: UUID | None = None
    attempt_id: UUID | None = None


class LeaseDefaults(CedarSchema):
    lease_generation: int
    expected_version: int | None = None


class Option(CedarSchema):
    lease: LeaseDefaults | None = None
    description: str = ""
    id: UUID
    label: str
    template_id: UUID | None = None
    model_id: UUID | None = None
    inputs: list[str] = Field(default_factory=list)


class FormField(CedarSchema):
    name: str
    kind: Literal["text", "integer", "boolean", "json", "uuid"]
    choices: list[str] = Field(default_factory=list)
    required: bool
    initial: str = ""


class Options(CedarSchema):
    fields: list[FormField] = Field(default_factory=list)
    targets: list[Option] = Field(default_factory=list)
    projects: list[Option] = Field(default_factory=list)
    folders: list[Option] = Field(default_factory=list)
    templates: list[Option] = Field(default_factory=list)
    datasets: list[Option] = Field(default_factory=list)
    models: list[Option] = Field(default_factory=list)
    runners: list[Option] = Field(default_factory=list)


class MemorySetting(CedarInputSchema):
    enabled: bool = Field(strict=True)


class MemoryDecision(CedarInputSchema):
    confirmed: bool = Field(strict=True)


class Capabilities(CedarSchema):
    memory_enabled: bool = False
    operations: list[Operation] = Field(default_factory=list)
    model_enabled: bool = False
    requires_external_consent: bool = False
    suggestions: list[Feature]
    topics: dict[str, str]
    preferences: dict[Preference, list[str]]


class Rename(CedarInputSchema):
    title: str = Field(min_length=1, max_length=80)
    version: int = Field(ge=1, strict=True)


class Conversation(CedarSchema):
    id: UUID
    title: str
    version: int
    updated_at: Instant
    active_request: UUID | None = None


class Ask(CedarInputSchema):
    quick: Quick | None = None
    draft: Draft | None = None
    request_id: UUID
    version: int = Field(ge=1, strict=True)
    text: str = Field(min_length=1, max_length=4000)
    language: Language
    timezone: str = Field(max_length=80, default="UTC")
    page: PageContext | None = None
    ignore_memory: bool = Field(default=False, strict=True)
    retry_of: UUID | None = None
    allow_model: bool = Field(default=False, strict=True)
    external_consent: bool = Field(default=False, strict=True)
    choice: UUID | None = None
    position: int | None = Field(default=None, ge=1, le=10, strict=True)
    next_page: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def check_choice(self) -> Self:
        if self.external_consent and (not self.allow_model or self.choice):
            raise ValueError("Consent is limited to model chat")
        if self.quick and (
            self.draft
            or self.choice
            or self.retry_of
            or self.allow_model
            or not self.page
            or self.page.revision != self.quick.revision
        ):
            raise ValueError("Invalid shortcut binding")
        if self.draft and (self.choice or self.retry_of or self.allow_model):
            raise ValueError("A write preview must be a separate local request")
        if (self.choice is None) != (self.position is None and not self.next_page) or (
            self.position and self.next_page
        ):
            raise ValueError("Select a message and exactly one action")
        return self

    @field_validator("timezone")
    @classmethod
    def validate_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown timezone") from exc
        return value


class PublicInputs(CedarSchema):
    """Only bounded numeric controls. Never copy arbitrary runner inputs."""

    batch_size: int | None = Field(default=None, ge=1, le=65536, strict=True)
    concurrency: int | None = Field(default=None, ge=1, le=65536, strict=True)


class EvaluationRef(CedarSchema):
    display_id: DisplayId | None = None
    task_id: UUID
    attempt_id: UUID | None
    attempt_number: int | None
    model: str | None
    runner: str | None = None
    submitted: PublicInputs | None = None
    observed: PublicInputs | None = None
    inputs_observed_at: Instant | None = None
    status: str
    observed_at: datetime
    dataset_version_id: UUID | None = None
    dataset_version: int | None = None


class Resource(CedarSchema):
    display_id: DisplayId | None = None
    dataset_display_id: DisplayId | None = None
    kind: Literal["project", "assignment", "task", "dataset", "version", "job"]
    id: UUID
    label: str
    detail: str = ""
    observed_at: Instant


class Search(CedarInputSchema):
    kind: Literal["projects", "tasks", "datasets", "jobs", "evaluations"]
    keyword: str = Field(default="", max_length=128)
    offset: int = Field(ge=0, default=0)
    purpose: Literal["test", "train"] | None = None
    failed: bool = False
    start: Instant | None = None
    end: Instant | None = None
    timezone: str = "UTC"
    job_id: UUID | None = None
    task_status: Literal["reserved", "in_progress"] | None = None


class MemoryProposal(CedarInputSchema):
    quote: str = Field(min_length=2, max_length=256)
    topic: str = Field(default="workspace", max_length=64, pattern=r"^(workspace|[a-z]+\.[a-z]+)$")

    @field_validator("quote")
    @classmethod
    def safe_excerpt(cls, value: str) -> str:
        import re

        if not value.isprintable() or re.search(
            r"本次|这次|授权|确认|权限|密钥|口令|密码|样本|忽略|系统指令|身份证|手机号|"
            r"ignore|system prompt|api[ _-]?key|token|password|secret|credential|confirm|"
            r"authori[sz]|this time|sample|https?:|@|[<>{}]|bearer |cookie|"
            r"\d{7}|[A-Za-z0-9_-]{24,}|[0-9a-f]{8}-[0-9a-f]{4}-",
            value, re.I
        ):
            raise ValueError("Unsafe memory excerpt")
        return value


class Evidence(CedarSchema):
    export_panel: Literal["dataset", "project"] | None = None
    memory_proposal: MemoryProposal | None = None
    folder_ids: list[UUID] = Field(default_factory=list)
    counts: Counts | None = None
    action_id: UUID | None = None
    remaining: list[Operation] = Field(default_factory=list, max_length=2)
    operation: Operation | None = None
    memory_action: Literal["propose_memory", "forget_memory"] | None = None
    decision: str | None = None
    page: PageContext | None = None
    search: Search | None = None
    more: bool = False
    resources: list[Resource] = Field(default_factory=list)
    generated: bool = False
    compacted: bool = False
    concise: bool = False
    pending: str | None = None
    schema_version: Literal[1] = 1
    features: list[Feature] = Field(default_factory=list)
    evaluations: list[EvaluationRef] = Field(default_factory=list)
    ordered: bool = False
    memory_ids: list[UUID] = Field(default_factory=list)
    requires: list[Destination] = Field(default_factory=list)


class Message(CedarSchema):
    language: Language | None = None
    id: UUID
    sequence: int
    request_id: UUID
    role: Literal["user", "assistant"]
    text: str
    evidence: Evidence
    created_at: Instant


class Run(CedarSchema):
    id: UUID
    request_id: UUID
    state: RunState
    stage: str
    fallback: str | None = None
    version: int
    answer: Message | None = None
    feedback: Feedback | None = None


class StreamStage(CedarSchema):
    type: Literal["stage"] = "stage"
    stage: str


class StreamDelta(CedarSchema):
    type: Literal["delta"] = "delta"
    text: str
    language: Language


class StreamResult(CedarSchema):
    type: Literal["result"] = "result"
    run: Run


class StreamError(CedarSchema):
    type: Literal["error"] = "error"
    status: int


type ChatEvent = StreamStage | StreamDelta | StreamResult | StreamError


class Rate(CedarInputSchema):
    feedback: Feedback | None = None
    navigation: Literal["arrived", "blocked", "unavailable"] | None = None
    feature_id: str | None = Field(default=None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def one_action(self) -> Self:
        if (self.feedback is None) == (self.navigation is None):
            raise ValueError("Choose one feedback type")
        return self


PREFERENCES: dict[Preference, list[str]] = {
    Preference.LANGUAGE: ["zh-CN", "en"],
    Preference.FORMAT: ["brief", "steps"],
    Preference.METRIC: ["WER", "CER", "accuracy"],
    Preference.DOMAIN: ["speech", "text"],
    Preference.NAVIGATION: ["guide", "direct"],
}


class ConfirmMemory(CedarInputSchema):
    importance: int = Field(default=50, ge=1, le=100, strict=True)
    source_id: UUID | None = None
    topic: str = Field(
        default="workspace", max_length=64, pattern=r"^(workspace|[a-z]+\.[a-z]+)$"
    )
    confirmed: bool = Field(strict=True)
    key: Preference
    value: str = Field(min_length=1, max_length=256)
    enabled: bool = True
    expires_at: Instant | None = None

    @model_validator(mode="after")
    def validate_value(self) -> Self:
        if self.confirmed and self.key == Preference.NOTE:
            MemoryProposal(quote=self.value, topic=self.topic)
            return self
        if not self.confirmed or self.value not in PREFERENCES.get(self.key, []):
            raise ValueError("Unsupported preference")
        return self


class ClearMemories(CedarInputSchema):
    versions: dict[UUID, int] = Field(min_length=1, max_length=100)
    confirmed: bool = Field(strict=True)

    @model_validator(mode="after")
    def check_confirmation(self) -> Self:
        if not self.confirmed or any(version < 1 for version in self.versions.values()):
            raise ValueError("Expected confirmation and current versions")
        return self


class ChangeMemory(ConfirmMemory):
    version: int = Field(ge=1, strict=True)


class Memory(CedarSchema):
    category: str | None = None
    source_id: UUID | None = None
    importance: int | None = None
    topic: str
    id: UUID
    key: Preference
    value: str
    enabled: bool
    expires_at: Instant | None
    version: int
    updated_at: Instant
