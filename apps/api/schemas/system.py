from typing import Any, Literal

from apps.api.db.serialization import CedarSchema


class HealthResponse(CedarSchema):
    status: Literal["ok"]


class ReadyResponse(CedarSchema):
    status: Literal["ready"]
    database: Literal["ok"]


class ErrorResponse(CedarSchema):
    code: str
    message: str
    details: list[dict[str, Any]] | None = None
