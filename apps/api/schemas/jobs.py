from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import Field

from apps.api.db.serialization import CedarSchema, DisplayId
from apps.api.enums.jobs import BackgroundJobStatus, JobEventLevel, OutboxStatus


class BackgroundJobEventResponse(CedarSchema):
    id: UUID
    job_id: UUID
    seq: int
    level: JobEventLevel
    stage: str
    message: str
    progress_percent: int | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class BackgroundJobResponse(CedarSchema):
    display_id: DisplayId
    id: UUID
    scope_key: str
    task_name: str
    idempotency_key: str
    subject_type: str
    subject_id: str
    actor_user_id: UUID | None
    actor_username: str | None = None
    title: str = ""
    status: BackgroundJobStatus
    progress_percent: int = 0
    progress_message: str = ""
    result_summary: dict[str, Any] = Field(default_factory=dict)
    attempt_count: int
    max_attempts: int
    next_retry_at: datetime | None
    lease_until: datetime | None
    last_message_id: str | None
    started_at: datetime | None
    finished_at: datetime | None
    last_error_code: str | None
    last_error_summary: str | None
    created_at: datetime
    updated_at: datetime
    events: list[BackgroundJobEventResponse] = Field(default_factory=list)


class OutboxEventResponse(CedarSchema):
    id: UUID
    job_id: UUID
    task_name: str
    status: OutboxStatus
    available_at: datetime
    dispatched_at: datetime | None
    broker_message_id: str | None
    created_at: datetime
