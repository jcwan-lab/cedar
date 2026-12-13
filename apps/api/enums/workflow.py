from enum import StrEnum


class ProjectRole(StrEnum):
    PROJECT_ADMIN = "project_admin"
    ANNOTATOR = "annotator"
    REVIEWER = "reviewer"


class StepKind(StrEnum):
    ANNOTATE = "annotate"
    REVIEW = "review"
    ACCEPTANCE = "acceptance"


class ClaimMode(StrEnum):
    SINGLE = "single"
    BATCH_RESERVE = "batch_reserve"


class WorkItemLifecycle(StrEnum):
    ACTIVE = "active"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class StepAttemptStatus(StrEnum):
    READY = "ready"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    RETURNED = "returned"
    CANCELLED = "cancelled"


class DraftModule(StrEnum):
    ANNOTATION = "annotation"
    DATASET = "dataset"


class ActivitySignalType(StrEnum):
    EDIT = "edit"
    LABEL_SELECT = "label_select"
    TIMELINE_SCRUB = "timeline_scrub"
    AUDIO_PLAYBACK = "audio_playback"
    READING_CONFIRM = "reading_confirm"
    HEARTBEAT = "heartbeat"


class WorkflowErrorCode(StrEnum):
    GROUP_NOT_FOUND = "workflow.group_not_found"
    BATCH_NOT_FOUND = "workflow.batch_not_found"
    STEP_NOT_FOUND = "workflow.step_not_found"
    WORK_ITEM_NOT_FOUND = "workflow.work_item_not_found"
    ATTEMPT_NOT_FOUND = "workflow.attempt_not_found"
    INVALID_STEP_CONFIG = "workflow.invalid_step_config"
    INVALID_RETURN_TARGET = "workflow.invalid_return_target"
    NOT_ELIGIBLE = "workflow.not_eligible"
    SELF_REVIEW_FORBIDDEN = "workflow.self_review_forbidden"
    LEASE_EXPIRED_OR_STALE = "workflow.lease_expired_or_stale"
    ATTEMPT_TERMINATED = "workflow.attempt_terminated"
    IDEMPOTENCY_CONFLICT = "workflow.idempotency_conflict"
    DRAFT_VERSION_CONFLICT = "drafts.version_conflict"
    DRAFT_CLOSED = "drafts.closed"
    RESERVATION_INVALID = "workflow.reservation_invalid"
