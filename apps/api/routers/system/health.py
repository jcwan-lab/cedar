from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from apps.api.core.errors import CedarError
from apps.api.db.session import get_db
from apps.api.schemas.system import HealthResponse, ReadyResponse

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse)
def get_health() -> HealthResponse:
    """Liveness probe: does not require external dependencies."""
    return HealthResponse(status="ok")


@router.get("/ready", response_model=ReadyResponse)
def get_readiness(db: Annotated[Session, Depends(get_db)]) -> ReadyResponse:
    """Readiness probe: verifies PostgreSQL connectivity."""
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise CedarError(503, "system.database_unavailable", "Database connection unavailable") from exc
    return ReadyResponse(status="ready", database="ok")
