export const PROJECT_ROLES = {
  PROJECT_ADMIN: "project_admin",
  ANNOTATOR: "annotator",
  REVIEWER: "reviewer",
} as const;

export type ProjectRole = (typeof PROJECT_ROLES)[keyof typeof PROJECT_ROLES];

export const STEP_KINDS = {
  ANNOTATE: "annotate",
  REVIEW: "review",
  ACCEPTANCE: "acceptance",
} as const;

export type StepKind = (typeof STEP_KINDS)[keyof typeof STEP_KINDS];

export const CLAIM_MODES = {
  SINGLE: "single",
  BATCH_RESERVE: "batch_reserve",
} as const;

export type ClaimMode = (typeof CLAIM_MODES)[keyof typeof CLAIM_MODES];

export const WORK_ITEM_LIFECYCLES = {
  ACTIVE: "active",
  COMPLETED: "completed",
  CANCELLED: "cancelled",
} as const;

export type WorkItemLifecycle =
  (typeof WORK_ITEM_LIFECYCLES)[keyof typeof WORK_ITEM_LIFECYCLES];

export const STEP_ATTEMPT_STATUSES = {
  READY: "ready",
  IN_PROGRESS: "in_progress",
  COMPLETED: "completed",
  RETURNED: "returned",
  CANCELLED: "cancelled",
} as const;

export type StepAttemptStatus =
  (typeof STEP_ATTEMPT_STATUSES)[keyof typeof STEP_ATTEMPT_STATUSES];

export const DRAFT_MODULES = {
  ANNOTATION: "annotation",
  DATASET: "dataset",
} as const;

export type DraftModule = (typeof DRAFT_MODULES)[keyof typeof DRAFT_MODULES];

export const ACTIVITY_SIGNAL_TYPES = {
  EDIT: "edit",
  LABEL_SELECT: "label_select",
  TIMELINE_SCRUB: "timeline_scrub",
  AUDIO_PLAYBACK: "audio_playback",
  READING_CONFIRM: "reading_confirm",
  HEARTBEAT: "heartbeat",
} as const;

export type ActivitySignalType =
  (typeof ACTIVITY_SIGNAL_TYPES)[keyof typeof ACTIVITY_SIGNAL_TYPES];

export const WORKFLOW_ERROR_CODES = {
  GROUP_NOT_FOUND: "workflow.group_not_found",
  BATCH_NOT_FOUND: "workflow.batch_not_found",
  STEP_NOT_FOUND: "workflow.step_not_found",
  WORK_ITEM_NOT_FOUND: "workflow.work_item_not_found",
  ATTEMPT_NOT_FOUND: "workflow.attempt_not_found",
  INVALID_STEP_CONFIG: "workflow.invalid_step_config",
  INVALID_RETURN_TARGET: "workflow.invalid_return_target",
  NOT_ELIGIBLE: "workflow.not_eligible",
  SELF_REVIEW_FORBIDDEN: "workflow.self_review_forbidden",
  LEASE_EXPIRED_OR_STALE: "workflow.lease_expired_or_stale",
  ATTEMPT_TERMINATED: "workflow.attempt_terminated",
  IDEMPOTENCY_CONFLICT: "workflow.idempotency_conflict",
  DRAFT_VERSION_CONFLICT: "drafts.version_conflict",
  DRAFT_CLOSED: "drafts.closed",
  RESERVATION_INVALID: "workflow.reservation_invalid",
} as const;

export type WorkflowErrorCode =
  (typeof WORKFLOW_ERROR_CODES)[keyof typeof WORKFLOW_ERROR_CODES];
