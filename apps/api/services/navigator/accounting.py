"""All API replicas use the same transactional UTC spending ledger."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from apps.api.core.settings import NavigatorSettings
from apps.api.db.base import utcnow
from apps.api.db.models.navigator import ModelCallRow
from apps.api.services.navigator.protocol import ModelRoute, Signatures


@dataclass(frozen=True)
class Tariff:
    input_cents: int
    output_cents: int
    signatures: Signatures

    def micros(self, incoming: int, outgoing: int) -> int:
        return (incoming * self.input_cents + outgoing * self.output_cents + 99) // 100


PRICE_VERSION = "2026-12-29-standard-text"
PRICES = {
    "gemini-3.5-flash-lite": Tariff(30, 250, Signatures.REQUIRED),
    "gemini-3.1-flash-lite": Tariff(25, 150, Signatures.REQUIRED),
    "gemini-2.5-flash-lite": Tariff(10, 40, Signatures.OPTIONAL),
}


def route_for(settings: NavigatorSettings) -> ModelRoute:
    return ModelRoute("gemini", settings.model, "generateContent", PRICES[settings.model].signatures)


def has_capacity(
    db: Session,
    settings: NavigatorSettings,
    workspace: UUID,
    ceiling: int,
    instant: datetime,
) -> bool:
    """Preflight before counting. Reserve repeats this under the platform lock."""
    start = instant.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    cost = func.coalesce(ModelCallRow.actual_micros, ModelCallRow.reserved_micros)
    total, local = db.execute(
        select(func.sum(cost), func.sum(cost).filter(ModelCallRow.workspace_id == workspace)).where(
            ModelCallRow.created_at >= start, ModelCallRow.created_at < start + timedelta(days=1)
        )
    ).one()
    return (
        (total or 0) + ceiling <= settings.platform_daily_micros
        and (local or 0) + ceiling <= settings.workspace_daily_micros
    )


def reserve(
    db: Session,
    settings: NavigatorSettings,
    route: ModelRoute,
    workspace: UUID,
    run: UUID,
    ordinal: int,
    purpose: str,
    ceiling: int,
    *,
    now: datetime | None = None,
) -> UUID | None:
    # Lock the platform envelope before reading either balance, including anonymous calls.
    db.execute(text("SELECT pg_advisory_xact_lock(-1030001)"))
    instant = (now or utcnow()).astimezone(UTC)
    if not has_capacity(db, settings, workspace, ceiling, instant):
        return None
    charge = ModelCallRow(
        run_id=run,
        workspace_id=workspace,
        created_at=instant,
        ordinal=ordinal,
        provider=route.provider,
        model=route.model,
        interface=route.interface,
        purpose=purpose,
        price_version=PRICE_VERSION,
        reserved_micros=ceiling,
    )
    db.add(charge)
    db.flush()
    return charge.id


def settle(
    db: Session,
    charge_id: UUID,
    elapsed_ms: int,
    error: str | None,
    incoming: int | None,
    outgoing: int | None,
) -> None:
    call = db.get(ModelCallRow, charge_id, with_for_update=True)
    if not call or call.actual_micros is not None:
        return
    call.error, call.elapsed_ms = error, elapsed_ms
    if incoming is not None and outgoing is not None:
        call.input_tokens, call.output_tokens = incoming, outgoing
        call.actual_micros = PRICES[call.model].micros(incoming, outgoing)
    # Unknown consumption remains reserved. Never discard it on cancellation.
    db.commit()


def prune_anonymous(db: Session, settings: NavigatorSettings, now: datetime) -> int:
    """Operator maintenance in the caller's transaction. Pending calls are never expired."""
    cutoff = now.astimezone(UTC) - timedelta(days=max(1, settings.accounting_days))
    removed = db.scalars(
        delete(ModelCallRow)
        .where(
            ModelCallRow.created_at < cutoff,
            ModelCallRow.run_id.is_(None),
            ModelCallRow.actual_micros.is_not(None),
        )
        .returning(ModelCallRow.id)
    )
    return sum(1 for _ in removed)
