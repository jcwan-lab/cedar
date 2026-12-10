export const BACKGROUND_JOB_STATUSES = {
  AWAITING_DISPATCH: "awaiting_dispatch",
  QUEUED: "queued",
  RUNNING: "running",
  RETRY_WAIT: "retry_wait",
  SUCCEEDED: "succeeded",
  FAILED: "failed",
} as const;

export type BackgroundJobStatus =
  (typeof BACKGROUND_JOB_STATUSES)[keyof typeof BACKGROUND_JOB_STATUSES];

export const OUTBOX_STATUSES = {
  PENDING: "pending",
  DISPATCHED: "dispatched",
} as const;

export type OutboxStatus = (typeof OUTBOX_STATUSES)[keyof typeof OUTBOX_STATUSES];

export const JOB_ERROR_CODES = {
  JOB_NOT_FOUND: "jobs.not_found",
  STALE_ATTEMPT: "jobs.stale_attempt",
  INVALID_TRANSITION: "jobs.invalid_transition",
} as const;

export type JobErrorCode = (typeof JOB_ERROR_CODES)[keyof typeof JOB_ERROR_CODES];
