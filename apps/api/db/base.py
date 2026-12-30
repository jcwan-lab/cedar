from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, DateTime, Identity, Uuid
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from apps.api.db.display_ids import MAX_DISPLAY_ID


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class UUIDPrimaryKeyMixin:
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)


class DisplayIdMixin:
    """Shareable per-table number. Keep values exact in JavaScript clients."""

    display_id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True, maxvalue=MAX_DISPLAY_ID), unique=True
    )


class CreatedAtMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class TimestampMixin(CreatedAtMixin):
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )
