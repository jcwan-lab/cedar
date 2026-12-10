from datetime import datetime
from uuid import UUID

from apps.api.db.serialization import CedarSchema
from apps.api.enums.jobs import BackgroundJobStatus, OutboxStatus


class BackgroundJobResponse(CedarSchema):
    id: UUID
    scope_key: str
    task_name: str
    idempotency_key: str
    subject_type: str
    subject_id: str
    actor_user_id: UUID | None
    status: BackgroundJobStatus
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


class OutboxEventResponse(CedarSchema):
    id: UUID
    job_id: UUID
    task_name: str
    status: OutboxStatus
    available_at: datetime
    dispatched_at: datetime | None
    broker_message_id: str | None
    created_at: datetime
