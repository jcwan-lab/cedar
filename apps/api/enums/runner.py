from enum import StrEnum


class WorkflowTaskType(StrEnum):
    """Business type of a task using a Runner version, shared by all its attempts."""

    EVALUATION = "evaluation"
    GENERAL = "general"


class WorkflowTaskStatus(StrEnum):
    QUEUED = "queued"
    SUBMITTED = "submitted"
    RUNNING = "running"
    COLLECTING = "collecting"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLING = "cancelling"
    CANCELLED = "cancelled"
