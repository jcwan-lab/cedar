from enum import StrEnum


class BackgroundJobStatus(StrEnum):
    AWAITING_DISPATCH = "awaiting_dispatch"
    QUEUED = "queued"
    RUNNING = "running"
    RETRY_WAIT = "retry_wait"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class OutboxStatus(StrEnum):
    PENDING = "pending"
    DISPATCHED = "dispatched"


class JobErrorCode(StrEnum):
    JOB_NOT_FOUND = "jobs.not_found"
    STALE_ATTEMPT = "jobs.stale_attempt"
    INVALID_TRANSITION = "jobs.invalid_transition"
