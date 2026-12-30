"""Private Navigator records. Membership deletion also removes the private history."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from apps.api.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin


class Owned:
    member_id: Mapped[UUID] = mapped_column(
        ForeignKey("workspace_members.id", ondelete="CASCADE")
    )


class ConversationRow(Owned, UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "navigator_conversation"
    __table_args__ = (Index("ix_nav_recent", "member_id", "updated_at"),)

    title: Mapped[str] = mapped_column(String(80), default="")
    version: Mapped[int] = mapped_column(default=1)
    semantic: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    cursor: Mapped[int] = mapped_column(default=0)
    summary_version: Mapped[int] = mapped_column(default=0)
    context: Mapped[dict[str, object] | None] = mapped_column(JSONB)


class MessageRow(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "navigator_message"
    __table_args__ = (
        UniqueConstraint("conversation_id", "sequence"),
        UniqueConstraint("conversation_id", "request_id", "role"),
        UniqueConstraint("conversation_id", "request_id", "id"),
    )

    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("navigator_conversation.id", ondelete="CASCADE")
    )
    request_id: Mapped[UUID]
    sequence: Mapped[int]
    language: Mapped[str | None] = mapped_column(String(10))
    role: Mapped[str] = mapped_column(String(12))
    text: Mapped[str]
    evidence: Mapped[dict[str, object]] = mapped_column(JSONB)


class RunRow(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "navigator_run"
    __table_args__ = (
        UniqueConstraint("conversation_id", "request_id"),
        UniqueConstraint("conversation_id", "request_id", "id"),
        ForeignKeyConstraint(
            ["conversation_id", "request_id", "input_id"],
            [
                "navigator_message.conversation_id",
                "navigator_message.request_id",
                "navigator_message.id",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["conversation_id", "request_id", "answer_id"],
            [
                "navigator_message.conversation_id",
                "navigator_message.request_id",
                "navigator_message.id",
            ],
            ondelete="CASCADE",
        ),
        Index(
            "uq_nav_active",
            "conversation_id",
            unique=True,
            postgresql_where=text("state IN ('pending', 'running')"),
        ),
    )

    conversation_id: Mapped[UUID]
    request_id: Mapped[UUID]
    input_id: Mapped[UUID]
    answer_id: Mapped[UUID | None]
    retry_of: Mapped[UUID | None]
    fingerprint: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(16))
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    stage: Mapped[str] = mapped_column(String(24), default="registered")
    fallback: Mapped[str | None] = mapped_column(String(32))
    navigation: Mapped[str | None] = mapped_column(String(20))
    budget: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    feedback: Mapped[str | None] = mapped_column(String(20))


class ToolCallRow(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "navigator_tool_call"
    __table_args__ = (
        ForeignKeyConstraint(
            ["conversation_id", "request_id", "run_id"],
            [
                "navigator_run.conversation_id",
                "navigator_run.request_id",
                "navigator_run.id",
            ],
            ondelete="CASCADE",
        ),
        UniqueConstraint("run_id", "ordinal"),
    )

    conversation_id: Mapped[UUID]
    request_id: Mapped[UUID]
    run_id: Mapped[UUID]
    ordinal: Mapped[int]
    origin: Mapped[str | None] = mapped_column(String(24))
    tool_version: Mapped[int | None]
    outcome: Mapped[str | None] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(64))
    elapsed_ms: Mapped[int]
    result_count: Mapped[int]


class ModelCallRow(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "navigator_llm_call"
    __table_args__ = (
        UniqueConstraint("run_id", "ordinal"),
        Index("ix_nav_cost_day", "created_at", "workspace_id"),
    )

    run_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("navigator_run.id", ondelete="SET NULL")
    )
    ordinal: Mapped[int]
    workspace_id: Mapped[UUID | None]
    interface: Mapped[str | None]
    error: Mapped[str | None]
    provider: Mapped[str]
    model: Mapped[str]
    purpose: Mapped[str]
    price_version: Mapped[str]
    reserved_micros: Mapped[int]
    actual_micros: Mapped[int | None]
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    elapsed_ms: Mapped[int | None]


class MemorySettingRow(Base):
    __tablename__ = "navigator_memory_setting"

    member_id: Mapped[UUID] = mapped_column(
        ForeignKey("workspace_members.id", ondelete="CASCADE"), primary_key=True
    )
    enabled: Mapped[bool]


class MemoryRow(Owned, UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "navigator_memory"
    __table_args__ = (
        Index("uq_nav_memory_fixed", "member_id", "topic", "key", unique=True,
              postgresql_where=text("key <> 'note'")),
        Index("uq_nav_memory_note", "member_id", "topic", "value", unique=True,
              postgresql_where=text("key = 'note'")),
    )

    topic: Mapped[str] = mapped_column(String(64), server_default="workspace")
    key: Mapped[str] = mapped_column(String(32))
    category: Mapped[str | None] = mapped_column(String(24))
    importance: Mapped[int | None]
    source_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("navigator_message.id", ondelete="SET NULL")
    )
    value: Mapped[str] = mapped_column(String(256))
    enabled: Mapped[bool]
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(default=1)


class ActionRow(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """The server controls the command, the preview version and the execution key."""

    __tablename__ = "navigator_action"
    __table_args__ = (
        UniqueConstraint("run_id", "version"),
        Index("ix_nav_action_thread", "conversation_id", "state"),
    )

    conversation_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("navigator_conversation.id", ondelete="SET NULL")
    )
    run_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("navigator_run.id", ondelete="SET NULL")
    )
    member_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("workspace_members.id", ondelete="SET NULL")
    )
    workspace_id: Mapped[UUID]
    session_id: Mapped[UUID]
    tool: Mapped[str] = mapped_column(String(40))
    tool_version: Mapped[int]
    version: Mapped[int]
    state: Mapped[str] = mapped_column(String(24))
    payload: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    fingerprint: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    execution_key: Mapped[UUID] = mapped_column(unique=True)
    resource_id: Mapped[UUID | None]
    attempt_id: Mapped[UUID | None]
