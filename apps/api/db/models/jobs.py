from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from apps.api.db.base import Base, CreatedAtMixin, DisplayIdMixin, TimestampMixin, UUIDPrimaryKeyMixin
from apps.api.enums.jobs import BackgroundJobStatus, JobEventLevel, OutboxStatus

_JOB_STATUS_SQL = ", ".join(f"'{s.value}'" for s in BackgroundJobStatus)
_OUTBOX_STATUS_SQL = ", ".join(f"'{s.value}'" for s in OutboxStatus)
_JOB_EVENT_LEVEL_SQL = ", ".join(f"'{s.value}'" for s in JobEventLevel)
JSON_COLUMN = JSON().with_variant(JSONB, "postgresql")


class BackgroundJob(DisplayIdMixin, UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "background_jobs"
    __table_args__ = (
        UniqueConstraint("scope_key", "task_name", "idempotency_key", name="uq_background_jobs_idempotency"),
        CheckConstraint(f"status IN ({_JOB_STATUS_SQL})", name="ck_background_jobs_status"),
        Index("ix_background_jobs_subject", "subject_type", "subject_id"),
        Index("ix_background_jobs_reconcile", "status", "lease_until", "next_retry_at"),
    )

    scope_key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    task_name: Mapped[str] = mapped_column(String(128), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    subject_type: Mapped[str] = mapped_column(String(64), nullable=False)
    subject_id: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_user_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    payload: Mapped[dict[str, Any]] = mapped_column(JSON_COLUMN, nullable=False, default=dict)

    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=BackgroundJobStatus.AWAITING_DISPATCH.value
    )
    progress_percent: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    progress_message: Mapped[str] = mapped_column(Text, nullable=False, default="")
    result_summary: Mapped[dict[str, Any]] = mapped_column(JSON_COLUMN, nullable=False, default=dict)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_message_id: Mapped[str | None] = mapped_column(String(128), nullable=True)

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(128), nullable=True)
    last_error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)


class BackgroundJobEvent(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "background_job_events"
    __table_args__ = (
        CheckConstraint(f"level IN ({_JOB_EVENT_LEVEL_SQL})", name="ck_background_job_events_level"),
        Index("ix_background_job_events_job_seq", "job_id", "seq"),
    )

    job_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("background_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    level: Mapped[str] = mapped_column(String(16), nullable=False, default=JobEventLevel.INFO.value)
    stage: Mapped[str] = mapped_column(String(64), nullable=False, default="info")
    message: Mapped[str] = mapped_column(Text, nullable=False)
    progress_percent: Mapped[int | None] = mapped_column(Integer, nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSON_COLUMN, nullable=False, default=dict)


class OutboxEvent(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "outbox_events"
    __table_args__ = (
        CheckConstraint(f"status IN ({_OUTBOX_STATUS_SQL})", name="ck_outbox_events_status"),
        Index("ix_outbox_events_pending", "status", "available_at"),
    )

    job_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("background_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    task_name: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default=OutboxStatus.PENDING.value)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    broker_message_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
